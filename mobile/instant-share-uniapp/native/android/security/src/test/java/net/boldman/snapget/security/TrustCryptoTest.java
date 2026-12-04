/*
 * Purpose: Check Java/PC cryptographic compatibility and fail-closed validation.
 * Author: GPT-6 (Codex)
 * Created: 2026-12-05
 */
package net.boldman.snapget.security;

import static org.junit.jupiter.api.Assertions.*;

import java.io.InputStream;
import java.nio.file.Files;
import java.nio.file.Paths;
import java.security.GeneralSecurityException;
import java.util.Properties;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

class TrustCryptoTest {
    private static final Properties vectors = new Properties();

    @BeforeAll
    static void loadPcVectors() throws Exception {
        try (InputStream input = Files.newInputStream(
            Paths.get(System.getProperty("snapget.pcVectors"))
        )) {
            vectors.load(input);
        }
    }

    @Test
    void matchesFixedRfc7748Vector() {
        byte[] alicePrivate = hex("77076d0a7318a57d3c16c17251b26645df4c2f87ebc0992ab177fba51db92c2a");
        byte[] bobPublic = hex("de9edb7d7b7dc1b4d35b61c2ece435373f8343c85b78674dadfc7e146f882b4f");
        assertArrayEquals(
            hex("8520f0098930a754748b7ddcb43ef75a0dbf3a0d26381af4eba4a98eaa9b4e6a"),
            TrustCrypto.publicKey(alicePrivate));
        assertArrayEquals(
            hex("4a5d9d5ba4ce2de1728e3bf480350f25e07e21c947d19e3376f09b3c1e161742"),
            TrustCrypto.sharedSecret(alicePrivate, bobPublic));
    }

    @Test
    void x25519PublicKeyMatchesPc() {
        assertArrayEquals(bytes("mobile_public"), TrustCrypto.publicKey(bytes("mobile_private")));
    }

    @Test
    void x25519SecretMatchesPc() {
        assertArrayEquals(bytes("shared_secret"),
            TrustCrypto.sharedSecret(bytes("mobile_private"), bytes("pc_public")));
    }

    @Test
    void sessionKeyMatchesRealPcResolver() {
        assertArrayEquals(bytes("session_key"), TrustCrypto.sessionKey(
            bytes("shared_secret"), bytes("pc_nonce"), bytes("mobile_nonce"), bytes("kdf_context")));
    }

    @Test
    void pairingAuthMatchesRealPc() throws Exception {
        assertArrayEquals(bytes("pairing_auth"), TrustCrypto.pairingAuth(
            bytes("shared_secret"), "1234", bytes("pc_public"), bytes("mobile_public")));
    }

    @Test
    void encryptionMatchesPcEnvelopeByteForByte() throws Exception {
        assertEquals(vectors.getProperty("schema"), TrustCrypto.ENVELOPE_SCHEMA);
        assertArrayEquals(bytes("ciphertext"),
            TrustCrypto.encrypt(bytes("session_key"), bytes("nonce"), bytes("plaintext")));
    }

    @Test
    void decryptsPcEnvelope() throws Exception {
        assertArrayEquals(bytes("plaintext"),
            TrustCrypto.decrypt(bytes("session_key"), bytes("nonce"), bytes("ciphertext")));
    }

    @Test
    void rejectsModifiedAuthenticationTag() {
        byte[] damaged = bytes("ciphertext");
        damaged[damaged.length - 1] ^= 1;
        assertThrows(GeneralSecurityException.class,
            () -> TrustCrypto.decrypt(bytes("session_key"), bytes("nonce"), damaged));
    }

    @Test
    void rejectsLowOrderPeerPublicKey() {
        assertThrows(IllegalStateException.class,
            () -> TrustCrypto.sharedSecret(bytes("mobile_private"), new byte[32]));
    }

    @Test
    void rejectsMalformedLengths() {
        assertThrows(IllegalArgumentException.class,
            () -> TrustCrypto.sessionKey(new byte[32], new byte[31], new byte[32], new byte[1]));
        assertThrows(IllegalArgumentException.class,
            () -> TrustCrypto.encrypt(new byte[16], new byte[12], new byte[0]));
        assertThrows(IllegalArgumentException.class,
            () -> TrustCrypto.decrypt(new byte[32], new byte[11], new byte[16]));
    }

    @Test
    void preservesUrlSafeUnpaddedBase64() {
        byte[] data = {(byte) 255, (byte) 254};
        assertEquals("__4", TrustCrypto.encode(data));
        assertArrayEquals(data, TrustCrypto.decode("__4="));
        assertThrows(IllegalArgumentException.class, () -> TrustCrypto.decode(" "));
        assertThrows(IllegalArgumentException.class, () -> TrustCrypto.decode("@@"));
    }

    private static byte[] bytes(String field) {
        return TrustCrypto.decode(vectors.getProperty(field));
    }

    private static byte[] hex(String value) {
        byte[] output = new byte[value.length() / 2];
        for (int index = 0; index < output.length; index++) {
            output[index] = (byte) Integer.parseInt(value.substring(index * 2, index * 2 + 2), 16);
        }
        return output;
    }
}
