# -*- coding: utf-8 -*-
"""冰汽时代（Frostpunk）修改器 v1.0.0 — 美观化外部内存修改器与云存档保护工具.

特性：
  1. 纯外部 Win32 API 读写内存，零改包、零 DLL 注入，绝不向游戏目录或 Steam Cloud 目录写入任何文件
  2. 实时解析 Frostpunk v1.6.2 全局系统指针（AOB 特征码定位 + RVA 回退）
  3. 城市资源即时调控（数量修改、+500、补满上限、仓库扩容）与希望/不满实时监测
  4. 引擎原生功能开关（F1–F9 全局热键，退出时自动清空修改器标志并保留游戏默认位）
  5. Steam 云存档独立非云端备份（%LOCALAPPDATA%\\FrostpunkTrainer\\backups\\）与 SHA256 校验还原

命令行模式：
    python trainer.py --backup-saves
    python trainer.py --launch
    python trainer.py --probe
"""
from __future__ import annotations

import argparse
import ctypes
import datetime
import os
import sys
from typing import Optional

# Ensure local package imports work under both script and PyInstaller
_BASE_DIR = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
if _BASE_DIR not in sys.path:
    sys.path.insert(0, _BASE_DIR)

from src import cloud_saves
from src import frostpunk_engine as fp
from src import win32_mem as wm

APP_VERSION = "1.0.0"

# --------------------------------------------------------------------------- #
# 统一视觉主题（浅纸色 + 深青绿 + 仿宋 / Times New Roman，无杂乱加粗）
# --------------------------------------------------------------------------- #
APP_QSS = """
* {
    font-family: "Times New Roman", "FangSong", "仿宋", serif;
    font-size: 13px;
    color: #1E1E1E;
}
QMainWindow, QWidget#Root {
    background: #F6F5F0;
}
QWidget#Banner {
    background: #2F645E;
    border-bottom: 2px solid #244E49;
}
QLabel#BannerTitle {
    color: #FFFFFF;
    font-size: 22px;
}
QLabel#BannerSub {
    color: #DCEAE7;
    font-size: 12px;
}
QLabel#PillOnline {
    background: #1F4E48;
    color: #D7F5EC;
    border: 1px solid #4A8F86;
    border-radius: 11px;
    padding: 3px 11px;
    font-size: 12px;
}
QLabel#PillMenu {
    background: #4C4735;
    color: #F7E8BF;
    border: 1px solid #8A7A50;
    border-radius: 11px;
    padding: 3px 11px;
    font-size: 12px;
}
QLabel#PillOffline {
    background: #3D4745;
    color: #D3DCDA;
    border: 1px solid #63726F;
    border-radius: 11px;
    padding: 3px 11px;
    font-size: 12px;
}
QLabel#PillCloud {
    background: rgba(255, 255, 255, 0.14);
    color: #EAF4F2;
    border: 1px solid rgba(255, 255, 255, 0.30);
    border-radius: 11px;
    padding: 3px 10px;
    font-size: 12px;
}
QWidget#QuickBar {
    background: #EFECE4;
    border-bottom: 1px solid #DDD8CE;
}
QTabWidget::pane {
    border: 1px solid #DDD8CE;
    background: #F6F5F0;
    border-radius: 5px;
    top: -1px;
}
QTabBar::tab {
    background: #E8E4DA;
    color: #3A3A3A;
    padding: 8px 20px;
    margin-right: 4px;
    border: 1px solid #D8D2C5;
    border-bottom: none;
    border-top-left-radius: 5px;
    border-top-right-radius: 5px;
    font-size: 13px;
}
QTabBar::tab:hover {
    background: #DFDACE;
}
QTabBar::tab:selected {
    background: #FFFFFF;
    color: #2F645E;
    border: 1px solid #DDD8CE;
    border-bottom: 1px solid #FFFFFF;
}
QFrame#Card {
    background: #FFFFFF;
    border: 1px solid #DDD8CE;
    border-radius: 6px;
}
QFrame#CheatCardOff {
    background: #FFFFFF;
    border: 1px solid #DDD8CE;
    border-radius: 6px;
}
QFrame#CheatCardOn {
    background: #EDF5F3;
    border: 1px solid #2F645E;
    border-radius: 6px;
}
QFrame#CheatCardCaution {
    background: #FCF7F5;
    border: 1px solid #DFC6C2;
    border-radius: 6px;
}
QFrame#CheatCardCautionOn {
    background: #F8EAE7;
    border: 1px solid #A63D3D;
    border-radius: 6px;
}
QGroupBox {
    background: #FFFFFF;
    border: 1px solid #DDD8CE;
    border-radius: 6px;
    margin-top: 14px;
    padding: 14px 12px 10px 12px;
}
QGroupBox::title {
    subcontrol-origin: margin;
    subcontrol-position: top left;
    left: 12px;
    padding: 0 6px;
    color: #2F645E;
    font-size: 13px;
}
QLabel#SectionTitle {
    color: #2F645E;
    font-size: 14px;
}
QLabel#Muted {
    color: #5A5A5A;
    font-size: 12px;
}
QLabel#MetricValue {
    color: #1E1E1E;
    font-size: 20px;
}
QLabel#HotkeyBadge {
    background: #EAE6DC;
    color: #2F645E;
    border: 1px solid #D3CEC2;
    border-radius: 4px;
    padding: 1px 7px;
    font-size: 11px;
}
QLabel#HotkeyBadgeOn {
    background: #2F645E;
    color: #FFFFFF;
    border: 1px solid #244E49;
    border-radius: 4px;
    padding: 1px 7px;
    font-size: 11px;
}
QLineEdit, QComboBox, QSpinBox, QPlainTextEdit {
    background: #FAF9F5;
    border: 1px solid #CCC6BA;
    border-radius: 4px;
    padding: 4px 7px;
}
QPlainTextEdit {
    font-size: 12px;
}
QPushButton {
    background: #ECE8DF;
    border: 1px solid #CFC9BD;
    border-radius: 4px;
    padding: 5px 12px;
}
QPushButton:hover {
    background: #E0DBD0;
}
QPushButton:disabled {
    background: #F1EEE7;
    color: #9A9A9A;
    border-color: #DFDAD0;
}
QPushButton#PrimaryBtn {
    background: #2F645E;
    color: #FFFFFF;
    border: 1px solid #244E49;
    padding: 5px 14px;
}
QPushButton#PrimaryBtn:hover {
    background: #244E49;
}
QPushButton#PrimaryBtn:disabled {
    background: #9DB5B1;
    border-color: #8CA6A2;
    color: #F4F7F6;
}
QPushButton#DangerBtn {
    background: #F9ECEC;
    color: #A63D3D;
    border: 1px solid #DFB7B7;
    padding: 5px 12px;
}
QPushButton#DangerBtn:hover {
    background: #F2DBDB;
}
QPushButton#ToggleBtnOff {
    background: #ECE8DF;
    color: #4A4A4A;
    border: 1px solid #CBC5B9;
    border-radius: 12px;
    padding: 3px 12px;
    min-width: 68px;
    font-size: 12px;
}
QPushButton#ToggleBtnOff:hover {
    background: #E0DBD0;
}
QPushButton#ToggleBtnOn {
    background: #2F645E;
    color: #FFFFFF;
    border: 1px solid #244E49;
    border-radius: 12px;
    padding: 3px 12px;
    min-width: 68px;
    font-size: 12px;
}
QPushButton#ToggleBtnCautionOn {
    background: #A63D3D;
    color: #FFFFFF;
    border: 1px solid #883030;
    border-radius: 12px;
    padding: 3px 12px;
    min-width: 68px;
    font-size: 12px;
}
QProgressBar#HopeBar {
    border: 1px solid #CFC9BD;
    border-radius: 5px;
    background: #EFECE4;
    height: 12px;
    text-align: center;
}
QProgressBar#HopeBar::chunk {
    background: #2F645E;
    border-radius: 4px;
}
QProgressBar#DcBar {
    border: 1px solid #CFC9BD;
    border-radius: 5px;
    background: #EFECE4;
    height: 12px;
    text-align: center;
}
QProgressBar#DcBar::chunk {
    background: #A63D3D;
    border-radius: 4px;
}
QTableWidget {
    background: #FFFFFF;
    alternate-background-color: #FAF9F5;
    border: 1px solid #DDD8CE;
    gridline-color: #E8E3D9;
    selection-background-color: #DCEAE7;
    selection-color: #1E1E1E;
}
QHeaderView::section {
    background: #EFECE4;
    color: #2F645E;
    border: none;
    border-right: 1px solid #DDD8CE;
    border-bottom: 1px solid #DDD8CE;
    padding: 6px 8px;
}
QCheckBox {
    spacing: 7px;
}
QScrollArea {
    border: none;
    background: transparent;
}
QStatusBar {
    background: #EFECE4;
    border-top: 1px solid #DDD8CE;
    color: #4A4A4A;
    font-size: 12px;
}
"""


