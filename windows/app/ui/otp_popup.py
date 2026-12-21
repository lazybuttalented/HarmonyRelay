# -*- coding: utf-8 -*-
"""
Minimalist Frosted-Glass Capsule OTP Popup (Claude Warm Acrylic):
- Shows ONLY: [Terracotta Dot + Sender (Microsoft YaHei UI 黑体)] | [Verification Code Digits]
- Real Windows Acrylic blur-behind clipped to an exact pill capsule
- Left-click anywhere copies immediately, shows "✓ 已复制", and auto-dismisses cleanly after 2 seconds
- Right-click dismisses immediately; never steals keyboard focus
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes

from PySide6.QtCore import QEasingCurve, QPoint, QPropertyAnimation, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QCursor, QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QApplication, QWidget

from ..storage import OtpRecord

ACCENT_ENABLE_ACRYLICBLURBEHIND = 4
WCA_ACCENT_POLICY = 19


class _ACCENT_POLICY(ctypes.Structure):
    _fields_ = [
        ("AccentState", ctypes.c_int),
        ("AccentFlags", ctypes.c_int),
        ("GradientColor", ctypes.c_uint32),
        ("AnimationId", ctypes.c_int),
    ]


class _WINDOWCOMPOSITIONATTRIBDATA(ctypes.Structure):
    _fields_ = [
        ("Attribute", ctypes.c_int),
        ("Data", ctypes.c_void_p),
        ("SizeOfData", ctypes.c_size_t),
    ]


def _apply_acrylic_capsule(hwnd: int, width: int, height: int, dark: bool) -> None:
    try:
        gdi32 = ctypes.windll.gdi32
        user32 = ctypes.windll.user32

        rgn = gdi32.CreateRoundRectRgn(0, 0, width + 1, height + 1, height, height)
        user32.SetWindowRgn(hwnd, rgn, True)

        # Warm alabaster frosted glass (Light) / warm charcoal frosted glass (Dark), ABGR format
        tint_abgr = 0xAA1B1E22 if dark else 0xB8F5F9FA
        accent = _ACCENT_POLICY()
        accent.AccentState = ACCENT_ENABLE_ACRYLICBLURBEHIND
        accent.AccentFlags = 2
        accent.GradientColor = tint_abgr
        accent.AnimationId = 0

        data = _WINDOWCOMPOSITIONATTRIBDATA()
        data.Attribute = WCA_ACCENT_POLICY
        data.Data = ctypes.byref(accent)
        data.SizeOfData = ctypes.sizeof(accent)

        user32.SetWindowCompositionAttribute(wintypes.HWND(hwnd), ctypes.byref(data))
    except Exception:
        pass


class OtpPopupBar(QWidget):
    code_copied = Signal(str)

    CAPSULE_HEIGHT = 48

    def __init__(self, duration_sec: int = 25, is_dark: bool = False) -> None:
        super().__init__(
            None,
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowDoesNotAcceptFocus,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))

        self._is_dark = is_dark
        self._duration_ms = max(5, duration_sec) * 1000
        self._sender = ""
        self._code = ""
        self._copied = False
        self._hovered = False
        self._pos_anim: QPropertyAnimation | None = None
        self._fade_anim: QPropertyAnimation | None = None

        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self.dismiss)

        self._post_copy_timer = QTimer(self)
        self._post_copy_timer.setSingleShot(True)
        self._post_copy_timer.timeout.connect(self.dismiss)

        # Explicit Chinese sans-serif (黑体: Microsoft YaHei UI) — never falls back to SimSun 宋体
        self._sender_font = QFont("Microsoft YaHei UI", 10, QFont.Weight.DemiBold)
        self._code_font = QFont("Consolas", 15, QFont.Weight.Bold)
        self._code_font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 2.2)
        self._copied_font = QFont("Microsoft YaHei UI", 11, QFont.Weight.Bold)

    def set_dark_mode(self, is_dark: bool) -> None:
        self._is_dark = is_dark
        if self.isVisible():
            dpr = self.devicePixelRatioF()
            _apply_acrylic_capsule(int(self.winId()), int(self.width() * dpr), int(self.height() * dpr), self._is_dark)
            self.update()

    def _compute_size(self) -> tuple[int, int]:
        fm_s = QFontMetrics(self._sender_font)
        fm_c = QFontMetrics(self._code_font)
        fm_ok = QFontMetrics(self._copied_font)
        w_sender = fm_s.horizontalAdvance(self._sender or "验证码")
        w_right = max(fm_c.horizontalAdvance(self._code), fm_ok.horizontalAdvance("✓ 已复制"))
        total_w = max(210, min(420, int(18 + 8 + 10 + w_sender + 26 + w_right + 22)))
        return total_w, self.CAPSULE_HEIGHT

    def show_otp(self, record: OtpRecord, duration_sec: int = 25, auto_copied: bool = False) -> None:
        self._hide_timer.stop()
        self._post_copy_timer.stop()
        if self._fade_anim:
            self._fade_anim.stop()

        self._sender = (record.sender or "验证码").strip()[:12]
        self._code = record.code.strip()
        self._copied = auto_copied
        self._duration_ms = max(5, duration_sec) * 1000

        w, h = self._compute_size()
        self.setFixedSize(w, h)
        self.setWindowOpacity(1.0)

        screen = QApplication.screenAt(QCursor.pos()) or QApplication.primaryScreen()
        if screen:
            geo = screen.availableGeometry()
            target_x = geo.x() + (geo.width() - w) // 2
            target_y = geo.y() + geo.height() - h - 22
            start_y = target_y + 18

            self.move(target_x, start_y)
            self.show()
            self.raise_()

            dpr = screen.devicePixelRatio()
            _apply_acrylic_capsule(int(self.winId()), int(w * dpr), int(h * dpr), self._is_dark)

            self._pos_anim = QPropertyAnimation(self, b"pos", self)
            self._pos_anim.setDuration(220)
            self._pos_anim.setStartValue(QPoint(target_x, start_y))
            self._pos_anim.setEndValue(QPoint(target_x, target_y))
            self._pos_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
            self._pos_anim.start()
        else:
            self.show()

        self.update()
        self._hide_timer.start(self._duration_ms)

    def enterEvent(self, event) -> None:
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.RightButton:
            self.dismiss()
            return
        if event.button() == Qt.MouseButton.LeftButton and self._code:
            QApplication.clipboard().setText(self._code)
            self.code_copied.emit(self._code)
            self._copied = True
            self._hide_timer.stop()
            self.update()
            # Automatically fade away cleanly 1.5 seconds after click-to-copy
            self._post_copy_timer.start(1500)

    def dismiss(self) -> None:
        self._hide_timer.stop()
        self._post_copy_timer.stop()
        if not self.isVisible():
            return
        self._fade_anim = QPropertyAnimation(self, b"windowOpacity", self)
        self._fade_anim.setDuration(180)
        self._fade_anim.setStartValue(self.windowOpacity())
        self._fade_anim.setEndValue(0.0)
        self._fade_anim.finished.connect(self._finish_hide)
        self._fade_anim.start()

    def _finish_hide(self) -> None:
        self.hide()
        self.setWindowOpacity(1.0)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)

        w, h = float(self.width()), float(self.height())
        r = h / 2.0

        if self._is_dark:
            fill = QColor(32, 30, 27, 178 if not self._hovered else 208)
            rim = QColor(217, 119, 87, 110 if self._hovered else 64)
            sender_color = QColor("#E2DDD2")
            divider_color = QColor(245, 243, 238, 40)
            code_color = QColor("#5BB583") if self._copied else QColor("#F5F3EE")
            dot_color = QColor("#5BB583") if self._copied else QColor("#D97757")
        else:
            fill = QColor(250, 249, 245, 182 if not self._hovered else 214)
            rim = QColor(217, 119, 87, 96 if self._hovered else 54)
            sender_color = QColor("#4A4640")
            divider_color = QColor(20, 20, 19, 34)
            code_color = QColor("#3F8E62") if self._copied else QColor("#C6613F")
            dot_color = QColor("#3F8E62") if self._copied else QColor("#D97757")

        p.setBrush(fill)
        p.setPen(QPen(rim, 1.2))
        p.drawRoundedRect(QRectF(0.6, 0.6, w - 1.2, h - 1.2), r - 0.6, r - 0.6)

        # Warm terracotta / sage status dot
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(dot_color)
        p.drawEllipse(QRectF(18, (h - 8) / 2.0, 8, 8))

        # Sender label in clean Microsoft YaHei UI (黑体)
        p.setFont(self._sender_font)
        p.setPen(sender_color)
        fm_s = QFontMetrics(self._sender_font)
        s_w = fm_s.horizontalAdvance(self._sender)
        x_sender = 35
        p.drawText(
            QRectF(x_sender, 0, s_w + 4, h),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            self._sender,
        )

        # Subtle vertical divider
        x_div = x_sender + s_w + 13
        p.setPen(QPen(divider_color, 1.0))
        p.drawLine(int(x_div), int(h * 0.30), int(x_div), int(h * 0.70))

        # Right side: OTP digits or "✓ 已复制" (also in 黑体!)
        p.setPen(code_color)
        if self._copied:
            p.setFont(self._copied_font)
            right_text = "✓ 已复制"
        else:
            p.setFont(self._code_font)
            right_text = self._code

        p.drawText(
            QRectF(x_div + 13, 0, w - (x_div + 26), h),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            right_text,
        )
        p.end()
