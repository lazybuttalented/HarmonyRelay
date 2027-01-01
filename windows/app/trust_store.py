# -*- coding: utf-8 -*-
"""
Persistent Device Trust Store for HarmonyRelay Windows server.
Tracks paired/seen HarmonyOS and LAN devices by device_id, records encryption status & last IP,
and allows instant revocation from Windows UI (revoked devices receive HTTP 403 even with a valid token).
"""

from __future__ import annotations

import json
import os
import threading
import time
from dataclasses import asdict, dataclass
from typing import List, Optional

from .config import DATA_DIR

TRUST_DB_PATH = DATA_DIR / "trusted_devices.json"
TOUCH_SAVE_INTERVAL_SECONDS = 60.0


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
        self._last_save_mono: Optional[float] = None
        self._dirty: bool = False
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
        TRUST_DB_PATH.parent.mkdir(parents=True, exist_ok=True)
        ordered = sorted(self._devices.values(), key=lambda d: -d.last_seen)
        payload = json.dumps([asdict(d) for d in ordered], ensure_ascii=False, indent=2)
        tmp_path = TRUST_DB_PATH.with_name(
            f".{TRUST_DB_PATH.name}.{os.getpid()}.{threading.get_ident()}.tmp"
        )
        try:
            tmp_path.write_text(payload, encoding="utf-8")
            os.replace(tmp_path, TRUST_DB_PATH)
        except Exception:
            tmp_path.unlink(missing_ok=True)
            raise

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
        raw_name = (device_name or "").strip()
        cname = raw_name[:48] or "局域网设备"
        with self._lock:
            now = time.time()
            mono = time.monotonic()
            existing = self._devices.get(cid)
            if existing:
                new_name = cname if raw_name else existing.device_name
                new_ip = client_ip or existing.last_ip
                new_encrypted = encrypted or existing.encrypted
                meta_changed = (
                    new_name != existing.device_name
                    or new_ip != existing.last_ip
                    or new_encrypted != existing.encrypted
                )
                existing.device_name = new_name
                existing.last_ip = new_ip
                existing.last_seen = now
                existing.encrypted = new_encrypted
                self._dirty = True
                should_save = (
                    meta_changed
                    or self._last_save_mono is None
                    or (mono - self._last_save_mono >= TOUCH_SAVE_INTERVAL_SECONDS)
                )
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
                self._dirty = True
                should_save = True
            if should_save:
                self._save_locked()
                self._last_save_mono = mono
                self._dirty = False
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
            self._last_save_mono = time.monotonic()
            self._dirty = False
            return True

    def remove_device(self, device_id: str) -> bool:
        with self._lock:
            if device_id in self._devices:
                del self._devices[device_id]
                self._save_locked()
                self._last_save_mono = time.monotonic()
                self._dirty = False
                return True
            return False

    def flush(self) -> None:
        """Persist any pending throttled last_seen updates before shutdown."""
        with self._lock:
            if not self._dirty:
                return
            self._save_locked()
            self._last_save_mono = time.monotonic()
            self._dirty = False
