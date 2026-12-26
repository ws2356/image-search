/*
 * Purpose: Own transfer lifecycles independently of WebView recreation and page presentation.
 * Author: GPT-6 (Codex)
 * Created: 2026-12-05
 */
package net.boldman.snapget.platform;

import android.content.Context;
import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import java.io.FileInputStream;
import java.nio.file.Files;
import java.security.cert.X509Certificate;
import java.util.ArrayList;
import java.util.List;
import java.util.UUID;
import java.util.concurrent.CopyOnWriteArrayList;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.function.Consumer;
import net.boldman.snapget.protocol.ProtocolException;
import net.boldman.snapget.protocol.FeatureQueryClient;
import net.boldman.snapget.protocol.TransferClient;
import net.boldman.snapget.protocol.TrustSessionClient;
import net.boldman.snapget.security.DeviceCertificate;

/** Keep transfers in navigation order while each transfer owns its own progress and result. */
public final class SessionController {
    private static SessionController instance;
    private final Context context;
    private final IdentityRepository identity;
    private final TrustRepository trusts;
    public final ShareStore shares;
    private final ExecutorService worker = Executors.newSingleThreadExecutor();
    private final ExecutorService transfers = Executors.newCachedThreadPool();
    private final ExecutorService inputs = Executors.newSingleThreadExecutor();
    private final ExecutorService cancellation = Executors.newSingleThreadExecutor();
    private final CopyOnWriteArrayList<Consumer<JsonObject>> subscribers = new CopyOnWriteArrayList<>();
    private volatile DiscoveryService discovery;
    private final List<Flow> flows = new ArrayList<>();
    private long revision;

    private static final class Flow {
        final String id = UUID.randomUUID().toString();
        final String mode;
        final String sessionId;
        final String correlationId = UUID.randomUUID().toString();
        final JsonObject endpoint;
        final JsonObject payload;
        final JsonObject state = new JsonObject();
        volatile boolean canceled;
        volatile TrustSessionClient trust;
        volatile TransferClient transfer;
        volatile FeatureQueryClient featureQuery;
        X509Certificate peer;
        String host;
        long lastProgress;
        boolean running;
        Flow(String mode, String sessionId, JsonObject endpoint, JsonObject payload) {
            this.mode = mode;
            this.sessionId = sessionId;
            this.endpoint = endpoint.deepCopy();
            this.payload = payload.deepCopy();
            state.addProperty("id", id);
            state.addProperty("mode", mode);
            state.addProperty("phase", "connecting");
            state.addProperty("name", text(endpoint, "name", "Computer"));
            state.addProperty("message", "");
            state.addProperty("completed", 0);
            state.addProperty("total", 0);
            state.add("items", new JsonArray());
        }
    }

    private interface TransferOperation {
        void run() throws Exception;
    }

    private SessionController(Context context) throws Exception {
        this.context = context.getApplicationContext();
        identity = new IdentityRepository(this.context);
        trusts = new TrustRepository(this.context);
        shares = new ShareStore(this.context);
    }

    public static synchronized SessionController get(Context context) throws Exception {
        if (instance == null) instance = new SessionController(context);
        return instance;
    }

    /** Return a consistent snapshot after reload before applying subsequent versioned events. */
    public synchronized JsonObject snapshot() {
        JsonObject result = shares.snapshot();
        result.addProperty("revision", ++revision);
        result.addProperty("hasSucceeded", context.getSharedPreferences("usage", 0).getBoolean("succeeded", false));
        result.add("peers", trusts.list());
        result.add("devices", discovery == null ? new JsonArray() : discovery.snapshot());
        Flow current = topFlow();
        if (current != null) result.add("flow", current.state.deepCopy());
        return result;
    }

    public void subscribe(Consumer<JsonObject> subscriber) {
        subscribers.add(subscriber);
        subscriber.accept(snapshot());
    }

    public void unsubscribe(Consumer<JsonObject> subscriber) { subscribers.remove(subscriber); }

    public void accept(android.content.Intent intent) {
        accept(intent, result -> {}, exception -> {});
    }

    /** Stage incoming content without waiting for an active network operation to finish. */
    public void accept(android.content.Intent intent, Consumer<JsonObject> success, Consumer<Exception> failure) {
        inputs.execute(() -> {
            try {
                boolean accepted = shares.accept(intent);
                synchronized (this) {
                    Flow current = topFlow();
                    if (accepted && flows.size() == 1 && current != null && terminal(current)) {
                        finish(current, false);
                    }
                    publish();
                    success.accept(snapshot());
                }
            } catch (Exception exception) { failure.accept(exception); }
        });
    }

