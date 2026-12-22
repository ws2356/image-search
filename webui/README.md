# AuSearch / SnapGet Web UI

Shared Vue 3 frontend for AuSearch and SnapGet, located at the repository root.
AuSearch is hosted by the local index server and opened by the pywebview shell;
SnapGet loads its own entry page through native pywebview windows.
AuSearch's API and process architecture are defined in
[`2026-10-04-web-ui-refactor-design.md`](../docs/superpowers/specs/2026-10-04-web-ui-refactor-design.md).

Run these commands from the repository root:

```bash
pnpm -C webui install --frozen-lockfile
pnpm -C webui test
pnpm -C webui build
bash scripts/run_app.sh
```

For packaging, run `bash dt_image_search/scripts/build_webui.sh` with Node.js
and npm on `PATH`. It uses `npm exec` to run the pnpm version pinned in
`package.json`, avoiding older global pnpm/Corepack launchers that can try to
load pnpm 12's native executable as JavaScript. The first run needs network access
to populate npm's cache.

`build` checks TypeScript (including Vue templates) before producing `dist/`.
For frontend development with the native bridge, build the dev desktop app once:

```bash
dt_image_search/scripts/macos_release_flow.sh --skip-release --product main --build-type dev
```

Start Vite from a terminal:

```bash
cd webui
npm exec --yes --package=pnpm@12.9.1 -- pnpm dev
```

Then launch `pyinstaller-dist-dev/AuSearch-dev.app`. The dev app opens
`http://localhost:5173` inside the native shell, retaining the folder chooser and
other bridge APIs while Vite hot reloads frontend changes. It starts its own index
server on port 8000 and supplies a random authentication token in the page URL.
The token survives page reloads, so `VITE_DTS_TOKEN` is unnecessary for this workflow.
Stop any separately launched index server on port 8000 first, and leave
`DTS_DEV_PORT` unset or set to 8000. Vite requires port 5173 and fails if it is
occupied instead of silently selecting another port. Start Vite before opening
the dev app. Production builds continue serving the bundled UI on an automatically
selected backend port.

The same workflow works without packaging by starting the source shell from the
repository root while Vite is running:

```bash
DTIS_BUILD_TYPE=dev uv run --frozen python -m dt_image_search.shell
```

For browser-only frontend development, start a separate index server on port 8000:

```bash
uv run --frozen python -m dt_image_search.index_server --auth-token local-dev --port 8000
```

Wait for `DTS_READY 8000`, then run Vite in a second terminal with the same port
and token:

```bash
cd webui && DTS_DEV_PORT=8000 VITE_DTS_TOKEN=local-dev npm exec pnpm dev
```

Without `--port`, the index server chooses a free port automatically for the
desktop shell. To use that mode with Vite, set `DTS_DEV_PORT` to the actual
port printed in `DTS_READY`; Vite defaults to 8000 when it is unset. Restart
Vite after changing `DTS_DEV_PORT`.

Open `http://localhost:5173/?auth=local-dev` to replace any previously stored
token. Browser-only mode has no native bridge, so **添加文件夹** requires the
desktop shell.

Without `--port`, the index server chooses a free port automatically for the
desktop shell. To use that mode with Vite, set `DTS_DEV_PORT` to the actual
port printed in `DTS_READY`; Vite defaults to 8000 when it is unset. Restart
Vite after changing `DTS_DEV_PORT`.

`stores/status.ts` owns model readiness and refreshes the folder store from
the same status snapshot. Search and settings consume that shared state.
`stores/events.ts` restores it after every WebSocket connection, discards
responses from closed connections and tells mounted browse views to refresh.
Page-specific selection and loading state remain in their views.

Progress does not occupy a global status banner. Operation errors appear as
transient, dismissible messages at the top center of the window; repeated
identical visible messages are grouped. Ordinary indexing updates stay in the
folder badges. Settings owns the model download display (percentage and
downloaded size, or an indeterminate progress bar when the total is unknown).
`GET /status` includes `model_download` alongside `model_state`; live
`model_download_progress` and `model_state_changed` events keep it current.
Newer model events take precedence over an HTTP snapshot already in flight.
Backend status messages with `level: "error"` produce toasts; informational
`status_message` events remain available to legacy clients without UI banners.

Keyboard navigation follows the native Tab / Shift+Tab order through navigation,
controls and content. On the search page, Enter submits immediately and Tab or
Arrow Down enters the results. While loading, the results region remains a Tab
stop; results receive focus when ready only if the user has entered that region.
Each image list has one Tab stop. Arrow keys move between images, Home / End
select the first / last image, and Enter / Space opens the viewer. Shift+Tab
returns from search results to the query.

Escape on the search page returns to Browse without clearing the query or the
previously browsed directory. Escape in the viewer returns to the source list
and focuses the last viewed image. Browse and Search are cached by the router
shell to retain their local selection and scroll state. Directory tree arrows
expand, collapse and move focus; Enter / Space browses the focused directory,
and Shift+F10 opens a registered root's context menu.

The header's 快捷键 entry opens the keyboard guide, including Cmd+F / Ctrl+F
for search and F6 / Shift+F6 for switching major regions. Commands that conflict
with browser shortcuts, such as Cmd+1 / Ctrl+1, are enabled only inside the
native desktop shell. Open dialogs, menus and IME composition take priority
over page navigation.

