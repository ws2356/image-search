/*
 * Purpose: Keep Android identity certificates and session signatures compatible with the PC.
 * Author: GPT-6 (Codex)
 * Created: 2026-12-05
 */
package net.boldman.snapget.security;

import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.math.BigInteger;
import java.nio.charset.StandardCharsets;
import java.security.AlgorithmParameters;
import java.security.GeneralSecurityException;
import java.security.KeyPair;
import java.security.PrivateKey;
import java.security.PublicKey;
import java.security.SecureRandom;
import java.security.Signature;
import java.security.cert.CertificateException;
import java.security.cert.CertificateFactory;
import java.security.cert.X509Certificate;
import java.security.interfaces.ECPublicKey;
import java.security.spec.ECGenParameterSpec;
import java.security.spec.ECParameterSpec;
import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.Base64;
import java.util.Date;
import org.bouncycastle.asn1.ASN1Integer;
import org.bouncycastle.asn1.ASN1ObjectIdentifier;
import org.bouncycastle.asn1.ASN1OctetString;
import org.bouncycastle.asn1.ASN1UTF8String;
import org.bouncycastle.asn1.DERUTF8String;
import org.bouncycastle.asn1.x500.X500Name;
import org.bouncycastle.asn1.x500.X500NameBuilder;
import org.bouncycastle.asn1.x500.style.BCStyle;
import org.bouncycastle.asn1.x509.BasicConstraints;
import org.bouncycastle.asn1.x509.ExtendedKeyUsage;
import org.bouncycastle.asn1.x509.Extension;
import org.bouncycastle.asn1.x509.KeyPurposeId;
import org.bouncycastle.asn1.x509.KeyUsage;
import org.bouncycastle.cert.jcajce.JcaX509v3CertificateBuilder;
import org.bouncycastle.operator.OperatorCreationException;
import org.bouncycastle.operator.jcajce.JcaContentSignerBuilder;

/** Identity encoding independent of key persistence, which belongs to Android Keystore. */
public final class DeviceCertificate {
    public static final String DEVICE_ID_OID = "2.25.37020860436019521";
    public static final String SIGNATURE_ALGORITHM = "ecdsa-sha256";
    private static final String VERSION_OID = "2.25.37020860436019520";

    private DeviceCertificate() {}

    /** Issue a self-signed P-256 certificate using a platform-owned private key. */
    public static X509Certificate create(
        KeyPair keyPair, String deviceId, String deviceName, Instant now, SecureRandom random
    ) throws GeneralSecurityException {
        requireText(deviceId, "device ID");
        requireText(deviceName, "device name");
        requireP256(keyPair.getPublic());
        X500Name subject = new X500NameBuilder(BCStyle.INSTANCE)
            .addRDN(BCStyle.CN, deviceName).build();
        BigInteger serial = new BigInteger(159, random).add(BigInteger.ONE);
        JcaX509v3CertificateBuilder builder = new JcaX509v3CertificateBuilder(
            subject, serial, Date.from(now.minus(1, ChronoUnit.DAYS)),
            Date.from(now.plus(363, ChronoUnit.DAYS)), subject, keyPair.getPublic());
        try {
            builder.addExtension(Extension.basicConstraints, true, new BasicConstraints(false));
            builder.addExtension(Extension.keyUsage, true, new KeyUsage(KeyUsage.digitalSignature));
            builder.addExtension(Extension.extendedKeyUsage, false,
                new ExtendedKeyUsage(KeyPurposeId.id_kp_clientAuth));
            builder.addExtension(new ASN1ObjectIdentifier(VERSION_OID), false, new ASN1Integer(3));
            builder.addExtension(new ASN1ObjectIdentifier(DEVICE_ID_OID), false,
                new DERUTF8String(deviceId));
            byte[] encoded = builder.build(new JcaContentSignerBuilder("SHA256withECDSA")
                .build(keyPair.getPrivate())).getEncoded();
            return parseDer(encoded);
        } catch (IOException | OperatorCreationException exception) {
            throw new GeneralSecurityException("Unable to issue device certificate", exception);
        }
    }

    /** Read the first PEM X.509 certificate returned by a confirmed trust exchange. */
    public static X509Certificate parse(String pem) throws CertificateException {
        requireText(pem, "certificate");
        return parseDer(pem.getBytes(StandardCharsets.US_ASCII));
    }

    /** Encode the certificate without serializing or exporting its private key. */
    public static String pem(X509Certificate certificate) throws CertificateException {
        return "-----BEGIN CERTIFICATE-----\n"
            + Base64.getMimeEncoder(64, new byte[]{'\n'}).encodeToString(certificate.getEncoded())
            + "\n-----END CERTIFICATE-----\n";
    }

    /** Extract the PC-compatible ASN.1 UTF8String device identifier extension. */
    public static String deviceId(X509Certificate certificate) throws CertificateException {
        byte[] extension = certificate.getExtensionValue(DEVICE_ID_OID);
        if (extension == null) throw new CertificateException("Missing device ID extension");
        try {
            String deviceId = ASN1UTF8String.getInstance(
                ASN1OctetString.getInstance(extension).getOctets()).getString();
            requireText(deviceId, "certificate device ID");
            return deviceId;
        } catch (IllegalArgumentException exception) {
            throw new CertificateException("Invalid device ID extension", exception);
        }
    }

    /** Sign precisely the UTF-8 session ID, producing DER ECDSA encoded as Base64URL. */
    public static String signSession(PrivateKey privateKey, String sessionId)
        throws GeneralSecurityException {
        requireText(sessionId, "session ID");
        Signature signature = Signature.getInstance("SHA256withECDSA");
        signature.initSign(privateKey);
        signature.update(sessionId.getBytes(StandardCharsets.UTF_8));
        return TrustCrypto.encode(signature.sign());
    }

    /** Reject other EC curves even when they also use a 256-bit field. */
    public static void requireP256(PublicKey publicKey) throws GeneralSecurityException {
        if (!(publicKey instanceof ECPublicKey)) {
            throw new CertificateException("Identity key must be P-256");
        }
        AlgorithmParameters parameters = AlgorithmParameters.getInstance("EC");
        parameters.init(new ECGenParameterSpec("secp256r1"));
        ECParameterSpec expected = parameters.getParameterSpec(ECParameterSpec.class);
        ECParameterSpec actual = ((ECPublicKey) publicKey).getParams();
        if (!expected.getCurve().equals(actual.getCurve())
            || !expected.getGenerator().equals(actual.getGenerator())
            || !expected.getOrder().equals(actual.getOrder())
            || expected.getCofactor() != actual.getCofactor()) {
            throw new CertificateException("Identity key must be P-256");
        }
    }

    private static X509Certificate parseDer(byte[] encoded) throws CertificateException {
        return (X509Certificate) CertificateFactory.getInstance("X.509")
            .generateCertificate(new ByteArrayInputStream(encoded));
    }

    private static void requireText(String value, String field) {
        if (value == null || value.trim().isEmpty()) {
            throw new IllegalArgumentException(field + " must not be empty");
        }
    }
}
