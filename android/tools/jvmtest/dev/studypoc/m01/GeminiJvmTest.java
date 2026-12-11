package dev.studypoc.m01;

import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.net.ConnectException;
import java.net.SocketTimeoutException;
import java.net.UnknownHostException;
import java.nio.charset.StandardCharsets;
import javax.net.ssl.SSLHandshakeException;

/** ST-M05-G synthetic JVM tests of the native HTTPS client with a MOCK transport (no network, no real key). Exit 0 only if all pass. */
public class GeminiJvmTest {
    static int fails = 0, passes = 0;
    static final String KEY = "AIzaSyFAKEFAKEFAKEFAKEFAKEFAKE1234567";   // synthetic

    static void check(String label, boolean ok) {
        if (ok) passes++; else fails++;
        System.out.println((ok ? "PASS " : "FAIL ") + label);
    }

    static final class Mock implements GeminiHttp.Transport {
        int calls;
        String seenKey;
        byte[] seenBody;
        final int status;
        final byte[] body;
        final IOException err;
        final RuntimeException rt;
        boolean cancelled;

        Mock(int status, String body) { this.status = status; this.body = body.getBytes(StandardCharsets.UTF_8); err = null; rt = null; }
        Mock(byte[] body) { this.status = 200; this.body = body; err = null; rt = null; }
        Mock(IOException e) { status = 0; body = null; err = e; rt = null; }
        Mock(RuntimeException e) { status = 0; body = null; err = null; rt = e; }

        public GeminiHttp.Reply post(String k, byte[] b) throws IOException {
            calls++; seenKey = k; seenBody = b;
            if (err != null) throw err;
            if (rt != null) throw rt;
            return new GeminiHttp.Reply(status, body);
        }

        public void cancel() { cancelled = true; }
    }

