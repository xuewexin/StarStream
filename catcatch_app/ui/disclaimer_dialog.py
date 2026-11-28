"""
CatCatch Downloader - Legal Disclaimer Dialog (高对比度免责声明弹窗)
彻底修复文本发黑看不清的问题，提供深色高对比度、清晰易读的合规提示
"""
from PyQt5.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFrame, QSizePolicy
)
from PyQt5.QtCore import Qt

from catcatch_app.core.i18n import t
from catcatch_app.ui.icons import get_icon, get_app_icon
from catcatch_app.ui.styles import get_current_theme, get_standard_font


class DisclaimerDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(t("disc_title"))
        self.setWindowIcon(get_app_icon())
        self.setMinimumWidth(640)
        self.resize(660, 460)
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowContextHelpButtonHint)

        cur_theme = get_current_theme()
        self.cur_theme = cur_theme
        self.is_light = cur_theme.get("is_light", False)

        bg_col = cur_theme["bg_main"]
        text_col = cur_theme["text"]

        self.setStyleSheet(f"""
            QDialog {{
                background-color: {bg_col};
                color: {text_col};
            }}
        """)

        self._init_ui()
        self.adjustSize()

    def _init_ui(self):
        th = self.cur_theme
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 20)
        layout.setSpacing(16)

        title_col = th["accent"]
        card_bg = th["bg_card"]
        card_border = th["border"]
        body_text_col = th["text"]

        header_layout = QHBoxLayout()
        header_layout.setSpacing(12)

        icon_lbl = QLabel()
        icon_lbl.setPixmap(get_icon("info", title_col, 32).pixmap(32, 32))
        header_layout.addWidget(icon_lbl)

        title_lbl = QLabel(t("disc_hdr"))
        title_lbl.setFont(get_standard_font(12, bold=True))
        title_lbl.setStyleSheet(f"color: {title_col}; font-weight: bold; border: none; background: transparent;")
        header_layout.addWidget(title_lbl, 1)

        layout.addLayout(header_layout)

        card = QFrame()
        card.setObjectName("disclaimerCard")
        card.setStyleSheet(f"""
            QFrame#disclaimerCard {{
                background-color: {card_bg};
                border: 1px solid {card_border};
                border-radius: 8px;
            }}
        """)
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(20, 18, 20, 18)
        card_layout.setSpacing(16)

        items = [
            ("1", t("disc_p1")),
            ("2", t("disc_p2")),
            ("3", t("disc_p3")),
            ("4", t("disc_p4")),
        ]

        badge_bg = th["bg_hover"]
        badge_text = th["accent"]

        for num, text in items:
            item_row = QHBoxLayout()
            item_row.setSpacing(12)
            item_row.setAlignment(Qt.AlignTop)

            badge = QLabel(num)
            badge.setAlignment(Qt.AlignCenter)
            badge.setFont(get_standard_font(9, bold=True))
            badge.setStyleSheet(f"""
                background-color: {badge_bg};
                color: {badge_text};
                font-weight: bold;
                border: none;
                border-radius: 4px;
                padding: 0px;
            """)
            badge.setFixedSize(24, 24)
            item_row.addWidget(badge)

            text_lbl = QLabel(text)
            text_lbl.setWordWrap(True)
            text_lbl.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
            text_lbl.setFont(get_standard_font(10))
            text_lbl.setStyleSheet(f"color: {body_text_col}; border: none; padding: 0px; background: transparent;")
            item_row.addWidget(text_lbl, 1)

            card_layout.addLayout(item_row)

        layout.addWidget(card)

        btn_layout = QHBoxLayout()
        btn_layout.addStretch()

        ok_btn = QPushButton(t("disc_ok"))
        ok_btn.setFixedSize(160, 36)
        ok_btn.setFont(get_standard_font(10, bold=True))
        ok_btn.setProperty("class", "primary")
        ok_btn.setCursor(Qt.PointingHandCursor)
        ok_btn.clicked.connect(self.accept)
        btn_layout.addWidget(ok_btn)

        layout.addLayout(btn_layout)
