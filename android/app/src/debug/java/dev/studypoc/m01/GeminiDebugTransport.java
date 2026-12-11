package dev.studypoc.m01;

import java.io.File;
import java.io.FileInputStream;
import java.io.FileWriter;
import java.io.IOException;
import java.net.ConnectException;
import java.net.SocketTimeoutException;
import java.net.UnknownHostException;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;

import org.json.JSONObject;

/**
 * ST-M05-G DEBUG BUILD ONLY (src/debug, never in release; StudyActivity loads it reflectively and only when debuggable).
 * Lets the AVD regression drive the REAL native flow (key dialog -> Keystore -> prepare -> transport -> parse -> store) without any
 * network: when files/m05_mock.json exists the canned answer is returned instead of an HTTPS call; the call is recorded in
 * files/m05_mock_calls.txt (sha256 prefix of the key, request size, request-contains checks) and never contains the key itself.
 * Without that file a debug build behaves exactly like release (real HttpsTransport).
 */
final class GeminiDebugTransport implements GeminiHttp.Transport {
    private final File dir;
    private final GeminiHttp.Transport real = new GeminiHttp.HttpsTransport();
    private volatile boolean cancelled;

    GeminiDebugTransport(File filesDir) { this.dir = filesDir; }

    @Override
    public GeminiHttp.Reply post(String apiKey, byte[] body) throws IOException {
        File f = new File(dir, "m05_mock.json");
        if (!f.isFile()) return real.post(apiKey, body);
        cancelled = false;
        try {
            byte[] raw = new byte[(int) f.length()];
            try (FileInputStream in = new FileInputStream(f)) { if (in.read(raw) != raw.length) throw new IOException("mock"); }
            JSONObject m = new JSONObject(new String(raw, StandardCharsets.UTF_8));
            MessageDigest md = MessageDigest.getInstance("SHA-256");
            StringBuilder h = new StringBuilder();
            for (byte b : md.digest(apiKey.getBytes(StandardCharsets.US_ASCII))) h.append(String.format("%02x", b));
            String text = new String(body, StandardCharsets.UTF_8);
            try (FileWriter w = new FileWriter(new File(dir, "m05_mock_calls.txt"), true)) {
                w.write(h.substring(0, 12) + "," + body.length + "," + text.contains(apiKey) + "\n");
            }
            if (text.contains("[개념]")) {                                     // AI tutor request: record only its shape (never the key or the text)
                int prev = 0;
                for (int i = text.indexOf("[이전 질문]"); i >= 0; i = text.indexOf("[이전 질문]", i + 1)) prev++;
                try (FileWriter w = new FileWriter(new File(dir, "m05_mock_tutor.txt"), true)) {
                    w.write("prev=" + prev + ",bytes=" + body.length + "\n");
                }
            }
            long delay = m.optLong("delay_ms", 0);
            for (long t = 0; t < delay && !cancelled; t += 50) Thread.sleep(50);
            if (cancelled) throw new IOException("cancelled");
            String err = m.optString("error", "");
            if ("timeout".equals(err)) throw new SocketTimeoutException("mock");
            if ("offline".equals(err)) throw new UnknownHostException("mock");
            if ("connect".equals(err)) throw new ConnectException("mock");
            if ("io".equals(err)) throw new IOException("mock");
            return new GeminiHttp.Reply(m.optInt("status", 200), m.optString("body", "").getBytes(StandardCharsets.UTF_8));
        } catch (IOException e) {
            throw e;
        } catch (Exception e) {
            throw new IOException("mock failure");
        }
    }

    @Override
    public void cancel() { cancelled = true; real.cancel(); }
}
