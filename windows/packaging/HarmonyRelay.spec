# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller single-file spec for HarmonyRelay Windows client."""

from pathlib import Path
import ctypes
import os
import sys

ROOT = Path(SPECPATH).resolve().parent  # .../windows

# Windows 10/11 built-in system DLLs that must NEVER be bundled from third-party
# toolchains on PATH (e.g. Anaconda's legacy ucrtbase.dll / icuuc.dll / api-ms-win-*),
# otherwise Qt6Core.dll fails at runtime with ERROR_PROC_NOT_FOUND.
_OS_SYSTEM_DLL_PREFIXES = (
    "api-ms-win-",
    "ext-ms-win-",
    "icudt",
)
_OS_SYSTEM_DLL_NAMES = {
    "ucrtbase.dll",
    "icu.dll",
    "icuuc.dll",
    "icuin.dll",
}
_MSVC_RUNTIME_DLLS = {
    "vcruntime140.dll",
    "vcruntime140_1.dll",
    "msvcp140.dll",
    "msvcp140_1.dll",
    "msvcp140_2.dll",
}


def _file_version_tuple(path: str) -> tuple[int, int, int, int]:
    """Read Windows PE FileVersionInfo as a 4-int tuple for comparison."""
    if sys.platform != "win32" or not os.path.isfile(path):
        return (0, 0, 0, 0)
    try:
        ver_dll = ctypes.windll.version
        size = ver_dll.GetFileVersionInfoSizeW(path, None)
        if not size:
            return (0, 0, 0, 0)
        buf = ctypes.create_string_buffer(size)
        if not ver_dll.GetFileVersionInfoW(path, 0, size, buf):
            return (0, 0, 0, 0)
        ptr = ctypes.c_void_p()
        length = ctypes.c_uint()
        if not ver_dll.VerQueryValueW(buf, "\\", ctypes.byref(ptr), ctypes.byref(length)):
            return (0, 0, 0, 0)

        class _VS_FIXEDFILEINFO(ctypes.Structure):
            _fields_ = [
                ("dwSignature", ctypes.c_uint32),
                ("dwStrucVersion", ctypes.c_uint32),
                ("dwFileVersionMS", ctypes.c_uint32),
                ("dwFileVersionLS", ctypes.c_uint32),
            ]

        info = ctypes.cast(ptr, ctypes.POINTER(_VS_FIXEDFILEINFO)).contents
        return (
            (info.dwFileVersionMS >> 16) & 0xFFFF,
            info.dwFileVersionMS & 0xFFFF,
            (info.dwFileVersionLS >> 16) & 0xFFFF,
            info.dwFileVersionLS & 0xFFFF,
        )
    except Exception:
        return (0, 0, 0, 0)


def _sanitize_windows_binaries(binaries):
    """Strip conflicting OS system DLLs and unify MSVC CRT versions across the bundle."""
    best_crt: dict[str, tuple[tuple[int, int, int, int], str]] = {}
    for dest, src, kind in binaries:
        base = os.path.basename(dest).lower()
        if base in _MSVC_RUNTIME_DLLS and src:
            ver = _file_version_tuple(src)
            prev = best_crt.get(base)
            if prev is None or ver > prev[0]:
                best_crt[base] = (ver, src)

    cleaned = []
    for dest, src, kind in binaries:
        base = os.path.basename(dest).lower()
        if base in _OS_SYSTEM_DLL_NAMES or base.startswith(_OS_SYSTEM_DLL_PREFIXES):
            continue
        if base in best_crt:
            src = best_crt[base][1]
        cleaned.append((dest, src, kind))
    return cleaned

hiddenimports = [
    "uvicorn.logging",
    "uvicorn.loops",
    "uvicorn.loops.auto",
    "uvicorn.protocols",
    "uvicorn.protocols.http",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.http.h11_impl",
    "uvicorn.protocols.websockets",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespan",
    "uvicorn.lifespan.on",
    "multipart",
    "python_multipart",
    "PIL.Image",
    "cryptography.hazmat.primitives.ciphers.aead",
    "cryptography.exceptions",
]

excludes = [
    "tkinter",
    "unittest",
    "pytest",
    "PySide6.Qt3DCore",
    "PySide6.Qt3DRender",
    "PySide6.QtCharts",
    "PySide6.QtDataVisualization",
    "PySide6.QtDesigner",
    "PySide6.QtHelp",
    "PySide6.QtMultimedia",
    "PySide6.QtMultimediaWidgets",
    "PySide6.QtOpenGL",
    "PySide6.QtOpenGLWidgets",
    "PySide6.QtPdf",
    "PySide6.QtPdfWidgets",
    "PySide6.QtPositioning",
    "PySide6.QtPrintSupport",
    "PySide6.QtQml",
    "PySide6.QtQuick",
    "PySide6.QtQuickWidgets",
    "PySide6.QtSensors",
    "PySide6.QtSerialPort",
    "PySide6.QtSql",
    "PySide6.QtSvg",
    "PySide6.QtSvgWidgets",
    "PySide6.QtTest",
    "PySide6.QtUiTools",
    "PySide6.QtWebChannel",
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebEngineWidgets",
    "PySide6.QtWebSockets",
    "PySide6.QtXml",
]

a = Analysis(
    [str(ROOT / "app" / "main.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=[
        (str(ROOT / "app" / "web"), "app/web"),
        (str(ROOT / "app" / "assets"), "app/assets"),
    ],
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
    optimize=1,
)

a.binaries = _sanitize_windows_binaries(a.binaries)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="HarmonyRelay",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(ROOT / "app" / "assets" / "icon.ico"),
)