def run_cli(args: argparse.Namespace) -> int:
    if args.launch:
        ok = cloud_saves.launch_via_steam()
        print("已通过 Steam 协议启动 Frostpunk (AppID 323190)" if ok else "启动失败")
        return 0 if ok else 1

    if args.backup_saves:
        dirs = cloud_saves.find_cloud_save_dirs()
        if not dirs:
            print("未检测到 Steam 云存档目录（userdata/*/323190/remote）。")
            return 1
        for d in dirs:
            dest, cnt, total = cloud_saves.backup_cloud_saves(d)
            print(f"已备份 {cnt} 个文件（{cloud_saves.format_size(total)}）至：{dest}")
        return 0

    if args.probe:
        eng = fp.FrostpunkEngine()
        eng.ensure_attached()
        print(eng.diagnostics_text())
        eng.detach()
        return 0

    return -1


def launch_gui() -> int:
    from PyQt5.QtCore import Qt, QTimer
    from PyQt5.QtGui import QIcon
    from PyQt5.QtWidgets import (
        QAbstractItemView,
        QApplication,
        QCheckBox,
        QFrame,
        QGridLayout,
        QGroupBox,
        QHBoxLayout,
        QHeaderView,
        QLabel,
        QMainWindow,
        QMessageBox,
        QPlainTextEdit,
        QProgressBar,
        QPushButton,
        QScrollArea,
        QSpinBox,
        QStatusBar,
        QTableWidget,
        QTableWidgetItem,
        QTabWidget,
        QVBoxLayout,
        QWidget,
    )

    class ResourceRowWidget:
        """Holds live widgets for a single Frostpunk resource entry."""

        def __init__(self, res: fp.ResourceEntry, owner: "MainWindow"):
            self.index = res.index
            self.display_name = res.display_name
            self.raw_name = res.raw_name
            self.owner = owner

            self.lbl_name = QLabel(res.display_name)
            self.lbl_cur = QLabel(str(res.amount))
            self.lbl_cur.setAlignment(Qt.AlignCenter)
            self.lbl_cap = QLabel(str(res.cap))
            self.lbl_cap.setAlignment(Qt.AlignCenter)

            self.spin = QSpinBox()
            self.spin.setRange(0, 999999)
            self.spin.setSingleStep(100)
            self.spin.setValue(max(0, min(999999, res.amount)))
            self.spin.setFixedWidth(105)

            self.ops_widget = QWidget()
            ops = QHBoxLayout(self.ops_widget)
            ops.setContentsMargins(4, 2, 4, 2)
            ops.setSpacing(6)

            self.btn_apply = QPushButton("应用")
            self.btn_apply.setObjectName("PrimaryBtn")
            self.btn_apply.clicked.connect(lambda: owner.apply_resource_value(self.index, self.spin.value(), self.display_name))

            self.btn_add = QPushButton("+500")
            self.btn_add.clicked.connect(lambda: owner.add_resource_value(self.index, 500, self.display_name))

            self.btn_fill = QPushButton("补满")
            self.btn_fill.clicked.connect(lambda: owner.fill_resource_to_cap(self.index, self.display_name))

            self.btn_cap = QPushButton("扩容5000")
            self.btn_cap.clicked.connect(lambda: owner.lift_resource_cap(self.index, 5000, self.display_name))

            ops.addWidget(self.spin)
            ops.addWidget(self.btn_apply)
            ops.addWidget(self.btn_add)
            ops.addWidget(self.btn_fill)
            ops.addWidget(self.btn_cap)

        def update_live(self, res: fp.ResourceEntry) -> None:
            self.lbl_cur.setText(f"{res.amount:,}")
            self.lbl_cap.setText(f"{res.cap:,}")
            if not self.spin.hasFocus():
                # Avoid jitter while user is typing
                if self.spin.value() != res.amount and self.owner._sync_spinboxes:
                    self.spin.setValue(max(0, min(999999, res.amount)))

    class CheatCard(QFrame):
        def __init__(self, cdef: fp.CheatDef, on_toggle):
            super().__init__()
            self.cdef = cdef
            self._enabled = False
            self.setObjectName("CheatCardCaution" if cdef.caution else "CheatCardOff")

            lay = QHBoxLayout(self)
            lay.setContentsMargins(12, 10, 12, 10)
            lay.setSpacing(10)

            left = QVBoxLayout()
            left.setSpacing(3)
            title_row = QHBoxLayout()
            title_row.setSpacing(6)
            self.lbl_name = QLabel(cdef.name)
            self.lbl_name.setStyleSheet("font-size: 14px; color: #1E1E1E;")
            title_row.addWidget(self.lbl_name)
            if cdef.hotkey:
                self.lbl_hk = QLabel(cdef.hotkey)
                self.lbl_hk.setObjectName("HotkeyBadge")
                title_row.addWidget(self.lbl_hk)
            else:
                self.lbl_hk = None
            title_row.addStretch(1)
            left.addLayout(title_row)

            lbl_desc = QLabel(cdef.desc)
            lbl_desc.setObjectName("Muted")
            lbl_desc.setWordWrap(True)
            left.addWidget(lbl_desc)
            lay.addLayout(left, 1)

            self.btn_toggle = QPushButton("已关闭")
            self.btn_toggle.setObjectName("ToggleBtnOff")
            self.btn_toggle.setCursor(Qt.PointingHandCursor)
            self.btn_toggle.clicked.connect(lambda: on_toggle(cdef))
            lay.addWidget(self.btn_toggle, 0, Qt.AlignVCenter)

        def set_state(self, enabled: bool) -> None:
            if self._enabled == enabled and self.btn_toggle.text() == ("已开启" if enabled else "已关闭"):
                return
            self._enabled = enabled
            if self.cdef.caution:
                self.setObjectName("CheatCardCautionOn" if enabled else "CheatCardCaution")
                self.btn_toggle.setObjectName("ToggleBtnCautionOn" if enabled else "ToggleBtnOff")
            else:
                self.setObjectName("CheatCardOn" if enabled else "CheatCardOff")
                self.btn_toggle.setObjectName("ToggleBtnOn" if enabled else "ToggleBtnOff")
            self.btn_toggle.setText("已开启" if enabled else "已关闭")
            if self.lbl_hk is not None:
                self.lbl_hk.setObjectName("HotkeyBadgeOn" if enabled else "HotkeyBadge")
                self.lbl_hk.style().unpolish(self.lbl_hk)
                self.lbl_hk.style().polish(self.lbl_hk)
            self.style().unpolish(self)
            self.style().polish(self)
            self.btn_toggle.style().unpolish(self.btn_toggle)
            self.btn_toggle.style().polish(self.btn_toggle)

    class MainWindow(QMainWindow):
        def __init__(self) -> None:
            super().__init__()
            self.engine = fp.FrostpunkEngine()
            self.res_rows: dict[int, ResourceRowWidget] = {}
            self.cheat_cards: dict[int, CheatCard] = {}
            self._hk_prev_down: dict[int, bool] = {c.vk: False for c in fp.CHEAT_DEFS if c.vk}
            self._last_state: str = ""
            self._sync_spinboxes: bool = False
            self._remote_dirs: list[str] = []
            self._active_remote_dir: str = ""

            self.setWindowTitle(f"冰汽时代 · Frostpunk 修改器 v{APP_VERSION}")
            self.resize(960, 700)
            self.setMinimumSize(860, 600)

            ico_path = os.path.join(_BASE_DIR, "frostpunk_trainer.ico")
            if os.path.isfile(ico_path):
                self.setWindowIcon(QIcon(ico_path))

            self._build_ui()
            self._refresh_cloud_info()
            self._poll_game()

            self.poll_timer = QTimer(self)
            self.poll_timer.timeout.connect(self._poll_game)
            self.poll_timer.start(800)

            self.hk_timer = QTimer(self)
            self.hk_timer.timeout.connect(self._poll_hotkeys)
            self.hk_timer.start(100)

        def _build_ui(self) -> None:
            root = QWidget()
            root.setObjectName("Root")
            main_lay = QVBoxLayout(root)
            main_lay.setContentsMargins(0, 0, 0, 0)
            main_lay.setSpacing(0)

            # 顶部深青绿标题横幅
            banner = QWidget()
            banner.setObjectName("Banner")
            b_lay = QHBoxLayout(banner)
            b_lay.setContentsMargins(20, 14, 20, 14)

            title_box = QVBoxLayout()
            title_box.setSpacing(3)
            lbl_title = QLabel(f"冰汽时代 · Frostpunk 修改器 v{APP_VERSION}")
            lbl_title.setObjectName("BannerTitle")
            lbl_sub = QLabel("Steam AppID 323190  ·  v1.6.2 纯外部内存读写  ·  零改包、零注入、不碰云同步目录")
            lbl_sub.setObjectName("BannerSub")
            title_box.addWidget(lbl_title)
            title_box.addWidget(lbl_sub)
            b_lay.addLayout(title_box, 1)

            pills_box = QVBoxLayout()
            pills_box.setSpacing(5)
            pills_box.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.lbl_conn = QLabel("○ 未检测到游戏")
            self.lbl_conn.setObjectName("PillOffline")
            self.lbl_conn.setAlignment(Qt.AlignCenter)
            lbl_cloud = QLabel("✓ Steam 云存档零干扰")
            lbl_cloud.setObjectName("PillCloud")
            lbl_cloud.setAlignment(Qt.AlignCenter)
            pills_box.addWidget(self.lbl_conn)
            pills_box.addWidget(lbl_cloud)
            b_lay.addLayout(pills_box)
            main_lay.addWidget(banner)

            # 快捷操作栏
            qbar = QWidget()
            qbar.setObjectName("QuickBar")
            q_lay = QHBoxLayout(qbar)
            q_lay.setContentsMargins(16, 8, 16, 8)
            q_lay.setSpacing(8)

            btn_steam = QPushButton("通过 Steam 启动游戏")
            btn_steam.setObjectName("PrimaryBtn")
            btn_steam.clicked.connect(self._on_launch_steam)
            q_lay.addWidget(btn_steam)

            btn_backup = QPushButton("立即备份云存档")
            btn_backup.clicked.connect(self._on_backup_saves)
            q_lay.addWidget(btn_backup)

            btn_clear = QPushButton("清空修改器标志")
            btn_clear.setObjectName("DangerBtn")
            btn_clear.clicked.connect(self._on_clear_cheats)
            q_lay.addWidget(btn_clear)

            q_lay.addStretch(1)
            self.chk_hotkeys = QCheckBox("启用全局热键（F1–F9）")
            self.chk_hotkeys.setChecked(True)
            q_lay.addWidget(self.chk_hotkeys)
            main_lay.addWidget(qbar)

            # 四分页主体
            body = QWidget()
            body_lay = QVBoxLayout(body)
            body_lay.setContentsMargins(14, 12, 14, 10)
            self.tabs = QTabWidget()
            self.tabs.addTab(self._build_tab_resources(), "资源与城邦")
            self.tabs.addTab(self._build_tab_cheats(), "引擎功能（热键）")
            self.tabs.addTab(self._build_tab_cloud(), "云存档安全")
            self.tabs.addTab(self._build_tab_diag(), "诊断与日志")
            body_lay.addWidget(self.tabs)
            main_lay.addWidget(body, 1)

            self.status = QStatusBar()
            self.setStatusBar(self.status)
            self.status.showMessage("就绪：等待《冰汽时代》启动并载入存档。")

            self.setCentralWidget(root)

        # ------------------ Tab 1: 资源与城邦 ------------------ #
        def _build_tab_resources(self) -> QWidget:
            page = QWidget()
            lay = QVBoxLayout(page)
            lay.setContentsMargins(10, 12, 10, 10)
            lay.setSpacing(10)

            # 城邦情绪实时监测卡片（只读）
            tel_row = QHBoxLayout()
            tel_row.setSpacing(10)

            hope_card = QFrame()
            hope_card.setObjectName("Card")
            hl = QVBoxLayout(hope_card)
            hl.setContentsMargins(14, 10, 14, 10)
            hl.setSpacing(5)
            h_top = QHBoxLayout()
            h_top.addWidget(QLabel("希望值（实时监测）"))
            h_top.addStretch(1)
            self.lbl_hope_val = QLabel("—")
            self.lbl_hope_val.setObjectName("MetricValue")
            h_top.addWidget(self.lbl_hope_val)
            hl.addLayout(h_top)
            self.bar_hope = QProgressBar()
            self.bar_hope.setObjectName("HopeBar")
            self.bar_hope.setRange(0, 1000)
            self.bar_hope.setValue(0)
            self.bar_hope.setTextVisible(False)
            hl.addWidget(self.bar_hope)
            self.lbl_hope_sub = QLabel("市民人数：—  ·  情绪保护请在「引擎功能」开启 F7/F8")
            self.lbl_hope_sub.setObjectName("Muted")
            hl.addWidget(self.lbl_hope_sub)
            tel_row.addWidget(hope_card, 1)

            dc_card = QFrame()
            dc_card.setObjectName("Card")
            dl = QVBoxLayout(dc_card)
            dl.setContentsMargins(14, 10, 14, 10)
            dl.setSpacing(5)
            d_top = QHBoxLayout()
            d_top.addWidget(QLabel("不满值（实时监测）"))
            d_top.addStretch(1)
            self.lbl_dc_val = QLabel("—")
            self.lbl_dc_val.setObjectName("MetricValue")
            d_top.addWidget(self.lbl_dc_val)
            dl.addLayout(d_top)
            self.bar_dc = QProgressBar()
            self.bar_dc.setObjectName("DcBar")
            self.bar_dc.setRange(0, 1000)
            self.bar_dc.setValue(0)
            self.bar_dc.setTextVisible(False)
            dl.addWidget(self.bar_dc)
            self.lbl_dc_sub = QLabel("市民人数：—  ·  游戏运行中实时按市民组件重算")
            self.lbl_dc_sub.setObjectName("Muted")
            dl.addWidget(self.lbl_dc_sub)
            tel_row.addWidget(dc_card, 1)

            lay.addLayout(tel_row)

            # 资源调控卡片
            grp = QGroupBox("城市资源库存调控（修改后即时生效，无需暂停）")
            gl = QVBoxLayout(grp)
            gl.setSpacing(8)

            top_ops = QHBoxLayout()
            btn_fill_all = QPushButton("全部可见资源补满当前上限")
            btn_fill_all.setObjectName("PrimaryBtn")
            btn_fill_all.clicked.connect(self._on_fill_all)
            top_ops.addWidget(btn_fill_all)

            btn_cap_all = QPushButton("全部仓库扩容至 9999")
            btn_cap_all.clicked.connect(lambda: self._on_lift_all_caps(9999))
            top_ops.addWidget(btn_cap_all)

            btn_fill_9999 = QPushButton("扩容并补满至 5000")
            btn_fill_9999.clicked.connect(lambda: self._on_fill_all(min_cap=5000))
            top_ops.addWidget(btn_fill_9999)

            top_ops.addStretch(1)
            self.chk_show_hidden = QCheckBox("显示剧本隐藏资源")
            self.chk_show_hidden.toggled.connect(lambda _: self._rebuild_resource_table())
            top_ops.addWidget(self.chk_show_hidden)
            gl.addLayout(top_ops)

            self.tbl_res = QTableWidget(0, 4)
            self.tbl_res.setHorizontalHeaderLabels(["资源名称", "当前数量", "仓库上限", "即时调控操作"])
            self.tbl_res.setAlternatingRowColors(True)
            self.tbl_res.setSelectionMode(QAbstractItemView.NoSelection)
            self.tbl_res.setEditTriggers(QAbstractItemView.NoEditTriggers)
            self.tbl_res.verticalHeader().setVisible(False)
            self.tbl_res.verticalHeader().setDefaultSectionSize(42)
            hdr = self.tbl_res.horizontalHeader()
            hdr.setSectionResizeMode(0, QHeaderView.ResizeToContents)
            hdr.setSectionResizeMode(1, QHeaderView.Fixed)
            hdr.setSectionResizeMode(2, QHeaderView.Fixed)
            hdr.setSectionResizeMode(3, QHeaderView.Stretch)
            self.tbl_res.setColumnWidth(1, 100)
            self.tbl_res.setColumnWidth(2, 100)
            gl.addWidget(self.tbl_res, 1)

            self.lbl_res_hint = QLabel("提示：若数值超过当前仓库上限，点击「应用」或「+500」会自动同步抬高该资源上限，防止库存被游戏截断。")
            self.lbl_res_hint.setObjectName("Muted")
            gl.addWidget(self.lbl_res_hint)

            lay.addWidget(grp, 1)
            return page

        # ------------------ Tab 2: 引擎功能（热键） ------------------ #
        def _build_tab_cheats(self) -> QWidget:
            outer = QWidget()
            o_lay = QVBoxLayout(outer)
            o_lay.setContentsMargins(10, 12, 10, 10)
            o_lay.setSpacing(8)

            top_bar = QFrame()
            top_bar.setObjectName("Card")
            tl = QHBoxLayout(top_bar)
            tl.setContentsMargins(14, 9, 14, 9)
            self.chk_clear_on_exit = QCheckBox("退出修改器时自动清空作弊标志（推荐，保留游戏默认位，确保云存档纯净）")
            self.chk_clear_on_exit.setChecked(True)
            tl.addWidget(self.chk_clear_on_exit)
            tl.addStretch(1)
            self.lbl_flags_hex = QLabel("EnabledCheats：—")
            self.lbl_flags_hex.setObjectName("Muted")
            tl.addWidget(self.lbl_flags_hex)
            o_lay.addWidget(top_bar)

            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            inner = QWidget()
            i_lay = QVBoxLayout(inner)
            i_lay.setContentsMargins(0, 4, 6, 4)
            i_lay.setSpacing(10)

            groups: list[str] = []
            for cd in fp.CHEAT_DEFS:
                if cd.group not in groups:
                    groups.append(cd.group)

            for gname in groups:
                grp = QGroupBox(gname)
                grid = QGridLayout(grp)
                grid.setSpacing(10)
                items = [c for c in fp.CHEAT_DEFS if c.group == gname]
                for idx, cd in enumerate(items):
                    card = CheatCard(cd, self._on_toggle_cheat)
                    self.cheat_cards[cd.bit] = card
                    grid.addWidget(card, idx // 2, idx % 2)
                if len(items) % 2 == 1:
                    grid.setColumnStretch(1, 1)
                i_lay.addWidget(grp)

            i_lay.addStretch(1)
            scroll.setWidget(inner)
            o_lay.addWidget(scroll, 1)

            note = QLabel("说明：开关直接写入引擎原生的 FrostpunkCheatSystem 标志位（实测无成就系统禁用关联）；高级全解锁可能影响剧情节奏，使用前建议在「云存档安全」页备份。")
            note.setObjectName("Muted")
            note.setWordWrap(True)
            o_lay.addWidget(note)
            return outer

        # ------------------ Tab 3: 云存档安全 ------------------ #
        def _build_tab_cloud(self) -> QWidget:
            page = QWidget()
            lay = QVBoxLayout(page)
            lay.setContentsMargins(10, 12, 10, 10)
            lay.setSpacing(10)

            info_card = QFrame()
            info_card.setObjectName("Card")
            il = QVBoxLayout(info_card)
            il.setContentsMargins(14, 12, 14, 12)
            il.setSpacing(5)
            lbl_h = QLabel("Steam 云存档零干扰机制")
            lbl_h.setObjectName("SectionTitle")
            il.addWidget(lbl_h)
            lbl_p = QLabel(
                "• 游戏本体与 Steam Cloud 目录（userdata\\<账号ID>\\323190\\remote\\）均保持零文件写入、零修改。\n"
                "• 本工具所有历史备份统一隔离存储于独立非云端目录 %LOCALAPPDATA%\\FrostpunkTrainer\\backups\\，绝不会被误同步至云端。\n"
                "• 默认通过 steam://rungameid/323190 启动游戏，确保 Steam Cloud 正常拉取与上传；退出修改器时默认清空引擎作弊标志。"
            )
            lbl_p.setObjectName("Muted")
            lbl_p.setWordWrap(True)
            il.addWidget(lbl_p)
            self.lbl_cloud_path = QLabel("云存档目录：探测中…")
            self.lbl_cloud_path.setTextInteractionFlags(Qt.TextSelectableByMouse)
            il.addWidget(self.lbl_cloud_path)
            lay.addWidget(info_card)

            # 云端文件列表
            grp_files = QGroupBox("当前 Steam 云存档文件")
            fl = QVBoxLayout(grp_files)
            self.tbl_cloud = QTableWidget(0, 3)
            self.tbl_cloud.setHorizontalHeaderLabels(["相对路径", "大小", "修改时间"])
            self.tbl_cloud.setAlternatingRowColors(True)
            self.tbl_cloud.setSelectionMode(QAbstractItemView.SingleSelection)
            self.tbl_cloud.setSelectionBehavior(QAbstractItemView.SelectRows)
            self.tbl_cloud.setEditTriggers(QAbstractItemView.NoEditTriggers)
            self.tbl_cloud.verticalHeader().setVisible(False)
            chdr = self.tbl_cloud.horizontalHeader()
            chdr.setSectionResizeMode(0, QHeaderView.Stretch)
            chdr.setSectionResizeMode(1, QHeaderView.Fixed)
            chdr.setSectionResizeMode(2, QHeaderView.Fixed)
            self.tbl_cloud.setColumnWidth(1, 100)
            self.tbl_cloud.setColumnWidth(2, 165)
            fl.addWidget(self.tbl_cloud)

            fb_row = QHBoxLayout()
            btn_refresh_c = QPushButton("刷新列表")
            btn_refresh_c.clicked.connect(self._refresh_cloud_info)
            btn_bak = QPushButton("一键备份至非云端目录")
            btn_bak.setObjectName("PrimaryBtn")
            btn_bak.clicked.connect(self._on_backup_saves)
            btn_open_bak = QPushButton("打开独立备份目录")
            btn_open_bak.clicked.connect(self._on_open_backup_dir)
            fb_row.addWidget(btn_refresh_c)
            fb_row.addWidget(btn_bak)
            fb_row.addWidget(btn_open_bak)
            fb_row.addStretch(1)
            fl.addLayout(fb_row)
            lay.addWidget(grp_files, 1)

            # 历史备份还原
            grp_bak = QGroupBox("独立历史备份与还原（游戏运行时自动拦截还原以防云冲突）")
            bl = QVBoxLayout(grp_bak)
            self.tbl_backups = QTableWidget(0, 4)
            self.tbl_backups.setHorizontalHeaderLabels(["备份批次", "文件数", "总大小", "创建时间"])
            self.tbl_backups.setAlternatingRowColors(True)
            self.tbl_backups.setSelectionMode(QAbstractItemView.SingleSelection)
            self.tbl_backups.setSelectionBehavior(QAbstractItemView.SelectRows)
            self.tbl_backups.setEditTriggers(QAbstractItemView.NoEditTriggers)
            self.tbl_backups.verticalHeader().setVisible(False)
            bhdr = self.tbl_backups.horizontalHeader()
            bhdr.setSectionResizeMode(0, QHeaderView.Stretch)
            bhdr.setSectionResizeMode(1, QHeaderView.Fixed)
            bhdr.setSectionResizeMode(2, QHeaderView.Fixed)
            bhdr.setSectionResizeMode(3, QHeaderView.Fixed)
            self.tbl_backups.setColumnWidth(1, 75)
            self.tbl_backups.setColumnWidth(2, 100)
            self.tbl_backups.setColumnWidth(3, 175)
            bl.addWidget(self.tbl_backups)

            bb_row = QHBoxLayout()
            btn_restore = QPushButton("还原所选备份（SHA256 校验）")
            btn_restore.setObjectName("DangerBtn")
            btn_restore.clicked.connect(self._on_restore_backup)
            bb_row.addWidget(btn_restore)
            bb_row.addStretch(1)
            self.lbl_bak_root = QLabel(f"备份根路径：{cloud_saves.default_backup_root()}")
            self.lbl_bak_root.setObjectName("Muted")
            bb_row.addWidget(self.lbl_bak_root)
            bl.addLayout(bb_row)
            lay.addWidget(grp_bak, 1)
            return page

        # ------------------ Tab 4: 诊断与日志 ------------------ #
        def _build_tab_diag(self) -> QWidget:
            page = QWidget()
            lay = QVBoxLayout(page)
            lay.setContentsMargins(10, 12, 10, 10)
            lay.setSpacing(10)

            grp_diag = QGroupBox("实时内存诊断快照")
            dl = QVBoxLayout(grp_diag)
            self.txt_diag = QPlainTextEdit()
            self.txt_diag.setReadOnly(True)
            dl.addWidget(self.txt_diag)
            dr = QHBoxLayout()
            btn_snap = QPushButton("生成只读诊断快照")
            btn_snap.setObjectName("PrimaryBtn")
            btn_snap.clicked.connect(self._on_diag_snapshot)
            dr.addWidget(btn_snap)
            dr.addStretch(1)
            dl.addLayout(dr)
            lay.addWidget(grp_diag, 1)

            grp_log = QGroupBox("操作日志")
            ll = QVBoxLayout(grp_log)
            self.txt_log = QPlainTextEdit()
            self.txt_log.setReadOnly(True)
            ll.addWidget(self.txt_log)
            lr = QHBoxLayout()
            btn_clr_log = QPushButton("清空日志")
            btn_clr_log.clicked.connect(self.txt_log.clear)
            lr.addWidget(btn_clr_log)
            lr.addStretch(1)
            ll.addLayout(lr)
            lay.addWidget(grp_log, 1)
            return page

        # ------------------ 日志与状态辅助 ------------------ #
        def log(self, msg: str) -> None:
            ts = datetime.datetime.now().strftime("%H:%M:%S")
            self.txt_log.appendPlainText(f"[{ts}] {msg}")
            self.status.showMessage(msg)

        def _set_conn_pill(self, state: str, text: str) -> None:
            if state == self._last_state and self.lbl_conn.text() == text:
                return
            self._last_state = state
            obj = {"online": "PillOnline", "menu": "PillMenu", "offline": "PillOffline"}[state]
            self.lbl_conn.setObjectName(obj)
            self.lbl_conn.setText(text)
            self.lbl_conn.style().unpolish(self.lbl_conn)
            self.lbl_conn.style().polish(self.lbl_conn)

        # ------------------ 轮询与热键 ------------------ #
        def _poll_game(self) -> None:
            if not self.engine.ensure_attached():
                if self.engine.last_error:
                    self._set_conn_pill("offline", "⚠ 权限不足")
                    self.status.showMessage(self.engine.last_error)
                else:
                    self._set_conn_pill("offline", "○ 未检测到游戏")
                if self.res_rows:
                    self.res_rows.clear()
                    self.tbl_res.setRowCount(0)
                self.lbl_hope_val.setText("—")
                self.lbl_dc_val.setText("—")
                self.bar_hope.setValue(0)
                self.bar_dc.setValue(0)
                self.lbl_flags_hex.setText("EnabledCheats：—")
                for card in self.cheat_cards.values():
                    card.set_state(False)
                return

            if not self.engine.is_in_game():
                self._set_conn_pill("menu", f"● 主菜单等待读档 (PID {self.engine.pm.pid})")
                if self.res_rows:
                    self.res_rows.clear()
                    self.tbl_res.setRowCount(0)
                self.lbl_hope_val.setText("—")
                self.lbl_dc_val.setText("—")
                self.bar_hope.setValue(0)
                self.bar_dc.setValue(0)
                self.lbl_flags_hex.setText("EnabledCheats：等待进入存档")
                return

            self._set_conn_pill("online", f"● 已连接对局 (PID {self.engine.pm.pid})")

            # 更新资源列表
            entries = self.engine.read_resources(include_hidden=self.chk_show_hidden.isChecked())
            entry_keys = [e.index for e in entries]
            if entry_keys != list(self.res_rows.keys()):
                self._rebuild_resource_table(entries)
            else:
                for e in entries:
                    row_w = self.res_rows.get(e.index)
                    if row_w:
                        row_w.update_live(e)

            # 更新城邦希望/不满与作弊标志
            tel = self.engine.read_city_telemetry()
            if tel.hope_enabled:
                self.lbl_hope_val.setText(f"{tel.hope_pct:.1f}%")
                self.bar_hope.setValue(int(round(tel.hope_pct * 10)))
                self.lbl_hope_sub.setText(f"市民人数：{tel.hope_citizens}  ·  情绪保护请在「引擎功能」开启 F7/F8")
            else:
                self.lbl_hope_val.setText("未启用")
                self.bar_hope.setValue(0)
                self.lbl_hope_sub.setText("当前剧本阶段未开启希望值系统")

            if tel.dc_enabled:
                self.lbl_dc_val.setText(f"{tel.dc_pct:.1f}%")
                self.bar_dc.setValue(int(round(tel.dc_pct * 10)))
                self.lbl_dc_sub.setText(f"市民人数：{tel.dc_citizens}  ·  游戏运行中实时按市民组件重算")
            else:
                self.lbl_dc_val.setText("未启用")
                self.bar_dc.setValue(0)
                self.lbl_dc_sub.setText("当前剧本阶段未开启不满值系统")

            self.lbl_flags_hex.setText(f"EnabledCheats：0x{tel.enabled_cheats:08X}")
            for bit, card in self.cheat_cards.items():
                card.set_state(bool(tel.enabled_cheats & bit))

        def _rebuild_resource_table(self, entries: Optional[list[fp.ResourceEntry]] = None) -> None:
            if entries is None:
                entries = self.engine.read_resources(include_hidden=self.chk_show_hidden.isChecked())
            self.res_rows.clear()
            self.tbl_res.setRowCount(len(entries))
            for row, res in enumerate(entries):
                rw = ResourceRowWidget(res, self)
                self.res_rows[res.index] = rw
                self.tbl_res.setCellWidget(row, 0, rw.lbl_name)
                self.tbl_res.setCellWidget(row, 1, rw.lbl_cur)
                self.tbl_res.setCellWidget(row, 2, rw.lbl_cap)
                self.tbl_res.setCellWidget(row, 3, rw.ops_widget)

        def _poll_hotkeys(self) -> None:
            if not self.chk_hotkeys.isChecked():
                return
            if not self.engine.is_in_game():
                return
            for cd in fp.CHEAT_DEFS:
                if not cd.vk:
                    continue
                down = bool(wm.user32.GetAsyncKeyState(cd.vk) & 0x8000)
                was = self._hk_prev_down.get(cd.vk, False)
                self._hk_prev_down[cd.vk] = down
                if down and not was:
                    self._on_toggle_cheat(cd, from_hotkey=True)

        # ------------------ 资源操作 ------------------ #
        def _require_in_game(self) -> bool:
            if not self.engine.ensure_attached() or not self.engine.is_in_game():
                QMessageBox.information(self, "提示", "尚未检测到已载入存档的《冰汽时代》对局。\n请先启动游戏并进入城市界面。")
                return False
            return True

        def apply_resource_value(self, index: int, value: int, name: str) -> None:
            if not self._require_in_game():
                return
            ok, rb_amt, rb_cap = self.engine.set_resource(index, value, auto_lift_cap=True)
            if ok:
                self.log(f"资源已设置：{name} -> {rb_amt:,}（上限 {rb_cap:,}）")
            else:
                self.log(f"资源写入失败：{name}")
            self._poll_game()

        def add_resource_value(self, index: int, delta: int, name: str) -> None:
            if not self._require_in_game():
                return
            ok, rb_amt, rb_cap = self.engine.add_resource(index, delta, auto_lift_cap=True)
            if ok:
                self.log(f"资源已增加：{name} +{delta} -> {rb_amt:,}（上限 {rb_cap:,}）")
                rw = self.res_rows.get(index)
                if rw:
                    rw.spin.setValue(rb_amt)
            else:
                self.log(f"资源增加失败：{name}")
            self._poll_game()

        def fill_resource_to_cap(self, index: int, name: str) -> None:
            if not self._require_in_game():
                return
            ok, rb_amt, rb_cap = self.engine.fill_to_cap(index)
            if ok:
                self.log(f"资源已补满上限：{name} -> {rb_amt:,} / {rb_cap:,}")
                rw = self.res_rows.get(index)
                if rw:
                    rw.spin.setValue(rb_amt)
            else:
                self.log(f"资源补满失败：{name}")
            self._poll_game()

        def lift_resource_cap(self, index: int, cap: int, name: str) -> None:
            if not self._require_in_game():
                return
            ok, rb_cap = self.engine.set_resource_cap(index, cap)
            if ok:
                self.log(f"仓库上限已调整：{name} 上限 -> {rb_cap:,}")
            else:
                self.log(f"仓库上限调整失败：{name}")
            self._poll_game()

        def _on_fill_all(self, min_cap: int = 0) -> None:
            if not self._require_in_game():
                return
            cnt = self.engine.fill_all_visible(min_cap=min_cap)
            if min_cap > 0:
                self.log(f"已将 {cnt} 项可见资源扩容并补满至 {min_cap:,}。")
            else:
                self.log(f"已将 {cnt} 项可见资源补满至当前仓库上限。")
            self._poll_game()

        def _on_lift_all_caps(self, target_cap: int) -> None:
            if not self._require_in_game():
                return
            cnt = self.engine.lift_all_visible_caps(target_cap)
            self.log(f"已将 {cnt} 项可见资源仓库上限提升至 {target_cap:,}。")
            self._poll_game()

        # ------------------ 引擎作弊操作 ------------------ #
        def _on_toggle_cheat(self, cdef: fp.CheatDef, from_hotkey: bool = False) -> None:
            if not self.engine.is_in_game():
                if not from_hotkey:
                    self._require_in_game()
                return
            ok, want, rb = self.engine.toggle_cheat_bit(cdef.bit)
            src = f"热键 {cdef.hotkey}" if from_hotkey else "按钮"
            if ok:
                state_str = "开启" if want else "关闭"
                self.log(f"[{src}] {cdef.name} 已{state_str}（Flags=0x{rb:08X}）")
                card = self.cheat_cards.get(cdef.bit)
                if card:
                    card.set_state(want)
                self.lbl_flags_hex.setText(f"EnabledCheats：0x{rb:08X}")
            else:
                self.log(f"[{src}] 切换 {cdef.name} 失败。")

        def _on_clear_cheats(self) -> None:
            if not self._require_in_game():
                return
            ok, rb = self.engine.clear_trainer_cheats()
            if ok:
                self.log(f"已清空全部修改器标志，保留游戏默认位（Flags=0x{rb:08X}）。")
            else:
                self.log(f"清空标志未完全生效（Flags=0x{rb:08X}）。")
            self._poll_game()

        # ------------------ 云存档操作 ------------------ #
        def _refresh_cloud_info(self) -> None:
            self._remote_dirs = cloud_saves.find_cloud_save_dirs()
            if self._remote_dirs:
                self._active_remote_dir = self._remote_dirs[0]
                self.lbl_cloud_path.setText(f"检测到云存档目录：{self._active_remote_dir}")
                files = cloud_saves.list_cloud_files(self._active_remote_dir)
                self.tbl_cloud.setRowCount(len(files))
                for r, entry in enumerate(files):
                    dt = datetime.datetime.fromtimestamp(entry.mtime).strftime("%Y-%m-%d %H:%M:%S")
                    self.tbl_cloud.setItem(r, 0, QTableWidgetItem(entry.rel_path))
                    it_sz = QTableWidgetItem(cloud_saves.format_size(entry.size))
                    it_sz.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                    self.tbl_cloud.setItem(r, 1, it_sz)
                    self.tbl_cloud.setItem(r, 2, QTableWidgetItem(dt))
            else:
                self._active_remote_dir = ""
                self.lbl_cloud_path.setText("未检测到 Steam 云存档目录（userdata\\*\\323190\\remote\\）。")
                self.tbl_cloud.setRowCount(0)

            baks = cloud_saves.list_backups()
            self.tbl_backups.setRowCount(len(baks))
            for r, b in enumerate(baks):
                self.tbl_backups.setItem(r, 0, QTableWidgetItem(b.name))
                it_c = QTableWidgetItem(str(b.file_count))
                it_c.setTextAlignment(Qt.AlignCenter)
                self.tbl_backups.setItem(r, 1, it_c)
                it_s = QTableWidgetItem(cloud_saves.format_size(b.total_bytes))
                it_s.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                self.tbl_backups.setItem(r, 2, it_s)
                self.tbl_backups.setItem(r, 3, QTableWidgetItem(b.created_at.replace("T", " ")))

        def _on_backup_saves(self) -> None:
            if not self._active_remote_dir:
                self._refresh_cloud_info()
            if not self._active_remote_dir:
                QMessageBox.warning(self, "提示", "未检测到 Steam 云存档目录，请确认 Steam 与 Frostpunk 已安装。")
                return
            try:
                dest, cnt, total = cloud_saves.backup_cloud_saves(self._active_remote_dir)
                self.log(f"云存档独立备份成功：{cnt} 个文件（{cloud_saves.format_size(total)}）-> {dest}")
                QMessageBox.information(
                    self,
                    "备份完成",
                    f"已安全备份 {cnt} 个云存档文件（{cloud_saves.format_size(total)}）至非云端独立目录：\n{dest}",
                )
                self._refresh_cloud_info()
            except Exception as exc:
                self.log(f"云存档备份失败：{exc}")
                QMessageBox.critical(self, "备份失败", str(exc))

        def _on_restore_backup(self) -> None:
            if wm.find_pid_by_name(fp.EXE_NAME):
                QMessageBox.warning(
                    self,
                    "已拦截还原",
                    "检测到 Frostpunk.exe 正在运行！\n为防止与游戏自动存档及 Steam 云同步冲突，请先退出游戏后再还原备份。",
                )
                return
            if not self._active_remote_dir:
                QMessageBox.warning(self, "提示", "未检测到目标 Steam 云存档目录。")
                return
            row = self.tbl_backups.currentRow()
            if row < 0:
                QMessageBox.information(self, "提示", "请先在历史备份列表中选中一条备份。")
                return
            baks = cloud_saves.list_backups()
            if row >= len(baks):
                return
            chosen = baks[row]
            ans = QMessageBox.question(
                self,
                "确认还原",
                f"确定将备份「{chosen.name}」覆盖还原到 Steam 云存档目录吗？\n\n建议还原前先保留一份当前存档的新备份。",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            if ans != QMessageBox.Yes:
                return
            try:
                cnt, mismatches = cloud_saves.restore_backup(chosen.path, self._active_remote_dir)
                if mismatches:
                    self.log(f"还原完成但存在哈希不一致文件：{mismatches}")
                    QMessageBox.warning(self, "校验异常", f"已还原 {cnt} 个文件，但以下文件 SHA256 不一致：\n" + "\n".join(mismatches))
                else:
                    self.log(f"还原成功并已通过 SHA256 校验：{chosen.name}（{cnt} 个文件）。")
                    QMessageBox.information(self, "还原成功", f"已还原 {cnt} 个文件，全部 SHA256 校验完全一致。")
                self._refresh_cloud_info()
            except Exception as exc:
                self.log(f"还原失败：{exc}")
                QMessageBox.critical(self, "还原失败", str(exc))

        def _on_open_backup_dir(self) -> None:
            root = cloud_saves.default_backup_root()
            os.makedirs(root, exist_ok=True)
            try:
                os.startfile(root)  # type: ignore[attr-defined]
            except OSError as exc:
                QMessageBox.warning(self, "提示", f"无法打开目录：{exc}")

        def _on_launch_steam(self) -> None:
            if cloud_saves.launch_via_steam():
                self.log("已发送 Steam 协议启动指令：steam://rungameid/323190")
            else:
                self.log("Steam 协议启动失败。")

        def _on_diag_snapshot(self) -> None:
            self.engine.ensure_attached()
            txt = self.engine.diagnostics_text()
            self.txt_diag.setPlainText(txt)
            self.log("已刷新只读内存诊断快照。")

        def closeEvent(self, event) -> None:
            self.hk_timer.stop()
            self.poll_timer.stop()
            if self.chk_clear_on_exit.isChecked() and self.engine.is_in_game():
                ok, rb = self.engine.clear_trainer_cheats()
                if ok:
                    self.log(f"退出前已清空修改器标志（Flags=0x{rb:08X}）。")
            self.engine.detach()
            super().closeEvent(event)

    # Enable High-DPI scaling
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet(APP_QSS)

    # Set Windows AppUserModelID so taskbar uses our icon cleanly
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("yizang215.frostpunk.trainer.v1")
    except Exception:
        pass

    win = MainWindow()
    win.show()
    return app.exec_()


def main() -> int:
    parser = argparse.ArgumentParser(description="Frostpunk Trainer v1.0.0")
    parser.add_argument("--backup-saves", action="store_true", help="备份 Steam 云存档至非云端独立目录")
    parser.add_argument("--launch", action="store_true", help="通过 steam://rungameid/323190 启动游戏")
    parser.add_argument("--probe", action="store_true", help="输出当前游戏内存只读诊断信息")
    args = parser.parse_args()

    cli_rc = run_cli(args)
    if cli_rc != -1:
        return cli_rc
    return launch_gui()


if __name__ == "__main__":
    raise SystemExit(main())
