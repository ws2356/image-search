/*
 * Purpose: Stream signed transfers through a single pinned PC connection without upload retries.
 * Author: GPT-6 (Codex)
 * Created: 2026-12-05
 */
package net.boldman.snapget.protocol;

import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.URI;
import java.net.Socket;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.security.GeneralSecurityException;
import java.security.PrivateKey;
import java.security.cert.X509Certificate;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicReference;
import javax.net.ssl.HttpsURLConnection;
import javax.net.ssl.SSLSocket;
import javax.net.ssl.SSLHandshakeException;
import net.boldman.snapget.security.DeviceCertificate;
import net.boldman.snapget.security.PinnedPeer;

/** One transfer session; its owner cancels I/O by closing this object. */
public final class TransferClient implements AutoCloseable {
    public interface Progress {
        void update(long completed, long total);
    }

    private final String host;
    private final int port;
    private final String sessionId;
    private final String correlationId;
    private final String deviceId;
    private final PrivateKey privateKey;
    private final PinnedPeer peer;
    private final AtomicBoolean closed = new AtomicBoolean();
    private final AtomicReference<HttpsURLConnection> active = new AtomicReference<>();

    /** Fall back between addresses before sending any upload bytes. */
    public static String selectHost(java.util.List<String> hosts, int port, X509Certificate certificate,
        String deviceId, java.util.function.BooleanSupplier canceled) throws IOException, GeneralSecurityException {
        PinnedPeer pin = new PinnedPeer(certificate, deviceId);
        IOException last = new IOException("No PC TLS address is reachable");
        for (String host : hosts) {
            if (canceled.getAsBoolean()) throw new IOException("Transfer canceled");
            try (Socket transport = new Socket()) {
                transport.connect(new InetSocketAddress(host, port), 3000);
                try (SSLSocket socket = (SSLSocket) pin.socketFactory().createSocket(transport, host, port, true)) {
                    socket.setSoTimeout(3000);
                    socket.startHandshake();
                    if (canceled.getAsBoolean()) throw new IOException("Transfer canceled");
                    return host;
                }
            } catch (SSLHandshakeException exception) {
                throw exception;
            } catch (IOException exception) {
                last = exception;
            }
        }
        throw last;
    }

    public TransferClient(String host, int port, String sessionId, String correlationId,
        X509Certificate localCertificate, PrivateKey privateKey,
        X509Certificate peerCertificate, String expectedDeviceId) throws GeneralSecurityException {
        if (port < 1 || port > 65535) throw new IllegalArgumentException("Invalid TLS port");
        requireHeader(sessionId);
        requireHeader(correlationId);
        this.host = host;
        this.port = port;
        this.sessionId = sessionId;
        this.correlationId = correlationId;
        this.deviceId = DeviceCertificate.deviceId(localCertificate);
        this.privateKey = privateKey;
        this.peer = new PinnedPeer(peerCertificate, expectedDeviceId);
    }

    /** Send UTF-8 text or a URL exactly once; ambiguous failures require a user decision. */
    public synchronized JsonObject sendText(String text) throws IOException, GeneralSecurityException {
        JsonObject body = new JsonObject();
        body.addProperty("text_utf8", text);
        byte[] bytes = body.toString().getBytes(StandardCharsets.UTF_8);
        return upload("/text", new ByteArrayInputStream(bytes), bytes.length,
            "application/json", null, 0, (completed, total) -> {});
    }

    /** Upload an image as the raw body, keeping only a small copy buffer in memory. */
    public synchronized JsonObject sendImage(InputStream input, long size, String contentType,
        String filename, int imageCount, Progress progress) throws IOException, GeneralSecurityException {
        return sendFile(input, size, contentType, filename, imageCount, true, progress);
    }

    /** Stream documents through the file endpoint; image-only batches keep the existing protocol. */
    public synchronized JsonObject sendFile(InputStream input, long size, String contentType,
        String filename, int count, boolean image, Progress progress) throws IOException, GeneralSecurityException {
        if (count < 1 || count > 10) throw new IllegalArgumentException("Invalid file count");
        return upload(image ? "/image" : "/file", input, size, contentType, filename, count, progress);
    }

    /** Discover inline content and downloadable items without claiming all files. */
    public synchronized JsonObject manifest() throws IOException, GeneralSecurityException {
        HttpsURLConnection connection = open("/manifest");
        try {
            connection.setFixedLengthStreamingMode(0);
            connection.getOutputStream().close();
            return response(connection);
        } finally {
            release(connection);
        }
    }

    /** Publish only complete downloads; delete partial bytes on error or cancellation. */
    public synchronized Path download(int index, Path destination, long expectedSize, Progress progress)
        throws IOException, GeneralSecurityException {
        if (index < 0) throw new IllegalArgumentException("Invalid file index");
        Path partial = destination.resolveSibling(destination.getFileName() + ".part");
        HttpsURLConnection connection = open("/download/" + index);
        try {
            connection.setFixedLengthStreamingMode(0);
            connection.getOutputStream().close();
            checkStatus(connection);
            long length = connection.getContentLengthLong();
            long total = expectedSize > 0 ? expectedSize : length;
            try (InputStream input = connection.getInputStream();
                 OutputStream output = Files.newOutputStream(partial)) {
                long completed = copy(input, output, total, progress);
                if (length >= 0 && completed != length ||
                    expectedSize > 0 && completed != expectedSize) {
                    throw new IOException("Incomplete download");
                }
            }
            requireOpen();
            Files.move(partial, destination, StandardCopyOption.REPLACE_EXISTING);
            return destination;
        } finally {
            Files.deleteIfExists(partial);
            release(connection);
        }
    }

