# -*- coding: utf-8 -*-
"""Entry point for HarmonyRelay Windows desktop companion."""

from __future__ import annotations

import os
import sys
import threading
import time
from pathlib import Path

# PyInstaller windowed (`console=False`) executables leave sys.stdout/stderr as None,
# which breaks libraries like uvicorn/logging that call `.isatty()` or `.write()`.
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QIcon
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QSystemTrayIcon

from app.autostart import set_autostart
from app.config import AppConfig
from app.hdc_watcher import HdcOtpWatcher
from app.lan_server import LanRelayServer
from app.storage import HubItem, OtpRecord, RelayStore
from app.ui.design import make_brand_logo_pixmap
from app.ui.hub_popup import HubPopupBar
from app.ui.main_window import MainWindow
from app.ui.otp_popup import OtpPopupBar
from app.ui.tray import RelayTrayIcon

SINGLE_INSTANCE_KEY = "HarmonyRelay_Windows_SingleInstance_Lock"


class EventBridge(QObject):
    otp_received = Signal(object)
    hub_updated = Signal(object)
    devices_changed = Signal()
    status_changed = Signal(str)
    log_message = Signal(str)


def main() -> int:
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    app.setApplicationName("HarmonyRelay")
    app.setWindowIcon(QIcon(make_brand_logo_pixmap(64)))

    probe = QLocalSocket()
    probe.connectToServer(SINGLE_INSTANCE_KEY)
    if probe.waitForConnected(200):
        probe.write(b"SHOW")
        probe.flush()
        probe.waitForBytesWritten(200)
        probe.disconnectFromServer()
        return 0

    QLocalServer.removeServer(SINGLE_INSTANCE_KEY)
    ipc_server = QLocalServer()
    ipc_server.listen(SINGLE_INSTANCE_KEY)

    config = AppConfig.load()
    store = RelayStore(config=config)
    bridge = EventBridge()

    popup = OtpPopupBar(
        duration_sec=config.popup_duration_sec,
        is_dark=(config.theme == "dark"),
    )
    hub_popup = HubPopupBar(
        duration_sec=config.popup_duration_sec,
        is_dark=(config.theme == "dark"),
    )
    hub_popup.action_logged.connect(lambda msg: bridge.log_message.emit(msg))

    server = LanRelayServer(
        config=config,
        store=store,
        on_otp=lambda rec: bridge.otp_received.emit(rec),
        on_hub_updated=lambda item: bridge.hub_updated.emit(item),
        on_log=lambda msg: bridge.log_message.emit(msg),
        on_devices_changed=lambda: bridge.devices_changed.emit(),
    )

    watcher = HdcOtpWatcher(
        config=config,
        store=store,
        on_otp=lambda rec: bridge.otp_received.emit(rec),
        on_status=lambda s: bridge.status_changed.emit(s),
        on_log=lambda msg: bridge.log_message.emit(msg),
    )

    def handle_otp(rec: OtpRecord) -> None:
        auto_copied = False
        if config.auto_copy_otp:
            QApplication.clipboard().setText(rec.code)
            auto_copied = True
        hub_popup.dismiss()
        popup.show_otp(rec, duration_sec=config.popup_duration_sec, auto_copied=auto_copied)
        window.refresh_otps()

    def handle_hub(item: HubItem | None) -> None:
        window.refresh_hub()
        if item and item.direction == "phone_to_pc" and item.kind in ("image", "file"):
            popup.dismiss()
            hub_popup.show_item(item, duration_sec=config.popup_duration_sec)

    def trigger_test_otp() -> None:
        demo = OtpRecord(
            id="demo",
            code="849261",
            sender="支付宝",
            raw_text="【支付宝】您的登录验证码是 849261",
            source="test",
            created_at=time.time(),
        )
        popup.show_otp(demo, duration_sec=config.popup_duration_sec, auto_copied=False)

    def sync_tray_state() -> None:
        tray.sync_state(config.enabled)

    window = MainWindow(
        config=config,
        store=store,
        server=server,
        watcher=watcher,
        on_test_otp=trigger_test_otp,
        on_config_changed=sync_tray_state,
    )
    window.theme_changed.connect(popup.set_dark_mode)
    window.theme_changed.connect(hub_popup.set_dark_mode)

    def show_window() -> None:
        window.showNormal()
        window.raise_()
        window.activateWindow()

    def toggle_enabled(checked: bool) -> None:
        config.enabled = checked
        config.save()
        window.sw_enabled.setChecked(checked, animate=False)
        sync_tray_state()
        bridge.log_message.emit("已恢复后台接收与监听" if checked else "已暂停后台接收与监听")

    def toggle_autostart(checked: bool) -> None:
        config.autostart = checked
        config.save()
        _, msg = set_autostart(checked)
        window.sw_autostart.setChecked(checked, animate=False)
        sync_tray_state()
        bridge.log_message.emit(msg)

    def quit_app() -> None:
        watcher.stop()
        server.stop()
        ipc_server.close()
        tray.hide()
        app.quit()

    tray = RelayTrayIcon(
        on_open_window=show_window,
        on_manual_pull=lambda: threading.Thread(target=watcher.manual_pull_latest_otp, daemon=True).start(),
        on_test_popup=trigger_test_otp,
        on_toggle_enabled=toggle_enabled,
        on_toggle_autostart=toggle_autostart,
        on_quit=quit_app,
        initial_enabled=config.enabled,
    )
    tray.show()

    def on_ipc_connection() -> None:
        sock = ipc_server.nextPendingConnection()
        if sock:
            sock.waitForReadyRead(200)
            sock.close()
        show_window()

    ipc_server.newConnection.connect(on_ipc_connection)

    bridge.otp_received.connect(handle_otp)
    bridge.hub_updated.connect(handle_hub)
    bridge.devices_changed.connect(window.refresh_trusted_devices)
    bridge.status_changed.connect(window.set_status)
    bridge.log_message.connect(window.set_log)

    server.start()
    watcher.start()

    if "--minimized" not in sys.argv:
        show_window()

    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
