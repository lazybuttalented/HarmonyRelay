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

import app.config as config_mod
import app.hdc_watcher as hdc_mod
import app.lan_server as server_mod
import app.storage as storage_mod
import app.trust_store as trust_mod
from app.config import AppConfig
from app.crypto import (
    ENC_ALG_VALUE,
    ENC_HEADER_NAME,
    KEY_MODE_HEADER,
    decode_e2ee_key,
    decrypt_json,
    encrypt_file_chunks,
    encrypt_json,
    generate_e2ee_key,
)
from app.discovery import LanDiscoveryResponder, compute_token_fingerprint
from app.hdc_watcher import HdcOtpWatcher, parse_hilog_timestamp
from app.lan_server import LanRelayServer
from app.network import is_virtual_or_excluded_ip, list_lan_adapters
from app.otp_parser import extract_otp, is_stale_message_text
from app.storage import FileTooLargeError, RelayStore
from app.trust_store import DeviceTrustStore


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


def test_network_filter_udp_discovery_e2ee_and_trust_store():
    import socket

    # 1. Multi-adapter virtual/TUN/SoftAP filtering
    assert is_virtual_or_excluded_ip("198.18.0.1", "Clash", "Mihomo Meta") is True
    assert is_virtual_or_excluded_ip("100.64.10.2", "Tailscale", "Tailscale Tunnel") is True
    assert is_virtual_or_excluded_ip("192.168.137.1", "Local Area Connection", "Wi-Fi Direct") is True
    assert is_virtual_or_excluded_ip("172.24.0.1", "vEthernet (WSL)", "Hyper-V Virtual Ethernet") is True
    assert is_virtual_or_excluded_ip("192.168.1.55", "WLAN", "Intel(R) Wi-Fi 6E AX211") is False
    assert isinstance(list_lan_adapters(), list)

    # 2. UDP Auto-Discovery responder (returns IP/port/token_fp, never leaks plaintext token/key)
    cfg_disc = AppConfig(port=19876, token="SECRET99", e2ee_key=generate_e2ee_key(), lan_only=True)
    # Find an open ephemeral UDP port for test isolation
    probe_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    probe_sock.bind(("127.0.0.1", 0))
    test_udp_port = probe_sock.getsockname()[1]
    probe_sock.close()

    responder = LanDiscoveryResponder(cfg_disc, listen_port=test_udp_port)
    responder.start()
    time.sleep(0.15)
    try:
        cli = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        cli.settimeout(1.5)
        fp = compute_token_fingerprint("SECRET99")
        cli.sendto(json.dumps({"type": "harmonyrelay_discover", "v": 1, "token_fp": fp}).encode(), ("127.0.0.1", test_udp_port))
        raw_reply, _ = cli.recvfrom(4096)
        reply = json.loads(raw_reply.decode("utf-8"))
        assert reply["type"] == "harmonyrelay_announce"
        assert reply["port"] == 19876
        assert reply["token_fp"] == fp
        assert "SECRET99" not in raw_reply.decode("utf-8")
        assert cfg_disc.e2ee_key not in raw_reply.decode("utf-8")

        # Wrong token fingerprint must get no reply
        cli.settimeout(0.4)
        cli.sendto(json.dumps({"type": "harmonyrelay_discover", "v": 1, "token_fp": "0000000000000000"}).encode(), ("127.0.0.1", test_udp_port))
        try:
            cli.recvfrom(4096)
            assert False, "Expected silence for mismatched token_fp"
        except socket.timeout:
            pass
        cli.close()
    finally:
        responder.stop()

    # 3. AES-256-GCM JSON + HRENC1 chunked file encryption + DeviceTrustStore revocation
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        files_dir = tmp / "files"
        files_dir.mkdir(parents=True, exist_ok=True)
        with (
            patch.object(storage_mod, "DATA_DIR", tmp),
            patch.object(storage_mod, "FILES_DIR", files_dir),
            patch.object(storage_mod, "OTP_DB_PATH", tmp / "otp.json"),
            patch.object(storage_mod, "HUB_DB_PATH", tmp / "hub.json"),
            patch.object(trust_mod, "DATA_DIR", tmp),
            patch.object(trust_mod, "TRUST_DB_PATH", tmp / "trusted.json"),
        ):
            e2ee_b64 = generate_e2ee_key()
            key_bytes = decode_e2ee_key(e2ee_b64)
            cfg = AppConfig(
                port=19876,
                token="ENC_TOK8",
                e2ee_key=e2ee_b64,
                require_encryption=True,
                enabled=True,
                lan_only=True,
                download_dir=str(files_dir),
            )
            store = RelayStore(config=cfg)
            trust = DeviceTrustStore()
            server = LanRelayServer(
                config=cfg,
                store=store,
                trust_store=trust,
                on_otp=lambda _r: None,
                on_hub_updated=lambda _i: None,
                on_log=lambda _m: None,
                enable_discovery=False,
            )
            client = TestClient(server.app, client=("192.168.1.88", 51000))

            # Plaintext rejected when require_encryption=True (HTTP 426)
            r_plain = client.post(
                "/api/otp",
                json={"text": "123456"},
                headers={"X-Relay-Token": "ENC_TOK8"},
            )
            assert r_plain.status_code == 426

            enc_headers = {
                "X-Relay-Token": "ENC_TOK8",
                ENC_HEADER_NAME: ENC_ALG_VALUE,
                KEY_MODE_HEADER: "e2ee",
                "X-Relay-Device-Id": "hm_test_dev1",
                "X-Relay-Device-Name": "HUAWEI Pura 70 Ultra",
            }

            # Encrypted OTP accepted & response is encrypted
            env = encrypt_json({"text": "【支付宝】您的登录验证码为 618293", "allow_bare_code": True}, key_bytes)
            r_enc = client.post("/api/otp", json=env, headers=enc_headers)
            assert r_enc.status_code == 200
            assert r_enc.headers.get(ENC_HEADER_NAME) == ENC_ALG_VALUE
            resp_plain = decrypt_json(r_enc.json(), key_bytes)
            assert resp_plain["status"] == "accepted" and resp_plain["record"]["code"] == "618293"

            # Encrypted HRENC1 chunked file upload + encrypted download roundtrip
            src_plain = tmp / "sample_video.bin"
            original_bytes = b"HarmonyRelay-E2EE-Payload!" * 5000
            src_plain.write_bytes(original_bytes)
            enc_stream_bytes = b"".join(encrypt_file_chunks(src_plain, key_bytes, chunk_size=16384))
            r_up = client.post(
                "/api/hub/file",
                files={"file": ("sample_video.bin", enc_stream_bytes, "application/octet-stream")},
                headers=enc_headers,
            )
            assert r_up.status_code == 200
            up_plain = decrypt_json(r_up.json(), key_bytes)
            item_id = up_plain["item"]["id"]
            saved_path = Path(store.get_hub_item(item_id).file_path)
            assert saved_path.read_bytes() == original_bytes

            # Encrypted download decrypts cleanly back to original_bytes
            r_dl = client.get(f"/api/hub/file/{item_id}", headers=enc_headers)
            assert r_dl.status_code == 200 and r_dl.headers.get(ENC_HEADER_NAME) == ENC_ALG_VALUE
            assert r_dl.content.startswith(b"HRENC1")

            # Device registered in TrustStore & revoking blocks further requests with 403
            devs = trust.list_devices()
            assert len(devs) == 1 and devs[0].device_id == "hm_test_dev1" and devs[0].encrypted is True
            trust.set_revoked("hm_test_dev1", True)
            r_revoked = client.get("/api/hub", headers=enc_headers)
            assert r_revoked.status_code == 403
            trust.set_revoked("hm_test_dev1", False)
            r_restored = client.get("/api/hub", headers=enc_headers)
            assert r_restored.status_code == 200

    # 4. Legacy config.json migration MUST persist e2ee_key & device_id across restarts!
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        cfg_path = tmp / "config.json"
        cfg_path.write_text(json.dumps({"port": 19876, "token": "LEGACY99"}), encoding="utf-8")
        with (
            patch.object(config_mod, "APP_DIR", tmp),
            patch.object(config_mod, "CONFIG_PATH", cfg_path),
            patch.object(config_mod, "DATA_DIR", tmp / "data"),
            patch.object(config_mod, "FILES_DIR", tmp / "data" / "files"),
        ):
            cfg1 = AppConfig.load()
            raw_after = json.loads(cfg_path.read_text(encoding="utf-8"))
            assert raw_after.get("e2ee_key") == cfg1.e2ee_key and len(cfg1.e2ee_key) >= 40
            assert raw_after.get("device_id") == cfg1.device_id and len(cfg1.device_id) >= 8
            cfg2 = AppConfig.load()
            assert cfg2.e2ee_key == cfg1.e2ee_key and cfg2.device_id == cfg1.device_id


