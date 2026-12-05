/*
 * Purpose: Negotiate PC trust without exposing native keys or relying on browser networking.
 * Author: GPT-6 (Codex)
 * Created: 2026-12-05
 */
package net.boldman.snapget.protocol;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParseException;
import com.google.gson.JsonParser;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URI;
import java.net.URISyntaxException;
import java.nio.charset.StandardCharsets;
import java.security.GeneralSecurityException;
import java.security.SecureRandom;
import java.security.cert.CertificateException;
import java.security.cert.X509Certificate;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicReference;
import net.boldman.snapget.security.DeviceCertificate;
import net.boldman.snapget.security.PinnedPeer;
import net.boldman.snapget.security.TrustCrypto;

/** One synchronous native trust negotiation, called on a worker and canceled from its owner. */
public final class TrustSessionClient implements AutoCloseable {
    private static final String PREFIX = "/api/instant-share/v1";
    private static final int RESPONSE_LIMIT = 1024 * 1024;
    private final List<String> hosts;
    private final int port;
    private final String sessionId;
    private final String correlationId;
    private final String expectedDeviceId;
    private final X509Certificate localCertificate;
    private final String deviceName;
    private final SecureRandom random = new SecureRandom();
    private final byte[] privateKey = TrustCrypto.generatePrivateKey(random);
    private final byte[] mobilePublicKey = TrustCrypto.publicKey(privateKey);
    private final byte[] mobileNonce = new byte[32];
    private final AtomicBoolean closed = new AtomicBoolean();
    private final AtomicReference<HttpURLConnection> active = new AtomicReference<>();
    private String selectedHost;
    private byte[] pcPublicKey;
    private byte[] sharedSecret;
    private byte[] sessionKey;
    private boolean confirmed;

    /** Create a bounded session; expectedDeviceId may be empty when first discovering a PC. */
    public TrustSessionClient(
        List<String> hosts, int port, String sessionId, String correlationId,
        String expectedDeviceId, X509Certificate localCertificate, String deviceName
    ) throws GeneralSecurityException {
        if (hosts == null || hosts.isEmpty() || port < 1 || port > 65535) {
            throw new IllegalArgumentException("Invalid PC endpoint");
        }
        requireHeader(sessionId);
        requireHeader(correlationId);
        DeviceCertificate.requireP256(localCertificate.getPublicKey());
        DeviceCertificate.deviceId(localCertificate);
        this.hosts = new ArrayList<>(hosts);
        this.port = port;
        this.sessionId = sessionId;
        this.correlationId = correlationId;
        this.expectedDeviceId = expectedDeviceId == null ? "" : expectedDeviceId;
        this.localCertificate = localCertificate;
        this.deviceName = deviceName;
        random.nextBytes(mobileNonce);
    }

    /** Establish ephemeral keys, falling back between addresses only during the safe handshake. */
    public synchronized void handshake(String payloadClass) throws IOException, GeneralSecurityException {
        requireOpen();
        if (sessionKey != null) throw new IllegalStateException("Handshake is already established");
        if (!Arrays.asList("text", "link", "image", "file").contains(payloadClass)) {
            throw new IllegalArgumentException("Unsupported mobile payload class");
        }
        JsonObject body = new JsonObject();
        body.addProperty("mobile_dh_public_key", TrustCrypto.encode(mobilePublicKey));
        body.addProperty("mobile_nonce", TrustCrypto.encode(mobileNonce));
        body.addProperty("mobile_port", 1);
        JsonArray addresses = new JsonArray();
        addresses.add("127.0.0.1");
        body.add("mobile_ip_list", addresses);
        body.addProperty("payload_class", payloadClass);
        body.addProperty("target_intent", Arrays.asList("image", "file").contains(payloadClass) ? "clipboard_or_file" : "clipboard_only");
        body.addProperty("trust_mode", "first_share");
        IOException lastError = null;
        for (String host : hosts) {
            JsonObject response;
            try {
                response = post(host, "/trust/handshake", body, 200);
            } catch (ProtocolException exception) {
                throw exception;
            } catch (IOException exception) {
                requireOpen();
                lastError = exception;
                continue;
            }
            byte[] peerKey = decodeField(response, "pc_dh_public_key");
            byte[] secret = TrustCrypto.sharedSecret(privateKey, peerKey);
            byte[] key = null;
            try {
                key = TrustCrypto.sessionKey(secret, decodeField(response, "pc_nonce"),
                    mobileNonce, decodeField(response, "kdf_context"));
                requireOpen();
                pcPublicKey = peerKey;
                sharedSecret = secret;
                sessionKey = key;
                selectedHost = host;
                return;
            } catch (RuntimeException | IOException exception) {
                Arrays.fill(secret, (byte) 0);
                if (key != null) Arrays.fill(key, (byte) 0);
                throw exception;
            }
        }
        throw lastError == null ? new IOException("No PC address is reachable") : lastError;
    }

