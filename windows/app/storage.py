# -*- coding: utf-8 -*-
"""Local persistent storage for OTP history and SuperHub relay items."""

from __future__ import annotations

import json
import threading
import time
import uuid
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import List, Optional

from .config import AppConfig, DATA_DIR, FILES_DIR

HUB_DB_PATH = DATA_DIR / "hub_items.json"
OTP_DB_PATH = DATA_DIR / "otp_history.json"


@dataclass
class OtpRecord:
    id: str
    code: str
    sender: str
    raw_text: str
    source: str  # "hdc_wifi" | "lan_push" | "manual_pull"
    created_at: float


@dataclass
class HubItem:
    id: str
    kind: str  # "text" | "image" | "file"
    title: str
    text: str
    file_name: str
    file_path: str
    mime_type: str
    size_bytes: int
    direction: str  # "phone_to_pc" | "pc_to_phone"
    created_at: float


class RelayStore:
    def __init__(self, config: Optional[AppConfig] = None) -> None:
        self._lock = threading.Lock()
        self._config = config
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        FILES_DIR.mkdir(parents=True, exist_ok=True)
        self._otps: List[OtpRecord] = self._load_list(OTP_DB_PATH, OtpRecord)
        self._hub: List[HubItem] = self._load_list(HUB_DB_PATH, HubItem)

    def _target_files_dir(self) -> Path:
        if self._config is not None:
            return self._config.get_download_dir()
        FILES_DIR.mkdir(parents=True, exist_ok=True)
        return FILES_DIR

    @staticmethod
    def _unique_dest_path(directory: Path, file_name: str) -> Path:
        safe_name = Path(file_name or "file.bin").name
        dest = directory / safe_name
        if not dest.exists():
            return dest
        stem = dest.stem
        suffix = dest.suffix
        idx = 2
        while True:
            cand = directory / f"{stem}_{idx}{suffix}"
            if not cand.exists():
                return cand
            idx += 1

    @staticmethod
    def _load_list(path: Path, cls):
        if not path.is_file():
            return []
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            return [cls(**item) for item in raw]
        except Exception:
            return []

    @staticmethod
    def _save_list(path: Path, items: list) -> None:
        path.write_text(
            json.dumps([asdict(x) for x in items], ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def add_otp(self, code: str, sender: str, raw_text: str, source: str) -> OtpRecord:
        with self._lock:
            rec = OtpRecord(
                id=uuid.uuid4().hex[:10],
                code=code,
                sender=sender or "短信验证码",
                raw_text=raw_text,
                source=source,
                created_at=time.time(),
            )
            self._otps.insert(0, rec)
            self._otps = self._otps[:100]
            self._save_list(OTP_DB_PATH, self._otps)
            return rec

    def list_otps(self, limit: int = 50) -> List[OtpRecord]:
        with self._lock:
            return list(self._otps[:limit])

    def add_hub_text(self, text: str, title: str = "", direction: str = "phone_to_pc") -> HubItem:
        with self._lock:
            clean = text.strip()
            item = HubItem(
                id=uuid.uuid4().hex[:10],
                kind="text",
                title=title or (clean[:28] + ("..." if len(clean) > 28 else "")),
                text=clean,
                file_name="",
                file_path="",
                mime_type="text/plain",
                size_bytes=len(clean.encode("utf-8")),
                direction=direction,
                created_at=time.time(),
            )
            self._hub.insert(0, item)
            self._hub = self._hub[:200]
            self._save_list(HUB_DB_PATH, self._hub)
            return item

    def add_hub_file(
        self,
        file_name: str,
        content: bytes,
        mime_type: str = "application/octet-stream",
        direction: str = "phone_to_pc",
    ) -> HubItem:
        with self._lock:
            item_id = uuid.uuid4().hex[:10]
            safe_name = Path(file_name or "file.bin").name
            dest_dir = self._target_files_dir()
            dest = self._unique_dest_path(dest_dir, safe_name)
            dest.write_bytes(content)
            is_image = mime_type.startswith("image/") or safe_name.lower().endswith(
                (".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp")
            )
            item = HubItem(
                id=item_id,
                kind="image" if is_image else "file",
                title=safe_name,
                text="",
                file_name=safe_name,
                file_path=str(dest),
                mime_type=mime_type,
                size_bytes=len(content),
                direction=direction,
                created_at=time.time(),
            )
            self._hub.insert(0, item)
            self._hub = self._hub[:200]
            self._save_list(HUB_DB_PATH, self._hub)
            return item

    def list_hub(self, limit: int = 100) -> List[HubItem]:
        with self._lock:
            return list(self._hub[:limit])

    def get_hub_item(self, item_id: str) -> Optional[HubItem]:
        with self._lock:
            for item in self._hub:
                if item.id == item_id:
                    return item
            return None

    def delete_hub_item(self, item_id: str) -> bool:
        with self._lock:
            for idx, item in enumerate(self._hub):
                if item.id == item_id:
                    if item.file_path:
                        try:
                            p = Path(item.file_path).resolve()
                            if FILES_DIR.resolve() in p.parents:
                                p.unlink(missing_ok=True)
                        except OSError:
                            pass
                    self._hub.pop(idx)
                    self._save_list(HUB_DB_PATH, self._hub)
                    return True
            return False

    def clear_hub(self) -> None:
        with self._lock:
            for item in self._hub:
                if item.file_path:
                    try:
                        p = Path(item.file_path).resolve()
                        if FILES_DIR.resolve() in p.parents:
                            p.unlink(missing_ok=True)
                    except OSError:
                        pass
            self._hub.clear()
            self._save_list(HUB_DB_PATH, self._hub)
