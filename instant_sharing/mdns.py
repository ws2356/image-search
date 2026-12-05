from __future__ import annotations

import ipaddress
import json
import logging
import socket
import threading
import time
from dataclasses import dataclass
from enum import Enum
from typing import Any, Callable, Mapping

from zeroconf import IPVersion, ServiceInfo, Zeroconf

from instant_sharing.contracts import InstantShareMetadata
from instant_sharing.lan_discovery import get_lan_ip_addresses


_logger = logging.getLogger(__name__)

INSTANT_SHARE_MDNS_SERVICE_TYPE = "_instantshare._tcp.local."


def _local_ip_addresses() -> list[str]:
    return get_lan_ip_addresses(include_loopback_fallback=False)


class CharacteristicAccessMode(str, Enum):
    READ_ONLY = "read_only"
    WRITE_ONLY = "write_only"


class CharacteristicAccessError(RuntimeError):
    pass


@dataclass(frozen=True)
class DeviceNameAdvertisement:
    device_name: str
    receiver_id: str

    def as_dict(self) -> dict[str, str]:
        return {
            "device_name": self.device_name,
            "receiver_id": self.receiver_id,
        }


@dataclass(frozen=True)
class ConnectionConfig:
    session_id: str
    mobile_port: int
    mobile_ip_list: tuple[str, ...]
    correlation_id: str
    metadata: InstantShareMetadata

    def validate(self) -> None:
        if not self.session_id.strip():
            raise ValueError("session_id must not be empty.")
        if not self.correlation_id.strip():
            raise ValueError("correlation_id must not be empty.")
        if self.mobile_port <= 0 or self.mobile_port > 65535:
            raise ValueError("mobile_port must be between 1 and 65535.")
        if not self.mobile_ip_list:
            raise ValueError("mobile_ip_list must contain at least one IP address.")
        for ip_value in self.mobile_ip_list:
            ipaddress.ip_address(ip_value)
        self.metadata.validate()

    def as_dict(self) -> dict[str, object]:
        self.validate()
        return {
            "session_id": self.session_id,
            "mobile_port": self.mobile_port,
            "mobile_ip_list": list(self.mobile_ip_list),
            "correlation_id": self.correlation_id,
            **self.metadata.as_dict(),
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> "ConnectionConfig":
        metadata = InstantShareMetadata.from_dict(raw)
        mobile_port_raw = raw.get("mobile_port")
        if not isinstance(mobile_port_raw, int):
            raise ValueError("mobile_port must be an integer.")
        ip_list_raw = raw.get("mobile_ip_list")
        if not isinstance(ip_list_raw, (list, tuple)):
            raise ValueError("mobile_ip_list must be a list of IP addresses.")
        ip_list = tuple(str(item) for item in ip_list_raw)
        config = cls(
            session_id=str(raw.get("session_id", "")).strip(),
            mobile_port=mobile_port_raw,
            mobile_ip_list=ip_list,
            correlation_id=str(raw.get("correlation_id", "")).strip(),
            metadata=metadata,
        )
        config.validate()
        return config


class InstantShareBleService:
    def __init__(
        self,
        *,
        device_name_provider: Callable[[], DeviceNameAdvertisement],
        bootstrap_handler: Callable[[ConnectionConfig], None],
    ) -> None:
        self._device_name_provider = device_name_provider
        self._bootstrap_handler = bootstrap_handler
        self._active_connection_config: ConnectionConfig | None = None
        self._lock = threading.RLock()

    def read_characteristic(self, name: str) -> dict[str, object]:
        if name == "DeviceName":
            return self._device_name_provider().as_dict()
        raise KeyError(name)

    def handle_bootstrap(self, connection_config: ConnectionConfig) -> None:
        self._bootstrap_handler(connection_config)
        with self._lock:
            self._active_connection_config = connection_config

    @property
    def active_connection_config(self) -> ConnectionConfig | None:
        with self._lock:
            return self._active_connection_config


@dataclass(frozen=True)
class BootstrapRequest:
    session_id: str
    mobile_port: int
    mobile_ip_list: tuple[str, ...]
    correlation_id: str
    payload_class: str
    target_intent: str

    def validate(self) -> None:
        if not self.session_id.strip():
            raise ValueError("session_id must not be empty.")
        if not self.correlation_id.strip():
            raise ValueError("correlation_id must not be empty.")
        if self.mobile_port <= 0 or self.mobile_port > 65535:
            raise ValueError("mobile_port must be between 1 and 65535.")
        if not self.mobile_ip_list:
            raise ValueError("mobile_ip_list must contain at least one IP address.")
        for ip_value in self.mobile_ip_list:
            ipaddress.ip_address(ip_value)
        if self.payload_class not in ("text", "image"):
            raise ValueError(f"invalid payload_class: {self.payload_class}")
        if self.target_intent not in ("clipboard_only", "clipboard_or_file"):
            raise ValueError(f"invalid target_intent: {self.target_intent}")

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> "BootstrapRequest":
        ip_list_raw = raw.get("mobile_ip_list")
        if not isinstance(ip_list_raw, (list, tuple)):
            raise ValueError("mobile_ip_list must be a list of IP addresses.")
        ip_list = tuple(str(item) for item in ip_list_raw)
        mobile_port_raw = raw.get("mobile_port")
        if not isinstance(mobile_port_raw, int):
            raise ValueError("mobile_port must be an integer.")
        req = cls(
            session_id=str(raw.get("session_id", "")).strip(),
            mobile_port=mobile_port_raw,
            mobile_ip_list=ip_list,
            correlation_id=str(raw.get("correlation_id", "")).strip(),
            payload_class=str(raw.get("payload_class", "")).strip(),
            target_intent=str(raw.get("target_intent", "")).strip(),
        )
        req.validate()
        return req


class InstantShareMDNSAdvertiser:
    """Keep a usable iOS-compatible advertisement alive across network changes."""

    def __init__(
        self,
        *,
        ble_service: InstantShareBleService,
        desktop_name: str = "",
        port: int,
        tls_port: int,
        protocol_version: str = "1",
        address_provider: Callable[[], list[str]] = _local_ip_addresses,
        poll_interval_seconds: float = 3.0,
        refresh_interval_seconds: float = 60.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if poll_interval_seconds <= 0 or refresh_interval_seconds <= 0:
            raise ValueError("mDNS polling and refresh intervals must be positive.")
        self._ble_service = ble_service
        self._desktop_name = desktop_name or "AuSearch Desktop"
        self._port = port
        self._tls_port = tls_port
        self._protocol_version = protocol_version
        self._address_provider = address_provider
        self._poll_interval_seconds = poll_interval_seconds
        self._refresh_interval_seconds = refresh_interval_seconds
        self._clock = clock
        self._zeroconf: Zeroconf | None = None
        self._service_info: ServiceInfo | None = None
        self._thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        self._ready_event = threading.Event()
        self._refresh_event = threading.Event()
        self._lock = threading.RLock()
        self._lifecycle_lock = threading.Lock()
        self._last_error: BaseException | None = None

    @property
    def is_advertising(self) -> bool:
        with self._lock:
            return self._service_info is not None and not self._stop_event.is_set()

    @property
    def is_running(self) -> bool:
        with self._lock:
            thread = self._thread
        return thread is not None and thread.is_alive()

    @property
    def last_error(self) -> BaseException | None:
        with self._lock:
            return self._last_error

    def start(self, *, timeout_seconds: float = 10.0) -> bool:
        """Start recovery and wait for its first attempt; offline recovery continues."""
        with self._lifecycle_lock:
            with self._lock:
                if self._thread is not None and self._thread.is_alive():
                    if self._stop_event.is_set():
                        return False
                else:
                    self._ready_event = threading.Event()
                    self._stop_event = threading.Event()
                    self._refresh_event = threading.Event()
                    self._last_error = None
                    self._thread = threading.Thread(
                        target=self._run_loop,
                        name="instant_share_mdns_advertiser",
                        daemon=True,
                    )
                    self._thread.start()
                ready_event = self._ready_event
        ready_event.wait(timeout=timeout_seconds)
        return self.is_advertising

    def request_refresh(self) -> None:
        """Wake the owner thread, coalescing network notifications during recovery."""
        with self._lock:
            self._refresh_event.set()

    def stop(self, *, timeout_seconds: float = 5.0) -> None:
        """Stop recovery without letting a new worker race with pending cleanup."""
        with self._lifecycle_lock:
            with self._lock:
                thread = self._thread
                self._stop_event.set()
                self._refresh_event.set()
            if thread is not None:
                thread.join(timeout=timeout_seconds)
                if thread.is_alive():
                    _logger.warning(
                        "[InstantShareMDNSAdvertiser] shutdown pending; worker still owns cleanup"
                    )

    def _close_advertisement(self) -> bool:
        with self._lock:
            zeroconf = self._zeroconf
            self._service_info = None
        if zeroconf is not None:
            try:
                zeroconf.close()
            except Exception as exc:
                with self._lock:
                    self._last_error = exc
                _logger.exception(
                    "[InstantShareMDNSAdvertiser] failed to close previous advertisement"
                )
                return False
            with self._lock:
                self._zeroconf = None
        return True

    def _build_txt_properties(self) -> dict[str, str]:
        props: dict[str, str] = {
            "ver": self._protocol_version,
            "tls_port": str(self._tls_port),
        }
        try:
            name_adv = self._ble_service.read_characteristic("DeviceName")
            props["device_name"] = str(name_adv.get("device_name", self._desktop_name))
        except Exception:
            props["device_name"] = self._desktop_name
        return props

    def _sanitize_service_name(self) -> str:
        name = self._desktop_name.strip()
        safe = "".join(c if c.isalnum() or c in "-_ " else "_" for c in name)
        return safe.rstrip("_").rstrip() or "AuSearchDesktop"

    def _register(self, addresses: tuple[str, ...]) -> None:
        zeroconf = Zeroconf(interfaces=list(addresses), ip_version=IPVersion.V4Only)
        with self._lock:
            self._zeroconf = zeroconf
        properties = self._build_txt_properties()
        properties["ip"] = ",".join(addresses)
        properties["port"] = str(self._port)
        service_info = ServiceInfo(
            type_=INSTANT_SHARE_MDNS_SERVICE_TYPE,
            name=f"{self._sanitize_service_name()}.{INSTANT_SHARE_MDNS_SERVICE_TYPE}",
            addresses=[socket.inet_aton(address) for address in addresses],
            port=self._port,
            properties=properties,
        )
        zeroconf.register_service(service_info, ttl=120, allow_name_change=True)
        with self._lock:
            self._service_info = service_info
            self._last_error = None
        _logger.info(
            "[InstantShareMDNSAdvertiser] service registered name=%s ip=%s port=%d tls_port=%d",
            service_info.name, properties["ip"], self._port, self._tls_port,
        )

    def _run_loop(self) -> None:
        advertised_addresses: tuple[str, ...] = ()
        last_refresh = 0.0
        try:
            while not self._stop_event.is_set():
                with self._lock:
                    refresh_requested = self._refresh_event.is_set()
                    self._refresh_event.clear()
                try:
                    addresses = tuple(sorted(set(self._address_provider())))
                    if not addresses:
                        if advertised_addresses:
                            _logger.info("[InstantShareMDNSAdvertiser] offline; withdrawing advertisement")
                        self._close_advertisement()
                        advertised_addresses = ()
                    elif (
                        refresh_requested
                        or addresses != advertised_addresses
                        or not self.is_advertising
                        or self._clock() - last_refresh >= self._refresh_interval_seconds
                    ):
                        if self._close_advertisement() and not self._stop_event.is_set():
                            self._register(addresses)
                            advertised_addresses = addresses
                            last_refresh = self._clock()
                except Exception as exc:
                    with self._lock:
                        self._last_error = exc
                    self._close_advertisement()
                    _logger.exception("[InstantShareMDNSAdvertiser] advertisement failed; will retry")
                finally:
                    self._ready_event.set()
                if self._stop_event.is_set():
                    break
                self._refresh_event.wait(self._poll_interval_seconds)
        finally:
            self._close_advertisement()
            self._ready_event.set()
            _logger.info("[InstantShareMDNSAdvertiser] _run_loop exited")


class InstantShareBleDaemon:
    def __init__(
        self,
        *,
        ble_service: InstantShareBleService,
        is_enabled: Callable[[], bool],
        heartbeat: Callable[[], None] | None = None,
        poll_interval_seconds: float = 0.1,
        mdns_advertiser: InstantShareMDNSAdvertiser | None = None,
    ) -> None:
        self._ble_service = ble_service
        self._is_enabled = is_enabled
        self._heartbeat = heartbeat
        self._poll_interval_seconds = poll_interval_seconds
        self._mdns_advertiser = mdns_advertiser
        self._thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        self._lock = threading.RLock()

    @property
    def ble_service(self) -> InstantShareBleService:
        return self._ble_service

    @property
    def mdns_advertiser(self) -> InstantShareMDNSAdvertiser | None:
        return self._mdns_advertiser

    @property
    def is_running(self) -> bool:
        with self._lock:
            return self._thread is not None and self._thread.is_alive()

    def start(self) -> bool:
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return True
            if not self._is_enabled():
                return False
            self._stop_event = threading.Event()
            self._thread = threading.Thread(
                target=self._run_loop,
                name="instant_share_mdns_daemon",
                daemon=True,
            )
            thread = self._thread
            if self._mdns_advertiser is not None:
                self._mdns_advertiser.start(timeout_seconds=0)
            thread.start()
        return True

    def stop(self) -> None:
        with self._lock:
            thread = self._thread
            self._thread = None
            self._stop_event.set()
            mdns_advertiser = self._mdns_advertiser
        if mdns_advertiser is not None:
            mdns_advertiser.stop()
        if thread is not None:
            thread.join(timeout=max(self._poll_interval_seconds, 0.1) * 5)

    def _run_loop(self) -> None:
        while not self._stop_event.is_set():
            if self._heartbeat is not None:
                self._heartbeat()
            if self._stop_event.wait(self._poll_interval_seconds):
                break