    /** Ask the PC to display its PIN and authenticate its encrypted acknowledgment. */
    public synchronized void requestPin() throws IOException, GeneralSecurityException {
        requireEstablished();
        JsonObject body = new JsonObject();
        body.addProperty("action", "request_pin");
        body.addProperty("peer_device_name", deviceName);
        JsonObject acknowledgment = decrypt(post(selectedHost, "/trust/apply", encrypt(body), 202));
        if (!"accepted".equals(stringField(acknowledgment, "status"))) {
            throw new IOException("PC did not accept the PIN request");
        }
    }

    /** Confirm a user PIN or QR opt; rejected PINs keep this session available for explicit retry. */
    public synchronized X509Certificate confirm(String shortSecret)
        throws IOException, GeneralSecurityException {
        requireEstablished();
        JsonObject body = new JsonObject();
        body.addProperty("action", "confirm");
        body.addProperty("peer_device_name", deviceName);
        body.addProperty("pairing_auth", TrustCrypto.encode(TrustCrypto.pairingAuth(
            sharedSecret, shortSecret, pcPublicKey, mobilePublicKey)));
        body.addProperty("device_certificate_pem", DeviceCertificate.pem(localCertificate));
        JsonObject response = decrypt(post(selectedHost, "/trust/confirm", encrypt(body), 200));
        if (!"trusted".equals(stringField(response, "trust_status"))) {
            throw new CertificateException("PC did not confirm trust");
        }
        X509Certificate certificate = DeviceCertificate.parse(stringField(response, "device_certificate_pem"));
        String peerDeviceId = DeviceCertificate.deviceId(certificate);
        new PinnedPeer(certificate, expectedDeviceId.isEmpty() ? peerDeviceId : expectedDeviceId);
        requireOpen();
        confirmed = true;
        destroyKeys();
        return certificate;
    }

    /** Return the address that completed the authenticated trust exchange. */
    public synchronized String selectedHost() throws IOException {
        requireOpen();
        if (selectedHost == null) throw new IOException("Complete the handshake first");
        return selectedHost;
    }

    /** Interrupt active I/O and wipe ephemeral session keys after their owning flow ends. */
    @Override
    public void close() {
        closed.set(true);
        HttpURLConnection connection = active.getAndSet(null);
        if (connection != null) connection.disconnect();
        synchronized (this) {
            destroyKeys();
        }
    }

    private JsonObject encrypt(JsonObject body) throws IOException, GeneralSecurityException {
        requireEstablished();
        byte[] nonce = new byte[12];
        random.nextBytes(nonce);
        byte[] ciphertext = TrustCrypto.encrypt(sessionKey, nonce,
            body.toString().getBytes(StandardCharsets.UTF_8));
        JsonObject envelope = new JsonObject();
        envelope.addProperty("schema", TrustCrypto.ENVELOPE_SCHEMA);
        envelope.addProperty("nonce", TrustCrypto.encode(nonce));
        envelope.addProperty("ciphertext", TrustCrypto.encode(ciphertext));
        envelope.addProperty("encryption_alg", "aes-256-gcm");
        return envelope;
    }

    private JsonObject decrypt(JsonObject envelope) throws IOException, GeneralSecurityException {
        requireEstablished();
        if (!TrustCrypto.ENVELOPE_SCHEMA.equals(stringField(envelope, "schema"))) {
            throw new IOException("Unsupported trust envelope schema");
        }
        return parseObject(new String(TrustCrypto.decrypt(sessionKey,
            decodeField(envelope, "nonce"), decodeField(envelope, "ciphertext")), StandardCharsets.UTF_8));
    }

