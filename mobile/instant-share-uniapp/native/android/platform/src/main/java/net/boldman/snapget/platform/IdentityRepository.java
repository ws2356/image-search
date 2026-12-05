/*
 * Purpose: Keep signing keys non-exportable and retain the same device identity across launches.
 * Author: GPT-6 (Codex)
 * Created: 2026-12-05
 */
package net.boldman.snapget.platform;

import android.content.Context;
import android.content.SharedPreferences;
import android.os.Build;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyProperties;
import java.security.KeyPair;
import java.security.KeyPairGenerator;
import java.security.KeyStore;
import java.security.PrivateKey;
import java.security.SecureRandom;
import java.security.cert.X509Certificate;
import java.security.spec.ECGenParameterSpec;
import java.time.Instant;
import java.util.UUID;
import net.boldman.snapget.security.DeviceCertificate;

/** Own persistent Android identity while exposing only its certificate and signing handle. */
public final class IdentityRepository {
    private static final String ALIAS = "snapget.identity.v1";
    public final X509Certificate certificate;
    public final PrivateKey privateKey;
    public final String deviceId;
    public final String deviceName = Build.MODEL;

    public IdentityRepository(Context context) throws Exception {
        SharedPreferences preferences = context.getSharedPreferences("identity", Context.MODE_PRIVATE);
        String storedId = preferences.getString("deviceId", null);
        if (storedId == null) {
            storedId = UUID.randomUUID().toString();
            if (!preferences.edit().putString("deviceId", storedId).commit()) {
                throw new IllegalStateException("Unable to persist device ID");
            }
        }
        deviceId = storedId;
        KeyStore store = KeyStore.getInstance("AndroidKeyStore");
        store.load(null);
        if (!store.containsAlias(ALIAS)) {
            KeyPairGenerator generator = KeyPairGenerator.getInstance(KeyProperties.KEY_ALGORITHM_EC, "AndroidKeyStore");
            generator.initialize(new KeyGenParameterSpec.Builder(ALIAS, KeyProperties.PURPOSE_SIGN)
                .setAlgorithmParameterSpec(new ECGenParameterSpec("secp256r1"))
                .setDigests(KeyProperties.DIGEST_SHA256).build());
            generator.generateKeyPair();
        }
        privateKey = (PrivateKey) store.getKey(ALIAS, null);
        X509Certificate existing = null;
        String pem = preferences.getString("certificate", null);
        if (pem != null) {
            existing = DeviceCertificate.parse(pem);
            if (!deviceId.equals(DeviceCertificate.deviceId(existing)) ||
                !java.util.Arrays.equals(existing.getPublicKey().getEncoded(),
                    store.getCertificate(ALIAS).getPublicKey().getEncoded())) {
                throw new IllegalStateException("Stored identity does not match Android Keystore");
            }
            if (existing.getNotAfter().toInstant().isBefore(Instant.now().plusSeconds(86400))) existing = null;
        }
        certificate = existing != null ? existing : DeviceCertificate.create(
            new KeyPair(store.getCertificate(ALIAS).getPublicKey(), privateKey),
            deviceId, deviceName, Instant.now(), new SecureRandom());
        if (!preferences.edit().putString("certificate", DeviceCertificate.pem(certificate)).commit()) {
            throw new IllegalStateException("Unable to persist device certificate");
        }
    }
}
