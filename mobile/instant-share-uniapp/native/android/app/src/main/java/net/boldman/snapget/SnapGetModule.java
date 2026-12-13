/*
 * Purpose: Adapt the native session controller to an explicit uni-app request and event channel.
 * Author: GPT-6 (Codex)
 * Created: 2026-12-05
 */
package net.boldman.snapget;

import android.app.Activity;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Context;
import android.content.Intent;
import android.net.Uri;
import android.os.Build;
import android.provider.MediaStore;
import android.text.Html;
import androidx.core.content.FileProvider;
import com.alibaba.fastjson.JSON;
import com.alibaba.fastjson.JSONObject;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import io.dcloud.feature.uniapp.annotation.UniJSMethod;
import io.dcloud.feature.uniapp.bridge.UniJSCallback;
import io.dcloud.feature.uniapp.common.UniModule;
import java.util.function.Consumer;
import net.boldman.snapget.platform.SessionController;
import net.boldman.snapget.protocol.ProtocolException;

/** Keys and filesystem paths never cross this adapter into the DOM page. */
public final class SnapGetModule extends UniModule {
    private static final int CONTENT_REQUEST = 4821;
    private Consumer<JsonObject> subscription;
    private SessionController controller;
    private UniJSCallback pickerCallback;

    @UniJSMethod(uiThread = false)
    public void subscribe(UniJSCallback callback) {
        try {
            ensureController();
            releaseSubscription();
            subscription = event -> callback.invokeAndKeepAlive(JSON.parseObject(event.toString()));
            controller.subscribe(subscription);
        } catch (Exception exception) {
            callback.invoke(error(exception));
        }
    }

    @UniJSMethod(uiThread = false)
    public void unsubscribe() { releaseSubscription(); }

    @UniJSMethod(uiThread = false)
    public void request(JSONObject request, UniJSCallback callback) {
        try {
            ensureController();
            String method = request.getString("method");
            JsonObject params = JsonParser.parseString(request.getJSONObject("params").toJSONString()).getAsJsonObject();
            if ("status".equals(method)) {
                JsonObject status = new JsonObject();
                status.addProperty("available", true);
                status.addProperty("platform", "android");
                status.addProperty("message", "Android sharing is connected.");
                success(callback, status);
            } else if ("selectContent".equals(method)) {
                Activity activity = (Activity) mUniSDKInstance.getContext();
                activity.runOnUiThread(() -> {
                    try { selectContent(activity, SessionController.required(params, "source"), callback); }
                    catch (Exception exception) { callback.invoke(error(exception)); }
                });
            } else if ("openLink".equals(method) || "copyItem".equals(method) ||
                "shareItem".equals(method) || "previewItem".equals(method)) {
                Activity activity = (Activity) mUniSDKInstance.getContext();
                activity.runOnUiThread(() -> {
                    try { success(callback, resultAction(activity, method, params)); }
                    catch (Exception exception) { callback.invoke(error(exception)); }
                });
            } else {
                controller.request(method, params, result -> success(callback, result),
                    exception -> callback.invoke(error(exception)));
            }
        } catch (Exception exception) {
            callback.invoke(error(exception));
        }
    }

    private void selectContent(Activity activity, String source, UniJSCallback callback) {
        if (pickerCallback != null) throw new IllegalStateException("Finish choosing the current item first.");
        if (!controller.shares.snapshot().getAsJsonArray("inbox").isEmpty()) {
            throw new IllegalStateException("Remove the pending item before choosing another.");
        }
        if ("clipboard".equals(source)) {
            ClipboardManager clipboard = (ClipboardManager) activity.getSystemService(Context.CLIPBOARD_SERVICE);
            ClipData clip = clipboard.getPrimaryClip();
            if (clip == null || clip.getItemCount() == 0) throw new IllegalArgumentException("The clipboard is empty. Copy something first.");
            Intent input = new Intent(Intent.ACTION_SEND);
            input.setClipData(clip);
            CharSequence text = clip.getItemAt(0).getText();
            if (text != null) input.putExtra(Intent.EXTRA_TEXT, text);
            controller.accept(input, result -> success(callback, result), exception -> callback.invoke(error(exception)));
            return;
        }
        boolean fromAlbum = "photos".equals(source);
        if (!fromAlbum && !"files".equals(source)) throw new IllegalArgumentException("Unknown content source.");
        Intent picker;
        if (fromAlbum && Build.VERSION.SDK_INT >= 33) {
            picker = new Intent(MediaStore.ACTION_PICK_IMAGES);
        } else {
            picker = new Intent(Intent.ACTION_OPEN_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE)
                .setType("*/*").putExtra(Intent.EXTRA_ALLOW_MULTIPLE, false);
            if (fromAlbum) {
                picker.putExtra(Intent.EXTRA_MIME_TYPES, new String[] {"image/*", "video/*"});
            }
        }
        activity.startActivityForResult(picker, CONTENT_REQUEST);
        pickerCallback = callback;
    }

