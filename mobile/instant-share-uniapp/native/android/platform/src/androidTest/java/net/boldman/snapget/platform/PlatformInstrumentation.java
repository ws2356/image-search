/*
 * Purpose: Check real Android Keystore, granted content streams and cancellation without DCloud.
 * Author: GPT-6 (Codex)
 * Created: 2026-12-05
 */
package net.boldman.snapget.platform;

import android.app.Activity;
import android.app.Instrumentation;
import android.content.Intent;
import android.net.Uri;
import android.os.Bundle;
import androidx.core.content.FileProvider;
import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import java.io.File;
import java.nio.file.Files;
import java.security.Signature;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.TimeUnit;
import net.boldman.snapget.security.DeviceCertificate;
import net.boldman.snapget.security.TrustCrypto;

/** Small self-contained instrumentation runner; failures return a non-success instrumentation result. */
public final class PlatformInstrumentation extends Instrumentation {
    private Bundle arguments;
    @Override
    public void onCreate(Bundle arguments) {
        super.onCreate(arguments);
        this.arguments = arguments;
        start();
    }

    @Override
    public void onStart() {
        Bundle result = new Bundle();
        try {
            identity();
            trusts();
            sharing();
            cancellation();
            if (arguments.getString("fixture") != null) transfers(arguments.getString("fixture"));
            if ("true".equals(arguments.getString("discovery"))) discovery(arguments.getString("fixture"));
            int passed = arguments.getString("fixture") != null ? 8 : 5;
            if ("true".equals(arguments.getString("discovery"))) passed++;
            result.putString("stream", "PASS: Android identity, trust persistence, Content URI staging, input selection and cancellation\nSNAPGET_TESTS_PASSED=" + passed + "\n");
            result.putInt("passed", passed);
            finish(Activity.RESULT_OK, result);
        } catch (Throwable failure) {
            result.putString("stream", android.util.Log.getStackTraceString(failure));
            finish(Activity.RESULT_CANCELED, result);
        }
    }

    private void identity() throws Exception {
        IdentityRepository first = new IdentityRepository(getTargetContext());
        IdentityRepository second = new IdentityRepository(getTargetContext());
        check(first.privateKey.getEncoded() == null, "Private key must not be exportable");
        check(first.deviceId.equals(second.deviceId), "Device ID must persist");
        check(Arrays.equals(first.certificate.getEncoded(), second.certificate.getEncoded()), "Certificate must persist");
        Signature verifier = Signature.getInstance("SHA256withECDSA");
        verifier.initVerify(first.certificate);
        verifier.update("device-session".getBytes(java.nio.charset.StandardCharsets.UTF_8));
        check(verifier.verify(TrustCrypto.decode(DeviceCertificate.signSession(first.privateKey, "device-session"))),
            "Android Keystore session signature failed");
    }

    private void trusts() throws Exception {
        IdentityRepository identity = new IdentityRepository(getTargetContext());
        TrustRepository repository = new TrustRepository(getTargetContext());
        repository.save("fixture", "endpoint", identity.certificate);
        check(new TrustRepository(getTargetContext()).certificate(identity.deviceId) != null, "Trust must survive recreation");
        repository.remove(identity.deviceId);
        check(new TrustRepository(getTargetContext()).certificate(identity.deviceId) == null, "Deleted trust must stay deleted");
    }

