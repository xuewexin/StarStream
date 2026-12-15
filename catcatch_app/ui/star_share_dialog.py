"""
StarStream Downloader - Periodic GitHub Star & Share Prompt Dialog
按周期自动弹出请求给作者点 Star 并分享给好友的弹窗（关闭后等待下一周期再弹出）
"""
import time
from PyQt5.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QApplication, QFrame
)
from PyQt5.QtCore import Qt, QUrl
from PyQt5.QtGui import QDesktopServices

from catcatch_app.core.config import config, APP_VERSION
from catcatch_app.ui.icons import get_icon, get_app_icon, get_app_logo_pixmap
from catcatch_app.ui.styles import get_current_theme

GITHUB_REPO_URL = "https://github.com/xuewexin/StarStream"
SHARE_TEXT = (
    "推荐一款全平台免费开源音视频嗅探与下载器 StarStream Pro（PC + Android + 浏览器扩展）："
    "支持 M3U8 去广告合并、全网解析、FFmpeg 工具箱，免费开源！项目地址：https://github.com/xuewexin/StarStream"
)


def should_show_star_prompt() -> bool:
    weeks = max(1, int(config.get("star_prompt_period_weeks", 1) or 1))
    last_ts = int(config.get("star_prompt_last_shown", 0) or 0)
    now_ts = int(time.time())
    return (now_ts - last_ts) >= weeks * 7 * 86400


def mark_star_prompt_dismissed():
    config.set("star_prompt_last_shown", int(time.time()))


class StarShareDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"支持 StarStream Pro {APP_VERSION}")
        self.setWindowIcon(get_app_icon())
        self.setMinimumWidth(480)
        self.setMaximumWidth(540)
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowContextHelpButtonHint)
        self._init_ui()

    def _init_ui(self):
        th = get_current_theme()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 18)
        layout.setSpacing(14)

        # 顶部主视觉卡片
        card = QFrame()
        card.setStyleSheet(
            f"QFrame {{ background:{th['bg_card']}; border:1px solid {th['border']}; border-radius:12px; }}"
        )
        cl = QVBoxLayout(card)
        cl.setContentsMargins(18, 16, 18, 16)
        cl.setSpacing(10)

        hdr = QHBoxLayout()
        hdr.setSpacing(12)
        badge = QLabel()
        badge.setFixedSize(48, 48)
        badge.setAlignment(Qt.AlignCenter)
        badge.setPixmap(get_app_logo_pixmap(42))
        badge.setStyleSheet(
            f"background:{th['bg_panel']}; border:1.5px solid {th['accent']}; border-radius:24px; padding:2px;"
        )
        hdr.addWidget(badge)

        title_col = QVBoxLayout()
        title_col.setSpacing(3)
        title = QLabel("如果星流下载器对你有帮助，欢迎点亮 ⭐ Star！")
        title.setStyleSheet(f"font-size:15px; font-weight:700; color:{th['text_main']}; border:none; background:transparent;")
        title.setWordWrap(True)
        sub = QLabel(f"StarStream Pro {APP_VERSION} · 全开源免费无广告")
        sub.setStyleSheet(f"font-size:11.5px; font-weight:600; color:{th['accent']}; border:none; background:transparent;")
        title_col.addWidget(title)
        title_col.addWidget(sub)
        hdr.addLayout(title_col, 1)
        cl.addLayout(hdr)

        desc = QLabel(
            "您的每一颗 Star 都是持续更新适配网站、打磨三端体验的最大动力。\n"
            "如果觉得好用，也欢迎把项目分享给身边的朋友！"
        )
        desc.setWordWrap(True)
        desc.setStyleSheet(
            f"color:{th['text_muted']}; font-size:12.5px; line-height:1.55; border:none; background:transparent;"
        )
        cl.addWidget(desc)

        link_box = QLabel(f"开源主页：{GITHUB_REPO_URL}")
        link_box.setTextInteractionFlags(Qt.TextSelectableByMouse)
        link_box.setWordWrap(True)
        link_box.setStyleSheet(
            f"background:{th['bg_panel']}; color:{th['accent']}; border:1px solid {th['border']}; "
            f"border-radius:8px; padding:8px 12px; font-size:12px;"
        )
        cl.addWidget(link_box)
        layout.addWidget(card)

        btn_style_pad = "QPushButton { padding: 8px 14px; font-size: 12.5px; min-height: 22px; }"
        act_row = QHBoxLayout()
        act_row.setSpacing(10)
        btn_star = QPushButton("前往 GitHub 点亮 Star")
        btn_star.setIcon(get_icon("star", "#ffffff", 16))
        btn_star.setProperty("class", "primary")
        btn_star.setStyleSheet(btn_style_pad)
        btn_star.clicked.connect(self._open_star)
        act_row.addWidget(btn_star, 1)

        btn_share = QPushButton("复制分享链接给好友")
        btn_share.setIcon(get_icon("copy", th["accent"], 16))
        btn_share.setStyleSheet(btn_style_pad)
        btn_share.clicked.connect(self._copy_share)
        act_row.addWidget(btn_share, 1)
        layout.addLayout(act_row)

        self.lbl_toast = QLabel("")
        self.lbl_toast.setStyleSheet("color:#4ade80; font-size:12px; font-weight:600;")
        self.lbl_toast.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.lbl_toast)

        bot = QHBoxLayout()
        bot.addStretch()
        btn_later = QPushButton("暂不，下次再说")
        btn_later.setStyleSheet("QPushButton { padding: 6px 16px; font-size: 12px; }")
        btn_later.clicked.connect(self.accept)
        bot.addWidget(btn_later)
        layout.addLayout(bot)

    def _open_star(self):
        QDesktopServices.openUrl(QUrl(GITHUB_REPO_URL))
        mark_star_prompt_dismissed()
        self.accept()

    def _copy_share(self):
        QApplication.clipboard().setText(SHARE_TEXT)
        self.lbl_toast.setText("✅ 已复制软件推荐语与下载链接，快去粘贴分享给好友吧！")

    def done(self, r):
        mark_star_prompt_dismissed()
        super().done(r)
