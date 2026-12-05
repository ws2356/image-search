from __future__ import annotations

import threading
import plistlib
import socket
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

from dt_image_search.tools.dts_event_bus import EventBus
from dt_image_search.tools.dts_network_monitor import NetworkMonitor
from instant_sharing.lan_discovery import get_lan_ip_addresses
from instant_sharing.mdns import (
    INSTANT_SHARE_MDNS_SERVICE_TYPE,
    BootstrapRequest,
    ConnectionConfig,
    DeviceNameAdvertisement,
    InstantShareBleDaemon,
    InstantShareBleService,
    InstantShareMDNSAdvertiser,
)
from instant_sharing.contracts import (
    InstantShareMetadata,
    PayloadClass,
    TargetIntent,
    TrustMode,
)



def _default_metadata(**kwargs) -> InstantShareMetadata:
    defaults = {
        "flow_id": "instant_share",
        "payload_class": PayloadClass.TEXT,
        "target_intent": TargetIntent.CLIPBOARD_ONLY,
        "trust_mode": TrustMode.FIRST_SHARE,
    }
    defaults.update(kwargs)
    return InstantShareMetadata(**defaults)




class TestConnectionConfig:
    def test_from_dict_valid(self) -> None:
        raw = {
            "session_id": "a1b2c3d4-e5f6-7890-abcd-ef1234567890",
            "mobile_port": 8080,
            "mobile_ip_list": ["192.168.1.5"],
            "correlation_id": "a1b2c3d4-e5f6-7890-abcd-ef1234567891",
            "payload_class": "text",
            "target_intent": "clipboard_only",
            "trust_mode": "first_share",
        }
        config = ConnectionConfig.from_dict(raw)
        assert config.session_id == raw["session_id"]
        assert config.mobile_port == 8080
        assert config.mobile_ip_list == ("192.168.1.5",)
        assert config.correlation_id == raw["correlation_id"]
        assert config.metadata.payload_class == PayloadClass.TEXT

    def test_from_dict_invalid_port(self) -> None:
        raw = {
            "session_id": "a1b2c3d4-e5f6-7890-abcd-ef1234567890",
            "mobile_port": 0,
            "mobile_ip_list": ["192.168.1.5"],
            "correlation_id": "a1b2c3d4-e5f6-7890-abcd-ef1234567891",
            "payload_class": "text",
            "target_intent": "clipboard_only",
            "trust_mode": "first_share",
        }
        with pytest.raises(ValueError, match="mobile_port"):
            ConnectionConfig.from_dict(raw)

    def test_from_dict_empty_ip_list(self) -> None:
        raw = {
            "session_id": "a1b2c3d4-e5f6-7890-abcd-ef1234567890",
            "mobile_port": 8080,
            "mobile_ip_list": [],
            "correlation_id": "a1b2c3d4-e5f6-7890-abcd-ef1234567891",
            "payload_class": "text",
            "target_intent": "clipboard_only",
            "trust_mode": "first_share",
        }
        with pytest.raises(ValueError, match="mobile_ip_list"):
            ConnectionConfig.from_dict(raw)


