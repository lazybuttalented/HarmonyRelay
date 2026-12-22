# -*- coding: utf-8 -*-
"""
Lightweight Home-LAN UDP Auto-Discovery responder (port 19877).
Allows HarmonyOS phones to seamlessly rediscover the paired Windows PC if DHCP assigns a new LAN IP,
without ever broadcasting plaintext tokens or encryption keys (uses one-way SHA-256 token fingerprint).
"""

from __future__ import annotations

import hashlib
import ipaddress
import json
import socket
import threading
from typing import Callable, Optional

from .config import AppConfig, get_local_lan_ip

DISCOVERY_PORT = 19877
DISCOVERY_PROBE_TYPE = "harmonyrelay_discover"
DISCOVERY_ANNOUNCE_TYPE = "harmonyrelay_announce"


def compute_token_fingerprint(token: str) -> str:
    """Compute a one-way 16-hex SHA-256 fingerprint of the relay token for safe LAN discovery matching."""
    clean = (token or "").strip()
    if not clean:
        return ""
    return hashlib.sha256(f"hr-fp:{clean}".encode("utf-8")).hexdigest()[:16]


def _is_private_peer(ip_str: str) -> bool:
    if not ip_str:
        return False
    if ip_str in ("127.0.0.1", "::1", "localhost"):
        return True
    try:
        ip = ipaddress.ip_address(ip_str.split("%")[0])
        return ip.is_private or ip.is_loopback or ip.is_link_local
    except ValueError:
        return False


class LanDiscoveryResponder:
    """Responds to LAN UDP discovery probes so paired phones auto-reconnect across DHCP IP changes."""

    def __init__(
        self,
        config: AppConfig,
        on_log: Optional[Callable[[str], None]] = None,
        listen_port: int = DISCOVERY_PORT,
    ) -> None:
        self.config = config
        self.on_log = on_log or (lambda _m: None)
        self.listen_port = listen_port
        self._stop_event = threading.Event()
        self._sock: Optional[socket.socket] = None
        self._thread: Optional[threading.Thread] = None

    def _build_announce_payload(self) -> bytes:
        lan_ip = get_local_lan_ip(self.config.preferred_ip)
        payload = {
            "type": DISCOVERY_ANNOUNCE_TYPE,
            "v": 1,
            "service": "HarmonyRelay",
            "device_id": self.config.device_id,
            "device_name": socket.gethostname(),
            "ip": lan_ip,
            "port": self.config.port,
            "token_fp": compute_token_fingerprint(self.config.token),
            "crypto_v": 1,
        }
        return json.dumps(payload, ensure_ascii=False).encode("utf-8")

    def _serve_loop(self) -> None:
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            except OSError:
                pass
            sock.bind(("0.0.0.0", self.listen_port))
            sock.settimeout(0.8)
            self._sock = sock
        except OSError as e:
            self.on_log(f"局域网自动发现端口 {self.listen_port} 绑定失败: {e}")
            return

        while not self._stop_event.is_set():
            try:
                data, addr = sock.recvfrom(2048)
            except socket.timeout:
                continue
            except OSError:
                break

            peer_ip = addr[0]
            if self.config.lan_only and not _is_private_peer(peer_ip):
                continue

            try:
                msg = json.loads(data.decode("utf-8", errors="ignore"))
            except Exception:
                continue

            if not isinstance(msg, dict) or msg.get("type") != DISCOVERY_PROBE_TYPE:
                continue

            want_fp = str(msg.get("token_fp") or "").strip()
            my_fp = compute_token_fingerprint(self.config.token)
            if want_fp and my_fp and want_fp != my_fp:
                # Probe is looking for a different paired PC; stay silent
                continue

            try:
                sock.sendto(self._build_announce_payload(), addr)
            except OSError:
                pass

        try:
            sock.close()
        except OSError:
            pass
        self._sock = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._serve_loop, daemon=True, name="HarmonyRelay-Discovery")
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._sock:
            try:
                self._sock.close()
            except OSError:
                pass
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.5)
        self._thread = None
