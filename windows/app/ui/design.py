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
from PySide6.QtGui import QBrush, QColor, QCursor, QFont, QIcon, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QFrame, QHBoxLayout, QPushButton, QSpinBox, QWidget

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
    QScrollBar:vertical {{
        background: transparent;
        width: 7px;
        margin: 4px 0;
    }}
    QScrollBar::handle:vertical {{
        background: {t.border_subtle};
        border-radius: 3px;
        min-height: 28px;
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