class TestBootstrapRequest:
    def test_from_dict_valid(self) -> None:
        raw = {
            "session_id": "a1b2c3d4-e5f6-7890-abcd-ef1234567890",
            "mobile_port": 8080,
            "mobile_ip_list": ["192.168.1.5"],
            "correlation_id": "a1b2c3d4-e5f6-7890-abcd-ef1234567891",
            "payload_class": "text",
            "target_intent": "clipboard_only",
        }
        req = BootstrapRequest.from_dict(raw)
        assert req.session_id == raw["session_id"]
        assert req.mobile_port == 8080
        assert req.mobile_ip_list == ("192.168.1.5",)
        assert req.payload_class == "text"
        assert req.target_intent == "clipboard_only"

    def test_from_dict_invalid_payload_class(self) -> None:
        raw = {
            "session_id": "a1b2c3d4-e5f6-7890-abcd-ef1234567890",
            "mobile_port": 8080,
            "mobile_ip_list": ["192.168.1.5"],
            "correlation_id": "a1b2c3d4-e5f6-7890-abcd-ef1234567891",
            "payload_class": "video",
            "target_intent": "clipboard_only",
        }
        with pytest.raises(ValueError, match="payload_class"):
            BootstrapRequest.from_dict(raw)

    def test_from_dict_invalid_target_intent(self) -> None:
        raw = {
            "session_id": "a1b2c3d4-e5f6-7890-abcd-ef1234567890",
            "mobile_port": 8080,
            "mobile_ip_list": ["192.168.1.5"],
            "correlation_id": "a1b2c3d4-e5f6-7890-abcd-ef1234567891",
            "payload_class": "text",
            "target_intent": "file_only",
        }
        with pytest.raises(ValueError, match="target_intent"):
            BootstrapRequest.from_dict(raw)

    def test_from_dict_invalid_ip(self) -> None:
        raw = {
            "session_id": "a1b2c3d4-e5f6-7890-abcd-ef1234567890",
            "mobile_port": 8080,
            "mobile_ip_list": ["not-an-ip"],
            "correlation_id": "a1b2c3d4-e5f6-7890-abcd-ef1234567891",
            "payload_class": "text",
            "target_intent": "clipboard_only",
        }
        with pytest.raises(ValueError):
            BootstrapRequest.from_dict(raw)





class TestInstantShareBleService:
    def _make_service(self, bootstrap_handler=None):
        return InstantShareBleService(
            device_name_provider=lambda: DeviceNameAdvertisement(
                device_name="Test PC", receiver_id="dev-001"
            ),
            bootstrap_handler=bootstrap_handler or (lambda _: None),
        )

    def test_read_device_name(self) -> None:
        svc = self._make_service()
        result = svc.read_characteristic("DeviceName")
        assert result["device_name"] == "Test PC"
        assert result["receiver_id"] == "dev-001"

    def test_read_unknown_characteristic_raises(self) -> None:
        svc = self._make_service()
        with pytest.raises(KeyError):
            svc.read_characteristic("Unknown")

    def test_handle_bootstrap(self) -> None:
        handler_called = []

        def handler(cc):
            handler_called.append(cc)

        svc = self._make_service(bootstrap_handler=handler)
        from uuid import uuid4
        metadata = _default_metadata()
        config = ConnectionConfig(
            session_id=str(uuid4()),
            mobile_port=8080,
            mobile_ip_list=("192.168.1.5",),
            correlation_id=str(uuid4()),
            metadata=metadata,
        )
        svc.handle_bootstrap(config)
        assert len(handler_called) == 1
        assert svc.active_connection_config is config

    def test_active_connection_config_none_initially(self) -> None:
        svc = self._make_service()
        assert svc.active_connection_config is None


class TestInstantShareBleDaemon:
    def test_start_stop_lifecycle(self) -> None:
        svc = InstantShareBleService(
            device_name_provider=lambda: DeviceNameAdvertisement("d", "r"),
            bootstrap_handler=lambda _: None,
        )
        daemon = InstantShareBleDaemon(
            ble_service=svc,
            is_enabled=lambda: True,
        )
        assert not daemon.is_running
        started = daemon.start()
        assert started
        assert daemon.is_running
        daemon.stop()
        assert not daemon.is_running

    def test_refuses_start_when_disabled(self) -> None:
        svc = InstantShareBleService(
            device_name_provider=lambda: DeviceNameAdvertisement("d", "r"),
            bootstrap_handler=lambda _: None,
        )
        daemon = InstantShareBleDaemon(
            ble_service=svc,
            is_enabled=lambda: False,
        )
        assert not daemon.start()
        assert not daemon.is_running


