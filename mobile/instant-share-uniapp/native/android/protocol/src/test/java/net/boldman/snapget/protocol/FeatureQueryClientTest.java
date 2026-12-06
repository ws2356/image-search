/*
 * Purpose: Keep incompatible desktops distinct from failed queries and canceled attempts.
 * Author: GPT-6 (Codex)
 * Created: 2026-12-06
 */
package net.boldman.snapget.protocol;

import static org.junit.jupiter.api.Assertions.*;

import com.sun.net.httpserver.HttpServer;
import java.io.IOException;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;
import java.util.Collections;
import java.util.List;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;

class FeatureQueryClientTest {
    private HttpServer server;
    private ExecutorService executor;
    private volatile int status = 200;
    private volatile String body = "{\"features\":{\"mobile_to_pc.file_upload\":true}}";
    private volatile String query;
    private final AtomicInteger requests = new AtomicInteger();
    private final CountDownLatch started = new CountDownLatch(1);
    private final CountDownLatch release = new CountDownLatch(1);
    private volatile boolean stall;
    private final List<String> files = Collections.singletonList(FeatureQueryClient.FILE_UPLOAD);

    @BeforeEach
    void start() throws Exception {
        executor = Executors.newCachedThreadPool();
        server = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
        server.setExecutor(executor);
        server.createContext(FeatureQueryClient.PATH, exchange -> {
            requests.incrementAndGet();
            query = exchange.getRequestURI().getRawQuery();
            assertEquals("GET", exchange.getRequestMethod());
            assertNull(exchange.getRequestHeaders().getFirst("X-Session-Id"));
            started.countDown();
            if (stall) {
                try { release.await(15, TimeUnit.SECONDS); }
                catch (InterruptedException exception) { Thread.currentThread().interrupt(); }
            }
            byte[] bytes = body.getBytes(StandardCharsets.UTF_8);
            try {
                exchange.sendResponseHeaders(status, bytes.length);
                exchange.getResponseBody().write(bytes);
            } finally { exchange.close(); }
        });
        server.start();
    }

    @AfterEach
    void stop() {
        release.countDown();
        server.stop(0);
        executor.shutdownNow();
    }

    @Test
    void requiresStrictTrueAndEncodesMultipleFeatureParameters() throws Exception {
        body = "{\"features\":{\"mobile_to_pc.file_upload\":true,\"future & feature\":false}}";
        try (FeatureQueryClient client = client()) {
            FeatureQueryClient.Result result = client.query(Arrays.asList(files.get(0), "future & feature"));
            assertEquals(FeatureQueryClient.Status.UNSUPPORTED, result.status);
            assertEquals(Collections.singletonList("future & feature"), result.unsupportedFeatures);
            assertEquals("feature=mobile_to_pc.file_upload&feature=future+%26+feature", query);
        }
    }

    @Test
    void acceptsSupportedFeature() throws Exception {
        try (FeatureQueryClient client = client()) {
            assertEquals(FeatureQueryClient.Status.SUPPORTED, client.query(files).status);
        }
    }

    @ParameterizedTest
    @ValueSource(strings = {
        "{\"features\":{\"mobile_to_pc.file_upload\":false}}", "{\"features\":{}}"
    })
    void treatsFalseOrMissingFeatureAsUnsupported(String response) throws Exception {
        body = response;
        try (FeatureQueryClient client = client()) {
            assertEquals(files, client.query(files).unsupportedFeatures);
        }
    }

    @ParameterizedTest
    @ValueSource(ints = {404, 405})
    void treatsMissingFeatureQueryWithoutJsonAsOldDesktop(int responseStatus) throws Exception {
        status = responseStatus;
        body = "<html>Feature query unavailable</html>";
        List<String> requested = Arrays.asList(files.get(0), "future.feature");
        try (FeatureQueryClient client = client()) {
            FeatureQueryClient.Result result = client.query(requested);
            assertEquals(FeatureQueryClient.Status.UNSUPPORTED, result.status);
            assertEquals(requested, result.unsupportedFeatures);
        }
    }

