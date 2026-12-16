package io.github.narcki.mdview;

import android.app.Activity;
import android.content.ContentResolver;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.database.Cursor;
import android.net.Uri;
import android.os.Bundle;
import android.os.CancellationSignal;
import android.os.ParcelFileDescriptor;
import android.print.PageRange;
import android.print.PrintAttributes;
import android.print.PrintDocumentAdapter;
import android.print.PrintManager;
import android.provider.OpenableColumns;

import androidx.activity.result.ActivityResult;

import com.getcapacitor.JSObject;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.ActivityCallback;
import com.getcapacitor.annotation.CapacitorPlugin;

import java.io.ByteArrayOutputStream;
import java.io.FileNotFoundException;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.atomic.AtomicBoolean;

/**
 * Files for the web UI (src/files.js), through the Storage Access Framework:
 * pick / read / write / saveAs on content:// URIs, files sent by "Open with" or "Share", openUrl.
 * Files picked or saved here keep read+write access across restarts (persisted URI permission),
 * so the recent list can reopen them; files from "Open with" usually only have access until the app closes.
 */
@CapacitorPlugin(name = "MdFile")
public class MdFilePlugin extends Plugin {
    private static final long MAX_BYTES = 20L * 1024 * 1024;
    private static final String CONSUMED = "io.github.narcki.mdview.CONSUMED";
    private static final String[] MIME_TYPES = {
        "text/markdown", "text/x-markdown", "text/plain", "text/*", "application/octet-stream"
    };

    private final ExecutorService io = Executors.newSingleThreadExecutor();
    private final Object lock = new Object();
    private JSObject pending;      // file from an intent that arrived before the page asked for it
    private boolean pageReady;     // the page called launchFile(): later intents go out as events

    // ---------- intents: "Open with" (VIEW) and "Share" (SEND) ----------
    @Override
    protected void handleOnNewIntent(Intent intent) {
        if (intent == null || intent.getBooleanExtra(CONSUMED, false)) return;
        String action = intent.getAction();
        if (!Intent.ACTION_VIEW.equals(action) && !Intent.ACTION_SEND.equals(action)) return;
        intent.putExtra(CONSUMED, true);   // not again when the activity is recreated
        io.execute(() -> {
            JSObject file = fileFromIntent(intent);
            if (file == null) return;
            synchronized (lock) {
                if (!pageReady) { pending = file; return; }
            }
            notifyListeners("fileOpened", file, true);
        });
    }

    private JSObject fileFromIntent(Intent intent) {
        try {
            Uri uri = null;
            if (Intent.ACTION_VIEW.equals(intent.getAction())) {
                uri = intent.getData();
            } else {
                Object stream = intent.getParcelableExtra(Intent.EXTRA_STREAM);
                if (stream instanceof Uri) uri = (Uri) stream;
                if (uri == null) {
                    CharSequence text = intent.getCharSequenceExtra(Intent.EXTRA_TEXT);
                    if (text == null) return null;
                    String subject = intent.getStringExtra(Intent.EXTRA_SUBJECT);
                    JSObject o = new JSObject();
                    o.put("name", safeName(subject));
                    o.put("text", text.toString());
                    o.put("writable", false);
                    o.put("persisted", false);
                    return o;
                }
            }
            if (uri == null) return null;
            if ("file".equals(uri.getScheme())) {
                return error("This app sent a file:// link, which Android doesn't let other apps read. Open it with ☰ → Open instead.");
            }
            boolean persisted = false;
            int flags = intent.getFlags() & (Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_GRANT_WRITE_URI_PERMISSION);
            if ((intent.getFlags() & Intent.FLAG_GRANT_PERSISTABLE_URI_PERMISSION) != 0) {
                try {
                    getContext().getContentResolver().takePersistableUriPermission(uri, flags);
                    persisted = true;
                } catch (SecurityException ignored) { }
            }
            JSObject o = readFile(uri);
            o.put("persisted", persisted);
            return o;
        } catch (Exception e) {
            return error(message(e));
        }
    }

    @PluginMethod
    public void launchFile(PluginCall call) {
        JSObject file;
        synchronized (lock) {
            pageReady = true;
            file = pending;
            pending = null;
        }
        call.resolve(file != null ? file : new JSObject());
    }

