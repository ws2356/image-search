/*
 * Purpose: Verify signed streaming transfers, revisit and QR claim semantics against unchanged PC code.
 * Author: GPT-6 (Codex)
 * Created: 2026-12-05
 */
package net.boldman.snapget.protocol;

import static org.junit.jupiter.api.Assertions.*;

import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import java.io.BufferedReader;
import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.security.KeyPair;
import java.security.KeyPairGenerator;
import java.security.SecureRandom;
import java.security.cert.X509Certificate;
import java.security.spec.ECGenParameterSpec;
import java.time.Instant;
import java.util.Arrays;
import java.util.UUID;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.TimeUnit;
import net.boldman.snapget.security.DeviceCertificate;
import org.junit.jupiter.api.AfterAll;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

class TransferClientTest {
    private static final String PC_ID = "00000000-0000-4000-8000-000000000001";
    @TempDir static Path directory;
    private static Process pc;
    private static int httpPort;
    private static int tlsPort;
    private static int controlPort;
    private static X509Certificate local;
    private static X509Certificate peer;
    private static KeyPair identity;
    private static JsonObject links;

    @BeforeAll
    static void start() throws Exception {
        KeyPairGenerator generator = KeyPairGenerator.getInstance("EC");
        generator.initialize(new ECGenParameterSpec("secp256r1"));
        identity = generator.generateKeyPair();
        local = DeviceCertificate.create(identity, UUID.randomUUID().toString(),
            "Android fixture", Instant.now(), new SecureRandom());
        pc = new ProcessBuilder(System.getProperty("snapget.python"),
            "mobile/instant-share-uniapp/scripts/pc-transfer-fixture.py", directory.toString())
            .directory(Paths.get(System.getProperty("snapget.repository")).toFile())
            .redirectError(directory.resolve("pc.log").toFile()).start();
        BufferedReader output = new BufferedReader(new InputStreamReader(pc.getInputStream(), StandardCharsets.UTF_8));
        String ready = CompletableFuture.supplyAsync(() -> {
            try { return output.readLine(); } catch (IOException exception) { throw new RuntimeException(exception); }
        }).get(20, TimeUnit.SECONDS);
        assertNotNull(ready, new String(Files.readAllBytes(directory.resolve("pc.log")), StandardCharsets.UTF_8));
        assertTrue(ready.startsWith("READY "), ready);
        String[] ports = ready.split(" ");
        httpPort = Integer.parseInt(ports[1]);
        tlsPort = Integer.parseInt(ports[2]);
        controlPort = Integer.parseInt(ports[3]);
        peer = DeviceCertificate.parse(new String(Files.readAllBytes(directory.resolve("pc.pem")), StandardCharsets.US_ASCII));
        links = JsonParser.parseString(new String(Files.readAllBytes(directory.resolve("links.json")), StandardCharsets.UTF_8)).getAsJsonObject();
    }

    @AfterAll
    static void stop() throws Exception {
        if (pc == null || !pc.isAlive()) return;
        pc.getOutputStream().write('\n');
        pc.getOutputStream().flush();
        if (!pc.waitFor(15, TimeUnit.SECONDS)) pc.destroyForcibly();
    }

    @Test
    void queriesFeaturesThroughTheRealPcHttpRoute() throws Exception {
        try (FeatureQueryClient client = new FeatureQueryClient(Arrays.asList("127.0.0.1"), httpPort)) {
            assertEquals(FeatureQueryClient.Status.SUPPORTED,
                client.query(Arrays.asList(FeatureQueryClient.FILE_UPLOAD)).status);
            FeatureQueryClient.Result result = client.query(Arrays.asList(FeatureQueryClient.FILE_UPLOAD, "future"));
            assertEquals(FeatureQueryClient.Status.UNSUPPORTED, result.status);
            assertEquals(Arrays.asList("future"), result.unsupportedFeatures);
        }
    }

