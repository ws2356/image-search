/*
 * Purpose: Prove device UUID, DER signature, and TLS pin behavior against real certificates.
 * Author: GPT-6 (Codex)
 * Created: 2026-12-05
 */
package net.boldman.snapget.security;

import static org.junit.jupiter.api.Assertions.*;

import com.sun.net.httpserver.HttpsConfigurator;
import com.sun.net.httpserver.HttpsServer;
import java.io.InputStream;
import java.net.InetSocketAddress;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.security.KeyFactory;
import java.security.KeyPair;
import java.security.KeyPairGenerator;
import java.security.KeyStore;
import java.security.PrivateKey;
import java.security.SecureRandom;
import java.security.cert.CertificateException;
import java.security.cert.X509Certificate;
import java.security.spec.ECGenParameterSpec;
import java.security.spec.PKCS8EncodedKeySpec;
import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.Properties;
import java.util.concurrent.TimeUnit;
import javax.net.ssl.HttpsURLConnection;
import javax.net.ssl.KeyManagerFactory;
import javax.net.ssl.SSLContext;
import javax.net.ssl.SSLException;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

class DeviceCertificateTest {
    private static final String DEVICE_ID = "00000000-0000-4000-8000-000000000002";
    private static final String PC_ID = "00000000-0000-4000-8000-000000000001";
    private static KeyPair identity;
    private static X509Certificate certificate;
    private static X509Certificate pcCertificate;
    private static final Properties vectors = new Properties();

    @BeforeAll
    static void createIdentity() throws Exception {
        identity = keyPair("secp256r1");
        certificate = DeviceCertificate.create(
            identity, DEVICE_ID, "Android 测试", Instant.now(), new SecureRandom());
        try (InputStream input = Files.newInputStream(
            Paths.get(System.getProperty("snapget.pcVectors"))
        )) {
            vectors.load(input);
        }
        pcCertificate = DeviceCertificate.parse(new String(
            TrustCrypto.decode(vectors.getProperty("pc_certificate")), StandardCharsets.US_ASCII));
    }

    @Test
    void preservesIdentityInPemAndDerExtensions() throws Exception {
        X509Certificate parsed = DeviceCertificate.parse(DeviceCertificate.pem(certificate));
        assertEquals(DEVICE_ID, DeviceCertificate.deviceId(parsed));
        parsed.verify(identity.getPublic());
        parsed.checkValidity();
        assertEquals("SHA256withECDSA", parsed.getSigAlgName());
    }

    @Test
    void unchangedPcParsesUuidAndVerifiesDerSessionSignature(@TempDir Path temp) throws Exception {
        Path pem = temp.resolve("android.pem");
        Files.write(pem, DeviceCertificate.pem(certificate).getBytes(StandardCharsets.US_ASCII));
        String sessionId = "session-中文";
        String signature = DeviceCertificate.signSession(identity.getPrivate(), sessionId);
        Process process = new ProcessBuilder(
            System.getProperty("snapget.python"),
            "mobile/instant-share-uniapp/scripts/verify-native-identity.py",
            pem.toString(), signature, sessionId, DEVICE_ID
        ).directory(Paths.get(System.getProperty("snapget.repository")).toFile())
            .redirectErrorStream(true).start();
        if (!process.waitFor(30, TimeUnit.SECONDS)) {
            process.destroyForcibly();
            fail("PC signature verifier did not finish");
        }
        String output = new String(readAll(process.getInputStream()), StandardCharsets.UTF_8);
        assertEquals(0, process.exitValue(), output);
    }

    @Test
    void readsActualPcCertificate() throws Exception {
        assertEquals(PC_ID, DeviceCertificate.deviceId(pcCertificate));
        new PinnedPeer(pcCertificate, PC_ID).checkServerTrusted(
            new X509Certificate[]{pcCertificate}, "ECDHE_ECDSA");
    }

    @Test
    void rejectsAnUnexpectedDeviceId() {
        assertThrows(CertificateException.class, () -> new PinnedPeer(pcCertificate, DEVICE_ID));
    }

    @Test
    void rejectsAnotherPublicKey() throws Exception {
        PinnedPeer pin = new PinnedPeer(pcCertificate, PC_ID);
        assertThrows(CertificateException.class,
            () -> pin.checkServerTrusted(new X509Certificate[]{certificate}, "ECDHE_ECDSA"));
    }

