<!--
Purpose: Explain desktop telemetry setup and failure isolation.
Author: Codex (GPT-6)
Created: 2026-11-28
-->

# Desktop telemetry

Desktop entry points call `init_desktop_telemetry()` before using the shared
logging, tracing, and metrics APIs in `telemetry_client.py`. The bootstrap supplies
the process identity, sampling settings, and rotating local log handlers.

The OTLP logging handler excludes the `opentelemetry` logger namespace and any
records emitted while the SDK suppresses instrumentation during export. These
filters belong only to the upload handler: local files and console handlers keep
SDK and transport diagnostics. This prevents export failures from creating new
upload work, including during force flush and shutdown.

## HTTPS certificates

Every desktop process calls `setup_process_env()` before importing application
or networking modules. This application startup function uses
`truststore.inject_into_ssl()` to enable native certificate verification for
Python HTTPS clients, including urllib feature flag requests and Requests-based
OTLP exporters. The shell, index server, Qt fallback, and SnapGet agent share
this initialization.

On macOS, truststore uses Security.framework and the Keychain trust policy; on
Windows it uses CryptoAPI, and on Linux it uses OpenSSL's system trust paths.
Trusted inspection-proxy CAs can therefore be managed through the operating
system. Certificate verification and hostname checking remain enabled.

Existing explicit CA settings (`SSL_CERT_FILE` / `SSL_CERT_DIR`,
`REQUESTS_CA_BUNDLE` / `CURL_CA_BUNDLE`, and OTLP certificate settings) are still
passed through their respective clients. On macOS and Windows, custom CA files
add trust anchors alongside native system trust; they do not restrict trust to
that file alone.

Proxy selection remains the HTTP client's responsibility. Native certificate
trust allows verification of certificates issued by a system-trusted HTTPS
inspection proxy; it does not add PAC or proxy-discovery support to clients.
Rebuild packaged apps to include the dependency and startup changes.

### Diagnosing macOS proxy certificate failures

Compare the app's effective proxy configuration with the terminal's. Without
proxy environment variables, urllib and Requests can use the macOS system
proxy; terminal environment variables can select a different proxy. A
successful terminal request therefore does not verify the app's network path.

An HTTPS inspection proxy such as Whistle presents certificates signed by its
own CA. That CA may be trusted by macOS Keychain while remaining absent from
OpenSSL's default CA file and certifi. Compare the certificate issuer on the
system-proxy route with the direct route, then use macOS `security verify-cert`
to distinguish native trust from Python/OpenSSL trust. Keep certificate
verification enabled throughout the comparison.

If inspection is intended, use native platform trust integration for the app's
HTTPS clients. If inspection is not needed, exclude the affected domains from
HTTPS decryption in the proxy. Neither approach requires trusting an arbitrary
server certificate or disabling verification.

## Regression checks

From the repository root:

```sh
uv run --frozen python -m pytest tests/unit/test_process_env.py tests/unit/test_telemetry_log_filter.py tests/unit/test_feature_flags.py
```

The export regression uses the real SDK and mocks only HTTP requests. It checks
that SSL failures remain in the local log and do not replenish the upload queue
during flush or shutdown.
The startup regressions run in isolated processes to check native trust before
telemetry imports, verified default contexts, and rejection of an untrusted TLS
server certificate without affecting the test runner's SSL state.