The browse sidebar is a lazy directory tree with one root per registered folder.
Registered roots show the directory name on the first line, truncated in the
middle when necessary; hovering shows the full path. The second line shows the
indexing status and the last image or index data change time in local time.
Existing folders without a recorded update show “暂无更新记录” until an image
or index entry changes. The timestamp is persisted in SQLite and returned in
the folder API's `updated_at` field.
Right-click a root to open it in the system file manager or remove it from the
index. Removal requires confirmation and preserves the original files.
Opening directories uses the native `open_folder` bridge, so an existing dev
app must be rebuilt once to expose that method; subsequent UI edits hot reload.

Settings includes a 日志 card with 打开日志文件夹. It opens the current app's
`logs` directory in the system file manager using the same app data resolver as
file logging, including dev/release paths. This remains available if the index
server is offline. The button requires the native `open_logs_folder` bridge;
rebuild an existing desktop app to expose it. Browsers and older shells show
the button disabled.

`composables/useFolderTree.ts` keeps expansion and selection local to the page;
directory keys combine the registered root id and full directory path.
`GET /browse` enumerates immediate filesystem directories inside that root and
returns indexed images owned by its id. Navigating a subdirectory never registers
another folder or creates an index. Refresh and filesystem events reload expanded
branches, while breadcrumb navigation reveals the selected directory in the tree.
Live refresh updates folder metadata and reconciles directory additions and
removals in place. Existing rows and status tags stay mounted, retaining focus,
selection, and expansion without replaying the tag entrance animation. Collapsed
branches reload lazily when reopened after a refresh.

Define visual values in `src/styles/tokens.css`; components reference the
`--dts-*` variables. The token tests build into a temporary directory, check
the resulting theme CSS and reject literal colors/dimensions in components.

## Mobile album backup

The 手机备份 navigation entry and the browse sidebar open `/backup`.
Choose a writable parent directory, then scan the shared iOS/Android QR code
from AuBackup. Pairing uses the existing LAN and USB transports and its
15-minute token lifetime. Windows users can inspect and install the bundled
Apple USB support components here; LAN and Android backup remain available
without those components.
The WebUI endpoints control the desktop only. Existing AuBackup clients keep
using the original QR payload, `/api/mobile/pairing/claim`, transfer endpoints,
trust proofs, and LAN/USB transports; they do not call `/mobile-backup`.
The WebUI migration does not require a mobile app update.

The page displays device folders, transferred/total/failed counts, the last
successful backup, and actions to stop, back up again, browse photos, or open
the destination. Backing up again reuses the device binding. When a different
phone scans that session, the user explicitly chooses a new directory, repairs
the original binding, or cancels. Stopping preserves received files.

`stores/mobileBackup.ts` serializes commands and rejects stale polling
responses. The mounted page polls progress once per second, refreshes after
WebSocket reconnection, and stops polling on navigation. Pairing intent belongs
to the backend, so leaving or reloading the page does not cancel it. A server
restart preserves stored backup records; an unclaimed QR must be recreated.

The authenticated `/mobile-backup` API is separate from the `/backup` SPA
route so refreshing the page works in both bundled and Vite modes.
An existing dev desktop app must be rebuilt after adding these Python APIs.
Vite hot reload only updates the frontend: an older packaged backend returns
the SPA HTML for unknown GET routes and rejects pairing POST requests.
The page reports this as a desktop update requirement rather than a connection
failure. Rebuild and relaunch the dev app using the workflow above, or stop it
and run the source shell to load the current Python code.

`mobile/mobile_backup_service.py` coordinates the existing pairing and transfer
services without Qt dialogs, takes over indexing when transfer starts, and
releases transports on server shutdown. It reuses `mobile_backup_parent_path`,
the existing mobile tables, device folders, and trust protocol without changing
the database schema or mobile clients.

## SnapGet desktop

This is also SnapGet's frontend project. The build emits `snapget.html` alongside
AuSearch's `index.html`, using the same Vue 3, Element Plus, and design tokens.
SnapGet's views live in `src/snapget/`. They read complete, window-scoped Python
view models through pywebview's JS API, with no dependency on the image index
server or its stores. Python owns transfer state and native actions.

Build once, then launch the receiver from the repository root:

```bash
bash dt_image_search/scripts/build_webui.sh
uv run --frozen python -m dt_image_search.scripts.instant_share_agent_main
```

For SnapGet frontend development, build and install the dev desktop app once:

```bash
bash dt_image_search/scripts/macos_release_flow.sh --skip-release --product snapget --build-type dev
```

Dev packages skip the frontend build and omit `webui/dist`. Start Vite before
using the dev app's share windows:

```bash
pnpm -C webui dev:snapget
```

Both packaged and source dev receivers load Vite's `snapget.html`, keeping the
native bridge while Vite hot reloads UI changes. Vite prefers port 8100 and
automatically chooses another available port if necessary. The command writes
its actual URL to `webui-dev.json` in SnapGet's dev data directory, which native
windows read automatically. On macOS this is
`~/Library/Application Support/net.boldman/imagesearch-dev/SnapGet-dev/`.
For the source receiver, set `DTIS_BUILD_TYPE=dev`. Production SnapGet continues
to load its bundled page.
See [`instant_sharing/README.md`](../instant_sharing/README.md) for lifecycle,
platform requirements, packaging, and device verification.