    private void sharing() throws Exception {
        ShareStore store = new ShareStore(getTargetContext());
        File fixtures = new File(getContext().getCacheDir(), "fixtures");
        check(fixtures.isDirectory() || fixtures.mkdirs(), "Create fixture directory");
        File source = new File(fixtures, "image.png");
        byte[] bytes = new byte[]{(byte) 0x89, 0x50, 0x4e, 0x47, 1, 2, 3};
        Files.write(source.toPath(), bytes);
        Uri uri = FileProvider.getUriForFile(getContext(), "net.boldman.snapget.platform.test.files", source);
        Intent image = new Intent(Intent.ACTION_SEND).setType("image/png").putExtra(Intent.EXTRA_STREAM, uri);
        store.accept(image);
        JsonObject payload = store.snapshot().getAsJsonArray("inbox").get(0).getAsJsonObject();
        JsonObject staged = payload.getAsJsonArray("images").get(0).getAsJsonObject();
        String handle = staged.get("handle").getAsString();
        check(Arrays.equals(bytes, Files.readAllBytes(store.file(handle).toPath())), "Content URI bytes must be preserved");
        check(!store.accept(new Intent(Intent.ACTION_SEND).putExtra(Intent.EXTRA_TEXT, "second")),
            "A second item must be rejected while the first is pending");
        check(store.snapshot().getAsJsonArray("inbox").size() == 1 &&
            store.snapshot().getAsJsonArray("inbox").get(0).getAsJsonObject().get("id").equals(payload.get("id")),
            "Rejected input must preserve the original item");
        store.dismiss(payload.get("id").getAsString());
        check(store.snapshot().getAsJsonArray("inbox").isEmpty(), "Dismiss must remove inbox payload");
        Intent mixed = new Intent(image).putExtra(Intent.EXTRA_TEXT, "text wins");
        store.accept(mixed);
        payload = store.snapshot().getAsJsonArray("inbox").get(0).getAsJsonObject();
        check("image".equals(payload.get("type").getAsString()) && payload.get("ignored").getAsInt() == 1,
            "Attachments take precedence over captions and report excluded content");
        store.dismiss(payload.get("id").getAsString());
        File document = new File(fixtures, "notes.txt");
        Files.write(document.toPath(), "shared text file 中文".getBytes(java.nio.charset.StandardCharsets.UTF_8));
        Uri documentUri = FileProvider.getUriForFile(getContext(), "net.boldman.snapget.platform.test.files", document);
        store.accept(new Intent(Intent.ACTION_SEND).setData(documentUri));
        payload = store.snapshot().getAsJsonArray("inbox").get(0).getAsJsonObject();
        staged = payload.getAsJsonArray("files").get(0).getAsJsonObject();
        check("file".equals(payload.get("type").getAsString()), "A picker URI must become a document payload");
        check(staged.get("previewText").getAsString().equals("shared text file 中文"), "Text documents have a bounded preview");
        check(Arrays.equals(Files.readAllBytes(document.toPath()),
            Files.readAllBytes(store.file(staged.get("handle").getAsString()).toPath())), "Document bytes must be preserved");
        File stagedDocument = store.file(staged.get("handle").getAsString());
        store.dismiss(payload.get("id").getAsString());
        check(!stagedDocument.exists(), "Dismiss must remove staged document bytes");
        ArrayList<Uri> mixedUris = new ArrayList<>();
        mixedUris.add(uri);
        mixedUris.add(documentUri);
        check(!store.accept(new Intent(Intent.ACTION_SEND_MULTIPLE).putParcelableArrayListExtra(Intent.EXTRA_STREAM, mixedUris)),
            "Multiple attachments must be rejected");
        check(store.snapshot().getAsJsonArray("inbox").isEmpty(), "Rejected batches must not add any content");
        File thumbnailName = new File(fixtures, ".preview.jpg");
        byte[] png = android.util.Base64.decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=",
            android.util.Base64.DEFAULT);
        Files.write(thumbnailName.toPath(), png);
        Uri thumbnailUri = FileProvider.getUriForFile(getContext(), "net.boldman.snapget.platform.test.files", thumbnailName);
        store.accept(new Intent(Intent.ACTION_SEND).putExtra(Intent.EXTRA_STREAM, thumbnailUri));
        payload = store.snapshot().getAsJsonArray("inbox").get(0).getAsJsonObject();
        staged = payload.getAsJsonArray("images").get(0).getAsJsonObject();
        File original = store.file(staged.get("handle").getAsString());
        check(staged.has("previewUrl"), "A decoded image must have a content URI thumbnail");
        check(Arrays.equals(png, Files.readAllBytes(original.toPath())), "Thumbnail creation must preserve the original image");
        File thumbnail = new File(original.getPath() + ".preview.jpg");
        check(thumbnail.exists(), "Thumbnail is staged separately");
        store.dismiss(payload.get("id").getAsString());
        check(!original.exists() && !thumbnail.exists(), "Dismiss removes original and thumbnail together");
        ArrayList<Uri> many = new ArrayList<>();
        for (int index = 0; index < 12; index++) many.add(uri);
        check(!store.accept(new Intent(Intent.ACTION_SEND_MULTIPLE).setType("image/png").putParcelableArrayListExtra(Intent.EXTRA_STREAM, many)),
            "Multiple images must be rejected");
        check(store.snapshot().getAsJsonArray("inbox").isEmpty() &&
            store.snapshot().get("entryError").getAsString().contains("You can share one item at a time"),
            "Rejected batches must explain the single-item limit");
        store.accept(new Intent(Intent.ACTION_SEND).setType("video/mp4"));
        check(!store.snapshot().get("entryError").getAsString().isEmpty(), "Unsupported input must be visible");
    }

    private void cancellation() throws Exception {
        SessionController controller = SessionController.get(getTargetContext());
        controller.shares.accept(new Intent(Intent.ACTION_SEND).setType("text/plain").putExtra(Intent.EXTRA_TEXT, "cancel fixture"));
        JsonObject payload = controller.snapshot().getAsJsonArray("inbox").get(0).getAsJsonObject();
        JsonObject endpoint = new JsonObject();
        endpoint.addProperty("id", "unreachable-fixture");
        endpoint.addProperty("name", "unreachable");
        endpoint.addProperty("httpPort", 1);
        endpoint.addProperty("tlsPort", 1);
        JsonArray hosts = new JsonArray();
        hosts.add("192.0.2.1");
        endpoint.add("hosts", hosts);
        JsonObject request = new JsonObject();
        request.add("device", endpoint);
        request.addProperty("payloadId", payload.get("id").getAsString());
        CompletableFuture<JsonObject> begun = new CompletableFuture<>();
        controller.request("send", request, begun::complete, begun::completeExceptionally);
        JsonObject snapshot = controller.snapshot();
        long deadline = System.currentTimeMillis() + 3000;
        while (!snapshot.has("flow") && System.currentTimeMillis() < deadline) {
            Thread.yield();
            snapshot = controller.snapshot();
        }
        check(snapshot.has("flow"), "Flow must become observable before network completes");
        JsonObject queued = accept(controller, new Intent(Intent.ACTION_SEND).setType("text/plain")
            .putExtra(Intent.EXTRA_TEXT, "queued during connection"));
        check(queued.getAsJsonObject("flow").get("id").equals(snapshot.getAsJsonObject("flow").get("id")),
            "Incoming content must not replace an active connection");
        check("connecting".equals(queued.getAsJsonObject("flow").get("phase").getAsString()),
            "Rejected input must leave the active connection unchanged");
        check(queued.getAsJsonArray("inbox").size() == 1, "An active transfer must keep only its original payload");
        JsonObject cancel = new JsonObject();
        cancel.addProperty("flowId", snapshot.getAsJsonObject("flow").get("id").getAsString());
        CompletableFuture<JsonObject> canceled = new CompletableFuture<>();
        controller.request("cancel", cancel, canceled::complete, canceled::completeExceptionally);
        check("canceled".equals(canceled.get(3, TimeUnit.SECONDS).getAsJsonObject("flow").get("phase").getAsString()),
            "Cancel must be immediate");
        try { begun.get(5, TimeUnit.SECONDS); } catch (java.util.concurrent.ExecutionException expected) {}
        check("canceled".equals(controller.snapshot().getAsJsonObject("flow").get("phase").getAsString()),
            "Late network completion must not resurrect canceled flow");
        CompletableFuture<JsonObject> finished = new CompletableFuture<>();
        controller.request("finish", cancel, finished::complete, finished::completeExceptionally);
        check(!finished.get(5, TimeUnit.SECONDS).has("flow"), "Finished flow must be released");
        JsonObject dismiss = new JsonObject();
        dismiss.addProperty("id", payload.get("id").getAsString());
        request(controller, "dismiss", dismiss);
    }

    private void transfers(String fixtureUrl) throws Exception {
        JsonObject fixture = fixture(fixtureUrl);
        SessionController controller = SessionController.get(getTargetContext());
        JsonObject forget = new JsonObject();
        forget.addProperty("deviceId", fixture.get("deviceId").getAsString());
        request(controller, "forget", forget);
        JsonObject endpoint = new JsonObject();
        endpoint.addProperty("id", "usb-fixture");
        endpoint.addProperty("name", "PC transfer fixture");
        endpoint.addProperty("deviceId", fixture.get("deviceId").getAsString());
        endpoint.addProperty("httpPort", fixture.get("httpPort").getAsInt());
        endpoint.addProperty("tlsPort", fixture.get("tlsPort").getAsInt());
        JsonArray hosts = new JsonArray();
        hosts.add("127.0.0.1");
        endpoint.add("hosts", hosts);
        for (int attempt = 0; attempt < 2; attempt++) {
            JsonObject ready = accept(controller, new Intent(Intent.ACTION_SEND).setType("text/plain")
                .putExtra(Intent.EXTRA_TEXT, "Android device → PC " + attempt));
            check(!ready.has("flow"), "A finished share must leave room for the next item");
            check(ready.getAsJsonArray("inbox").size() == 1, "Only the new share must remain after finishing the old send");
            JsonObject payload = ready.getAsJsonArray("inbox").get(0).getAsJsonObject();
            check(payload.get("text").getAsString().endsWith(" " + attempt), "The pending payload must be the new share");
            JsonObject send = new JsonObject();
            send.add("device", endpoint);
            send.addProperty("payloadId", payload.get("id").getAsString());
            JsonObject state = request(controller, "send", send);
            JsonObject current = state.getAsJsonObject("flow");
            if (attempt == 0) {
                check("pin".equals(current.get("phase").getAsString()), "First share must request a PIN");
                JsonObject queued = accept(controller, new Intent(Intent.ACTION_SEND).setType("text/plain")
                    .putExtra(Intent.EXTRA_TEXT, "queued during PIN"));
                check(queued.getAsJsonObject("flow").equals(current), "A new share must not interrupt active pairing");
                check(queued.getAsJsonArray("inbox").size() == 1, "Active pairing must reject a second payload");
                JsonObject pin = new JsonObject();
                pin.addProperty("flowId", current.get("id").getAsString());
                try {
                    request(controller, "send", send);
                    throw new AssertionError("A second send must not replace an existing flow");
                } catch (java.util.concurrent.ExecutionException expected) {
                    check("pin".equals(controller.snapshot().getAsJsonObject("flow").get("phase").getAsString()),
                        "Rejected reentry must preserve the PIN flow");
                }
                String actualPin = fixture(fixtureUrl).get("pin").getAsString();
                for (String invalid : Arrays.asList("12", "0000".equals(actualPin) ? "0001" : "0000")) {
                    pin.addProperty("pin", invalid);
                    try {
                        request(controller, "confirmPin", pin);
                        throw new AssertionError("Invalid PIN must be rejected");
                    } catch (java.util.concurrent.ExecutionException expected) {
                        check("pin".equals(controller.snapshot().getAsJsonObject("flow").get("phase").getAsString()),
                            "Invalid PIN must allow another attempt");
                    }
                }
                pin.addProperty("pin", actualPin);
                state = request(controller, "confirmPin", pin);
                try {
                    request(controller, "confirmPin", pin);
                    throw new AssertionError("A finished flow must reject late PIN submissions");
                } catch (java.util.concurrent.ExecutionException expected) {
                    check("completed".equals(controller.snapshot().getAsJsonObject("flow").get("phase").getAsString()),
                        "Late PIN submissions must not corrupt a completed flow");
                }
            }
            check("completed".equals(state.getAsJsonObject("flow").get("phase").getAsString()),
                "Both first share and revisit must complete; revisit must not ask for PIN");
            if (attempt == 0) {
                JsonObject unchanged = accept(controller, new Intent());
                check(unchanged.getAsJsonObject("flow").equals(state.getAsJsonObject("flow")),
                    "Reopening the app without new content must preserve the completed result");
                JsonObject rejected = accept(controller, new Intent(Intent.ACTION_SEND).setType("video/mp4"));
                check(rejected.getAsJsonObject("flow").equals(state.getAsJsonObject("flow")),
                    "An unreadable share must preserve the completed result");
                check(!rejected.get("entryError").getAsString().isEmpty(), "Rejected input must report its error");
            }
            JsonObject finish = new JsonObject();
            finish.addProperty("flowId", state.getAsJsonObject("flow").get("id").getAsString());
            request(controller, "finish", finish);
        }
        for (String kind : Arrays.asList("text", "html", "link")) {
            JsonObject current = beginReceive(controller, fixture, kind, hosts);
            current = awaitFlow(controller, current, "completed");
            check(current.getAsJsonArray("items").size() == 1, "Single item must use the shared result list");
            JsonObject item = current.getAsJsonArray("items").get(0).getAsJsonObject();
            check(kind.equals(item.get("type").getAsString()) && "completed".equals(item.get("status").getAsString()),
                "Inline result must preserve its type and claim status");
            check(!item.has("handle") && item.has("content"), "Inline bytes must not leave a staged file handle");
            JsonObject finish = new JsonObject();
            finish.addProperty("flowId", current.get("id").getAsString());
            request(controller, "finish", finish);
        }
        JsonObject current = awaitFlow(controller, beginReceive(controller, fixture, "batch", hosts), "completed");
        check(current.getAsJsonArray("items").size() == 2, "Mixed result list must preserve batch entries");
        for (com.google.gson.JsonElement raw : current.getAsJsonArray("items")) {
            JsonObject item = raw.getAsJsonObject();
            check("completed".equals(item.get("status").getAsString()), "Every batch file must finish");
            check(controller.shares.file(item.get("handle").getAsString()).length() == 1024 * 1024,
                "Device download bytes must match PC source");
        }
        JsonObject finish = new JsonObject();
        finish.addProperty("flowId", current.get("id").getAsString());
        request(controller, "finish", finish);

        JsonObject fresh = fixture(fixtureUrl + "/refresh/text");
        fixture(fixtureUrl + "/pause-download");
        try {
            JsonObject previous = awaitFlow(controller, beginReceive(controller, fresh, "cancellation", hosts), "receiving");
            JsonObject next = awaitFlow(controller, beginReceive(controller, fresh, "text", hosts), "completed");
            finish.addProperty("flowId", next.get("id").getAsString());
            JsonObject restored = request(controller, "finish", finish).getAsJsonObject("flow");
            check(previous.get("id").equals(restored.get("id")), "Done must restore the previous transfer");
            check("receiving".equals(restored.get("phase").getAsString()), "The previous download must remain active");
            fixture(fixtureUrl + "/resume-download");
            awaitFlow(controller, previous, "completed");
            finish.addProperty("flowId", previous.get("id").getAsString());
            check(!request(controller, "finish", finish).has("flow"), "The last Done must return home");
        } finally {
            fixture(fixtureUrl + "/resume-download");
        }
        request(controller, "forget", forget);
        Bundle progress = new Bundle();
        progress.putString("stream", "PASS: PIN retry, reentry rejection, trusted revisit, inline and batch QR receive against real PC routes\n");
        sendStatus(0, progress);
    }

    private static JsonObject beginReceive(SessionController controller, JsonObject fixture, String kind, JsonArray hosts) throws Exception {
        JsonObject link = fixture.getAsJsonObject("links").getAsJsonObject(kind).deepCopy();
        link.add("hosts", hosts);
        link.addProperty("httpPort", fixture.get("httpPort").getAsInt());
        link.addProperty("tlsPort", fixture.get("tlsPort").getAsInt());
        link.addProperty("deviceId", fixture.get("deviceId").getAsString());
        JsonObject params = new JsonObject();
        params.add("link", link);
        return request(controller, "receive", params).getAsJsonObject("flow");
    }

    private static JsonObject awaitFlow(SessionController controller, JsonObject previous, String phase) throws Exception {
        long deadline = System.currentTimeMillis() + 20_000;
        JsonObject snapshot;
        do {
            snapshot = controller.snapshot().getAsJsonObject("flow");
            if (snapshot != null && previous.get("id").equals(snapshot.get("id"))) {
                String currentPhase = snapshot.get("phase").getAsString();
                if (phase.equals(currentPhase)) return snapshot;
                if ("failed".equals(currentPhase)) break;
            }
            Thread.sleep(50);
        } while (System.currentTimeMillis() < deadline);
        throw new AssertionError("Expected " + phase + " but found " + snapshot);
    }

    private static JsonObject accept(SessionController controller, Intent intent) throws Exception {
        CompletableFuture<JsonObject> result = new CompletableFuture<>();
        controller.accept(intent, result::complete, result::completeExceptionally);
        return result.get(5, TimeUnit.SECONDS);
    }

    private static JsonObject request(SessionController controller, String method, JsonObject params) throws Exception {
        CompletableFuture<JsonObject> result = new CompletableFuture<>();
        controller.request(method, params, result::complete, result::completeExceptionally);
        return result.get(60, TimeUnit.SECONDS);
    }

    private static JsonObject fixture(String url) throws Exception {
        java.net.HttpURLConnection connection = (java.net.HttpURLConnection) new java.net.URL(url).openConnection();
        connection.setConnectTimeout(3000);
        connection.setReadTimeout(3000);
        try (java.io.InputStream input = connection.getInputStream();
             java.io.InputStreamReader reader = new java.io.InputStreamReader(input, java.nio.charset.StandardCharsets.UTF_8)) {
            return JsonParser.parseReader(reader).getAsJsonObject();
        } finally {
            connection.disconnect();
        }
    }

    private void discovery(String fixtureUrl) throws Exception {
        JsonObject fixture = fixture(fixtureUrl);
        String name = fixture.get("discoveryName").getAsString();
        CompletableFuture<JsonObject> found = new CompletableFuture<>();
        try (DiscoveryService discovery = new DiscoveryService(getTargetContext(), event -> {
            if (!event.get("error").getAsString().isEmpty()) {
                found.completeExceptionally(new AssertionError(event.get("error").getAsString()));
            }
            for (com.google.gson.JsonElement raw : event.getAsJsonArray("devices")) {
                JsonObject device = raw.getAsJsonObject();
                if (name.equals(device.get("name").getAsString())) found.complete(device);
            }
        })) {
            JsonObject device = found.get(30, TimeUnit.SECONDS);
            check(device.get("httpPort").getAsInt() == fixture.get("httpPort").getAsInt(), "mDNS HTTP port must match");
            check(device.get("tlsPort").getAsInt() == fixture.get("tlsPort").getAsInt(), "mDNS TLS port must match");
            check(!device.getAsJsonArray("hosts").isEmpty(), "mDNS must resolve an address");
        }
        Bundle progress = new Bundle();
        progress.putString("stream", "PASS: real PC mDNS advertisement discovered through Android NSD\n");
        sendStatus(0, progress);
    }

    private static void check(boolean condition, String message) {
        if (!condition) throw new AssertionError(message);
    }
}
