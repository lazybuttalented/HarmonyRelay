# -*- coding: utf-8 -*-
"""
Smart Windows LAN network adapter discovery and filtering.
Uses native iphlpapi.dll (GetAdaptersAddresses) to prefer physical Wi-Fi / Ethernet adapters
and filter out VPN/TUN (Clash, Mihomo, WireGuard, Tailscale), WSL, Hyper-V, VMware,
VirtualBox, Docker, Loopback, Link-Local, and Windows Mobile Hotspot SoftAP (192.168.137.1).
"""

from __future__ import annotations

import ctypes
import ipaddress
import socket
import sys
from ctypes import wintypes
from dataclasses import dataclass
from typing import List, Optional

IF_TYPE_ETHERNET_CSMACD = 6
IF_TYPE_IEEE80211 = 71
IF_OPER_STATUS_UP = 1

_VIRTUAL_KEYWORDS = (
    "vmware",
    "virtualbox",
    "vbox",
    "hyper-v",
    "vethernet",
    "wsl",
    "tailscale",
    "wireguard",
    "zerotier",
    "clash",
    "mihomo",
    "sing-box",
    "wintun",
    "tap-windows",
    "openvpn",
    "loopback",
    "docker",
    "bluetooth",
    "npcap",
    "meta",
    "tun",
    "utun",
    "sangfor",
    "easyconnect",
    "hamachi",
    "radmin",
    "virtual",
    "miniport",
    "teredo",
    "isatap",
    "km-test",
    "microsoft wi-fi direct",
)


@dataclass(frozen=True)
class LanAdapter:
    ip: str
    name: str
    description: str
    if_type: int
    has_gateway: bool
    is_virtual: bool
    score: int

    @property
    def label(self) -> str:
        kind = "Wi-Fi" if self.if_type == IF_TYPE_IEEE80211 else ("以太网" if self.if_type == IF_TYPE_ETHERNET_CSMACD else "其他")
        tag = "虚拟/VPN" if self.is_virtual else kind
        short_name = self.name[:18] if self.name else tag
        return f"{self.ip}  ({short_name} · {tag})"


def is_virtual_or_excluded_ip(ip_str: str, name: str = "", description: str = "") -> bool:
    """Return True if the IPv4 address or adapter metadata looks like a virtual/VPN/SoftAP interface."""
    try:
        ip = ipaddress.IPv4Address(ip_str)
    except ValueError:
        return True

    if ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_unspecified:
        return True
    # Windows ICS / Mobile Hotspot SoftAP default gateway
    if ip_str == "192.168.137.1":
        return True
    # Benchmark / Clash Fake-IP / TUN ranges (198.18.0.0/15)
    if ip in ipaddress.IPv4Network("198.18.0.0/15"):
        return True
    # Carrier-grade NAT / Tailscale / ZeroTier (100.64.0.0/10)
    if ip in ipaddress.IPv4Network("100.64.0.0/10"):
        return True

    haystack = f"{name} {description}".lower()
    for kw in _VIRTUAL_KEYWORDS:
        if kw in haystack:
            return True
    return False


def _score_adapter(ip_str: str, if_type: int, has_gateway: bool, is_virtual: bool) -> int:
    score = 0
    if not is_virtual:
        score += 100
    else:
        score -= 80
    if has_gateway:
        score += 40
    if if_type == IF_TYPE_IEEE80211:
        score += 30
    elif if_type == IF_TYPE_ETHERNET_CSMACD:
        score += 25
    # Prefer typical home-router private ranges (192.168.x.x > 10.x.x.x > 172.16-31.x.x)
    if ip_str.startswith("192.168."):
        score += 15
    elif ip_str.startswith("10."):
        score += 10
    elif ip_str.startswith("172."):
        score += 8
    return score


