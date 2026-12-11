package dev.studypoc.m01;

import java.util.concurrent.CountDownLatch;
import java.util.concurrent.RejectedExecutionException;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;

/** Synthetic JVM tests for the pure-Java bridge pieces (no android.*, no DB, no network). Exit 0 only if all pass. */
public class BridgeJvmTest {
    static int fails = 0, passes = 0;

    static void check(String label, boolean ok) {
        if (ok) passes++; else fails++;
        System.out.println((ok ? "PASS " : "FAIL ") + label);
    }

    static String env(String id, String method, String path, String body) {
        return "{\"id\":\"" + id + "\",\"method\":\"" + method + "\",\"path\":\"" + path + "\",\"body\":" + body + "}";
    }

    public static void main(String[] a) throws Exception {
        parserTests();
        gateTests();
        queueTests();
        backupIoTests();
        System.out.println("RESULT " + (fails == 0 ? "PASS" : "FAIL") + " passes=" + passes + " fails=" + fails);
        System.exit(fails == 0 ? 0 : 1);
    }

    // ---------------------------------------------------------------- strict JSON envelope
    static void parserTests() {
        String ok = env("12", "POST", "/api/study", "\"{}\"");
        String[] f = BridgeProtocol.parseEnvelope(ok);
        check("valid envelope parses", f != null && "12".equals(f[0]) && "POST".equals(f[1]) && "/api/study".equals(f[2]) && "{}".equals(f[3]));
        check("null body", BridgeProtocol.parseEnvelope(env("1", "GET", "/api/stats", "null"))[3] == null);
        check("whitespace ok", BridgeProtocol.parseEnvelope(" \n{ \"id\" : \"1\" ,\"method\":\"GET\",\"path\":\"/api/x\",\"body\":null }\t") != null);
        check("valid escapes round-trip", "a\"b\\c/d\b\f\n\r\tA".equals(
                BridgeProtocol.parseEnvelope(env("1", "POST", "/api/x", "\"a\\\"b\\\\c\\/d\\b\\f\\n\\r\\t\\u0041\""))[3]));
        check("valid surrogate pair via \\u", "\uD83D\uDE00".equals(BridgeProtocol.parseEnvelope(env("1", "POST", "/api/x", "\"\\uD83D\\uDE00\""))[3]));
        check("raw astral char ok", "\uD83D\uDE00".equals(BridgeProtocol.parseEnvelope(env("1", "POST", "/api/x", "\"\uD83D\uDE00\""))[3]));
        check("korean ok", "틈".equals(BridgeProtocol.parseEnvelope(env("1", "POST", "/api/x", "\"틈\""))[3]));

        String[] bad = {
            env("1", "POST", "/api/x", "\"a\\qb\""),                    // unknown escape \q (JsonReader lenient)
            env("1", "POST", "/api/x", "\"a\\'b\""),                    // \' (JsonReader lenient)
            env("1", "POST", "/api/x", "\"a\\0b\""),                    // \0
            env("1", "POST", "/api/x", "\"a\\x41\""),                   // \x41
            env("1", "POST", "/api/x", "\"a\\u12\""),                   // short unicode escape
            env("1", "POST", "/api/x", "\"a\\u12G4\""),                 // non-hex unicode escape
            env("1", "POST", "/api/x", "\"a\\u\u0661\u0662\u0663\u0664\""), // non-ASCII digits in unicode escape
            env("1", "POST", "/api/x", "\"a\u0000b\""),                 // raw NUL
            env("1", "POST", "/api/x", "\"a\nb\""),                     // raw newline
            env("1", "POST", "/api/x", "\"a\tb\""),                     // raw tab
            env("1", "POST", "/api/x", "\"a\u001fb\""),                 // raw 0x1f
            env("1", "POST", "/api/x", "\"\\uD800\""),                  // lone high surrogate escape
            env("1", "POST", "/api/x", "\"\\uDC00\""),                  // lone low surrogate escape
            env("1", "POST", "/api/x", "\"\\uD800x\""),                 // high surrogate not followed by low
            env("1", "POST", "/api/x", "\"\uD800\""),                   // raw lone surrogate
            env("1", "POST", "/api/x", "\"unterminated"),
            "{'id':'1','method':'GET','path':'/api/x','body':null}",    // single quotes
            "{id:\"1\",\"method\":\"GET\",\"path\":\"/api/x\",\"body\":null}", // unquoted key
            "{\"id\":1,\"method\":\"GET\",\"path\":\"/api/x\",\"body\":null}", // numeric id
            "{\"id\":\"1\",\"method\":\"GET\",\"path\":\"/api/x\",\"body\":5}",
            "{\"id\":null,\"method\":\"GET\",\"path\":\"/api/x\",\"body\":null}",
            "{\"id\":\"1\",\"method\":\"GET\",\"path\":null,\"body\":null}",
            "{\"id\":\"1\",\"id\":\"2\",\"method\":\"GET\",\"path\":\"/api/x\",\"body\":null}",   // duplicate
            "{\"id\":\"1\",\"method\":\"GET\",\"path\":\"/api/x\",\"body\":null,\"evil\":\"1\"}",   // extra key
            "{\"id\":\"1\",\"method\":\"GET\",\"path\":\"/api/x\"}",                               // missing body
            "{\"id\":\"1\",\"method\":\"GET\",\"path\":\"/api/x\",\"body\":null} trailing",
            "{\"id\":\"1\",\"method\":\"GET\",\"path\":\"/api/x\",\"body\":null}}",
            "{\"id\":\"1\",\"method\":\"GET\",\"path\":\"/api/x\",\"body\":null,}",                  // trailing comma
            "{\"id\":\"1\",\"method\":\"GET\",\"path\":\"/api/x\",\"body\":nul}",
            "{\"id\":\"1\",\"method\":\"GET\",\"path\":\"/api/x\",\"body\":NULL}",
            "{\"id\":\"1\" \"method\":\"GET\",\"path\":\"/api/x\",\"body\":null}",                    // missing comma
            "{}", "[]", "[1,2]", "null", "\"x\"", "", "   ", "not json", "{",
            "\uFEFF" + env("1", "GET", "/api/x", "null"),                                              // BOM
            "\u00a0" + env("1", "GET", "/api/x", "null"),                                              // NBSP is not JSON whitespace
            "/*c*/" + env("1", "GET", "/api/x", "null"),                                               // comments
        };
        int n = 0;
        for (String b : bad) {
            String[] r = BridgeProtocol.parseEnvelope(b);
            boolean rejected = r == null;
            check("reject #" + (n++) + " " + b.replace("\n", "\\n").replace("\u0000", "\\0").substring(0, Math.min(60, b.length())), rejected);
        }
        check("null input", BridgeProtocol.parseEnvelope(null) == null);

        check("GET is never a user write", !BridgeProtocol.isUserWrite("GET", "/api/answer"));
        check("POST /api/answer is a user write", BridgeProtocol.isUserWrite("POST", "/api/answer"));
        check("POST /api/settings/reset is a user write", BridgeProtocol.isUserWrite("POST", "/api/settings/reset"));
        check("POST /api/study is the state-load path", !BridgeProtocol.isUserWrite("POST", "/api/study"));
        check("POST /api/problems is the state-load path", !BridgeProtocol.isUserWrite("POST", "/api/problems"));
        check("POST /api/study?x=1 is conservatively a write", BridgeProtocol.isUserWrite("POST", "/api/study?x=1"));
        check("POST /api/batch/theory is a user write", BridgeProtocol.isUserWrite("POST", "/api/batch/theory"));

        // validate()
        check("validate ok", BridgeProtocol.validate(new String[]{"1", "GET", "/api/stats", null}) == null);
        check("validate id", "id".equals(BridgeProtocol.validate(new String[]{"abc", "GET", "/api/stats", null})));
        check("validate id too long", "id".equals(BridgeProtocol.validate(new String[]{"1234567890", "GET", "/api/stats", null})));
        check("validate method", "method".equals(BridgeProtocol.validate(new String[]{"1", "get", "/api/stats", null})));
        check("validate path space", "path".equals(BridgeProtocol.validate(new String[]{"1", "GET", "/api/st ats", null})));
        check("validate path nonascii", "path".equals(BridgeProtocol.validate(new String[]{"1", "GET", "/api/틈", null})));
        check("validate get body", "get-body".equals(BridgeProtocol.validate(new String[]{"1", "GET", "/api/stats", "{}"})));
        StringBuilder big = new StringBuilder();
        for (int i = 0; i < 30000; i++) big.append('틈');           // 90 000 UTF-8 bytes in 30 000 chars
        check("validate body bytes", "body-size".equals(BridgeProtocol.validate(new String[]{"1", "POST", "/api/x", big.toString()})));
    }

