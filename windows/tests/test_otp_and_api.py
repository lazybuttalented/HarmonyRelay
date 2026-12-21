# -*- coding: utf-8 -*-
"""Automated verification tests for OTP parser and LAN relay API."""

from fastapi.testclient import TestClient

from app.config import AppConfig
from app.lan_server import LanRelayServer
from app.otp_parser import extract_otp, is_stale_message_text
from app.storage import RelayStore


def test_otp_filtering():
    # Genuine OTP messages -> must extract exact code and sender
    cases = [
        ("【支付宝】您的登录验证码是 482910，5分钟内有效，请勿泄露。", "482910", "支付宝"),
        ("【华为账号】839201（华为账号登录验证码），请勿告知他人。", "839201", "华为账号"),
        ("[GitHub] Your verification code is 731942.", "731942", "GitHub"),
        ("复制验证码 9527", "9527", "短信验证码"),
        ("海马云 | 验证码通知, 摘要, 刚刚, 验证码：341048", "341048", "海马云"),
    ]
    for text, expected_code, expected_sender in cases:
        res = extract_otp(text, allow_bare_code=False)
        assert res is not None, f"Failed to detect OTP in: {text}"
        assert res.code == expected_code, f"Expected {expected_code}, got {res.code}"
        assert res.sender == expected_sender, f"Expected {expected_sender}, got {res.sender}"

    # Stale timestamp filtering: only <= 1 minute ('刚刚', '1分钟前') passes
    assert is_stale_message_text("海马云 | 验证码通知, 摘要, 刚刚, 验证码：341048") is False
    assert is_stale_message_text("0, 106801356918046, 1分钟前, 【海马云】341048为您的登录验证码") is False
    assert is_stale_message_text("0, 106801356918046, 4分钟前, 【海马云】341048为您的登录验证码") is True
    assert is_stale_message_text("短信/彩信, 今天, 验证码通知, 验证码, 694844, 复制验证码, 40分钟前, 显示原文") is True
    assert is_stale_message_text("1, 185 5538 3761, 12月17日, 【测试】验证码 123456") is True

    # Bare copied code from HarmonyOS system button
    bare = extract_otp("661234", allow_bare_code=True)
    assert bare is not None and bare.code == "661234"

    # Normal messages -> MUST return None (stay on phone!)
    normal_msgs = [
        "【天翼通信助理】中国电信提醒您，您有一个漏接电话 号码：18555383761(广告推销) 时间：2026年12月17日10时45分",
        "您尾号8848的信用卡消费人民币1280元。",
        "明天上午10点30分在会议室开会，别忘了带电脑。",
        "您的快递已到达菜鸟驿站，凭取件码请到门店领取。",
    ]
    for text in normal_msgs:
        res = extract_otp(text, allow_bare_code=False)
        assert res is None, f"False positive OTP in normal message: {text} -> {res}"


def test_lan_api_flow():
    cfg = AppConfig(port=19999, token="TESTTOKEN", enabled=True, lan_only=True)
    store = RelayStore()
    received_otps = []
    received_hub = []

    server = LanRelayServer(
        config=cfg,
        store=store,
        on_otp=lambda r: received_otps.append(r),
        on_hub_updated=lambda item: received_hub.append(item),
        on_log=lambda msg: None,
    )
    client = TestClient(server.app, client=("192.168.1.100", 50000))
    wan_client = TestClient(server.app, client=("8.8.8.8", 50000))

    # 0. Block non-LAN public IP
    r_wan = wan_client.get("/api/ping")
    assert r_wan.status_code == 403

    # 1. Ping works from home LAN
    r = client.get("/api/ping")
    assert r.status_code == 200 and r.json()["ok"] is True

    # 2. Reject wrong token
    r_unauth = client.post("/api/otp", json={"text": "【测试】验证码 112233"}, headers={"X-Relay-Token": "BAD"})
    assert r_unauth.status_code == 401

    # 3. Ignore ordinary SMS
    r_norm = client.post(
        "/api/otp",
        json={"text": "今天晚上一起吃火锅吧，电话13800138000"},
        headers={"X-Relay-Token": "TESTTOKEN"},
    )
    assert r_norm.status_code == 200 and r_norm.json()["ignored"] is True
    assert len(received_otps) == 0

    # 4. Accept real OTP
    r_otp = client.post(
        "/api/otp",
        json={"text": "【微信支付】您的验证码为 558899，请勿泄露。"},
        headers={"X-Relay-Token": "TESTTOKEN"},
    )
    assert r_otp.status_code == 200 and r_otp.json()["ignored"] is False
    assert len(received_otps) == 1 and received_otps[0].code == "558899"

    # 5. Receive SuperHub text + file
    r_hub = client.post(
        "/api/hub/text",
        json={"text": "来自鸿蒙超级中转站的一段笔记"},
        headers={"X-Relay-Token": "TESTTOKEN"},
    )
    assert r_hub.status_code == 200 and r_hub.json()["ok"] is True

    r_file = client.post(
        "/api/hub/file",
        files={"file": ("demo.txt", b"hello harmony", "text/plain")},
        headers={"X-Relay-Token": "TESTTOKEN"},
    )
    assert r_file.status_code == 200
    item_id = r_file.json()["item"]["id"]

    r_dl = client.get(f"/api/hub/file/{item_id}?token=TESTTOKEN")
    assert r_dl.status_code == 200 and r_dl.content == b"hello harmony"

    # Cleanup test items
    client.delete(f"/api/hub/{item_id}", headers={"X-Relay-Token": "TESTTOKEN"})
    client.delete(f"/api/hub/{r_hub.json()['item']['id']}", headers={"X-Relay-Token": "TESTTOKEN"})


if __name__ == "__main__":
    test_otp_filtering()
    test_lan_api_flow()
    print("ALL TESTS PASSED!")
