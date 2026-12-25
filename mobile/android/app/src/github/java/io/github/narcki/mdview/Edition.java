package io.github.narcki.mdview;

import com.getcapacitor.BridgeActivity;

/** What only the GitHub APK has. The Play edition has its own copy of this class. */
final class Edition {
    private Edition() { }

    static void registerPlugins(BridgeActivity activity) {
        activity.registerPlugin(UpdatePlugin.class);
    }
}