class TestInstantShareMDNSAdvertiser:
    def test_constructor(self) -> None:
        svc = InstantShareBleService(
            device_name_provider=lambda: DeviceNameAdvertisement("My Mac", "dev-1"),
            bootstrap_handler=lambda _: None,
        )
        advertiser = InstantShareMDNSAdvertiser(
            ble_service=svc,
            desktop_name="My Mac",
            port=9527,
            tls_port=9528,
        )
        assert advertiser.is_advertising is False
        assert advertiser.is_running is False
        assert advertiser.last_error is None

    @patch("instant_sharing.mdns.Zeroconf")
    def test_start_stop(self, mock_zeroconf_cls) -> None:
        mock_zc = Mock()
        mock_zeroconf_cls.return_value = mock_zc

        svc = InstantShareBleService(
            device_name_provider=lambda: DeviceNameAdvertisement("Test", "dev-1"),
            bootstrap_handler=lambda _: None,
        )
        advertiser = InstantShareMDNSAdvertiser(
            ble_service=svc,
            desktop_name="Test",
            port=9527,
            tls_port=9528,
            address_provider=lambda: ["192.168.1.1"],
        )
        started = advertiser.start()
        assert started
        assert advertiser.is_running
        mock_zc.register_service.assert_called_once()
        advertiser.stop()
        mock_zc.close.assert_called_once()


class _Network:
    def __init__(self):
        self.addresses = ["192.168.50.17"]
        self.now = 0.0
        self.condition = threading.Condition()
        self.scans = 0
        self.registration_failures = 0
        self.construction_failures = 0
        self.close_failures = 0
        self.address_failure = False
        self.attempts = []
        self.published = []
        self.closed = []
        self.live = set()
        self.max_live = 0
        self.registration_entered = threading.Event()
        self.registration_release = threading.Event()
        self.registration_release.set()

    def read_addresses(self):
        with self.condition:
            self.scans += 1
            self.condition.notify_all()
            if self.address_failure:
                raise OSError("Interface enumeration failed")
            return list(self.addresses)

    def connect(self, *, interfaces, ip_version):
        with self.condition:
            if self.construction_failures:
                self.construction_failures -= 1
                raise OSError("Interface disappeared before bind")
            connection = _Connection(self, interfaces)
            self.live.add(connection)
            self.max_live = max(self.max_live, len(self.live))
            self.condition.notify_all()
            return connection

    def wait_for(self, predicate):
        with self.condition:
            assert self.condition.wait_for(predicate, timeout=3), "mDNS did not reach the expected state"


class _Connection:
    def __init__(self, network, interfaces):
        self.network = network
        self.interfaces = interfaces

    def register_service(self, info, **kwargs):
        network = self.network
        with network.condition:
            network.attempts.append(info)
            network.registration_entered.set()
            network.condition.notify_all()
        if not network.registration_release.wait(timeout=3):
            raise TimeoutError("Test did not release registration")
        with network.condition:
            if network.registration_failures:
                network.registration_failures -= 1
                raise OSError("Network unavailable during registration")
            network.published.append(info)
            network.condition.notify_all()

    def close(self):
        with self.network.condition:
            if self.network.close_failures:
                self.network.close_failures -= 1
                raise OSError("Multicast shutdown temporarily failed")
            self.network.closed.append(self)
            self.network.live.remove(self)
            self.network.condition.notify_all()


@pytest.fixture
def recovering_advertiser():
    network = _Network()
    service = InstantShareBleService(
        device_name_provider=lambda: DeviceNameAdvertisement("My Mac", "dev-1"),
        bootstrap_handler=lambda _: None,
    )
    advertiser = InstantShareMDNSAdvertiser(
        ble_service=service,
        desktop_name="My Mac",
        port=50399,
        tls_port=50406,
        address_provider=network.read_addresses,
        poll_interval_seconds=0.01,
        refresh_interval_seconds=60,
        clock=lambda: network.now,
    )
    with patch("instant_sharing.mdns.Zeroconf", side_effect=network.connect):
        try:
            yield advertiser, network
        finally:
            network.registration_release.set()
            advertiser.stop()
    assert not advertiser.is_running
    assert not network.live


