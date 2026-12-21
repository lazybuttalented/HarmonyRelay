# -*- coding: utf-8 -*-
"""Comprehensive automated tests for OTP parsing, auth hardening, paused state, HDC filter, storage cleanup, and streaming I/O."""

from __future__ import annotations

import json
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = ROOT.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import app.lan_server as server_mod
import app.storage as storage_mod
from app.config import AppConfig
from app.hdc_watcher import HdcOtpWatcher, parse_hilog_timestamp
from app.lan_server import LanRelayServer
from app.otp_parser import extract_otp, is_stale_message_text
from app.storage import FileTooLargeError, RelayStore


def test_shared_otp_cases():
    fixture_path = REPO_ROOT / "tests" / "otp_cases.json"
    data = json.loads(fixture_path.read_text(encoding="utf-8"))
    for case in data["cases"]:
        res = extract_otp(case["text"], allow_bare_code=case["allow_bare_code"])
        if case["expected_code"] is None:
            assert res is None, f"Case {case['name']} expected None, got {res}"
        else:
            assert res is not None, f"Case {case['name']} expected {case['expected_code']}, got None"
            assert res.code == case["expected_code"], f"Case {case['name']}: {res.code} != {case['expected_code']}"
            assert res.sender == case["expected_sender"], f"Case {case['name']}: {res.sender} != {case['expected_sender']}"

    # Freshness / staleness filter
    assert is_stale_message_text("海马云 | 验证码 694844 | 40分钟前") is True
    assert is_stale_message_text("海马云 | 验证码 694844 | 4分钟前") is True
    assert is_stale_message_text("海马云 | 验证码 694844 | 昨天") is True
    assert is_stale_message_text("海马云 | 验证码 694844 | 12月17日") is True
    assert is_stale_message_text("海马云 | 验证码 694844 | 刚刚") is False
    assert is_stale_message_text("海马云 | 验证码 694844 | 1分钟前") is False