    @Override
    public void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (requestCode != CONTENT_REQUEST || pickerCallback == null) return;
        UniJSCallback callback = pickerCallback;
        pickerCallback = null;
        if (resultCode != Activity.RESULT_OK || data == null) {
            success(callback, controller.snapshot());
            return;
        }
        Intent input = new Intent(data).setAction(Intent.ACTION_SEND);
        controller.accept(input, result -> success(callback, result), exception -> callback.invoke(error(exception)));
    }

    @Override
    public void onActivityDestroy() {
        if (pickerCallback != null) {
            pickerCallback.invoke(error(new IllegalStateException("The picker closed. Try again.")));
            pickerCallback = null;
        }
        releaseSubscription();
        super.onActivityDestroy();
    }

    private JsonObject resultAction(Activity activity, String method, JsonObject params) throws Exception {
        if ("openLink".equals(method)) {
            Uri uri = Uri.parse(SessionController.required(params, "url"));
            if (!("https".equals(uri.getScheme()) || "http".equals(uri.getScheme())) || uri.getHost() == null ||
                uri.getUserInfo() != null) throw new IllegalArgumentException("Only HTTP and HTTPS links can be opened.");
            activity.startActivity(new Intent(Intent.ACTION_VIEW, uri));
            return new JsonObject();
        }
        JsonObject item = controller.completedItem(SessionController.required(params, "flowId"), params.get("index").getAsInt());
        String type = SessionController.required(item, "type");
        String content = SessionController.text(item, "content", "");
        String mime = SessionController.text(item, "content_type", "application/octet-stream");
        if ("copyItem".equals(method)) {
            if ("file".equals(type)) throw new IllegalArgumentException("Use the system share sheet for files.");
            ClipboardManager clipboard = (ClipboardManager) activity.getSystemService(Context.CLIPBOARD_SERVICE);
            clipboard.setPrimaryClip("html".equals(type) ? ClipData.newHtmlText("SnapGet",
                Html.fromHtml(content, Html.FROM_HTML_MODE_LEGACY).toString(), content) : ClipData.newPlainText("SnapGet", content));
        } else if ("previewItem".equals(method)) {
            if (!"file".equals(type) || !mime.matches("image/(png|jpeg|gif|webp|bmp)")) {
                throw new IllegalArgumentException("This type cannot be previewed in SnapGet.");
            }
            JsonObject result = new JsonObject();
            result.addProperty("url", FileProvider.getUriForFile(activity, activity.getPackageName() + ".files",
                controller.shares.file(SessionController.required(item, "handle"))).toString());
            return result;
        } else if ("file".equals(type)) {
            controller.shares.shareFile(activity, SessionController.required(item, "handle"), mime);
        } else {
            Intent send = new Intent(Intent.ACTION_SEND).setType("html".equals(type) ? "text/html" : "text/plain");
            send.putExtra(Intent.EXTRA_TEXT, "html".equals(type) ? Html.fromHtml(content, Html.FROM_HTML_MODE_LEGACY).toString() : content);
            if ("html".equals(type)) send.putExtra(Intent.EXTRA_HTML_TEXT, content);
            activity.startActivity(Intent.createChooser(send, "Share Item"));
        }
        return new JsonObject();
    }

    private void ensureController() throws Exception {
        if (controller == null) controller = SessionController.get(mUniSDKInstance.getContext());
    }

    private void releaseSubscription() {
        if (controller != null && subscription != null) controller.unsubscribe(subscription);
        subscription = null;
    }

    private static void success(UniJSCallback callback, JsonObject result) {
        JSONObject response = new JSONObject();
        response.put("ok", true);
        response.put("result", JSON.parseObject(result.toString()));
        callback.invoke(response);
    }

    private static JSONObject error(Exception exception) {
        JSONObject response = new JSONObject();
        response.put("ok", false);
        JSONObject error = new JSONObject();
        error.put("code", exception instanceof ProtocolException ? ((ProtocolException) exception).errorCode : "NATIVE_ERROR");
        error.put("message", exception.getMessage() == null ? "The native request failed." : exception.getMessage());
        response.put("error", error);
        return response;
    }
}
