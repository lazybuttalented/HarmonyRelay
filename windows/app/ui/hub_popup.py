# -*- coding: utf-8 -*-
"""
Frosted-Glass Bottom Capsule Popup for incoming images/files from HarmonyOS:
- Displays [● Filename] | three minimalist circular vector icon buttons:
  * File icon -> Copy file object to Windows clipboard (hover tooltip: "复制")
  * Floppy disk icon -> Save As (hover tooltip: "保存")
  * Folder icon -> Reveal in Windows Explorer (hover tooltip: "打开所在目录")
- Custom Claude-styled warm floating tooltip matching overall design language (Microsoft YaHei UI)
- Copies images & files strictly as Windows File objects (QMimeData URLs), never bitmap/text
- Auto-dismisses 1.5 seconds after clicking Copy
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QEasingCurve, QMimeData, QPoint, QPropertyAnimation, QRectF, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QCursor, QFont, QFontMetrics, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QApplication, QFileDialog, QHBoxLayout, QLabel, QPushButton, QWidget

from ..storage import HubItem
from .design import make_vector_icon
from .otp_popup import _apply_acrylic_capsule


def copy_hub_item_to_clipboard(item: HubItem) -> tuple[bool, str]:
    """
    Unified clipboard copy helper:
    - Text -> plain text
    - Image / File -> real Windows file object (CF_HDROP via QMimeData.setUrls)
    """
    if item.kind == "text":
        QApplication.clipboard().setText(item.text)
        return True, "已复制文本到剪贴板"
    if item.file_path and Path(item.file_path).is_file():
        mime = QMimeData()
        mime.setUrls([QUrl.fromLocalFile(str(Path(item.file_path).resolve()))])
        QApplication.clipboard().setMimeData(mime)
        return True, f"已复制文件：{item.file_name}"
    return False, "文件不存在或已被移除"


def reveal_file_in_explorer(file_path: str) -> bool:
    """Open Windows Explorer and highlight the received file."""
    p = Path(file_path)
    if not p.is_file():
        return False
    try:
        subprocess.Popen(["explorer.exe", f"/select,{str(p.resolve())}"])
        return True
    except Exception:
        return False


def open_file_with_default_app(file_path: str) -> bool:
    """Open the received file directly with Windows' default associated application."""
    p = Path(file_path)
    if not p.is_file():
        return False
    try:
        os.startfile(str(p.resolve()))
        return True
    except Exception:
        return False


