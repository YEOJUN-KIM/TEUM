package dev.studypoc.m01;

import java.nio.charset.StandardCharsets;
import java.util.regex.Pattern;

/**
 * Pure-Java (no android.*) request-envelope parsing and validation, so it can be tested on a plain JVM.
 *
 * The parser is hand-written and strict on purpose: android.util.JsonReader accepts unknown escapes (\q, \'),
 * raw control characters inside strings and lone surrogates. The envelope is exactly
 * {"id":str,"method":str,"path":str,"body":str|null}: no duplicates, no extras, no trailing data.
 */
final class BridgeProtocol {
    static final int MAX_BODY_BYTES = 64 * 1024;
    static final int MAX_PATH_CHARS = 300;
    private static final Pattern ID = Pattern.compile("^[0-9]{1,9}$");
    private static final Pattern PATH = Pattern.compile("^/api/[\\x21-\\x7e]{1,295}$");

    private BridgeProtocol() {}

    /** @return {id, method, path, body} (body may be null), or null if the envelope is not strictly valid. */
    static String[] parseEnvelope(String s) {
        if (s == null) return null;
        try {
            return new Parser(s).envelope();
        } catch (IllegalArgumentException | IndexOutOfBoundsException e) {
            return null;
        }
    }

    /**
     * True for requests that can change user data on behalf of a user action. GET never does. The two POST routes the page
     * itself uses to LOAD its state (study / problems: idempotent "return or create today's state") are the page's read path;
     * they must stay available after a recreation (else the page could never reconcile) and a success reconciles.
     */
    static boolean isUserWrite(String method, String path) {
        if (!"POST".equals(method)) return false;
        return !("/api/study".equals(path) || "/api/problems".equals(path));
    }

    /** @return null when valid, otherwise a short reason. */
    static String validate(String[] f) {
        if (f[0] == null || !ID.matcher(f[0]).matches()) return "id";
        if (!"GET".equals(f[1]) && !"POST".equals(f[1])) return "method";
        if (f[2] == null || f[2].length() > MAX_PATH_CHARS || !PATH.matcher(f[2]).matches()) return "path";
        if (f[3] != null) {
            if ("GET".equals(f[1])) return "get-body";
            if (f[3].length() > MAX_BODY_BYTES || f[3].getBytes(StandardCharsets.UTF_8).length > MAX_BODY_BYTES) return "body-size";
        }
        return null;
    }

    private static final class Parser {
        private final String s;
        private int i;

        Parser(String s) { this.s = s; }

        private static IllegalArgumentException bad() { return new IllegalArgumentException(); }

        private void ws() {
            while (i < s.length()) {
                char c = s.charAt(i);
                if (c == ' ' || c == '\t' || c == '\n' || c == '\r') i++; else break;
            }
        }

        private void expect(char c) {
            if (i >= s.length() || s.charAt(i) != c) throw bad();
            i++;
        }

        String[] envelope() {
            String[] f = new String[4];
            boolean[] seen = new boolean[4];
            ws(); expect('{');
            while (true) {
                ws();
                String k = string();
                int idx = "id".equals(k) ? 0 : "method".equals(k) ? 1 : "path".equals(k) ? 2 : "body".equals(k) ? 3 : -1;
                if (idx < 0 || seen[idx]) throw bad();
                seen[idx] = true;
                ws(); expect(':'); ws();
                if (idx == 3 && s.startsWith("null", i)) { i += 4; f[3] = null; }
                else f[idx] = string();
                ws();
                if (i < s.length() && s.charAt(i) == ',') { i++; continue; }
                expect('}');
                break;
            }
            ws();
            if (i != s.length()) throw bad();                            // trailing data
            if (!seen[0] || !seen[1] || !seen[2] || !seen[3]) throw bad();
            return f;
        }

        private String string() {
            expect('"');
            StringBuilder sb = new StringBuilder();
            while (true) {
                char c = s.charAt(i++);                                  // IndexOutOfBounds -> invalid (unterminated)
                if (c == '"') break;
                if (c < 0x20) throw bad();                               // raw control characters are illegal in JSON strings
                if (c == '\\') {
                    char e = s.charAt(i++);
                    switch (e) {
                        case '"': sb.append('"'); break;
                        case '\\': sb.append('\\'); break;
                        case '/': sb.append('/'); break;
                        case 'b': sb.append('\b'); break;
                        case 'f': sb.append('\f'); break;
                        case 'n': sb.append('\n'); break;
                        case 'r': sb.append('\r'); break;
                        case 't': sb.append('\t'); break;
                        case 'u': {
                            int v = 0;
                            for (int n = 0; n < 4; n++) {
                                char h = s.charAt(i++);
                                int d = (h >= '0' && h <= '9') ? h - '0' : (h >= 'a' && h <= 'f') ? h - 'a' + 10
                                        : (h >= 'A' && h <= 'F') ? h - 'A' + 10 : -1;   // ASCII hex only
                                if (d < 0) throw bad();
                                v = v * 16 + d;
                            }
                            sb.append((char) v);
                            break;
                        }
                        default: throw bad();                            // \q, \', \0 ... are not JSON escapes
                    }
                } else {
                    sb.append(c);
                }
            }
            String r = sb.toString();
            for (int n = 0; n < r.length(); n++) {                       // no lone surrogates (raw or \uD800-style)
                char c = r.charAt(n);
                if (Character.isHighSurrogate(c)) {
                    if (n + 1 >= r.length() || !Character.isLowSurrogate(r.charAt(n + 1))) throw bad();
                    n++;
                } else if (Character.isLowSurrogate(c)) {
                    throw bad();
                }
            }
            return r;
        }
    }
}
