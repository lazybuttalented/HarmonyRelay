# -*- coding: utf-8 -*-
"""
Claude-palette MainWindow for HarmonyRelay Windows:
- No redundant top hero banners — clean left nav rail (中转站 / 验证码 / 配对 / 设置) directly into content
- Warm parchment light mode (#FAF9F5) & warm charcoal dark mode (#191917) with terracotta accent (#D97757)
- Light/Dark theme switch lives cleanly inside Settings
- 100% Microsoft YaHei UI (黑体), zero Songti fallback
"""

from __future__ import annotations

import ctypes
import io
import os
import shutil
import sys
import threading
import time
from pathlib import Path
from typing import Callable

import qrcode
from PySide6.QtCore import QPoint, Qt, QTimer, Signal
from PySide6.QtGui import QCloseEvent, QColor, QCursor, QDragEnterEvent, QDropEvent, QImage, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFileDialog,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QStackedWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from ..autostart import is_autostart_enabled, set_autostart
from ..config import AppConfig, get_local_lan_ip
from ..diagnostics import DiagnosticItem, request_allow_firewall_ports, run_diagnostics
from ..hdc_watcher import HdcOtpWatcher
from ..lan_server import LanRelayServer
from ..network import list_lan_adapters
from ..storage import FileTooLargeError, MAX_HUB_FILE_BYTES, RelayStore
from .design import (
    ElidedLabel,
    NavRailButton,
    NumberStepper,
    ToggleSwitch,
    build_app_qss,
    get_theme,
    make_brand_logo_pixmap,
    make_vector_icon,
    show_confirm_dialog,
    show_diagnostics_dialog,
    show_info_dialog,
)
from .hub_popup import copy_hub_item_to_clipboard, reveal_file_in_explorer


