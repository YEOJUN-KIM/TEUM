package dev.studypoc.m01;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.ConnectException;
import java.net.HttpURLConnection;
import java.net.NoRouteToHostException;
import java.net.SocketTimeoutException;
import java.net.URL;
import java.net.UnknownHostException;
import java.nio.charset.CharacterCodingException;
import java.nio.charset.CodingErrorAction;
import java.nio.charset.StandardCharsets;
import java.nio.ByteBuffer;
import java.util.regex.Pattern;
import javax.net.ssl.HttpsURLConnection;
import javax.net.ssl.SSLException;

/**
 * ST-M05-G: the ONLY network code of the app (pure Java, no android.*, JVM-testable with a mock {@link Transport}).
 *
 * One explicit call = one HTTPS POST to ONE fixed official endpoint with the key in the x-goog-api-key header. There is no
 * caller-supplied URL, no query string, no redirect following, no retry, and the request and response sizes and the total
 * duration are bounded. The key is never logged and never placed in the URL. A transport failure is reduced to a short kind
 * code so that no exception text (which could echo a URL or header) leaves this class.
 */
final class GeminiHttp {
    static final String MODEL = "gemini-3.5-flash-lite";
    static final String ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/models/" + MODEL + ":generateContent";
    static final int MAX_REQUEST_BYTES = 32 * 1024;       // grading <=16 KiB (enforced in Python); AI tutor (theory + 3 earlier turns) <=32 KiB
    static final int MAX_RESPONSE_BYTES = 64 * 1024;
    static final int CONNECT_MS = 8_000, READ_MS = 15_000;
    static final long TOTAL_MS = 30_000;                       // whole call, well below the page's 60 s wait
    private static final Pattern KEY = Pattern.compile("^[A-Za-z0-9_.\\-]{20,128}$");   // AIza... and newer AQ.... keys (dot allowed)

    /** Exact host-action routes (never reach Python by name; the page can only trigger them, not parametrise the URL). */
    static final String PATH_STATUS = "/api/gemini/status", PATH_KEY = "/api/gemini/key", PATH_GRADE = "/api/gemini/grade";
    /** AI tutor (existing chat UI): key status (page sees only configured or not) and one explicit ask per call. */
    static final String PATH_TUTOR_STATUS = "/api/tutor/status", PATH_TUTOR_ASK = "/api/tutor/ask";

    private GeminiHttp() {}

    static boolean isHostAction(String method, String path) {
        return ("GET".equals(method) && (PATH_STATUS.equals(path) || PATH_KEY.equals(path)))
                || ("GET".equals(method) && PATH_TUTOR_STATUS.equals(path))
                || ("POST".equals(method) && (PATH_GRADE.equals(path) || PATH_TUTOR_ASK.equals(path)));
    }

    /** @return true when the text has the shape of a Gemini API key (only a format check; the app cannot verify it offline). */
    static boolean validKey(String k) {
        return k != null && KEY.matcher(k).matches();
    }

    static final class Reply {
        final int status;
        final byte[] body;
        Reply(int status, byte[] body) { this.status = status; this.body = body; }
    }

    static final class TooLarge extends IOException {
        TooLarge() { super("too large"); }
    }

    interface Transport {
        /** One POST of {@code body} (UTF-8 JSON) with the key header. Must not follow redirects. */
        Reply post(String apiKey, byte[] body) throws IOException;
        /** Abort an in-flight call (Activity destroyed). Safe from any thread. */
        void cancel();
    }

    /** Result handed to the Python side: status 0 = transport failure and {@code payload} is the failure kind. */
    static final class Out {
        final int status;
        final String payload;
        Out(int status, String payload) { this.status = status; this.payload = payload; }
    }

    /** Never throws. Non-200 answers carry no payload (their body is not needed and is never stored or shown). */
    static Out call(Transport t, String apiKey, String requestJson) {
        if (!validKey(apiKey)) return new Out(0, "io");
        byte[] req = requestJson == null ? null : requestJson.getBytes(StandardCharsets.UTF_8);
        if (req == null || req.length == 0 || req.length > MAX_REQUEST_BYTES) return new Out(0, "io");
        try {
            Reply r = t.post(apiKey, req);
            if (r.status >= 300 && r.status < 400) return new Out(0, "redirect");
            if (r.status != 200) return new Out(r.status, "");
            if (r.body.length > MAX_RESPONSE_BYTES) return new Out(0, "too_large");
            return new Out(200, strictUtf8(r.body));
        } catch (TooLarge e) {
            return new Out(0, "too_large");
        } catch (SocketTimeoutException e) {
            return new Out(0, "timeout");
        } catch (UnknownHostException | ConnectException | NoRouteToHostException e) {
            return new Out(0, "offline");
        } catch (SSLException e) {
            return new Out(0, "tls");
        } catch (IOException | RuntimeException e) {
            return new Out(0, "io");
        }
    }

    private static String strictUtf8(byte[] b) throws IOException {
        try {
            return StandardCharsets.UTF_8.newDecoder().onMalformedInput(CodingErrorAction.REPORT)
                    .onUnmappableCharacter(CodingErrorAction.REPORT).decode(ByteBuffer.wrap(b)).toString();
        } catch (CharacterCodingException e) {
            throw new IOException("encoding");
        }
    }

    /** Bounded read: never buffers more than {@code max}+1 bytes and stops at the absolute deadline. */
    static byte[] readBounded(InputStream in, int max, long deadlineNanos) throws IOException {
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        byte[] buf = new byte[4096];
        int n;
        while ((n = in.read(buf)) > 0) {
            if (System.nanoTime() > deadlineNanos) throw new SocketTimeoutException("deadline");
            if (out.size() + n > max) throw new TooLarge();
            out.write(buf, 0, n);
        }
        return out.toByteArray();
    }

    /** The real transport: HttpsURLConnection to {@link #ENDPOINT} only (https enforced, redirects off, no cache, no proxy auth). */
    static final class HttpsTransport implements Transport {
        private volatile HttpURLConnection current;

        @Override
        public Reply post(String apiKey, byte[] body) throws IOException {
            final long deadline = System.nanoTime() + TOTAL_MS * 1_000_000L;
            URL url = new URL(ENDPOINT);
            if (!"https".equals(url.getProtocol()) || !"generativelanguage.googleapis.com".equals(url.getHost())) throw new IOException("endpoint");
            HttpURLConnection c = (HttpURLConnection) url.openConnection();
            if (!(c instanceof HttpsURLConnection)) { c.disconnect(); throw new IOException("not https"); }
            current = c;
            try {
                c.setInstanceFollowRedirects(false);
                c.setUseCaches(false);
                c.setConnectTimeout(CONNECT_MS);
                c.setReadTimeout(READ_MS);
                c.setRequestMethod("POST");
                c.setDoOutput(true);
                c.setFixedLengthStreamingMode(body.length);
                c.setRequestProperty("Content-Type", "application/json; charset=utf-8");
                c.setRequestProperty("Accept", "application/json");
                c.setRequestProperty("x-goog-api-key", apiKey);
                try (OutputStream o = c.getOutputStream()) { o.write(body); }
                int code = c.getResponseCode();
                if (code != 200) return new Reply(code, new byte[0]);
                try (InputStream in = c.getInputStream()) {
                    return new Reply(200, readBounded(in, MAX_RESPONSE_BYTES, deadline));
                }
            } finally {
                if (current == c) current = null;
                c.disconnect();
            }
        }

        @Override
        public void cancel() {
            HttpURLConnection c = current;
            if (c != null) c.disconnect();
        }
    }
}