    private JsonObject post(String host, String path, JsonObject body, int expectedStatus) throws IOException {
        requireOpen();
        HttpURLConnection connection;
        try {
            URI uri = new URI("http", null, host, port, PREFIX + path, null, null);
            connection = (HttpURLConnection) uri.toURL().openConnection();
        } catch (URISyntaxException | IllegalArgumentException exception) {
            throw new IOException("Invalid PC endpoint", exception);
        }
        active.set(connection);
        try {
            requireOpen();
            connection.setConnectTimeout(3_000);
            connection.setReadTimeout(10_000);
            connection.setInstanceFollowRedirects(false);
            connection.setRequestMethod("POST");
            connection.setDoOutput(true);
            connection.setRequestProperty("Content-Type", "application/json");
            connection.setRequestProperty("X-Session-Id", sessionId);
            connection.setRequestProperty("X-Correlation-Id", correlationId);
            byte[] bytes = body.toString().getBytes(StandardCharsets.UTF_8);
            connection.setFixedLengthStreamingMode(bytes.length);
            try (OutputStream output = connection.getOutputStream()) {
                output.write(bytes);
            }
            int status = connection.getResponseCode();
            InputStream stream = status >= 400 ? connection.getErrorStream() : connection.getInputStream();
            JsonObject response;
            try (InputStream input = stream) {
                response = parseObject(readBody(input));
            }
            requireOpen();
            if (status != expectedStatus) {
                String code = response.has("error_code") ? stringField(response, "error_code") : "HTTP_REQUEST_FAILED";
                String message = response.has("message") ? stringField(response, "message") : "PC request failed";
                throw new ProtocolException(status, code, message);
            }
            return response;
        } finally {
            active.compareAndSet(connection, null);
            connection.disconnect();
        }
    }

    private String readBody(InputStream input) throws IOException {
        if (input == null) throw new IOException("PC returned an empty response");
        ByteArrayOutputStream output = new ByteArrayOutputStream();
        byte[] buffer = new byte[8192];
        int count;
        while ((count = input.read(buffer)) != -1) {
            requireOpen();
            if (output.size() + count > RESPONSE_LIMIT) throw new IOException("PC response exceeds size limit");
            output.write(buffer, 0, count);
        }
        return new String(output.toByteArray(), StandardCharsets.UTF_8);
    }

    private static JsonObject parseObject(String json) throws IOException {
        try {
            JsonElement value = JsonParser.parseString(json);
            if (!value.isJsonObject()) throw new IOException("PC response must be a JSON object");
            return value.getAsJsonObject();
        } catch (JsonParseException exception) {
            throw new IOException("PC returned invalid JSON", exception);
        }
    }

    private static String stringField(JsonObject object, String field) throws IOException {
        JsonElement value = object.get(field);
        if (value == null || !value.isJsonPrimitive() || !value.getAsJsonPrimitive().isString()) {
            throw new IOException("Missing or invalid PC field: " + field);
        }
        return value.getAsString();
    }

    private static byte[] decodeField(JsonObject object, String field) throws IOException {
        try {
            return TrustCrypto.decode(stringField(object, field));
        } catch (IllegalArgumentException exception) {
            throw new IOException("Invalid encoded PC field: " + field, exception);
        }
    }

    private void requireEstablished() throws IOException {
        requireOpen();
        if (confirmed) throw new IllegalStateException("Trust is already confirmed");
        if (sessionKey == null) throw new IllegalStateException("Complete the handshake first");
    }

    private void requireOpen() throws IOException {
        if (closed.get()) throw new IOException("Session canceled");
    }

    private void destroyKeys() {
        Arrays.fill(privateKey, (byte) 0);
        if (sharedSecret != null) Arrays.fill(sharedSecret, (byte) 0);
        if (sessionKey != null) Arrays.fill(sessionKey, (byte) 0);
    }

    private static void requireHeader(String value) {
        if (value == null || value.isEmpty() || value.length() > 256 ||
            value.chars().anyMatch(character -> character < 32 || character > 126)) {
            throw new IllegalArgumentException("Invalid session header");
        }
    }
}