    @Override
    public void close() {
        closed.set(true);
        HttpsURLConnection connection = active.getAndSet(null);
        if (connection != null) connection.disconnect();
    }

    private JsonObject upload(String path, InputStream input, long size, String contentType,
        String filename, int imageCount, Progress progress) throws IOException, GeneralSecurityException {
        HttpsURLConnection connection = open(path);
        try {
            requireHeader(contentType);
            connection.setRequestProperty("Content-Type", contentType);
            if (filename != null) {
                String asciiName = filename.replaceAll("[^\\x20-\\x7E]", "_");
                requireHeader(asciiName);
                connection.setRequestProperty("X-Instant-Share-Filename", asciiName);
                if ("/file".equals(path)) connection.setRequestProperty("X-Instant-Share-Filename-Encoded",
                    java.net.URLEncoder.encode(filename, "UTF-8"));
                connection.setRequestProperty("/file".equals(path) ? "X-File-Count" : "X-Image-Count", Integer.toString(imageCount));
            }
            if (size >= 0) connection.setFixedLengthStreamingMode(size);
            else connection.setChunkedStreamingMode(64 * 1024);
            try (OutputStream output = connection.getOutputStream()) {
                copy(input, output, size, progress);
            }
            return response(connection);
        } finally {
            release(connection);
        }
    }

    private HttpsURLConnection open(String path) throws IOException, GeneralSecurityException {
        requireOpen();
        HttpsURLConnection connection;
        try {
            connection = (HttpsURLConnection) new URI("https", null, host, port,
                "/api/instant-share/v1/transfer" + path, null, null).toURL().openConnection();
        } catch (Exception exception) {
            throw new IOException("Invalid PC TLS endpoint", exception);
        }
        active.set(connection);
        try {
            requireOpen();
            peer.configure(connection);
            connection.setConnectTimeout(3_000);
            connection.setReadTimeout(30_000);
            connection.setRequestMethod("POST");
            connection.setDoOutput(true);
            connection.setInstanceFollowRedirects(false);
            connection.setRequestProperty("X-Session-Id", sessionId);
            connection.setRequestProperty("X-Correlation-Id", correlationId);
            connection.setRequestProperty("X-Peer-Device-Id", deviceId);
            connection.setRequestProperty("X-Session-Signature",
                DeviceCertificate.signSession(privateKey, sessionId));
            connection.setRequestProperty("X-Session-Signature-Alg", DeviceCertificate.SIGNATURE_ALGORITHM);
            return connection;
        } catch (IOException | GeneralSecurityException | RuntimeException exception) {
            release(connection);
            throw exception;
        }
    }

    private long copy(InputStream input, OutputStream output, long total, Progress progress) throws IOException {
        byte[] buffer = new byte[64 * 1024];
        long completed = 0;
        int count;
        progress.update(0, total);
        while ((count = input.read(buffer)) != -1) {
            requireOpen();
            output.write(buffer, 0, count);
            completed += count;
            progress.update(completed, total);
        }
        requireOpen();
        return completed;
    }

    private JsonObject response(HttpsURLConnection connection) throws IOException {
        checkStatus(connection);
        try (InputStream input = connection.getInputStream()) {
            JsonObject result = readJson(input);
            requireOpen();
            return result;
        }
    }

    private void checkStatus(HttpsURLConnection connection) throws IOException {
        int status = connection.getResponseCode();
        if (status == 200) return;
        String code = "HTTP_REQUEST_FAILED";
        String message = "PC request failed (" + status + ")";
        try (InputStream input = connection.getErrorStream()) {
            JsonObject error = readJson(input);
            if (error.has("error_code")) code = error.get("error_code").getAsString();
            if (error.has("message")) message = error.get("message").getAsString();
        } catch (Exception ignored) {}
        throw new ProtocolException(status, code, message);
    }

    private JsonObject readJson(InputStream input) throws IOException {
        if (input == null) throw new IOException("Empty PC response");
        ByteArrayOutputStream output = new ByteArrayOutputStream();
        byte[] buffer = new byte[8192];
        int count;
        while ((count = input.read(buffer)) != -1) {
            requireOpen();
            if (output.size() + count > 4 * 1024 * 1024) throw new IOException("PC response too large");
            output.write(buffer, 0, count);
        }
        try {
            return JsonParser.parseString(new String(output.toByteArray(), StandardCharsets.UTF_8)).getAsJsonObject();
        } catch (RuntimeException exception) {
            throw new IOException("Invalid PC JSON response", exception);
        }
    }

    private void release(HttpsURLConnection connection) {
        active.compareAndSet(connection, null);
        connection.disconnect();
    }

    private void requireOpen() throws IOException {
        if (closed.get()) throw new IOException("Transfer canceled");
    }

    private static void requireHeader(String value) {
        if (value == null || value.isEmpty() || value.length() > 4096 ||
            value.chars().anyMatch(character -> character < 32 || character > 126)) {
            throw new IllegalArgumentException("Invalid transfer header");
        }
    }
}
