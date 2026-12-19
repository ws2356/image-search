/*
 * Purpose: Stage granted content URIs privately and expose revocable file handles to the UI.
 * Author: GPT-6 (Codex)
 * Created: 2026-12-05
 */
package net.boldman.snapget.platform;

import android.content.ClipData;
import android.content.Context;
import android.content.Intent;
import android.database.Cursor;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.net.Uri;
import android.provider.OpenableColumns;
import androidx.core.content.FileProvider;
import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.nio.ByteBuffer;
import java.nio.charset.CodingErrorAction;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;

/** Private files survive chooser handoff until safe expiry; never accept paths from JavaScript. */
public final class ShareStore {
    private final Context context;
    private final File directory;
    private final Map<String, File> handles = new LinkedHashMap<>();
    private final Map<String, JsonObject> inbox = new LinkedHashMap<>();
    private final List<String> pendingLinks = new ArrayList<>();
    private String entryError = "";

    public ShareStore(Context context) {
        this.context = context.getApplicationContext();
        directory = new File(context.getCacheDir(), "snapget");
        if (!directory.isDirectory() && !directory.mkdirs()) throw new IllegalStateException("Unable to create share storage");
        pruneExpired();
        java.util.concurrent.Executors.newSingleThreadScheduledExecutor()
            .scheduleAtFixedRate(this::pruneExpired, 1, 1, java.util.concurrent.TimeUnit.HOURS);
    }

    /** Stage granted input and report whether a new outbound payload is ready. */
    @SuppressWarnings("deprecation")
    public boolean accept(Intent intent) {
        List<String> stagedHandles = new ArrayList<>();
        try {
            if (Intent.ACTION_VIEW.equals(intent.getAction())) {
                Uri uri = intent.getData();
                if (uri != null && "https".equals(uri.getScheme()) &&
                    "dl.boldman.net".equals(uri.getHost()) && "/share".equals(uri.getPath())) {
                    synchronized (this) {
                        if (pendingLinks.size() >= 10) throw new IllegalStateException("Too many pending share links. Clear the existing links first.");
                        pendingLinks.add(uri.toString());
                    }
                }
                return false;
            }
            if (!Intent.ACTION_SEND.equals(intent.getAction()) &&
                !Intent.ACTION_SEND_MULTIPLE.equals(intent.getAction())) return false;
            synchronized (this) {
                if (!inbox.isEmpty()) throw new IllegalStateException("Remove the pending item before choosing another.");
            }
            List<Uri> uris = new ArrayList<>();
            if (Intent.ACTION_SEND_MULTIPLE.equals(intent.getAction())) {
                ArrayList<Uri> streams = intent.getParcelableArrayListExtra(Intent.EXTRA_STREAM);
                if (streams != null) uris.addAll(streams);
            } else {
                Uri stream = intent.getParcelableExtra(Intent.EXTRA_STREAM);
                if (stream != null) uris.add(stream);
            }
            if (intent.getClipData() != null) {
                for (int index = 0; index < intent.getClipData().getItemCount(); index++) {
                    Uri uri = intent.getClipData().getItemAt(index).getUri();
                    if (uri != null && !uris.contains(uri)) uris.add(uri);
                }
            }
            if (intent.getData() != null && !uris.contains(intent.getData())) uris.add(intent.getData());
            if (uris.size() > 1) throw new IllegalArgumentException("You can share one item at a time. Choose a single item.");
            CharSequence sharedText = intent.getCharSequenceExtra(Intent.EXTRA_TEXT);
            String text = sharedText == null ? "" : sharedText.toString();
            if (text.length() > 1024 * 1024) throw new IllegalArgumentException("The text is too large to share.");
            JsonObject payload = new JsonObject();
            payload.addProperty("id", UUID.randomUUID().toString());
            JsonArray files = new JsonArray();
            int ignored = 0;
            if (uris.isEmpty() && !text.trim().isEmpty()) {
                payload.addProperty("type", text.matches("(?s)^https?://\\S+$") ? "link" : "text");
                payload.addProperty("text", text);
            } else {
                boolean allImages = true;
                for (Uri uri : uris) {
                    if (!"content".equals(uri.getScheme())) { ignored++; continue; }
                    String mime = context.getContentResolver().getType(uri);
                    if (mime == null) mime = "application/octet-stream";
                    String name = mime.startsWith("image/") ? "image" : "file";
                    try (Cursor cursor = context.getContentResolver().query(uri,
                        new String[]{OpenableColumns.DISPLAY_NAME}, null, null, null)) {
                        if (cursor != null && cursor.moveToFirst()) name = cursor.getString(0);
                    }
                    JsonObject file = stage(uri, name, mime);
                    stagedHandles.add(file.get("handle").getAsString());
                    files.add(file);
                    allImages &= mime.startsWith("image/");
                }
                payload.addProperty("type", allImages ? "image" : "file");
                payload.add(allImages ? "images" : "files", files);
                if (!text.trim().isEmpty()) ignored++;
                if (files.isEmpty()) throw new IllegalArgumentException("No content to share. Choose a photo, video, or file, or copy text first.");
            }
            payload.addProperty("ignored", ignored);
            synchronized (this) {
                if (!inbox.isEmpty()) throw new IllegalStateException("Remove the pending item before choosing another.");
                inbox.put(payload.get("id").getAsString(), payload);
                entryError = "";
            }
            return true;
        } catch (Exception exception) {
            stagedHandles.forEach(this::remove);
            synchronized (this) {
                entryError = exception.getMessage() == null ? "Could not read the shared item. Share it again and allow read access." : exception.getMessage();
            }
            return false;
        }
    }

