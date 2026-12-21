# -*- coding: utf-8 -*-
"""
Home LAN HTTP server for receiving OTP codes and SuperHub items (text, images, files)
from the HarmonyOS native app or built-in mobile web bridge.
"""

from __future__ import annotations

import ipaddress
import mimetypes
import sys
import threading
from dataclasses import asdict
from pathlib import Path
from typing import Callable, Optional

import uvicorn
from fastapi import FastAPI, File, Header, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from pydantic import BaseModel

from .config import AppConfig, get_local_lan_ip
from .otp_parser import extract_otp
from .storage import HubItem, OtpRecord, RelayStore

def _resolve_web_index() -> Path:
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        bundled = Path(meipass) / "app" / "web" / "index.html"
        if bundled.is_file():
            return bundled
    return Path(__file__).resolve().parent / "web" / "index.html"


WEB_INDEX_PATH = _resolve_web_index()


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
    ) -> None:
        self.config = config
        self.store = store
        self.on_otp = on_otp
        self.on_hub_updated = on_hub_updated
        self.on_log = on_log

        self._server: Optional[uvicorn.Server] = None
        self._thread: Optional[threading.Thread] = None
        self.app = self._build_app()

    def _verify_access(self, request: Request, x_token: Optional[str], q_token: Optional[str]) -> None:
        client_host = request.client.host if request.client else ""
        if self.config.lan_only and not _is_lan_ip(client_host):
            raise HTTPException(status_code=403, detail="Only home LAN connections are allowed.")
        token = (x_token or q_token or "").strip()
        if self.config.token and token != self.config.token:
            raise HTTPException(status_code=401, detail="Invalid relay token.")

    def _build_app(self) -> FastAPI:
        app = FastAPI(title="HarmonyRelay LAN Server", version="1.0.0")

        @app.get("/", response_class=HTMLResponse)
        async def web_home():
            if WEB_INDEX_PATH.is_file():
                return HTMLResponse(WEB_INDEX_PATH.read_text(encoding="utf-8"))
            return HTMLResponse("<h1>HarmonyRelay Running</h1>")

        @app.get("/api/ping")
        async def ping(request: Request):
            client_host = request.client.host if request.client else ""
            if self.config.lan_only and not _is_lan_ip(client_host):
                raise HTTPException(status_code=403, detail="LAN only")
            return {
                "ok": True,
                "service": "HarmonyRelay",
                "enabled": self.config.enabled,
                "lan_ip": get_local_lan_ip(),
                "port": self.config.port,
            }

        @app.post("/api/otp")
        async def receive_otp(
            payload: OtpPayload,
            request: Request,
            x_relay_token: Optional[str] = Header(default=None),
            token: Optional[str] = Query(default=None),
        ):
            self._verify_access(request, x_relay_token, token)
            if not self.config.enabled:
                return {"ok": True, "ignored": True, "reason": "relay_paused"}

            if payload.code and payload.code.strip().isdigit() and 4 <= len(payload.code.strip()) <= 8:
                code = payload.code.strip()
                sender = payload.sender.strip() or "鸿蒙验证码"
                raw = payload.text.strip() or code
            else:
                parsed = extract_otp(payload.text, allow_bare_code=payload.allow_bare_code)
                if not parsed:
                    self.on_log("已过滤非验证码普通短信/文本（留在手机端）")
                    return {"ok": True, "ignored": True, "reason": "not_otp"}
                code = parsed.code
                sender = payload.sender.strip() or parsed.sender
                raw = parsed.raw_text

            rec = self.store.add_otp(code=code, sender=sender, raw_text=raw, source="lan_push")
            self.on_log(f"局域网收到验证码 [{rec.sender}]: {rec.code}")
            self.on_otp(rec)
            return {"ok": True, "ignored": False, "record": asdict(rec)}

        @app.post("/api/hub/text")
        async def receive_hub_text(
            payload: HubTextPayload,
            request: Request,
            x_relay_token: Optional[str] = Header(default=None),
            token: Optional[str] = Query(default=None),
        ):
            self._verify_access(request, x_relay_token, token)
            if not self.config.enabled:
                return {"ok": True, "ignored": True, "reason": "relay_paused"}
            text = payload.text.strip()
            if not text:
                raise HTTPException(status_code=400, detail="Text cannot be empty.")

            # If the pasted/dropped text is purely an OTP or SMS OTP, also surface the OTP popup!
            parsed_otp = extract_otp(text, allow_bare_code=True)
            item = self.store.add_hub_text(text=text, title=payload.title.strip(), direction="phone_to_pc")
            self.on_log(f"中转站收到文本: {item.title}")
            self.on_hub_updated(item)

            if parsed_otp:
                rec = self.store.add_otp(
                    code=parsed_otp.code,
                    sender=parsed_otp.sender,
                    raw_text=parsed_otp.raw_text,
                    source="lan_push",
                )
                self.on_otp(rec)

            return {"ok": True, "item": asdict(item), "otp_detected": parsed_otp.code if parsed_otp else None}

        @app.post("/api/hub/file")
        async def receive_hub_file(
            request: Request,
            file: UploadFile = File(...),
            x_relay_token: Optional[str] = Header(default=None),
            token: Optional[str] = Query(default=None),
        ):
            self._verify_access(request, x_relay_token, token)
            if not self.config.enabled:
                return {"ok": True, "ignored": True, "reason": "relay_paused"}
            data = await file.read()
            if not data:
                raise HTTPException(status_code=400, detail="Empty file.")
            item = self.store.add_hub_file(
                file_name=file.filename or "attachment.bin",
                content=data,
                mime_type=file.content_type or "application/octet-stream",
                direction="phone_to_pc",
            )
            self.on_log(f"中转站收到文件: {item.file_name} ({item.size_bytes} B)")
            self.on_hub_updated(item)
            return {"ok": True, "item": asdict(item)}

        @app.get("/api/hub")
        async def list_hub_items(
            request: Request,
            x_relay_token: Optional[str] = Header(default=None),
            token: Optional[str] = Query(default=None),
        ):
            self._verify_access(request, x_relay_token, token)
            return {
                "ok": True,
                "items": [asdict(x) for x in self.store.list_hub()],
                "otps": [asdict(x) for x in self.store.list_otps(20)],
            }

        @app.get("/api/hub/file/{item_id}")
        async def download_hub_file(
            item_id: str,
            request: Request,
            x_relay_token: Optional[str] = Header(default=None),
            token: Optional[str] = Query(default=None),
        ):
            self._verify_access(request, x_relay_token, token)
            item = self.store.get_hub_item(item_id)
            if not item or not item.file_path or not Path(item.file_path).is_file():
                raise HTTPException(status_code=404, detail="File not found")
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
            token: Optional[str] = Query(default=None),
        ):
            self._verify_access(request, x_relay_token, token)
            ok = self.store.delete_hub_item(item_id)
            if ok:
                self.on_hub_updated(None)
            return JSONResponse({"ok": ok})

        return app

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        uv_cfg = uvicorn.Config(
            self.app,
            host="0.0.0.0",
            port=self.config.port,
            log_level="warning",
            access_log=False,
        )
        self._server = uvicorn.Server(uv_cfg)

        def _run():
            try:
                self.on_log(f"局域网接收服务已启动: http://{get_local_lan_ip()}:{self.config.port}")
                self._server.run()
            except Exception as e:
                self.on_log(f"局域网服务异常: {e}")

        self._thread = threading.Thread(target=_run, daemon=True, name="HarmonyRelay-LAN")
        self._thread.start()

    def stop(self) -> None:
        if self._server:
            self._server.should_exit = True
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)
        self._server = None
        self._thread = None

    def restart(self) -> None:
        self.stop()
        self.start()