    @ParameterizedTest
    @ValueSource(strings = {
        "", "broken", "[]", "null", "{}", "{\"features\":null}", "{\"features\":[]}",
        "{features:{\"mobile_to_pc.file_upload\":true}}",
        "{'features':{'mobile_to_pc.file_upload':true}}",
        "{\"features\":{\"mobile_to_pc.file_upload\":true}} {}",
        "{\"features\":{\"mobile_to_pc.file_upload\":\"true\"}}",
        "{\"features\":{\"mobile_to_pc.file_upload\":1}}",
        "{\"features\":{\"mobile_to_pc.file_upload\":null}}",
        "{\"features\":{\"mobile_to_pc.file_upload\":{}}}",
        "{\"features\":{\"mobile_to_pc.file_upload\":true,\"unknown\":1}}"
    })
    void malformedResponsesAreQueryErrors(String response) throws Exception {
        body = response;
        try (FeatureQueryClient client = client()) {
            assertThrows(IOException.class, () -> client.query(files));
        }
    }

    @ParameterizedTest
    @ValueSource(ints = {201, 301, 401, 403, 500, 503})
    void otherStatusesAreQueryErrors(int responseStatus) throws Exception {
        status = responseStatus;
        try (FeatureQueryClient client = client()) {
            assertThrows(IOException.class, () -> client.query(files));
        }
    }

    @ParameterizedTest
    @ValueSource(ints = {404, 405})
    void retriesQueryWithoutCachingAndSeesPcUpgrade(int responseStatus) throws Exception {
        try (FeatureQueryClient client = client()) {
            status = responseStatus;
            assertEquals(FeatureQueryClient.Status.UNSUPPORTED, client.query(files).status);
            status = 200;
            assertEquals(FeatureQueryClient.Status.SUPPORTED, client.query(files).status);
            assertEquals(2, requests.get());
        }
    }

    @Test
    void fallsBackBetweenAddresses() throws Exception {
        try (FeatureQueryClient client = new FeatureQueryClient(
            Arrays.asList("127.0.0.2", "127.0.0.1"), server.getAddress().getPort()
        )) {
            assertEquals(FeatureQueryClient.Status.SUPPORTED, client.query(files).status);
        }
    }

    @Test
    void unreachablePcIsAQueryError() throws Exception {
        try (FeatureQueryClient client = new FeatureQueryClient(
            Collections.singletonList("127.0.0.2"), server.getAddress().getPort()
        )) {
            assertThrows(IOException.class, () -> client.query(files));
        }
    }

    @Test
    void rejectsOversizeResponses() throws Exception {
        body = String.join("", Collections.nCopies(1024 * 1024 + 1, " "));
        try (FeatureQueryClient client = client()) {
            assertThrows(IOException.class, () -> client.query(files));
        }
    }

    @Test
    void textLinkAndImagePayloadsHaveNoDependencies() {
        for (String type : Arrays.asList("text", "link", "image")) {
            assertTrue(FeatureQueryClient.requiredFeatures(type).isEmpty());
        }
        assertEquals(files, FeatureQueryClient.requiredFeatures("file"));
    }

    @Test
    void timedOutPcIsAQueryError() throws Exception {
        stall = true;
        try (FeatureQueryClient client = client()) {
            assertThrows(java.net.SocketTimeoutException.class, () -> client.query(files));
        }
    }

    @Test
    void cancellationPreventsRequests() throws Exception {
        FeatureQueryClient client = client();
        client.close();
        assertThrows(IOException.class, () -> client.query(files));
        assertEquals(0, requests.get());
    }

    @Test
    void cancellationInterruptsWaitingQueryAndRejectsLateSuccess() throws Exception {
        stall = true;
        try (FeatureQueryClient client = client()) {
            CompletableFuture<Void> result = CompletableFuture.runAsync(() ->
                assertThrows(IOException.class, () -> client.query(files)), executor);
            assertTrue(started.await(3, TimeUnit.SECONDS));
            CompletableFuture.runAsync(client::close, executor).get(3, TimeUnit.SECONDS);
            release.countDown();
            result.get(3, TimeUnit.SECONDS);
        }
    }

    private FeatureQueryClient client() {
        return new FeatureQueryClient(Collections.singletonList("127.0.0.1"), server.getAddress().getPort());
    }
}
