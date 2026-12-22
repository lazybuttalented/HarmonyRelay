# -*- coding: utf-8 -*-
"""
Claude Warm Editorial Design System for HarmonyRelay Windows:
- Terracotta accent (#D97757), warm parchment light canvas (#FAF9F5), warm charcoal dark mode (#191917)
- Clean Chinese sans-serif (Microsoft YaHei UI / SimHei) — zero Songti fallback
- Crisp geometric QPainter vector icons, smooth pill ToggleSwitch, and slim Left NavRailButton
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from PySide6.QtCore import Property, QEasingCurve, QPointF, QPropertyAnimation, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QCursor,
    QFont,
    QFontMetrics,
    QIcon,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

UI_FONT_FAMILY = "Microsoft YaHei UI"


@dataclass(frozen=True)
class ThemeTokens:
    is_dark: bool
    brand: str
    brand_hover: str
    brand_soft: str
    canvas: str
    surface: str
    rail_bg: str
    divider: str
    border_subtle: str
    input_bg: str
    hover_fill: str
    text_primary: str
    text_secondary: str
    text_muted: str
    success: str
    toggle_off: str


LIGHT_THEME = ThemeTokens(
    is_dark=False,
    brand="#D97757",
    brand_hover="#C6613F",
    brand_soft="#F6E7DF",
    canvas="#FAF9F5",
    surface="#FFFFFF",
    rail_bg="#F3F1EA",
    divider="#E8E4DA",
    border_subtle="#E2DDD2",
    input_bg="#F2EFE8",
    hover_fill="#EBE7DE",
    text_primary="#141413",
    text_secondary="#6B655D",
    text_muted="#9B948A",
    success="#3F8E62",
    toggle_off="#CFCAC0",
)

DARK_THEME = ThemeTokens(
    is_dark=True,
    brand="#D97757",
    brand_hover="#E5896B",
    brand_soft="#3A2922",
    canvas="#191917",
    surface="#242320",
    rail_bg="#1F1E1B",
    divider="#302E29",
    border_subtle="#383630",
    input_bg="#2C2B27",
    hover_fill="#33312C",
    text_primary="#F5F3EE",
    text_secondary="#B2ACA2",
    text_muted="#807A71",
    success="#5BB583",
    toggle_off="#47443D",
)


def get_theme(mode: str) -> ThemeTokens:
    return DARK_THEME if str(mode).lower() == "dark" else LIGHT_THEME


def build_app_qss(t: ThemeTokens) -> str:
    return f"""
    QWidget {{
        font-family: "Microsoft YaHei UI", "Microsoft YaHei", "SimHei", "Segoe UI", sans-serif;
        color: {t.text_primary};
        font-size: 13px;
    }}
    QFrame#RootFrame {{
        background-color: {t.canvas};
        border: 1px solid {t.border_subtle};
        border-radius: 12px;
    }}
    QFrame#TopHeader {{
        background-color: {t.rail_bg};
        border-top-left-radius: 11px;
        border-top-right-radius: 11px;
        border-bottom: 1px solid {t.divider};
    }}
    QFrame#SideRail {{
        background-color: {t.rail_bg};
        border-bottom-left-radius: 11px;
        border-right: 1px solid {t.divider};
    }}
    QFrame#StatusPill {{
        background-color: {t.surface};
        border: 1px solid {t.border_subtle};
        border-radius: 13px;
    }}
    QLabel#BadgePill {{
        background-color: {t.brand_soft};
        color: {t.brand};
        border-radius: 5px;
        padding: 2px 7px;
        font-size: 10.5px;
        font-weight: 600;
    }}
    QFrame#Card {{
        background-color: {t.surface};
        border: 1px solid {t.border_subtle};
        border-radius: 12px;
    }}
    QFrame#HubItemCard {{
        background-color: {t.surface};
        border: 1px solid {t.border_subtle};
        border-radius: 11px;
    }}
    QFrame#HubItemCard:hover {{
        border: 1px solid {t.brand};
    }}
    QFrame#FooterBar {{
        background-color: {t.rail_bg};
        border-bottom-right-radius: 11px;
        border-top: 1px solid {t.divider};
    }}
    QLineEdit, QTextEdit, QSpinBox {{
        background-color: {t.input_bg};
        color: {t.text_primary};
        border: 1px solid transparent;
        border-radius: 8px;
        padding: 7px 11px;
        selection-background-color: {t.brand};
        selection-color: #FFFFFF;
    }}
    QLineEdit:focus, QTextEdit:focus, QSpinBox:focus {{
        border: 1px solid {t.brand};
        background-color: {t.surface};
    }}
    QPushButton#PrimaryBtn {{
        background-color: {t.brand};
        color: #FFFFFF;
        border: none;
        border-radius: 8px;
        padding: 7px 14px;
        font-weight: 600;
    }}
    QPushButton#PrimaryBtn:hover {{
        background-color: {t.brand_hover};
    }}
    QPushButton#SoftBtn {{
        background-color: {t.brand_soft};
        color: {t.brand};
        border: none;
        border-radius: 8px;
        padding: 7px 13px;
        font-weight: 600;
    }}
    QPushButton#SoftBtn:hover {{
        background-color: {t.brand};
        color: #FFFFFF;
    }}
    QPushButton#OutlineBtn {{
        background-color: {t.surface};
        color: {t.text_primary};
        border: 1px solid {t.border_subtle};
        border-radius: 8px;
        padding: 6px 13px;
        font-weight: 500;
    }}
    QPushButton#OutlineBtn:hover {{
        background-color: {t.hover_fill};
        border: 1px solid {t.brand};
    }}
    QPushButton#GhostBtn {{
        background-color: transparent;
        color: {t.text_secondary};
        border: none;
        border-radius: 7px;
        padding: 6px 10px;
        font-size: 12.5px;
    }}
    QPushButton#GhostBtn:hover {{
        background-color: {t.hover_fill};
        color: {t.text_primary};
    }}
    QPushButton#DangerGhostBtn, QPushButton#DangerBtn {{
        background-color: transparent;
        color: #D14949;
        border: 1px solid rgba(209, 73, 73, 0.28);
        border-radius: 8px;
        padding: 5px 11px;
        font-weight: 500;
    }}
    QPushButton#DangerGhostBtn:hover, QPushButton#DangerBtn:hover {{
        background-color: rgba(209, 73, 73, 0.10);
    }}
    QComboBox {{
        background-color: {t.input_bg};
        color: {t.text_primary};
        border: 1px solid {t.border_subtle};
        border-radius: 8px;
        padding: 5px 10px;
        font-size: 12px;
    }}
    QComboBox:hover, QComboBox:focus {{
        border-color: {t.brand};
    }}
    QComboBox::drop-down {{
        border: none;
        width: 22px;
    }}
    QComboBox QAbstractItemView {{
        background-color: {t.surface};
        color: {t.text_primary};
        border: 1px solid {t.border_subtle};
        selection-background-color: {t.brand_soft};
        selection-color: {t.brand};
        outline: 0;
    }}
    QPushButton#SegBtn {{
        background-color: transparent;
        color: {t.text_secondary};
        border: none;
        border-radius: 7px;
        padding: 6px 16px;
        font-weight: 500;
    }}
    QPushButton#SegBtn[active="true"] {{
        background-color: {t.surface};
        color: {t.brand};
        font-weight: 700;
    }}
    QPushButton#WinCtrlBtn {{
        background: transparent;
        border: none;
        border-radius: 6px;
        min-width: 32px;
        min-height: 30px;
        max-width: 32px;
        max-height: 30px;
    }}
    QPushButton#WinCtrlBtn:hover {{
        background-color: {t.hover_fill};
    }}
    QPushButton#WinCloseBtn {{
        background: transparent;
        border: none;
        border-radius: 6px;
        min-width: 32px;
        min-height: 30px;
        max-width: 32px;
        max-height: 30px;
    }}
    QPushButton#WinCloseBtn:hover {{
        background-color: #D14949;
    }}
    QScrollArea {{
        background: transparent;
        border: none;
    }}
    QScrollArea > QWidget > QWidget {{
        background: transparent;
    }}
    QScrollBar:vertical {{
        background: transparent;
        border: none;
        width: 8px;
        margin: 4px 1px 4px 1px;
    }}
    QScrollBar::handle:vertical {{
        background: {t.border_subtle};
        border: none;
        border-radius: 3px;
        min-height: 32px;
    }}
    QScrollBar::handle:vertical:hover {{
        background: {t.brand};
    }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
        height: 0px;
        width: 0px;
        border: none;
        background: transparent;
    }}
    QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
        background: transparent;
        border: none;
    }}
    QScrollBar:horizontal {{
        background: transparent;
        border: none;
        height: 8px;
        margin: 1px 4px 1px 4px;
    }}
    QScrollBar::handle:horizontal {{
        background: {t.border_subtle};
        border: none;
        border-radius: 3px;
        min-width: 32px;
    }}
    QScrollBar::handle:horizontal:hover {{
        background: {t.brand};
    }}
    QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
        height: 0px;
        width: 0px;
        border: none;
        background: transparent;
    }}
    QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{
        background: transparent;
        border: none;
    }}
    QScrollBar::handle:vertical:hover {{
        background: {t.text_muted};
    }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
        height: 0px;
    }}
    """


def make_brand_logo_pixmap(size: int = 32) -> QPixmap:
    """HarmonyRelay D1 emblem: HarmonyOS 4-arc ring fused with opposing horizontal relay arrows on warm terracotta."""
    dpr = 2
    px = QPixmap(size * dpr, size * dpr)
    px.setDevicePixelRatio(dpr)
    px.fill(Qt.GlobalColor.transparent)
    p = QPainter(px)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)

    s = float(size)
    cx = cy = s * 0.5
    grad = QLinearGradient(0, 0, s, s)
    grad.setColorAt(0.0, QColor("#E58B6B"))
    grad.setColorAt(0.55, QColor("#D97757"))
    grad.setColorAt(1.0, QColor("#BE5B3B"))
    p.setBrush(QBrush(grad))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawRoundedRect(QRectF(0, 0, s, s), s * 0.27, s * 0.27)

    ring_margin = s * 0.165
    R = (s - 2 * ring_margin) / 2.0
    ring_rect = QRectF(ring_margin, ring_margin, 2 * R, 2 * R)
    stroke_w = max(1.5, s * 0.070)
    span_deg = 64.0
    gap_half = (90.0 - span_deg) / 2.0  # 13 deg

    pen = QPen(QColor("#FAF9F5"), stroke_w, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)

    # Pure NW & SE arcs
    for q in (90.0, 270.0):
        p.drawArc(ring_rect, int((q + gap_half) * 16), int(span_deg * 16))

    # Upper horizontal shaft fused seamlessly into NE arc (big -> arrow)
    ang_rad = math.radians(gap_half)
    ne_x = cx + R * math.cos(ang_rad)
    ne_y = cy - R * math.sin(ang_rad)
    upper = QPainterPath()
    upper.moveTo(cx - R * 0.56, ne_y)
    upper.lineTo(ne_x, ne_y)
    upper.arcTo(ring_rect, gap_half, span_deg)
    p.drawPath(upper)

    # Lower horizontal shaft fused seamlessly into SW arc (big <- arrow)
    sw_x = cx - R * math.cos(ang_rad)
    sw_y = cy + R * math.sin(ang_rad)
    lower = QPainterPath()
    lower.moveTo(cx + R * 0.56, sw_y)
    lower.lineTo(sw_x, sw_y)
    lower.arcTo(ring_rect, 180.0 + gap_half, span_deg)
    p.drawPath(lower)

    p.end()
    return px


def make_vector_icon(name: str, color: str, size: int = 18) -> QIcon:
    """Crisp geometric line icons."""
    dpr = 2
    px = QPixmap(size * dpr, size * dpr)
    px.setDevicePixelRatio(dpr)
    px.fill(Qt.GlobalColor.transparent)
    p = QPainter(px)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(QColor(color), 1.65, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)

    s = float(size)
    if name == "hub":
        g = s * 0.14
        w = s * 0.31
        for row in (g, s - g - w):
            for col in (g, s - g - w):
                p.drawRoundedRect(QRectF(col, row, w, w), 2.3, 2.3)
    elif name == "otp":
        path = QPainterPath()
        path.moveTo(s * 0.5, s * 0.12)
        path.lineTo(s * 0.84, s * 0.25)
        path.lineTo(s * 0.84, s * 0.52)
        path.cubicTo(s * 0.84, s * 0.73, s * 0.68, s * 0.84, s * 0.5, s * 0.90)
        path.cubicTo(s * 0.32, s * 0.84, s * 0.16, s * 0.73, s * 0.16, s * 0.52)
        path.lineTo(s * 0.16, s * 0.25)
        path.closeSubpath()
        p.drawPath(path)
        p.drawLine(QPointF(s * 0.38, s * 0.52), QPointF(s * 0.47, s * 0.61))
        p.drawLine(QPointF(s * 0.47, s * 0.61), QPointF(s * 0.64, s * 0.42))
    elif name == "device":
        p.drawRoundedRect(QRectF(s * 0.25, s * 0.13, s * 0.50, s * 0.74), 3.0, 3.0)
        p.drawLine(QPointF(s * 0.43, s * 0.76), QPointF(s * 0.57, s * 0.76))
    elif name == "settings":
        p.drawEllipse(QRectF(s * 0.33, s * 0.33, s * 0.34, s * 0.34))
        cx, cy = s * 0.5, s * 0.5
        for i in range(8):
            ang = i * math.pi / 4.0
            p.drawLine(
                QPointF(cx + math.cos(ang) * s * 0.28, cy + math.sin(ang) * s * 0.28),
                QPointF(cx + math.cos(ang) * s * 0.40, cy + math.sin(ang) * s * 0.40),
            )
    elif name == "refresh":
        p.drawArc(QRectF(s * 0.18, s * 0.18, s * 0.64, s * 0.64), 35 * 16, 290 * 16)
        p.drawLine(QPointF(s * 0.78, s * 0.16), QPointF(s * 0.80, s * 0.35))
        p.drawLine(QPointF(s * 0.80, s * 0.35), QPointF(s * 0.62, s * 0.34))
    elif name == "copy":
        p.drawRoundedRect(QRectF(s * 0.33, s * 0.33, s * 0.48, s * 0.50), 2.5, 2.5)
        path = QPainterPath()
        path.moveTo(s * 0.66, s * 0.33)
        path.lineTo(s * 0.66, s * 0.21)
        path.lineTo(s * 0.22, s * 0.21)
        path.lineTo(s * 0.22, s * 0.68)
        path.lineTo(s * 0.33, s * 0.68)
        p.drawPath(path)
    elif name == "upload":
        p.drawLine(QPointF(s * 0.5, s * 0.66), QPointF(s * 0.5, s * 0.22))
        p.drawLine(QPointF(s * 0.32, s * 0.38), QPointF(s * 0.5, s * 0.20))
        p.drawLine(QPointF(s * 0.68, s * 0.38), QPointF(s * 0.5, s * 0.20))
        p.drawLine(QPointF(s * 0.20, s * 0.80), QPointF(s * 0.80, s * 0.80))
    elif name == "trash":
        p.drawLine(QPointF(s * 0.20, s * 0.28), QPointF(s * 0.80, s * 0.28))
        p.drawLine(QPointF(s * 0.38, s * 0.16), QPointF(s * 0.62, s * 0.16))
        p.drawRoundedRect(QRectF(s * 0.28, s * 0.28, s * 0.44, s * 0.54), 2.0, 2.0)
    elif name == "min":
        p.drawLine(QPointF(s * 0.24, s * 0.52), QPointF(s * 0.76, s * 0.52))
    elif name == "max":
        p.drawRoundedRect(QRectF(s * 0.24, s * 0.24, s * 0.52, s * 0.52), 2.0, 2.0)
    elif name == "close":
        p.drawLine(QPointF(s * 0.26, s * 0.26), QPointF(s * 0.74, s * 0.74))
        p.drawLine(QPointF(s * 0.74, s * 0.26), QPointF(s * 0.26, s * 0.74))
    elif name == "sparkle":
        path = QPainterPath()
        path.moveTo(s * 0.5, s * 0.14)
        path.quadTo(s * 0.52, s * 0.48, s * 0.86, s * 0.5)
        path.quadTo(s * 0.52, s * 0.52, s * 0.5, s * 0.86)
        path.quadTo(s * 0.48, s * 0.52, s * 0.14, s * 0.5)
        path.quadTo(s * 0.48, s * 0.48, s * 0.5, s * 0.14)
        p.drawPath(path)
    elif name == "floppy":
        # Minimalist geometric floppy disk (save)
        path = QPainterPath()
        path.moveTo(s * 0.20, s * 0.16)
        path.lineTo(s * 0.68, s * 0.16)
        path.lineTo(s * 0.84, s * 0.32)
        path.lineTo(s * 0.84, s * 0.80)
        path.quadTo(s * 0.84, s * 0.84, s * 0.80, s * 0.84)
        path.lineTo(s * 0.20, s * 0.84)
        path.quadTo(s * 0.16, s * 0.84, s * 0.16, s * 0.80)
        path.lineTo(s * 0.16, s * 0.20)
        path.quadTo(s * 0.16, s * 0.16, s * 0.20, s * 0.16)
        p.drawPath(path)
        p.drawRect(QRectF(s * 0.31, s * 0.16, s * 0.32, s * 0.22))
        p.drawRoundedRect(QRectF(s * 0.28, s * 0.52, s * 0.44, s * 0.32), 1.5, 1.5)
    elif name == "folder":
        # Minimalist geometric folder (open directory)
        path = QPainterPath()
        path.moveTo(s * 0.15, s * 0.28)
        path.quadTo(s * 0.15, s * 0.22, s * 0.21, s * 0.22)
        path.lineTo(s * 0.42, s * 0.22)
        path.lineTo(s * 0.50, s * 0.31)
        path.lineTo(s * 0.79, s * 0.31)
        path.quadTo(s * 0.85, s * 0.31, s * 0.85, s * 0.37)
        path.lineTo(s * 0.85, s * 0.76)
        path.quadTo(s * 0.85, s * 0.82, s * 0.79, s * 0.82)
        path.lineTo(s * 0.21, s * 0.82)
        path.quadTo(s * 0.15, s * 0.82, s * 0.15, s * 0.76)
        path.closeSubpath()
        p.drawPath(path)
    elif name == "file_doc":
        # Minimalist geometric file/document outline (copy file)
        path = QPainterPath()
        path.moveTo(s * 0.24, s * 0.15)
        path.lineTo(s * 0.58, s * 0.15)
        path.lineTo(s * 0.78, s * 0.35)
        path.lineTo(s * 0.78, s * 0.81)
        path.quadTo(s * 0.78, s * 0.85, s * 0.74, s * 0.85)
        path.lineTo(s * 0.24, s * 0.85)
        path.quadTo(s * 0.20, s * 0.85, s * 0.20, s * 0.81)
        path.lineTo(s * 0.20, s * 0.19)
        path.quadTo(s * 0.20, s * 0.15, s * 0.24, s * 0.15)
        p.drawPath(path)
        fold = QPainterPath()
        fold.moveTo(s * 0.57, s * 0.15)
        fold.lineTo(s * 0.57, s * 0.35)
        fold.lineTo(s * 0.78, s * 0.35)
        p.drawPath(fold)
    elif name == "check":
        p.drawLine(QPointF(s * 0.22, s * 0.52), QPointF(s * 0.42, s * 0.72))
        p.drawLine(QPointF(s * 0.42, s * 0.72), QPointF(s * 0.80, s * 0.30))

    p.end()
    return QIcon(px)


class ToggleSwitch(QWidget):
    toggled = Signal(bool)

    def __init__(self, checked: bool = False, theme: ThemeTokens = LIGHT_THEME) -> None:
        super().__init__()
        self._checked = checked
        self._theme = theme
        self._offset = 1.0 if checked else 0.0
        self.setFixedSize(42, 24)
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._anim = QPropertyAnimation(self, b"thumbOffset", self)
        self._anim.setDuration(160)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)

    def get_offset(self) -> float:
        return self._offset

    def set_offset(self, val: float) -> None:
        self._offset = val
        self.update()

    thumbOffset = Property(float, get_offset, set_offset)

    def isChecked(self) -> bool:
        return self._checked

    def setChecked(self, checked: bool, animate: bool = True) -> None:
        if self._checked == checked:
            return
        self._checked = checked
        if animate:
            self._anim.stop()
            self._anim.setStartValue(self._offset)
            self._anim.setEndValue(1.0 if checked else 0.0)
            self._anim.start()
        else:
            self._offset = 1.0 if checked else 0.0
            self.update()

    def set_theme(self, theme: ThemeTokens) -> None:
        self._theme = theme
        self.update()

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.setChecked(not self._checked)
            self.toggled.emit(self._checked)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        track = QColor(self._theme.brand) if self._checked else QColor(self._theme.toggle_off)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(track)
        p.drawRoundedRect(QRectF(0, 0, w, h), h / 2.0, h / 2.0)

        d = h - 6
        x = 3 + self._offset * (w - h)
        p.setBrush(QColor("#FFFFFF"))
        p.drawEllipse(QRectF(x, 3, d, d))
        p.end()


class NavRailButton(QPushButton):
    def __init__(self, icon_name: str, label: str, theme: ThemeTokens = LIGHT_THEME) -> None:
        super().__init__()
        self._icon_name = icon_name
        self._label_text = label
        self._theme = theme
        self._active = False
        self._hovered = False
        self.setFixedSize(62, 64)
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.setFlat(True)

    def set_active(self, active: bool) -> None:
        self._active = active
        self.update()

    def set_theme(self, theme: ThemeTokens) -> None:
        self._theme = theme
        self.update()

    def enterEvent(self, event) -> None:
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        t = self._theme

        box = QRectF((self.width() - 40) / 2.0, 2, 40, 40)
        if self._active:
            p.setBrush(QColor(t.brand))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawRoundedRect(box, 11, 11)
            icon_color = "#FFFFFF"
            text_color = t.brand
        else:
            if self._hovered:
                p.setBrush(QColor(t.hover_fill))
                p.setPen(Qt.PenStyle.NoPen)
                p.drawRoundedRect(box, 11, 11)
            icon_color = t.text_primary if self._hovered else t.text_secondary
            text_color = t.text_primary if self._hovered else t.text_secondary

        icon = make_vector_icon(self._icon_name, icon_color, 19)
        pix = icon.pixmap(QSize(19, 19))
        p.drawPixmap(int(box.center().x() - 9.5), int(box.center().y() - 9.5), pix)

        p.setPen(QColor(text_color))
        font = QFont(UI_FONT_FAMILY, 9)
        font.setWeight(QFont.Weight.DemiBold if self._active else QFont.Weight.Normal)
        p.setFont(font)
        p.drawText(
            QRectF(0, 45, self.width(), 18),
            Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop,
            self._label_text,
        )
        p.end()


class NumberStepper(QFrame):
    """Clean Claude-style numeric input with crisp visible − / + stepper buttons (replaces broken QSpinBox arrows)."""

    def __init__(
        self,
        minimum: int,
        maximum: int,
        value: int,
        suffix: str = "",
        theme: ThemeTokens = LIGHT_THEME,
    ) -> None:
        super().__init__()
        self._theme = theme
        self._min = minimum
        self._max = maximum

        lay = QHBoxLayout(self)
        lay.setContentsMargins(4, 2, 4, 2)
        lay.setSpacing(4)

        self._spin = QSpinBox()
        self._spin.setRange(minimum, maximum)
        self._spin.setValue(value)
        if suffix:
            self._spin.setSuffix(suffix)
        self._spin.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
        self._spin.setFrame(False)
        lay.addWidget(self._spin, 1)

        self._btn_minus = QPushButton("−")
        self._btn_minus.setFixedSize(26, 26)
        self._btn_minus.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._btn_minus.clicked.connect(lambda: self._spin.stepDown())
        lay.addWidget(self._btn_minus)

        self._btn_plus = QPushButton("+")
        self._btn_plus.setFixedSize(26, 26)
        self._btn_plus.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._btn_plus.clicked.connect(lambda: self._spin.stepUp())
        lay.addWidget(self._btn_plus)

        self.set_theme(theme)

    def value(self) -> int:
        return self._spin.value()

    def setValue(self, val: int) -> None:
        self._spin.setValue(val)

    def set_theme(self, t: ThemeTokens) -> None:
        self._theme = t
        self.setStyleSheet(
            f"NumberStepper {{ background-color: {t.input_bg}; border: 1px solid {t.border_subtle}; border-radius: 8px; }}"
        )
        self._spin.setStyleSheet(
            f"QSpinBox {{ background: transparent; border: none; padding: 5px 6px; color: {t.text_primary}; font-size: 13px; }}"
        )
        btn_qss = (
            f"QPushButton {{ background-color: {t.surface}; color: {t.text_primary};"
            f"border: 1px solid {t.border_subtle}; border-radius: 6px; font-size: 14px; font-weight: 700; padding: 0; }}"
            f"QPushButton:hover {{ background-color: {t.brand_soft}; color: {t.brand}; border-color: {t.brand}; }}"
        )
        self._btn_minus.setStyleSheet(btn_qss)
        self._btn_plus.setStyleSheet(btn_qss)


class StyledDialog(QDialog):
    """Frameless Claude-styled dialog matching HarmonyRelay Light/Dark themes (replaces raw OS QMessageBox)."""

    def __init__(self, parent: QWidget | None, theme: ThemeTokens, title: str, min_width: int = 430) -> None:
        super().__init__(
            parent,
            Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setModal(True)
        self._theme = theme
        self._drag_pos = None

        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 14, 14, 14)

        self._card = QFrame()
        self._card.setObjectName("DialogCard")
        self._card.setMinimumWidth(min_width)
        shadow = QGraphicsDropShadowEffect(self._card)
        shadow.setBlurRadius(28)
        shadow.setOffset(0, 8)
        shadow.setColor(QColor(0, 0, 0, 90 if theme.is_dark else 42))
        self._card.setGraphicsEffect(shadow)
        outer.addWidget(self._card)

        self._root = QVBoxLayout(self._card)
        self._root.setContentsMargins(0, 0, 0, 0)
        self._root.setSpacing(0)

        # Header bar
        self._hdr = QFrame()
        self._hdr.setObjectName("DialogHeader")
        self._hdr.setFixedHeight(48)
        hl = QHBoxLayout(self._hdr)
        hl.setContentsMargins(18, 0, 12, 0)
        hl.setSpacing(9)

        logo = QLabel()
        logo.setPixmap(make_brand_logo_pixmap(20))
        logo.setFixedSize(20, 20)
        hl.addWidget(logo)

        title_lbl = QLabel(title)
        title_lbl.setStyleSheet(
            f"font-size: 14px; font-weight: 700; color: {theme.text_primary}; background: transparent;"
        )
        hl.addWidget(title_lbl, 1)

        btn_x = QPushButton()
        btn_x.setObjectName("WinCloseBtn")
        btn_x.setIcon(make_vector_icon("close", theme.text_secondary, 11))
        btn_x.setIconSize(QSize(11, 11))
        btn_x.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        btn_x.clicked.connect(self.reject)
        hl.addWidget(btn_x)
        self._root.addWidget(self._hdr)

        # Body container
        self.body_layout = QVBoxLayout()
        self.body_layout.setContentsMargins(20, 16, 20, 16)
        self.body_layout.setSpacing(10)
        self._root.addLayout(self.body_layout, 1)

        # Footer container
        self.footer_layout = QHBoxLayout()
        self.footer_layout.setContentsMargins(20, 4, 20, 18)
        self.footer_layout.setSpacing(10)
        self.footer_layout.addStretch(1)
        self._root.addLayout(self.footer_layout)

        self._apply_dialog_qss(theme)

    def _apply_dialog_qss(self, t: ThemeTokens) -> None:
        self.setStyleSheet(
            build_app_qss(t)
            + f"""
            QFrame#DialogCard {{
                background-color: {t.canvas};
                border: 1px solid {t.border_subtle};
                border-radius: 14px;
            }}
            QFrame#DialogHeader {{
                background-color: {t.surface};
                border-bottom: 1px solid {t.divider};
                border-top-left-radius: 13px;
                border-top-right-radius: 13px;
            }}
            """
        )

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and event.position().y() <= 62:
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._drag_pos is not None and (event.buttons() & Qt.MouseButton.LeftButton):
            self.move(event.globalPosition().toPoint() - self._drag_pos)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        self._drag_pos = None
        super().mouseReleaseEvent(event)


def show_info_dialog(
    parent: QWidget | None,
    theme: ThemeTokens,
    title: str,
    message: str,
    primary_text: str = "知道了",
) -> None:
    dlg = StyledDialog(parent, theme, title, min_width=400)
    lbl = QLabel(message)
    lbl.setWordWrap(True)
    lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    lbl.setStyleSheet(
        f"color: {theme.text_primary}; font-size: 13px; line-height: 1.5; background: transparent;"
    )
    dlg.body_layout.addWidget(lbl)

    btn_ok = QPushButton(primary_text)
    btn_ok.setObjectName("PrimaryBtn")
    btn_ok.setMinimumWidth(88)
    btn_ok.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
    btn_ok.clicked.connect(dlg.accept)
    dlg.footer_layout.addWidget(btn_ok)
    dlg.exec()


def show_confirm_dialog(
    parent: QWidget | None,
    theme: ThemeTokens,
    title: str,
    message: str,
    confirm_text: str = "确认",
    cancel_text: str = "取消",
    danger: bool = False,
) -> bool:
    dlg = StyledDialog(parent, theme, title, min_width=410)
    lbl = QLabel(message)
    lbl.setWordWrap(True)
    lbl.setStyleSheet(
        f"color: {theme.text_primary}; font-size: 13px; background: transparent;"
    )
    dlg.body_layout.addWidget(lbl)

    btn_cancel = QPushButton(cancel_text)
    btn_cancel.setObjectName("OutlineBtn")
    btn_cancel.setMinimumWidth(82)
    btn_cancel.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
    btn_cancel.clicked.connect(dlg.reject)
    dlg.footer_layout.addWidget(btn_cancel)

    btn_ok = QPushButton(confirm_text)
    btn_ok.setObjectName("DangerBtn" if danger else "PrimaryBtn")
    btn_ok.setMinimumWidth(86)
    btn_ok.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
    btn_ok.clicked.connect(dlg.accept)
    dlg.footer_layout.addWidget(btn_ok)
    return dlg.exec() == QDialog.DialogCode.Accepted


def show_diagnostics_dialog(
    parent: QWidget | None,
    theme: ThemeTokens,
    items: list,
    on_allow_firewall=None,
) -> None:
    dlg = StyledDialog(parent, theme, "网络与防火墙自检结果", min_width=520)
    needs_fw = False

    for item in items:
        ok = bool(getattr(item, "ok", True))
        name = str(getattr(item, "name", ""))
        summary = str(getattr(item, "summary", ""))
        detail = str(getattr(item, "detail", ""))
        if not ok and "防火墙" in name:
            needs_fw = True

        row_card = QFrame()
        row_card.setStyleSheet(
            f"QFrame {{ background-color: {theme.surface}; border: 1px solid {theme.border_subtle};"
            f"border-radius: 10px; }}"
        )
        rl = QHBoxLayout(row_card)
        rl.setContentsMargins(14, 10, 14, 10)
        rl.setSpacing(12)

        badge = QLabel("正常" if ok else "待处理")
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        badge.setFixedWidth(54)
        badge.setFixedHeight(24)
        if ok:
            badge_bg = "rgba(63, 142, 98, 0.14)" if not theme.is_dark else "rgba(91, 181, 131, 0.18)"
            badge_fg = theme.success
        else:
            badge_bg = theme.brand_soft
            badge_fg = theme.brand
        badge.setStyleSheet(
            f"background: {badge_bg}; color: {badge_fg}; border: none; border-radius: 6px;"
            f"font-size: 11.5px; font-weight: 700;"
        )
        rl.addWidget(badge, 0, Qt.AlignmentFlag.AlignTop)

        col = QVBoxLayout()
        col.setSpacing(3)
        t_lbl = QLabel(f"{name}  ·  {summary}")
        t_lbl.setWordWrap(True)
        t_lbl.setStyleSheet(
            f"color: {theme.text_primary}; font-size: 13px; font-weight: 600; border: none; background: transparent;"
        )
        col.addWidget(t_lbl)
        if detail:
            d_lbl = QLabel(detail)
            d_lbl.setWordWrap(True)
            d_lbl.setStyleSheet(
                f"color: {theme.text_secondary}; font-size: 11.5px; border: none; background: transparent;"
            )
            col.addWidget(d_lbl)
        rl.addLayout(col, 1)
        dlg.body_layout.addWidget(row_card)

    if needs_fw and on_allow_firewall is not None:
        btn_fw = QPushButton("一键放行防火墙")
        btn_fw.setObjectName("SoftBtn")
        btn_fw.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        btn_fw.clicked.connect(lambda: (dlg.accept(), on_allow_firewall()))
        dlg.footer_layout.addWidget(btn_fw)

    btn_close = QPushButton("知道了")
    btn_close.setObjectName("PrimaryBtn")
    btn_close.setMinimumWidth(88)
    btn_close.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
    btn_close.clicked.connect(dlg.accept)
    dlg.footer_layout.addWidget(btn_close)
    dlg.exec()


class ElidedLabel(QLabel):
    """
    Single-line label that cleanly elides overflowing text and never stretches its container.
    - mode="right": standard trailing ellipsis (for text snippets / SMS)
    - mode="filename": middle ellipsis that ALWAYS preserves the file extension (e.g. 'abc...xyz.docx')
    """

    def __init__(self, text: str = "", parent: QWidget | None = None, mode: str = "right") -> None:
        super().__init__(text, parent)
        self._mode = mode
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setMinimumWidth(0)

    def minimumSizeHint(self) -> QSize:
        sh = super().minimumSizeHint()
        return QSize(0, sh.height())

    @staticmethod
    def _elide_filename(fm: QFontMetrics, text: str, avail_w: int) -> str:
        if avail_w <= 0 or fm.horizontalAdvance(text) <= avail_w:
            return text
        dot = text.rfind(".")
        if 0 < dot < len(text) - 1 and (len(text) - dot) <= 10:
            stem = text[:dot]
            ext = text[dot:]
            # Keep 2-3 trailing stem chars + full extension so both name tail & extension stay readable
            tail = (stem[-3:] if len(stem) > 6 else "") + ext
            ellipsis = "..."
            tail_w = fm.horizontalAdvance(ellipsis + tail)
            if tail_w >= avail_w:
                # Very narrow fallback: guarantee at least "...<ext>"
                tail = ext
                tail_w = fm.horizontalAdvance(ellipsis + tail)
                if tail_w >= avail_w:
                    return fm.elidedText(text, Qt.TextElideMode.ElideMiddle, avail_w)
            rem_w = avail_w - tail_w
            prefix_src = stem[: len(stem) - (len(tail) - len(ext))]
            # Binary search longest prefix that fits rem_w
            lo, hi = 0, len(prefix_src)
            while lo < hi:
                mid = (lo + hi + 1) // 2
                if fm.horizontalAdvance(prefix_src[:mid]) <= rem_w:
                    lo = mid
                else:
                    hi = mid - 1
            return f"{prefix_src[:lo]}{ellipsis}{tail}"
        return fm.elidedText(text, Qt.TextElideMode.ElideMiddle, avail_w)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        fm = QFontMetrics(self.font())
        avail_w = max(0, self.width() - 2)
        if self._mode == "filename":
            elided = self._elide_filename(fm, self.text(), avail_w)
        else:
            elided = fm.elidedText(self.text(), Qt.TextElideMode.ElideRight, avail_w)
        p.setPen(self.palette().color(self.foregroundRole()))
        p.drawText(self.rect(), int(self.alignment()) | Qt.TextFlag.TextSingleLine, elided)
        p.end()