    /** Order bridge commands separately from network operations so an active share cannot delay a new scan. */
    public void request(String method, JsonObject params, Consumer<JsonObject> success, Consumer<Exception> failure) {
        worker.execute(() -> {
            try {
                switch (method) {
                    case "snapshot": break;
                    case "discover": startDiscovery(); break;
                    case "stopDiscovery": stopDiscovery(); break;
                    case "send": beginSend(params, success, failure); return;
                    case "retrySend": retrySend(params, success, failure); return;
                    case "confirmPin": confirmPin(params, success, failure); return;
                    case "receive": beginReceive(params); break;
                    case "retryItem": retryItem(params, success, failure); return;
                    case "cancel": cancel(requireFlow(required(params, "flowId"))); break;
                    case "finish": finish(requireFlow(required(params, "flowId")),
                        params.has("cancelActive") && params.get("cancelActive").getAsBoolean()); break;
                    case "forget":
                        synchronized (this) {
                            if (flows.stream().anyMatch(current -> !terminal(current))) {
                                throw new IllegalStateException("Finish the current transfer first.");
                            }
                            trusts.remove(required(params, "deviceId"));
                        }
                        break;
                    case "dismiss":
                        String payloadId = required(params, "id");
                        synchronized (this) {
                            if (flows.stream().anyMatch(current -> payloadId.equals(text(current.payload, "id", "")))) {
                                throw new IllegalStateException("Finish the current transfer first.");
                            }
                            shares.dismiss(payloadId);
                        }
                        break;
                    case "dismissLink": shares.dismissLink(required(params, "link")); break;
                    case "clearError": shares.clearError(); break;
                    default: throw new IllegalArgumentException("Unknown native method: " + method);
                }
                publish();
                success.accept(snapshot());
            } catch (Exception exception) { failure.accept(exception); }
        });
    }

    private void runTransfer(Flow current, TransferOperation operation, boolean confirmingPin,
                             Consumer<JsonObject> success, Consumer<Exception> failure) {
        current.running = true;
        transfers.execute(() -> {
            Exception error = null;
            try {
                ensureCurrent(current);
                operation.run();
            } catch (Exception exception) {
                error = exception;
            }
            synchronized (this) {
                current.running = false;
                if (error != null) {
                    String code = error instanceof ProtocolException ? ((ProtocolException) error).errorCode : null;
                    String message = error.getMessage();
                    update(current, state -> {
                        state.addProperty("phase", confirmingPin && "PIN_MISMATCH_OR_REJECTED".equals(code) ? "pin" : "failed");
                        state.addProperty("message", message);
                        if (code != null) state.addProperty("errorCode", code);
                        state.addProperty("trustInvalid", "TRUSTED_KEY_NOT_FOUND".equals(code));
                    });
                }
            }
            if (error == null) success.accept(snapshot());
            else failure.accept(error);
        });
    }

    /** Only completed session items can be passed back to Android sharing APIs. */
    public synchronized JsonObject completedItem(String flowId, int index) {
        Flow current = requireFlow(flowId);
        for (JsonElement raw : current.state.getAsJsonArray("items")) {
            JsonObject item = raw.getAsJsonObject();
            if (item.get("index").getAsInt() == index && "completed".equals(text(item, "status", ""))) {
                return item.deepCopy();
            }
        }
        throw new IllegalArgumentException("This item is still being received.");
    }

    private synchronized void startDiscovery() {
        if (discovery == null) discovery = new DiscoveryService(context, event -> {
            JsonObject wrapped = new JsonObject();
            wrapped.addProperty("event", "discovery");
            wrapped.add("detail", event);
            subscribers.forEach(subscriber -> subscriber.accept(wrapped));
        });
    }

    private synchronized void stopDiscovery() {
        if (discovery != null) discovery.close();
        discovery = null;
    }

