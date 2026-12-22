# -*- coding: utf-8 -*-
"""
One-click LAN, Windows Firewall, security, and HDC self-diagnostics for HarmonyRelay.
"""

from __future__ import annotations

import ctypes
import subprocess
import sys
import urllib.request
from dataclasses import dataclass
from typing import List, Optional

from .config import AppConfig, get_local_lan_ip
from .discovery import DISCOVERY_PORT
from .hdc_watcher import HdcOtpWatcher
from .network import list_lan_adapters
from .trust_store import DeviceTrustStore


@dataclass
class DiagnosticItem:
    name: str
    ok: bool
    summary: str
    detail: str = ""


def check_firewall_rule_exists(port: int, protocol: str = "TCP") -> tuple[bool, str]:
    """Check whether Windows Firewall has an enabled inbound Allow rule covering the given port."""
    if sys.platform != "win32":
        return True, "非 Windows 平台跳过"
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    rule_name = f"HarmonyRelay LAN {protocol.upper()} {port}"
    try:
        res = subprocess.run(
            ["netsh", "advfirewall", "firewall", "show", "rule", f"name={rule_name}"],
            capture_output=True,
            text=True,
            encoding="gbk",
            errors="replace",
            timeout=6,
            creationflags=creationflags,
        )
        if res.returncode == 0 and str(port) in (res.stdout or ""):
            return True, f"已放行 {protocol.upper()} {port}（规则：{rule_name}）"
    except Exception:
        pass
    return False, f"未检测到专用网络放行规则 ({protocol.upper()} {port})"


def request_allow_firewall_ports(
    tcp_port: int,
    udp_discovery_port: int = DISCOVERY_PORT,
) -> tuple[bool, str]:
    """
    Request UAC elevation to add Private-profile-only Windows Firewall inbound rules
    for HarmonyRelay HTTP (TCP) and LAN discovery (UDP). Never opens Public profile.
    """
    if sys.platform != "win32":
        return False, "仅支持 Windows 平台"

    tcp_name = f"HarmonyRelay LAN TCP {tcp_port}"
    udp_name = f"HarmonyRelay LAN UDP {udp_discovery_port}"
    ps_cmd = (
        f"netsh advfirewall firewall delete rule name='{tcp_name}' | Out-Null; "
        f"netsh advfirewall firewall add rule name='{tcp_name}' dir=in action=allow "
        f"protocol=TCP localport={tcp_port} profile=private | Out-Null; "
        f"netsh advfirewall firewall delete rule name='{udp_name}' | Out-Null; "
        f"netsh advfirewall firewall add rule name='{udp_name}' dir=in action=allow "
        f"protocol=UDP localport={udp_discovery_port} profile=private | Out-Null"
    )
    try:
        ret = ctypes.windll.shell32.ShellExecuteW(
            None,
            "runas",
            "powershell.exe",
            f"-NoProfile -WindowStyle Hidden -Command \"{ps_cmd}\"",
            None,
            0,
        )
        if int(ret) > 32:
            return True, f"已请求系统放行专用网络端口 TCP {tcp_port} / UDP {udp_discovery_port}，请在 UAC 窗口确认后重新自检。"
        return False, "用户取消了管理员授权，未修改防火墙规则。"
    except Exception as e:
        return False, f"拉起防火墙授权失败: {e}"


def run_diagnostics(
    config: AppConfig,
    watcher: Optional[HdcOtpWatcher] = None,
    trust_store: Optional[DeviceTrustStore] = None,
) -> List[DiagnosticItem]:
    """Run non-blocking-friendly checks across LAN adapters, local server, firewall, crypto, and HDC."""
    items: List[DiagnosticItem] = []

    # 1. LAN Adapters & Virtual/TUN detection
    adapters = list_lan_adapters()
    best_ip = get_local_lan_ip(config.preferred_ip)
    phys = [a for a in adapters if not a.is_virtual]
    virts = [a for a in adapters if a.is_virtual]
    if phys:
        virt_note = f"（已自动忽略 {len(virts)} 个虚拟/VPN 网卡）" if virts else ""
        items.append(
            DiagnosticItem(
                name="局域网网卡",
                ok=True,
                summary=f"当前使用 {best_ip}{virt_note}",
                detail="、".join(a.label for a in adapters[:5]),
            )
        )
    else:
        items.append(
            DiagnosticItem(
                name="局域网网卡",
                ok=False,
                summary=f"未检测到物理局域网网卡（回退 {best_ip}）",
                detail="请确认电脑已连接家庭 Wi-Fi 或以太网，并在配对页确认所选网卡 IP。",
            )
        )

    # 2. Local HTTP service health
    try:
        req = urllib.request.Request(f"http://127.0.0.1:{config.port}/api/ping")
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(req, timeout=2.5) as resp:
            ok_http = resp.status == 200
        items.append(
            DiagnosticItem(
                name="本地接收服务",
                ok=ok_http,
                summary=f"TCP {config.port} 正常监听（{'运行中' if config.enabled else '已暂停接收'}）",
            )
        )
    except Exception as e:
        items.append(
            DiagnosticItem(
                name="本地接收服务",
                ok=False,
                summary=f"TCP {config.port} 未响应",
                detail=str(e),
            )
        )

    # 3. Windows Firewall inbound rules (TCP relay + UDP discovery)
    fw_tcp_ok, fw_tcp_msg = check_firewall_rule_exists(config.port, "TCP")
    fw_udp_ok, fw_udp_msg = check_firewall_rule_exists(DISCOVERY_PORT, "UDP")
    if fw_tcp_ok and fw_udp_ok:
        items.append(DiagnosticItem(name="Windows 防火墙", ok=True, summary=f"专用网络已放行 TCP {config.port} 与 UDP {DISCOVERY_PORT}"))
    else:
        items.append(
            DiagnosticItem(
                name="Windows 防火墙",
                ok=False,
                summary="缺少专用网络入站放行规则（手机可能无法连接）",
                detail=f"{fw_tcp_msg}；{fw_udp_msg}。可点击「放行防火墙」一键添加。",
            )
        )

    # 4. Security & Trust Store
    has_token = bool((config.token or "").strip())
    has_e2ee = bool((config.e2ee_key or "").strip())
    devs = trust_store.list_devices() if trust_store else []
    revoked = sum(1 for d in devs if d.revoked)
    items.append(
        DiagnosticItem(
            name="安全与加密",
            ok=has_token and has_e2ee,
            summary=f"AES-256-GCM 密钥就绪 · 已记录 {len(devs)} 台设备（撤销 {revoked} 台）",
            detail="强制加密模式已开启" if config.require_encryption else "鸿蒙 App 默认端到端加密，网页桥兼容模式已开启",
        )
    )

    # 5. Optional HDC wireless debugging status
    if watcher is not None:
        targets = watcher.list_targets()
        if targets:
            items.append(
                DiagnosticItem(
                    name="无线调试 HDC",
                    ok=True,
                    summary=f"已在线设备：{', '.join(targets)}",
                )
            )
        else:
            items.append(
                DiagnosticItem(
                    name="无线调试 HDC",
                    ok=True,
                    summary="未连接 HDC 设备（可选功能，不影响鸿蒙 App 正常使用）",
                    detail=f"当前 hdc 路径：{config.hdc_path}",
                )
            )

    return items
