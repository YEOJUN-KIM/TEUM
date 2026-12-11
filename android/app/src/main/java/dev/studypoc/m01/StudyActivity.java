package dev.studypoc.m01;

import android.app.Activity;
import android.app.AlertDialog;
import android.text.InputFilter;
import android.text.InputType;
import android.view.View;
import android.view.WindowManager;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import android.content.Context;
import android.content.Intent;
import android.content.pm.ApplicationInfo;
import android.database.Cursor;
import android.graphics.Color;
import android.net.Uri;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.provider.DocumentsContract;
import android.provider.OpenableColumns;
import android.util.Log;
import android.view.ViewGroup;
import android.webkit.RenderProcessGoneDetail;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;

import androidx.annotation.NonNull;
import androidx.annotation.Nullable;
import androidx.webkit.JavaScriptReplyProxy;
import androidx.webkit.WebMessageCompat;
import androidx.webkit.WebViewAssetLoader;
import androidx.webkit.WebViewCompat;
import androidx.webkit.WebViewFeature;

import com.chaquo.python.PyObject;
import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;

import org.json.JSONObject;

import java.io.ByteArrayInputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.security.MessageDigest;
import java.nio.charset.StandardCharsets;
import java.util.Collections;
import java.util.HashMap;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.RejectedExecutionException;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicInteger;

/**
 * ST-M02 host: trusted local WebView assets served by an exact-origin WebViewAssetLoader (no HTTP server, no
 * INTERNET permission) plus an origin-restricted WebMessageListener that forwards allow-listed API calls to the
 * Python store bridge through a strictly validated, bounded, lifecycle-aware queue.
 *
 * Execution contract (no retry ambiguity): a request is either rejected before it is queued (definite "not executed"),
 * skipped because it waited longer than QUEUE_DEADLINE_MS or because the Activity was destroyed (definite "not
 * executed"), or executed to completion. Nothing is ever started after the page stopped waiting for it.
 */
public class StudyActivity extends Activity {
    private static final String TAG = "M02";
    static final String HOST = "appassets.androidplatform.net";
    static final String ORIGIN = "https://" + HOST;
    private static final int MAX_MESSAGE_CHARS = 70 * 1024;   // whole envelope
    private static final int QUEUE_CAPACITY = 16;             // waiting requests (one more may be running)
    static final long QUEUE_DEADLINE_MS = 8_000;              // must stay well below the shim's 60 s wait
    private static final java.util.regex.Pattern ASSET = java.util.regex.Pattern.compile(
            "^(index\\.html|static/[A-Za-z0-9_\\-]{1,64}\\.(js|css|json|svg|png|woff2|ico))$");
    private static final String CSP = "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
            + "connect-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'";
    private static final Map<String, String> MIME = new HashMap<>();
    static {
        MIME.put("html", "text/html"); MIME.put("js", "text/javascript"); MIME.put("css", "text/css");
        MIME.put("json", "application/json"); MIME.put("svg", "image/svg+xml"); MIME.put("png", "image/png");
        MIME.put("woff2", "font/woff2"); MIME.put("ico", "image/x-icon");
    }

    /** Process-wide single Python thread (serialises every DB access, even across Activity re-creation) with a bounded queue. */
    private static final PyQueue PY = new PyQueue(QUEUE_CAPACITY, r -> new Thread(r, "py-bridge"));
    /** Process-wide "a write may have happened with an unknown / undelivered result" record (see MutationGate). */
    private static final MutationGate GATE = new MutationGate();

    /** ST-M04: file bytes are streamed here (never on the main thread, never on the Python thread). */
    private static final ExecutorService IO = Executors.newSingleThreadExecutor(r -> new Thread(r, "saf-io"));
    private static final int RC_PICK = 4101, RC_CREATE = 4102;

    /** One outstanding SAF operation (main-thread owned). The reply proxy is answered at most once, only for its own page. */
    private static final class Saf {
        final int rc, gen;
        final JavaScriptReplyProxy reply;
        final String id, key;
        String name, sha256;
        long bytes;
        Saf(int rc, JavaScriptReplyProxy reply, String id, String key, int gen) {
            this.rc = rc; this.reply = reply; this.id = id; this.key = key; this.gen = gen;
        }
    }
    private Saf saf;

    // ---- ST-M05-G (Gemini free-tier grading of one pending free-text answer; the only network use of the app)
    private static final ExecutorService NET = Executors.newSingleThreadExecutor(r -> new Thread(r, "gemini-net"));
    /** Transport seam (JVM/AVD mock); production code never assigns it. */
    static volatile GeminiHttp.Transport gemini = new GeminiHttp.HttpsTransport();
    private static final AtomicBoolean GRADING = new AtomicBoolean(false);   // one request at a time, process-wide
    private GeminiKeyStore keys;
    private AlertDialog keyDlg;

