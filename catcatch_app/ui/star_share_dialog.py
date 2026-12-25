"""
StarStream Downloader - Periodic GitHub Star & Share Prompt Dialog
按周期自动弹出请求给作者点 Star 并分享给好友的弹窗（关闭后等待下一周期再弹出）
"""
import time
from PyQt5.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QApplication, QFrame, QSizePolicy
)
from PyQt5.QtCore import Qt, QUrl, QTimer
from PyQt5.QtGui import QDesktopServices, QCursor

from catcatch_app.core.config import config, APP_VERSION
from catcatch_app.ui.icons import get_icon, get_app_icon, get_app_logo_pixmap
from catcatch_app.ui.styles import get_current_theme

GITHUB_REPO_URL = "https://github.com/xuewexin/StarStream"
GITHUB_REPO_SHORT = "github.com/xuewexin/StarStream"
SHARE_TEXT = (
    "推荐一款全平台免费开源音视频嗅探与下载器 StarStream Pro（PC + Android + 浏览器扩展）："
    "支持 M3U8 去广告合并、全网解析、FFmpeg 工具箱，免费开源！项目地址：https://github.com/xuewexin/StarStream"
)


def should_show_star_prompt() -> bool:
    # 每次升级到新版本后首次启动必弹一次
    if str(config.get("star_prompt_last_version", "") or "").strip() != APP_VERSION:
        return True
    weeks = max(1, int(config.get("star_prompt_period_weeks", 1) or 1))
    last_ts = int(config.get("star_prompt_last_shown", 0) or 0)
    now_ts = int(time.time())
    return (now_ts - last_ts) >= weeks * 7 * 86400


def mark_star_prompt_dismissed():
    config.set("star_prompt_last_shown", int(time.time()))
    config.set("star_prompt_last_version", APP_VERSION)


class StarShareDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"支持 StarStream {APP_VERSION}")
        self.setWindowIcon(get_app_icon())
        self.setFixedWidth(440)
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowContextHelpButtonHint)
        self._copy_reset_timer = QTimer(self)
        self._copy_reset_timer.setSingleShot(True)
        self._copy_reset_timer.timeout.connect(self._reset_copy_btn)
        self._init_ui()
        self.adjustSize()

    def _init_ui(self):
        th = get_current_theme()
        is_light = bool(th.get("is_light"))

        # 暖金色强调体系（与宣传页 Star 按钮保持视觉统一）
        gold_bg = "#C27B12" if is_light else "#F5B83D"
        gold_hover = "#A6680E" if is_light else "#FBC961"
        gold_fg = "#FFFFFF" if is_light else "#1F1402"
        gold_soft = "rgba(194, 123, 18, 0.12)" if is_light else "rgba(245, 184, 61, 0.14)"
        gold_border = "rgba(194, 123, 18, 0.28)" if is_light else "rgba(245, 184, 61, 0.30)"

        surface_bg = th["bg_card"]
        panel_bg = th["bg_panel"]
        border_col = th["border"]
        text_main = th["text_main"]
        text_muted = th["text_muted"]
        accent = th["accent"]
        ok_col = "#15803D" if is_light else "#4ADE80"

        self.setStyleSheet(f"QDialog {{ background: {panel_bg}; }}")

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 20, 20, 16)
        root.setSpacing(14)

        # 主视觉卡片（居中排版，留白克制均衡）
        card = QFrame()
        card.setObjectName("starHeroCard")
        card.setStyleSheet(
            f"QFrame#starHeroCard {{ background: {surface_bg}; border: 1px solid {border_col}; border-radius: 14px; }}"
        )
        cl = QVBoxLayout(card)
        cl.setContentsMargins(24, 24, 24, 20)
        cl.setSpacing(10)

        # Logo 徽章（柔和光晕底圈，避免生硬粗蓝边）
        logo_wrap = QHBoxLayout()
        logo_wrap.addStretch()
        badge = QLabel()
        badge.setFixedSize(64, 64)
        badge.setAlignment(Qt.AlignCenter)
        badge.setPixmap(get_app_logo_pixmap(48))
        badge.setStyleSheet(
            f"background: {gold_soft}; border: 1px solid {gold_border}; border-radius: 32px;"
        )
        logo_wrap.addWidget(badge)
        logo_wrap.addStretch()
        cl.addLayout(logo_wrap)
        cl.addSpacing(6)

        # 版本与开源胶囊
        pill_wrap = QHBoxLayout()
        pill_wrap.addStretch()
        pill = QLabel(f"StarStream Pro {APP_VERSION}  ·  MIT 开源免费")
        pill.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
        pill.setAlignment(Qt.AlignCenter)
        pill.setStyleSheet(
            f"background: {gold_soft}; color: {'#9A5B06' if is_light else '#FCD377'}; "
            f"border: 1px solid {gold_border}; border-radius: 11px; "
            f"padding: 3px 12px; margin: 0; font-size: 11px; font-weight: 600;"
        )
        pill_wrap.addWidget(pill)
        pill_wrap.addStretch()
        cl.addLayout(pill_wrap)

        cl.addSpacing(2)

        title = QLabel("如果星流帮到了你，点亮一颗 Star 吧")
        title.setAlignment(Qt.AlignCenter)
        title.setWordWrap(True)
        title.setStyleSheet(
            f"font-size: 16.5px; font-weight: 700; color: {text_main}; border: none; background: transparent;"
        )
        cl.addWidget(title)

        desc = QLabel(
            "软件永久免费、无广告、本地运行。\n你的每一颗 Star 都是持续适配新网站与打磨三端体验的最大动力。"
        )
        desc.setAlignment(Qt.AlignCenter)
        desc.setWordWrap(True)
        desc.setStyleSheet(
            f"color: {text_muted}; font-size: 12.5px; line-height: 1.6; border: none; background: transparent;"
        )
        cl.addWidget(desc)

        cl.addSpacing(4)

        # 简洁仓库链接条（点击直达 GitHub）
        repo_btn = QPushButton(f"  {GITHUB_REPO_SHORT}  ↗")
        repo_btn.setCursor(QCursor(Qt.PointingHandCursor))
        repo_btn.setFixedHeight(34)
        repo_btn.setIcon(get_icon("globe", accent, 14))
        repo_btn.setStyleSheet(
            f"QPushButton {{ background: {panel_bg}; color: {accent}; border: 1px solid {border_col}; "
            f"border-radius: 8px; min-height: 32px; max-height: 32px; padding: 0 14px; margin: 0; font-size: 12px; font-weight: 600; }}"
            f"QPushButton:hover {{ border-color: {accent}; }}"
        )
        repo_btn.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(GITHUB_REPO_URL)))
        cl.addWidget(repo_btn)

        root.addWidget(card)

        # 主操作按钮行（金色主按钮 + 浅框副按钮）
        act_row = QHBoxLayout()
        act_row.setSpacing(10)

        btn_star = QPushButton(" 前往 GitHub 点 Star")
        btn_star.setCursor(QCursor(Qt.PointingHandCursor))
        btn_star.setIcon(get_icon("star", gold_fg, 16))
        btn_star.setFixedHeight(40)
        btn_star.setStyleSheet(
            f"QPushButton {{ background: {gold_bg}; color: {gold_fg}; border: 1px solid {gold_bg}; "
            f"border-radius: 10px; min-height: 38px; max-height: 38px; padding: 0 16px; margin: 0; font-size: 13px; font-weight: 700; }}"
            f"QPushButton:hover {{ background: {gold_hover}; border-color: {gold_hover}; }}"
        )
        btn_star.clicked.connect(self._open_star)
        act_row.addWidget(btn_star, 12)

        self.btn_share = QPushButton(" 复制分享链接")
        self.btn_share.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_share.setIcon(get_icon("copy", accent, 15))
        self.btn_share.setFixedHeight(40)
        self.btn_share.setStyleSheet(
            f"QPushButton {{ background: {surface_bg}; color: {text_main}; border: 1px solid {border_col}; "
            f"border-radius: 10px; min-height: 38px; max-height: 38px; padding: 0 14px; margin: 0; font-size: 12.5px; font-weight: 600; }}"
            f"QPushButton:hover {{ border-color: {accent}; color: {accent}; }}"
        )
        self.btn_share.clicked.connect(self._copy_share)
        act_row.addWidget(self.btn_share, 9)

        self._share_ok_style = (
            f"QPushButton {{ background: {surface_bg}; color: {ok_col}; border: 1px solid {ok_col}; "
            f"border-radius: 10px; min-height: 38px; max-height: 38px; padding: 0 14px; margin: 0; font-size: 12.5px; font-weight: 600; }}"
        )
        self._share_def_style = self.btn_share.styleSheet()
        self._accent = accent
        self._ok_col = ok_col

        root.addLayout(act_row)

        # 底部轻量关闭链接（无多余空白占位）
        bot = QHBoxLayout()
        bot.addStretch()
        btn_later = QPushButton("暂不，下次再说")
        btn_later.setCursor(QCursor(Qt.PointingHandCursor))
        btn_later.setFlat(True)
        btn_later.setStyleSheet(
            f"QPushButton {{ background: transparent; border: none; margin: 0; color: {text_muted}; "
            f"font-size: 12px; padding: 4px 10px; }}"
            f"QPushButton:hover {{ color: {text_main}; text-decoration: underline; }}"
        )
        btn_later.clicked.connect(self.accept)
        bot.addWidget(btn_later)
        bot.addStretch()
        root.addLayout(bot)

    def _open_star(self):
        QDesktopServices.openUrl(QUrl(GITHUB_REPO_URL))
        mark_star_prompt_dismissed()
        self.accept()

    def _copy_share(self):
        QApplication.clipboard().setText(SHARE_TEXT)
        self.btn_share.setIcon(get_icon("check", self._ok_col, 15))
        self.btn_share.setText(" 已复制分享链接")
        self.btn_share.setStyleSheet(self._share_ok_style)
        self._copy_reset_timer.start(2600)

    def _reset_copy_btn(self):
        self.btn_share.setIcon(get_icon("copy", self._accent, 15))
        self.btn_share.setText(" 复制分享链接")
        self.btn_share.setStyleSheet(self._share_def_style)

    def done(self, r):
        self._copy_reset_timer.stop()
        mark_star_prompt_dismissed()
        super().done(r)