class MainWindow(QMainWindow):
    manual_pull_finished = Signal(bool, str)
    pc_files_staged = Signal(int, list)
    diagnostics_finished = Signal(list)
    theme_changed = Signal(bool)

    def __init__(
        self,
        config: AppConfig,
        store: RelayStore,
        server: LanRelayServer,
        watcher: HdcOtpWatcher,
        on_test_otp: Callable[[], None],
        on_config_changed: Callable[[], None],
    ) -> None:
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.Window)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

        self.config = config
        self.store = store
        self.server = server
        self.watcher = watcher
        self.on_test_otp = on_test_otp
        self.on_config_changed = on_config_changed
        self.theme = get_theme(config.theme)

        self._drag_pos: QPoint | None = None
        self._selected_hub_id: str = ""

        self.setWindowTitle("HarmonyRelay")
        self.resize(980, 640)
        self.setMinimumSize(820, 540)
        self.setAcceptDrops(True)

        self.manual_pull_finished.connect(self._on_manual_pull_done)
        self.pc_files_staged.connect(self._on_pc_files_staged)
        self.diagnostics_finished.connect(self._on_diagnostics_done)

        self._resume_timer = QTimer(self)
        self._resume_timer.setSingleShot(True)
        self._resume_timer.timeout.connect(self._on_system_wake_debounced)

        self._build_ui()
        self._apply_theme()
        self.refresh_hub()
        self.refresh_otps()
        self._refresh_network_adapters()
        self._refresh_qr()
        self.refresh_trusted_devices()

    def _build_ui(self) -> None:
        outer_host = QWidget()
        outer_layout = QVBoxLayout(outer_host)
        outer_layout.setContentsMargins(10, 10, 10, 10)
        self.setCentralWidget(outer_host)

        self.root_frame = QFrame()
        self.root_frame.setObjectName("RootFrame")
        shadow = QGraphicsDropShadowEffect(self.root_frame)
        shadow.setBlurRadius(24)
        shadow.setOffset(0, 6)
        shadow.setColor(QColor(20, 20, 19, 36))
        self.root_frame.setGraphicsEffect(shadow)
        outer_layout.addWidget(self.root_frame)

        root_v = QVBoxLayout(self.root_frame)
        root_v.setContentsMargins(0, 0, 0, 0)
        root_v.setSpacing(0)

        # ==================== MINIMAL TOP HEADER ====================
        self.top_header = QFrame()
        self.top_header.setObjectName("TopHeader")
        self.top_header.setFixedHeight(54)
        hl = QHBoxLayout(self.top_header)
        hl.setContentsMargins(18, 0, 12, 0)
        hl.setSpacing(10)

        logo_lbl = QLabel()
        logo_lbl.setPixmap(make_brand_logo_pixmap(30))
        hl.addWidget(logo_lbl)

        title_row = QHBoxLayout()
        title_row.setSpacing(0)
        self.title_left = QLabel("Harmony")
        self.title_left.setStyleSheet("font-size: 16px; font-weight: 700;")
        self.title_right = QLabel("Relay")
        self.title_right.setStyleSheet("font-size: 16px; font-weight: 700; color: #D97757;")
        title_row.addWidget(self.title_left)
        title_row.addWidget(self.title_right)
        hl.addLayout(title_row)

        badge = QLabel("局域网协同")
        badge.setObjectName("BadgePill")
        hl.addWidget(badge)

        status_pill = QFrame()
        status_pill.setObjectName("StatusPill")
        sp_l = QHBoxLayout(status_pill)
        sp_l.setContentsMargins(11, 4, 12, 4)
        sp_l.setSpacing(7)
        self.status_dot = QLabel()
        self.status_dot.setFixedSize(7, 7)
        self.status_dot.setStyleSheet("background: #3F8E62; border-radius: 3px;")
        sp_l.addWidget(self.status_dot)
        self.status_text = QLabel("正在连接局域网服务...")
        self.status_text.setStyleSheet("font-size: 12px;")
        sp_l.addWidget(self.status_text)
        hl.addWidget(status_pill)

        hl.addStretch(1)

        self.btn_min = QPushButton()
        self.btn_min.setObjectName("WinCtrlBtn")
        self.btn_min.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_min.clicked.connect(self.showMinimized)
        hl.addWidget(self.btn_min)

        self.btn_max = QPushButton()
        self.btn_max.setObjectName("WinCtrlBtn")
        self.btn_max.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_max.clicked.connect(self._toggle_maximize)
        hl.addWidget(self.btn_max)

        self.btn_close = QPushButton()
        self.btn_close.setObjectName("WinCloseBtn")
        self.btn_close.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_close.clicked.connect(self.hide)
        hl.addWidget(self.btn_close)

        root_v.addWidget(self.top_header)

        # ==================== BODY: LEFT RAIL + CONTENT ====================
        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)

        self.side_rail = QFrame()
        self.side_rail.setObjectName("SideRail")
        self.side_rail.setFixedWidth(74)
        rl = QVBoxLayout(self.side_rail)
        rl.setContentsMargins(6, 14, 6, 14)
        rl.setSpacing(8)
        rl.setAlignment(Qt.AlignmentFlag.AlignHCenter)

        self.nav_hub = NavRailButton("hub", "中转站", self.theme)
        self.nav_otp = NavRailButton("otp", "验证码", self.theme)
        self.nav_device = NavRailButton("device", "配对", self.theme)
        self.nav_settings = NavRailButton("settings", "设置", self.theme)
        self._nav_buttons = [self.nav_hub, self.nav_otp, self.nav_device, self.nav_settings]

        for idx, btn in enumerate((self.nav_hub, self.nav_otp, self.nav_device)):
            btn.clicked.connect(lambda _c=False, i=idx: self._switch_page(i))
            rl.addWidget(btn)
        rl.addStretch(1)
        self.nav_settings.clicked.connect(lambda: self._switch_page(3))
        rl.addWidget(self.nav_settings)
        body.addWidget(self.side_rail)

        right_col = QVBoxLayout()
        right_col.setContentsMargins(0, 0, 0, 0)
        right_col.setSpacing(0)

        self.pages = QStackedWidget()
        self.pages.addWidget(self._build_hub_page())
        self.pages.addWidget(self._build_otp_page())
        self.pages.addWidget(self._build_pair_page())
        self.pages.addWidget(self._build_settings_page())
        right_col.addWidget(self.pages, 1)

        self.footer_bar = QFrame()
        self.footer_bar.setObjectName("FooterBar")
        self.footer_bar.setFixedHeight(32)
        fl = QHBoxLayout(self.footer_bar)
        fl.setContentsMargins(20, 0, 20, 0)
        self.log_label = QLabel("就绪：关闭窗口后在托盘静默运行，新验证码以底部胶囊弹出")
        self.log_label.setStyleSheet("font-size: 11.5px; color: #9B948A;")
        fl.addWidget(self.log_label)
        fl.addStretch(1)
        self.count_label = QLabel("")
        self.count_label.setStyleSheet("font-size: 11.5px; color: #9B948A;")
        fl.addWidget(self.count_label)
        right_col.addWidget(self.footer_bar)

        body.addLayout(right_col, 1)
        root_v.addLayout(body, 1)

        self._switch_page(0)

    # ==================== PAGE 0: 中转站 (CLEAN, NO HERO BANNERS) ====================
    def _build_hub_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(22, 18, 22, 16)
        lay.setSpacing(14)

        top = QHBoxLayout()
        h = QLabel("中转站")
        h.setStyleSheet("font-size: 18px; font-weight: 700;")
        top.addWidget(h)
        top.addStretch(1)

        self.btn_clip = QPushButton("发送剪贴板")
        self.btn_clip.setObjectName("SoftBtn")
        self.btn_clip.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_clip.clicked.connect(self._send_pc_clipboard)
        top.addWidget(self.btn_clip)

        self.btn_upload = QPushButton("上传文件")
        self.btn_upload.setObjectName("OutlineBtn")
        self.btn_upload.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_upload.clicked.connect(self._add_pc_file)
        top.addWidget(self.btn_upload)

        btn_clear = QPushButton("清空")
        btn_clear.setObjectName("DangerGhostBtn")
        btn_clear.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        btn_clear.clicked.connect(self._clear_hub)
        top.addWidget(btn_clear)
        lay.addLayout(top)

        bar = QHBoxLayout()
        bar.setSpacing(8)
        self.pc_text_input = QLineEdit()
        self.pc_text_input.setPlaceholderText("输入文本按回车放入中转站，或直接把文件拖进此窗口...")
        self.pc_text_input.returnPressed.connect(self._add_pc_text)
        bar.addWidget(self.pc_text_input, 1)

        btn_add = QPushButton("放入中转站")
        btn_add.setObjectName("PrimaryBtn")
        btn_add.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        btn_add.clicked.connect(self._add_pc_text)
        bar.addWidget(btn_add)
        lay.addLayout(bar)

        split = QHBoxLayout()
        split.setSpacing(14)

        self.hub_scroll = QScrollArea()
        self.hub_scroll.setWidgetResizable(True)
        self.hub_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.hub_scroll.viewport().setStyleSheet("background: transparent;")
        self.hub_list_host = QWidget()
        self.hub_list_host.setStyleSheet("background: transparent;")
        self.hub_cards_layout = QVBoxLayout(self.hub_list_host)
        self.hub_cards_layout.setContentsMargins(0, 0, 6, 0)
        self.hub_cards_layout.setSpacing(9)
        self.hub_scroll.setWidget(self.hub_list_host)
        split.addWidget(self.hub_scroll, 5)

        preview_card = QFrame()
        preview_card.setObjectName("Card")
        pl = QVBoxLayout(preview_card)
        pl.setContentsMargins(16, 14, 16, 14)
        pl.setSpacing(10)

        self.preview_title = QLabel("选择左侧一条中转站记录查看详情")
        self.preview_title.setStyleSheet("font-size: 14px; font-weight: 700;")
        self.preview_title.setWordWrap(True)
        pl.addWidget(self.preview_title)

        self.preview_image = QLabel()
        self.preview_image.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview_image.setMaximumHeight(220)
        self.preview_image.hide()
        pl.addWidget(self.preview_image)

        self.preview_text = QTextEdit()
        self.preview_text.setReadOnly(True)
        pl.addWidget(self.preview_text, 1)

        act_row = QHBoxLayout()
        act_row.setSpacing(8)
        self.btn_copy_item = QPushButton("复制内容")
        self.btn_copy_item.setObjectName("PrimaryBtn")
        self.btn_copy_item.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_copy_item.clicked.connect(self._copy_selected_hub)
        act_row.addWidget(self.btn_copy_item)

        self.btn_open_item = QPushButton("打开 / 另存为")
        self.btn_open_item.setObjectName("OutlineBtn")
        self.btn_open_item.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_open_item.clicked.connect(self._save_or_open_selected_hub)
        act_row.addWidget(self.btn_open_item)

        self.btn_del_item = QPushButton("删除")
        self.btn_del_item.setObjectName("DangerGhostBtn")
        self.btn_del_item.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_del_item.clicked.connect(self._delete_selected_hub)
        act_row.addWidget(self.btn_del_item)
        act_row.addStretch(1)
        pl.addLayout(act_row)

        split.addWidget(preview_card, 6)
        lay.addLayout(split, 1)
        return page

    # ==================== PAGE 1: 验证码 ====================
    def _build_otp_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(22, 18, 22, 16)
        lay.setSpacing(12)

        top = QHBoxLayout()
        h = QLabel("验证码")
        h.setStyleSheet("font-size: 18px; font-weight: 700;")
        top.addWidget(h)
        top.addStretch(1)

        self.btn_pull_otp = QPushButton("读取最新验证码")
        self.btn_pull_otp.setObjectName("PrimaryBtn")
        self.btn_pull_otp.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_pull_otp.clicked.connect(self._trigger_manual_pull)
        top.addWidget(self.btn_pull_otp)
        lay.addLayout(top)

        self.otp_scroll = QScrollArea()
        self.otp_scroll.setWidgetResizable(True)
        self.otp_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.otp_scroll.viewport().setStyleSheet("background: transparent;")
        self.otp_host = QWidget()
        self.otp_host.setStyleSheet("background: transparent;")
        self.otp_cards_layout = QVBoxLayout(self.otp_host)
        self.otp_cards_layout.setContentsMargins(0, 0, 6, 0)
        self.otp_cards_layout.setSpacing(9)
        self.otp_scroll.setWidget(self.otp_host)
        lay.addWidget(self.otp_scroll, 1)
        return page

    # ==================== PAGE 2: 配对 ====================
    def _build_pair_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(22, 18, 22, 16)
        lay.setSpacing(14)

        h = QLabel("设备配对")
        h.setStyleSheet("font-size: 18px; font-weight: 700;")
        lay.addWidget(h)

        cards = QHBoxLayout()
        cards.setSpacing(16)

        qr_card = QFrame()
        qr_card.setObjectName("Card")
        ql = QVBoxLayout(qr_card)
        ql.setContentsMargins(20, 18, 20, 18)
        ql.setSpacing(10)
        ql.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter)

        qt = QLabel("手机扫码配对")
        qt.setStyleSheet("font-size: 15px; font-weight: 700;")
        ql.addWidget(qt, 0, Qt.AlignmentFlag.AlignHCenter)

        self.qr_label = QLabel()
        self.qr_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.qr_label.setStyleSheet("background: #FFFFFF; border-radius: 10px; padding: 8px;")
        ql.addWidget(self.qr_label)

        self.lan_url_label = QLabel()
        self.lan_url_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.lan_url_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lan_url_label.setStyleSheet("color: #D97757; font-weight: 600; font-size: 12px;")
        ql.addWidget(self.lan_url_label)

        # Smart multi-adapter selector (filters VPN/TUN/virtual NICs automatically)
        nic_row = QHBoxLayout()
        nic_row.setSpacing(6)
        self.ip_combo = QComboBox()
        self.ip_combo.setMinimumHeight(30)
        self.ip_combo.currentIndexChanged.connect(self._on_ip_combo_changed)
        nic_row.addWidget(self.ip_combo, 1)

        btn_refresh_nic = QPushButton("刷新")
        btn_refresh_nic.setObjectName("OutlineBtn")
        btn_refresh_nic.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        btn_refresh_nic.clicked.connect(self._on_refresh_nic_clicked)
        nic_row.addWidget(btn_refresh_nic)
        ql.addLayout(nic_row)

        qh = QLabel("扫码自动交换端到端加密密钥 · 换 IP 支持 UDP 自动发现重连")
        qh.setAlignment(Qt.AlignmentFlag.AlignCenter)
        qh.setWordWrap(True)
        qh.setStyleSheet("color: #6B655D; font-size: 11.5px;")
        ql.addWidget(qh)
        ql.addStretch(1)
        cards.addWidget(qr_card, 5)

        right_col = QVBoxLayout()
        right_col.setSpacing(12)

        hdc_card = QFrame()
        hdc_card.setObjectName("Card")
        hl = QVBoxLayout(hdc_card)
        hl.setContentsMargins(20, 16, 20, 16)
        hl.setSpacing(10)

        ht = QLabel("鸿蒙无线调试 (Wi-Fi HDC)")
        ht.setStyleSheet("font-size: 14.5px; font-weight: 700;")
        hl.addWidget(ht)

        hd = QLabel(
            "填写手机「无线调试」的 IP 和端口，建立局域网 HDC 连接后，\n"
            "即使清掉手机后台，新验证码仍会自动弹出底部胶囊。"
        )
        hd.setWordWrap(True)
        hd.setStyleSheet("color: #6B655D; font-size: 12px;")
        hl.addWidget(hd)

        row = QHBoxLayout()
        row.setSpacing(8)
        self.wifi_edit = QLineEdit(self.config.wifi_target)
        self.wifi_edit.setPlaceholderText("例如 192.168.1.100:37000")
        row.addWidget(self.wifi_edit, 1)

        btn_conn = QPushButton("连接 Wi-Fi")
        btn_conn.setObjectName("PrimaryBtn")
        btn_conn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        btn_conn.clicked.connect(self._connect_wifi_clicked)
        row.addWidget(btn_conn)
        hl.addLayout(row)

        diag_row = QHBoxLayout()
        diag_row.setSpacing(8)
        btn_diag = QPushButton("网络与防火墙自检")
        btn_diag.setObjectName("SoftBtn")
        btn_diag.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        btn_diag.clicked.connect(self._run_diagnostics_clicked)
        diag_row.addWidget(btn_diag, 1)

        btn_fw = QPushButton("放行防火墙端口")
        btn_fw.setObjectName("OutlineBtn")
        btn_fw.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        btn_fw.clicked.connect(self._allow_firewall_clicked)
        diag_row.addWidget(btn_fw, 1)
        hl.addLayout(diag_row)
        right_col.addWidget(hdc_card)

        trust_card = QFrame()
        trust_card.setObjectName("Card")
        tl = QVBoxLayout(trust_card)
        tl.setContentsMargins(20, 14, 20, 14)
        tl.setSpacing(8)

        tr_hdr = QHBoxLayout()
        tt = QLabel("已信任设备")
        tt.setStyleSheet("font-size: 14.5px; font-weight: 700;")
        tr_hdr.addWidget(tt, 1)
        btn_ref_dev = QPushButton("刷新")
        btn_ref_dev.setObjectName("OutlineBtn")
        btn_ref_dev.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        btn_ref_dev.clicked.connect(self.refresh_trusted_devices)
        tr_hdr.addWidget(btn_ref_dev)
        tl.addLayout(tr_hdr)

        dev_scroll = QScrollArea()
        dev_scroll.setWidgetResizable(True)
        dev_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        dev_scroll.setFrameShape(QFrame.Shape.NoFrame)
        dev_scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        dev_scroll.viewport().setStyleSheet("background: transparent;")
        dev_inner = QWidget()
        dev_inner.setStyleSheet("background: transparent;")
        self.trusted_devices_layout = QVBoxLayout(dev_inner)
        self.trusted_devices_layout.setContentsMargins(0, 2, 4, 2)
        self.trusted_devices_layout.setSpacing(8)
        dev_scroll.setWidget(dev_inner)
        tl.addWidget(dev_scroll, 1)
        right_col.addWidget(trust_card, 1)

        cards.addLayout(right_col, 5)

        lay.addLayout(cards, 1)
        return page

    # ==================== PAGE 3: 设置 (含外观浅色/深色切换) ====================
    def _build_settings_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(22, 18, 22, 16)
        lay.setSpacing(14)

        h = QLabel("设置")
        h.setStyleSheet("font-size: 18px; font-weight: 700;")
        lay.addWidget(h)

        card = QFrame()
        card.setObjectName("Card")
        cl = QVBoxLayout(card)
        cl.setContentsMargins(22, 18, 22, 18)
        cl.setSpacing(14)

        # Appearance Theme Selector inside Settings
        theme_row = QHBoxLayout()
        t_col = QVBoxLayout()
        t_col.setSpacing(2)
        tl1 = QLabel("外观主题")
        tl1.setStyleSheet("font-weight: 600;")
        tl2 = QLabel("切换温暖米白浅色模式或柔和炭黑深色模式（同步作用于底部胶囊）")
        tl2.setStyleSheet("color: #9B948A; font-size: 11.5px;")
        t_col.addWidget(tl1)
        t_col.addWidget(tl2)
        theme_row.addLayout(t_col, 1)

        self.theme_seg_wrap = QFrame()
        self.theme_seg_wrap.setStyleSheet("background: #F2EFE8; border-radius: 9px;")
        seg_l = QHBoxLayout(self.theme_seg_wrap)
        seg_l.setContentsMargins(3, 3, 3, 3)
        seg_l.setSpacing(3)

        self.btn_light_theme = QPushButton("浅色")
        self.btn_light_theme.setObjectName("SegBtn")
        self.btn_light_theme.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_light_theme.clicked.connect(lambda: self._set_theme("light"))

        self.btn_dark_theme = QPushButton("深色")
        self.btn_dark_theme.setObjectName("SegBtn")
        self.btn_dark_theme.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_dark_theme.clicked.connect(lambda: self._set_theme("dark"))

        seg_l.addWidget(self.btn_light_theme)
        seg_l.addWidget(self.btn_dark_theme)
        theme_row.addWidget(self.theme_seg_wrap)
        cl.addLayout(theme_row)

        self.sw_enabled = ToggleSwitch(self.config.enabled, self.theme)
        self.sw_hdc = ToggleSwitch(self.config.hdc_watcher_enabled, self.theme)
        self.sw_autocopy = ToggleSwitch(self.config.auto_copy_otp, self.theme)
        self.sw_autostart = ToggleSwitch(is_autostart_enabled(), self.theme)
        self.sw_require_enc = ToggleSwitch(self.config.require_encryption, self.theme)
        self._switches = [
            self.sw_enabled,
            self.sw_hdc,
            self.sw_autocopy,
            self.sw_autostart,
            self.sw_require_enc,
        ]

        for label, desc, sw in (
            ("接收与转发总开关", "关闭后暂停局域网接收与验证码弹出", self.sw_enabled),
            ("Wi-Fi / USB HDC 后台监听", "监听短信到达事件并自动提取验证码", self.sw_hdc),
            ("收到验证码时自动写入剪贴板", "除弹出底部胶囊外，同时自动复制", self.sw_autocopy),
            ("Windows 开机自动启动（静默）", "随系统启动并最小化到右下角托盘", self.sw_autostart),
            ("仅允许加密客户端连接", "开启后拒绝明文浏览器网页桥，仅允许端到端加密 App", self.sw_require_enc),
        ):
            r = QHBoxLayout()
            col = QVBoxLayout()
            col.setSpacing(2)
            l1 = QLabel(label)
            l1.setStyleSheet("font-weight: 600;")
            l2 = QLabel(desc)
            l2.setStyleSheet("color: #9B948A; font-size: 11.5px;")
            col.addWidget(l1)
            col.addWidget(l2)
            r.addLayout(col, 1)
            r.addWidget(sw)
            cl.addLayout(r)

        grid = QHBoxLayout()
        grid.setSpacing(14)

        p_col = QVBoxLayout()
        p_col.addWidget(QLabel("局域网接收端口"))
        self.port_spin = NumberStepper(1024, 65535, self.config.port, theme=self.theme)
        p_col.addWidget(self.port_spin)
        grid.addLayout(p_col, 1)

        t_col2 = QVBoxLayout()
        t_col2.addWidget(QLabel("家庭局域网安全口令 (Token)"))
        self.token_edit = QLineEdit(self.config.token)
        t_col2.addWidget(self.token_edit)
        grid.addLayout(t_col2, 2)

        d_col = QVBoxLayout()
        d_col.addWidget(QLabel("未点击时自动消失"))
        self.duration_spin = NumberStepper(5, 120, self.config.popup_duration_sec, suffix=" 秒", theme=self.theme)
        d_col.addWidget(self.duration_spin)
        grid.addLayout(d_col, 1)
        self._steppers = [self.port_spin, self.duration_spin]

        cl.addLayout(grid)

        # Download directory selector row
        dir_col = QVBoxLayout()
        dir_col.setSpacing(6)
        dir_col.addWidget(QLabel("接收文件保存目录"))
        dir_row = QHBoxLayout()
        dir_row.setSpacing(8)
        self.download_dir_edit = QLineEdit(str(self.config.get_download_dir()))
        self.download_dir_edit.setPlaceholderText("选择接收图片与文件的保存文件夹")
        dir_row.addWidget(self.download_dir_edit, 1)

        btn_browse_dir = QPushButton("选择文件夹")
        btn_browse_dir.setObjectName("OutlineBtn")
        btn_browse_dir.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        btn_browse_dir.clicked.connect(self._browse_download_dir)
        dir_row.addWidget(btn_browse_dir)

        btn_open_dir = QPushButton("打开目录")
        btn_open_dir.setObjectName("GhostBtn")
        btn_open_dir.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        btn_open_dir.clicked.connect(self._open_download_dir)
        dir_row.addWidget(btn_open_dir)
        dir_col.addLayout(dir_row)
        cl.addLayout(dir_col)

        save_row = QHBoxLayout()
        save_row.setSpacing(10)
        btn_test_capsule = QPushButton("测试验证码胶囊")
        btn_test_capsule.setObjectName("OutlineBtn")
        btn_test_capsule.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        btn_test_capsule.clicked.connect(self.on_test_otp)
        save_row.addWidget(btn_test_capsule)
        save_row.addStretch(1)
        btn_save = QPushButton("保存并应用设置")
        btn_save.setObjectName("PrimaryBtn")
        btn_save.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        btn_save.clicked.connect(self._save_settings)
        save_row.addWidget(btn_save)
        cl.addLayout(save_row)

        lay.addWidget(card)
        lay.addStretch(1)
        return page

    # ==================== THEME & NAVIGATION ====================
    def _switch_page(self, index: int) -> None:
        self.pages.setCurrentIndex(index)
        for i, btn in enumerate(self._nav_buttons):
            btn.set_active(i == index)

    def _set_theme(self, mode: str) -> None:
        if self.config.theme == mode:
            return
        self.config.theme = mode
        self.config.save()
        self.theme = get_theme(mode)
        self._apply_theme()
        self.refresh_hub()
        self.refresh_otps()
        self.refresh_trusted_devices()
        self.theme_changed.emit(self.theme.is_dark)

    def _apply_theme(self) -> None:
        t = self.theme
        self.setStyleSheet(build_app_qss(t))
        self.title_right.setStyleSheet(f"font-size: 16px; font-weight: 700; color: {t.brand};")
        self.theme_seg_wrap.setStyleSheet(f"background: {t.input_bg}; border-radius: 9px;")
        self.btn_light_theme.setProperty("active", "true" if not t.is_dark else "false")
        self.btn_dark_theme.setProperty("active", "true" if t.is_dark else "false")
        self.btn_light_theme.style().unpolish(self.btn_light_theme)
        self.btn_light_theme.style().polish(self.btn_light_theme)
        self.btn_dark_theme.style().unpolish(self.btn_dark_theme)
        self.btn_dark_theme.style().polish(self.btn_dark_theme)

        self.btn_min.setIcon(make_vector_icon("min", t.text_secondary, 13))
        self.btn_max.setIcon(make_vector_icon("max", t.text_secondary, 13))
        self.btn_close.setIcon(make_vector_icon("close", t.text_secondary, 13))
        self.btn_upload.setIcon(make_vector_icon("upload", t.text_primary, 14))
        self.btn_copy_item.setIcon(make_vector_icon("copy", "#FFFFFF", 14))
        self.btn_del_item.setIcon(make_vector_icon("trash", "#D14949", 14))
        self.btn_pull_otp.setIcon(make_vector_icon("refresh", "#FFFFFF", 14))

        for btn in self._nav_buttons:
            btn.set_theme(t)
        for sw in self._switches:
            sw.set_theme(t)
        for st in self._steppers:
            st.set_theme(t)

    # ==================== FRAMELESS DRAG ====================
    def _toggle_maximize(self) -> None:
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and event.position().y() <= 64:
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._drag_pos is not None and event.buttons() == Qt.MouseButton.LeftButton:
            if self.isMaximized():
                self.showNormal()
            self.move(event.globalPosition().toPoint() - self._drag_pos)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        self._drag_pos = None
        super().mouseReleaseEvent(event)

    # ==================== PUBLIC DATA REFRESH ====================
    def set_status(self, text: str) -> None:
        self.status_text.setText(text)
        online = "已连接" in text or "监听中" in text
        self.status_dot.setStyleSheet(
            f"background: {self.theme.success if online else '#D97757'}; border-radius: 3px;"
        )

    def set_log(self, text: str) -> None:
        ts = time.strftime("%H:%M:%S")
        self.log_label.setText(f"[{ts}] {text}")

    def _clear_layout(self, layout: QVBoxLayout) -> None:
        while layout.count():
            child = layout.takeAt(0)
            w = child.widget()
            if w:
                w.hide()
                w.setParent(None)
                w.deleteLater()

    def refresh_hub(self) -> None:
        self._clear_layout(self.hub_cards_layout)
        items = self.store.list_hub()
        self.count_label.setText(f"中转站 {len(items)} 条")

        if not items:
            empty = QLabel("暂无中转站内容\n在手机端拖入超级中转站，或直接把电脑文件拖到这里")
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty.setStyleSheet(f"color: {self.theme.text_muted}; padding: 56px 12px;")
            self.hub_cards_layout.addWidget(empty)
            self.hub_cards_layout.addStretch(1)
            return

        for item in items:
            card = QFrame()
            card.setObjectName("HubItemCard")
            card.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            cl = QVBoxLayout(card)
            cl.setContentsMargins(13, 10, 13, 10)
            cl.setSpacing(4)

            top = QHBoxLayout()
            badge_text = "手机 → 电脑" if item.direction == "phone_to_pc" else "电脑 → 手机"
            badge_bg = self.theme.brand_soft if item.direction == "phone_to_pc" else self.theme.input_bg
            badge_fg = self.theme.brand if item.direction == "phone_to_pc" else self.theme.text_secondary
            b = QLabel(badge_text)
            b.setStyleSheet(
                f"background: {badge_bg}; color: {badge_fg}; border-radius: 4px;"
                "padding: 1px 6px; font-size: 10.5px; font-weight: 600;"
            )
            top.addWidget(b)
            top.addStretch(1)
            ts = QLabel(time.strftime("%m-%d %H:%M", time.localtime(item.created_at)))
            ts.setStyleSheet(f"color: {self.theme.text_muted}; font-size: 11px;")
            top.addWidget(ts)
            cl.addLayout(top)

            title_mode = "filename" if item.kind in ("file", "image") else "right"
            title = ElidedLabel(item.title, mode=title_mode)
            title.setStyleSheet("font-weight: 600; font-size: 13px;")
            cl.addWidget(title)

            card.mousePressEvent = lambda _e, i_id=item.id: self._select_hub(i_id)
            self.hub_cards_layout.addWidget(card)

        self.hub_cards_layout.addStretch(1)

    def refresh_otps(self) -> None:
        self._clear_layout(self.otp_cards_layout)
        otps = self.store.list_otps()
        if not otps:
            empty = QLabel("暂无验证码记录\n收到新短信验证码时会自动弹出底部胶囊")
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty.setStyleSheet(f"color: {self.theme.text_muted}; padding: 56px 12px;")
            self.otp_cards_layout.addWidget(empty)
            self.otp_cards_layout.addStretch(1)
            return

        for rec in otps:
            card = QFrame()
            card.setObjectName("HubItemCard")
            hl = QHBoxLayout(card)
            hl.setContentsMargins(16, 12, 16, 12)
            hl.setSpacing(14)

            code_lbl = QLabel(rec.code)
            code_lbl.setStyleSheet(
                f"font-family: Consolas; font-size: 19px; font-weight: 700; color: {self.theme.brand};"
                f"background: {self.theme.brand_soft}; border-radius: 8px; padding: 5px 12px;"
            )
            hl.addWidget(code_lbl)

            mid = QVBoxLayout()
            mid.setSpacing(2)
            sender = ElidedLabel(f"{rec.sender}  ·  {time.strftime('%m-%d %H:%M:%S', time.localtime(rec.created_at))}")
            sender.setStyleSheet("font-weight: 600; font-size: 13px;")
            snip = ElidedLabel(rec.raw_text.replace("\n", " ")[:120])
            snip.setStyleSheet(f"color: {self.theme.text_secondary}; font-size: 12px;")
            mid.addWidget(sender)
            mid.addWidget(snip)
            hl.addLayout(mid, 1)

            btn_cp = QPushButton("复制")
            btn_cp.setObjectName("OutlineBtn")
            btn_cp.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            btn_cp.clicked.connect(lambda _c=False, code=rec.code: self._copy_code(code))
            hl.addWidget(btn_cp)

            self.otp_cards_layout.addWidget(card)

        self.otp_cards_layout.addStretch(1)

    def _refresh_network_adapters(self) -> None:
        if not hasattr(self, "ip_combo"):
            return
        adapters = list_lan_adapters()
        best = get_local_lan_ip("")
        self.ip_combo.blockSignals(True)
        self.ip_combo.clear()
        self.ip_combo.addItem(f"自动优选 ({best})", "")
        selected_idx = 0
        for idx, ad in enumerate(adapters, start=1):
            self.ip_combo.addItem(ad.label, ad.ip)
            if self.config.preferred_ip and ad.ip == self.config.preferred_ip:
                selected_idx = idx
        self.ip_combo.setCurrentIndex(selected_idx)
        self.ip_combo.blockSignals(False)

    def _on_ip_combo_changed(self, _index: int) -> None:
        chosen_ip = str(self.ip_combo.currentData() or "").strip()
        if chosen_ip != self.config.preferred_ip:
            self.config.preferred_ip = chosen_ip
            self.config.save()
            self._refresh_qr()
            self.set_log(f"已切换配对网卡 IP：{get_local_lan_ip(self.config.preferred_ip)}")

    def _on_refresh_nic_clicked(self) -> None:
        self._refresh_network_adapters()
        self._refresh_qr()
        self.set_log(f"已刷新局域网网卡，当前使用：{get_local_lan_ip(self.config.preferred_ip)}")

    def refresh_trusted_devices(self) -> None:
        if not hasattr(self, "trusted_devices_layout"):
            return
        while self.trusted_devices_layout.count():
            child = self.trusted_devices_layout.takeAt(0)
            w = child.widget()
            if w:
                w.hide()
                w.setParent(None)
                w.deleteLater()

        trust_store = getattr(self.server, "trust_store", None)
        devices = trust_store.list_devices() if trust_store else []
        if not devices:
            empty = QLabel("暂无已配对设备 · 手机扫码或连接后将自动登记于此")
            empty.setWordWrap(True)
            empty.setStyleSheet(f"color: {self.theme.text_muted}; font-size: 12px; padding: 8px 0;")
            self.trusted_devices_layout.addWidget(empty)
            self.trusted_devices_layout.addStretch(1)
            return

        for dev in devices[:8]:
            t = self.theme
            row_card = QFrame()
            row_card.setStyleSheet(
                f"QFrame {{ background-color: {t.canvas}; border: 1px solid {t.border_subtle};"
                f"border-radius: 10px; }}"
            )
            rl = QHBoxLayout(row_card)
            rl.setContentsMargins(12, 9, 10, 9)
            rl.setSpacing(10)

            dot = QLabel()
            dot.setFixedSize(8, 8)
            dot_color = t.text_muted if dev.revoked else (t.success if dev.encrypted else t.brand)
            dot.setStyleSheet(f"background-color: {dot_color}; border: none; border-radius: 4px;")
            rl.addWidget(dot)

            info = QVBoxLayout()
            info.setSpacing(3)

            top_line = QHBoxLayout()
            top_line.setSpacing(6)
            name_lbl = QLabel(dev.device_name)
            name_lbl.setStyleSheet(
                f"color: {t.text_primary}; font-weight: 600; font-size: 12.5px; border: none; background: transparent;"
            )
            top_line.addWidget(name_lbl)

            if dev.revoked:
                b_txt = "已撤销"
                b_bg = "rgba(209, 73, 73, 0.14)"
                b_fg = "#D14949"
            elif dev.encrypted:
                b_txt = "端到端加密"
                b_bg = "rgba(63, 142, 98, 0.14)" if not t.is_dark else "rgba(91, 181, 131, 0.18)"
                b_fg = t.success
            else:
                b_txt = "明文"
                b_bg = t.brand_soft
                b_fg = t.brand

            badge = QLabel(b_txt)
            badge.setStyleSheet(
                f"background-color: {b_bg}; color: {b_fg}; border: none; border-radius: 5px;"
                f"padding: 1px 6px; font-size: 10.5px; font-weight: 600;"
            )
            top_line.addWidget(badge)
            top_line.addStretch(1)
            info.addLayout(top_line)

            sub = QLabel(f"{dev.last_ip}  ·  {time.strftime('%m-%d %H:%M', time.localtime(dev.last_seen))}")
            sub.setStyleSheet(f"color: {t.text_muted}; font-size: 11px; border: none; background: transparent;")
            info.addWidget(sub)
            rl.addLayout(info, 1)

            btn_toggle = QPushButton("恢复" if dev.revoked else "撤销")
            btn_toggle.setObjectName("OutlineBtn" if dev.revoked else "DangerGhostBtn")
            btn_toggle.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            btn_toggle.clicked.connect(
                lambda _c=False, did=dev.device_id, rev=not dev.revoked: self._toggle_device_revoke(did, rev)
            )
            rl.addWidget(btn_toggle)
            self.trusted_devices_layout.addWidget(row_card)
        self.trusted_devices_layout.addStretch(1)

    def _toggle_device_revoke(self, device_id: str, revoked: bool) -> None:
        trust_store = getattr(self.server, "trust_store", None)
        if trust_store and trust_store.set_revoked(device_id, revoked):
            self.refresh_trusted_devices()
            self.set_log("已撤销该设备访问权限" if revoked else "已恢复该设备信任状态")

    def _run_diagnostics_clicked(self) -> None:
        self.set_log("正在执行网络、防火墙与 HDC 自检...")

        def _worker() -> None:
            trust_store = getattr(self.server, "trust_store", None)
            res = run_diagnostics(self.config, self.watcher, trust_store)
            self.diagnostics_finished.emit(res)

        threading.Thread(target=_worker, daemon=True, name="HarmonyRelay-Diag").start()

    def _on_diagnostics_done(self, items: list) -> None:
        all_ok = all(bool(getattr(i, "ok", True)) for i in items)
        self.set_log("网络与防火墙自检完成（全部正常）" if all_ok else "网络与防火墙自检发现待处理项")
        show_diagnostics_dialog(self, self.theme, items, on_allow_firewall=self._allow_firewall_clicked)

    def _allow_firewall_clicked(self) -> None:
        ok, msg = request_allow_firewall_ports(self.config.port)
        self.set_log(msg)
        show_info_dialog(self, self.theme, "防火墙放行", msg)

    def _refresh_qr(self) -> None:
        ip = get_local_lan_ip(self.config.preferred_ip)
        display_url = f"http://{ip}:{self.config.port}/?token={self.config.token}"
        qr_url = f"{display_url}&k={self.config.e2ee_key}"
        self.lan_url_label.setText(f"{display_url}\n安全口令：{self.config.token}")
        qr = qrcode.QRCode(box_size=5, border=2)
        qr.add_data(qr_url)
        qr.make(fit=True)
        img = qr.make_image(fill_color="#141413", back_color="#FFFFFF").convert("RGB")
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        qimg = QImage.fromData(buf.getvalue(), "PNG")
        self.qr_label.setPixmap(QPixmap.fromImage(qimg).scaled(176, 176, Qt.AspectRatioMode.KeepAspectRatio))

    # ==================== ACTIONS ====================
    def _select_hub(self, item_id: str) -> None:
        self._selected_hub_id = item_id
        item = self.store.get_hub_item(item_id)
        if not item:
            return
        ts = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(item.created_at))
        self.preview_title.setText(f"{item.title}  ({ts})")
        if item.kind == "text":
            self.preview_image.hide()
            self.preview_text.setPlainText(item.text)
        elif item.kind == "image" and item.file_path and Path(item.file_path).is_file():
            pix = QPixmap(item.file_path)
            self.preview_image.setPixmap(
                pix.scaled(360, 210, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            )
            self.preview_image.show()
            self.preview_text.setPlainText(f"图片：{item.file_name}\n大小：{item.size_bytes / 1024:.1f} KB")
        else:
            self.preview_image.hide()
            self.preview_text.setPlainText(f"文件：{item.file_name}\n大小：{item.size_bytes / 1024:.1f} KB")

    def _copy_selected_hub(self) -> None:
        item = self.store.get_hub_item(self._selected_hub_id)
        if not item:
            return
        _ok, msg = copy_hub_item_to_clipboard(item)
        self.set_log(msg)

    def _save_or_open_selected_hub(self) -> None:
        item = self.store.get_hub_item(self._selected_hub_id)
        if not item or not item.file_path or not Path(item.file_path).is_file():
            return
        dest, _ = QFileDialog.getSaveFileName(self, "另存为", item.file_name)
        if dest:
            shutil.copy2(item.file_path, dest)
            self.set_log(f"已保存到: {dest}")
        else:
            reveal_file_in_explorer(item.file_path)

    def _delete_selected_hub(self) -> None:
        if not self._selected_hub_id:
            return
        deleted, preserved = self.store.delete_hub_item_ex(self._selected_hub_id)
        self._selected_hub_id = ""
        self.preview_title.setText("选择左侧一条中转站记录查看详情")
        self.preview_image.hide()
        self.preview_text.clear()
        self.refresh_hub()
        if deleted and preserved:
            self.set_log("已移除记录（自定义下载目录中的本地文件已保留）")
        elif deleted:
            self.set_log("已删除中转站记录")

    def _send_pc_clipboard(self) -> None:
        txt = QApplication.clipboard().text().strip()
        if not txt:
            self.set_log("当前电脑剪贴板为空")
            return
        self.store.add_hub_text(text=txt, direction="pc_to_phone")
        self.refresh_hub()
        self.set_log("已将电脑剪贴板放入中转站")

    def _add_pc_text(self) -> None:
        txt = self.pc_text_input.text().strip()
        if not txt:
            return
        self.store.add_hub_text(text=txt, direction="pc_to_phone")
        self.pc_text_input.clear()
        self.refresh_hub()
        self.set_log("已放入中转站")

    def _stage_pc_files_async(self, file_paths: list[Path], source_label: str) -> None:
        valid = [p for p in file_paths if p.is_file()]
        if not valid:
            return
        self.set_log(f"正在添加 {len(valid)} 个文件到中转站（后台分块拷贝）...")

        def _worker() -> None:
            added = 0
            errors: list[str] = []
            for fp in valid:
                try:
                    self.store.add_hub_file_from_path(fp, direction="pc_to_phone")
                    added += 1
                except FileTooLargeError as e:
                    errors.append(str(e))
                except Exception as e:
                    errors.append(f"{fp.name}: {e}")
            self.pc_files_staged.emit(added, errors)

        threading.Thread(target=_worker, daemon=True, name=f"HarmonyRelay-Stage-{source_label}").start()

    def _on_pc_files_staged(self, added: int, errors: list) -> None:
        if added > 0:
            self.refresh_hub()
        if errors and added > 0:
            self.set_log(f"已添加 {added} 个文件，{len(errors)} 个失败：{errors[0]}")
            show_info_dialog(self, self.theme, "部分文件未添加", "\n".join(errors[:5]))
        elif errors:
            self.set_log(f"添加文件失败：{errors[0]}")
            show_info_dialog(self, self.theme, "添加文件失败", "\n".join(errors[:5]))
        elif added > 0:
            self.set_log(f"已添加 {added} 个文件到中转站")

    def _add_pc_file(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(self, "选择要放入中转站的文件")
        if paths:
            self._stage_pc_files_async([Path(p) for p in paths], "dialog")

    def _clear_hub(self) -> None:
        msg = "确定清空全部中转站记录吗？\n\n• 应用缓存目录中的临时附件会一并清理\n• 自定义下载目录中已保存的本地文件不会被删除"
        if show_confirm_dialog(self, self.theme, "确认清空", msg, confirm_text="确认清空", danger=True):
            preserved = self.store.clear_hub()
            self._selected_hub_id = ""
            self.preview_text.clear()
            self.preview_image.hide()
            self.refresh_hub()
            if preserved > 0:
                self.set_log(f"已清空中转站记录（自定义下载目录中的 {preserved} 个本地文件已保留）")
            else:
                self.set_log("已清空中转站记录与缓存附件")

    def _copy_code(self, code: str) -> None:
        QApplication.clipboard().setText(code)
        self.set_log(f"已复制验证码：{code}")

    def _trigger_manual_pull(self) -> None:
        self.set_log("正在读取手机最新验证码...")

        def _worker():
            ok, msg = self.watcher.manual_pull_latest_otp()
            self.manual_pull_finished.emit(ok, msg)

        threading.Thread(target=_worker, daemon=True).start()

    def _on_manual_pull_done(self, ok: bool, msg: str) -> None:
        self.set_log(msg)
        if not ok:
            show_info_dialog(self, self.theme, "读取结果", msg)

    def _connect_wifi_clicked(self) -> None:
        ok, msg = self.watcher.connect_wifi(self.wifi_edit.text().strip())
        self.set_log(msg)
        show_info_dialog(self, self.theme, "Wi-Fi HDC 连接", msg)

    def _browse_download_dir(self) -> None:
        current = self.download_dir_edit.text().strip() or str(self.config.get_download_dir())
        chosen = QFileDialog.getExistingDirectory(self, "选择接收文件保存目录", current)
        if chosen:
            self.download_dir_edit.setText(chosen)

    def _open_download_dir(self) -> None:
        raw = self.download_dir_edit.text().strip() or str(self.config.get_download_dir())
        p = Path(raw)
        p.mkdir(parents=True, exist_ok=True)
        os.startfile(str(p))

    def _save_settings(self) -> None:
        new_token = self.token_edit.text().strip()
        if not new_token:
            show_info_dialog(
                self,
                self.theme,
                "安全口令不能为空",
                "安全口令 (Token) 不能为空，否则局域网鉴权将失效。已恢复原口令。",
            )
            self.token_edit.setText(self.config.token)
            return

        old_port = self.config.port
        self.config.enabled = self.sw_enabled.isChecked()
        self.config.hdc_watcher_enabled = self.sw_hdc.isChecked()
        self.config.auto_copy_otp = self.sw_autocopy.isChecked()
        self.config.port = self.port_spin.value()
        self.config.token = new_token
        self.config.popup_duration_sec = self.duration_spin.value()
        self.config.wifi_target = self.wifi_edit.text().strip()
        self.config.autostart = self.sw_autostart.isChecked()
        self.config.require_encryption = self.sw_require_enc.isChecked()
        chosen_dir = self.download_dir_edit.text().strip()
        if chosen_dir:
            self.config.download_dir = chosen_dir
            self.config.get_download_dir()
        self.config.save()

        ok_auto, msg_auto = set_autostart(self.config.autostart)
        if old_port != self.config.port:
            self.server.restart()
        self._refresh_qr()
        self.on_config_changed()
        self.set_log(f"设置已保存（{msg_auto}）")
        if not ok_auto:
            show_info_dialog(self, self.theme, "开机自启提示", msg_auto)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls() or event.mimeData().hasText():
            event.acceptProposedAction()

    def dropEvent(self, event: QDropEvent) -> None:
        md = event.mimeData()
        if md.hasUrls():
            paths = [Path(url.toLocalFile()) for url in md.urls() if url.toLocalFile()]
            self._stage_pc_files_async(paths, "drop")
        elif md.hasText():
            self.store.add_hub_text(md.text(), direction="pc_to_phone")
            self.refresh_hub()
            self.set_log("已通过拖拽添加到中转站")

    def nativeEvent(self, eventType, message):
        # Detect Windows sleep/hibernate resume (WM_POWERBROADCAST = 0x0218)
        if sys.platform == "win32" and bytes(eventType) in (b"windows_generic_MSG", b"windows_dispatcher_MSG"):
            try:
                class _MSG(ctypes.Structure):
                    _fields_ = [
                        ("hwnd", ctypes.c_void_p),
                        ("message", ctypes.c_uint),
                        ("wParam", ctypes.c_size_t),
                        ("lParam", ctypes.c_ssize_t),
                        ("time", ctypes.c_uint32),
                        ("pt_x", ctypes.c_long),
                        ("pt_y", ctypes.c_long),
                    ]
                msg = _MSG.from_address(int(message))
                if msg.message == 0x0218 and msg.wParam in (0x0012, 0x0007):
                    # Wait 2.5s for Wi-Fi adapter to re-associate before refreshing & reconnecting HDC
                    self._resume_timer.start(2500)
            except Exception:
                pass
        return super().nativeEvent(eventType, message)

    def _on_system_wake_debounced(self) -> None:
        self._refresh_network_adapters()
        self._refresh_qr()
        self.watcher.handle_system_resume()

    def closeEvent(self, event: QCloseEvent) -> None:
        event.ignore()
        self.hide()