    // ---------------------------------------------------------------- mutation gate
    static void gateTests() {
        MutationGate g = new MutationGate();
        check("gate starts open", !g.blocksWrites());
        long e0 = g.epoch();
        g.markUnreconciled();
        check("event blocks writes", g.blocksWrites());
        g.readSucceeded(e0);                                          // read admitted BEFORE the event
        check("pre-event read does not reconcile", g.blocksWrites());
        g.readSucceeded(g.epoch());                                   // read admitted AFTER the event
        check("post-event read reconciles", !g.blocksWrites());
        g.markUnreconciled(); long e1 = g.epoch();
        g.markUnreconciled();                                         // a second event after the read was admitted
        g.readSucceeded(e1);
        check("older read cannot clear newer event", g.blocksWrites());
        g.readSucceeded(g.epoch());
        check("newer read clears", !g.blocksWrites());
    }

    // ---------------------------------------------------------------- queue: saturation, init once, cancel+remove
    static void queueTests() throws Exception {
        PyQueue q = new PyQueue(3, r -> { Thread t = new Thread(r, "py-test"); t.setDaemon(true); return t; });
        CountDownLatch release = new CountDownLatch(1), started = new CountDownLatch(1);
        AtomicInteger initRuns = new AtomicInteger(), ran = new AtomicInteger();
        PyQueue.Scope a = q.newScope();

        // a running (hung) job occupies the worker; then fill the queue (capacity 3)
        a.submit(() -> { started.countDown(); try { release.await(); } catch (InterruptedException ignored) { } });
        check("worker started", started.await(2, TimeUnit.SECONDS));
        for (int i = 0; i < 3; i++) a.submit(ran::incrementAndGet);
        check("queue saturated (3 queued)", q.queued() == 3);
        boolean rejected = false;
        try { a.submit(ran::incrementAndGet); } catch (RejectedExecutionException e) { rejected = true; }
        check("4th job rejected with RejectedExecutionException (caller catches)", rejected);
        check("rejected job not tracked", a.size() == 4);

        // Activity "re-creation" while saturated: init must not throw, must report retry
        boolean initQueued = true;
        try { initQueued = q.ensureInit(initRuns::incrementAndGet); } catch (Throwable t) { check("ensureInit never throws: " + t, false); }
        check("saturated ensureInit reports retry (false), no exception", !initQueued && initRuns.get() == 0);

        // old activity dies: its queued jobs are cancelled AND removed from the queue
        a.cancelAll();
        check("cancelled jobs removed from queue (queue empty)", q.queued() == 0);
        check("scope empty after cancel", a.size() == 0 || a.size() == 1 /* running job may remain tracked until it ends */);

        // new activity: init now fits, runs exactly once even if requested many times
        PyQueue.Scope b = q.newScope();
        for (int i = 0; i < 20; i++) q.ensureInit(initRuns::incrementAndGet);
        check("init queued once", q.queued() == 1);
        b.submit(ran::incrementAndGet);
        release.countDown();                                         // hung job finishes -> init then B's job run
        long t0 = System.currentTimeMillis();
        while ((initRuns.get() < 1 || ran.get() < 1) && System.currentTimeMillis() - t0 < 3000) Thread.sleep(10);
        for (int i = 0; i < 20; i++) q.ensureInit(initRuns::incrementAndGet);
        Thread.sleep(100);
        check("init ran exactly once across 40 calls / 2 'activities'", initRuns.get() == 1);
        check("initDone", q.initDone());
        check("only the live activity's job ran; cancelled jobs never ran", ran.get() == 1);

        // init failure is recorded, never retried blindly, never kills the worker
        PyQueue q2 = new PyQueue(2, r -> { Thread t = new Thread(r, "py-test2"); t.setDaemon(true); return t; });
        q2.ensureInit(() -> { throw new IllegalStateException("boom"); });
        Thread.sleep(150);
        AtomicInteger after = new AtomicInteger();
        q2.newScope().submit(after::incrementAndGet);
        Thread.sleep(150);
        check("failed init: not done, worker still serves jobs", !q2.initDone() && after.get() == 1);
        check("failed init is not re-queued", q2.ensureInit(initRuns::incrementAndGet) && initRuns.get() == 1);

        // cancelled while running does not interrupt; running job completes
        PyQueue q3 = new PyQueue(2, r -> { Thread t = new Thread(r, "py-test3"); t.setDaemon(true); return t; });
        PyQueue.Scope s3 = q3.newScope();
        CountDownLatch st3 = new CountDownLatch(1), go3 = new CountDownLatch(1);
        AtomicInteger done3 = new AtomicInteger();
        s3.submit(() -> { st3.countDown(); try { go3.await(); } catch (InterruptedException ignored) { } done3.incrementAndGet(); });
        st3.await(2, TimeUnit.SECONDS);
        s3.cancelAll();
        go3.countDown();
        Thread.sleep(150);
        check("running job not interrupted by cancelAll (completes)", done3.get() == 1);
        q.shutdownNowForTest(); q2.shutdownNowForTest(); q3.shutdownNowForTest();
    }

