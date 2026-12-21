# -*- coding: utf-8 -*-
"""Claude warm-styled system tray icon and context menu."""

from __future__ import annotations

from typing import Callable

from PySide6.QtGui import QAction, QIcon
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from ..autostart import is_autostart_enabled
from .design import make_brand_logo_pixmap


class RelayTrayIcon(QSystemTrayIcon):
    def __init__(
        self,
        on_open_window: Callable[[], None],
        on_manual_pull: Callable[[], None],
        on_test_popup: Callable[[], None],
        on_toggle_enabled: Callable[[bool], None],
        on_toggle_autostart: Callable[[bool], None],
        on_quit: Callable[[], None],
        initial_enabled: bool = True,
    ) -> None:
        super().__init__(QIcon(make_brand_logo_pixmap(32)))
        self.setToolTip("HarmonyRelay · 运行中")

        menu = QMenu()
        menu.setStyleSheet(
            """
            QMenu {
                background-color: #FAF9F5;
                color: #141413;
                border: 1px solid #E2DDD2;
                border-radius: 10px;
                padding: 6px;
                font-family: "Microsoft YaHei UI", "Microsoft YaHei", "SimHei", sans-serif;
                font-size: 13px;
            }
            QMenu::item {
                padding: 7px 16px;
                border-radius: 6px;
            }
            QMenu::item:selected {
                background-color: #F6E7DF;
                color: #C6613F;
            }
            QMenu::separator {
                height: 1px;
                background: #E8E4DA;
                margin: 4px 8px;
            }
            """
        )

        act_open = QAction("打开 HarmonyRelay", menu)
        act_open.triggered.connect(on_open_window)
        menu.addAction(act_open)

        act_pull = QAction("立即读取手机验证码", menu)
        act_pull.triggered.connect(on_manual_pull)
        menu.addAction(act_pull)

        menu.addSeparator()

        self.act_enabled = QAction("开启后台接收与监听", menu)
        self.act_enabled.setCheckable(True)
        self.act_enabled.setChecked(initial_enabled)
        self.act_enabled.triggered.connect(on_toggle_enabled)
        menu.addAction(self.act_enabled)

        self.act_autostart = QAction("Windows 开机静默自启", menu)
        self.act_autostart.setCheckable(True)
        self.act_autostart.setChecked(is_autostart_enabled())
        self.act_autostart.triggered.connect(on_toggle_autostart)
        menu.addAction(self.act_autostart)

        menu.addSeparator()

        act_quit = QAction("退出 HarmonyRelay", menu)
        act_quit.triggered.connect(on_quit)
        menu.addAction(act_quit)

        self.setContextMenu(menu)
        self.activated.connect(self._on_activated)
        self._on_open_window = on_open_window

    def _on_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self._on_open_window()

    def sync_state(self, enabled: bool) -> None:
        self.act_enabled.setChecked(enabled)
        self.act_autostart.setChecked(is_autostart_enabled())
        self.setToolTip("HarmonyRelay · 运行中" if enabled else "HarmonyRelay · 已暂停")