class TestMDNSNetworkRecovery:
    def test_advertises_ios_contract_with_matching_addresses_and_interfaces(self, recovering_advertiser):
        advertiser, network = recovering_advertiser
        network.addresses = ["192.168.50.17", "10.0.0.2", "192.168.50.17"]

        assert advertiser.start()

        info = network.published[-1]
        assert info.type == "_instantshare._tcp.local."
        assert info.properties == {
            b"ver": b"1",
            b"device_name": b"My Mac",
            b"ip": b"10.0.0.2,192.168.50.17",
            b"port": b"50399",
            b"tls_port": b"50406",
        }
        assert info.parsed_addresses() == ["10.0.0.2", "192.168.50.17"]
        assert next(iter(network.live)).interfaces == info.parsed_addresses()

    def test_start_offline_recovers_without_a_network_notification(self, recovering_advertiser):
        advertiser, network = recovering_advertiser
        network.addresses = []

        assert not advertiser.start()
        assert advertiser.is_running
        assert not advertiser.is_advertising
        assert not network.live
        assert not network.published

        network.addresses = ["192.168.50.17"]
        network.wait_for(lambda: advertiser.is_advertising)
        assert network.published[-1].properties[b"ip"] == b"192.168.50.17"

    @pytest.mark.parametrize("restored_ip", ["192.168.50.17", "10.0.0.8"])
    def test_disconnect_then_reconnect_with_same_or_different_ip(self, recovering_advertiser, restored_ip):
        advertiser, network = recovering_advertiser
        assert advertiser.start()
        previous = next(iter(network.live))

        network.addresses = []
        network.wait_for(lambda: not advertiser.is_advertising and not network.live)
        assert previous in network.closed
        assert len(network.published) == 1

        network.addresses = [restored_ip]
        network.wait_for(lambda: len(network.published) == 2 and advertiser.is_advertising)
        assert network.published[-1].properties[b"ip"] == restored_ip.encode()
        assert network.max_live == 1

    def test_switch_network_without_offline_notification(self, recovering_advertiser):
        advertiser, network = recovering_advertiser
        assert advertiser.start()
        previous = next(iter(network.live))

        network.addresses = ["10.0.0.8"]
        network.wait_for(lambda: len(network.published) == 2 and advertiser.is_advertising)
        assert network.published[-1].properties[b"ip"] == b"10.0.0.8"
        assert previous in network.closed

    @pytest.mark.parametrize("failure", ["construction_failures", "registration_failures"])
    def test_network_failure_retries_without_further_notifications(self, recovering_advertiser, failure):
        advertiser, network = recovering_advertiser
        setattr(network, failure, 1)

        advertiser.start(timeout_seconds=0)

        network.wait_for(lambda: advertiser.is_advertising)
        assert advertiser.last_error is None
        assert len(network.published) == 1
        assert len(network.live) == 1
        if failure == "registration_failures":
            assert len(network.attempts) == 2
            assert len(network.closed) == 1

    def test_address_read_failure_withdraws_then_recovers(self, recovering_advertiser):
        advertiser, network = recovering_advertiser
        assert advertiser.start()

        network.address_failure = True
        network.wait_for(lambda: advertiser.last_error is not None and not network.live)
        assert not advertiser.is_advertising
        assert advertiser.is_running

        network.address_failure = False
        network.wait_for(lambda: len(network.published) == 2 and advertiser.is_advertising)
        assert advertiser.last_error is None

    def test_native_notification_refreshes_sockets_even_when_ip_is_unchanged(self, recovering_advertiser):
        advertiser, network = recovering_advertiser
        assert advertiser.start()
        previous = next(iter(network.live))

        advertiser.request_refresh()

        network.wait_for(lambda: len(network.published) == 2 and advertiser.is_advertising)
        assert previous in network.closed
        assert network.published[0].properties == network.published[-1].properties
        assert network.max_live == 1

    def test_failed_cleanup_is_retried_before_opening_new_sockets(self, recovering_advertiser):
        advertiser, network = recovering_advertiser
        assert advertiser.start()
        previous = next(iter(network.live))
        network.close_failures = 1

        advertiser.request_refresh()

        network.wait_for(lambda: len(network.published) == 2 and advertiser.is_advertising)
        assert previous in network.closed
        assert network.max_live == 1
        assert advertiser.last_error is None

    def test_periodic_refresh_recovers_same_ip_when_notifications_are_missed(self, recovering_advertiser):
        advertiser, network = recovering_advertiser
        assert advertiser.start()
        previous = next(iter(network.live))

        network.now = 61
        network.wait_for(lambda: len(network.published) == 2 and advertiser.is_advertising)
        assert previous in network.closed

        scans_after_refresh = network.scans
        network.wait_for(lambda: network.scans >= scans_after_refresh + 3)
        assert len(network.published) == 2

    def test_notification_burst_during_registration_converges_on_latest_network(self, recovering_advertiser):
        advertiser, network = recovering_advertiser
        network.registration_release.clear()
        advertiser.start(timeout_seconds=0)
        assert network.registration_entered.wait(timeout=1)
        assert not advertiser.is_advertising

        network.addresses = ["10.0.0.8"]
        for notification in range(20):
            advertiser.request_refresh()
        network.registration_release.set()

        network.wait_for(
            lambda: advertiser.is_advertising and len(network.published) >= 2
            and network.published[-1].properties[b"ip"] == b"10.0.0.8"
        )
        assert network.max_live == 1
        assert all(info.properties[b"ip"] for info in network.published)

    def test_stop_during_registration_prevents_overlapping_restart_or_resurrection(self, recovering_advertiser):
        advertiser, network = recovering_advertiser
        network.registration_release.clear()
        advertiser.start(timeout_seconds=0)
        assert network.registration_entered.wait(timeout=1)

        advertiser.stop(timeout_seconds=0.01)
        advertiser.request_refresh()
        assert not advertiser.start(timeout_seconds=0)
        assert len(network.attempts) == 1
        assert not advertiser.is_advertising

        network.registration_release.set()
        network.wait_for(lambda: not network.live)
        advertiser.stop()
        assert not advertiser.is_running
        assert len(network.attempts) == 1

        assert advertiser.start()
        assert len(network.published) == 2
        assert network.max_live == 1

    def test_daemon_stop_also_stops_recovery_started_offline(self, recovering_advertiser):
        advertiser, network = recovering_advertiser
        network.addresses = []
        heartbeat = threading.Event()
        daemon = InstantShareBleDaemon(
            ble_service=InstantShareBleService(
                device_name_provider=lambda: DeviceNameAdvertisement("My Mac", "dev-1"),
                bootstrap_handler=lambda _: None,
            ),
            is_enabled=lambda: True,
            mdns_advertiser=advertiser,
            heartbeat=heartbeat.set,
        )
        try:
            assert daemon.start()
            assert heartbeat.wait(timeout=1)
            assert advertiser.is_running
        finally:
            daemon.stop()
        assert not advertiser.is_running
        assert not network.published