    public static void main(String[] a) throws Exception {
        String req = "{\"contents\":[]}";
        Mock m = new Mock(200, "{\"candidates\":[]}");
        GeminiHttp.Out o = GeminiHttp.call(m, KEY, req);
        check("success passes the reply text through, one call", o.status == 200 && "{\"candidates\":[]}".equals(o.payload) && m.calls == 1);
        check("key reaches only the transport key argument; body does not contain it",
                KEY.equals(m.seenKey) && !new String(m.seenBody, StandardCharsets.UTF_8).contains(KEY));
        for (int code : new int[]{400, 401, 403, 404, 429, 500, 503}) {
            Mock e = new Mock(code, "{\"error\":\"" + KEY + " secret body\"}");
            GeminiHttp.Out r = GeminiHttp.call(e, KEY, req);
            check("HTTP " + code + " -> status only (error body that could echo secrets is dropped), exactly one call", r.status == code && r.payload.isEmpty() && e.calls == 1);
        }
        Mock red = new Mock(302, "");
        check("redirect is refused, not followed", "redirect".equals(GeminiHttp.call(red, KEY, req).payload) && red.calls == 1);
        check("timeout kind", "timeout".equals(GeminiHttp.call(new Mock(new SocketTimeoutException("x")), KEY, req).payload));
        check("offline kind (unknown host)", "offline".equals(GeminiHttp.call(new Mock(new UnknownHostException("x")), KEY, req).payload));
        check("offline kind (connect)", "offline".equals(GeminiHttp.call(new Mock(new ConnectException("x")), KEY, req).payload));
        check("tls kind", "tls".equals(GeminiHttp.call(new Mock(new SSLHandshakeException("x")), KEY, req).payload));
        check("other IO kind", "io".equals(GeminiHttp.call(new Mock(new IOException("x")), KEY, req).payload));
        check("runtime failure never escapes", "io".equals(GeminiHttp.call(new Mock(new IllegalStateException(KEY)), KEY, req).payload));
        check("failure text (could contain URL/key) never leaves", !GeminiHttp.call(new Mock(new IOException(KEY)), KEY, req).payload.contains(KEY));
        check("too-large signal", "too_large".equals(GeminiHttp.call(new Mock(new GeminiHttp.TooLarge()), KEY, req).payload));
        check("oversize reply refused", "too_large".equals(GeminiHttp.call(new Mock(new byte[GeminiHttp.MAX_RESPONSE_BYTES + 1]), KEY, req).payload));
        check("malformed UTF-8 reply refused", "io".equals(GeminiHttp.call(new Mock(new byte[]{(byte) 0xC3, (byte) 0x28}), KEY, req).payload));
        Mock none = new Mock(200, "{}");
        check("invalid key never reaches the transport", GeminiHttp.call(none, "bad key", req).status == 0 && none.calls == 0);
        check("keys with query/space/newline/short/null refused; real shape accepted", !GeminiHttp.validKey("AIza?key=1AIzaSyFAKEFAKEFAKE")
                && !GeminiHttp.validKey(KEY + "\n") && !GeminiHttp.validKey(" " + KEY) && !GeminiHttp.validKey("short") && !GeminiHttp.validKey(null) && GeminiHttp.validKey(KEY));
        final String NEWKEY = "AQ.Ab8RNFAKEFAKEFAKE_fake-FAKE0123456789xyz";   // synthetic AQ. shape
        Mock nk = new Mock(200, "{}");
        check("synthetic AQ. key (with dot) accepted, reaches transport unaltered, once", GeminiHttp.validKey(NEWKEY)
                && GeminiHttp.call(nk, NEWKEY, req).status == 200 && nk.calls == 1 && NEWKEY.equals(nk.seenKey));
        check("AQ. negatives refused (space, newline, tab, NUL, query, slash, colon, too short, too long, empty)",
                !GeminiHttp.validKey(NEWKEY + " ") && !GeminiHttp.validKey(NEWKEY + "\n") && !GeminiHttp.validKey(NEWKEY + "\r\n") && !GeminiHttp.validKey("AQ.Ab8RNFAKEFAKE\tFAKEFAKEFAKE12")
                && !GeminiHttp.validKey("AQ.Ab8RNFAKEFAKE\u0000FAKEFAKEFAKE12") && !GeminiHttp.validKey(NEWKEY + "?key=1") && !GeminiHttp.validKey(NEWKEY + "/x")
                && !GeminiHttp.validKey(NEWKEY + ":x") && !GeminiHttp.validKey("AQ.short") && !GeminiHttp.validKey("AQ." + "A".repeat(126)) && !GeminiHttp.validKey("")
                && GeminiHttp.validKey("AQ." + "A".repeat(125)));
        Mock nb = new Mock(200, "{}");
        check("AQ. key with header-injection chars never reaches the transport", GeminiHttp.call(nb, NEWKEY + "\r\nX-Evil: 1", req).status == 0 && nb.calls == 0);
        StringBuilder big = new StringBuilder();
        while (big.length() <= GeminiHttp.MAX_REQUEST_BYTES) big.append("가나다라");
        check("oversize request refused, not truncated or sent", GeminiHttp.call(none, KEY, big.toString()).status == 0 && none.calls == 0);
        check("empty/null request refused", GeminiHttp.call(none, KEY, "").status == 0 && GeminiHttp.call(none, KEY, null).status == 0 && none.calls == 0);
        check("endpoint is the fixed official https URL without query or key", GeminiHttp.ENDPOINT.equals(
                "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash-lite:generateContent") && !GeminiHttp.ENDPOINT.contains("?")
                && !GeminiHttp.ENDPOINT.contains("key="));
        check("time and size bounds are small", GeminiHttp.TOTAL_MS <= 30_000 && GeminiHttp.CONNECT_MS <= 10_000 && GeminiHttp.READ_MS <= 20_000
                && GeminiHttp.MAX_REQUEST_BYTES <= 32 * 1024 && GeminiHttp.MAX_RESPONSE_BYTES <= 64 * 1024);
        new GeminiHttp.HttpsTransport().cancel();
        check("cancel on an idle real transport is a no-op", true);
        check("readBounded returns the bytes", new String(GeminiHttp.readBounded(new ByteArrayInputStream("abc".getBytes()), 10, System.nanoTime() + 1_000_000_000L)).equals("abc"));
        boolean tl = false;
        try { GeminiHttp.readBounded(new ByteArrayInputStream(new byte[20000]), 10000, System.nanoTime() + 1_000_000_000L); } catch (GeminiHttp.TooLarge e) { tl = true; }
        check("readBounded stops at the size cap", tl);
        boolean dl = false;
        try { GeminiHttp.readBounded(new ByteArrayInputStream(new byte[100]), 10000, System.nanoTime() - 1); } catch (SocketTimeoutException e) { dl = true; }
        check("readBounded stops at the deadline", dl);
        check("host actions are exactly 2 GET + 1 POST strings", GeminiHttp.isHostAction("GET", "/api/gemini/status") && GeminiHttp.isHostAction("GET", "/api/gemini/key")
                && GeminiHttp.isHostAction("POST", "/api/gemini/grade"));
        check("tutor host actions: GET tutor/status + POST tutor/ask only (exact strings)", GeminiHttp.isHostAction("GET", "/api/tutor/status") && GeminiHttp.isHostAction("POST", "/api/tutor/ask")
                && !GeminiHttp.isHostAction("POST", "/api/tutor/status") && !GeminiHttp.isHostAction("GET", "/api/tutor/ask") && !GeminiHttp.isHostAction("POST", "/api/tutor/ask?x=1")
                && !GeminiHttp.isHostAction("POST", "/api/tutor/save") && !GeminiHttp.isHostAction("GET", "/api/tutor/notes") && !GeminiHttp.isHostAction("GET", "/api/siwc/status"));
        check("tutor ask is a gated user write; tutor status read is not", BridgeProtocol.isUserWrite("POST", GeminiHttp.PATH_TUTOR_ASK) && !BridgeProtocol.isUserWrite("GET", GeminiHttp.PATH_TUTOR_STATUS));
        for (String[] bad : new String[][]{{"POST", "/api/gemini/status"}, {"GET", "/api/gemini/grade"}, {"POST", "/api/gemini/key"}, {"GET", "/api/gemini/key?x=1"},
                {"POST", "/api/gemini/grade?x=1"}, {"GET", "/api/gemini"}, {"GET", "/api/gemini/status/"}, {"POST", "/API/gemini/grade"}, {"GET", null}, {null, "/api/gemini/key"}}) {
            check("not a host action: " + bad[0] + " " + bad[1], !GeminiHttp.isHostAction(bad[0], bad[1]));
        }
        check("grade is a gated user write; status/key reads are not", BridgeProtocol.isUserWrite("POST", GeminiHttp.PATH_GRADE)
                && !BridgeProtocol.isUserWrite("GET", GeminiHttp.PATH_KEY) && !BridgeProtocol.isUserWrite("GET", GeminiHttp.PATH_STATUS));
        check("grade envelope passes validation", BridgeProtocol.validate(new String[]{"1", "POST", GeminiHttp.PATH_GRADE, "{\"attempt_id\":\"a\",\"confirm\":true}"}) == null);
        check("key/status envelopes pass validation", BridgeProtocol.validate(new String[]{"1", "GET", GeminiHttp.PATH_KEY, null}) == null
                && BridgeProtocol.validate(new String[]{"2", "GET", GeminiHttp.PATH_STATUS, null}) == null);
        Mock fail = new Mock(429, "");
        GeminiHttp.call(fail, KEY, req);
        check("429 is not retried by the client (one call)", fail.calls == 1);
        System.out.println("RESULT " + (fails == 0 ? "PASS" : "FAIL") + " passes=" + passes + " fails=" + fails);
        System.exit(fails == 0 ? 0 : 1);
    }
}
