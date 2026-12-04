"""
Purpose: Check a native identity and DER session signature with the unchanged PC verifier.
Author: GPT-6 (Codex)
Created: 2026-12-05
"""
from __future__ import annotations

from pathlib import Path
import sys
from unittest.mock import patch

from cryptography import x509

REPOSITORY = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPOSITORY))

from dt_image_search.identity import extract_device_id
from instant_sharing.errors import InstantShareError
from instant_sharing.security import verify_session_signature


def verify(certificate_path: Path, signature: str, session_id: str, device_id: str) -> None:
    """Replace only the persistence boundary; retain real certificate parsing and signature checks."""
    certificate_pem = certificate_path.read_text(encoding="ascii")
    certificate = x509.load_pem_x509_certificate(certificate_pem.encode("ascii"))
    assert extract_device_id(certificate) == device_id
    with patch("instant_sharing.security.load_peer_certificate", return_value=certificate_pem):
        verify_session_signature(device_id, session_id, signature, "ecdsa-sha256")
        try:
            verify_session_signature(device_id, session_id + "-tampered", signature, "ecdsa-sha256")
        except InstantShareError:
            pass
        else:
            raise AssertionError("PC accepted a signature for a modified session ID")


if __name__ == "__main__":
    verify(Path(sys.argv[1]), sys.argv[2], sys.argv[3], sys.argv[4])
