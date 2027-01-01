# -*- coding: utf-8 -*-
"""
Home LAN HTTP server for receiving OTP codes and SuperHub items (text, images, files)
from the HarmonyOS native app or built-in mobile web bridge.
Features:
- RFC1918 private LAN isolation + fail-closed constant-time X-Relay-Token authentication
- Short-lived, item-scoped HMAC download tickets (no long-lived token in attachment URLs)
- Application-layer AES-256-GCM encryption for JSON and chunk-framed streaming file transfers
- Persistent Device Trust Store with instant per-device revocation
- Companion UDP LAN auto-discovery responder (port 19877)
"""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import mimetypes
import secrets
import sys
import threading
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any, Callable, Optional

import uvicorn
from fastapi import FastAPI, File, Header, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, StreamingResponse
from pydantic import BaseModel

from .config import AppConfig, get_local_lan_ip
from .crypto import (
    ENC_ALG_VALUE,
    ENC_HEADER_NAME,
    KEY_MODE_HEADER,
    CryptoError,
    compute_key_fingerprint,
    decode_e2ee_key,
    decrypt_json,
    decrypt_upload_stream_to_file,
    derive_token_key,
    encrypt_file_chunks,
    encrypt_json,
)
from .discovery import DISCOVERY_PORT, LanDiscoveryResponder
from .otp_parser import extract_otp
from .storage import (
    MAX_HUB_FILE_BYTES,
    STREAM_CHUNK_BYTES,
    HubItem,
    OtpRecord,
    RelayStore,
)
from .trust_store import DeviceTrustStore


def _resolve_web_index() -> Path:
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        bundled = Path(meipass) / "app" / "web" / "index.html"
        if bundled.is_file():
            return bundled
    return Path(__file__).resolve().parent / "web" / "index.html"


WEB_INDEX_PATH = _resolve_web_index()
FILE_TICKET_TTL_SECONDS = 300  # Short-lived (5 min) item-scoped download ticket


class OtpPayload(BaseModel):
    text: str = ""
    code: str = ""
    sender: str = ""
    allow_bare_code: bool = True


class HubTextPayload(BaseModel):
    text: str
    title: str = ""


def _is_lan_ip(host: str) -> bool:
    if not host:
        return False
    if host in ("127.0.0.1", "::1", "localhost"):
        return True
    try:
        ip = ipaddress.ip_address(host.split("%")[0])
        return ip.is_private or ip.is_loopback or ip.is_link_local
    except ValueError:
        return False