    private synchronized void beginSend(JsonObject params, Consumer<JsonObject> success, Consumer<Exception> failure) {
        if (!flows.isEmpty()) throw new IllegalStateException("Finish and close the current share first.");
        JsonObject endpoint = params.getAsJsonObject("device");
        validateEndpoint(endpoint);
        JsonObject payload = shares.payload(required(params, "payloadId"));
        Flow current = new Flow("send", UUID.randomUUID().toString(), endpoint, payload);
        flows.add(current);
        publish();
        runTransfer(current, () -> sendOrPair(current, false), false, success, failure);
    }

    private void sendOrPair(Flow current, boolean pairAgain) throws Exception {
        checkFeatures(current);
        ensureCurrent(current);
        JsonObject endpoint = current.endpoint;
        String endpointId = text(endpoint, "id", "");
        String knownId = "";
        for (JsonElement raw : trusts.list()) {
            JsonObject peer = raw.getAsJsonObject();
            if (endpointId.equals(text(peer, "endpointId", ""))) knownId = required(peer, "deviceId");
        }
        if (!knownId.isEmpty() && !pairAgain) {
            current.peer = trusts.certificate(knownId);
            current.host = hosts(endpoint).get(0);
            send(current);
        } else {
            pair(current);
            current.trust.requestPin();
            ensureCurrent(current);
            update(current, state -> state.addProperty("phase", "pin"));
        }
    }

    private void checkFeatures(Flow current) throws Exception {
        List<String> requiredFeatures = FeatureQueryClient.requiredFeatures(required(current.payload, "type"));
        if (requiredFeatures.isEmpty()) return;
        update(current, state -> state.addProperty("phase", "checking"));
        current.featureQuery = new FeatureQueryClient(hosts(current.endpoint), current.endpoint.get("httpPort").getAsInt());
        ensureCurrent(current);
        FeatureQueryClient.Result result;
        try (FeatureQueryClient client = current.featureQuery) {
            result = client.query(requiredFeatures);
        } catch (java.io.IOException exception) {
            ensureCurrent(current);
            throw new ProtocolException(0, FeatureQueryClient.QUERY_FAILED,
                "Could not check compatibility with " + text(current.endpoint, "name", "Computer") +
                    ". Check the connection and try again.");
        }
        ensureCurrent(current);
        if (result.status == FeatureQueryClient.Status.UNSUPPORTED) {
            throw new ProtocolException(0, FeatureQueryClient.UNSUPPORTED,
                text(current.endpoint, "name", "Computer") +
                    " can’t receive this file type. Update SnapGet on the computer and try again.");
        }
        update(current, state -> state.addProperty("phase", "connecting"));
    }

    private synchronized void confirmPin(JsonObject params, Consumer<JsonObject> success, Consumer<Exception> failure) {
        Flow current = requireFlow(required(params, "flowId"));
        if (current.running || !"pin".equals(text(current.state, "phase", ""))) {
            throw new IllegalStateException("No share is waiting for a PIN.");
        }
        String pin = required(params, "pin");
        if (!pin.matches("\\d{4}")) throw new IllegalArgumentException("Enter the four-digit PIN shown on your computer.");
        runTransfer(current, () -> {
            current.peer = current.trust.confirm(pin);
            ensureCurrent(current);
            trusts.save(text(current.endpoint, "name", "Computer"), text(current.endpoint, "id", ""), current.peer);
            send(current);
        }, true, success, failure);
    }

    private synchronized void retrySend(JsonObject params, Consumer<JsonObject> success, Consumer<Exception> failure) {
        Flow previous = requireFlow(required(params, "flowId"));
        if (!"send".equals(previous.mode) || !terminal(previous)) throw new IllegalStateException("This share cannot be sent again right now.");
        boolean pairAgain = params.has("pairAgain") && params.get("pairAgain").getAsBoolean();
        Flow current = new Flow("send", UUID.randomUUID().toString(), previous.endpoint, previous.payload);
        stop(previous);
        flows.set(flows.indexOf(previous), current);
        publish();
        runTransfer(current, () -> sendOrPair(current, pairAgain), false, success, failure);
    }

    private synchronized void beginReceive(JsonObject params) {
        JsonObject endpoint = params.getAsJsonObject("link");
        validateEndpoint(endpoint);
        String secret = required(endpoint, "optCode");
        String sessionId = required(endpoint, "sessionId");
        if (flows.stream().anyMatch(existing -> "receive".equals(existing.mode) && sessionId.equals(existing.sessionId))) return;
        Flow current = new Flow("receive", sessionId, endpoint, new JsonObject());
        flows.add(current);
        runTransfer(current, () -> receive(current, secret), false, result -> {}, error -> {});
    }

