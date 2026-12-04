"""
Purpose: Generate native compatibility vectors with the real, unchanged PC trust modules.
Author: GPT-6 (Codex)
Created: 2026-12-05
"""
from __future__ import annotations

import base64
import json
from pathlib import Path
import sys

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import x25519

REPOSITORY = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPOSITORY))

from instant_sharing.security import X25519TrustSessionKeyResolver, compute_pairing_auth
from instant_sharing.trust_crypto import AesGcmTrustSessionProtector
from dt_image_search.identity import generate_identity


def encode(value: bytes) -> str:
    """Encode bytes in the unpadded PC wire representation."""
    return base64.urlsafe_b64encode(value).decode("ascii").rstrip("=")


def decode(value: str) -> bytes:
    """Read an unpadded Base64URL PC field."""
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def generate(output: Path) -> None:
    """Exercise PC key resolution and envelope encryption without replacing their algorithms."""
    private_bytes = bytes(range(32))
    mobile_private = x25519.X25519PrivateKey.from_private_bytes(private_bytes)
    mobile_public = mobile_private.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    )
    mobile_nonce = bytes(range(32, 64))
    pc_nonce = bytes(range(64, 96))
    kdf_context = b"snapget-native-compatibility"
    resolver = X25519TrustSessionKeyResolver(nonce_provider=lambda length: pc_nonce)
    pc_request = resolver.handshake_request_payload()
    pc_public = decode(pc_request["pc_dh_public_key"])
    shared_secret = mobile_private.exchange(
        x25519.X25519PublicKey.from_public_bytes(pc_public)
    )
    session_key = resolver(
        handshake_request=pc_request,
        handshake_response={
            "mobile_dh_public_key": encode(mobile_public),
            "mobile_nonce": encode(mobile_nonce),
            "kdf_context": encode(kdf_context),
        },
    )
    nonce = bytes(range(12))
    payload = {"action": "request_pin", "peer_device_name": "兼容测试 Android"}
    plaintext = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")
    protector = AesGcmTrustSessionProtector(
        session_key_resolver=lambda **kwargs: session_key,
        nonce_provider=lambda length: nonce,
    )
    protector.establish_from_handshake(handshake_request={}, handshake_response={})
    envelope = protector.encrypt_json_payload(payload=payload, correlation_id="native-test")
    assert protector.decrypt_json_payload(
        encrypted_payload=envelope, correlation_id="native-test"
    ) == payload
    pc_identity = generate_identity("00000000-0000-4000-8000-000000000001", desktop_name="PC fixture")
    values = {
        "mobile_private": encode(private_bytes),
        "mobile_public": encode(mobile_public),
        "pc_public": encode(pc_public),
        "shared_secret": encode(shared_secret),
        "pc_nonce": encode(pc_nonce),
        "mobile_nonce": encode(mobile_nonce),
        "kdf_context": encode(kdf_context),
        "session_key": encode(session_key),
        "pairing_auth": encode(compute_pairing_auth(
            dh_shared_secret=shared_secret,
            short_secret="1234",
            pc_dh_public_key=pc_public,
            mobile_dh_public_key=mobile_public,
        )),
        "plaintext": encode(plaintext),
        "nonce": envelope["nonce"],
        "ciphertext": envelope["ciphertext"],
        "schema": envelope["schema"],
        "pc_certificate": encode(pc_identity.certificate_pem.encode("ascii")),
        "pc_identity_private": encode(pc_identity.private_key.private_bytes(
            serialization.Encoding.DER, serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )),
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        "".join(f"{key}={value}\n" for key, value in values.items()), encoding="ascii"
    )


if __name__ == "__main__":
    generate(Path(sys.argv[1]))
