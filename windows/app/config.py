# -*- coding: utf-8 -*-
"""Persistent configuration for HarmonyRelay Windows client."""

from __future__ import annotations

import json
import os
import secrets
import shutil
import sys
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Optional

from .crypto import generate_e2ee_key
from .network import get_best_lan_ip

APP_DIR = Path(os.getenv("APPDATA", str(Path.home()))) / "HarmonyRelay"
CONFIG_PATH = APP_DIR / "config.json"
DATA_DIR = APP_DIR / "data"
FILES_DIR = DATA_DIR / "files"


def detect_default_hdc() -> str:
    """Locate hdc.exe from app directory, PATH, or standard DevEco Studio SDK paths."""
    candidates: list[Path] = []
    if getattr(sys, "frozen", False):
        candidates.append(Path(sys.executable).resolve().parent / "hdc.exe")
        candidates.append(Path(sys.executable).resolve().parent / "hdc" / "hdc.exe")

    which_hdc = shutil.which("hdc")
    if which_hdc:
        return which_hdc

    sdk_home = os.getenv("DEVECO_SDK_HOME", "").strip()
    if sdk_home:
        candidates.append(Path(sdk_home) / "default" / "openharmony" / "toolchains" / "hdc.exe")

    candidates.append(
        Path(r"C:\Program Files\Huawei\DevEco Studio\sdk\default\openharmony\toolchains\hdc.exe")
    )
    for path in candidates:
        if path.is_file():
            return str(path)
    return "hdc"


def get_local_lan_ip(preferred_ip: Optional[str] = None) -> str:
    """Detect the computer's best physical LAN IPv4 address (filtering VPN/TUN/virtual adapters)."""
    return get_best_lan_ip(preferred_ip)


@dataclass
class AppConfig:
    port: int = 19876
    token: str = field(default_factory=lambda: secrets.token_hex(4).upper())
    e2ee_key: str = field(default_factory=generate_e2ee_key)
    device_id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    preferred_ip: str = ""
    require_encryption: bool = False
    enabled: bool = True
    hdc_watcher_enabled: bool = True
    hdc_path: str = field(default_factory=detect_default_hdc)
    wifi_target: str = ""
    auto_copy_otp: bool = False
    popup_duration_sec: int = 25
    autostart: bool = False
    lan_only: bool = True
    theme: str = "light"
    download_dir: str = field(default_factory=lambda: str(FILES_DIR))

    def get_download_dir(self) -> Path:
        raw = (self.download_dir or "").strip()
        target = Path(raw) if raw else FILES_DIR
        try:
            target.mkdir(parents=True, exist_ok=True)
            return target
        except OSError:
            FILES_DIR.mkdir(parents=True, exist_ok=True)
            return FILES_DIR

    def save(self) -> None:
        APP_DIR.mkdir(parents=True, exist_ok=True)
        CONFIG_PATH.write_text(
            json.dumps(asdict(self), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    @classmethod
    def load(cls) -> "AppConfig":
        APP_DIR.mkdir(parents=True, exist_ok=True)
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        FILES_DIR.mkdir(parents=True, exist_ok=True)
        if CONFIG_PATH.is_file():
            try:
                raw = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
                valid_keys = {f.name for f in cls.__dataclass_fields__.values()}
                filtered = {k: v for k, v in raw.items() if k in valid_keys}
                cfg = cls(**filtered)
                changed = False
                # Detect schema migration: if older config.json lacked token/e2ee_key/device_id,
                # dataclass default_factory already populated them in memory — force save to persist!
                for key_name in ("token", "e2ee_key", "device_id"):
                    if not str(raw.get(key_name) or "").strip():
                        changed = True
                # Never allow an empty/whitespace token/key/device_id
                if not (cfg.token or "").strip():
                    cfg.token = secrets.token_hex(4).upper()
                    changed = True
                if not (cfg.e2ee_key or "").strip():
                    cfg.e2ee_key = generate_e2ee_key()
                    changed = True
                if not (cfg.device_id or "").strip():
                    cfg.device_id = uuid.uuid4().hex[:12]
                    changed = True
                # Auto-fill detected hdc if previously unset
                if not cfg.hdc_path or cfg.hdc_path == "hdc":
                    detected = detect_default_hdc()
                    if detected != "hdc":
                        cfg.hdc_path = detected
                        changed = True
                if changed:
                    cfg.save()
                return cfg
            except Exception:
                pass
        cfg = cls()
        cfg.save()
        return cfg
