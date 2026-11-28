"""Protect desktop startup's native trust policy and HTTPS verification.

Author: Codex (GPT-6)
Created: 2026-11-28
"""
import os
from pathlib import Path
import subprocess
import sys
import textwrap
import unittest


REPO_ROOT = Path(__file__).resolve().parents[2]


class TestProcessEnvironment(unittest.TestCase):
    def run_isolated(self, source, *arguments):
        result = subprocess.run(
            [sys.executable, "-c", textwrap.dedent(source), *arguments],
            cwd=REPO_ROOT,
            env={**os.environ, "IS_TESTING": "true", "XONSH_HISTORY_BACKEND": "dummy"},
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_repeated_setup_preserves_native_trust_and_numerical_policy(self):
        self.run_isolated("""
            import os
            import ssl
            import truststore
            from dt_image_search.tools.process_env import setup_process_env

            os.environ.update(OMP_NUM_THREADS="8", MKL_NUM_THREADS="8",
                              KMP_DUPLICATE_LIB_OK="FALSE")
            for attempt in range(2):
                setup_process_env()
                context = ssl.create_default_context()
                assert isinstance(context, truststore.SSLContext)
                assert context.check_hostname
                assert context.verify_mode == ssl.CERT_REQUIRED
                assert os.environ["KMP_DUPLICATE_LIB_OK"] == "TRUE"
                assert os.environ["OMP_NUM_THREADS"] == "1"
                assert os.environ["MKL_NUM_THREADS"] == "1"
        """)

    def test_entrypoints_enable_native_trust_before_telemetry_imports(self):
        for entrypoint in (
            "dt_image_search.shell",
            "dt_image_search.index_server",
            "dt_image_search",
            "dt_image_search.scripts.instant_share_agent_main",
        ):
            with self.subTest(entrypoint=entrypoint):
                self.run_isolated("""
                    import importlib.abc
                    import runpy
                    import ssl
                    import sys
                    import truststore

                    def check_native_trust():
                        context = ssl.create_default_context()
                        assert isinstance(context, truststore.SSLContext)
                        assert context.check_hostname
                        assert context.verify_mode == ssl.CERT_REQUIRED

                    class CheckTelemetryImport(importlib.abc.MetaPathFinder):
                        def find_spec(self, fullname, path, target=None):
                            if fullname.startswith("pc_common.telemetry"):
                                check_native_trust()
                            return None

                    sys.meta_path.insert(0, CheckTelemetryImport())
                    module = sys.argv[1]
                    sys.argv = [module, "--help"]
                    try:
                        runpy.run_module(module, run_name="__main__")
                    except SystemExit as stopped:
                        assert stopped.code == 0
                    check_native_trust()
                """, entrypoint)

    def test_native_trust_rejects_an_untrusted_server_certificate(self):
        self.run_isolated("""
            import datetime
            import ssl
            import tempfile
            from pathlib import Path
            from cryptography import x509
            from cryptography.hazmat.primitives import hashes, serialization
            from cryptography.hazmat.primitives.asymmetric import ec
            from cryptography.x509.oid import NameOID
            from dt_image_search.tools.process_env import setup_process_env

            setup_process_env()
            private_key = ec.generate_private_key(ec.SECP256R1())
            name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")])
            now = datetime.datetime.now(datetime.timezone.utc)
            certificate = (
                x509.CertificateBuilder()
                .subject_name(name).issuer_name(name)
                .public_key(private_key.public_key())
                .serial_number(x509.random_serial_number())
                .not_valid_before(now - datetime.timedelta(minutes=1))
                .not_valid_after(now + datetime.timedelta(days=1))
                .add_extension(x509.SubjectAlternativeName([x509.DNSName("localhost")]),
                               critical=False)
                .sign(private_key, hashes.SHA256())
            )
            with tempfile.TemporaryDirectory() as directory:
                cert_path = Path(directory) / "cert.pem"
                key_path = Path(directory) / "key.pem"
                cert_path.write_bytes(certificate.public_bytes(serialization.Encoding.PEM))
                key_path.write_bytes(private_key.private_bytes(
                    serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                    serialization.NoEncryption(),
                ))
                server_context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
                server_context.load_cert_chain(cert_path, key_path)

            client_in, client_out = ssl.MemoryBIO(), ssl.MemoryBIO()
            server_in, server_out = ssl.MemoryBIO(), ssl.MemoryBIO()
            client = ssl.create_default_context().wrap_bio(
                client_in, client_out, server_hostname="localhost",
            )
            server = server_context.wrap_bio(server_in, server_out, server_side=True)
            try:
                for attempt in range(20):
                    try:
                        client.do_handshake()
                    except ssl.SSLWantReadError:
                        pass
                    server_in.write(client_out.read())
                    try:
                        server.do_handshake()
                    except ssl.SSLWantReadError:
                        pass
                    client_in.write(server_out.read())
            except ssl.SSLCertVerificationError:
                pass
            else:
                raise AssertionError("Untrusted certificate was not rejected")
        """)


if __name__ == "__main__":
    unittest.main()
