# -*- coding: utf-8 -*-
"""Local persistent storage for OTP history and SuperHub relay items."""

from __future__ import annotations

import json
import mimetypes
import shutil
import threading
import time
import uuid
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import List, Optional

from .config import AppConfig, DATA_DIR, FILES_DIR

HUB_DB_PATH = DATA_DIR / "hub_items.json"
OTP_DB_PATH = DATA_DIR / "otp_history.json"

MAX_OTP_ITEMS = 100
MAX_HUB_ITEMS = 200
MAX_HUB_FILE_BYTES = 100 * 1024 * 1024  # 100 MB consistent limit across Windows & HarmonyOS
STREAM_CHUNK_BYTES = 1024 * 1024  # 1 MB chunks


class FileTooLargeError(ValueError):
    """Raised when an incoming or staged file exceeds MAX_HUB_FILE_BYTES."""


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
    managed_cache: bool = False


class RelayStore:
    def __init__(self, config: Optional[AppConfig] = None) -> None:
        self._lock = threading.Lock()
        self._config = config
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        FILES_DIR.mkdir(parents=True, exist_ok=True)
        self._otps: List[OtpRecord] = self._load_list(OTP_DB_PATH, OtpRecord)
        self._hub: List[HubItem] = self._load_list(HUB_DB_PATH, HubItem)
        for item in self._hub:
            if item.file_path and not item.managed_cache:
                item.managed_cache = self.is_managed_cache_path(item.file_path)

    @staticmethod
    def is_managed_cache_path(file_path: str) -> bool:
        """True only if file_path resides strictly inside HarmonyRelay's managed FILES_DIR cache."""
        if not file_path:
            return False
        try:
            p = Path(file_path).resolve()
            return FILES_DIR.resolve() in p.parents
        except OSError:
            return False

    @classmethod
    def _unlink_if_managed(cls, file_path: str) -> bool:
        """Delete file only when it lives inside managed FILES_DIR cache; never delete user download files."""
        if not cls.is_managed_cache_path(file_path):
            return False
        try:
            Path(file_path).unlink(missing_ok=True)
            return True
        except OSError:
            return False

    def _target_files_dir(self, direction: str = "phone_to_pc") -> Path:
        # PC -> Phone staged files always live in managed FILES_DIR cache;
        # Phone -> PC received files go to user's configured download directory (defaulting to FILES_DIR).
        if direction == "pc_to_phone" or self._config is None:
            FILES_DIR.mkdir(parents=True, exist_ok=True)
            return FILES_DIR
        return self._config.get_download_dir()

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
            valid_keys = {f.name for f in cls.__dataclass_fields__.values()}
            return [cls(**{k: v for k, v in item.items() if k in valid_keys}) for item in raw]
        except Exception:
            return []

    @staticmethod
    def _save_list(path: Path, items: list) -> None:
        path.write_text(
            json.dumps([asdict(x) for x in items], ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def _trim_hub_locked(self) -> None:
        """Trim history to MAX_HUB_ITEMS and remove any managed cache files evicted by the cap."""
        if len(self._hub) <= MAX_HUB_ITEMS:
            return
        evicted = self._hub[MAX_HUB_ITEMS:]
        self._hub = self._hub[:MAX_HUB_ITEMS]
        for old in evicted:
            if old.file_path:
                self._unlink_if_managed(old.file_path)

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
            self._otps = self._otps[:MAX_OTP_ITEMS]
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
                managed_cache=False,
            )
            self._hub.insert(0, item)
            self._trim_hub_locked()
            self._save_list(HUB_DB_PATH, self._hub)
            return item

    def prepare_stream_upload(self, file_name: str, direction: str = "phone_to_pc") -> tuple[Path, str]:
        """Allocate a temporary .part path inside the target directory for chunked streaming writes."""
        safe_name = Path(file_name or "file.bin").name
        dest_dir = self._target_files_dir(direction)
        dest_dir.mkdir(parents=True, exist_ok=True)
        part_path = dest_dir / f".hr_upload_{uuid.uuid4().hex[:12]}.part"
        return part_path, safe_name

    def commit_stream_upload(
        self,
        part_path: Path,
        safe_name: str,
        size_bytes: int,
        mime_type: str = "application/octet-stream",
        direction: str = "phone_to_pc",
    ) -> HubItem:
        """Atomically move a completed .part file to its final unique filename and record HubItem."""
        with self._lock:
            dest_dir = part_path.parent
            dest = self._unique_dest_path(dest_dir, safe_name)
            part_path.replace(dest)
            guessed, _ = mimetypes.guess_type(safe_name)
            final_mime = (
                mime_type
                if (mime_type and mime_type != "application/octet-stream")
                else (guessed or "application/octet-stream")
            )
            is_image = final_mime.startswith("image/") or safe_name.lower().endswith(
                (".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp")
            )
            item = HubItem(
                id=uuid.uuid4().hex[:10],
                kind="image" if is_image else "file",
                title=safe_name,
                text="",
                file_name=safe_name,
                file_path=str(dest),
                mime_type=final_mime,
                size_bytes=size_bytes,
                direction=direction,
                created_at=time.time(),
                managed_cache=self.is_managed_cache_path(str(dest)),
            )
            self._hub.insert(0, item)
            self._trim_hub_locked()
            self._save_list(HUB_DB_PATH, self._hub)
            return item

    def add_hub_file_from_path(
        self,
        src_path: Path,
        mime_type: str = "application/octet-stream",
        direction: str = "pc_to_phone",
    ) -> HubItem:
        """Copy an existing local file in chunks (never reading whole file into RAM) with size validation."""
        fp = Path(src_path)
        if not fp.is_file():
            raise FileNotFoundError(f"File not found: {fp}")
        size_bytes = fp.stat().st_size
        if size_bytes <= 0:
            raise ValueError("Empty file.")
        if size_bytes > MAX_HUB_FILE_BYTES:
            limit_mb = MAX_HUB_FILE_BYTES // (1024 * 1024)
            raise FileTooLargeError(f"文件 {fp.name} 超过大小上限 ({limit_mb} MB)")

        part_path, safe_name = self.prepare_stream_upload(fp.name, direction=direction)
        copied = 0
        try:
            with fp.open("rb") as src, part_path.open("wb") as dst:
                while True:
                    chunk = src.read(STREAM_CHUNK_BYTES)
                    if not chunk:
                        break
                    copied += len(chunk)
                    if copied > MAX_HUB_FILE_BYTES:
                        limit_mb = MAX_HUB_FILE_BYTES // (1024 * 1024)
                        raise FileTooLargeError(f"文件 {fp.name} 超过大小上限 ({limit_mb} MB)")
                    dst.write(chunk)
            return self.commit_stream_upload(
                part_path=part_path,
                safe_name=safe_name,
                size_bytes=copied,
                mime_type=mime_type,
                direction=direction,
            )
        except Exception:
            part_path.unlink(missing_ok=True)
            raise

    def add_hub_file(
        self,
        file_name: str,
        content: bytes,
        mime_type: str = "application/octet-stream",
        direction: str = "phone_to_pc",
    ) -> HubItem:
        if len(content) > MAX_HUB_FILE_BYTES:
            limit_mb = MAX_HUB_FILE_BYTES // (1024 * 1024)
            raise FileTooLargeError(f"文件超过大小上限 ({limit_mb} MB)")
        part_path, safe_name = self.prepare_stream_upload(file_name, direction=direction)
        try:
            part_path.write_bytes(content)
            return self.commit_stream_upload(
                part_path=part_path,
                safe_name=safe_name,
                size_bytes=len(content),
                mime_type=mime_type,
                direction=direction,
            )
        except Exception:
            part_path.unlink(missing_ok=True)
            raise

    def list_hub(self, limit: int = 100) -> List[HubItem]:
        with self._lock:
            return list(self._hub[:limit])

    def get_hub_item(self, item_id: str) -> Optional[HubItem]:
        with self._lock:
            for item in self._hub:
                if item.id == item_id:
                    return item
            return None

    def delete_hub_item_ex(self, item_id: str) -> tuple[bool, bool]:
        """
        Remove a hub record. Managed cache files inside FILES_DIR are deleted;
        files inside a user-selected custom download directory are preserved.
        Returns (deleted, preserved_user_file).
        """
        with self._lock:
            for idx, item in enumerate(self._hub):
                if item.id == item_id:
                    preserved_user_file = False
                    if item.file_path:
                        if not self._unlink_if_managed(item.file_path):
                            preserved_user_file = Path(item.file_path).is_file()
                    self._hub.pop(idx)
                    self._save_list(HUB_DB_PATH, self._hub)
                    return True, preserved_user_file
            return False, False

    def delete_hub_item(self, item_id: str) -> bool:
        deleted, _ = self.delete_hub_item_ex(item_id)
        return deleted

    def clear_hub(self) -> int:
        """
        Clear hub records and delete managed cache files inside FILES_DIR.
        Preserves user files in custom download directories and returns how many were kept.
        """
        with self._lock:
            preserved_count = 0
            for item in self._hub:
                if item.file_path:
                    if not self._unlink_if_managed(item.file_path):
                        if Path(item.file_path).is_file():
                            preserved_count += 1
            self._hub.clear()
            self._save_list(HUB_DB_PATH, self._hub)
            return preserved_count