    private void receive(Flow current, String secret) throws Exception {
        JsonObject endpoint = current.endpoint;
        pair(current);
        current.peer = current.trust.confirm(secret);
        ensureCurrent(current);
        String peerName = current.peer.getSubjectX500Principal().getName();
        String endpointId = "";
        DiscoveryService service = discovery;
        if (service != null) {
            for (JsonElement raw : service.snapshot()) {
                JsonObject device = raw.getAsJsonObject();
                if (device.get("tlsPort").getAsInt() == endpoint.get("tlsPort").getAsInt() &&
                    hosts(device).stream().anyMatch(hosts(endpoint)::contains)) {
                    endpointId = required(device, "id");
                    peerName = required(device, "name");
                    break;
                }
            }
        }
        trusts.save(peerName, endpointId, current.peer);
        final String receivedFrom = peerName;
        update(current, state -> state.addProperty("name", receivedFrom));
        attachTransfer(current);
        JsonObject manifest = current.transfer.manifest();
        if (!"ok".equals(text(manifest, "status", "ok")) || !manifest.has("files")) {
            throw new IllegalStateException("This QR code is no longer valid. Create a new share on your computer.");
        }
        JsonArray items = manifest.getAsJsonArray("files").deepCopy();
        if (items.isEmpty() || manifest.get("file_count").getAsInt() != items.size()) {
            throw new IllegalStateException("The computer returned an invalid list of items.");
        }
        java.util.HashSet<Integer> indices = new java.util.HashSet<>();
        for (JsonElement raw : items) {
            JsonObject item = raw.getAsJsonObject();
            int index = item.get("index").getAsInt();
            if (index < 0 || !indices.add(index)) throw new IllegalStateException("The computer returned an invalid item index.");
            String type = required(item, "type");
            if (!java.util.Arrays.asList("file", "text", "html", "link").contains(type)) {
                throw new IllegalStateException("The computer returned an unknown content type.");
            }
            if (!"file".equals(type) && (!item.has("content") || !item.get("content").isJsonPrimitive())) {
                throw new IllegalStateException("The computer returned invalid content.");
            }
            item.addProperty("status", "pending");
            item.addProperty("completed", 0);
            item.addProperty("total", item.has("size_bytes") ? item.get("size_bytes").getAsLong() : 0);
        }
        update(current, state -> {
            state.add("items", items);
            state.addProperty("phase", "receiving");
        });
        for (JsonElement raw : items) {
            if (current.canceled) break;
            receiveItem(current, raw.getAsJsonObject());
        }
        completeReceive(current);
    }

    private void pair(Flow current) throws Exception {
        current.trust = new TrustSessionClient(hosts(current.endpoint), current.endpoint.get("httpPort").getAsInt(),
            current.sessionId, current.correlationId, text(current.endpoint, "deviceId", ""),
            identity.certificate, identity.deviceName);
        ensureCurrent(current);
        current.trust.handshake(text(current.payload, "type", "text"));
        current.host = current.trust.selectedHost();
    }

    private void attachTransfer(Flow current) throws Exception {
        ensureCurrent(current);
        current.host = TransferClient.selectHost(hosts(current.endpoint), current.endpoint.get("tlsPort").getAsInt(),
            current.peer, DeviceCertificate.deviceId(current.peer), () -> current.canceled);
        current.transfer = new TransferClient(current.host, current.endpoint.get("tlsPort").getAsInt(),
            current.sessionId, current.correlationId, identity.certificate, identity.privateKey,
            current.peer, DeviceCertificate.deviceId(current.peer));
        ensureCurrent(current);
    }

