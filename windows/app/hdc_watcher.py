# -*- coding: utf-8 -*-
"""
Event-driven HarmonyOS NEXT HDC watcher (Wi-Fi / USB).
Zero-polling while idle: subscribes to lightweight `hdc hilog` SMS/notification triggers,
then reads the visible notification banner via non-intrusive `uitest dumpLayout`,
filters strictly for genuine OTP verification codes, and notifies the Windows popup.
"""

from __future__ import annotations

import datetime
import hashlib
import hmac
import json
import os
import re
import subprocess
import tempfile
import threading
import time
import uuid
from pathlib import Path
from typing import Callable, Optional

from .config import AppConfig, DATA_DIR
from .otp_parser import extract_otp, is_stale_message_text
from .storage import OtpRecord, RelayStore

SEEN_OTP_PATH = DATA_DIR / "seen_otps.json"
SEEN_TTL_SECONDS = 24 * 3600  # Remember handled OTPs for 24h across restarts
SEEN_DIGEST_PREFIX = "sha256:"

_SMS_TRIGGER_TOKENS = (
    "com.ohos.mms",
    "smartmmsservice",
    "SmsMmsDB",
    "sms_mms",
    "VerificationCode",
    "CommonVerificationCode",
    "ReceiveMms",
    "NotificationBanner",
)


_HILOG_TS_RE = re.compile(r"^\s*(\d{2})-(\d{2})\s+(\d{2}):(\d{2}):(\d{2})(?:\.(\d{1,6}))?")


def parse_hilog_timestamp(line: str, now_ts: Optional[float] = None) -> Optional[float]:
    """
    Parse OpenHarmony/HarmonyOS HiLog line timestamp ('MM-DD HH:MM:SS.mmm') into local epoch seconds.
    Handles year rollover (e.g. Dec 31 -> Jan 1) cleanly without clearing the device's global HiLog buffer.
    """
    m = _HILOG_TS_RE.match(line)
    if not m:
        return None
    ref = datetime.datetime.fromtimestamp(now_ts if now_ts is not None else time.time())
    month, day, hour, minute, second = (int(m.group(i)) for i in range(1, 6))
    frac = m.group(6) or "0"
    micro = int(frac.ljust(6, "0")[:6])
    for year_delta in (0, -1, 1):
        try:
            dt = datetime.datetime(ref.year + year_delta, month, day, hour, minute, second, micro)
        except ValueError:
            continue
        ts = dt.timestamp()
        if abs(ts - ref.timestamp()) <= 180 * 86400:
            return ts
    return None


