# SnapGet Desktop

SnapGet receives text, images, and ordinary files from mobile devices and shares
desktop content through its homepage or the macOS Share Extension and a QR code. The Python runtime owns trust,
networking, session state, delivery, and native actions. Its windows use
**pywebview + Vue 3 + Element Plus**, sharing AuSearch's exact frontend dependency
versions, Vite build, and design tokens in `webui`.

## Run

From the repository root:

```bash
uv sync --frozen
bash dt_image_search/scripts/build_webui.sh
uv run --frozen python -m dt_image_search.scripts.instant_share_agent_main
```

Launching or double-clicking SnapGet opens its homepage. **Share to Phone** asks
for a source: the system clipboard (text, HTML/rich text, images, or copied files)
or the native file picker. Review the selected content, then choose **Show QR Code**.
Clipboard content is frozen at selection time, so later clipboard changes do not
alter the share. **Back to Home** cancels an unclaimed QR and returns to the homepage.

The homepage and outgoing QR reuse one window, including Share Extension requests.
Incoming transfers open their own session windows. Closing visible windows leaves
the receiver running; double-clicking the app again returns to the homepage.
Quit or SIGINT/SIGTERM shuts down its servers and subscriptions. The instance lock
prevents two SnapGet receivers from competing for the extension socket.

Optional flags:

- `--background`: start silently without opening the homepage; used by the login LaunchAgent.
- `--downloads-dir PATH`: image/file destination; defaults to `~/Downloads`.
- `--image-delivery-mode file|clipboard`: image delivery; defaults to `file`.
- `--force-enable`: retained for existing launch scripts; the standalone receiver
  always starts enabled.
- `--log-level`: retained for launch script compatibility; telemetry uses the
  existing desktop telemetry configuration.

For frontend development, start Vite, then launch the dev receiver:

```bash
pnpm -C webui dev:snapget
# In another terminal:
DTIS_BUILD_TYPE=dev \
  uv run --frozen python -m dt_image_search.scripts.instant_share_agent_main
```

Dev builds, including installed `SnapGet-dev.app`, load the local Vite
`snapget.html` page with hot reload. Vite prefers port 8100 and chooses another
available port if it is occupied. The `dev:snapget` command publishes its actual
URL in `webui-dev.json` in SnapGet's dev data directory; each new window reads
this address automatically. The file is removed when Vite shuts down normally.
Start Vite before using share windows and keep it running while debugging.
Dev packages omit the WebUI assets and skip the
frontend build, so no Node.js frontend tooling is needed during dev packaging.
Production builds use bundled assets. The standalone source entry uses
SnapGet's product identity (`DTIS_DESKTOP_APP=snap_get`) so its data and telemetry
remain separate from AuSearch.

## Architecture

| Component | Responsibility |
| --- | --- |
| `runtime.py` | Compose mDNS discovery, HTTP/TLS servers, trust, WebRTC, and the extension socket |
| `orchestrator.py`, `session.py` | Receive lifecycle and state transitions |
| `delivery.py` | Route received payloads to a collision-safe file or the clipboard |
| `pc_common/clipboard.py` | Native text/image clipboard access, independent of the window toolkit |
| `pc_common/clipboard_reader.py` | Read supported native clipboard media for outgoing shares |
| `share_source.py` | Stage and summarize selected content; retain temporary clipboard images until dismissal |
| `home_window.py`, `home_activation.py` | Homepage actions, outgoing navigation, and app relaunch/reopen activation |
| `mini_window.py`, `mini_window_factory.py` | Receive view models and session-scoped window ownership |
| `qr_trigger_handler.py` | Outgoing stash, trust credentials, retrieval, cancellation, and expiry |
| `qr_trigger_mini_window.py`, `qr_trigger_mini_window_factory.py` | Outgoing QR view models and callback ownership |
| `webview_window.py` | Native window lifecycle, narrow JS API, and automatic close timers |
| `webui/src/snapget/` | Vue presentation, bridge lifecycle, and Element Plus controls |

The native GUI loop runs on the main thread; network services and JS bridge calls
run on workers. Python view models use locks. Each page requests its complete
window snapshot sequentially every 200 ms, starting after `pywebviewready`, so
PINs and progress arriving before page load are retained. Closing the page stops
polling. Window teardown cancels timers, releases its Dock activation reference,
and removes it from its factory. Dismissed session IDs have bounded retention to
avoid reopening a window on subsequent progress events.