    // ---------------------------------------------------------------- ST-M04 SAF helpers (pure Java)
    static void backupIoTests() throws Exception {
        check("host actions are exactly the two GET strings",
                BackupIo.isHostAction("GET", "/api/backup/pick") && BackupIo.isHostAction("GET", "/api/backup/export?format=zip&scope=full"));
        for (String[] bad : new String[][]{{"POST", "/api/backup/pick"}, {"GET", "/api/backup/pick?x=1"}, {"GET", "/api/backup/export"},
                {"GET", "/api/backup/export?format=json&scope=full"}, {"GET", "/api/backup/export?format=zip&scope=learner"},
                {"GET", "/api/backup/export?format=zip&scope=full&x=1"}, {"GET", "/api/backup/pick/"}, {"GET", "/API/backup/pick"},
                {"POST", "/api/backup/apply"}, {"GET", "/api/backup"}, {"GET", null}, {null, "/api/backup/pick"}}) {
            check("not a host action: " + bad[0] + " " + bad[1], !BackupIo.isHostAction(bad[0], bad[1]));
        }
        check("host actions are never user writes (no gate interaction)", !BridgeProtocol.isUserWrite("GET", BackupIo.PICK_PATH)
                && !BridgeProtocol.isUserWrite("GET", BackupIo.EXPORT_PATH));
        check("backup/apply is a gated user write", BridgeProtocol.isUserWrite("POST", "/api/backup/apply"));
        check("host paths pass envelope validation",
                BridgeProtocol.validate(BridgeProtocol.parseEnvelope(env("1", "GET", BackupIo.EXPORT_PATH, "null"))) == null);
        check("valid export name", BackupIo.validExportName("study-backup-full-20261210-101010.zip"));
        for (String bad : new String[]{null, "", "../study-backup-x.zip", "study-backup-../x.zip", "study-backup-x/y.zip", "other.zip",
                "study-backup-x.zip.exe", "study-backup-" + "a".repeat(80) + ".zip", "study-backup-x\\y.zip", "study-backup-a b.zip", "study-backup-..zip"}) {
            check("invalid export name: " + bad, !BackupIo.validExportName(bad));
        }
        check("sanitize last segment only", "x.zip".equals(BackupIo.sanitizeName("primary:Download/sub/x.zip")));
        check("sanitize removes control/bidi chars", "ab.zip".equals(BackupIo.sanitizeName("a" + (char) 0 + "b" + (char) 0x202e + ".zip")));
        check("sanitize null/empty -> default", "backup.zip".equals(BackupIo.sanitizeName(null)) && "backup.zip".equals(BackupIo.sanitizeName("  ")));
        check("sanitize bounds length", BackupIo.sanitizeName("a".repeat(500)).length() == 80);
        // bounded copy
        java.io.ByteArrayOutputStream out = new java.io.ByteArrayOutputStream();
        check("copy within limit", BackupIo.copyBounded(new java.io.ByteArrayInputStream(new byte[1000]), out, 1000) == 1000 && out.size() == 1000);
        boolean threw = false;
        out = new java.io.ByteArrayOutputStream();
        try { BackupIo.copyBounded(new java.io.ByteArrayInputStream(new byte[1001]), out, 1000); } catch (BackupIo.TooLarge e) { threw = true; }
        check("copy of limit+1 bytes is refused (TooLarge), never truncated silently", threw);
        threw = false;
        try { BackupIo.copyBounded(new java.io.InputStream() { public int read() { return 1; } public int read(byte[] b) { java.util.Arrays.fill(b, (byte) 1); return b.length; } },
                new java.io.ByteArrayOutputStream(), BackupIo.MAX_BYTES); } catch (BackupIo.TooLarge e) { threw = true; }
        check("endless stream stops at the 20 MiB cap", threw);
        check("cap equals desktop MAX_UPLOAD (20 MiB)", BackupIo.MAX_BYTES == 20L * 1024 * 1024);
        java.security.MessageDigest md = java.security.MessageDigest.getInstance("SHA-256");
        long n = BackupIo.copyBoundedDigest(new java.io.ByteArrayInputStream("abc".getBytes("UTF-8")), null, 10, md);
        check("digest copy (null sink) = sha256('abc')", n == 3 && BackupIo.hex(md.digest()).equals("ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"));
        java.io.File tmp = java.io.File.createTempFile("m04", ".zip");
        try {
            java.nio.file.Files.write(tmp.toPath(), new byte[]{'P', 'K', 3, 4, 1, 2});
            check("zip magic accepted", BackupIo.hasZipMagic(tmp));
            java.nio.file.Files.write(tmp.toPath(), "{\"manifest\":{}}".getBytes("UTF-8"));
            check("JSON/other magic refused", !BackupIo.hasZipMagic(tmp));
            java.nio.file.Files.write(tmp.toPath(), new byte[]{'P', 'K'});
            check("short file refused", !BackupIo.hasZipMagic(tmp));
        } finally { tmp.delete(); }
        java.io.File dir = java.nio.file.Files.createTempDirectory("m04files").toFile();
        java.io.File stage = new java.io.File(dir, BackupIo.STAGE_DIR);
        stage.mkdirs();
        for (String f : new String[]{"import.zip", "import.zip.part", "export.zip", "export.zip.part", "export.zip.tmp", "keep.txt"}) new java.io.File(stage, f).createNewFile();
        BackupIo.cleanStaging(dir);
        String[] left = stage.list();
        check("cleanStaging removes staging files only", left != null && left.length == 1 && "keep.txt".equals(left[0]));
        check("staging constants match the python module", "m02/m04".equals(BackupIo.STAGE_DIR) && "import.zip".equals(BackupIo.IMPORT_FILE) && "export.zip".equals(BackupIo.EXPORT_FILE));
    }
}
