# -*- coding: utf-8 -*-
"""
Intelligent Chinese/English SMS verification code (OTP) parser.
Strictly filters out normal messages, order IDs, years, phone numbers, dates, and money amounts;
only extracts digits syntactically bound to a verification-code cue (no loose arbitrary-number fallback).
Rules are mirrored 1:1 in harmonyos/entry/src/main/ets/model/OtpParser.ets and verified via tests/otp_cases.json.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

OTP_KEYWORDS = (
    "验证码",
    "校验码",
    "动态码",
    "动态密码",
    "确认码",
    "安全码",
    "登录码",
    "口令",
    "短信码",
    "一次性密码",
    "verification code",
    "verify code",
    "passcode",
    "security code",
    "one-time password",
    "auth code",
    "login code",
    "otp",
)

# Negative contexts around numbers that indicate NOT an OTP
_NON_OTP_PREFIX = re.compile(
    r"(?:订单号|订单|单号|编号|流水号|运单号|快递单号|尾号|手机号|手机|电话|客服|热线|金额|消费|支出|收入|余额|第|满|减|￥|\$)\s*[:：#]?\s*$"
)
_NON_OTP_SUFFIX = re.compile(
    r"^\s*(?:元|块|人民币|美元|USD|RMB|年|月|日|号|时|分|秒|%|折|GB|MB|KB|条|次|分钟|小时|期|份|件)"
)
_PHONE_LIKE = re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")
_URL_PATTERN = re.compile(r"https?://\S+", re.IGNORECASE)
_SIGN_BRACKET = re.compile(r"【([^【】]{1,24})】|\[([^\[\]]{1,24})\]")
_BANNER_SENDER = re.compile(r"^\s*([^\s|,，:：]{1,18})\s*\|\s*(?:验证码|短信|通知)")

# Detect HarmonyOS relative / calendar timestamps indicating stale messages (> 1 minute old)
_STALE_MINUTES = re.compile(r"(?<!\d)(\d+)\s*分钟前")
_STALE_OTHER = re.compile(r"(?:\d+\s*小时前|昨天|前天|\d+天前|\d{1,2}月\d{1,2}日|\d{4}[年/-]\d{1,2})")

# High-confidence syntactic patterns only — never cross sentence punctuation or grab arbitrary digits
_PATTERNS = [
    # CN forward: 验证码：123456 / 验证码为 884210 / 您的动态码是4829 / 验证码【123456】
    re.compile(
        r"(?:验证码|校验码|动态码|动态密码|确认码|安全码|登录码|短信码|一次性密码|口令)"
        r"[\s:：为是()（）\[\]【】「」《》\"“”'\-—]{0,8}([0-9]{4,8})(?![0-9])",
        re.IGNORECASE,
    ),
    # CN reverse: 123456 是您的微信登录验证码 / 884210（登录验证码）
    re.compile(
        r"(?<![0-9])([0-9]{4,8})[\s（(\[【]{0,3}"
        r"(?:(?:是您的|为您|为本次|是本次|用于)[^\s,，。！!？?；;0-9\n]{0,8}|"
        r"(?:登录|注册|验证|校验|动态|安全|短信|本次|手机)?)"
        r"(?:验证码|校验码|动态码|安全码|确认码)",
        re.IGNORECASE,
    ),
    # English forward: verification code is 123456 / OTP: 482910 / passcode - 510927
    re.compile(
        r"(?:verification\s*code|verify\s*code|security\s*code|passcode|auth\s*code|login\s*code|one-time\s*password|otp)"
        r"(?:\s*(?:is|:|-|#|–|—)\s*|\s+)([0-9]{4,8})(?![0-9])",
        re.IGNORECASE,
    ),
    # English reverse: 123456 is your GitHub verification code
    re.compile(
        r"(?<![0-9])([0-9]{4,8})\s+is\s+your\s+(?:[A-Za-z0-9_-]+\s+){0,2}"
        r"(?:verification|verify|security|login|one-time)\s*(?:code|password)",
        re.IGNORECASE,
    ),
    # HarmonyOS notification banner button text: 复制验证码 123456 / 复制 123456
    re.compile(r"复制(?:验证码)?\s*[:：]?\s*([0-9]{4,8})(?![0-9])"),
]


@dataclass
class OtpResult:
    code: str
    sender: str
    raw_text: str


def extract_sender(text: str) -> str:
    """Extract service/brand signature like 【支付宝】, [GitHub], or '海马云 | 验证码通知'."""
    m = _SIGN_BRACKET.search(text)
    if m:
        return (m.group(1) or m.group(2) or "").strip()
    bm = _BANNER_SENDER.search(text)
    if bm:
        return bm.group(1).strip()
    return "短信验证码"


def is_stale_message_text(text: str, max_age_minutes: int = 1) -> bool:
    """
    Return True if HarmonyOS UI text explicitly carries a timestamp older than max_age_minutes
    (e.g. '4分钟前', '40分钟前', '2小时前', '昨天', '12月17日').
    Fresh messages ('刚刚', '1分钟前', or no old timestamp) return False.
    """
    if not text:
        return False
    m = _STALE_MINUTES.search(text)
    if m:
        try:
            mins = int(m.group(1))
            if mins > max_age_minutes:
                return True
        except ValueError:
            pass
    if _STALE_OTHER.search(text):
        return True
    return False


def extract_otp(text: str, allow_bare_code: bool = False) -> Optional[OtpResult]:
    """
    Parse text and return OtpResult only if it contains a genuine verification code.
    Normal non-OTP messages, order reminders, and security notices return None.
    """
    if not text:
        return None
    cleaned = text.strip()
    if not cleaned:
        return None

    # If the user explicitly clicked "Copy verification code" in HarmonyOS,
    # the clipboard may hold ONLY the 4-8 digit bare code.
    if allow_bare_code and re.fullmatch(r"[0-9]{4,8}", cleaned):
        return OtpResult(code=cleaned, sender="鸿蒙复制码", raw_text=cleaned)

    lowered = cleaned.lower()
    has_keyword = any(kw in lowered for kw in OTP_KEYWORDS) or ("复制" in cleaned and "验证" in cleaned)
    if not has_keyword:
        return None

    # Strip URLs and 11-digit mobile numbers so they never get misread as codes
    sanitized = _URL_PATTERN.sub(" ", cleaned)
    sanitized = _PHONE_LIKE.sub(" ", sanitized)

    for pattern in _PATTERNS:
        for match in pattern.finditer(sanitized):
            code = match.group(1)
            start = match.start(1)
            end = match.end(1)
            before = sanitized[max(0, start - 12) : start]
            after = sanitized[end : end + 8]
            if _NON_OTP_PREFIX.search(before):
                continue
            if _NON_OTP_SUFFIX.match(after):
                continue
            # Filter obvious calendar years like 2026年 / 2026-12
            if len(code) == 4 and code.startswith(("19", "20")) and after.startswith(("年", "-", "/")):
                continue
            return OtpResult(
                code=code,
                sender=extract_sender(cleaned),
                raw_text=cleaned,
            )

    return None