    private final Handler main = new Handler(Looper.getMainLooper());
    private final AtomicBoolean alive = new AtomicBoolean(true);
    private final Set<String> inflight = Collections.newSetFromMap(new ConcurrentHashMap<>());   // "<page generation>:<id>"
    private final AtomicInteger pageGen = new AtomicInteger();   // bumped whenever the page (renderer content) is replaced
    private final PyQueue.Scope jobs = PY.newScope();
    private Context appCtx;
    private WebView web;
    private WebViewAssetLoader loader;

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        FrameLayout root = new FrameLayout(this);
        web = new WebView(this);
        root.addView(web, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        root.setOnApplyWindowInsetsListener((v, ins) -> {   // targetSdk 36 is edge-to-edge
            v.setPadding(ins.getSystemWindowInsetLeft(), ins.getSystemWindowInsetTop(),
                    ins.getSystemWindowInsetRight(), ins.getSystemWindowInsetBottom());
            // The padding above already accounts for the status/navigation bars AND the soft keyboard once. Handing the same insets on to
            // the WebView made it shrink its visual viewport for the keyboard a second time (AI tutor input pushed up, big blank gap).
            return android.os.Build.VERSION.SDK_INT >= 30 ? android.view.WindowInsets.CONSUMED : ins.consumeSystemWindowInsets();
        });
        setContentView(root);

        boolean debuggable = (getApplicationInfo().flags & ApplicationInfo.FLAG_DEBUGGABLE) != 0;
        WebView.setWebContentsDebuggingEnabled(debuggable);
        if (debuggable) {                       // debug-only AVD seam (class exists only in src/debug); release never loads it
            try {
                gemini = (GeminiHttp.Transport) Class.forName("dev.studypoc.m01.GeminiDebugTransport")
                        .getDeclaredConstructor(File.class).newInstance(getFilesDir());
            } catch (Throwable ignore) { /* release-like behaviour */ }
        }
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);            // theme preference only
        s.setAllowFileAccess(false);
        s.setAllowContentAccess(false);
        s.setAllowFileAccessFromFileURLs(false);
        s.setAllowUniversalAccessFromFileURLs(false);
        s.setSupportMultipleWindows(false);
        s.setJavaScriptCanOpenWindowsAutomatically(false);
        s.setGeolocationEnabled(false);
        s.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        s.setCacheMode(WebSettings.LOAD_NO_CACHE);
        web.setBackgroundColor(Color.WHITE);

        // Exact https origin, packaged-asset whitelist only (see SafeAssets). Nothing else is ever served.
        loader = new WebViewAssetLoader.Builder().setDomain(HOST).setHttpAllowed(false)
                .addPathHandler("/", new SafeAssets()).build();
        web.setWebViewClient(new LocalClient());

        appCtx = getApplicationContext();
        keys = new GeminiKeyStore(getNoBackupFilesDir());
        ensureStore();                              // once per process; retried lazily if the queue was saturated

