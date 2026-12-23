#!/bin/bash

set -euo pipefail

this_scrit="$0"
if [[ "$this_scrit" != /* ]]; then
  this_scrit="$(pwd)/$this_scrit"
fi
this_dir="$(dirname "$this_scrit")"

level=INFO
need_build=false

while [ "$#" -gt 0 ]; do
  case "$1" in
    --build)
      need_build=true
      shift
      ;;
    --log-level)
      level="$2"
      shift 2
      ;;
    *)
      echo "Unknown option: $1"
      exit 1
      ;;
  esac
done


export PYTHONPATH=${PYTHONPATH:-}${PYTHONPATH:+:}.

echo "PYTHONPATH set to: $PYTHONPATH"

export IS_TESTING=true

# Legacy Qt widget/controller tests are superseded by service and WebUI tests.
unit_and_functional_tests=(
  tests/unit/test_instant_share_client.py
  tests/unit/test_instant_share_features.py
  tests/unit/test_instant_share_session.py
  tests/unit/test_instant_share_delivery.py
  tests/unit/test_instant_share_receiver.py
  tests/unit/test_instant_share_lifecycle_notifications.py
  tests/unit/test_instant_share_runtime.py
  tests/unit/test_instant_share_sender_validation.py
  tests/unit/test_instant_share_signature_verification.py
  tests/unit/test_instant_share_tls_server.py
  tests/unit/test_instant_share_telemetry.py
  tests/unit/test_instant_share_mini_window.py
  tests/unit/test_snapget_shell.py
  tests/unit/test_snapget_share_source.py
  tests/unit/test_snapget_home.py
  tests/unit/test_snapget_preinstall.py
  tests/unit/test_snapget_postinstall.py
  tests/unit/test_snapget_uninstall.py
  tests/unit/test_model_state.py
  tests/unit/test_dts_model_downloader.py
  tests/unit/test_transformers_frozen_compat.py
  tests/unit/test_index_model_failure.py
  tests/unit/test_mobile_apple_mobile_device_support.py
  tests/unit/test_dts_index.py
  tests/unit/test_dts_db_folder_path_variants.py
  tests/unit/test_index_worker.py
  tests/unit/test_incremental_index_worker.py
  tests/unit/test_mobile_backup_webui.py
  tests/unit/test_mobile_backup_state_machine.py
  tests/unit/test_mobile_pairing_discovery.py
  tests/unit/test_mobile_pairing_service.py
  tests/unit/test_mobile_pairing_session.py
  tests/unit/test_mobile_transfer_service.py
  tests/unit/test_mobile_transport_manager.py
  tests/unit/test_mobile_transport_router.py
  tests/unit/test_mobile_usb_tunnel.py
  tests/unit/test_mobile_usb_ws_adapter.py
  dt_image_search/tests/unit/transport/test_aoa_frame_codec.py
  dt_image_search/tests/unit/transport/test_aoa_host_driver.py
  dt_image_search/tests/unit/transport/test_usb_aoa_adapter.py
  tests/unit/test_android_aoa_poc_contract.py
  tests/unit/test_android_aoa_poc_summary_cli.py
  tests/unit/test_android_aoa_poc_gate_cli.py
  tests/unit/test_feature_flags.py
  tests/unit/test_process_env.py
  tests/unit/test_telemetry_log_filter.py
  tests/unit/test_pil_image_support.py
  tests/unit/test_crash_support.py
  tests/unit/test_device_identity.py
  tests/unit/test_runtime_metadata.py
  tests/unit/test_search_controller.py
  tests/unit/test_search_service.py
  tests/unit/test_folder_service.py
  tests/unit/test_status_messenger.py
  tests/unit/test_get_file_by_id.py
  tests/unit/test_index_server_auth.py
  tests/unit/test_index_server_app.py
  tests/unit/test_index_server_routes.py
  tests/unit/test_index_server_media.py
  tests/unit/test_ws_broker.py
  tests/unit/test_event_bridge.py
  tests/unit/test_app_bootstrap.py
  tests/unit/test_shell_api.py
  tests/unit/test_server_process.py
  tests/unit/test_shell_main.py
  tests/unit/test_macos_menu.py
  tests/unit/test_pyinstaller_spec_paths.py
  tests/unit/test_dts_fs.py
  tests/functional/test_mobile_backup_flow.py
  tests/functional/test_usb_handshake_pc_side.py
  # tests/functional/test_instant_share_e2e.py
  tests/functional/test_crash_recovery_harness.py
  instant_sharing/test_contracts.py
  instant_sharing/test_webrtc_peer.py
  instant_sharing/test_session_id_generator.py
)
 # tests/functional/test_app_flow.py

has_failed=false
for test in "${unit_and_functional_tests[@]}"; do
  if ! uv run --project "$this_dir/../.." --frozen python "$test"; then
    has_failed=true
  fi
done

echo "Running mDNS network recovery tests..."
if ! PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 uv run --project "$this_dir/../.." --frozen python -m pytest \
  "$this_dir/../../tests/unit/test_instant_share_mdns_bootstrap.py" \
  "$this_dir/../../tests/functional/test_instant_share_mdns_recovery.py"; then
  has_failed=true
fi

echo "Running WebUI tests..."
if ! (
  cd "$this_dir/../../webui"
  webui_package_manager="$(node -p "require('./package.json').packageManager")"
  npm exec --yes "--package=$webui_package_manager" -- pnpm test
); then
  has_failed=true
fi

# Run UI tests only on Windows os
# if [[ "$OSTYPE" == "msys" ]]; then
#   if [ "$need_build" = true ]; then
#       echo "Building app with PyInstaller..."
#       pyinstaller dt_image_search/DTImageSearch.spec --noconfirm --clean
#   fi
# 
#   bash "$this_dir/uitest_bootstrap.sh"
#   bash "$this_dir/uitest_start.sh"
# else
#     echo "Skipping UI tests on non-Windows OS"
# fi
# 
if [ "$has_failed" = true ]; then
  echo "Some tests failed. Please check the output above for details."
  exit 1
else
  echo "All tests passed successfully."
fi

# SnapGet screen snapshots are included in the WebUI test suite.