    private void send(Flow current) throws Exception {
        if (current.transfer == null) attachTransfer(current);
        update(current, state -> state.addProperty("phase", "sending"));
        String type = required(current.payload, "type");
        if ("image".equals(type) || "file".equals(type)) {
            JsonArray images = current.payload.getAsJsonArray("file".equals(type) ? "files" : "images");
            for (int index = 0; index < images.size(); index++) {
                ensureCurrent(current);
                JsonObject image = images.get(index).getAsJsonObject();
                final int sent = index;
                try (FileInputStream input = new FileInputStream(shares.file(required(image, "handle")))) {
                    JsonObject result = current.transfer.sendFile(input, image.get("sizeBytes").getAsLong(),
                        required(image, "contentType"), required(image, "filename"), images.size(), "image".equals(type),
                        (completed, total) -> progress(current, completed, total, state -> {
                            state.addProperty("completed", completed);
                            state.addProperty("total", total);
                            state.addProperty("sentItems", sent);
                            state.addProperty("itemCount", images.size());
                        }));
                    requireDelivered(result);
                }
                update(current, state -> state.addProperty("sentItems", sent + 1));
            }
        } else {
            requireDelivered(current.transfer.sendText(required(current.payload, "text")));
        }
        ensureCurrent(current);
        markSucceeded();
        update(current, state -> state.addProperty("phase", "completed"));
        current.transfer.close();
        if (current.trust != null) current.trust.close();
    }

    private void receiveItem(Flow current, JsonObject item) throws Exception {
        ensureCurrent(current);
        update(current, state -> {
            item.addProperty("status", "downloading");
            item.remove("error");
        });
        String handle = null;
        try {
            int index = item.get("index").getAsInt();
            boolean file = "file".equals(required(item, "type"));
            handle = shares.allocate(text(item, "filename", "content.txt"));
            final String completedHandle = handle;
            current.transfer.download(index, shares.file(handle).toPath(),
                file && item.has("size_bytes") ? item.get("size_bytes").getAsLong() : 0,
                (completed, total) -> progress(current, completed, total, state -> {
                    item.addProperty("completed", completed);
                    item.addProperty("total", total);
                }));
            ensureCurrent(current);
            if (!file) {
                byte[] content = text(item, "content", "").getBytes(java.nio.charset.StandardCharsets.UTF_8);
                if (!java.util.Arrays.equals(content, Files.readAllBytes(shares.file(handle).toPath()))) {
                    throw new IllegalStateException("The received content does not match the expected content.");
                }
                shares.remove(handle);
            }
            synchronized (this) {
                ensureCurrent(current);
                update(current, state -> {
                    if (file) item.addProperty("handle", completedHandle);
                    item.addProperty("status", "completed");
                });
            }
        } catch (Exception exception) {
            if (handle != null) shares.remove(handle);
            if (current.canceled) return;
            update(current, state -> {
                item.addProperty("status", "failed");
                item.addProperty("error", exception.getMessage());
            });
        }
    }

    private synchronized void retryItem(JsonObject params, Consumer<JsonObject> success, Consumer<Exception> failure) {
        Flow current = requireFlow(required(params, "flowId"));
        if (current.running || !"receive".equals(current.mode) || !"partial".equals(text(current.state, "phase", ""))) {
            throw new IllegalStateException("This share cannot be retried.");
        }
        int index = params.get("index").getAsInt();
        for (JsonElement raw : current.state.getAsJsonArray("items")) {
            JsonObject item = raw.getAsJsonObject();
            if (item.get("index").getAsInt() == index && "failed".equals(text(item, "status", ""))) {
                update(current, state -> state.addProperty("phase", "receiving"));
                runTransfer(current, () -> {
                    receiveItem(current, item);
                    completeReceive(current);
                }, false, success, failure);
                return;
            }
        }
        throw new IllegalArgumentException("No failed item can be retried.");
    }

    private synchronized void completeReceive(Flow current) {
        if (current.canceled) return;
        boolean all = true;
        boolean any = false;
        for (JsonElement raw : current.state.getAsJsonArray("items")) {
            boolean done = "completed".equals(text(raw.getAsJsonObject(), "status", ""));
            all &= done;
            any |= done;
        }
        if (any) markSucceeded();
        final boolean completed = all;
        update(current, state -> state.addProperty("phase", completed ? "completed" : "partial"));
    }

    private synchronized void cancel(Flow current) {
        if (!flows.contains(current) || terminal(current)) return;
        stop(current);
        current.state.addProperty("phase", "canceled");
        current.state.addProperty("message", "The computer may already have received the item. Check before sending again.");
        for (JsonElement raw : current.state.getAsJsonArray("items")) {
            JsonObject item = raw.getAsJsonObject();
            String status = text(item, "status", "");
            if ("pending".equals(status) || "downloading".equals(status)) item.addProperty("status", "canceled");
        }
    }

