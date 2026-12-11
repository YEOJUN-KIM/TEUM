package dev.studypoc.m01;

import android.app.Activity;
import android.os.Bundle;
import android.util.Log;
import android.widget.TextView;

import com.chaquo.python.PyObject;
import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;

/**
 * DEBUG-ONLY (src/debug) ST-M01 regression host: runs the reused Python store/FSRS/backup code against a synthetic
 * sandbox and logs a JSON report. Runs in its own process (:m01test), non-exported, DB work off the UI thread.
 */
public class MainActivity extends Activity {
    private static final String TAG = "M01";
    private TextView tv;

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        tv = new TextView(this);
        tv.setText("running…");
        setContentView(tv);
        final String filesDir = getFilesDir().getAbsolutePath();
        Thread t = new Thread(() -> {
            String out;
            try {
                if (!Python.isStarted()) Python.start(new AndroidPlatform(getApplicationContext()));
                PyObject r = Python.getInstance().getModule("m01_adapter").callAttr("run_android", filesDir);
                out = r.toString();
                Log.i(TAG, "RESULT " + out);
            } catch (Throwable e) {
                out = "ERROR " + e;
                Log.e(TAG, out, e);
            }
            final String shown = out;
            runOnUiThread(() -> { if (!isDestroyed()) tv.setText(shown); });
        }, "m01-regression");
        t.start();
    }
}
