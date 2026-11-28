# Shared desktop startup policy for native HTTPS trust and numerical libraries.
import os

import truststore


def setup_process_env() -> None:
    """Initialize process policy before importing networking or application code."""
    # Forced (not setdefault) to preserve the legacy entrypoint behavior.
    os.environ['KMP_DUPLICATE_LIB_OK'] = 'TRUE'
    os.environ['OMP_NUM_THREADS'] = '1'
    os.environ['MKL_NUM_THREADS'] = '1'
    truststore.inject_into_ssl()
