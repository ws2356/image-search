/*
 * Purpose: Persist authenticated peer certificates atomically without inventing device presence.
 * Author: GPT-6 (Codex)
 * Created: 2026-12-05
 */
package net.boldman.snapget.platform;

import android.content.Context;
import android.util.AtomicFile;
import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import java.io.File;
import java.io.FileNotFoundException;
import java.io.FileOutputStream;
import java.nio.charset.StandardCharsets;
import java.security.cert.X509Certificate;
import net.boldman.snapget.security.DeviceCertificate;
import net.boldman.snapget.security.PinnedPeer;

/** Certificate contents stay native; the UI receives device names and identifiers only. */
public final class TrustRepository {
    private final AtomicFile file;
    private final JsonObject peers;

    public TrustRepository(Context context) throws Exception {
        file = new AtomicFile(new File(context.getFilesDir(), "trusted-peers.json"));
        JsonObject stored;
        try {
            stored = JsonParser.parseString(new String(file.readFully(), StandardCharsets.UTF_8)).getAsJsonObject();
        } catch (FileNotFoundException exception) {
            stored = new JsonObject();
        }
        peers = stored;
    }

    public synchronized X509Certificate certificate(String deviceId) throws Exception {
        if (!peers.has(deviceId)) return null;
        X509Certificate certificate = DeviceCertificate.parse(peers.getAsJsonObject(deviceId).get("certificate").getAsString());
        new PinnedPeer(certificate, deviceId);
        return certificate;
    }

    public synchronized JsonArray list() {
        JsonArray result = new JsonArray();
        for (java.util.Map.Entry<String, JsonElement> entry : peers.entrySet()) {
            JsonObject peer = new JsonObject();
            peer.addProperty("deviceId", entry.getKey());
            peer.addProperty("name", entry.getValue().getAsJsonObject().get("name").getAsString());
            JsonElement endpoint = entry.getValue().getAsJsonObject().get("endpointId");
            peer.addProperty("endpointId", endpoint == null ? "" : endpoint.getAsString());
            result.add(peer);
        }
        return result;
    }

    public synchronized void save(String name, String endpointId, X509Certificate certificate) throws Exception {
        String deviceId = DeviceCertificate.deviceId(certificate);
        new PinnedPeer(certificate, deviceId);
        if (endpointId.isEmpty() && peers.has(deviceId)) {
            JsonObject previous = peers.getAsJsonObject(deviceId);
            endpointId = previous.has("endpointId") ? previous.get("endpointId").getAsString() : "";
            name = previous.get("name").getAsString();
        }
        JsonObject peer = new JsonObject();
        peer.addProperty("name", name);
        peer.addProperty("endpointId", endpointId);
        peer.addProperty("certificate", DeviceCertificate.pem(certificate));
        JsonObject updated = peers.deepCopy();
        updated.add(deviceId, peer);
        persist(updated);
        peers.add(deviceId, peer);
    }

    public synchronized void remove(String deviceId) throws Exception {
        JsonObject updated = peers.deepCopy();
        updated.remove(deviceId);
        persist(updated);
        peers.remove(deviceId);
    }

    private void persist(JsonObject value) throws Exception {
        FileOutputStream output = file.startWrite();
        try {
            output.write(value.toString().getBytes(StandardCharsets.UTF_8));
            file.finishWrite(output);
        } catch (Exception exception) {
            file.failWrite(output);
            throw exception;
        }
    }
}