def _enumerate_windows_adapters() -> List[LanAdapter]:
    """Query active IPv4 adapters via Windows iphlpapi.GetAdaptersAddresses."""
    if sys.platform != "win32":
        return []

    AF_INET = 2
    GAA_FLAG_INCLUDE_GATEWAYS = 0x0080
    ERROR_BUFFER_OVERFLOW = 111
    ERROR_SUCCESS = 0

    class SOCKADDR_IN(ctypes.Structure):
        _fields_ = [
            ("sin_family", ctypes.c_ushort),
            ("sin_port", ctypes.c_ushort),
            ("sin_addr", ctypes.c_ubyte * 4),
            ("sin_zero", ctypes.c_char * 8),
        ]

    class SOCKET_ADDRESS(ctypes.Structure):
        _fields_ = [
            ("lpSockaddr", ctypes.c_void_p),
            ("iSockaddrLength", ctypes.c_int),
        ]

    class IP_ADAPTER_UNICAST_ADDRESS_LH(ctypes.Structure):
        pass

    IP_ADAPTER_UNICAST_ADDRESS_LH._fields_ = [
        ("Length", wintypes.ULONG),
        ("Flags", wintypes.DWORD),
        ("Next", ctypes.POINTER(IP_ADAPTER_UNICAST_ADDRESS_LH)),
        ("Address", SOCKET_ADDRESS),
    ]

    class IP_ADAPTER_GATEWAY_ADDRESS_LH(ctypes.Structure):
        pass

    IP_ADAPTER_GATEWAY_ADDRESS_LH._fields_ = [
        ("Length", wintypes.ULONG),
        ("Reserved", wintypes.DWORD),
        ("Next", ctypes.POINTER(IP_ADAPTER_GATEWAY_ADDRESS_LH)),
        ("Address", SOCKET_ADDRESS),
    ]

    class IP_ADAPTER_ADDRESSES_LH(ctypes.Structure):
        pass

    IP_ADAPTER_ADDRESSES_LH._fields_ = [
        ("Length", wintypes.ULONG),
        ("IfIndex", wintypes.DWORD),
        ("Next", ctypes.POINTER(IP_ADAPTER_ADDRESSES_LH)),
        ("AdapterName", ctypes.c_char_p),
        ("FirstUnicastAddress", ctypes.POINTER(IP_ADAPTER_UNICAST_ADDRESS_LH)),
        ("FirstAnycastAddress", ctypes.c_void_p),
        ("FirstMulticastAddress", ctypes.c_void_p),
        ("FirstDnsServerAddress", ctypes.c_void_p),
        ("DnsSuffix", wintypes.LPWSTR),
        ("Description", wintypes.LPWSTR),
        ("FriendlyName", wintypes.LPWSTR),
        ("PhysicalAddress", ctypes.c_ubyte * 8),
        ("PhysicalAddressLength", wintypes.DWORD),
        ("Flags", wintypes.DWORD),
        ("Mtu", wintypes.DWORD),
        ("IfType", wintypes.DWORD),
        ("OperStatus", ctypes.c_int),
        ("Ipv6IfIndex", wintypes.DWORD),
        ("ZoneIndices", wintypes.DWORD * 16),
        ("FirstPrefix", ctypes.c_void_p),
        ("TransmitLinkSpeed", ctypes.c_uint64),
        ("ReceiveLinkSpeed", ctypes.c_uint64),
        ("FirstWinsServerAddress", ctypes.c_void_p),
        ("FirstGatewayAddress", ctypes.POINTER(IP_ADAPTER_GATEWAY_ADDRESS_LH)),
    ]

    iphlpapi = ctypes.windll.iphlpapi
    iphlpapi.GetAdaptersAddresses.argtypes = [
        wintypes.ULONG,
        wintypes.ULONG,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.POINTER(wintypes.ULONG),
    ]
    iphlpapi.GetAdaptersAddresses.restype = wintypes.ULONG

    buf_len = wintypes.ULONG(32768)
    buf = ctypes.create_string_buffer(buf_len.value)
    ret = iphlpapi.GetAdaptersAddresses(AF_INET, GAA_FLAG_INCLUDE_GATEWAYS, None, buf, ctypes.byref(buf_len))
    if ret == ERROR_BUFFER_OVERFLOW:
        buf = ctypes.create_string_buffer(buf_len.value)
        ret = iphlpapi.GetAdaptersAddresses(AF_INET, GAA_FLAG_INCLUDE_GATEWAYS, None, buf, ctypes.byref(buf_len))
    if ret != ERROR_SUCCESS:
        return []

    results: List[LanAdapter] = []
    seen_ips: set[str] = set()
    node_ptr = ctypes.cast(buf, ctypes.POINTER(IP_ADAPTER_ADDRESSES_LH))

    while bool(node_ptr):
        node = node_ptr.contents
        if node.OperStatus == IF_OPER_STATUS_UP:
            name = node.FriendlyName or ""
            desc = node.Description or ""
            if_type = int(node.IfType)
            has_gw = bool(node.FirstGatewayAddress)

            uni_ptr = node.FirstUnicastAddress
            while bool(uni_ptr):
                uni = uni_ptr.contents
                if uni.Address.lpSockaddr:
                    sa = ctypes.cast(uni.Address.lpSockaddr, ctypes.POINTER(SOCKADDR_IN)).contents
                    if sa.sin_family == AF_INET:
                        ip_str = ".".join(str(b) for b in sa.sin_addr)
                        if ip_str not in seen_ips and not ip_str.startswith("127.") and not ip_str.startswith("169.254."):
                            seen_ips.add(ip_str)
                            is_virt = is_virtual_or_excluded_ip(ip_str, name, desc)
                            score = _score_adapter(ip_str, if_type, has_gw, is_virt)
                            results.append(
                                LanAdapter(
                                    ip=ip_str,
                                    name=name,
                                    description=desc,
                                    if_type=if_type,
                                    has_gateway=has_gw,
                                    is_virtual=is_virt,
                                    score=score,
                                )
                            )
                uni_ptr = uni.Next
        node_ptr = node.Next

    results.sort(key=lambda a: (-a.score, a.ip))
    return results