class HdcOtpWatcher:
    def __init__(
        self,
        config: AppConfig,
        store: RelayStore,
        on_otp: Callable[[OtpRecord], None],
        on_status: Callable[[str], None],
        on_log: Callable[[str], None],
    ) -> None:
        self.config = config
        self.store = store
        self.on_otp = on_otp
        self.on_status = on_status
        self.on_log = on_log

        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._hilog_proc: Optional[subprocess.Popen] = None
        self._pending_timer: Optional[threading.Timer] = None
        self._timer_lock = threading.Lock()
        self._seen_codes: dict[str, float] = self._load_seen_codes()
        self._last_scan_ts: float = 0.0
        self._scan_lock = threading.Lock()
        self.active_target: str = ""

    def _code_digest(self, code: str) -> str:
        clean = (code or "").strip()
        secret = (
            self.config.e2ee_key
            or self.config.token
            or self.config.device_id
            or "harmonyrelay"
        ).encode("utf-8")
        digest = hmac.new(secret, f"hr-seen-otp-v1:{clean}".encode("utf-8"), hashlib.sha256).hexdigest()[:32]
        return f"{SEEN_DIGEST_PREFIX}{digest}"

    def _load_seen_codes(self) -> dict[str, float]:
        now = time.time()
        seen: dict[str, float] = {}
        migrated_legacy = False
        # Seed from persistent seen file (auto-migrating any legacy plaintext keys to one-way digests)
        if SEEN_OTP_PATH.is_file():
            try:
                raw = json.loads(SEEN_OTP_PATH.read_text(encoding="utf-8"))
                for key, ts in raw.items():
                    key_str = str(key)
                    if not key_str.startswith(SEEN_DIGEST_PREFIX):
                        migrated_legacy = True
                    if isinstance(ts, (int, float)) and now - ts < SEEN_TTL_SECONDS:
                        if key_str.startswith(SEEN_DIGEST_PREFIX):
                            seen[key_str] = max(seen.get(key_str, 0.0), float(ts))
                        else:
                            digest = self._code_digest(key_str)
                            seen[digest] = max(seen.get(digest, 0.0), float(ts))
            except Exception:
                pass
        # Also seed from recent OTP history so restarting the app NEVER re-pops old codes
        for rec in self.store.list_otps(100):
            if now - rec.created_at < SEEN_TTL_SECONDS:
                digest = self._code_digest(rec.code)
                seen[digest] = max(seen.get(digest, 0.0), rec.created_at)
        if migrated_legacy:
            self._write_seen_codes(seen)
        return seen

    def _write_seen_codes(self, data: dict[str, float]) -> None:
        try:
            SEEN_OTP_PATH.parent.mkdir(parents=True, exist_ok=True)
            payload = json.dumps(data, ensure_ascii=False, indent=2)
            tmp_path = SEEN_OTP_PATH.with_name(
                f".{SEEN_OTP_PATH.name}.{os.getpid()}.{threading.get_ident()}.tmp"
            )
            try:
                tmp_path.write_text(payload, encoding="utf-8")
                os.replace(tmp_path, SEEN_OTP_PATH)
            except Exception:
                tmp_path.unlink(missing_ok=True)
                raise
        except Exception:
            pass

    def _save_seen_codes(self) -> None:
        self._write_seen_codes(self._seen_codes)

    def _mark_seen(self, code: str) -> None:
        now = time.time()
        self._seen_codes = {k: ts for k, ts in self._seen_codes.items() if now - ts < SEEN_TTL_SECONDS}
        self._seen_codes[self._code_digest(code)] = now
        self._save_seen_codes()

    def _is_seen(self, code: str) -> bool:
        now = time.time()
        ts = self._seen_codes.get(self._code_digest(code))
        return ts is not None and (now - ts < SEEN_TTL_SECONDS)

    def _hdc_exe(self) -> str:
        return self.config.hdc_path or "hdc"

    def _run_hdc(self, args: list[str], target: Optional[str] = None, timeout: int = 12) -> tuple[bool, str]:
        cmd = [self._hdc_exe()]
        if target:
            cmd.extend(["-t", target])
        cmd.extend(args)
        try:
            creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            res = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                creationflags=creationflags,
            )
            out = (res.stdout or "").strip()
            err = (res.stderr or "").strip()
            if res.returncode == 0:
                return True, out
            return False, err or out
        except Exception as e:
            return False, str(e)

    def connect_wifi(self, address: str) -> tuple[bool, str]:
        addr = address.strip()
        if not addr or ":" not in addr:
            return False, "请输入有效的 IP:端口（如 192.168.1.100:37000）"
        ok, out = self._run_hdc(["tconn", addr], timeout=12)
        if ok and "fail" not in out.lower():
            self.config.wifi_target = addr
            self.config.save()
            self.on_log(f"Wi-Fi HDC 连接成功: {addr}")
            return True, f"已连接 {addr}"
        return False, f"连接失败: {out}"

    def list_targets(self) -> list[str]:
        ok, out = self._run_hdc(["list", "targets"], timeout=6)
        if not ok:
            return []
        targets = []
        for line in out.splitlines():
            clean = line.strip()
            if not clean or clean.lower() == "[empty]" or "unauthorized" in clean.lower():
                continue
            targets.append(clean.split()[0])
        return targets

    def resolve_target(self) -> str:
        targets = self.list_targets()
        if not targets and self.config.wifi_target:
            self._run_hdc(["tconn", self.config.wifi_target], timeout=8)
            targets = self.list_targets()
        if not targets:
            return ""
        # Prefer Wi-Fi target if configured and online
        if self.config.wifi_target and self.config.wifi_target in targets:
            return self.config.wifi_target
        for t in targets:
            if ":" in t:
                return t
        return targets[0]

    def _seed_screen_baseline(self, target: str) -> None:
        """Silently mark any OTPs already visible on phone screen at startup so old SMS never pop up."""
        with self._scan_lock:
            texts = self._dump_ui_texts(target)
            added = 0
            for text in texts:
                parsed = extract_otp(text, allow_bare_code=False)
                if parsed and not self._is_seen(parsed.code):
                    self._mark_seen(parsed.code)
                    added += 1
            if added:
                self.on_log(f"启动基线已静默忽略屏幕上原有的 {added} 条历史验证码")

    def _dump_ui_texts(self, target: str) -> list[str]:
        uid = uuid.uuid4().hex[:8]
        remote = f"/data/local/tmp/hr_ui_{uid}.json"
        local = os.path.join(tempfile.gettempdir(), f"hr_ui_{uid}.json")
        texts: list[str] = []
        try:
            ok, _ = self._run_hdc(["shell", "uitest", "dumpLayout", "-p", remote], target=target, timeout=12)
            if not ok:
                return []
            ok_recv, _ = self._run_hdc(["file", "recv", remote, local], target=target, timeout=12)
            if not ok_recv or not Path(local).is_file():
                return []
            raw = Path(local).read_text(encoding="utf-8", errors="replace")
            idx = raw.find("{")
            if idx == -1:
                return []
            root = json.loads(raw[idx:])

            def _walk(node):
                attrs = node.get("attributes") or {}
                for k in ("text", "description"):
                    val = str(attrs.get(k, "")).strip()
                    if val and len(val) >= 4:
                        texts.append(val)
                for child in node.get("children") or []:
                    _walk(child)

            _walk(root)
            return texts
        except Exception:
            return []
        finally:
            self._run_hdc(["shell", "rm", "-f", remote], target=target, timeout=5)
            try:
                Path(local).unlink(missing_ok=True)
            except OSError:
                pass

    def _is_auto_watch_active(self) -> bool:
        return (
            not self._stop_event.is_set()
            and self.config.enabled
            and self.config.hdc_watcher_enabled
        )

    def _cancel_pending_timer(self) -> None:
        with self._timer_lock:
            if self._pending_timer is not None:
                self._pending_timer.cancel()
                self._pending_timer = None

    def _schedule_delayed_scan(self, delay_sec: float = 0.7) -> None:
        if not self._is_auto_watch_active():
            return
        with self._timer_lock:
            if self._pending_timer is not None:
                self._pending_timer.cancel()
            timer = threading.Timer(delay_sec, self._run_delayed_scan)
            timer.daemon = True
            self._pending_timer = timer
            timer.start()

    def _run_delayed_scan(self) -> None:
        if not self._is_auto_watch_active():
            return
        self.scan_screen_for_otp(source="hdc_wifi", dedupe=True, require_fresh=True, check_enabled=True)

    def scan_screen_for_otp(
        self,
        source: str = "hdc_wifi",
        dedupe: bool = True,
        require_fresh: bool = True,
        check_enabled: bool = True,
    ) -> Optional[OtpRecord]:
        """Non-intrusively scan current visible screen / notification banner for a fresh verification code."""
        if check_enabled and not self._is_auto_watch_active():
            return None
        with self._scan_lock:
            if check_enabled and not self._is_auto_watch_active():
                return None
            target = self.active_target or self.resolve_target()
            if not target:
                return None
            texts = self._dump_ui_texts(target)
            if check_enabled and not self._is_auto_watch_active():
                return None
            for text in texts:
                if require_fresh and is_stale_message_text(text, max_age_minutes=1):
                    continue
                parsed = extract_otp(text, allow_bare_code=False)
                if parsed:
                    if dedupe and self._is_seen(parsed.code):
                        continue
                    # Re-check pause state right before committing & firing popup
                    if check_enabled and not self._is_auto_watch_active():
                        return None
                    self._mark_seen(parsed.code)
                    rec = self.store.add_otp(
                        code=parsed.code,
                        sender=parsed.sender,
                        raw_text=parsed.raw_text,
                        source=source,
                    )
                    self.on_log(f"自动捕获新验证码 [{rec.sender}]: {rec.code}")
                    self.on_otp(rec)
                    return rec
            return None

    def manual_pull_latest_otp(self) -> tuple[bool, str]:
        """User-triggered manual pull: inspects current screen or Messages list (ignores freshness)."""
        target = self.active_target or self.resolve_target()
        if not target:
            return False, "未检测到已连接的鸿蒙设备（请先连接 USB 或局域网 Wi-Fi 无线调试）"
        rec = self.scan_screen_for_otp(
            source="manual_pull", dedupe=False, require_fresh=False, check_enabled=False
        )
        if rec:
            return True, f"已捕获验证码：{rec.code}（{rec.sender}）"
        self._run_hdc(["shell", "aa", "start", "-b", "com.ohos.mms", "-a", "com.ohos.mms.MainAbility"], target=target, timeout=10)
        time.sleep(1.2)
        rec = self.scan_screen_for_otp(
            source="manual_pull", dedupe=False, require_fresh=False, check_enabled=False
        )
        if rec:
            return True, f"已从短信列表读取验证码：{rec.code}（{rec.sender}）"
        return False, "当前短信顶部未检测到验证码（普通短信已自动过滤）"

    def _watch_loop(self) -> None:
        while not self._stop_event.is_set():
            if not self.config.enabled or not self.config.hdc_watcher_enabled:
                self.on_status("监听已暂停")
                self._stop_event.wait(2.0)
                continue

            target = self.resolve_target()
            if not target:
                self.active_target = ""
                self.on_status("等待鸿蒙设备连接 (USB / Wi-Fi)")
                self._stop_event.wait(5.0)
                continue

            self.active_target = target
            mode_label = "Wi-Fi 无线" if ":" in target else "USB 有线"
            self.on_status(f"已连接 ({mode_label}: {target}) · 事件监听中")
            self.on_log(f"HDC 事件监听已就绪: {target}")

            # Baseline existing screen codes silently so stale SMS already open won't trigger popups
            self._seed_screen_baseline(target)

            # Never clear the phone's global HiLog ring buffer (`hilog -r`); instead filter
            # buffered lines locally by comparing HiLog line timestamps against stream_start_ts.
            stream_start_ts = time.time()
            cmd = [self._hdc_exe(), "-t", target, "shell", "hilog"]
            try:
                creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
                self._hilog_proc = subprocess.Popen(
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,  # Discard stderr so an unread pipe buffer cannot block hdc
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    creationflags=creationflags,
                )
                assert self._hilog_proc.stdout is not None
                for line in self._hilog_proc.stdout:
                    if not self._is_auto_watch_active():
                        self._cancel_pending_timer()
                        break
                    if not any(tok in line for tok in _SMS_TRIGGER_TOKENS):
                        continue
                    now = time.time()
                    line_ts = parse_hilog_timestamp(line, now_ts=now)
                    if line_ts is not None:
                        if line_ts < stream_start_ts - 2.0:
                            continue
                    elif now - stream_start_ts < 0.8:
                        # Skip unparseable lines during initial buffered burst
                        continue
                    if now - self._last_scan_ts >= 2.0:
                        self._last_scan_ts = now
                        # Brief delay to let HarmonyOS notification banner finish rendering
                        self._schedule_delayed_scan(0.7)
            except Exception as e:
                self.on_log(f"HDC 日志流中断: {e}")
            finally:
                self._cancel_pending_timer()
                self._terminate_hilog()

            if not self._stop_event.is_set():
                self._stop_event.wait(3.0)

    def _terminate_hilog(self) -> None:
        if self._hilog_proc:
            try:
                if self._hilog_proc.stdout:
                    self._hilog_proc.stdout.close()
            except Exception:
                pass
            try:
                self._hilog_proc.terminate()
                self._hilog_proc.wait(timeout=2)
            except Exception:
                try:
                    self._hilog_proc.kill()
                    self._hilog_proc.wait(timeout=1)
                except Exception:
                    pass
            self._hilog_proc = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._watch_loop, daemon=True, name="HarmonyRelay-HDC")
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        self._cancel_pending_timer()
        self._terminate_hilog()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.5)
        self._thread = None

    def handle_system_resume(self) -> None:
        """
        Called after Windows wakes from sleep/hibernate: tears down any zombie hilog pipe
        and attempts Wi-Fi HDC reconnection in a daemon thread so the watcher loop recovers seamlessly.
        """
        self._cancel_pending_timer()
        self._terminate_hilog()
        if not self._is_auto_watch_active():
            return
        if self.config.wifi_target:
            def _reconn() -> None:
                self._run_hdc(["tconn", self.config.wifi_target], timeout=10)
            threading.Thread(target=_reconn, daemon=True, name="HarmonyRelay-HDC-Resume").start()
        self.on_log("检测到系统休眠唤醒，已自动重置 HDC 事件监听")