def test_lan_server_auth_paused_tickets_and_streaming():
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        files_dir = tmp / "files"
        files_dir.mkdir(parents=True, exist_ok=True)
        with (
            patch.object(storage_mod, "DATA_DIR", tmp),
            patch.object(storage_mod, "FILES_DIR", files_dir),
            patch.object(storage_mod, "OTP_DB_PATH", tmp / "otp.json"),
            patch.object(storage_mod, "HUB_DB_PATH", tmp / "hub.json"),
        ):
            cfg = AppConfig(port=19876, token="TEST1234", enabled=True, lan_only=True, download_dir=str(files_dir))
            store = RelayStore(config=cfg)
            received_otps = []
            received_hub = []

            server = LanRelayServer(
                config=cfg,
                store=store,
                on_otp=lambda r: received_otps.append(r),
                on_hub_updated=lambda item: received_hub.append(item),
                on_log=lambda _m: None,
            )

            # 1. Public WAN IP must be rejected with 403
            wan_client = TestClient(server.app, client=("8.8.8.8", 50000))
            assert wan_client.get("/api/ping").status_code == 403

            lan_client = TestClient(server.app, client=("192.168.1.100", 50000))
            assert lan_client.get("/api/ping").status_code == 200

            # 2. Bad token -> 401
            r = lan_client.post("/api/otp", json={"text": "123456"}, headers={"X-Relay-Token": "WRONG"})
            assert r.status_code == 401

            # 3. Empty configured token must FAIL CLOSED (503) — NEVER skip auth!
            cfg.token = "   "
            assert lan_client.get("/api/hub", headers={"X-Relay-Token": ""}).status_code == 503
            assert lan_client.post("/api/otp", json={"text": "123456"}, headers={"X-Relay-Token": ""}).status_code == 503
            cfg.token = "TEST1234"

            # 4. Paused state must return 503 paused=True across OTP, text, and file endpoints and save nothing
            cfg.enabled = False
            r_p_otp = lan_client.post("/api/otp", json={"text": "654321"}, headers={"X-Relay-Token": "TEST1234"})
            assert r_p_otp.status_code == 503 and r_p_otp.json()["paused"] is True
            r_p_txt = lan_client.post("/api/hub/text", json={"text": "hello"}, headers={"X-Relay-Token": "TEST1234"})
            assert r_p_txt.status_code == 503 and r_p_txt.json()["paused"] is True
            r_p_file = lan_client.post(
                "/api/hub/file",
                files={"file": ("paused.txt", b"abc", "text/plain")},
                headers={"X-Relay-Token": "TEST1234"},
            )
            assert r_p_file.status_code == 503 and r_p_file.json()["paused"] is True
            assert len(received_otps) == 0 and len(store.list_hub()) == 0
            cfg.enabled = True

            # 5. Ordinary non-OTP text ignored (200 ignored=True)
            r = lan_client.post(
                "/api/otp",
                json={"text": "2026年年度安全提醒：请勿向任何人泄露短信验证码"},
                headers={"X-Relay-Token": "TEST1234"},
            )
            assert r.status_code == 200 and r.json()["ignored"] is True
            assert len(received_otps) == 0

            # 6. Genuine OTP accepted
            r = lan_client.post(
                "/api/otp",
                json={"text": "【支付宝】您的登录验证码是 987654"},
                headers={"X-Relay-Token": "TEST1234"},
            )
            assert r.status_code == 200 and r.json()["status"] == "accepted"
            assert received_otps[-1].code == "987654"

            # 7. Streaming file upload + short-lived download ticket (long-lived ?token= rejected!)
            r = lan_client.post(
                "/api/hub/file",
                files={"file": ("demo.png", b"\x89PNG\r\n\x1a\n12345", "image/png")},
                headers={"X-Relay-Token": "TEST1234"},
            )
            assert r.status_code == 200 and r.json()["status"] == "accepted"
            item = r.json()["item"]
            item_id = item["id"]
            ticket = item["download_ticket"]
            assert ticket and "TEST1234" not in ticket

            # Reject ?token= in URL
            assert lan_client.get(f"/api/hub/file/{item_id}?token=TEST1234").status_code == 401
            # Reject tampered ticket
            assert lan_client.get(f"/api/hub/file/{item_id}?ticket=9999999999.deadbeef").status_code == 401
            # Accept valid short-lived ticket
            dl_ticket = lan_client.get(f"/api/hub/file/{item_id}?ticket={ticket}")
            assert dl_ticket.status_code == 200 and dl_ticket.content == b"\x89PNG\r\n\x1a\n12345"
            # Accept X-Relay-Token header
            dl_hdr = lan_client.get(f"/api/hub/file/{item_id}", headers={"X-Relay-Token": "TEST1234"})
            assert dl_hdr.status_code == 200 and dl_hdr.content == b"\x89PNG\r\n\x1a\n12345"

            # 8. Oversize streaming upload -> 413 and zero leftover .part files
            with patch.object(server_mod, "MAX_HUB_FILE_BYTES", 64):
                r_big = lan_client.post(
                    "/api/hub/file",
                    files={"file": ("big.bin", b"x" * 200, "application/octet-stream")},
                    headers={"X-Relay-Token": "TEST1234"},
                )
                assert r_big.status_code == 413
                assert list(files_dir.glob("*.part")) == []


