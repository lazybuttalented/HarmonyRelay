# -*- coding: utf-8 -*-
"""Windows startup registration via HKCU Run registry key."""

from __future__ import annotations

import sys
import winreg
from pathlib import Path

RUN_KEY_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
APP_VALUE_NAME = "HarmonyRelay"


def _build_launch_command() -> str:
    """Build silent startup command using pythonw.exe (no console window)."""
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}" --minimized'
    python_exe = Path(sys.executable)
    pythonw = python_exe.with_name("pythonw.exe")
    exe = str(pythonw if pythonw.is_file() else python_exe)
    main_py = Path(__file__).resolve().parent / "main.py"
    return f'"{exe}" "{main_py}" --minimized'


def is_autostart_enabled() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY_PATH, 0, winreg.KEY_READ) as key:
            val, _ = winreg.QueryValueEx(key, APP_VALUE_NAME)
            return bool(val)
    except FileNotFoundError:
        return False
    except OSError:
        return False


def set_autostart(enabled: bool) -> tuple[bool, str]:
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            RUN_KEY_PATH,
            0,
            winreg.KEY_SET_VALUE,
        ) as key:
            if enabled:
                cmd = _build_launch_command()
                winreg.SetValueEx(key, APP_VALUE_NAME, 0, winreg.REG_SZ, cmd)
                return True, f"已开启开机自启: {cmd}"
            else:
                try:
                    winreg.DeleteValue(key, APP_VALUE_NAME)
                except FileNotFoundError:
                    pass
                return True, "已关闭开机自启"
    except OSError as e:
        return False, f"设置开机自启失败: {e}"