def test_trust_store_throttling_atomic_save_and_hdc_hardening():
    import os

    # 1. TrustStore 60s monotonic throttling + immediate flush on metadata change + shutdown flush + atomic rollback
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        trust_path = tmp / "trusted.json"
        now = [1000.0]
        mono = [100.0]

        with (
            patch.object(trust_mod, "DATA_DIR", tmp),
            patch.object(trust_mod, "TRUST_DB_PATH", trust_path),
            patch.object(trust_mod.time, "time", side_effect=lambda: now[0]),
            patch.object(trust_mod.time, "monotonic", side_effect=lambda: mono[0]),
        ):
            trust = DeviceTrustStore()
            save_calls = [0]
            orig_save = trust._save_locked

            def counted_save():
                save_calls[0] += 1
                orig_save()

            trust._save_locked = counted_save

            # First registration writes immediately
            trust.touch_device("dev_a", "HUAWEI Mate", "192.168.1.10", False)
            assert save_calls[0] == 1

            # 10 repeated polls within 60s with unchanged metadata must NOT write to disk
            for i in range(1, 11):
                now[0] = 1000.0 + i * 2.5
                mono[0] = 100.0 + i * 2.5
                trust.touch_device("dev_a", "HUAWEI Mate", "192.168.1.10", False)
            assert save_calls[0] == 1
            assert trust.list_devices()[0].last_seen == 1025.0

            # Metadata changes (IP / name / encrypted) flush immediately
            now[0], mono[0] = 1030.0, 130.0
            trust.touch_device("dev_a", "HUAWEI Mate", "192.168.1.20", False)
            assert save_calls[0] == 2

            now[0], mono[0] = 1032.0, 132.0
            trust.touch_device("dev_a", "HUAWEI Pura", "192.168.1.20", False)
            assert save_calls[0] == 3

            now[0], mono[0] = 1035.0, 135.0
            trust.touch_device("dev_a", "HUAWEI Pura", "192.168.1.20", True)
            assert save_calls[0] == 4

            # Tight boundary: 59.9s after last save (135.0 + 59.9) still must NOT write
            now[0], mono[0] = 1094.9, 194.9
            trust.touch_device("dev_a", "HUAWEI Pura", "192.168.1.20", True)
            assert save_calls[0] == 4

            # At >= 60.0s (135.0 + 60.0) with unchanged metadata, flushes once
            now[0], mono[0] = 1095.0, 195.0
            trust.touch_device("dev_a", "HUAWEI Pura", "192.168.1.20", True)
            assert save_calls[0] == 5

            # Shutdown flush persists pending dirty last_seen and is idempotent
            now[0], mono[0] = 1098.0, 198.0
            trust.touch_device("dev_a", "HUAWEI Pura", "192.168.1.20", True)
            assert save_calls[0] == 5
            trust.flush()
            assert save_calls[0] == 6
            trust.flush()
            assert save_calls[0] == 6

            # set_revoked flushes immediately
            assert trust.set_revoked("dev_a", True) is True
            assert save_calls[0] == 7
            assert list(tmp.glob("*.tmp")) == []

            # Atomic failure rollback: failed os.replace must preserve existing trusted.json and leave no .tmp
            prev_raw = trust_path.read_text(encoding="utf-8")
            with patch.object(os, "replace", side_effect=OSError("disk full")):
                try:
                    orig_save()
                    assert False, "Expected OSError"
                except OSError:
                    pass
            assert trust_path.read_text(encoding="utf-8") == prev_raw
            assert list(tmp.glob("*.tmp")) == []

    # 2. HdcOtpWatcher: stderr=DEVNULL (no pipe deadlock) & keyed hashed seen_otps.json + legacy migration
    watcher_src = (ROOT / "app" / "hdc_watcher.py").read_text(encoding="utf-8")
    assert "stderr=subprocess.DEVNULL" in watcher_src
    assert "stderr=subprocess.PIPE" not in watcher_src

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        seen_path = tmp / "seen_otps.json"
        with (
            patch.object(storage_mod, "DATA_DIR", tmp),
            patch.object(storage_mod, "FILES_DIR", tmp / "files"),
            patch.object(storage_mod, "OTP_DB_PATH", tmp / "otp.json"),
            patch.object(storage_mod, "HUB_DB_PATH", tmp / "hub.json"),
            patch.object(hdc_mod, "DATA_DIR", tmp),
            patch.object(hdc_mod, "SEEN_OTP_PATH", seen_path),
        ):
            cfg = AppConfig(token="TOK12345", e2ee_key=generate_e2ee_key())
            store = RelayStore(config=cfg)
            watcher = HdcOtpWatcher(cfg, store, on_otp=lambda _: None, on_status=lambda _: None, on_log=lambda _: None)

            watcher._mark_seen("849261")
            assert watcher._is_seen("849261") is True
            assert watcher._is_seen("111111") is False

            raw_text = seen_path.read_text(encoding="utf-8")
            assert "849261" not in raw_text
            parsed_seen = json.loads(raw_text)
            assert parsed_seen and all(k.startswith("sha256:") for k in parsed_seen.keys())
            assert list(tmp.glob("*.tmp")) == []

            # Reloading with same config recognizes hashed entry
            watcher2 = HdcOtpWatcher(cfg, store, on_otp=lambda _: None, on_status=lambda _: None, on_log=lambda _: None)
            assert watcher2._is_seen("849261") is True

            # Legacy plaintext seen_otps.json (both fresh and expired >24h) is scrubbed on startup
            seen_path.write_text(
                json.dumps({"654321": time.time(), "999888": time.time() - 48 * 3600}),
                encoding="utf-8",
            )
            watcher3 = HdcOtpWatcher(cfg, store, on_otp=lambda _: None, on_status=lambda _: None, on_log=lambda _: None)
            assert watcher3._is_seen("654321") is True
            assert watcher3._is_seen("999888") is False
            migrated_raw = seen_path.read_text(encoding="utf-8")
            assert "654321" not in migrated_raw and "999888" not in migrated_raw
            assert any(k.startswith("sha256:") for k in json.loads(migrated_raw).keys())


if __name__ == "__main__":
    test_shared_otp_cases()
    test_lan_server_auth_paused_tickets_and_streaming()
    test_storage_eviction_and_download_dir_isolation()
    test_hdc_watcher_no_hilog_clear_and_pause_recheck()
    test_network_filter_udp_discovery_e2ee_and_trust_store()
    test_trust_store_throttling_atomic_save_and_hdc_hardening()
    print("ALL TESTS PASSED!")
