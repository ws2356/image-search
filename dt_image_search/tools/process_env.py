# Shared desktop startup policy for native HTTPS trust and numerical libraries.
import os
import ssl

import truststore


# Keep inbound TLS independent of the client certificate-verification wrapper.
_SERVER_SSL_CONTEXT = ssl.SSLContext


def create_server_ssl_context() -> ssl.SSLContext:
    """Create an inbound TLS context unaffected by native client trust injection."""
    return _SERVER_SSL_CONTEXT(ssl.PROTOCOL_TLS_SERVER)


def setup_process_env() -> None:
    """Initialize process policy before importing networking or application code."""
    # Forced (not setdefault) to preserve the legacy entrypoint behavior.
    os.environ['KMP_DUPLICATE_LIB_OK'] = 'TRUE'
    os.environ['OMP_NUM_THREADS'] = '1'
    os.environ['MKL_NUM_THREADS'] = '1'
    truststore.inject_into_ssl()