class _ClaudeTooltip(QWidget):
    """Minimal Claude-styled floating hover tooltip positioned cleanly above an icon button."""

    def __init__(self, is_dark: bool = False) -> None:
        super().__init__(
            None,
            Qt.WindowType.ToolTip
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowDoesNotAcceptFocus,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self._is_dark = is_dark
        self._text = ""
        self._font = QFont("Microsoft YaHei UI", 9, QFont.Weight.Medium)

    def set_dark_mode(self, is_dark: bool) -> None:
        self._is_dark = is_dark
        self.update()

    def show_above(self, anchor: QWidget, text: str) -> None:
        self._text = text
        fm = QFontMetrics(self._font)
        w = fm.horizontalAdvance(text) + 20
        h = 26
        self.setFixedSize(w, h)
        top_center = anchor.mapToGlobal(QPoint(anchor.width() // 2, 0))
        self.move(top_center.x() - w // 2, top_center.y() - h - 8)
        self.show()
        self.raise_()
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        w, h = float(self.width()), float(self.height())

        if self._is_dark:
            bg = QColor("#242320")
            border = QColor("#3E3B35")
            fg = QColor("#F5F3EE")
        else:
            bg = QColor("#FAF9F5")
            border = QColor("#DDD6C8")
            fg = QColor("#141413")

        p.setBrush(bg)
        p.setPen(QPen(border, 1.0))
        p.drawRoundedRect(QRectF(0.5, 0.5, w - 1.0, h - 1.0), 6.0, 6.0)
        p.setFont(self._font)
        p.setPen(fg)
        p.drawText(QRectF(0, 0, w, h), Qt.AlignmentFlag.AlignCenter, self._text)
        p.end()


class _CircleActionBtn(QPushButton):
    def __init__(
        self,
        tip_text: str,
        on_hover_in: Callable[["_CircleActionBtn", str], None],
        on_hover_out: Callable[[], None],
    ) -> None:
        super().__init__()
        self._tip_text = tip_text
        self._on_hover_in = on_hover_in
        self._on_hover_out = on_hover_out
        self.setFixedSize(30, 30)
        self.setIconSize(QSize(15, 15))
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))

    def set_tip_text(self, text: str) -> None:
        self._tip_text = text

    def enterEvent(self, event) -> None:
        self._on_hover_in(self, self._tip_text)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._on_hover_out()
        super().leaveEvent(event)


class _ImageQuickPreview(QWidget):
    """Full-screen translucent Quick-Look image preview; clicking anywhere (image or backdrop) dismisses."""

    closed = Signal()

    def __init__(self) -> None:
        super().__init__(
            None,
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._pixmap: QPixmap | None = None
        self._title: str = ""
        self._fade_anim: QPropertyAnimation | None = None

    def show_image(self, file_path: str, title: str = "") -> None:
        pix = QPixmap(file_path)
        if pix.isNull():
            return
        self._pixmap = pix
        self._title = title

        screen = QApplication.screenAt(QCursor.pos()) or QApplication.primaryScreen()
        if screen:
            self.setGeometry(screen.geometry())
        self.setWindowOpacity(0.0)
        self.show()
        self.raise_()
        self.activateWindow()
        self.update()

        self._fade_anim = QPropertyAnimation(self, b"windowOpacity", self)
        self._fade_anim.setDuration(150)
        self._fade_anim.setStartValue(0.0)
        self._fade_anim.setEndValue(1.0)
        self._fade_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._fade_anim.start()

    def dismiss(self) -> None:
        if not self.isVisible():
            return
        self._fade_anim = QPropertyAnimation(self, b"windowOpacity", self)
        self._fade_anim.setDuration(140)
        self._fade_anim.setStartValue(self.windowOpacity())
        self._fade_anim.setEndValue(0.0)
        self._fade_anim.finished.connect(self._finish_close)
        self._fade_anim.start()

    def _finish_close(self) -> None:
        self.hide()
        self.setWindowOpacity(1.0)
        self.closed.emit()

    def mousePressEvent(self, _event) -> None:
        # Click on image OR anywhere on blank area dismisses immediately
        self.dismiss()

    def keyPressEvent(self, event) -> None:
        if event.key() in (Qt.Key.Key_Escape, Qt.Key.Key_Space):
            self.dismiss()
        super().keyPressEvent(event)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

        w, h = float(self.width()), float(self.height())
        # Warm charcoal translucent backdrop
        p.fillRect(self.rect(), QColor(20, 20, 19, 172))

        if self._pixmap and not self._pixmap.isNull():
            max_w = int(w * 0.78)
            max_h = int(h * 0.78)
            scaled = self._pixmap.scaled(
                max_w,
                max_h,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            x = (w - scaled.width()) / 2.0
            y = (h - scaled.height()) / 2.0 - 10
            rect = QRectF(x, y, float(scaled.width()), float(scaled.height()))

            clip = QPainterPath()
            clip.addRoundedRect(rect, 14.0, 14.0)
            p.save()
            p.setClipPath(clip)
            p.drawPixmap(rect.topLeft(), scaled)
            p.restore()

            p.setPen(QPen(QColor(250, 249, 245, 70), 1.2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(rect, 14.0, 14.0)

            if self._title:
                font = QFont("Microsoft YaHei UI", 10, QFont.Weight.Medium)
                p.setFont(font)
                p.setPen(QColor(245, 243, 238, 220))
                p.drawText(
                    QRectF(0, rect.bottom() + 14, w, 24),
                    Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop,
                    f"{self._title}  ·  点击任意处关闭",
                )
        p.end()


class _ClickableNameLabel(QLabel):
    clicked = Signal()
    double_clicked = Signal()

    def __init__(
        self,
        on_hover_in: Callable[[QWidget, str], None],
        on_hover_out: Callable[[], None],
    ) -> None:
        super().__init__("")
        self._previewable = False
        self._openable = False
        self._on_hover_in = on_hover_in
        self._on_hover_out = on_hover_out
        self._single_click_timer = QTimer(self)
        self._single_click_timer.setSingleShot(True)
        self._single_click_timer.timeout.connect(self._emit_single_click)

    def set_capabilities(self, *, previewable: bool, openable: bool) -> None:
        self._previewable = previewable
        self._openable = openable
        self._single_click_timer.stop()
        self.setCursor(
            QCursor(Qt.CursorShape.PointingHandCursor if (previewable or openable) else Qt.CursorShape.ArrowCursor)
        )

    def cancel_pending(self) -> None:
        self._single_click_timer.stop()

    def _emit_single_click(self) -> None:
        if self._previewable:
            self._on_hover_out()
            self.clicked.emit()

    def enterEvent(self, event) -> None:
        if self._previewable and self._openable:
            self._on_hover_in(self, "单击预览 · 双击打开")
        elif self._openable:
            self._on_hover_in(self, "双击用默认程序打开")
        elif self._previewable:
            self._on_hover_in(self, "点击预览图片")
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._on_hover_out()
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            if self._previewable and self._openable:
                self._on_hover_out()
                # Defer single-click preview slightly so a double-click opens directly
                # without flashing Quick-Look first.
                delay_ms = min(280, max(180, QApplication.doubleClickInterval()))
                self._single_click_timer.start(delay_ms)
                event.accept()
                return
            if self._previewable:
                self._on_hover_out()
                self.clicked.emit()
                event.accept()
                return
            if self._openable:
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._openable:
            self._single_click_timer.stop()
            self._on_hover_out()
            self.double_clicked.emit()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)


class HubPopupBar(QWidget):
    action_logged = Signal(str)

    CAPSULE_HEIGHT = 50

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

        self._is_dark = is_dark
        self._duration_ms = max(5, duration_sec) * 1000
        self._item: HubItem | None = None
        self._copied = False
        self._pos_anim: QPropertyAnimation | None = None
        self._fade_anim: QPropertyAnimation | None = None
        self._tooltip = _ClaudeTooltip(is_dark=is_dark)
        self._preview = _ImageQuickPreview()
        self._preview.closed.connect(self._on_preview_closed)

        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self.dismiss)

        self._post_copy_timer = QTimer(self)
        self._post_copy_timer.setSingleShot(True)
        self._post_copy_timer.timeout.connect(self.dismiss)

        self._build_ui()
        self._apply_colors()

    def _build_ui(self) -> None:
        lay = QHBoxLayout(self)
        lay.setContentsMargins(18, 6, 12, 6)
        lay.setSpacing(9)

        self._dot = QLabel()
        self._dot.setFixedSize(8, 8)
        lay.addWidget(self._dot)

        self._name_label = _ClickableNameLabel(self._show_tip, self._hide_tip)
        self._name_label.setFont(QFont("Microsoft YaHei UI", 10, QFont.Weight.DemiBold))
        self._name_label.clicked.connect(self._on_name_clicked)
        self._name_label.double_clicked.connect(self._on_name_double_clicked)
        lay.addWidget(self._name_label)

        self._sep = QLabel()
        self._sep.setFixedSize(1, 18)
        lay.addWidget(self._sep)

        # Three minimalist circular icon buttons with Claude-styled hover tooltips
        self._btn_copy = _CircleActionBtn("复制", self._show_tip, self._hide_tip)
        self._btn_copy.clicked.connect(self._on_copy_clicked)
        lay.addWidget(self._btn_copy)

        self._btn_save = _CircleActionBtn("保存", self._show_tip, self._hide_tip)
        self._btn_save.clicked.connect(self._on_save_clicked)
        lay.addWidget(self._btn_save)

        self._btn_folder = _CircleActionBtn("打开所在目录", self._show_tip, self._hide_tip)
        self._btn_folder.clicked.connect(self._on_folder_clicked)
        lay.addWidget(self._btn_folder)

    def _show_tip(self, anchor: QWidget, text: str) -> None:
        self._tooltip.show_above(anchor, text)

    def _hide_tip(self) -> None:
        self._tooltip.hide()

    def _apply_colors(self) -> None:
        if self._is_dark:
            dot_c = "#5BB583" if self._copied else "#D97757"
            name_c = "#F5F3EE"
            sep_c = "rgba(245, 243, 238, 0.16)"
            copy_icon_c = "#5BB583" if self._copied else "#E5896B"
            icon_c = "#E2DDD2"
            circle_bg = "rgba(245, 243, 238, 0.09)"
            circle_border = "rgba(245, 243, 238, 0.16)"
            circle_hover = "rgba(217, 119, 87, 0.24)"
        else:
            dot_c = "#3F8E62" if self._copied else "#D97757"
            name_c = "#141413"
            sep_c = "rgba(20, 20, 19, 0.14)"
            copy_icon_c = "#3F8E62" if self._copied else "#C6613F"
            icon_c = "#4A4640"
            circle_bg = "rgba(20, 20, 19, 0.045)"
            circle_border = "rgba(20, 20, 19, 0.11)"
            circle_hover = "rgba(217, 119, 87, 0.16)"

        self._dot.setStyleSheet(f"background: {dot_c}; border-radius: 4px;")
        self._name_label.setStyleSheet(f"color: {name_c}; background: transparent;")
        self._sep.setStyleSheet(f"background: {sep_c};")

        circle_qss = (
            f"QPushButton {{ background: {circle_bg}; border: 1px solid {circle_border};"
            f"border-radius: 15px; padding: 0; }}"
            f"QPushButton:hover {{ background: {circle_hover}; border-color: #D97757; }}"
        )
        self._btn_copy.setStyleSheet(circle_qss)
        self._btn_save.setStyleSheet(circle_qss)
        self._btn_folder.setStyleSheet(circle_qss)

        self._btn_copy.setIcon(make_vector_icon("check" if self._copied else "file_doc", copy_icon_c, 15))
        self._btn_save.setIcon(make_vector_icon("floppy", icon_c, 15))
        self._btn_folder.setIcon(make_vector_icon("folder", icon_c, 15))
        self._tooltip.set_dark_mode(self._is_dark)

    def set_dark_mode(self, is_dark: bool) -> None:
        self._is_dark = is_dark
        self._apply_colors()
        if self.isVisible():
            dpr = self.devicePixelRatioF()
            _apply_acrylic_capsule(int(self.winId()), int(self.width() * dpr), int(self.height() * dpr), self._is_dark)
            self.update()

    def show_item(self, item: HubItem, duration_sec: int = 25) -> None:
        self._hide_timer.stop()
        self._post_copy_timer.stop()
        self._tooltip.hide()
        if self._fade_anim:
            self._fade_anim.stop()

        self._item = item
        self._copied = False
        self._duration_ms = max(5, duration_sec) * 1000

        raw_name = item.file_name or item.title or "收到文件"
        if len(raw_name) > 22:
            dot = raw_name.rfind(".")
            if 0 < dot < len(raw_name) - 1 and (len(raw_name) - dot) <= 10:
                stem, ext = raw_name[:dot], raw_name[dot:]
                tail = (stem[-2:] if len(stem) > 5 else "") + ext
                head_len = max(6, 22 - 3 - len(tail))
                raw_name = f"{stem[:head_len]}...{tail}"
            else:
                raw_name = raw_name[:12] + "..." + raw_name[-7:]
        self._name_label.setText(raw_name)
        has_file = bool(item.file_path)
        self._name_label.set_capabilities(
            previewable=(item.kind == "image" and has_file),
            openable=has_file,
        )
        self._btn_copy.set_tip_text("复制")
        self._apply_colors()

        fm = QFontMetrics(self._name_label.font())
        name_w = fm.horizontalAdvance(raw_name)
        # Compact pill width for [dot + filename | 3 circular icon buttons]
        total_w = max(250, min(440, int(18 + 8 + 9 + name_w + 9 + 1 + 9 + 30 + 9 + 30 + 9 + 30 + 16)))
        h = self.CAPSULE_HEIGHT
        self.setFixedSize(total_w, h)
        self.setWindowOpacity(1.0)

        screen = QApplication.screenAt(QCursor.pos()) or QApplication.primaryScreen()
        if screen:
            geo = screen.availableGeometry()
            target_x = geo.x() + (geo.width() - total_w) // 2
            target_y = geo.y() + geo.height() - h - 22
            start_y = target_y + 18

            self.move(target_x, start_y)
            self.show()
            self.raise_()

            dpr = screen.devicePixelRatio()
            _apply_acrylic_capsule(int(self.winId()), int(total_w * dpr), int(h * dpr), self._is_dark)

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

    def _on_name_clicked(self) -> None:
        if not self._item or self._item.kind != "image" or not self._item.file_path:
            return
        if self._preview.isVisible():
            self._preview.dismiss()
            return
        self._hide_timer.stop()
        self._preview.show_image(self._item.file_path, self._item.file_name)

    def _on_name_double_clicked(self) -> None:
        if not self._item or not self._item.file_path:
            return
        self._tooltip.hide()
        if self._preview.isVisible():
            self._preview.hide()
        if open_file_with_default_app(self._item.file_path):
            self.action_logged.emit(f"已用默认程序打开：{self._item.file_name}")
            self.dismiss()
        else:
            self.action_logged.emit(f"无法打开文件：{self._item.file_name}")

    def _on_preview_closed(self) -> None:
        if self.isVisible() and not self._copied:
            self._hide_timer.start(self._duration_ms)

    def _on_copy_clicked(self) -> None:
        if not self._item:
            return
        ok, msg = copy_hub_item_to_clipboard(self._item)
        self.action_logged.emit(msg)
        if ok:
            self._copied = True
            self._btn_copy.set_tip_text("已复制")
            self._apply_colors()
            if self._tooltip.isVisible():
                self._tooltip.show_above(self._btn_copy, "已复制")
            self._hide_timer.stop()
            self._post_copy_timer.start(1500)

    def _on_save_clicked(self) -> None:
        if not self._item or not self._item.file_path or not Path(self._item.file_path).is_file():
            return
        self._tooltip.hide()
        self._hide_timer.stop()
        dest, _ = QFileDialog.getSaveFileName(None, "保存文件", self._item.file_name)
        if dest:
            shutil.copy2(self._item.file_path, dest)
            self.action_logged.emit(f"已保存到：{dest}")
            self.dismiss()
        else:
            self._hide_timer.start(self._duration_ms)

    def _on_folder_clicked(self) -> None:
        if not self._item or not self._item.file_path:
            return
        self._tooltip.hide()
        if reveal_file_in_explorer(self._item.file_path):
            self.action_logged.emit(f"已打开目录：{self._item.file_name}")
            self.dismiss()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.RightButton:
            self.dismiss()
            return
        super().mousePressEvent(event)

    def dismiss(self) -> None:
        self._hide_timer.stop()
        self._post_copy_timer.stop()
        self._name_label.cancel_pending()
        self._tooltip.hide()
        self._preview.hide()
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
        w, h = float(self.width()), float(self.height())
        r = h / 2.0

        if self._is_dark:
            fill = QColor(32, 30, 27, 186)
            rim = QColor(217, 119, 87, 74)
        else:
            fill = QColor(250, 249, 245, 192)
            rim = QColor(217, 119, 87, 62)

        p.setBrush(fill)
        p.setPen(QPen(rim, 1.2))
        p.drawRoundedRect(QRectF(0.6, 0.6, w - 1.2, h - 1.2), r - 0.6, r - 0.6)
        p.end()