        if (!WebViewFeature.isFeatureSupported(WebViewFeature.WEB_MESSAGE_LISTENER)) {
            Log.e(TAG, "WEB_MESSAGE_LISTENER unsupported; refusing to load content");
            return;
        }
        Set<String> allowed = Collections.singleton(ORIGIN);   // exact https origin only
        WebViewCompat.addWebMessageListener(web, "StudyBridge", allowed, this::onBridgeMessage);
        web.loadUrl(ORIGIN + "/");
    }

    // ---------------------------------------------------------------- bridge

    /** Process-wide, at most once; independent of this Activity (never skipped because an Activity died). */
    private void ensureStore() {
        final Context ctx = appCtx;
        PY.ensureInit(() -> {
            try {
                if (!Python.isStarted()) Python.start(new AndroidPlatform(ctx));
                String info = Python.getInstance().getModule("m02_bridge")
                        .callAttr("init", ctx.getFilesDir().getAbsolutePath()).toString();
                Python.getInstance().getModule("m04_backup").callAttr("cleanup");   // leftovers of an interrupted import/export
                Log.i(TAG, "STORE_READY " + info);
            } catch (Throwable t) {
                Log.e(TAG, "STORE_INIT_FAILED " + t, t);   // jobs then answer 503 executed:false for every call (fail closed)
                throw new IllegalStateException("store init failed");   // PyQueue records FAILED
            }
        });
    }

    /** The page was replaced / the host is going away: nothing queued for it may ever run, and any write whose result the
     *  page can no longer receive stays blocked (no new POST) until a read-only request reconciles. */
    private void abandonPage() {
        pageGen.incrementAndGet();
        GATE.markUnreconciled();
        Log.i(TAG, "GATE_MARK page abandoned gen=" + pageGen.get() + " queued-jobs=" + jobs.size());
        jobs.cancelAll();
        GRADING.set(false);                     // a cancelled/aborted grade call must not strand the single request slot
        inflight.clear();
        main.removeCallbacksAndMessages(null);
        gemini.cancel();                        // an in-flight HTTPS call of the old page is aborted: its answer stays pending
        if (keyDlg != null) { try { keyDlg.dismiss(); } catch (RuntimeException ignore) { /* window already gone */ } keyDlg = null; }
        if (saf != null) {                      // the page that asked for a file can no longer receive the answer
            saf = null;
            BackupIo.cleanStaging(getFilesDir());
        }
    }

    private void onBridgeMessage(WebView view, WebMessageCompat message, Uri sourceOrigin, boolean isMainFrame,
                                 JavaScriptReplyProxy reply) {
        // Defence in depth on top of the origin allow-list: exact origin, top frame only, bounded string payload.
        if (!alive.get() || !isMainFrame || !ORIGIN.equals(sourceOrigin.toString())) { Log.w(TAG, "REJECT origin " + sourceOrigin); return; }
        String data = message.getType() == WebMessageCompat.TYPE_STRING ? message.getData() : null;
        if (data == null || data.length() > MAX_MESSAGE_CHARS) { Log.w(TAG, "REJECT payload"); return; }
        String[] f = BridgeProtocol.parseEnvelope(data);
        if (f == null) { Log.w(TAG, "REJECT malformed"); return; }          // no usable id -> cannot answer; page times out
        final String id = f[0];
        String bad = BridgeProtocol.validate(f);
        if (bad != null) { Log.w(TAG, "REJECT " + bad); post(reply, id, 400, "잘못된 요청입니다."); return; }
        final int gen = pageGen.get();
        final String key = gen + ":" + id;
        if (!inflight.add(key)) { Log.w(TAG, "REJECT duplicate id"); post(reply, id, 409, "이미 처리 중인 요청입니다."); return; }
        ensureStore();
        final String method = f[1], path = f[2], body = f[3];
        if (BackupIo.isHostAction(method, path)) {       // ST-M04: exactly two GET actions, native SAF; never reaches Python by name
            hostAction(path, reply, id, gen, key);
            return;
        }
        if (GeminiHttp.isHostAction(method, path)) { geminiAction(path, body, reply, id, gen, key); return; }
        final boolean post = "POST".equals(method);
        final boolean write = BridgeProtocol.isUserWrite(method, path);   // blocked while an earlier write is unreconciled
        final long epoch = GATE.epoch();                                       // reads reconcile only if admitted after the event
        final long admitted = SystemClock.elapsedRealtime();
        try {
            jobs.submit(() -> {
                String out;
                try {
                    if (!alive.get() || pageGen.get() != gen) return;          // page gone while queued: never run, never mutate
                    if (SystemClock.elapsedRealtime() - admitted > QUEUE_DEADLINE_MS) {
                        out = envelope(id, 503, "요청이 오래 대기하여 실행하지 않았습니다. 다시 시도해 주세요.", false);
                    } else if (!PY.initDone()) {
                        out = envelope(id, 503, "저장소가 아직 준비되지 않았습니다.", false);
                    } else if (write && GATE.blocksWrites()) {
                        Log.w(TAG, "GATE_BLOCKED write id=" + id + " (unreconciled earlier write; not executed)");
                        out = envelope(id, 503, "이전 저장 요청의 결과를 확인하는 중입니다. 화면을 새로 불러온 뒤 다시 시도해 주세요.", false);
                    } else {
                        try {
                            PyObject r = Python.getInstance().getModule("m02_bridge").callAttr("handle", method, path, body);
                            JSONObject j = new JSONObject(r.toString());
                            int status = j.optInt("status", 500);
                            if (post && status == 500) GATE.markUnreconciled();            // outcome unknown: block writes
                            else if (!write && status >= 200 && status < 300) {
                                boolean was = GATE.blocksWrites();
                                GATE.readSucceeded(epoch);
                                if (was && !GATE.blocksWrites()) Log.i(TAG, "GATE_RECONCILED by read id=" + id);
                            }
                            j.put("id", id);
                            out = j.toString();
                        } catch (Throwable t) {
                            Log.e(TAG, "bridge failure " + t, t);
                            if (post) GATE.markUnreconciled();
                            out = envelope(id, 500, "내부 오류가 발생했습니다.", true);
                        }
                    }
                    final String msg = out;
                    main.post(() -> { if (alive.get() && pageGen.get() == gen) reply.postMessage(msg); });
                } finally {
                    inflight.remove(key);
                }
            });
        } catch (RejectedExecutionException e) {                               // queue full: definitely not executed
            inflight.remove(key);
            post(reply, id, 429, "앱이 바쁩니다. 잠시 후 다시 시도해 주세요.");
        }
    }

    private static String envelope(String id, int status, String detail, boolean unknownOutcome) {
        return "{\"id\":" + JSONObject.quote(id) + ",\"status\":" + status + ",\"body\":{\"detail\":" + JSONObject.quote(detail)
                + (unknownOutcome ? "" : ",\"executed\":false") + "}}";
    }

    private void post(JavaScriptReplyProxy reply, String id, int status, String detail) {
        final String msg = envelope(id, status, detail, false);
        final int gen = pageGen.get();
        main.post(() -> { if (alive.get() && pageGen.get() == gen) reply.postMessage(msg); });
    }

    // ---------------------------------------------------------------- ST-M05-G Gemini (native key entry + one explicit HTTPS grade call)

    /** Free the slots immediately (a later abandonPage() must not be able to strand them), then answer iff the page is current. */
    private void geminiDone(JavaScriptReplyProxy reply, String id, int gen, String key, String msg, boolean releaseGrading) {
        if (releaseGrading) GRADING.set(false);
        inflight.remove(key);
        if (msg != null) main.post(() -> { if (alive.get() && pageGen.get() == gen) reply.postMessage(msg); });
    }

    private void geminiAction(String path, String body, JavaScriptReplyProxy reply, String id, int gen, String key) {
        if (GeminiHttp.PATH_STATUS.equals(path)) {
            geminiDone(reply, id, gen, key, "{\"id\":" + JSONObject.quote(id) + ",\"status\":200,\"body\":{\"configured\":" + keys.configured()
                    + ",\"model\":" + JSONObject.quote(GeminiHttp.MODEL) + ",\"busy\":" + GRADING.get() + "}}", false);
            return;
        }
        if (GeminiHttp.PATH_TUTOR_STATUS.equals(path)) {                 // shaped like the desktop /api/siwc/status that the tutor UI already reads
            final boolean ok = keys.configured();
            geminiDone(reply, id, gen, key, "{\"id\":" + JSONObject.quote(id) + ",\"status\":200,\"body\":{\"connected\":" + ok + ",\"plan_scope\":" + ok
                    + ",\"model\":" + JSONObject.quote(GeminiHttp.MODEL) + "}}", false);
            return;
        }
        if (GeminiHttp.PATH_KEY.equals(path)) { showKeyDialog(reply, id, gen, key); return; }
        if (GeminiHttp.PATH_TUTOR_ASK.equals(path)) { tutorAsk(body, reply, id, gen, key); return; }
        String attempt = null;                                          // POST grade: strict body {attempt_id: str, confirm: true}
        try {
            JSONObject j = new JSONObject(body == null ? "" : body);
            if (j.length() == 2 && Boolean.TRUE.equals(j.opt("confirm")) && j.opt("attempt_id") instanceof String) attempt = j.getString("attempt_id");
        } catch (org.json.JSONException ignore) { /* refused below */ }
        if (attempt == null || attempt.isEmpty() || attempt.length() > 200) {
            geminiDone(reply, id, gen, key, envelope(id, 422, "평가 요청 동의가 필요합니다.", false), false);
            return;
        }
        if (!keys.configured()) {
            geminiDone(reply, id, gen, key, envelope(id, 400, "Gemini API 키가 설정되어 있지 않습니다. 설정에서 키를 입력해 주세요.", false), false);
            return;
        }
        if (!PY.initDone()) { geminiDone(reply, id, gen, key, envelope(id, 503, "저장소가 아직 준비되지 않았습니다.", false), false); return; }
        if (GATE.blocksWrites()) {
            geminiDone(reply, id, gen, key, envelope(id, 503, "이전 저장 요청의 결과를 확인하는 중입니다. 화면을 새로 불러온 뒤 다시 시도해 주세요.", false), false);
            return;
        }
        if (!GRADING.compareAndSet(false, true)) {
            geminiDone(reply, id, gen, key, envelope(id, 409, "다른 평가 요청이 진행 중입니다.", false), false);
            return;
        }
        final String attemptId = attempt;
        try {
            jobs.submit(() -> {                                              // step 1 (Python thread): validate + build the rubric request
                String prep;
                try {
                    if (!alive.get() || pageGen.get() != gen) { geminiDone(reply, id, gen, key, null, true); return; }
                    prep = Python.getInstance().getModule("m05_gemini").callAttr("prepare", attemptId, Boolean.TRUE).toString();
                } catch (Throwable t) {
                    Log.e(TAG, "gemini prepare failure " + t.getClass().getSimpleName());
                    geminiDone(reply, id, gen, key, envelope(id, 500, "내부 오류가 발생했습니다.", false), true);
                    return;
                }
                final String req;
                try {
                    JSONObject p = new JSONObject(prep);
                    if (p.optInt("status", 500) != 200) { geminiDone(reply, id, gen, key, stamp(id, prep), true); return; }
                    req = p.getJSONObject("body").getString("request");
                } catch (org.json.JSONException e) {
                    geminiDone(reply, id, gen, key, envelope(id, 500, "내부 오류가 발생했습니다.", false), true);
                    return;
                }
                try {
                    NET.execute(() -> geminiNetwork(out -> Python.getInstance().getModule("m05_gemini")
                            .callAttr("finish", attemptId, out.status, out.payload).toString(), req, reply, id, gen, key, true));   // step 2 (network thread)
                } catch (RejectedExecutionException e) {
                    geminiDone(reply, id, gen, key, envelope(id, 429, "앱이 바쁩니다. 잠시 후 다시 시도해 주세요.", false), true);
                }
            });
        } catch (RejectedExecutionException e) {
            geminiDone(reply, id, gen, key, envelope(id, 429, "앱이 바쁩니다. 잠시 후 다시 시도해 주세요.", false), true);
        }
    }

    /** Step 3 of a Gemini call: turns the raw transport result into the stored/returned result (runs on the Python thread). */
    private interface Finisher { String run(GeminiHttp.Out out) throws Throwable; }

    private void geminiNetwork(Finisher fin, String req, JavaScriptReplyProxy reply, String id, int gen, String key, boolean grading) {
        if (!alive.get() || pageGen.get() != gen) { geminiDone(reply, id, gen, key, null, true); return; }
        String k = keys.load();
        if (k == null) {
            geminiDone(reply, id, gen, key, envelope(id, 400, "저장된 API 키를 읽을 수 없습니다. 설정에서 키를 다시 입력해 주세요.", false), true);
            return;
        }
        final GeminiHttp.Out out = GeminiHttp.call(gemini, k, req);       // at most ONE request; no retry, no fallback
        k = null;
        if (!alive.get() || pageGen.get() != gen) { geminiDone(reply, id, gen, key, null, true); return; }   // page gone: nothing is stored
        try {
            jobs.submit(() -> {                                              // step 3 (Python thread): parse + store, idempotent
                String res;
                try {
                    if (!alive.get() || pageGen.get() != gen) { geminiDone(reply, id, gen, key, null, true); return; }
                    res = stamp(id, fin.run(out));
                } catch (Throwable t) {
                    Log.e(TAG, "gemini finish failure " + t.getClass().getSimpleName());
                    if (grading) {
                        GATE.markUnreconciled();                             // may or may not have been stored
                        res = envelope(id, 500, "평가 결과를 저장하는 중 오류가 발생했습니다. 화면을 새로 불러와 상태를 확인해 주세요.", true);
                    } else {
                        res = envelope(id, 500, "튜터 답변을 처리하는 중 오류가 발생했습니다. 자동으로 다시 요청하지 않았습니다.", false);   // the tutor stores nothing
                    }
                }
                geminiDone(reply, id, gen, key, res, true);
            });
        } catch (RejectedExecutionException e) {
            geminiDone(reply, id, gen, key, envelope(id, 429, grading ? "앱이 바쁩니다. 답변은 평가 대기 상태로 남아 있습니다." : "앱이 바쁩니다. 잠시 후 다시 보내 주세요.", false), true);
        }
    }

    /** AI tutor: POST {concept_id, question, thread_id?, confirm:true}. One explicit send = at most one request; shares the single AI slot with grading. */
    private void tutorAsk(String body, JavaScriptReplyProxy reply, String id, int gen, String key) {
        String concept = null, question = null, thread = null;
        boolean okShape = false;
        try {
            JSONObject j = new JSONObject(body == null ? "" : body);
            Object th = j.opt("thread_id");
            okShape = Boolean.TRUE.equals(j.opt("confirm")) && j.opt("concept_id") instanceof String && j.opt("question") instanceof String
                    && (j.length() == 3 || (j.length() == 4 && (th == JSONObject.NULL || th instanceof String)));
            if (okShape) {
                concept = j.getString("concept_id"); question = j.getString("question");
                thread = th instanceof String ? (String) th : null;
                okShape = !concept.isEmpty() && concept.length() <= 80 && !question.isEmpty() && question.length() <= 4000 && (thread == null || thread.length() <= 64);
            }
        } catch (org.json.JSONException ignore) { /* refused below */ }
        if (!okShape) { geminiDone(reply, id, gen, key, envelope(id, 422, "질문 전송 확인이 필요합니다.", false), false); return; }
        if (!keys.configured()) {
            geminiDone(reply, id, gen, key, envelope(id, 400, "Gemini API 키가 설정되어 있지 않습니다. 설정에서 키를 입력해 주세요.", false), false);
            return;
        }
        if (!PY.initDone()) { geminiDone(reply, id, gen, key, envelope(id, 503, "저장소가 아직 준비되지 않았습니다.", false), false); return; }
        if (!GRADING.compareAndSet(false, true)) {
            geminiDone(reply, id, gen, key, envelope(id, 409, "다른 AI 요청이 진행 중입니다.", false), false);
            return;
        }
        final String c = concept, q = question, t = thread;
        try {
            jobs.submit(() -> {                                              // step 1 (Python thread): validate + build the bounded tutor request
                String prep;
                try {
                    if (!alive.get() || pageGen.get() != gen) { geminiDone(reply, id, gen, key, null, true); return; }
                    prep = Python.getInstance().getModule("m05_gemini").callAttr("tutor_prepare", c, q, t, Boolean.TRUE).toString();
                } catch (Throwable e) {
                    Log.e(TAG, "tutor prepare failure " + e.getClass().getSimpleName());
                    geminiDone(reply, id, gen, key, envelope(id, 500, "내부 오류가 발생했습니다.", false), true);
                    return;
                }
                final String req;
                try {
                    JSONObject p = new JSONObject(prep);
                    if (p.optInt("status", 500) != 200) { geminiDone(reply, id, gen, key, stamp(id, prep), true); return; }
                    req = p.getJSONObject("body").getString("request");
                } catch (org.json.JSONException e) {
                    geminiDone(reply, id, gen, key, envelope(id, 500, "내부 오류가 발생했습니다.", false), true);
                    return;
                }
                try {
                    NET.execute(() -> geminiNetwork(out -> Python.getInstance().getModule("m05_gemini")
                            .callAttr("tutor_finish", c, q, t, out.status, out.payload).toString(), req, reply, id, gen, key, false));
                } catch (RejectedExecutionException e) {
                    geminiDone(reply, id, gen, key, envelope(id, 429, "앱이 바쁩니다. 잠시 후 다시 보내 주세요.", false), true);
                }
            });
        } catch (RejectedExecutionException e) {
            geminiDone(reply, id, gen, key, envelope(id, 429, "앱이 바쁩니다. 잠시 후 다시 보내 주세요.", false), true);
        }
    }

    private static final String KEY_WARNING =
            "• 키는 이 기기에 암호화(Keystore AES-GCM)되어 저장되며 백업·내보내기·로그에는 포함되지 않습니다. 다만 기기가 해킹·루팅되면 키가 추출될 수 있습니다.\n"
            + "• 무료 등급에서는 보낸 내용(질문·내 답변)이 Google 제품 개선에 사용될 수 있습니다. 평가 버튼을 누를 때만, 그 답변 1건만 전송됩니다.\n"
            + "• Google 프로젝트의 결제(Billing)는 꺼 두세요. 앱은 무료 등급 여부를 확인하거나 보장할 수 없습니다.\n"
            + "• 개인 사이드로드 앱 전용입니다. Google AI Studio에서 만든 본인 키만 입력하세요.";

    private String keyReply(String id, String result, boolean configured) {
        return "{\"id\":" + JSONObject.quote(id) + ",\"status\":200,\"body\":{\"result\":" + JSONObject.quote(result)
                + ",\"configured\":" + configured + "}}";
    }

    private void showKeyDialog(JavaScriptReplyProxy reply, String id, int gen, String key) {
        if (keyDlg != null || saf != null) { geminiDone(reply, id, gen, key, envelope(id, 409, "이미 다른 창이 열려 있습니다.", false), false); return; }
        final boolean has = keys.configured();
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        int pad = (int) (20 * getResources().getDisplayMetrics().density);
        box.setPadding(pad, pad / 2, pad, 0);
        TextView warn = new TextView(this);
        warn.setText(KEY_WARNING);
        warn.setTextSize(13);
        box.addView(warn);
        final EditText et = new EditText(this);
        et.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD | InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS);
        et.setImportantForAutofill(View.IMPORTANT_FOR_AUTOFILL_NO_EXCLUDE_DESCENDANTS);
        et.setSingleLine(true);
        et.setFilters(new InputFilter[]{new InputFilter.LengthFilter(128)});
        et.setContentDescription("Gemini API 키 입력");
        et.setHint(has ? "새 API 키 (비워 두면 변경 없음)" : "API 키 붙여넣기");
        box.addView(et);
        final TextView err = new TextView(this);
        err.setTextColor(Color.RED);
        box.addView(err);
        ScrollView sv = new ScrollView(this);
        sv.addView(box);
        final String[] result = {"cancelled"};
        AlertDialog.Builder b = new AlertDialog.Builder(this).setTitle("Gemini API 키").setView(sv)
                .setPositiveButton("저장", null).setNegativeButton("취소", null);
        if (has) b.setNeutralButton("키 삭제", null);
        final AlertDialog d = b.create();
        d.getWindow().setFlags(WindowManager.LayoutParams.FLAG_SECURE, WindowManager.LayoutParams.FLAG_SECURE);   // no screenshots of the key
        d.setCanceledOnTouchOutside(false);
        keyDlg = d;
        d.setOnDismissListener(x -> {
            et.setText("");
            if (keyDlg == d) keyDlg = null;
            if (!"cancelled".equals(result[0])) return;                    // saved / cleared: answered from the IO thread
            geminiDone(reply, id, gen, key, keyReply(id, "cancelled", keys.configured()), false);
        });
        d.setOnShowListener(x -> {
            d.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(v -> {
                final String v1 = et.getText().toString().trim();
                if (v1.isEmpty() && has) { d.dismiss(); return; }           // unchanged
                if (!GeminiHttp.validKey(v1)) { err.setText("키 형식이 올바르지 않습니다. (영문·숫자·-·_·. 20~128자, 예: AIza… 또는 AQ.…)"); return; }
                result[0] = "saved";
                et.setText("");
                d.dismiss();
                IO.execute(() -> {
                    boolean ok = keys.save(v1);
                    geminiDone(reply, id, gen, key, keyReply(id, ok ? "saved" : "failed", keys.configured()), false);
                });
            });
            if (has) d.getButton(AlertDialog.BUTTON_NEUTRAL).setOnClickListener(v -> {
                result[0] = "cleared";
                d.dismiss();
                IO.execute(() -> {
                    keys.clear();
                    geminiDone(reply, id, gen, key, keyReply(id, "cleared", false), false);
                });
            });
        });
        d.show();
    }

    // ---------------------------------------------------------------- ST-M04 SAF file exchange

    /** Stamp the request id onto a Python envelope. */
    private static String stamp(String id, String pyJson) throws org.json.JSONException {
        JSONObject j = new JSONObject(pyJson);
        j.put("id", id);
        return j.toString();
    }

    private static String cancelled(String id) {
        return "{\"id\":" + JSONObject.quote(id) + ",\"status\":200,\"body\":{\"cancelled\":true}}";
    }

    /** Finish the single outstanding operation: free the slot, then answer iff the asking page is still the current one. */
    private void complete(Saf s, String msg) {
        main.post(() -> {
            if (saf == s) saf = null;
            inflight.remove(s.key);
            if (msg != null && alive.get() && pageGen.get() == s.gen) s.reply.postMessage(msg);
        });
    }

    private void hostAction(String path, JavaScriptReplyProxy reply, String id, int gen, String key) {
        if (saf != null) { inflight.remove(key); post(reply, id, 409, "이미 파일 작업이 진행 중입니다."); return; }
        if (!PY.initDone()) { inflight.remove(key); post(reply, id, 503, "저장소가 아직 준비되지 않았습니다."); return; }
        Saf s = new Saf(BackupIo.PICK_PATH.equals(path) ? RC_PICK : RC_CREATE, reply, id, key, gen);
        saf = s;
        if (s.rc == RC_PICK) startPick(s); else startExport(s);
    }

    private void startPick(Saf s) {
        Intent i = new Intent(Intent.ACTION_OPEN_DOCUMENT);
        i.addCategory(Intent.CATEGORY_OPENABLE);
        i.setType("*/*");
        i.putExtra(Intent.EXTRA_MIME_TYPES, new String[]{"application/zip", "application/x-zip-compressed", "application/octet-stream"});
        try {
            startActivityForResult(i, RC_PICK);
        } catch (RuntimeException e) {
            Log.w(TAG, "picker unavailable " + e);
            complete(s, envelope(s.id, 503, "파일 선택기를 열 수 없습니다.", false));
        }
    }

    private void startExport(Saf s) {
        try {
            jobs.submit(() -> {
                try {
                    if (!alive.get() || pageGen.get() != s.gen) { complete(s, null); return; }
                    JSONObject j = new JSONObject(Python.getInstance().getModule("m04_backup").callAttr("build_export").toString());
                    if (j.optInt("status", 500) != 200) { complete(s, stamp(s.id, j.toString())); return; }
                    JSONObject b = j.getJSONObject("body");
                    s.name = b.getString("name"); s.bytes = b.getLong("bytes"); s.sha256 = b.getString("sha256");
                    if (!BackupIo.validExportName(s.name) || s.bytes <= 0 || s.bytes > BackupIo.MAX_BYTES || !s.sha256.matches("[0-9a-f]{64}")) {
                        BackupIo.cleanStaging(getFilesDir());
                        complete(s, envelope(s.id, 500, "내보내기 파일이 올바르지 않습니다.", true));
                        return;
                    }
                    main.post(() -> launchCreate(s));
                } catch (Throwable t) {
                    Log.e(TAG, "export build failure " + t, t);
                    BackupIo.cleanStaging(getFilesDir());
                    complete(s, envelope(s.id, 500, "내보내기 파일을 만들지 못했습니다.", true));
                }
            });
        } catch (RejectedExecutionException e) {
            complete(s, envelope(s.id, 429, "앱이 바쁩니다. 잠시 후 다시 시도해 주세요.", false));
        }
    }

    private void launchCreate(Saf s) {
        if (saf != s || !alive.get() || pageGen.get() != s.gen) {       // page replaced while the ZIP was being built
            BackupIo.cleanStaging(getFilesDir());
            if (saf == s) saf = null;
            inflight.remove(s.key);
            return;
        }
        Intent i = new Intent(Intent.ACTION_CREATE_DOCUMENT);
        i.addCategory(Intent.CATEGORY_OPENABLE);
        i.setType("application/zip");
        i.putExtra(Intent.EXTRA_TITLE, s.name);
        try {
            startActivityForResult(i, RC_CREATE);
        } catch (RuntimeException e) {
            Log.w(TAG, "create-document unavailable " + e);
            BackupIo.cleanStaging(getFilesDir());
            complete(s, envelope(s.id, 503, "파일 저장 화면을 열 수 없습니다.", false));
        }
    }

    @Override
    protected void onActivityResult(int req, int res, Intent data) {
        super.onActivityResult(req, res, data);
        final Saf s = saf;
        if (s == null || s.rc != req) return;                           // stray / stale result: never touch a URI we did not ask for
        final Uri uri = (res == RESULT_OK && data != null) ? data.getData() : null;
        if (uri == null) {                                              // user cancelled: nothing was read or written
            if (req == RC_CREATE) BackupIo.cleanStaging(getFilesDir());
            complete(s, cancelled(s.id));
            return;
        }
        if (!alive.get() || pageGen.get() != s.gen) {
            BackupIo.cleanStaging(getFilesDir());
            complete(s, null);
            return;
        }
        if (req == RC_PICK) IO.execute(() -> readPicked(s, uri)); else IO.execute(() -> writeCreated(s, uri));
    }

    private void readPicked(Saf s, Uri uri) {
        final File dir = new File(getFilesDir(), BackupIo.STAGE_DIR);
        final File part = new File(dir, BackupIo.IMPORT_FILE + ".part"), fin = new File(dir, BackupIo.IMPORT_FILE);
        String name = null;
        try {
            dir.mkdirs();
            try (Cursor c = getContentResolver().query(uri, new String[]{OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE}, null, null, null)) {
                if (c != null && c.moveToFirst()) {
                    if (!c.isNull(0)) name = c.getString(0);
                    if (!c.isNull(1) && c.getLong(1) > BackupIo.MAX_BYTES) throw new BackupIo.TooLarge();
                }
            }
            long size;
            try (InputStream in = getContentResolver().openInputStream(uri); FileOutputStream out = new FileOutputStream(part)) {
                if (in == null) throw new java.io.IOException("no stream");
                size = BackupIo.copyBounded(in, out, BackupIo.MAX_BYTES);   // bounded by real bytes, not by the provider's claim
                out.getFD().sync();
            }
            if (size <= 0 || !BackupIo.hasZipMagic(part)) {
                BackupIo.deleteQuietly(part);
                complete(s, envelope(s.id, 422, "전체 백업 ZIP 파일만 가져올 수 있어요.", false));
                return;
            }
            if (!part.renameTo(fin)) throw new java.io.IOException("rename");
            final String shown = BackupIo.sanitizeName(name);
            final long bytes = size;
            try {
                jobs.submit(() -> {
                    String msg;
                    try {
                        if (!alive.get() || pageGen.get() != s.gen) { BackupIo.deleteQuietly(fin); complete(s, null); return; }
                        msg = stamp(s.id, Python.getInstance().getModule("m04_backup").callAttr("preview_staged", shown, bytes).toString());
                    } catch (Throwable t) {
                        Log.e(TAG, "preview failure " + t, t);
                        msg = envelope(s.id, 500, "내부 오류가 발생했습니다.", true);
                    }
                    BackupIo.deleteQuietly(fin);
                    complete(s, msg);
                });
            } catch (RejectedExecutionException e) {
                BackupIo.deleteQuietly(fin);
                complete(s, envelope(s.id, 429, "앱이 바쁩니다. 잠시 후 다시 시도해 주세요.", false));
            }
        } catch (BackupIo.TooLarge e) {
            BackupIo.deleteQuietly(part);
            complete(s, envelope(s.id, 413, "파일이 너무 큽니다(최대 20MB).", false));
        } catch (Throwable t) {                                          // SecurityException, IOException, provider errors
            Log.w(TAG, "pick read failed " + t);
            BackupIo.deleteQuietly(part);
            BackupIo.deleteQuietly(fin);
            complete(s, envelope(s.id, 422, "선택한 파일을 읽을 수 없습니다.", false));
        }
    }

    private void writeCreated(Saf s, Uri uri) {
        final File src = new File(new File(getFilesDir(), BackupIo.STAGE_DIR), BackupIo.EXPORT_FILE);
        boolean ok = false;
        String shown = s.name;
        try {
            if (src.length() != s.bytes) throw new java.io.IOException("staged size");
            MessageDigest md = MessageDigest.getInstance("SHA-256");
            try (InputStream in = new FileInputStream(src); OutputStream out = getContentResolver().openOutputStream(uri, "wt")) {
                if (out == null) throw new java.io.IOException("no stream");
                BackupIo.copyBoundedDigest(in, out, BackupIo.MAX_BYTES, md);
                out.flush();
            }
            if (!BackupIo.hex(md.digest()).equals(s.sha256)) throw new java.io.IOException("staged content changed");
            MessageDigest back = MessageDigest.getInstance("SHA-256");       // read the saved document back and compare
            try (InputStream in2 = getContentResolver().openInputStream(uri)) {
                if (in2 == null) throw new java.io.IOException("no read-back");
                long n = BackupIo.copyBoundedDigest(in2, null, BackupIo.MAX_BYTES, back);
                if (n != s.bytes || !BackupIo.hex(back.digest()).equals(s.sha256)) throw new java.io.IOException("verify");
            }
            try (Cursor c = getContentResolver().query(uri, new String[]{OpenableColumns.DISPLAY_NAME}, null, null, null)) {
                if (c != null && c.moveToFirst() && !c.isNull(0)) shown = BackupIo.sanitizeName(c.getString(0));
            } catch (Throwable ignore) { /* display only */ }
            ok = true;
        } catch (Throwable t) {
            Log.w(TAG, "export write failed " + t);
            try { DocumentsContract.deleteDocument(getContentResolver(), uri); } catch (Throwable ignore) { /* best effort: never leave a corrupt backup */ }
        } finally {
            BackupIo.deleteQuietly(src);
        }
        complete(s, ok ? "{\"id\":" + JSONObject.quote(s.id) + ",\"status\":200,\"body\":{\"ok\":true,\"name\":" + JSONObject.quote(shown)
                + ",\"bytes\":" + s.bytes + "}}"
                : envelope(s.id, 500, "백업 파일을 저장하지 못했습니다. 저장 위치를 바꿔 다시 시도해 주세요.", true));
    }

    // ---------------------------------------------------------------- lifecycle

    @Override
    protected void onDestroy() {
        alive.set(false);                       // queued tasks of this Activity are cancelled and removed; replies are dropped
        abandonPage();
        if (web != null) { web.destroy(); web = null; }
        super.onDestroy();
    }

    // ---------------------------------------------------------------- assets / navigation

    /** Serves only index.html and static/<simple-name>.<known-ext> from packaged assets/www; everything else -> null (blocked). */
    private class SafeAssets implements WebViewAssetLoader.PathHandler {
        @Nullable
        @Override
        public WebResourceResponse handle(@NonNull String path) {
            String p = path.isEmpty() ? "index.html" : path;
            if (!ASSET.matcher(p).matches()) return null;
            String mime = MIME.get(p.substring(p.lastIndexOf('.') + 1));
            if (mime == null) return null;
            try {
                InputStream in = getAssets().open("www/" + p);
                WebResourceResponse res = new WebResourceResponse(mime, "utf-8", in);
                Map<String, String> h = new HashMap<>();
                h.put("Content-Security-Policy", CSP);
                h.put("X-Content-Type-Options", "nosniff");
                h.put("Referrer-Policy", "no-referrer");
                res.setResponseHeaders(h);
                return res;
            } catch (Exception e) {
                return null;
            }
        }
    }

    private static boolean isExactAppUrl(Uri u) {
        return "https".equals(u.getScheme()) && HOST.equals(u.getAuthority()) && u.getUserInfo() == null;
    }

    private class LocalClient extends WebViewClient {
        /** Top-level navigation is allowed only to the app entry page itself; every other URL is blocked. */
        @Override
        public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest r) {
            Uri u = r.getUrl();
            String p = u.getPath();
            boolean entry = isExactAppUrl(u) && "GET".equals(r.getMethod()) && (p == null || p.isEmpty() || "/".equals(p) || "/index.html".equals(p));
            return !entry;
        }

        @Override
        public WebResourceResponse shouldInterceptRequest(WebView v, WebResourceRequest r) {
            Uri u = r.getUrl();
            if (!isExactAppUrl(u) || !"GET".equals(r.getMethod())) return blocked();
            WebResourceResponse res = loader.shouldInterceptRequest(u);   // exact origin (+ https only) and SafeAssets whitelist
            return res != null ? res : blocked();
        }

        /** A (re)load of the entry page replaces the JS world: anything queued/unanswered for the old page is abandoned. */
        @Override
        public void onPageStarted(WebView v, String url, android.graphics.Bitmap icon) {
            abandonPage();
        }

        @Override
        public boolean onRenderProcessGone(WebView v, RenderProcessGoneDetail d) {
            Log.e(TAG, "renderer gone; closing (crash=" + d.didCrash() + ")");
            alive.set(false);
            abandonPage();                      // renderer state (and any unanswered write) is lost: block writes until reconciled
            runOnUiThread(StudyActivity.this::finish);
            return true;
        }

        private WebResourceResponse blocked() {
            return new WebResourceResponse("text/plain", "utf-8", 403, "Forbidden", new HashMap<>(),
                    new ByteArrayInputStream("blocked".getBytes(StandardCharsets.UTF_8)));
        }
    }
}