    @Test
    void queriesLegacyUnsupportedAndUpgradedPcWithoutStartingPairing() throws Exception {
        JsonObject before = featureMode("supported");
        try (FeatureQueryClient client = new FeatureQueryClient(Arrays.asList("127.0.0.1"), httpPort)) {
            for (String mode : Arrays.asList("old", "old405", "unsupported", "supported")) {
                featureMode(mode);
                assertEquals("supported".equals(mode) ? FeatureQueryClient.Status.SUPPORTED :
                    FeatureQueryClient.Status.UNSUPPORTED,
                    client.query(Arrays.asList(FeatureQueryClient.FILE_UPLOAD)).status);
            }
        } finally {
            JsonObject after = featureMode("supported");
            assertEquals(before.get("handshakes"), after.get("handshakes"));
            assertEquals(before.get("uploadRequests"), after.get("uploadRequests"));
            assertEquals(before.get("featureQueries").getAsInt() + 4, after.get("featureQueries").getAsInt());
        }
    }

    private static JsonObject featureMode(String mode) throws IOException {
        try (java.io.InputStream input = new java.net.URL(
            "http://127.0.0.1:" + controlPort + "/features/" + mode).openStream()) {
            return JsonParser.parseReader(new InputStreamReader(input, StandardCharsets.UTF_8)).getAsJsonObject();
        }
    }

    @Test
    void sendsUnicodeTextAndRevisitsWithoutAnotherHandshake() throws Exception {
        String session = pair("text");
        try (TransferClient client = client(session)) {
            assertTrue(client.sendText("Android → PC 中文").get("accepted").getAsBoolean());
        }
        try (TransferClient revisit = client(UUID.randomUUID().toString())) {
            assertTrue(revisit.sendText("revisit").get("accepted").getAsBoolean());
        }
        String clipboard = new String(Files.readAllBytes(directory.resolve("clipboard.ndjson")), StandardCharsets.UTF_8);
        assertTrue(clipboard.contains("Android → PC 中文"));
        assertTrue(clipboard.contains("revisit"));
    }

    @Test
    void uploadsMultipleRawImagesSequentiallyWithinOneSession() throws Exception {
        String session = pair("image");
        byte[] first = new byte[]{1, 2, 3, 4};
        byte[] second = new byte[]{5, 6, 7};
        try (TransferClient client = client(session)) {
            assertTrue(client.sendImage(new ByteArrayInputStream(first), first.length, "image/png", "first.png", 2,
                (completed, total) -> {}).get("accepted").getAsBoolean());
            assertTrue(client.sendImage(new ByteArrayInputStream(second), second.length, "image/png", "second.png", 2,
                (completed, total) -> {}).get("accepted").getAsBoolean());
        }
        assertArrayEquals(first, Files.readAllBytes(directory.resolve("uploads/first.png")));
        assertArrayEquals(second, Files.readAllBytes(directory.resolve("uploads/second.png")));
    }

    @Test
    void uploadsOrdinaryFileBatchesAndEmptyFilesOnRevisit() throws Exception {
        String session = pair("file");
        byte[] bytes = "ordinary file 中文".getBytes(StandardCharsets.UTF_8);
        try (TransferClient client = client(session)) {
            for (String filename : Arrays.asList("document.txt", "资料.zip")) {
                assertTrue(client.sendFile(new ByteArrayInputStream(bytes), bytes.length,
                    "application/octet-stream", filename, 2, false, (completed, total) -> {}).get("accepted").getAsBoolean());
                assertArrayEquals(bytes, Files.readAllBytes(directory.resolve("uploads/" + filename)));
            }
            ProtocolException excess = assertThrows(ProtocolException.class, () -> client.sendFile(
                new ByteArrayInputStream(bytes), bytes.length, "application/octet-stream", "excess.bin", 2,
                false, (completed, total) -> {}));
            assertEquals("TRANSFER_LIMIT_EXCEEDED", excess.errorCode);
        }
        try (TransferClient revisit = client(UUID.randomUUID().toString())) {
            assertTrue(revisit.sendFile(new ByteArrayInputStream(new byte[0]), 0, "application/octet-stream",
                "empty.bin", 1, false, (completed, total) -> {}).get("accepted").getAsBoolean());
            assertEquals(0, Files.size(directory.resolve("uploads/empty.bin")));
        }
    }

    @Test
    void receivesInlineKindsAndClaimsThemThroughDownload() throws Exception {
        for (String kind : Arrays.asList("text", "html", "link")) {
            try (TransferClient client = qr(kind)) {
                JsonObject manifest = client.manifest();
                JsonObject item = manifest.getAsJsonArray("files").get(0).getAsJsonObject();
                assertEquals(kind, item.get("type").getAsString());
                Path output = directory.resolve(kind + ".received");
                client.download(0, output, 0, (completed, total) -> {});
                assertEquals(item.get("content").getAsString(),
                    new String(Files.readAllBytes(output), StandardCharsets.UTF_8));
                assertEquals("expired", client.manifest().get("status").getAsString());
            }
        }
    }