class LanRelayServer:
    def __init__(
        self,
        config: AppConfig,
        store: RelayStore,
        on_otp: Callable[[OtpRecord], None],
        on_hub_updated: Callable[[Optional[HubItem]], None],
        on_log: Callable[[str], None],
        trust_store: Optional[DeviceTrustStore] = None,
        on_devices_changed: Optional[Callable[[], None]] = None,
        enable_discovery: bool = True,
    ) -> None:
        self.config = config
        self.store = store
        self.trust_store = trust_store or DeviceTrustStore()
        self.on_otp = on_otp
        self.on_hub_updated = on_hub_updated
        self.on_log = on_log
        self.on_devices_changed = on_devices_changed or (lambda: None)
        self._enable_discovery = enable_discovery
        self._discovery = LanDiscoveryResponder(config=config, on_log=on_log)

        self._boot_secret = secrets.token_bytes(32)
        self._server: Optional[uvicorn.Server] = None
        self._thread: Optional[threading.Thread] = None
        self.app = self._build_app()

    def _require_configured_token(self) -> str:
        expected = (self.config.token or "").strip()
        if not expected:
            raise HTTPException(
                status_code=503,
                detail="服务端未配置有效安全口令 (Token)，已拒绝受保护请求。",
            )
        return expected

    def _ticket_key(self) -> bytes:
        expected = self._require_configured_token()
        return hashlib.sha256(self._boot_secret + expected.encode("utf-8")).digest()

    def issue_file_ticket(self, item_id: str, ttl_sec: int = FILE_TICKET_TTL_SECONDS) -> str:
        """Issue a short-lived, item-scoped HMAC ticket so attachment URLs never carry the long-lived token."""
        exp = int(time.time()) + max(30, ttl_sec)
        sig = hmac.new(self._ticket_key(), f"{item_id}:{exp}".encode("utf-8"), hashlib.sha256).hexdigest()[:24]
        return f"{exp}.{sig}"

    def verify_file_ticket(self, item_id: str, ticket: str) -> bool:
        if not ticket or "." not in ticket:
            return False
        exp_str, sig = ticket.split(".", 1)
        try:
            exp = int(exp_str)
        except ValueError:
            return False
        if exp < int(time.time()):
            return False
        try:
            expected_sig = hmac.new(
                self._ticket_key(), f"{item_id}:{exp}".encode("utf-8"), hashlib.sha256
            ).hexdigest()[:24]
        except HTTPException:
            return False
        return hmac.compare_digest(sig, expected_sig)

    def _verify_lan_ip(self, request: Request) -> str:
        client_host = request.client.host if request.client else ""
        if self.config.lan_only and not _is_lan_ip(client_host):
            raise HTTPException(status_code=403, detail="Only home LAN connections are allowed.")
        return client_host

    def _check_encryption_context(
        self,
        request: Request,
        *,
        allow_plaintext_override: bool = False,
    ) -> tuple[bool, Optional[bytes]]:
        enc_hdr = (request.headers.get(ENC_HEADER_NAME) or "").strip().lower()
        is_encrypted = enc_hdr == ENC_ALG_VALUE
        if not is_encrypted:
            if self.config.require_encryption and not allow_plaintext_override:
                raise HTTPException(
                    status_code=426,
                    detail="电脑端已开启强制加密模式，请使用已配对的加密客户端。",
                )
            return False, None

        key_mode = (request.headers.get(KEY_MODE_HEADER) or "e2ee").strip().lower()
        try:
            if key_mode == "token":
                return True, derive_token_key(self.config.token)
            return True, decode_e2ee_key(self.config.e2ee_key)
        except CryptoError as e:
            raise HTTPException(status_code=503, detail=f"加密密钥配置异常: {e}") from e

    def _verify_access(
        self,
        request: Request,
        x_token: Optional[str],
        *,
        allow_plaintext_override: bool = False,
    ) -> tuple[bool, Optional[bytes]]:
        client_ip = self._verify_lan_ip(request)
        expected = self._require_configured_token()
        provided = (x_token or "").strip()
        if not provided or not hmac.compare_digest(provided, expected):
            raise HTTPException(status_code=401, detail="Invalid relay token.")

        device_id = (request.headers.get("X-Relay-Device-Id") or "").strip()
        device_name = (request.headers.get("X-Relay-Device-Name") or "").strip()
        if device_id and self.trust_store.is_revoked(device_id):
            raise HTTPException(status_code=403, detail="该设备已被电脑端撤销信任，请在电脑端恢复或重新配对。")

        is_encrypted, key = self._check_encryption_context(
            request, allow_plaintext_override=allow_plaintext_override
        )
        if device_id:
            before_count = len(self.trust_store.list_devices())
            self.trust_store.touch_device(device_id, device_name, client_ip, encrypted=is_encrypted)
            if len(self.trust_store.list_devices()) != before_count:
                self.on_devices_changed()
        return is_encrypted, key

    def _verify_file_access(
        self,
        item_id: str,
        request: Request,
        x_token: Optional[str],
        ticket: Optional[str],
    ) -> tuple[bool, Optional[bytes]]:
        """Authenticate file download via X-Relay-Token header OR short-lived item-scoped ?ticket=..."""
        client_ip = self._verify_lan_ip(request)
        expected = self._require_configured_token()
        device_id = (request.headers.get("X-Relay-Device-Id") or "").strip()
        if device_id and self.trust_store.is_revoked(device_id):
            raise HTTPException(status_code=403, detail="该设备已被电脑端撤销信任。")

        header_tok = (x_token or "").strip()
        if header_tok and hmac.compare_digest(header_tok, expected):
            is_encrypted, key = self._check_encryption_context(request)
            if device_id:
                device_name = (request.headers.get("X-Relay-Device-Name") or "").strip()
                self.trust_store.touch_device(device_id, device_name, client_ip, encrypted=is_encrypted)
            return is_encrypted, key
        if ticket and self.verify_file_ticket(item_id, ticket.strip()):
            # Short-lived ticket URLs (e.g. Image() preview / web download) remain plaintext HTTP unless header requests enc
            return self._check_encryption_context(request, allow_plaintext_override=True)
        raise HTTPException(status_code=401, detail="Invalid relay token or expired download ticket.")

    async def _read_json_body(self, request: Request, is_encrypted: bool, key: Optional[bytes]) -> dict:
        try:
            raw = await request.json()
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"Invalid JSON payload: {e}") from e
        if not is_encrypted:
            if not isinstance(raw, dict):
                raise HTTPException(status_code=400, detail="JSON body must be an object.")
            return raw
        assert key is not None
        try:
            plain = decrypt_json(raw, key)
        except CryptoError as e:
            raise HTTPException(status_code=400, detail=f"加密载荷解密失败，请重新扫码配对: {e}") from e
        if not isinstance(plain, dict):
            raise HTTPException(status_code=400, detail="Decrypted payload must be an object.")
        return plain

    @staticmethod
    def _json_response(
        obj: Any,
        *,
        is_encrypted: bool = False,
        key: Optional[bytes] = None,
        status_code: int = 200,
    ) -> JSONResponse:
        if is_encrypted and key is not None:
            return JSONResponse(
                status_code=status_code,
                content=encrypt_json(obj, key),
                headers={ENC_HEADER_NAME: ENC_ALG_VALUE},
            )
        return JSONResponse(status_code=status_code, content=obj)

    @classmethod
    def _paused_response(cls, is_encrypted: bool = False, key: Optional[bytes] = None) -> JSONResponse:
        return cls._json_response(
            {
                "ok": False,
                "status": "paused",
                "paused": True,
                "ignored": True,
                "reason": "relay_paused",
                "detail": "电脑端已暂停接收",
            },
            is_encrypted=is_encrypted,
            key=key,
            status_code=503,
        )

    def _serialize_hub_item(self, item: HubItem) -> dict:
        data = asdict(item)
        if item.kind in ("image", "file") and item.file_path:
            data["download_ticket"] = self.issue_file_ticket(item.id)
        return data

    def _build_app(self) -> FastAPI:
        app = FastAPI(title="HarmonyRelay LAN Server", version="1.2.0")

        @app.get("/", response_class=HTMLResponse)
        async def web_home(request: Request):
            self._verify_lan_ip(request)
            if WEB_INDEX_PATH.is_file():
                return HTMLResponse(WEB_INDEX_PATH.read_text(encoding="utf-8"))
            return HTMLResponse("<h1>HarmonyRelay Running</h1>")

        @app.get("/api/ping")
        async def ping(request: Request):
            self._verify_lan_ip(request)
            return {
                "ok": True,
                "service": "HarmonyRelay",
                "enabled": self.config.enabled,
                "device_id": self.config.device_id,
                "lan_ip": get_local_lan_ip(self.config.preferred_ip),
                "port": self.config.port,
                "discovery_port": DISCOVERY_PORT,
                "crypto_v": 1,
                "e2ee_fp": compute_key_fingerprint(self.config.e2ee_key),
                "require_encryption": self.config.require_encryption,
                "max_file_bytes": MAX_HUB_FILE_BYTES,
            }

        @app.post("/api/otp")
        async def receive_otp(
            request: Request,
            x_relay_token: Optional[str] = Header(default=None),
        ):
            is_enc, key = self._verify_access(request, x_relay_token)
            if not self.config.enabled:
                return self._paused_response(is_enc, key)

            raw = await self._read_json_body(request, is_enc, key)
            payload = OtpPayload(**{k: v for k, v in raw.items() if k in OtpPayload.model_fields})

            if payload.code and payload.code.strip().isdigit() and 4 <= len(payload.code.strip()) <= 8:
                code = payload.code.strip()
                sender = payload.sender.strip() or "鸿蒙验证码"
                raw_text = payload.text.strip() or code
            else:
                parsed = extract_otp(payload.text, allow_bare_code=payload.allow_bare_code)
                if not parsed:
                    self.on_log("已过滤非验证码普通短信/文本（留在手机端）")
                    return self._json_response(
                        {
                            "ok": True,
                            "status": "ignored",
                            "ignored": True,
                            "reason": "not_otp",
                            "detail": "未识别到验证码，已留在手机",
                        },
                        is_encrypted=is_enc,
                        key=key,
                    )
                code = parsed.code
                sender = payload.sender.strip() or parsed.sender
                raw_text = parsed.raw_text

            rec = self.store.add_otp(code=code, sender=sender, raw_text=raw_text, source="lan_push")
            self.on_log(f"局域网收到验证码 [{rec.sender}]: {rec.code}" + (" (已加密)" if is_enc else ""))
            self.on_otp(rec)
            return self._json_response(
                {"ok": True, "status": "accepted", "ignored": False, "record": asdict(rec)},
                is_encrypted=is_enc,
                key=key,
            )

        @app.post("/api/hub/text")
        async def receive_hub_text(
            request: Request,
            x_relay_token: Optional[str] = Header(default=None),
        ):
            is_enc, key = self._verify_access(request, x_relay_token)
            if not self.config.enabled:
                return self._paused_response(is_enc, key)

            raw = await self._read_json_body(request, is_enc, key)
            payload = HubTextPayload(**{k: v for k, v in raw.items() if k in HubTextPayload.model_fields})
            text = payload.text.strip()
            if not text:
                raise HTTPException(status_code=400, detail="Text cannot be empty.")

            parsed_otp = extract_otp(text, allow_bare_code=True)
            item = self.store.add_hub_text(text=text, title=payload.title.strip(), direction="phone_to_pc")
            self.on_log(f"中转站收到文本: {item.title}" + (" (已加密)" if is_enc else ""))
            self.on_hub_updated(item)

            if parsed_otp:
                rec = self.store.add_otp(
                    code=parsed_otp.code,
                    sender=parsed_otp.sender,
                    raw_text=parsed_otp.raw_text,
                    source="lan_push",
                )
                self.on_otp(rec)

            return self._json_response(
                {
                    "ok": True,
                    "status": "accepted",
                    "ignored": False,
                    "item": self._serialize_hub_item(item),
                    "otp_detected": parsed_otp.code if parsed_otp else None,
                },
                is_encrypted=is_enc,
                key=key,
            )

        @app.post("/api/hub/file")
        async def receive_hub_file(
            request: Request,
            file: UploadFile = File(...),
            x_relay_token: Optional[str] = Header(default=None),
            content_length: Optional[str] = Header(default=None),
        ):
            is_enc, key = self._verify_access(request, x_relay_token)
            if not self.config.enabled:
                return self._paused_response(is_enc, key)

            limit_mb = MAX_HUB_FILE_BYTES // (1024 * 1024)
            if content_length:
                try:
                    # Allow small framing + encryption overhead above raw file size
                    if int(content_length) > MAX_HUB_FILE_BYTES + 2 * 1024 * 1024:
                        raise HTTPException(
                            status_code=413,
                            detail=f"文件超过大小上限 ({limit_mb} MB)",
                        )
                except ValueError:
                    pass

            part_path, safe_name = self.store.prepare_stream_upload(
                file.filename or "attachment.bin",
                direction="phone_to_pc",
            )
            total_bytes = 0
            try:
                if is_enc and key is not None:
                    try:
                        total_bytes = await decrypt_upload_stream_to_file(
                            file.read, part_path, key, MAX_HUB_FILE_BYTES
                        )
                    except CryptoError as e:
                        raise HTTPException(status_code=400, detail=f"加密文件解密失败: {e}") from e
                    except ValueError as e:
                        if str(e) == "FILE_TOO_LARGE":
                            raise HTTPException(status_code=413, detail=f"文件超过大小上限 ({limit_mb} MB)") from e
                        raise
                else:
                    with part_path.open("wb") as out:
                        while True:
                            chunk = await file.read(STREAM_CHUNK_BYTES)
                            if not chunk:
                                break
                            total_bytes += len(chunk)
                            if total_bytes > MAX_HUB_FILE_BYTES:
                                raise HTTPException(
                                    status_code=413,
                                    detail=f"文件超过大小上限 ({limit_mb} MB)",
                                )
                            out.write(chunk)

                if total_bytes == 0:
                    raise HTTPException(status_code=400, detail="Empty file.")

                if not self.config.enabled:
                    part_path.unlink(missing_ok=True)
                    return self._paused_response(is_enc, key)

                item = self.store.commit_stream_upload(
                    part_path=part_path,
                    safe_name=safe_name,
                    size_bytes=total_bytes,
                    mime_type=file.content_type or "application/octet-stream",
                    direction="phone_to_pc",
                )
            except Exception:
                part_path.unlink(missing_ok=True)
                raise
            finally:
                await file.close()

            self.on_log(
                f"中转站收到文件: {item.file_name} ({item.size_bytes} B)" + (" (已加密)" if is_enc else "")
            )
            self.on_hub_updated(item)
            return self._json_response(
                {
                    "ok": True,
                    "status": "accepted",
                    "ignored": False,
                    "item": self._serialize_hub_item(item),
                },
                is_encrypted=is_enc,
                key=key,
            )

        @app.get("/api/hub")
        async def list_hub_items(
            request: Request,
            x_relay_token: Optional[str] = Header(default=None),
        ):
            is_enc, key = self._verify_access(request, x_relay_token)
            body = {
                "ok": True,
                "enabled": self.config.enabled,
                "max_file_bytes": MAX_HUB_FILE_BYTES,
                "items": [self._serialize_hub_item(x) for x in self.store.list_hub()],
                "otps": [asdict(x) for x in self.store.list_otps(20)],
            }
            return self._json_response(body, is_encrypted=is_enc, key=key)

        @app.get("/api/hub/file/{item_id}")
        async def download_hub_file(
            item_id: str,
            request: Request,
            x_relay_token: Optional[str] = Header(default=None),
            ticket: Optional[str] = Query(default=None),
        ):
            is_enc, key = self._verify_file_access(item_id, request, x_relay_token, ticket)
            item = self.store.get_hub_item(item_id)
            if not item or not item.file_path or not Path(item.file_path).is_file():
                raise HTTPException(status_code=404, detail="File not found")
            if is_enc and key is not None:
                return StreamingResponse(
                    encrypt_file_chunks(Path(item.file_path), key),
                    media_type="application/octet-stream",
                    headers={ENC_HEADER_NAME: ENC_ALG_VALUE},
                )
            guessed_mime, _ = mimetypes.guess_type(item.file_name)
            media_type = guessed_mime or item.mime_type or "application/octet-stream"
            return FileResponse(
                path=item.file_path,
                filename=item.file_name,
                media_type=media_type,
            )

        @app.delete("/api/hub/{item_id}")
        async def delete_hub_item(
            item_id: str,
            request: Request,
            x_relay_token: Optional[str] = Header(default=None),
        ):
            is_enc, key = self._verify_access(request, x_relay_token)
            deleted, preserved = self.store.delete_hub_item_ex(item_id)
            if deleted:
                self.on_hub_updated(None)
            return self._json_response(
                {"ok": deleted, "user_file_preserved": preserved},
                is_encrypted=is_enc,
                key=key,
            )

        return app

    def start(self) -> None:
        if self._enable_discovery:
            self._discovery.start()
        if self._thread and self._thread.is_alive():
            return
        uv_cfg = uvicorn.Config(
            self.app,
            host="0.0.0.0",
            port=self.config.port,
            log_level="warning",
            access_log=False,
            log_config=None,
        )
        self._server = uvicorn.Server(uv_cfg)

        def _run():
            try:
                self.on_log(
                    f"局域网接收服务已启动: http://{get_local_lan_ip(self.config.preferred_ip)}:{self.config.port}"
                )
                self._server.run()
            except Exception as e:
                self.on_log(f"局域网服务异常: {e}")

        self._thread = threading.Thread(target=_run, daemon=True, name="HarmonyRelay-LAN")
        self._thread.start()

    def stop(self) -> None:
        self._discovery.stop()
        if self._server:
            self._server.should_exit = True
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)
        self._server = None
        self._thread = None
        try:
            self.trust_store.flush()
        except Exception:
            pass

    def restart(self) -> None:
        self.stop()
        self.start()
