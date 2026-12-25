package io.github.narcki.mdview;

import android.content.SharedPreferences;
import android.os.Bundle;
import android.os.SystemClock;
import android.webkit.RenderProcessGoneDetail;
import android.webkit.WebView;

import com.getcapacitor.BridgeActivity;
import com.getcapacitor.WebViewListener;

public class MainActivity extends BridgeActivity {
    static final String RECOVERY = "mdview.recovery";
    // Renderer callbacks run on the UI thread. Keep the last two attempts across recreation.
    private static long previous = -60000, latest = -60000;
    // Android made the screen anew (another font size, or it was closed in the background). Not after a swipe in the recent apps.
    boolean recreated;

    @Override
    public void onCreate(Bundle savedInstanceState) {
        recreated = savedInstanceState != null;
        // Once the process was gone, the first intent comes back without the note that its file was opened long ago.
        if (recreated && savedInstanceState.getBoolean(MdFilePlugin.CONSUMED)) getIntent().putExtra(MdFilePlugin.CONSUMED, true);
        registerPlugin(MdFilePlugin.class);
        Edition.registerPlugins(this);
        super.onCreate(savedInstanceState);
        getBridge().addWebViewListener(new WebViewListener() {
            @Override
            public boolean onRenderProcessGone(WebView view, RenderProcessGoneDetail detail) {
                long now = SystemClock.elapsedRealtime();
                boolean loop = now - previous < 60000;
                SharedPreferences prefs = getSharedPreferences(RECOVERY, MODE_PRIVATE);
                // A loop ends the task. Don't reopen the failing document on a fresh launch.
                prefs.edit().putBoolean("didCrash", !loop)
                    .putBoolean("rendererCrashed", detail.didCrash()).apply();
                if (loop) {
                    finish();
                } else {
                    previous = latest;
                    latest = now;
                    recreate();
                }
                return true;
            }
        });
    }

    @Override
    public void onSaveInstanceState(Bundle outState) {
        super.onSaveInstanceState(outState);
        outState.putBoolean(MdFilePlugin.CONSUMED, getIntent().getBooleanExtra(MdFilePlugin.CONSUMED, false));
    }
}