    private synchronized void finish(Flow current, boolean cancelActive) throws Exception {
        if (!flows.contains(current)) throw new IllegalArgumentException("This session has ended.");
        if (cancelActive) cancel(current);
        if (!terminal(current)) throw new IllegalStateException("Wait for the transfer to finish or cancel it first.");
        if (!current.canceled) stop(current);
        if ("send".equals(current.mode)) {
            String errorCode = text(current.state, "errorCode", "");
            boolean beforeUpload = FeatureQueryClient.UNSUPPORTED.equals(errorCode) ||
                FeatureQueryClient.QUERY_FAILED.equals(errorCode) ||
                current.featureQuery != null && current.trust == null && current.transfer == null;
            if (!beforeUpload) shares.dismiss(required(current.payload, "id"));
        }
        else for (JsonElement raw : current.state.getAsJsonArray("items")) {
            JsonObject item = raw.getAsJsonObject();
            if (item.has("handle")) shares.retainForSharing(required(item, "handle"));
        }
        flows.remove(current);
    }

    private synchronized void update(Flow current, Consumer<JsonObject> mutation) {
        if (current.canceled) return;
        mutation.accept(current.state);
        publish();
    }

    private synchronized void progress(Flow current, long completed, long total, Consumer<JsonObject> mutation) {
        if (current.canceled) return;
        mutation.accept(current.state);
        long now = android.os.SystemClock.elapsedRealtime();
        if (completed == 0 || completed == total || now - current.lastProgress >= 100) {
            current.lastProgress = now;
            publish();
        }
    }

    private synchronized void publish() {
        JsonObject event = snapshot();
        subscribers.forEach(subscriber -> subscriber.accept(event.deepCopy()));
    }

    private Flow topFlow() {
        return flows.isEmpty() ? null : flows.get(flows.size() - 1);
    }

    private synchronized Flow requireFlow(String id) {
        for (Flow current : flows) {
            if (current.id.equals(id)) return current;
        }
        throw new IllegalArgumentException("This session has ended.");
    }

    private void stop(Flow current) {
        current.canceled = true;
        cancellation.execute(() -> closeClients(current));
    }

    private void closeClients(Flow current) {
        if (current.featureQuery != null) current.featureQuery.close();
        if (current.transfer != null) current.transfer.close();
        if (current.trust != null) current.trust.close();
    }

    private void ensureCurrent(Flow current) throws java.io.IOException {
        if (current.canceled) {
            closeClients(current);
            throw new java.io.IOException("Share canceled.");
        }
    }

    private static boolean terminal(Flow current) {
        return java.util.Arrays.asList("completed", "partial", "failed", "canceled").contains(text(current.state, "phase", ""));
    }

    private void markSucceeded() {
        context.getSharedPreferences("usage", 0).edit().putBoolean("succeeded", true).apply();
    }

    private static void requireDelivered(JsonObject result) {
        if (!result.has("accepted") || !result.get("accepted").getAsBoolean()) {
            throw new IllegalStateException("The computer did not confirm receipt. Check whether it received the item.");
        }
    }

    private static List<String> hosts(JsonObject endpoint) {
        List<String> result = new ArrayList<>();
        for (JsonElement host : endpoint.getAsJsonArray("hosts")) result.add(host.getAsString());
        return result;
    }

    private static void validateEndpoint(JsonObject endpoint) {
        if (endpoint == null || !endpoint.has("hosts") || endpoint.getAsJsonArray("hosts").isEmpty()) {
            throw new IllegalArgumentException("Missing computer address.");
        }
        if (endpoint.getAsJsonArray("hosts").size() > 32) throw new IllegalArgumentException("Too many computer addresses.");
        for (String host : hosts(endpoint)) {
            if (host.isEmpty() || host.length() > 256 || host.contains("/") || host.contains("@")) {
                throw new IllegalArgumentException("Invalid computer address.");
            }
        }
        for (String name : java.util.Arrays.asList("httpPort", "tlsPort")) {
            int port = endpoint.get(name).getAsInt();
            if (port < 1 || port > 65535) throw new IllegalArgumentException("Invalid computer port.");
        }
    }

    public static String required(JsonObject object, String name) {
        String value = text(object, name, "");
        if (value.isEmpty()) throw new IllegalArgumentException("Missing parameter: " + name);
        return value;
    }

    public static String text(JsonObject object, String name, String fallback) {
        return object != null && object.has(name) && !object.get(name).isJsonNull() ? object.get(name).getAsString() : fallback;
    }

}
