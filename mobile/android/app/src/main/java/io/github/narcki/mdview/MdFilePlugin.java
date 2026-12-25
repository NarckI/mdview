package io.github.narcki.mdview;

import android.app.Activity;
import android.content.ClipData;
import android.content.SharedPreferences;
import android.content.ContentResolver;
import android.content.Context;
import android.content.Intent;
import android.content.UriPermission;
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
import android.provider.DocumentsContract;
import android.provider.DocumentsContract.Document;
import android.util.Base64;

import androidx.activity.result.ActivityResult;
import androidx.core.content.FileProvider;

import com.getcapacitor.JSArray;
import com.getcapacitor.JSObject;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.ActivityCallback;
import com.getcapacitor.annotation.CapacitorPlugin;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.FileNotFoundException;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.nio.charset.CharacterCodingException;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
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
    static final String CONSUMED = "io.github.narcki.mdview.CONSUMED";
    private static final String[] MIME_TYPES = {
        "text/markdown", "text/x-markdown", "text/plain", "text/*", "application/octet-stream"
    };

    private final ExecutorService io = Executors.newSingleThreadExecutor();
    private final Object lock = new Object();
    private JSObject pending;      // file from an intent that arrived before the page asked for it
    private Intent pendingIntent;  // that intent
    private Intent seen;           // the last intent taken: the first one comes twice
    private boolean pageReady;     // the page called launchFile(): later intents go out as events
    private JSObject pendingAnswer; // of the file picker, for a page that did not ask it, see answer()
    private volatile Bundle openPicker;     // the saved call of a picker that was opened from an earlier screen
    static Intent newest;          // the last intent taken in this process, see MainActivity

    // ---------- intents: "Open with" (VIEW, EDIT) and "Share" (SEND) ----------
    @Override
    protected void handleOnNewIntent(Intent intent) {
        if (intent == null || intent == seen || intent.getBooleanExtra(CONSUMED, false)) return;
        String action = intent.getAction();
        if (!opensFile(action) && !Intent.ACTION_SEND.equals(action)) return;
        seen = newest = intent;
        getActivity().setIntent(intent);   // if the activity is recreated before the page has the file, the new one gets it
        io.execute(() -> {
            JSObject file = fileFromIntent(intent);
            if (file == null) return;
            synchronized (lock) {
                if (!pageReady) { pending = file; pendingIntent = intent; return; }
            }
            intent.putExtra(CONSUMED, true);
            notifyListeners("fileOpened", file, true);
        });
    }

    private static boolean opensFile(String action) {
        return Intent.ACTION_VIEW.equals(action) || Intent.ACTION_EDIT.equals(action);
    }

    private JSObject fileFromIntent(Intent intent) {
        try {
            Uri uri = null;
            if (opensFile(intent.getAction())) {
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
        // Queue behind fileFromIntent so a slow launch intent wins over crash restoration.
        io.execute(() -> {
            JSObject file, answer;
            synchronized (lock) {
                pageReady = true;
                file = pending;
                answer = pendingAnswer;
                pendingAnswer = null;
                // Not again when the activity is recreated. Only now: Android can recreate it before the page has asked
                // (seen just after an installation), and then the new one has to take the file.
                if (pendingIntent != null) pendingIntent.putExtra(CONSUMED, true);
                pending = null;
                pendingIntent = null;
            }
            if (file == null) file = new JSObject();
            if (answer != null) file.put("answer", answer);
            call.resolve(file);
        });
    }

    // ---------- answers of the file picker ----------
    // When Android makes the screen anew behind the picker, the page that asked is gone. Capacitor then runs the callback with
    // a new call made from the saved options, and its answer reaches nobody. The new page gets it instead, with what was
    // asked: from launchFile or as an event. Call it on io.
    private void answer(PluginCall call, JSObject result) {
        if (!PluginCall.CALLBACK_ID_DANGLING.equals(call.getCallbackId())) {
            if (result.has("error")) call.reject(result.getString("error")); else call.resolve(result);
            return;
        }
        openPicker = null;
        result.put("method", call.getMethodName());
        result.put("options", call.getData());
        synchronized (lock) {
            if (!pageReady) { pendingAnswer = result; return; }
        }
        notifyListeners("pickerAnswer", result, true);
    }

    // Capacitor only saves the call of this very screen: a second new screen behind the same picker would lose it.
    @Override
    protected void restoreState(Bundle state) { openPicker = state; }

    @Override
    protected Bundle saveInstanceState() {
        Bundle own = super.saveInstanceState();
        return own != null ? own : openPicker;
    }

    @PluginMethod
    public void takeCrashNotice(PluginCall call) {
        SharedPreferences prefs = getContext().getSharedPreferences(MainActivity.RECOVERY, Context.MODE_PRIVATE);
        JSObject result = new JSObject();
        result.put("crashed", prefs.getBoolean("didCrash", false));
        result.put("recreated", ((MainActivity) getActivity()).recreated);
        prefs.edit().remove("didCrash").apply();
        call.resolve(result);
    }

    @PluginMethod
    public void share(PluginCall call) {
        String text = call.getString("text", "");
        boolean asFile = call.getBoolean("asFile", false);
        // Intent strings are parcelled as UTF-16.
        if (!asFile && text.length() > 250 * 1024) {
            call.reject("Too much text to send. Share as a Markdown file instead.");
            return;
        }
        io.execute(() -> {
            try {
                Intent send = new Intent(Intent.ACTION_SEND);
                if (asFile) {
                    String name = call.getString("name", "");
                    if (name.isEmpty() || name.length() > 100 || name.equals(".") || name.equals("..")
                            || name.contains("/") || name.contains("\\") || name.matches(".*\\p{Cc}.*")) {
                        call.reject("Invalid share file name");
                        return;
                    }
                    Context ctx = getContext();
                    Uri uri = shareFile(ctx, name, text);
                    send.setType(call.getString("mime", "text/markdown"));
                    send.putExtra(Intent.EXTRA_SUBJECT, name);
                    send.putExtra(Intent.EXTRA_STREAM, uri);
                    send.setClipData(ClipData.newRawUri(name, uri));
                    send.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
                } else {
                    send.setType("text/plain");
                    send.putExtra(Intent.EXTRA_TEXT, text);
                }
                Activity activity = getActivity();
                activity.runOnUiThread(() -> {
                    try {
                        activity.startActivity(Intent.createChooser(send, null));
                        call.resolve();
                    } catch (Exception e) { call.reject(message(e)); }
                });
            } catch (Exception e) { call.reject(message(e)); }
        });
    }

    private Uri shareFile(Context ctx, String name, String text) throws IOException {
        File dir = new File(ctx.getCacheDir(), "share");
        if (!dir.mkdirs() && !dir.isDirectory()) throw new IOException("Cannot create share folder");
        deleteOld(dir.listFiles());
        File file = new File(dir, name);
        try (FileOutputStream out = new FileOutputStream(file)) {
            out.write(text.getBytes(StandardCharsets.UTF_8));
        }
        return FileProvider.getUriForFile(ctx, ctx.getPackageName() + ".fileprovider", file);
    }

    private static void deleteOld(File[] files) {
        long cutoff = System.currentTimeMillis() - 86400000L;
        if (files == null) return;
        for (File old : files) {
            if (old.isFile() && old.lastModified() < cutoff) old.delete();
        }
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
                answer(call, o);
            } catch (Exception e) {
                answer(call, error(message(e)));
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

    // ---------- folder grants and display-name paths ----------
    @PluginMethod
    public void openFolder(PluginCall call) {
        Intent intent = new Intent(Intent.ACTION_OPEN_DOCUMENT_TREE);
        intent.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_GRANT_WRITE_URI_PERMISSION
            | Intent.FLAG_GRANT_PERSISTABLE_URI_PERMISSION | Intent.FLAG_GRANT_PREFIX_URI_PERMISSION);
        startActivityForResult(call, intent, "folderPicked");
    }

    private JSObject folderInfo(Uri tree) {
        Uri root = DocumentsContract.buildDocumentUriUsingTree(tree, DocumentsContract.getTreeDocumentId(tree));
        return new JSObject().put("tree", tree.toString()).put("name", displayName(root));
    }

    @ActivityCallback
    private void folderPicked(PluginCall call, ActivityResult result) {
        if (call == null) return;
        Uri tree = resultUri(result);
        if (tree == null) { call.reject("cancelled"); return; }
        io.execute(() -> {
            try {
                if (!persist(tree, result.getData().getFlags())) throw new IOException("Cannot keep folder access");
                answer(call, folderInfo(tree));
            } catch (Exception e) { answer(call, error(message(e))); }
        });
    }

    private List<Uri> grantedTrees() {
        List<Uri> trees = new ArrayList<>();
        for (UriPermission grant : getContext().getContentResolver().getPersistedUriPermissions()) {
            Uri uri = grant.getUri();
            if (grant.isReadPermission() && DocumentsContract.isTreeUri(uri)
                    && uri.getPathSegments().size() == 2) trees.add(uri);
        }
        return trees;
    }

    @PluginMethod
    public void folders(PluginCall call) {
        io.execute(() -> {
            try {
                JSArray folders = new JSArray();
                for (Uri tree : grantedTrees()) folders.put(folderInfo(tree));
                call.resolve(new JSObject().put("folders", folders));
            } catch (Exception e) { call.reject(message(e)); }
        });
    }

    private static String segment(Object value) throws IOException {
        if (!(value instanceof String)) throw new IOException("Invalid path");
        String name = (String) value;
        if (name.isEmpty() || name.equals(".") || name.equals("..") || name.contains("/"))
            throw new IOException("Invalid path");
        return name;
    }

    @PluginMethod
    public void locate(PluginCall call) {
        io.execute(() -> {
            try {
                Uri uri = Uri.parse(call.getString("uri"));
                String id = DocumentsContract.getDocumentId(uri);
                // A new grant can overlap an older one. Check the selected tree specifically.
                String selected = call.getString("tree");
                for (Uri tree : grantedTrees()) {
                    if (selected != null && !selected.equals(tree.toString())) continue;
                    if (!tree.getAuthority().equals(uri.getAuthority())) continue;
                    String treeId = DocumentsContract.getTreeDocumentId(tree);
                    // A storage root ("primary:") has children like "primary:Notes/a.md": no extra slash.
                    String prefix = treeId.endsWith(":") || treeId.endsWith("/") ? treeId : treeId + "/";
                    if (!id.startsWith(prefix)) continue;
                    JSArray path = new JSArray();
                    for (String part : id.substring(prefix.length()).split("/", -1)) path.put(segment(part));
                    call.resolve(new JSObject().put("tree", tree.toString()).put("path", path));
                    return;
                }
            } catch (Exception ignored) { }
            call.resolve(new JSObject());
        });
    }

    private static class Entry {
        final String id, name;
        final boolean dir;
        final long size;

        Entry(String id, String name, boolean dir, long size) {
            this.id = id;
            this.name = name;
            this.dir = dir;
            this.size = size;
        }
    }

    private List<Entry> children(Uri tree, String id) throws IOException {
        Uri uri = DocumentsContract.buildChildDocumentsUriUsingTree(tree, id);
        String[] columns = { Document.COLUMN_DOCUMENT_ID, Document.COLUMN_DISPLAY_NAME,
            Document.COLUMN_MIME_TYPE, Document.COLUMN_SIZE };
        List<Entry> entries = new ArrayList<>();
        try (Cursor cur = getContext().getContentResolver().query(uri, columns, null, null, null)) {
            if (cur == null) throw new IOException("Cannot list folder");
            while (cur.moveToNext()) {
                if (cur.isNull(0) || cur.isNull(1)) continue;
                entries.add(new Entry(cur.getString(0), cur.getString(1),
                    Document.MIME_TYPE_DIR.equals(cur.getString(2)), cur.isNull(3) ? 0 : cur.getLong(3)));
            }
        }
        return entries;
    }

    private Entry walk(Uri tree, JSArray path) throws IOException {
        if (path == null) throw new IOException("Invalid path");
        Entry current = new Entry(DocumentsContract.getTreeDocumentId(tree), "", true, 0);
        for (int i = 0; i < path.length(); i++) {
            String name = segment(path.opt(i));
            if (!current.dir) throw new IOException("Not found");
            Entry match = null;
            for (Entry child : children(tree, current.id)) {
                if (name.equals(child.name)) { match = child; break; }
            }
            if (match == null) throw new IOException("Not found");
            current = match;
        }
        return current;
    }

    @PluginMethod
    public void listFolder(PluginCall call) {
        io.execute(() -> {
            try {
                Uri tree = Uri.parse(call.getString("tree"));
                // A search through the tree gives the id from the parent's list, or each folder would be found from the root.
                String id = call.getString("id");
                Entry folder = id != null ? new Entry(id, "", true, 0) : walk(tree, call.getArray("path"));
                if (!folder.dir) throw new IOException("Not found");
                List<Entry> items = children(tree, folder.id);
                items.sort((a, b) -> a.dir == b.dir ? a.name.compareToIgnoreCase(b.name) : a.dir ? -1 : 1);
                JSArray entries = new JSArray();
                for (Entry item : items) {
                    if (item.name.startsWith(".") || (!item.dir && !item.name.matches("(?i).*\\.(md|markdown|mdown|mkd|txt)$"))) continue;
                    entries.put(new JSObject().put("name", item.name).put("dir", item.dir).put("size", item.size).put("id", item.id));
                }
                call.resolve(new JSObject().put("entries", entries));
            } catch (Exception e) { call.reject(message(e)); }
        });
    }

    @PluginMethod
    public void readPath(PluginCall call) { readFromTree(call, false); }

    @PluginMethod
    public void readImage(PluginCall call) { readFromTree(call, true); }

    private void readFromTree(PluginCall call, boolean image) {
        io.execute(() -> {
            try {
                Uri tree = Uri.parse(call.getString("tree"));
                // A search gives the id from the folder's list: finding a file by name lists every folder above it, whole.
                String id = image ? null : call.getString("id");
                Entry file = id != null ? new Entry(id, "", false, 0) : walk(tree, call.getArray("path"));
                if (file.dir) throw new IOException("Not found");
                Uri uri = DocumentsContract.buildDocumentUriUsingTree(tree, file.id);
                if (!image) {
                    call.resolve(readFile(uri).put("persisted", true));
                    return;
                }
                if (!file.name.matches("(?i).*\\.(png|jpe?g|gif|webp|svg|bmp)$"))
                    throw new IOException("Unsupported image");
                String ext = file.name.substring(file.name.lastIndexOf('.') + 1).toLowerCase(Locale.ROOT);
                String mime = "image/" + (ext.equals("jpg") ? "jpeg" : ext.equals("svg") ? "svg+xml" : ext);
                String data = Base64.encodeToString(readBytes(uri, 10), Base64.NO_WRAP);
                call.resolve(new JSObject().put("data", data).put("mime", mime));
            } catch (Exception e) { call.reject(message(e)); }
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
                writeFile(Uri.parse(s), encode(text, call.getString("encoding", "")));
                call.resolve();
            } catch (Exception e) {
                call.reject(message(e));
            }
        });
    }

    // Each Save As has a file of its own: with one for all, a second one could change the text of a first that is still written.
    private File copyText(PluginCall call) { return new File(getContext().getCacheDir(), call.getString("copy", "save-as.txt")); }

    @PluginMethod
    public void saveAs(PluginCall call) {
        // The data of a waiting call is put in the activity's saved state (twice), and more than 1 MB there crashes
        // the app as soon as the file picker covers it. So the text waits in a file.
        deleteOld(getContext().getCacheDir().listFiles((dir, name) -> name.startsWith("save-as")));
        call.getData().put("copy", "save-as-" + System.currentTimeMillis() + ".txt");
        try (FileOutputStream out = new FileOutputStream(copyText(call))) {
            out.write(call.getString("text", "").getBytes(StandardCharsets.UTF_8));
        } catch (Exception e) { call.reject(message(e)); return; }
        call.getData().remove("text");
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
        if (uri == null) { copyText(call).delete(); call.reject("cancelled"); return; }
        persist(uri, result.getData().getFlags());
        io.execute(() -> {
            try {
                writeFile(uri, readBytes(Uri.fromFile(copyText(call)), 200));
                copyText(call).delete();
                JSObject o = new JSObject();
                o.put("uri", uri.toString());
                o.put("name", displayName(uri));
                o.put("writable", true);
                o.put("persisted", true);
                answer(call, o);
            } catch (Exception e) {
                answer(call, error(message(e)));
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

    private byte[] readBytes(Uri uri, int limitMB) throws IOException {
        ContentResolver cr = getContext().getContentResolver();
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        try (InputStream in = cr.openInputStream(uri)) {
            if (in == null) throw new IOException("The file could not be opened");
            byte[] buf = new byte[65536];
            int n;
            long total = 0;
            while ((n = in.read(buf)) > 0) {
                total += n;
                if (total > limitMB * 1024L * 1024) throw new IOException("The file is bigger than " + limitMB + " MB");
                out.write(buf, 0, n);
            }
        }
        return out.toByteArray();
    }

    private JSObject readFile(Uri uri) throws IOException {
        TextFormat file = TextFormat.decode(readBytes(uri, 20));
        JSObject o = new JSObject();
        o.put("uri", uri.toString());
        o.put("name", displayName(uri));
        o.put("text", file.text);
        o.put("encoding", file.encoding);
        o.put("writable", canWrite(uri));
        return o;
    }

    private static byte[] encode(String text, String encoding) throws IOException {
        try {
            return TextFormat.encode(text, encoding);
        } catch (CharacterCodingException e) {
            throw new IOException("it is a " + encoding + " file, which has no place for some of these characters", e);
        }
    }

    private void writeFile(Uri uri, byte[] bytes) throws IOException {
        ContentResolver cr = getContext().getContentResolver();
        IOException last = null;
        // "wt" truncates; some providers only know "w", which may leave the end of a longer old file: cut that off.
        for (String mode : new String[] {"wt", "rwt", "w"}) {
            try (OutputStream os = cr.openOutputStream(uri, mode)) {
                if (os == null) throw new IOException("The file could not be written");
                os.write(bytes);
                os.flush();
                if (mode.equals("w") && os instanceof FileOutputStream) {
                    try { ((FileOutputStream) os).getChannel().truncate(bytes.length); }
                    catch (IOException ignored) { }   // a pipe has no length to cut
                }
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
