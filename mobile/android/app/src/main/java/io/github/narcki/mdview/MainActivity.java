package io.github.narcki.mdview;

import android.content.Intent;
import android.content.SharedPreferences;
import android.os.Bundle;
import android.os.Parcel;
import android.os.SystemClock;
import android.webkit.RenderProcessGoneDetail;
import android.webkit.WebView;

import com.getcapacitor.BridgeActivity;
import com.getcapacitor.WebViewListener;

public class MainActivity extends BridgeActivity {
    static final String RECOVERY = "mdview.recovery";
    private static final String WAITING = "io.github.narcki.mdview.WAITING";
    // Renderer callbacks run on the UI thread. Keep the last two attempts across recreation.
    private static long previous = -60000, latest = -60000;
    // Android made the screen anew (another font size, or it was closed in the background). Not after a swipe in the recent apps.
    boolean recreated;

    @Override
    public void onCreate(Bundle savedInstanceState) {
        recreated = savedInstanceState != null;
        // Once the process was gone, Android gives the first intent, not the newest, and without the note that its file was
        // opened long ago. An intent this process has taken carries its own note.
        if (recreated && getIntent() != MdFilePlugin.newest) {
            Intent waiting = savedInstanceState.getParcelable(WAITING);
            if (waiting != null) setIntent(waiting);
            else if (savedInstanceState.getBoolean(MdFilePlugin.CONSUMED)) getIntent().putExtra(MdFilePlugin.CONSUMED, true);
        }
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
        Intent intent = getIntent();
        boolean consumed = intent.getBooleanExtra(MdFilePlugin.CONSUMED, false);
        outState.putBoolean(MdFilePlugin.CONSUMED, consumed);
        // A file or text the page has not asked for yet. Not a long text: saving more than 1 MB crashes the app.
        if (!consumed && intent == MdFilePlugin.newest) {
            Parcel parcel = Parcel.obtain();
            intent.writeToParcel(parcel, 0);
            if (parcel.dataSize() < 200000) outState.putParcelable(WAITING, intent);
            parcel.recycle();
        }
    }
}