    // ---------- open ----------
    @PluginMethod
    public void pick(PluginCall call) {
        Intent i = new Intent(Intent.ACTION_OPEN_DOCUMENT);
        i.addCategory(Intent.CATEGORY_OPENABLE);
        i.setType("*/*");
        i.putExtra(Intent.EXTRA_MIME_TYPES, MIME_TYPES);
        i.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_GRANT_WRITE_URI_PERMISSION
            | Intent.FLAG_GRANT_PERSISTABLE_URI_PERMISSION);
        startActivityForResult(call, i, "picked");
    }

    @ActivityCallback
    private void picked(PluginCall call, ActivityResult result) {
        if (call == null) return;
        Uri uri = resultUri(result);
        if (uri == null) { call.reject("cancelled"); return; }
        boolean persisted = persist(uri, result.getData().getFlags());
        io.execute(() -> {
            try {
                JSObject o = readFile(uri);
                o.put("persisted", persisted);
                call.resolve(o);
            } catch (Exception e) {
                call.reject(message(e));
            }
        });
    }

    @PluginMethod
    public void read(PluginCall call) {
        String s = call.getString("uri");
        if (s == null) { call.reject("No file given"); return; }
        io.execute(() -> {
            try {
                JSObject o = readFile(Uri.parse(s));
                o.put("persisted", true);
                call.resolve(o);
            } catch (Exception e) {
                call.reject(message(e));
            }
        });
    }

    // ---------- save ----------
    @PluginMethod
    public void write(PluginCall call) {
        String s = call.getString("uri");
        String text = call.getString("text", "");
        if (s == null) { call.reject("No file given"); return; }
        io.execute(() -> {
            try {
                writeFile(Uri.parse(s), text);
                call.resolve();
            } catch (Exception e) {
                call.reject(message(e));
            }
        });
    }

    @PluginMethod
    public void saveAs(PluginCall call) {
        Intent i = new Intent(Intent.ACTION_CREATE_DOCUMENT);
        i.addCategory(Intent.CATEGORY_OPENABLE);
        i.setType("text/markdown");
        i.putExtra(Intent.EXTRA_TITLE, safeName(call.getString("name")));
        startActivityForResult(call, i, "created");
    }

    @ActivityCallback
    private void created(PluginCall call, ActivityResult result) {
        if (call == null) return;
        Uri uri = resultUri(result);
        if (uri == null) { call.reject("cancelled"); return; }
        persist(uri, result.getData().getFlags());
        String text = call.getString("text", "");
        io.execute(() -> {
            try {
                writeFile(uri, text);
                JSObject o = new JSObject();
                o.put("uri", uri.toString());
                o.put("name", displayName(uri));
                o.put("writable", true);
                o.put("persisted", true);
                call.resolve(o);
            } catch (Exception e) {
                call.reject(message(e));
            }
        });
    }

    // ---------- misc ----------
    @PluginMethod
    public void release(PluginCall call) {
        String s = call.getString("uri");
        if (s != null) {
            try {
                getContext().getContentResolver().releasePersistableUriPermission(Uri.parse(s),
                    Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_GRANT_WRITE_URI_PERMISSION);
            } catch (Exception ignored) { }
        }
        call.resolve();
    }

    @PluginMethod
    public void print(PluginCall call) {
        Activity activity = getActivity();
        activity.runOnUiThread(() -> {
            PrintManager manager = (PrintManager) activity.getSystemService(Context.PRINT_SERVICE);
            if (manager == null) {
                call.reject("Printing is unavailable on this device");
                return;
            }
            String name = call.getString("name", "").trim();
            int dot = name.lastIndexOf('.');
            String jobName = dot > 0 ? name.substring(0, dot).trim() : name;
            if (jobName.isEmpty()) jobName = "mdview";
            PrintDocumentAdapter adapter = bridge.getWebView().createPrintDocumentAdapter(jobName);
            // Android lays out the WebView after print() returns. Keep Mermaid in the light
            // theme until the print UI finishes, including when the user cancels.
            AtomicBoolean settled = new AtomicBoolean();
            PrintDocumentAdapter wrapper = new PrintDocumentAdapter() {
                @Override
                public void onStart() {
                    adapter.onStart();
                }

                @Override
                public void onLayout(PrintAttributes oldAttributes, PrintAttributes newAttributes,
                        CancellationSignal cancellationSignal, LayoutResultCallback callback, Bundle extras) {
                    adapter.onLayout(oldAttributes, newAttributes, cancellationSignal, callback, extras);
                }

                @Override
                public void onWrite(PageRange[] pages, ParcelFileDescriptor destination,
                        CancellationSignal cancellationSignal, WriteResultCallback callback) {
                    adapter.onWrite(pages, destination, cancellationSignal, callback);
                }

                @Override
                public void onFinish() {
                    if (!settled.compareAndSet(false, true)) return;
                    try {
                        adapter.onFinish();
                    } finally {
                        call.resolve();
                    }
                }
            };
            try {
                manager.print(jobName, wrapper, new PrintAttributes.Builder().build());
            } catch (Exception e) {
                if (settled.compareAndSet(false, true)) call.reject(message(e));
            }
        });
    }

    @PluginMethod
    public void openUrl(PluginCall call) {
        String url = call.getString("url");
        if (url == null || !url.matches("(?i)^(https?|mailto|tel):.*")) { call.reject("Not a web link"); return; }
        try {
            Intent i = new Intent(Intent.ACTION_VIEW, Uri.parse(url));
            i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            getContext().startActivity(i);
            call.resolve();
        } catch (Exception e) {
            call.reject("No app can open this link");
        }
    }

    // ---------- helpers ----------
    private static Uri resultUri(ActivityResult result) {
        if (result.getResultCode() != Activity.RESULT_OK || result.getData() == null) return null;
        return result.getData().getData();
    }

    private boolean persist(Uri uri, int resultFlags) {
        ContentResolver cr = getContext().getContentResolver();
        int rw = Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_GRANT_WRITE_URI_PERMISSION;
        try { cr.takePersistableUriPermission(uri, rw); return true; } catch (SecurityException ignored) { }
        try { cr.takePersistableUriPermission(uri, Intent.FLAG_GRANT_READ_URI_PERMISSION); return true; }
        catch (SecurityException ignored) { return false; }
    }

    private JSObject readFile(Uri uri) throws IOException {
        ContentResolver cr = getContext().getContentResolver();
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        try (InputStream in = cr.openInputStream(uri)) {
            if (in == null) throw new IOException("The file could not be opened");
            byte[] buf = new byte[65536];
            int n;
            long total = 0;
            while ((n = in.read(buf)) > 0) {
                total += n;
                if (total > MAX_BYTES) throw new IOException("The file is bigger than 20 MB");
                out.write(buf, 0, n);
            }
        }
        String text = new String(out.toByteArray(), StandardCharsets.UTF_8);
        if (text.startsWith("﻿")) text = text.substring(1);
        JSObject o = new JSObject();
        o.put("uri", uri.toString());
        o.put("name", displayName(uri));
        o.put("text", text);
        o.put("writable", canWrite(uri));
        return o;
    }

    private void writeFile(Uri uri, String text) throws IOException {
        ContentResolver cr = getContext().getContentResolver();
        byte[] bytes = text.getBytes(StandardCharsets.UTF_8);
        IOException last = null;
        // "wt" truncates; some providers only know "w" (which then may not truncate, so it is the last try).
        for (String mode : new String[] {"wt", "rwt", "w"}) {
            try (OutputStream os = cr.openOutputStream(uri, mode)) {
                if (os == null) throw new IOException("The file could not be written");
                os.write(bytes);
                os.flush();
                return;
            } catch (FileNotFoundException | IllegalArgumentException | UnsupportedOperationException e) {
                last = new IOException(e.getMessage() != null ? e.getMessage() : "not writable", e);
            } catch (SecurityException e) {
                throw new IOException("no permission to change this file", e);
            }
        }
        throw last != null ? last : new IOException("not writable");
    }

    private boolean canWrite(Uri uri) {
        Context c = getContext();
        return c.checkCallingOrSelfUriPermission(uri, Intent.FLAG_GRANT_WRITE_URI_PERMISSION)
            == PackageManager.PERMISSION_GRANTED;
    }

    private String displayName(Uri uri) {
        try (Cursor cur = getContext().getContentResolver().query(uri,
                new String[] {OpenableColumns.DISPLAY_NAME}, null, null, null)) {
            if (cur != null && cur.moveToFirst() && !cur.isNull(0)) return cur.getString(0);
        } catch (Exception ignored) { }
        String last = uri.getLastPathSegment();
        if (last == null) return "untitled.md";
        int slash = last.lastIndexOf('/');
        return slash >= 0 ? last.substring(slash + 1) : last;
    }

    private static String safeName(String name) {
        String n = name == null ? "" : name.replaceAll("[\\\\/:*?\"<>|\\n\\r]", " ").trim();
        if (n.isEmpty()) n = "untitled";
        if (!n.toLowerCase().matches(".*\\.(md|markdown|mdown|mkd|txt)$")) n += ".md";
        return n;
    }

    private static JSObject error(String msg) {
        JSObject o = new JSObject();
        o.put("error", msg);
        return o;
    }

    private static String message(Exception e) {
        String m = e.getMessage();
        return m == null || m.isEmpty() ? e.getClass().getSimpleName() : m;
    }
}