    @Test
    void keepsBatchDownloadsAvailableAfterTheFirstFileIsClaimed() throws Exception {
        try (TransferClient client = qr("batch")) {
            assertEquals(2, client.manifest().get("file_count").getAsInt());
            for (int index = 0; index < 2; index++) {
                Path output = directory.resolve("batch-" + index);
                client.download(index, output, 1024 * 1024, (completed, total) -> {});
                assertArrayEquals(Files.readAllBytes(directory.resolve("source.bin")), Files.readAllBytes(output));
                assertFalse(Files.exists(output.resolveSibling(output.getFileName() + ".part")));
            }
        }
    }

    @Test
    void deletesPartialFileAfterSizeMismatchAndAllowsExplicitRetry() throws Exception {
        try (TransferClient client = qr("file")) {
            Path output = directory.resolve("retry.received");
            assertThrows(IOException.class, () -> client.download(0, output, 4, (completed, total) -> {}));
            assertFalse(Files.exists(output));
            assertFalse(Files.exists(directory.resolve("retry.received.part")));
            client.download(0, output, 1024 * 1024, (completed, total) -> {});
            assertEquals(1024 * 1024, Files.size(output));
        }
    }

    @Test
    void rejectsAnUntrustedSigningIdentityBeforeDeliveringText() throws Exception {
        KeyPairGenerator generator = KeyPairGenerator.getInstance("EC");
        generator.initialize(new ECGenParameterSpec("secp256r1"));
        KeyPair other = generator.generateKeyPair();
        X509Certificate otherCertificate = DeviceCertificate.create(other, UUID.randomUUID().toString(),
            "untrusted", Instant.now(), new SecureRandom());
        try (TransferClient client = new TransferClient("127.0.0.1", tlsPort, UUID.randomUUID().toString(),
            "correlation", otherCertificate, other.getPrivate(), peer, PC_ID)) {
            ProtocolException exception = assertThrows(ProtocolException.class, () -> client.sendText("must not deliver"));
            assertEquals("TRUSTED_KEY_NOT_FOUND", exception.errorCode);
        }
    }

    @Test
    void cancellationFromProgressDeletesPartialDownload() throws Exception {
        try (TransferClient client = qr("cancellation")) {
            Path output = directory.resolve("canceled.received");
            assertThrows(IOException.class, () -> client.download(0, output, 1024 * 1024, (completed, total) -> {
                if (completed > 0) client.close();
            }));
            assertFalse(Files.exists(output));
            assertFalse(Files.exists(directory.resolve("canceled.received.part")));
            assertThrows(IOException.class, client::manifest);
        }
    }

    @Test
    void selectsAnotherAddressBeforeSendingAnUpload() throws Exception {
        assertEquals("127.0.0.1", TransferClient.selectHost(
            Arrays.asList("127.0.0.2", "127.0.0.1"), tlsPort, peer, PC_ID, () -> false));
    }

    private static String pair(String type) throws Exception {
        String session = UUID.randomUUID().toString();
        try (TrustSessionClient trust = new TrustSessionClient(Arrays.asList("127.0.0.1"),
            httpPort, session, session, PC_ID, local, "Android fixture")) {
            trust.handshake(type);
            trust.requestPin();
            trust.confirm(new String(Files.readAllBytes(directory.resolve("pin-" + session + ".txt")), StandardCharsets.US_ASCII));
        }
        return session;
    }

    private static TransferClient qr(String kind) throws Exception {
        JsonObject link = links.getAsJsonObject(kind);
        String session = link.get("sessionId").getAsString();
        try (TrustSessionClient trust = new TrustSessionClient(Arrays.asList("127.0.0.1"),
            httpPort, session, session, PC_ID, local, "Android fixture")) {
            trust.handshake("text");
            trust.confirm(link.get("optCode").getAsString());
        }
        return client(session);
    }

    private static TransferClient client(String session) throws Exception {
        return new TransferClient("127.0.0.1", tlsPort, session, session,
            local, identity.getPrivate(), peer, PC_ID);
    }
}
