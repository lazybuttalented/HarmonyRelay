# -*- coding: utf-8 -*-
"""
Persistent Device Trust Store for HarmonyRelay Windows server.
Tracks paired/seen HarmonyOS and LAN devices by device_id, records encryption status & last IP,
and allows instant revocation from Windows UI (revoked devices receive HTTP 403 even with a valid token).
"""

from __future__ import annotations

import json
import threading
import time
from dataclasses import asdict, dataclass
from typing import List, Optional

from .config import DATA_DIR

TRUST_DB_PATH = DATA_DIR / "trusted_devices.json"


@dataclass
class TrustedDevice:
    device_id: str
    device_name: str
    last_ip: str
    first_seen: float
    last_seen: float
    encrypted: bool = False
    revoked: bool = False


class DeviceTrustStore:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        self._devices: dict[str, TrustedDevice] = {}
        self._load()

    def _load(self) -> None:
        if not TRUST_DB_PATH.is_file():
            return
        try:
            raw = json.loads(TRUST_DB_PATH.read_text(encoding="utf-8"))
            valid = {f.name for f in TrustedDevice.__dataclass_fields__.values()}
            for row in raw:
                dev = TrustedDevice(**{k: v for k, v in row.items() if k in valid})
                if dev.device_id:
                    self._devices[dev.device_id] = dev
        except Exception:
            self._devices = {}

    def _save_locked(self) -> None:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        ordered = sorted(self._devices.values(), key=lambda d: -d.last_seen)
        TRUST_DB_PATH.write_text(
            json.dumps([asdict(d) for d in ordered], ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def is_revoked(self, device_id: Optional[str]) -> bool:
        cid = (device_id or "").strip()
        if not cid:
            return False
        with self._lock:
            dev = self._devices.get(cid)
            return bool(dev and dev.revoked)

    def touch_device(
        self,
        device_id: Optional[str],
        device_name: Optional[str],
        client_ip: str,
        encrypted: bool,
    ) -> Optional[TrustedDevice]:
        cid = (device_id or "").strip()[:64]
        if not cid:
            return None
        cname = (device_name or "").strip()[:48] or "局域网设备"
        now = time.time()
        with self._lock:
            existing = self._devices.get(cid)
            if existing:
                existing.device_name = cname if device_name else existing.device_name
                existing.last_ip = client_ip or existing.last_ip
                existing.last_seen = now
                existing.encrypted = encrypted or existing.encrypted
                dev = existing
            else:
                dev = TrustedDevice(
                    device_id=cid,
                    device_name=cname,
                    last_ip=client_ip,
                    first_seen=now,
                    last_seen=now,
                    encrypted=encrypted,
                    revoked=False,
                )
                self._devices[cid] = dev
            self._save_locked()
            return dev

    def list_devices(self) -> List[TrustedDevice]:
        with self._lock:
            return sorted(self._devices.values(), key=lambda d: -d.last_seen)

    def set_revoked(self, device_id: str, revoked: bool) -> bool:
        with self._lock:
            dev = self._devices.get(device_id)
            if not dev:
                return False
            dev.revoked = revoked
            self._save_locked()
            return True

    def remove_device(self, device_id: str) -> bool:
        with self._lock:
            if device_id in self._devices:
                del self._devices[device_id]
                self._save_locked()
                return True
            return False