    @Test
    void acceptsAReissuedCertificateWithTheSamePairedPublicKey() throws Exception {
        X509Certificate reissued = DeviceCertificate.create(
            identity, DEVICE_ID, "Reissued", Instant.now(), new SecureRandom());
        new PinnedPeer(certificate, DEVICE_ID).checkServerTrusted(
            new X509Certificate[]{reissued}, "ECDHE_ECDSA");
    }

    @Test
    void rejectsExpiredCertificates() throws Exception {
        X509Certificate expired = DeviceCertificate.create(identity, DEVICE_ID, "Expired",
            Instant.now().minus(400, ChronoUnit.DAYS), new SecureRandom());
        assertThrows(CertificateException.class, () -> new PinnedPeer(certificate, DEVICE_ID)
            .checkServerTrusted(new X509Certificate[]{expired}, "ECDHE_ECDSA"));
    }

    @Test
    void rejectsNonP256IdentityKeys() throws Exception {
        KeyPair otherCurve = keyPair("secp384r1");
        assertThrows(CertificateException.class, () -> DeviceCertificate.create(
            otherCurve, DEVICE_ID, "Wrong curve", Instant.now(), new SecureRandom()));
    }

    @Test
    void pinnedHttpsWorksWithPcCertificateAndNoClientCertificate() throws Exception {
        HttpsServer server = pcTlsServer();
        try {
            HttpsURLConnection connection = connect(server);
            new PinnedPeer(pcCertificate, PC_ID).configure(connection);
            try {
                assertEquals(200, connection.getResponseCode());
                try (InputStream input = connection.getInputStream()) {
                    assertEquals("ok", new String(readAll(input), StandardCharsets.UTF_8));
                }
            } finally {
                connection.disconnect();
            }
        } finally {
            server.stop(0);
        }
    }

    @Test
    void realHttpsRejectsAKeyMismatch() throws Exception {
        HttpsServer server = pcTlsServer();
        try {
            HttpsURLConnection connection = connect(server);
            new PinnedPeer(certificate, DEVICE_ID).configure(connection);
            try {
                assertThrows(SSLException.class, connection::getResponseCode);
            } finally {
                connection.disconnect();
            }
        } finally {
            server.stop(0);
        }
    }

    private static KeyPair keyPair(String curve) throws Exception {
        KeyPairGenerator generator = KeyPairGenerator.getInstance("EC");
        generator.initialize(new ECGenParameterSpec(curve));
        return generator.generateKeyPair();
    }

    private static HttpsServer pcTlsServer() throws Exception {
        PrivateKey privateKey = KeyFactory.getInstance("EC").generatePrivate(
            new PKCS8EncodedKeySpec(TrustCrypto.decode(vectors.getProperty("pc_identity_private"))));
        KeyStore store = KeyStore.getInstance("PKCS12");
        store.load(null, null);
        char[] password = "test-only".toCharArray();
        store.setKeyEntry("pc", privateKey, password, new X509Certificate[]{pcCertificate});
        KeyManagerFactory keys = KeyManagerFactory.getInstance(KeyManagerFactory.getDefaultAlgorithm());
        keys.init(store, password);
        SSLContext context = SSLContext.getInstance("TLS");
        context.init(keys.getKeyManagers(), null, new SecureRandom());
        HttpsServer server = HttpsServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
        server.setHttpsConfigurator(new HttpsConfigurator(context));
        server.createContext("/test", (exchange) -> {
            byte[] body = "ok".getBytes(StandardCharsets.UTF_8);
            exchange.sendResponseHeaders(200, body.length);
            try (java.io.OutputStream output = exchange.getResponseBody()) {
                output.write(body);
            }
        });
        server.start();
        return server;
    }

    private static HttpsURLConnection connect(HttpsServer server) throws Exception {
        HttpsURLConnection connection = (HttpsURLConnection) new URL(
            "https://127.0.0.1:" + server.getAddress().getPort() + "/test").openConnection();
        connection.setConnectTimeout(5_000);
        connection.setReadTimeout(5_000);
        connection.setRequestMethod("POST");
        return connection;
    }

    private static byte[] readAll(InputStream input) throws java.io.IOException {
        java.io.ByteArrayOutputStream output = new java.io.ByteArrayOutputStream();
        byte[] buffer = new byte[4096];
        int count;
        while ((count = input.read(buffer)) != -1) output.write(buffer, 0, count);
        return output.toByteArray();
    }
}
