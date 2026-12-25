package io.github.narcki.mdview;

import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageInfo;
import android.content.pm.PackageManager;
import android.net.Uri;

import androidx.core.content.FileProvider;
import androidx.core.content.pm.PackageInfoCompat;

import com.getcapacitor.JSObject;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;

import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.security.GeneralSecurityException;
import java.security.MessageDigest;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * Updates from the GitHub releases: download() fetches the APK into the cache and checks it, install() hands it to
 * Android's installer, which asks the user and only accepts the same signature.
 */
@CapacitorPlugin(name = "MdUpdate")
public class UpdatePlugin extends Plugin {
    private static final String RELEASES = "https://github.com/NarckI/mdview/releases/download/";
    private static final long MAX_BYTES = 200L * 1024 * 1024;

    private final ExecutorService io = Executors.newSingleThreadExecutor();
    private volatile File ready;

    @Override
    public void load() {
        // Not needed any more once installed. A newer one stays: the user may only have put it off.
        io.execute(() -> {
            File[] files = dir().listFiles();
            if (files != null) for (File f : files) if (!isUpdate(f)) f.delete();
        });
    }

    @Override
    protected void handleOnDestroy() { io.shutdown(); }

    @PluginMethod
    public void download(PluginCall call) {
        String url = call.getString("url", ""), sha256 = call.getString("sha256", "");
        if (!url.startsWith(RELEASES) || url.contains("..") || !sha256.matches("[0-9a-f]{64}")) {
            call.reject("Not an mdview release");
            return;
        }
        io.execute(() -> {
            try {
                ready = null;
                File apk = new File(dir(), sha256 + ".apk");
                if (!apk.isFile() || !sha256.equals(hash(apk))) fetch(url, sha256, apk);
                if (!isUpdate(apk)) {
                    apk.delete();
                    throw new IOException("The download is not a newer mdview");
                }
                ready = apk;
                call.resolve();
            } catch (Exception e) {
                call.reject(e.getMessage() != null ? e.getMessage() : e.toString());
            }
        });
    }

    @PluginMethod
    public void install(PluginCall call) {
        File apk = ready;
        if (apk == null || !apk.isFile()) { call.reject("The update is not downloaded"); return; }
        try {
            Context c = getContext();
            Uri uri = FileProvider.getUriForFile(c, c.getPackageName() + ".fileprovider", apk);
            // Its own task: the installer's "Open" button must outlive this app, which Android stops while updating.
            c.startActivity(new Intent(Intent.ACTION_VIEW)
                .setDataAndType(uri, "application/vnd.android.package-archive")
                .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_ACTIVITY_NEW_TASK));
            call.resolve();
        } catch (Exception e) {
            call.reject("Android's installer could not be opened");
        }
    }

    private File dir() { return new File(getContext().getCacheDir(), "update"); }

    private boolean isUpdate(File apk) {
        try {
            PackageManager pm = getContext().getPackageManager();
            String own = getContext().getPackageName();
            PackageInfo info = pm.getPackageArchiveInfo(apk.getPath(), 0);
            return info != null && own.equals(info.packageName)
                && PackageInfoCompat.getLongVersionCode(info) > PackageInfoCompat.getLongVersionCode(pm.getPackageInfo(own, 0));
        } catch (PackageManager.NameNotFoundException e) {
            return false;
        }
    }

    private void fetch(String url, String sha256, File apk) throws IOException, GeneralSecurityException {
        File dir = dir(), part = new File(dir, "download.part");
        File[] old = dir.listFiles();
        if (old != null) for (File f : old) f.delete();
        if (!dir.isDirectory() && !dir.mkdirs()) throw new IOException("No room for the download");
        HttpURLConnection http = (HttpURLConnection) new URL(url).openConnection();   // follows https redirects only
        try {
            http.setConnectTimeout(20000);
            http.setReadTimeout(30000);
            if (http.getResponseCode() != 200) throw new IOException("GitHub answered " + http.getResponseCode());
            long total = http.getContentLengthLong(), done = 0;
            int shown = -1;
            MessageDigest digest = MessageDigest.getInstance("SHA-256");
            try (InputStream in = http.getInputStream(); OutputStream out = new FileOutputStream(part)) {
                byte[] buf = new byte[65536];
                for (int n; (n = in.read(buf)) > 0; ) {
                    done += n;
                    if (done > MAX_BYTES) throw new IOException("The download is too big");
                    out.write(buf, 0, n);
                    digest.update(buf, 0, n);
                    int percent = total > 0 ? (int) Math.min(100, done * 100 / total) : -1;
                    if (percent != shown) {
                        shown = percent;
                        notifyListeners("progress", new JSObject().put("percent", percent));
                    }
                }
            }
            if (!sha256.equals(hex(digest))) throw new IOException("The download is damaged. Try again.");
            if (!part.renameTo(apk)) throw new IOException("The download could not be stored");
        } finally {
            http.disconnect();
            part.delete();
        }
    }

    private static String hash(File file) throws IOException, GeneralSecurityException {
        MessageDigest digest = MessageDigest.getInstance("SHA-256");
        try (InputStream in = new FileInputStream(file)) {
            byte[] buf = new byte[65536];
            for (int n; (n = in.read(buf)) > 0; ) digest.update(buf, 0, n);
        }
        return hex(digest);
    }

    private static String hex(MessageDigest digest) {
        StringBuilder s = new StringBuilder();
        for (byte b : digest.digest()) s.append(Character.forDigit((b >> 4) & 15, 16)).append(Character.forDigit(b & 15, 16));
        return s.toString();
    }
}