Android's in-app content picker and external shares can upload ordinary files to
the signed TLS endpoint `/api/instant-share/v1/transfer/file`. File sessions use
`payload_class=file`, `target_intent=clipboard_or_file`, and `X-File-Count` (1–10).
The raw body streams to temporary storage before an atomic move into Downloads;
documents always save as files even when image delivery uses the clipboard.
The file endpoint treats the body as opaque bytes, without an extension or MIME-type
allowlist: videos, ZIP archives, and unknown binary formats all use this path.
Existing text/image endpoints and iOS clients retain their behavior. Update the
desktop receiver together with the Android app to enable ordinary file uploads.

Before file or mixed-attachment uploads, Android queries the discovered HTTP port:
`GET /api/instant-share/v1/features?feature=mobile_to_pc.file_upload`.
Repeat `feature` to query multiple capabilities. The unauthenticated, read-only response
is `{"features":{"mobile_to_pc.file_upload":true}}`; unknown or unavailable features
return `false`. The central table lives in `https_bootstrap.py`, with identifiers in
`contracts.py`. File support requires the complete receiver dependencies and a running
TLS server. Queries never create sessions or show a PIN, and responses use `no-store`.
Android checks every file send, including trusted revisits, while text and image
sends retain the existing protocol. Feature discovery does not replace authenticated,
signed transfers or TLS public-key pinning.

The page can read its own display state, copy received text, reveal its received
file, cancel or dismiss its share, and return home. Homepage actions request a
native clipboard snapshot or file picker, clear the selection, and confirm a share.
Shared text and filenames use Vue text interpolation. The frontend cannot supply
arbitrary native file paths or clipboard payloads.

The hidden host keeps the receiver alive after the last visible window closes.
On macOS, the Dock icon appears while the homepage or share windows are visible. New share
windows explicitly activate the application and come to the foreground;
later progress updates leave the user's current focus alone. Native engine
selection is shared with AuSearch: WKWebView on macOS, WebView2 on Windows, and
GTK WebKit on Linux. Linux requires GTK/WebKit for pywebview, `wl-copy`/`wl-paste`
(Wayland) or `xclip` (X11) for the clipboard. The macOS App Group socket remains
at the extension's existing path. The current sharing runtime's Keychain identity
implementation still requires macOS; this migration does not change that
pre-existing platform constraint.

## Protocol and delivery

Discovery keeps the iOS service type `_instantshare._tcp.local.` and its TXT
contract (`device_name`, `ip`, `port`, `tls_port`, `ver`). The desktop reads active
network interfaces directly and uses one address snapshot for its multicast
sockets, address records, and TXT record. It never advertises an empty address
list or a loopback fallback.

A single advertiser worker owns registration and cleanup. Native macOS network
notifications wake it even when a reconnect keeps the same IP; notifications
during registration are coalesced into the next refresh. The worker also checks
addresses every three seconds and retries failed registrations without waiting
for another notification. Going offline withdraws the old service; coming online
registers fresh sockets and addresses. A full refresh every 60 seconds repairs
stale multicast sockets after missed notifications or same-address reconnects.
Starting offline keeps the receiver and recovery worker alive. Telemetry reports
worker startup separately from actual service registration. Shutdown prevents
network notifications from restarting a stopped worker.

The UI migration keeps the existing mDNS, bootstrap, trust, upload, QR deep-link,
and WebRTC contracts. New devices establish trust with X25519/Ed25519 and compare
a PIN; trusted devices reuse their established trust. Sender validation and TLS
pinning remain in the Python protocol services.

Outbound HTTPS uses the system trust store. The inbound transfer server keeps a
standard TLS server context: the App Store iOS client pins the desktop certificate
and authenticates requests with session signatures, without a TLS client
certificate. Applying the outbound trust-store wrapper to this server causes
macOS certificate verification to reject the empty client certificate chain and
close the connection before an HTTP response. Uvicorn services retain the
desktop logging configuration so server errors reach the local application log.

Received text goes to the native clipboard. Images go to Downloads (with filename
collision handling) or to the clipboard, depending on the delivery flag. Success
windows containing text or a file remain available for Copy / Show in folder.
Other successful receives close after four seconds; unsuccessful receives close
after eight. Outgoing views remove their QR on claim/expiry and return home after
four/ten seconds respectively. Cancel invalidates an outgoing stash or aborts an
active receiving session through the orchestrator.

## Build and test

Discovery unit tests run without opening multicast sockets. To also verify real
multicast publication, withdrawal, same-IP reconnection, native refresh, and periodic
repair, run this opt-in functional test on a host with multicast access:

```bash
SNAPGET_MDNS_LIVE_TEST=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 IS_TESTING=true \
  uv run --frozen python -m pytest -q \
  tests/functional/test_instant_share_mdns_recovery.py
```

It publishes uniquely named temporary services over loopback and LAN interfaces
and leaves host networking unchanged. Both cases use real multicast sockets.
If the terminal lacks macOS Local Network permission, the LAN case can fail
with `No route to host` even with a valid route; loopback remains useful for
verifying recovery, but does not verify reachability from a phone. Use
`-k loopback` to run only that case.

```bash
bash dt_image_search/scripts/build_pyinstaller.sh --product snapget
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 IS_TESTING=true uv run --frozen python -m pytest \
  tests/unit/test_instant_share_mini_window.py tests/unit/test_snapget_shell.py \
  tests/unit/test_snapget_share_source.py tests/unit/test_snapget_home.py \
  tests/unit/test_instant_share_mdns_bootstrap.py
pnpm -C webui test
bash dt_image_search/scripts/run_snapshot_tests.sh
# Update the semantic screen snapshots after an intentional UI change:
bash dt_image_search/scripts/run_snapshot_tests.sh --record
```

The shared build generates `dist/index.html` for AuSearch and
`dist/snapget.html` for SnapGet. AuSearch and production SnapGet packages bundle
these assets; SnapGet dev packages load Vite instead. Both PyInstaller
specifications explicitly exclude Qt bindings. The old Qt fallback executable and
SnapGet Qt widgets are removed. Screen snapshots live with the WebUI tests;
`tests/snapshot/__Snapshots__` contains historical Qt screenshots for reference.
Legacy AuSearch Qt widget/controller sources and tests remain in the repository
as historical code; the default test runner uses their service/WebUI replacements.

The PKG records the packaged bundle name so postinstall installs a LaunchAgent
pointing at `SnapGet.app/Contents/MacOS/SnapGet` for production or
`SnapGet-dev.app/Contents/MacOS/SnapGet-dev` for dev. The bundle's
`CFBundleExecutable` also uses that flavor's executable name, allowing macOS to
launch the app and discover its embedded Share Extension.

The production PKG resolves the LaunchAgent plist's log directory template to
the console user's absolute data path during installation. It creates
`~/Library/Application Support/net.boldman/imagesearch/SnapGet/logs` as that user
before loading the agent. LaunchAgent stdout/stderr go to `launchagent.log` in
that directory; application telemetry continues to use `app-utf8.log`.
Dev builds use `~/Library/Application Support/net.boldman/imagesearch-dev/SnapGet-dev/logs`.

The PKG preinstall script unloads SnapGet's LaunchAgent from active GUI sessions,
then stops receivers running from `/Applications/SnapGet.app` and
`/Applications/SnapGet-dev.app`, including manually opened instances. Both flavors
use the same LaunchAgent label and App Group socket, so only one receiver can be
active at a time. It allows 30 seconds for graceful shutdown before
forcing termination and cancels installation if receivers still remain.
Postinstall loads the LaunchAgent to start the newly installed receiver.

To uninstall, choose **Show Package Contents** on the installed SnapGet app in
Finder, open `Contents/Resources`, and double-click `Uninstall SnapGet.command`.
Alternatively, run:

```bash
/bin/bash "/Applications/SnapGet.app/Contents/Resources/Uninstall SnapGet.command"
```

The Bash 3 compatible script derives the bundle path from its own location and
uses the invoking user's UID for `launchctl bootout gui/<uid>/net.boldman.ausearch.instantshare`.
With `sudo`, it uses `SUDO_USER`; direct root execution uses the console user.
It removes that user's LaunchAgent plist and then the bundle. Removing an app
under `/Applications` requests administrator permission via `sudo` before
stopping the agent. Application data, preferences, and logs are preserved,
including `~/Library/Application Support/net.boldman/imagesearch/SnapGet`.

For manual bundle replacement, fully quit SnapGet before replacing it and start
it again afterward. Closing its visible windows leaves the receiver running.
Restarting only its LaunchAgent does not stop a receiver opened manually.
PyInstaller caches module offsets in memory but reads modules from the executable
on demand; an old process reading a replaced executable can fail with
`zlib.error: Error -3 while decompressing data: incorrect header check`.
QR-trigger failures include the complete Python traceback in the application log.

For a device smoke test, check first-share PIN, trusted receive, batch image
progress, copied text, saved images, outgoing text/files via the Share Extension,
cancellation, expiry, and receiving again after closing all visible windows.