def test_storage_eviction_and_download_dir_isolation():
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        files_dir = tmp / "managed_cache"
        user_dir = tmp / "user_downloads"
        files_dir.mkdir(parents=True, exist_ok=True)
        user_dir.mkdir(parents=True, exist_ok=True)

        with (
            patch.object(storage_mod, "DATA_DIR", tmp),
            patch.object(storage_mod, "FILES_DIR", files_dir),
            patch.object(storage_mod, "OTP_DB_PATH", tmp / "otp.json"),
            patch.object(storage_mod, "HUB_DB_PATH", tmp / "hub.json"),
            patch.object(storage_mod, "MAX_HUB_ITEMS", 3),
        ):
            cfg = AppConfig(token="TOK12345", download_dir=str(user_dir))
            store = RelayStore(config=cfg)

            # 1. File received into custom user_dir is PRESERVED on delete
            user_item = store.add_hub_file("keep_me.txt", b"important", direction="phone_to_pc")
            user_path = Path(user_item.file_path)
            assert user_path.is_file() and user_path.parent == user_dir
            deleted, preserved = store.delete_hub_item_ex(user_item.id)
            assert deleted is True and preserved is True
            assert user_path.is_file()

            # 2. Managed cache files (pc_to_phone) are evicted & deleted from disk past MAX_HUB_ITEMS=3
            src_file = tmp / "src.bin"
            src_file.write_bytes(b"hello-stream")
            first = store.add_hub_file_from_path(src_file, direction="pc_to_phone")
            first_path = Path(first.file_path)
            assert first_path.is_file() and first_path.parent == files_dir

            store.add_hub_text("msg 2")
            store.add_hub_text("msg 3")
            store.add_hub_text("msg 4")  # Evicts `first`
            assert not first_path.exists(), "Evicted managed cache file must be removed from disk"

            # 3. add_hub_file_from_path enforces MAX_HUB_FILE_BYTES
            with patch.object(storage_mod, "MAX_HUB_FILE_BYTES", 5):
                try:
                    store.add_hub_file_from_path(src_file, direction="pc_to_phone")
                    assert False, "Expected FileTooLargeError"
                except FileTooLargeError:
                    pass
                assert list(files_dir.glob("*.part")) == []


def test_hdc_watcher_no_hilog_clear_and_pause_recheck():
    watcher_src = (ROOT / "app" / "hdc_watcher.py").read_text(encoding="utf-8")
    assert '"-r"' not in watcher_src and "'-r'" not in watcher_src, "Must never clear phone's global HiLog!"

    # Timestamp filter test
    now_ts = time.time()
    recent_line = time.strftime("%m-%d %H:%M:%S.123", time.localtime(now_ts)) + " 100 200 I C01f/Sms: ok"
    old_line = time.strftime("%m-%d %H:%M:%S.123", time.localtime(now_ts - 600)) + " 100 200 I C01f/Sms: old"
    t_recent = parse_hilog_timestamp(recent_line, now_ts=now_ts)
    t_old = parse_hilog_timestamp(old_line, now_ts=now_ts)
    assert t_recent is not None and abs(t_recent - now_ts) < 2.0
    assert t_old is not None and (now_ts - t_old) > 590

    # Pause re-check during delayed scan
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        with (
            patch.object(storage_mod, "DATA_DIR", tmp),
            patch.object(storage_mod, "FILES_DIR", tmp / "files"),
            patch.object(storage_mod, "OTP_DB_PATH", tmp / "otp.json"),
            patch.object(storage_mod, "HUB_DB_PATH", tmp / "hub.json"),
        ):
            cfg = AppConfig(token="TOK12345", enabled=True, hdc_watcher_enabled=True)
            store = RelayStore(config=cfg)
            fired = []
            watcher = HdcOtpWatcher(cfg, store, on_otp=fired.append, on_status=lambda _: None, on_log=lambda _: None)
            watcher.active_target = "mock:1234"

            def fake_dump(_target: str):
                # Simulate user pausing mid-scan before commit!
                cfg.enabled = False
                return ["【支付宝】您的登录验证码为 778899，刚刚"]

            watcher._dump_ui_texts = fake_dump
            assert watcher.scan_screen_for_otp(check_enabled=True) is None
            assert len(fired) == 0 and len(store.list_otps()) == 0


if __name__ == "__main__":
    test_shared_otp_cases()
    test_lan_server_auth_paused_tickets_and_streaming()
    test_storage_eviction_and_download_dir_isolation()
    test_hdc_watcher_no_hilog_clear_and_pause_recheck()
    print("ALL TESTS PASSED!")
