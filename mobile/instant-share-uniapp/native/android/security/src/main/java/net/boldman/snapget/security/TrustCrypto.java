/*
 * Purpose: Match the PC trust protocol using platform AES/HMAC and Bouncy Castle X25519/HKDF.
 * Author: GPT-6 (Codex)
 * Created: 2026-12-05
 */
package net.boldman.snapget.security;

import java.nio.charset.StandardCharsets;
import java.security.GeneralSecurityException;
import java.security.SecureRandom;
import java.util.Arrays;
import java.util.Base64;
import javax.crypto.Cipher;
import javax.crypto.Mac;
import javax.crypto.spec.GCMParameterSpec;
import javax.crypto.spec.SecretKeySpec;
import org.bouncycastle.crypto.digests.SHA256Digest;
import org.bouncycastle.crypto.generators.HKDFBytesGenerator;
import org.bouncycastle.crypto.params.HKDFParameters;
import org.bouncycastle.crypto.params.X25519PrivateKeyParameters;
import org.bouncycastle.crypto.params.X25519PublicKeyParameters;

/** Cryptographic wire primitives; key material remains in the native process. */
public final class TrustCrypto {
    public static final String ENVELOPE_SCHEMA = "dtis.instant-share.trust-envelope.v1";
    private static final byte[] SESSION_CONTEXT = utf8("dtis.instant-share.trust-session.v1");
    private static final byte[] PAIRING_CONTEXT = utf8("SnapGet Pairing v1");

    private TrustCrypto() {}

    /** Generate one ephemeral raw X25519 private key for a trust negotiation. */
    public static byte[] generatePrivateKey(SecureRandom random) {
        return new X25519PrivateKeyParameters(random).getEncoded();
    }

    /** Encode the raw X25519 public key expected by the handshake contract. */
    public static byte[] publicKey(byte[] privateKey) {
        requireLength(privateKey, 32, "X25519 private key");
        return new X25519PrivateKeyParameters(privateKey, 0).generatePublicKey().getEncoded();
    }

    /** Compute the shared secret, rejecting invalid or low-order peer public keys. */
    public static byte[] sharedSecret(byte[] privateKey, byte[] peerPublicKey) {
        requireLength(privateKey, 32, "X25519 private key");
        requireLength(peerPublicKey, 32, "X25519 peer public key");
        byte[] secret = new byte[32];
        new X25519PrivateKeyParameters(privateKey, 0)
            .generateSecret(new X25519PublicKeyParameters(peerPublicKey, 0), secret, 0);
        return secret;
    }

    /** Derive the AES-256 key with PC nonce before mobile nonce and the decoded KDF context. */
    public static byte[] sessionKey(
        byte[] sharedSecret, byte[] pcNonce, byte[] mobileNonce, byte[] kdfContext
    ) {
        requireLength(sharedSecret, 32, "shared secret");
        requireLength(pcNonce, 32, "PC nonce");
        requireLength(mobileNonce, 32, "mobile nonce");
        if (kdfContext == null || kdfContext.length == 0) {
            throw new IllegalArgumentException("KDF context must not be empty");
        }
        return hkdf(sharedSecret, concatenate(pcNonce, mobileNonce),
            concatenate(SESSION_CONTEXT, kdfContext));
    }

    /** Authenticate a PIN or QR opt against the ordered PC/mobile public-key transcript. */
    public static byte[] pairingAuth(
        byte[] sharedSecret, String shortSecret, byte[] pcPublicKey, byte[] mobilePublicKey
    ) throws GeneralSecurityException {
        requireLength(sharedSecret, 32, "shared secret");
        requireLength(pcPublicKey, 32, "PC public key");
        requireLength(mobilePublicKey, 32, "mobile public key");
        if (shortSecret == null || shortSecret.isEmpty()) {
            throw new IllegalArgumentException("Pairing secret must not be empty");
        }
        byte[] master = hkdf(sharedSecret, utf8(shortSecret), new byte[0]);
        try {
            Mac hmac = Mac.getInstance("HmacSHA256");
            hmac.init(new SecretKeySpec(master, "HmacSHA256"));
            return hmac.doFinal(concatenate(PAIRING_CONTEXT,
                concatenate(pcPublicKey, mobilePublicKey)));
        } finally {
            Arrays.fill(master, (byte) 0);
        }
    }

    /** Encrypt UTF-8 JSON bytes; the result includes the 16-byte tag and uses no AAD. */
    public static byte[] encrypt(byte[] key, byte[] nonce, byte[] plaintext)
        throws GeneralSecurityException {
        return cipher(Cipher.ENCRYPT_MODE, key, nonce).doFinal(plaintext);
    }

    /** Authenticate and decrypt an envelope, failing closed when its tag does not match. */
    public static byte[] decrypt(byte[] key, byte[] nonce, byte[] ciphertext)
        throws GeneralSecurityException {
        if (ciphertext == null || ciphertext.length < 16) {
            throw new IllegalArgumentException("Ciphertext must contain a GCM tag");
        }
        return cipher(Cipher.DECRYPT_MODE, key, nonce).doFinal(ciphertext);
    }

    /** Encode the unpadded URL-safe form used by all PC trust fields. */
    public static String encode(byte[] value) {
        return Base64.getUrlEncoder().withoutPadding().encodeToString(value);
    }

    /** Decode a nonempty URL-safe field, accepting the PC's padded or unpadded form. */
    public static byte[] decode(String value) {
        if (value == null || value.trim().isEmpty()) {
            throw new IllegalArgumentException("Base64URL field must not be empty");
        }
        return Base64.getUrlDecoder().decode(value.trim());
    }

    private static Cipher cipher(int mode, byte[] key, byte[] nonce)
        throws GeneralSecurityException {
        requireLength(key, 32, "AES-256 key");
        requireLength(nonce, 12, "GCM nonce");
        Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
        cipher.init(mode, new SecretKeySpec(key, "AES"), new GCMParameterSpec(128, nonce));
        return cipher;
    }

    private static byte[] hkdf(byte[] input, byte[] salt, byte[] info) {
        HKDFBytesGenerator generator = new HKDFBytesGenerator(new SHA256Digest());
        generator.init(new HKDFParameters(input, salt, info));
        byte[] output = new byte[32];
        generator.generateBytes(output, 0, output.length);
        return output;
    }

    private static byte[] concatenate(byte[] first, byte[] second) {
        byte[] result = Arrays.copyOf(first, first.length + second.length);
        System.arraycopy(second, 0, result, first.length, second.length);
        return result;
    }

    private static byte[] utf8(String value) {
        return value.getBytes(StandardCharsets.UTF_8);
    }

    private static void requireLength(byte[] value, int expected, String field) {
        if (value == null || value.length != expected) {
            throw new IllegalArgumentException(field + " must be " + expected + " bytes");
        }
    }
}
