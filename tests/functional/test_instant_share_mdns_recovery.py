"""Verify discovery recovery over real LAN or loopback multicast sockets.

Author: Codex (GPT-6)
Created: 2026-12-05
"""
from __future__ import annotations

import os
import queue
import threading
import time
from uuid import uuid4

import pytest
from zeroconf import IPVersion, ServiceBrowser, ServiceListener, Zeroconf

from instant_sharing.lan_discovery import get_lan_ip_addresses
from instant_sharing.mdns import (
    INSTANT_SHARE_MDNS_SERVICE_TYPE,
    DeviceNameAdvertisement,
    InstantShareBleService,
    InstantShareMDNSAdvertiser,
)


class _DiscoveryObserver(ServiceListener):
    def __init__(self, service_name):
        self.service_name = service_name
        self.events = queue.Queue()

    def add_service(self, zeroconf, service_type, name):
        if name == self.service_name:
            info = zeroconf.get_service_info(service_type, name, timeout=3000)
            if info is not None:
                self.events.put(info)

    def update_service(self, zeroconf, service_type, name):
        self.add_service(zeroconf, service_type, name)

    def remove_service(self, zeroconf, service_type, name):
        if name == self.service_name:
            self.events.put(None)

    def wait_for(self, predicate):
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            try:
                info = self.events.get(timeout=max(0.01, deadline - time.monotonic()))
            except queue.Empty:
                break
            if predicate(info):
                return info
        raise AssertionError("Expected mDNS discovery update did not arrive over the network")


@pytest.mark.skipif(
    os.environ.get("SNAPGET_MDNS_LIVE_TEST") != "1",
    reason="Set SNAPGET_MDNS_LIVE_TEST=1 to exercise real multicast sockets",
)
@pytest.mark.parametrize("interface", ["loopback", "lan"])
def test_real_discovery_recovers_after_offline_and_same_ip_refresh(interface):
    addresses = (
        ["127.0.0.1"]
        if interface == "loopback"
        else get_lan_ip_addresses(include_loopback_fallback=False)
    )
    assert addresses, "LAN mDNS verification requires an active LAN interface"
    desktop_name = f"SnapGet Recovery {uuid4().hex[:8]}"
    observer = _DiscoveryObserver(f"{desktop_name}.{INSTANT_SHARE_MDNS_SERVICE_TYPE}")
    online = threading.Event()
    stage = ["initial"]
    clock = [0.0]
    advertiser = InstantShareMDNSAdvertiser(
        ble_service=InstantShareBleService(
            device_name_provider=lambda: DeviceNameAdvertisement(stage[0], desktop_name),
            bootstrap_handler=lambda _: None,
        ),
        desktop_name=desktop_name,
        port=50399,
        tls_port=50406,
        address_provider=lambda: addresses if online.is_set() else [],
        poll_interval_seconds=0.1,
        clock=lambda: clock[0],
    )
    browser_connection = Zeroconf(interfaces=addresses, ip_version=IPVersion.V4Only)
    browser = ServiceBrowser(browser_connection, INSTANT_SHARE_MDNS_SERVICE_TYPE, observer)
    try:
        assert not advertiser.start()
        assert advertiser.is_running
        assert not advertiser.is_advertising

        online.set()
        initial = observer.wait_for(
            lambda info: info is not None and info.properties.get(b"device_name") == b"initial"
        )
        assert initial.properties[b"ip"].decode().split(",") == addresses
        assert sorted(initial.parsed_addresses()) == addresses

        online.clear()
        observer.wait_for(lambda info: info is None)
        assert not advertiser.is_advertising

        stage[0] = "reconnected"
        online.set()
        observer.wait_for(
            lambda info: info is not None and info.properties.get(b"device_name") == b"reconnected"
        )

        stage[0] = "native refresh"
        advertiser.request_refresh()
        observer.wait_for(
            lambda info: info is not None and info.properties.get(b"device_name") == b"native refresh"
        )
        registration_deadline = time.monotonic() + 5
        registration_wait = threading.Event()
        while not advertiser.is_advertising and time.monotonic() < registration_deadline:
            registration_wait.wait(0.01)
        assert advertiser.is_advertising

        stage[0] = "periodic repair"
        clock[0] = 61.0
        repaired = observer.wait_for(
            lambda info: info is not None and info.properties.get(b"device_name") == b"periodic repair"
        )
        assert repaired.properties[b"ip"] == initial.properties[b"ip"]
        assert repaired.properties[b"tls_port"] == b"50406"

        advertiser.stop()
        observer.wait_for(lambda info: info is None)
        assert not advertiser.is_running
    finally:
        advertiser.stop()
        browser.cancel()
        browser_connection.close()
