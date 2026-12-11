package dev.studypoc.m01;

import java.io.File;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.security.MessageDigest;
import java.util.regex.Pattern;

/**
 * ST-M04 pure-Java (no android.*, JVM-testable) helpers for the Storage-Access-Framework ZIP exchange: bounded copy,
 * name sanitising, fixed staging-file names and ZIP magic check. The only two host actions are exact strings, so the page
 * can neither pass a path nor a URI.
 */
final class BackupIo {
    /** Same cap as the desktop backup.MAX_UPLOAD (20 MiB). */
    static final long MAX_BYTES = 20L * 1024 * 1024;
    static final String PICK_PATH = "/api/backup/pick";
    static final String EXPORT_PATH = "/api/backup/export?format=zip&scope=full";
    /** Under <filesDir>/m02 : must equal m04_backup.STAGE_DIR / IMPORT_FILE / EXPORT_FILE. */
    static final String STAGE_DIR = "m02/m04";
    static final String IMPORT_FILE = "import.zip";
    static final String EXPORT_FILE = "export.zip";
    private static final Pattern EXPORT_NAME = Pattern.compile("^study-backup-[A-Za-z0-9._-]{1,60}\\.zip$");

    private BackupIo() {}

    static final class TooLarge extends IOException {
        TooLarge() { super("too large"); }
    }

    static boolean isHostAction(String method, String path) {
        return "GET".equals(method) && (PICK_PATH.equals(path) || EXPORT_PATH.equals(path));
    }

    /** Name suggested by Python for the new document; anything unexpected is refused (no path separators, fixed shape). */
    static boolean validExportName(String n) {
        return n != null && EXPORT_NAME.matcher(n).matches() && !n.contains("..");
    }

    /** Display-only text for the UI: last path segment, no control / bidi / separator characters, bounded, never null. */
    static String sanitizeName(String s) {
        if (s == null) return "backup.zip";
        int cut = Math.max(s.lastIndexOf('/'), s.lastIndexOf('\\'));
        if (cut >= 0) s = s.substring(cut + 1);
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < s.length() && sb.length() < 80; i++) {
            char c = s.charAt(i);
            if (Character.isISOControl(c) || (c >= 0x200B && c <= 0x200F) || (c >= 0x202A && c <= 0x202E)
                    || (c >= 0x2066 && c <= 0x2069) || Character.isSurrogate(c)) continue;
            sb.append(c);
        }
        String r = sb.toString().trim();
        return r.isEmpty() ? "backup.zip" : r;
    }

    /** Copy at most {@code max} bytes; one more byte than that is an error (no truncation, no partial acceptance). */
    static long copyBounded(InputStream in, OutputStream out, long max) throws IOException {
        byte[] buf = new byte[16 * 1024];
        long total = 0;
        int n;
        while ((n = in.read(buf)) > 0) {
            total += n;
            if (total > max) throw new TooLarge();
            out.write(buf, 0, n);
        }
        return total;
    }

    /** Same as {@link #copyBounded} but also returns the SHA-256 of the copied bytes via the digest argument. */
    static long copyBoundedDigest(InputStream in, OutputStream out, long max, MessageDigest md) throws IOException {
        byte[] buf = new byte[16 * 1024];
        long total = 0;
        int n;
        while ((n = in.read(buf)) > 0) {
            total += n;
            if (total > max) throw new TooLarge();
            md.update(buf, 0, n);
            if (out != null) out.write(buf, 0, n);
        }
        return total;
    }

    static String hex(byte[] d) {
        StringBuilder sb = new StringBuilder();
        for (byte b : d) sb.append(String.format("%02x", b & 0xff));
        return sb.toString();
    }

    static boolean hasZipMagic(File f) {
        try (InputStream in = new java.io.FileInputStream(f)) {
            byte[] m = new byte[4];
            return in.read(m) == 4 && m[0] == 'P' && m[1] == 'K' && m[2] == 3 && m[3] == 4;
        } catch (IOException e) {
            return false;
        }
    }

    static void deleteQuietly(File f) {
        if (f != null) { //noinspection ResultOfMethodCallIgnored
            f.delete();
        }
    }

    static void cleanStaging(File filesDir) {
        File d = new File(filesDir, STAGE_DIR);
        for (String n : new String[]{IMPORT_FILE, IMPORT_FILE + ".part", EXPORT_FILE, EXPORT_FILE + ".part", EXPORT_FILE + ".tmp"}) {
            deleteQuietly(new File(d, n));
        }
    }
}
