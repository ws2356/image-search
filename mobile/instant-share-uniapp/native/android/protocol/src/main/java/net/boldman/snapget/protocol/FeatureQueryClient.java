/*
 * Purpose: Check desktop feature support before starting a transfer or requesting trust.
 * Author: GPT-6 (Codex)
 * Created: 2026-12-06
 */
package net.boldman.snapget.protocol;

import com.google.gson.Gson;
import com.google.gson.GsonBuilder;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParseException;
import com.google.gson.Strictness;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URI;
import java.net.URISyntaxException;
import java.net.URLEncoder;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicReference;

/** One cancelable, uncached query with safe address fallback and bounded response reads. */
public final class FeatureQueryClient implements AutoCloseable {
    public static final String PATH = "/api/instant-share/v1/features";
    public static final String FILE_UPLOAD = "mobile_to_pc.file_upload";
    public static final String UNSUPPORTED = "PC_FEATURE_UNSUPPORTED";
    public static final String QUERY_FAILED = "PC_FEATURE_QUERY_FAILED";
    private static final int RESPONSE_LIMIT = 1024 * 1024;
    private static final Gson JSON = new GsonBuilder().setStrictness(Strictness.STRICT).create();
    private final List<String> hosts;
    private final int port;
    private final AtomicBoolean closed = new AtomicBoolean();
    private final AtomicReference<HttpURLConnection> active = new AtomicReference<>();

    public enum Status { SUPPORTED, UNSUPPORTED }

    /** Describe unsupported dependencies without exposing transport errors as incompatibility. */
    public static final class Result {
        public final Status status;
        public final List<String> unsupportedFeatures;

        private Result(List<String> unsupportedFeatures) {
            this.unsupportedFeatures = Collections.unmodifiableList(new ArrayList<>(unsupportedFeatures));
            status = unsupportedFeatures.isEmpty() ? Status.SUPPORTED : Status.UNSUPPORTED;
        }
    }

    /** Use the discovered HTTP port; this hint does not replace pinned TLS authentication. */
    public FeatureQueryClient(List<String> hosts, int port) {
        if (hosts == null || hosts.isEmpty() || port < 1 || port > 65535) {
            throw new IllegalArgumentException("Invalid PC endpoint");
        }
        this.hosts = new ArrayList<>(hosts);
        this.port = port;
    }

    /** Mixed attachments are staged as file batches, so the whole batch has one dependency. */
    public static List<String> requiredFeatures(String payloadClass) {
        return "file".equals(payloadClass) ? Collections.singletonList(FILE_UPLOAD) : Collections.emptyList();
    }

    /** Only a strict true enables a feature; I/O and malformed responses throw IOException. */
    public synchronized Result query(List<String> features) throws IOException {
        requireOpen();
        if (features.isEmpty()) return new Result(Collections.emptyList());
        List<String> requested = new ArrayList<>(features);
        StringBuilder query = new StringBuilder();
        for (String feature : requested) {
            if (feature == null || feature.isEmpty()) throw new IllegalArgumentException("Empty feature");
            if (query.length() > 0) query.append('&');
            query.append("feature=").append(URLEncoder.encode(feature, "UTF-8"));
        }
        IOException lastError = null;
        for (String host : hosts) {
            requireOpen();
            try {
                return queryHost(host, query.toString(), requested);
            } catch (IOException exception) {
                requireOpen();
                lastError = exception;
            }
        }
        throw lastError == null ? new IOException("No PC address is reachable") : lastError;
    }

    private Result queryHost(String host, String query, List<String> requested) throws IOException {
        HttpURLConnection connection;
        try {
            URI uri = new URI("http", null, host, port, PATH, null, null);
            connection = (HttpURLConnection) new java.net.URL(uri.toASCIIString() + "?" + query).openConnection();
        } catch (URISyntaxException | IllegalArgumentException exception) {
            throw new IOException("Invalid PC endpoint", exception);
        }
        active.set(connection);
        try {
            requireOpen();
            connection.setConnectTimeout(3_000);
            connection.setReadTimeout(10_000);
            connection.setInstanceFollowRedirects(false);
            connection.setUseCaches(false);
            connection.setRequestProperty("Cache-Control", "no-cache");
            connection.setRequestProperty("Accept", "application/json");
            int status = connection.getResponseCode();
            requireOpen();
            if (status == 404 || status == 405) return new Result(requested);
            if (status != 200) throw new IOException("Feature query returned HTTP " + status);
            JsonObject features;
            try (InputStream input = connection.getInputStream()) {
                JsonElement body = JSON.fromJson(readBody(input), JsonElement.class);
                if (body == null || !body.isJsonObject() || !body.getAsJsonObject().has("features") ||
                    !body.getAsJsonObject().get("features").isJsonObject()) {
                    throw new IOException("Invalid PC feature response");
                }
                features = body.getAsJsonObject().getAsJsonObject("features");
            } catch (JsonParseException exception) {
                throw new IOException("Invalid PC feature response", exception);
            }
            for (JsonElement value : features.asMap().values()) {
                if (!value.isJsonPrimitive() || !value.getAsJsonPrimitive().isBoolean()) {
                    throw new IOException("Invalid PC feature flag");
                }
            }
            List<String> unsupported = new ArrayList<>();
            for (String name : requested) {
                if (!features.has(name) || !features.get(name).getAsBoolean()) unsupported.add(name);
            }
            requireOpen();
            return new Result(unsupported);
        } finally {
            active.compareAndSet(connection, null);
            connection.disconnect();
        }
    }

    private String readBody(InputStream input) throws IOException {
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

    private void requireOpen() throws IOException {
        if (closed.get()) throw new IOException("Feature query canceled");
    }

    /** Interrupt an outstanding response; the owning flow also rejects any late completion. */
    @Override
    public void close() {
        closed.set(true);
        HttpURLConnection connection = active.getAndSet(null);
        if (connection != null) connection.disconnect();
    }
}