    public synchronized JsonObject snapshot() {
        JsonObject result = new JsonObject();
        JsonArray entries = new JsonArray();
        inbox.values().forEach(value -> entries.add(value.deepCopy()));
        result.add("inbox", entries);
        JsonArray links = new JsonArray();
        pendingLinks.forEach(links::add);
        result.add("links", links);
        result.addProperty("entryError", entryError);
        return result;
    }

    public synchronized JsonObject payload(String id) {
        JsonObject payload = inbox.get(id);
        if (payload == null) throw new IllegalArgumentException("The shared item is no longer available. Share it again.");
        return payload.deepCopy();
    }

    public synchronized void dismiss(String id) {
        JsonObject payload = inbox.remove(id);
        if (payload != null) {
            entryError = "";
            JsonArray files = payload.has("files") ? payload.getAsJsonArray("files") : payload.getAsJsonArray("images");
            if (files != null) for (JsonElement file : files) {
                remove(file.getAsJsonObject().get("handle").getAsString());
            }
        }
    }

    public synchronized void dismissLink(String link) {
        pendingLinks.remove(link);
    }

    public synchronized void clearError() { entryError = ""; }

    public synchronized String allocate(String filename) throws Exception {
        String handle = UUID.randomUUID().toString();
        String safeName = filename == null ? "file" : filename.replaceAll("[^\\p{L}\\p{N}._ -]", "_");
        safeName = safeName.replaceFirst("^\\.+", "");
        if (safeName.isEmpty() || safeName.equals(".") || safeName.equals("..")) safeName = "file";
        if (safeName.length() > 120) safeName = safeName.substring(safeName.length() - 120);
        File folder = new File(directory, handle);
        if (!folder.mkdir()) throw new IllegalStateException("Unable to create transfer directory");
        handles.put(handle, new File(folder, safeName));
        return handle;
    }

    public synchronized File file(String handle) {
        File file = handles.get(handle);
        if (file == null) throw new IllegalArgumentException("The file is no longer available.");
        return file;
    }

    public synchronized void remove(String handle) {
        File file = handles.remove(handle);
        if (file == null) return;
        file.delete();
        new File(file.getPath() + ".preview.jpg").delete();
        new File(file.getPath() + ".part").delete();
        file.getParentFile().delete();
    }