class TestLANAddressDiscovery:
    @pytest.fixture
    def interfaces(self):
        addresses = {
            "en0": [
                SimpleNamespace(family=socket.AF_INET, address="192.168.50.17"),
                SimpleNamespace(family=socket.AF_INET, address="192.168.50.17"),
                SimpleNamespace(family=socket.AF_INET6, address="fe80::1"),
            ],
            "en1": [SimpleNamespace(family=socket.AF_INET, address="10.0.0.8")],
            "lo0": [SimpleNamespace(family=socket.AF_INET, address="127.0.0.1")],
            "link": [SimpleNamespace(family=socket.AF_INET, address="169.254.1.2")],
            "pending": [SimpleNamespace(family=socket.AF_INET, address="10.0.0.9")],
        }
        stats = {
            name: SimpleNamespace(isup=name != "en1")
            for name in addresses if name != "pending"
        }
        with patch("instant_sharing.lan_discovery.psutil.net_if_addrs", return_value=addresses), \
             patch("instant_sharing.lan_discovery.psutil.net_if_stats", return_value=stats):
            yield stats

    def test_mdns_uses_active_interfaces_without_hostname_resolution(self, interfaces):
        from instant_sharing.mdns import _local_ip_addresses

        with patch("socket.getaddrinfo", side_effect=OSError("Host name cannot be resolved")):
            assert _local_ip_addresses() == ["192.168.50.17"]

    def test_offline_mdns_never_falls_back_to_loopback(self, interfaces):
        interfaces["en0"].isup = False
        assert get_lan_ip_addresses(include_loopback_fallback=False) == []
        assert get_lan_ip_addresses() == ["127.0.0.1"]

    def test_interface_enumeration_failure_never_advertises_loopback(self):
        with patch("instant_sharing.lan_discovery.psutil.net_if_stats", side_effect=OSError("Offline")):
            assert get_lan_ip_addresses(include_loopback_fallback=False) == []

    def test_native_monitor_notifies_reconnects_even_with_same_ip(self, interfaces):
        bus = EventBus()
        changes = []
        subscription = bus.subscribe(
            "is.network.changed", lambda **change: changes.append(change)
        )
        monitor = NetworkMonitor()
        with patch("dt_image_search.tools.dts_event_bus.default_bus", bus):
            monitor._on_network_changed(None, ["State:/Network/Global/IPv4"], None)
            monitor._on_network_changed(None, ["State:/Network/Global/IPv4"], None)
        subscription.dispose()
        assert changes == [
            {"old_ips": set(), "new_ips": {"192.168.50.17"}},
            {"old_ips": {"192.168.50.17"}, "new_ips": {"192.168.50.17"}},
        ]

    def test_native_monitor_reports_offline_without_loopback(self, interfaces):
        interfaces["en0"].isup = False
        assert NetworkMonitor._get_current_ips() == set()


