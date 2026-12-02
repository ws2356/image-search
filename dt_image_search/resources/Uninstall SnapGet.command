#!/bin/bash
# Remove the installed SnapGet application and login agent while preserving data.
# Author: GPT-5
# Created: 2026-12-02
set -euo pipefail

main() {
    local label="net.boldman.ausearch.instantshare"
    local script_dir app_path bundle_id current_uid user_name user_uid user_home
    local agent_path target
    script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
    app_path="$(cd "$script_dir/../.." && pwd -P)"
    bundle_id=$(/usr/libexec/PlistBuddy -c "Print :CFBundleIdentifier" "$app_path/Contents/Info.plist")
    case "$app_path:$bundle_id" in
        *.app:vip.wansong.dtimagesearch.instantshare|*.app:vip.wansong.dtimagesearch.instantshare.dev) ;;
        *)
            echo "Error: Run this script from inside the SnapGet application bundle." >&2
            return 1
            ;;
    esac

    current_uid=$(/usr/bin/id -u)
    if [[ "$current_uid" -ne 0 ]]; then
        user_name=$(/usr/bin/id -un)
    elif [[ -n "${SUDO_USER:-}" && "$SUDO_USER" != "root" ]]; then
        user_name="$SUDO_USER"
    else
        user_name=$(/usr/bin/stat -f "%Su" /dev/console)
    fi
    if [[ -z "$user_name" || "$user_name" == "root" || "$user_name" == "loginwindow" ]]; then
        echo "Error: Run the uninstaller from the macOS user's login session." >&2
        return 1
    fi
    user_uid=$(/usr/bin/id -u "$user_name")
    user_home=$(/usr/bin/dscl . -read "/Users/$user_name" NFSHomeDirectory |
        /usr/bin/awk '{sub(/^NFSHomeDirectory: /, ""); print}')
    if [[ "$user_uid" -eq 0 || "$user_home" != /* || "$user_home" == "/" ]]; then
        echo "Error: Could not determine the user's home directory and UID." >&2
        return 1
    fi
    agent_path="$user_home/Library/LaunchAgents/$label.plist"
    target="gui/$user_uid/$label"

    local remove_app=(/bin/rm -rf -- "$app_path")
    if [[ "$app_path" == "/Applications/"* && "$current_uid" -ne 0 ]]; then
        echo "Administrator permission is required to remove $app_path."
        # Authenticate before changing launchd so cancellation leaves the app usable.
        /usr/bin/sudo -v
        remove_app=(/usr/bin/sudo "${remove_app[@]}")
    fi

    echo "Stopping $target..."
    if ! /bin/launchctl bootout "$target"; then
        # An already stopped agent is fine; a still loaded agent can restart the app.
        if /bin/launchctl print "$target" >/dev/null 2>&1; then
            echo "Error: Could not stop SnapGet. No files were removed." >&2
            return 1
        fi
    fi
    /bin/rm -f -- "$agent_path"

    echo "Removing $app_path..."
    "${remove_app[@]}"
    echo "SnapGet uninstalled. Application data and logs in $user_home/Library are preserved."
}

# Parse the whole function before it removes the bundle containing this script.
main "$@"
