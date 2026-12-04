/*
 * Purpose: Exercise full encrypted PIN and QR confirmation against the real PC HTTP routes.
 * Author: GPT-6 (Codex)
 * Created: 2026-12-05
 */
package net.boldman.snapget.protocol;

import static org.junit.jupiter.api.Assertions.*;

import java.io.BufferedReader;
import java.io.IOException;
import java.io.InputStreamReader;
import java.net.InetAddress;
import java.net.ServerSocket;
import java.net.Socket;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.security.KeyPairGenerator;
import java.security.SecureRandom;
import java.security.cert.CertificateException;
import java.security.cert.X509Certificate;
import java.security.spec.ECGenParameterSpec;
import java.time.Instant;
import java.util.Arrays;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;
import net.boldman.snapget.security.DeviceCertificate;
import org.junit.jupiter.api.AfterAll;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

class TrustSessionClientTest {
    private static final String PC_ID = "00000000-0000-4000-8000-000000000001";
    @TempDir
    static Path fixtureDirectory;
    private static Process pc;
    private static int httpPort;
    private static X509Certificate certificate;

    @BeforeAll
    static void startPc() throws Exception {
        KeyPairGenerator generator = KeyPairGenerator.getInstance("EC");
        generator.initialize(new ECGenParameterSpec("secp256r1"));
        certificate = DeviceCertificate.create(generator.generateKeyPair(),
            "00000000-0000-4000-8000-000000000002", "Android integration fixture",
            Instant.now(), new SecureRandom());
        pc = new ProcessBuilder(
            System.getProperty("snapget.python"),
            "mobile/instant-share-uniapp/scripts/pc-trust-fixture.py", fixtureDirectory.toString()
        ).directory(Paths.get(System.getProperty("snapget.repository")).toFile())
            .redirectError(fixtureDirectory.resolve("pc.log").toFile()).start();
        BufferedReader reader = new BufferedReader(
            new InputStreamReader(pc.getInputStream(), StandardCharsets.UTF_8));
        String ready;
        try {
            ready = CompletableFuture.supplyAsync(() -> {
                try {
                    return reader.readLine();
                } catch (IOException exception) {
                    throw new RuntimeException(exception);
                }
            }).get(20, TimeUnit.SECONDS);
        } catch (Exception exception) {
            pc.destroyForcibly();
            throw exception;
        }
        assertNotNull(ready, new String(Files.readAllBytes(
            fixtureDirectory.resolve("pc.log")), StandardCharsets.UTF_8));
        assertTrue(ready.startsWith("READY "), ready);
        httpPort = Integer.parseInt(ready.substring(6));
    }

    @AfterAll
    static void stopPc() throws Exception {
        if (pc == null) return;
        if (pc.isAlive()) {
            pc.getOutputStream().write('\n');
            pc.getOutputStream().flush();
            if (!pc.waitFor(10, TimeUnit.SECONDS)) pc.destroyForcibly();
        }
    }

    @Test
    void completesFirstPinPairingWithPc() throws Exception {
        try (TrustSessionClient client = client("pin-session", PC_ID)) {
            client.handshake("text");
            client.requestPin();
            String pin = pin("pin-session");
            assertTrue(pin.matches("\\d{4}"));
            X509Certificate peer = client.confirm(pin);
            assertEquals(PC_ID, DeviceCertificate.deviceId(peer));
        }
    }

    @Test
    void preservesSessionForExplicitRetryAfterWrongPin() throws Exception {
        try (TrustSessionClient client = client("retry-session", PC_ID)) {
            client.handshake("image");
            client.requestPin();
            ProtocolException error = assertThrows(ProtocolException.class, () -> client.confirm("wrong-pin"));
            assertEquals(403, error.statusCode);
            assertEquals("PIN_MISMATCH_OR_REJECTED", error.errorCode);
            assertEquals(PC_ID, DeviceCertificate.deviceId(client.confirm(pin("retry-session"))));
        }
    }

    @Test
    void confirmsQrOptWithoutRequestingPin() throws Exception {
        try (TrustSessionClient client = client("qr-session", PC_ID)) {
            client.handshake("text");
            X509Certificate peer = client.confirm("qr-opt-fixture");
            assertEquals(PC_ID, DeviceCertificate.deviceId(peer));
            assertFalse(Files.exists(fixtureDirectory.resolve("pin-qr-session.txt")));
        }
    }

    @Test
    void rejectsCertificateForAnotherExpectedPc() throws Exception {
        try (TrustSessionClient client = client("wrong-peer-session", "another-pc")) {
            client.handshake("link");
            client.requestPin();
            assertThrows(CertificateException.class, () -> client.confirm(pin("wrong-peer-session")));
        }
    }

    @Test
    void fallsBackToAnotherAddressDuringHandshake() throws Exception {
        try (TrustSessionClient client = new TrustSessionClient(
            Arrays.asList("127.0.0.2", "127.0.0.1"), httpPort,
            "fallback-session", "fallback-correlation", PC_ID, certificate, "Android"
        )) {
            client.handshake("text");
            client.requestPin();
            assertEquals(PC_ID, DeviceCertificate.deviceId(client.confirm(pin("fallback-session"))));
        }
    }

    @Test
    void closesBeforeSendingAnyRequest() throws Exception {
        TrustSessionClient client = client("canceled-session", PC_ID);
        client.close();
        assertThrows(IOException.class, () -> client.handshake("text"));
        assertThrows(IOException.class, client::requestPin);
    }

    @Test
    void cancellationInterruptsAHandshakeWaitingForNetworkResponse() throws Exception {
        CountDownLatch requestStarted = new CountDownLatch(1);
        CountDownLatch releaseServer = new CountDownLatch(1);
        ExecutorService executor = Executors.newFixedThreadPool(2);
        try (ServerSocket stalledPc = new ServerSocket(0, 1, InetAddress.getByName("127.0.0.1"));
             TrustSessionClient client = new TrustSessionClient(
                 Arrays.asList("127.0.0.1"), stalledPc.getLocalPort(), "stalled-session",
                 "stalled-correlation", PC_ID, certificate, "Android"
             )) {
            executor.submit(() -> {
                try (Socket socket = stalledPc.accept()) {
                    BufferedReader input = new BufferedReader(
                        new InputStreamReader(socket.getInputStream(), StandardCharsets.US_ASCII));
                    String line;
                    while ((line = input.readLine()) != null && !line.isEmpty()) {}
                    requestStarted.countDown();
                    releaseServer.await(10, TimeUnit.SECONDS);
                } catch (Exception exception) {
                    throw new RuntimeException(exception);
                }
            });
            CompletableFuture<Void> handshake = CompletableFuture.runAsync(() -> {
                assertThrows(IOException.class, () -> client.handshake("text"));
            }, executor);
            assertTrue(requestStarted.await(3, TimeUnit.SECONDS));
            CompletableFuture.runAsync(client::close).get(3, TimeUnit.SECONDS);
            handshake.get(3, TimeUnit.SECONDS);
        } finally {
            releaseServer.countDown();
            executor.shutdownNow();
        }
    }

    private static TrustSessionClient client(String sessionId, String expectedId) throws Exception {
        return new TrustSessionClient(Arrays.asList("127.0.0.1"), httpPort, sessionId,
            sessionId + "-correlation", expectedId, certificate, "Android integration fixture");
    }

    private static String pin(String sessionId) throws IOException {
        return new String(Files.readAllBytes(
            fixtureDirectory.resolve("pin-" + sessionId + ".txt")), StandardCharsets.US_ASCII);
    }
}
