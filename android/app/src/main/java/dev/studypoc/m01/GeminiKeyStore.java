package dev.studypoc.m01;

import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyProperties;

import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.nio.charset.StandardCharsets;
import java.security.KeyStore;
import java.util.Arrays;

import javax.crypto.Cipher;
import javax.crypto.KeyGenerator;
import javax.crypto.SecretKey;
import javax.crypto.spec.GCMParameterSpec;

/**
 * ST-M05-G: the single place where the Gemini API key lives at rest.
 *
 * AES-256-GCM with a non-exportable Android Keystore key; only ciphertext (version | IV | tag+ct) is written, to the app's
 * noBackupFilesDir (never to files/m02 where the DB and the M04 ZIP staging live, never to prefs, never to a log). The plain key
 * exists only transiently in native memory while it is entered or while one HTTPS request is built. A ciphertext that cannot be
 * decrypted (e.g. the Keystore key was invalidated) is treated as "not set" and removed; the user simply enters the key again.
 */
final class GeminiKeyStore {
    private static final String ALIAS = "study_gemini_key_v1";
    private static final String FILE = "gemini_key.v1";
    private static final byte VERSION = 1;
    private static final byte[] AAD = "study-gemini-key-v1".getBytes(StandardCharsets.UTF_8);

    private final File file;

    GeminiKeyStore(File noBackupDir) {
        this.file = new File(noBackupDir, FILE);
    }

    synchronized boolean configured() {
        return file.isFile() && file.length() > 1 + 12 + 16;
    }

    private static SecretKey key(boolean create) throws Exception {
        KeyStore ks = KeyStore.getInstance("AndroidKeyStore");
        ks.load(null);
        if (ks.containsAlias(ALIAS)) return (SecretKey) ks.getKey(ALIAS, null);
        if (!create) return null;
        KeyGenerator g = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore");
        g.init(new KeyGenParameterSpec.Builder(ALIAS, KeyProperties.PURPOSE_ENCRYPT | KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM).setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .setKeySize(256).setRandomizedEncryptionRequired(true).build());
        return g.generateKey();
    }

    /** Stores the key (already format-checked by the caller). @return false when it could not be stored (nothing is kept). */
    synchronized boolean save(String apiKey) {
        if (!GeminiHttp.validKey(apiKey)) return false;
        File tmp = new File(file.getParentFile(), FILE + ".tmp");
        try {
            file.getParentFile().mkdirs();
            Cipher c = Cipher.getInstance("AES/GCM/NoPadding");
            c.init(Cipher.ENCRYPT_MODE, key(true));
            c.updateAAD(AAD);
            byte[] ct = c.doFinal(apiKey.getBytes(StandardCharsets.US_ASCII));
            byte[] iv = c.getIV();
            if (iv == null || iv.length != 12) throw new IllegalStateException("iv");
            try (FileOutputStream o = new FileOutputStream(tmp)) {
                o.write(VERSION); o.write(iv); o.write(ct);
                o.getFD().sync();
            }
            if (!tmp.renameTo(file)) throw new java.io.IOException("rename");
            return true;
        } catch (Throwable t) {
            tmp.delete();
            return false;
        }
    }

    /** @return the key, or null when none is stored or it cannot be decrypted (then the stale file is removed). */
    synchronized String load() {
        if (!configured()) return null;
        try {
            byte[] all = new byte[(int) file.length()];
            try (FileInputStream in = new FileInputStream(file)) {
                int n = 0;
                while (n < all.length) { int r = in.read(all, n, all.length - n); if (r < 0) break; n += r; }
                if (n != all.length) throw new java.io.IOException("short");
            }
            if (all[0] != VERSION) throw new IllegalStateException("version");
            SecretKey k = key(false);
            if (k == null) throw new IllegalStateException("no key");
            Cipher c = Cipher.getInstance("AES/GCM/NoPadding");
            c.init(Cipher.DECRYPT_MODE, k, new GCMParameterSpec(128, Arrays.copyOfRange(all, 1, 13)));
            c.updateAAD(AAD);
            String s = new String(c.doFinal(all, 13, all.length - 13), StandardCharsets.US_ASCII);
            return GeminiHttp.validKey(s) ? s : null;
        } catch (Throwable t) {
            clear();
            return null;
        }
    }

    /** Removes the ciphertext AND the Keystore key. Idempotent. */
    synchronized void clear() {
        file.delete();
        new File(file.getParentFile(), FILE + ".tmp").delete();
        try {
            KeyStore ks = KeyStore.getInstance("AndroidKeyStore");
            ks.load(null);
            if (ks.containsAlias(ALIAS)) ks.deleteEntry(ALIAS);
        } catch (Throwable ignore) { /* nothing left to protect once the ciphertext is gone */ }
    }
}
