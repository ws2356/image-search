/*
 * Purpose: Authenticate one paired PC over TLS without trusting arbitrary certificates.
 * Author: GPT-6 (Codex)
 * Created: 2026-12-05
 */
package net.boldman.snapget.security;

import java.security.GeneralSecurityException;
import java.security.MessageDigest;
import java.security.SecureRandom;
import java.security.cert.Certificate;
import java.security.cert.CertificateException;
import java.security.cert.X509Certificate;
import javax.net.ssl.HttpsURLConnection;
import javax.net.ssl.KeyManager;
import javax.net.ssl.SSLContext;
import javax.net.ssl.SSLPeerUnverifiedException;
import javax.net.ssl.SSLSession;
import javax.net.ssl.SSLSocketFactory;
import javax.net.ssl.TrustManager;
import javax.net.ssl.X509TrustManager;

/** A per-peer trust policy derived only from an authenticated pairing certificate. */
public final class PinnedPeer implements X509TrustManager {
    private final byte[] publicKey;

    /** Bind the confirmed certificate to the expected PC device identifier. */
    public PinnedPeer(X509Certificate trustedCertificate, String expectedDeviceId)
        throws GeneralSecurityException {
        DeviceCertificate.requireP256(trustedCertificate.getPublicKey());
        if (!DeviceCertificate.deviceId(trustedCertificate).equals(expectedDeviceId)) {
            throw new CertificateException("Peer device ID does not match the paired certificate");
        }
        publicKey = trustedCertificate.getPublicKey().getEncoded().clone();
    }

    /** Apply this pin to one connection; never change global TLS or hostname defaults. */
    public void configure(HttpsURLConnection connection) throws GeneralSecurityException {
        connection.setSSLSocketFactory(socketFactory());
        connection.setHostnameVerifier((hostname, session) -> matchesSession(session));
        connection.setInstanceFollowRedirects(false);
    }

    /** Share the same per-peer policy with a TLS-only reachability check before uploading. */
    public SSLSocketFactory socketFactory() throws GeneralSecurityException {
        SSLContext context = SSLContext.getInstance("TLS");
        context.init(new KeyManager[0], new TrustManager[]{this}, new SecureRandom());
        return context.getSocketFactory();
    }

    @Override
    public void checkServerTrusted(X509Certificate[] chain, String authType)
        throws CertificateException {
        if (chain == null || chain.length == 0 || chain[0] == null) {
            throw new CertificateException("Missing peer certificate");
        }
        chain[0].checkValidity();
        if (!MessageDigest.isEqual(publicKey, chain[0].getPublicKey().getEncoded())) {
            throw new CertificateException("TLS_PIN_VALIDATION_FAILED");
        }
    }

    @Override
    public void checkClientTrusted(X509Certificate[] chain, String authType)
        throws CertificateException {
        throw new CertificateException("Client-certificate authentication is not supported");
    }

    @Override
    public X509Certificate[] getAcceptedIssuers() {
        return new X509Certificate[0];
    }

    private boolean matchesSession(SSLSession session) {
        try {
            Certificate[] certificates = session.getPeerCertificates();
            if (certificates.length == 0 || !(certificates[0] instanceof X509Certificate)) return false;
            checkServerTrusted(new X509Certificate[]{(X509Certificate) certificates[0]}, "");
            return true;
        } catch (CertificateException | SSLPeerUnverifiedException exception) {
            return false;
        }
    }
}