class TestConstants:
    def test_service_type(self) -> None:
        assert INSTANT_SHARE_MDNS_SERVICE_TYPE == "_instantshare._tcp.local."

    @pytest.mark.parametrize("relative_path", [
        "dt_image_search/resources/AppInfoInstantShare.plist",
        "dt_image_search/resources/AppInfo.plist",
        "mobile/instant-share/App/Info.plist",
        "mobile/instant-share/ShareExtension/Info.plist",
    ])
    def test_bonjour_declarations_match_the_unchanged_ios_service(self, relative_path):
        repo_root = Path(__file__).resolve().parents[2]
        properties = plistlib.loads((repo_root / relative_path).read_bytes())
        assert "_instantshare._tcp" in properties["NSBonjourServices"]
        assert "_instant-share._tcp" not in properties["NSBonjourServices"]

    def test_mdns_port_required(self) -> None:
        from instant_sharing.mdns import InstantShareMDNSAdvertiser
        svc = InstantShareBleService(
            device_name_provider=lambda: DeviceNameAdvertisement("My Mac", "dev-1"),
            bootstrap_handler=lambda _: None,
        )
        advertiser = InstantShareMDNSAdvertiser(
            ble_service=svc,
            desktop_name="My Mac",
            port=9876,
            tls_port=9877,
        )
        import inspect
        sig = inspect.signature(InstantShareMDNSAdvertiser.__init__)
        assert "port" in sig.parameters
        assert sig.parameters["port"].default is inspect.Parameter.empty
        assert "tls_port" in sig.parameters
        assert sig.parameters["tls_port"].default is inspect.Parameter.empty