    /** Release page ownership while allowing chooser recipients to open bytes until expiry. */
    public synchronized void retainForSharing(String handle) {
        handles.remove(handle);
    }

    /** Grant one staged file to the system chooser without exporting a filesystem path. */
    public void shareFile(Context activity, String handle, String mime) {
        Uri uri = FileProvider.getUriForFile(context, context.getPackageName() + ".files", file(handle));
        Intent send = new Intent(Intent.ACTION_SEND).setType(mime);
        send.putExtra(Intent.EXTRA_STREAM, uri);
        send.setClipData(ClipData.newUri(context.getContentResolver(), "SnapGet", uri));
        send.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
        activity.startActivity(Intent.createChooser(send, "Share File"));
    }

    private JsonObject stage(Uri uri, String name, String mime) throws Exception {
        String handle = allocate(name);
        File destination = file(handle);
        boolean success = false;
        try (InputStream input = context.getContentResolver().openInputStream(uri);
             FileOutputStream output = new FileOutputStream(destination)) {
            if (input == null) throw new IllegalStateException("Could not read the shared file.");
            byte[] buffer = new byte[64 * 1024];
            int count;
            while ((count = input.read(buffer)) != -1) {
                if (directory.getUsableSpace() < count + 16L * 1024 * 1024) {
                    throw new IllegalStateException("Not enough storage space.");
                }
                output.write(buffer, 0, count);
            }
            success = true;
        } finally {
            if (!success) remove(handle);
        }
        JsonObject image = new JsonObject();
        image.addProperty("handle", handle);
        image.addProperty("filename", destination.getName());
        image.addProperty("contentType", mime);
        image.addProperty("sizeBytes", destination.length());
        addPreview(image, destination, mime);
        return image;
    }

    private void addPreview(JsonObject metadata, File file, String mime) {
        try {
            if (mime.startsWith("image/")) {
                BitmapFactory.Options options = new BitmapFactory.Options();
                options.inJustDecodeBounds = true;
                BitmapFactory.decodeFile(file.getPath(), options);
                if (options.outWidth <= 0 || options.outHeight <= 0) return;
                options.inSampleSize = 1;
                while (Math.max(options.outWidth, options.outHeight) / options.inSampleSize > 512) options.inSampleSize *= 2;
                options.inJustDecodeBounds = false;
                Bitmap bitmap = BitmapFactory.decodeFile(file.getPath(), options);
                if (bitmap == null) return;
                File preview = new File(file.getPath() + ".preview.jpg");
                try (FileOutputStream output = new FileOutputStream(preview)) {
                    if (bitmap.compress(Bitmap.CompressFormat.JPEG, 85, output)) {
                        metadata.addProperty("previewUrl", FileProvider.getUriForFile(context,
                            context.getPackageName() + ".files", preview).toString());
                    }
                } finally { bitmap.recycle(); }
            } else if ("text/plain".equals(mime) || "text/uri-list".equals(mime) || "application/json".equals(mime)) {
                byte[] bytes = new byte[8192];
                int count;
                try (FileInputStream input = new FileInputStream(file)) { count = input.read(bytes); }
                if (count > 0) {
                    String preview = StandardCharsets.UTF_8.newDecoder().onMalformedInput(CodingErrorAction.REPLACE)
                        .decode(ByteBuffer.wrap(bytes, 0, count)).toString();
                    metadata.addProperty("previewText", preview + (file.length() > count ? "\n…" : ""));
                }
            }
        } catch (Exception ignored) {}
    }

    private synchronized void pruneExpired() {
        File[] folders = directory.listFiles();
        if (folders == null) return;
        long cutoff = System.currentTimeMillis() - 24L * 60 * 60 * 1000;
        for (File folder : folders) {
            if (folder.lastModified() >= cutoff) continue;
            if (handles.values().stream().anyMatch(file -> folder.equals(file.getParentFile()))) continue;
            File[] files = folder.listFiles();
            if (files != null) for (File file : files) file.delete();
            folder.delete();
        }
    }
}