def _fallback_socket_adapters() -> List[LanAdapter]:
    seen: set[str] = set()
    out: List[LanAdapter] = []
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip_str = info[4][0]
            if ip_str in seen or ip_str.startswith("127.") or ip_str.startswith("169.254."):
                continue
            seen.add(ip_str)
            is_virt = is_virtual_or_excluded_ip(ip_str)
            out.append(
                LanAdapter(
                    ip=ip_str,
                    name="LAN",
                    description="",
                    if_type=0,
                    has_gateway=not is_virt,
                    is_virtual=is_virt,
                    score=_score_adapter(ip_str, 0, not is_virt, is_virt),
                )
            )
    except OSError:
        pass
    out.sort(key=lambda a: (-a.score, a.ip))
    return out


def list_lan_adapters() -> List[LanAdapter]:
    """Return active non-loopback IPv4 adapters sorted by LAN suitability (physical Wi-Fi/Ethernet first)."""
    try:
        adapters = _enumerate_windows_adapters()
        if adapters:
            return adapters
    except Exception:
        pass
    return _fallback_socket_adapters()


def get_best_lan_ip(preferred_ip: Optional[str] = None) -> str:
    """Return the user's preferred IP (if currently active) or the highest-ranked physical LAN IPv4 address."""
    adapters = list_lan_adapters()
    pref = (preferred_ip or "").strip()
    if pref:
        for ad in adapters:
            if ad.ip == pref:
                return ad.ip

    for ad in adapters:
        if not ad.is_virtual:
            return ad.ip
    if adapters:
        return adapters[0].ip

    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.168.1.1", 80))
            ip = s.getsockname()[0]
            if ip and not ip.startswith("127."):
                return ip
    except OSError:
        pass
    return "127.0.0.1"
