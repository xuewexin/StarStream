"""
CatCatch Downloader - Modern Desktop Popup Notification Dialog
提供下载完成与下载失败时屏幕右下角现代化桌面悬浮弹窗提醒
"""
import os
import subprocess
from PyQt5.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, 
    QFrame, QApplication, QWidget, QDesktopWidget
)
from PyQt5.QtCore import Qt, QTimer, QPoint, QPropertyAnimation, QEasingCurve
from PyQt5.QtGui import QColor, QFont

from .icons import get_icon, get_app_icon
from .styles import get_current_theme
from .task_log_dialog import TaskLogDialog
from catcatch_app.core.i18n import t


class DownloadNotifyDialog(QDialog):
    """
    屏幕右下角任务完成/失败弹窗提醒框
    """
    def __init__(self, task_data, is_success=True, parent=None):
        super().__init__(parent)
        self.task = dict(task_data)
        self.is_success = is_success
        self.output_file = self.task.get("output_file", "")
        self._auto_close_seconds = 12

        self.setWindowFlags(
            Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.SubWindow
        )
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.resize(380, 160)
        self._init_ui()
        self._position_bottom_right()

        # 倒计时自动关闭定时器
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._on_tick)
        self._timer.start(1000)

    def _init_ui(self):
        th = get_current_theme()
        is_light = th.get("is_light", False)
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)

        self.card = QFrame()
        accent_color = ("#16a34a" if is_light else "#22c55e") if self.is_success else ("#dc2626" if is_light else "#ef4444")
        bg_color = th["bg_panel"]
        border_color = ("#16a34a" if self.is_success else "#dc2626") if is_light else ("#2e7d32" if self.is_success else "#7f1d1d")

        self.card.setStyleSheet(f"""
            QFrame {{
                background-color: {bg_color};
                border: 1.5px solid {border_color};
                border-radius: 10px;
            }}
        """)
        card_layout = QVBoxLayout(self.card)
        card_layout.setContentsMargins(14, 12, 14, 12)
        card_layout.setSpacing(8)

        top_row = QHBoxLayout()
        lbl_icon = QLabel()
        lbl_icon.setPixmap(get_icon("check" if self.is_success else "alert", accent_color, 20).pixmap(20, 20))
        top_row.addWidget(lbl_icon)

        st_title = t("nof_title_ok") if self.is_success else t("nof_title_fail")
        lbl_header = QLabel(st_title)
        lbl_header.setStyleSheet(f"font-weight: 700; font-size: 13px; color: {accent_color}; border: none;")
        top_row.addWidget(lbl_header, 1)

        self.lbl_countdown = QLabel(f"{self._auto_close_seconds}s")
        self.lbl_countdown.setStyleSheet(f"color: {th['text_muted']}; font-size: 11px; border: none;")
        top_row.addWidget(self.lbl_countdown)

        btn_close = QPushButton("×")
        btn_close.setFixedSize(18, 18)
        btn_close.setStyleSheet(f"""
            QPushButton {{
                background: transparent;
                border: none;
                color: {th['text_muted']};
                font-size: 15px;
                font-weight: bold;
            }}
            QPushButton:hover {{
                color: {th['text']};
            }}
        """)
        btn_close.clicked.connect(self.close)
        top_row.addWidget(btn_close)
        card_layout.addLayout(top_row)

        title_text = self.task.get("title") or t("nof_unnamed")
        lbl_task_title = QLabel(title_text)
        lbl_task_title.setWordWrap(True)
        lbl_task_title.setStyleSheet(f"font-weight: 600; font-size: 12px; color: {th['text']}; border: none;")
        card_layout.addWidget(lbl_task_title)

        if self.is_success:
            res_str = self.task.get("resolution") or ""
            dur_str = self.task.get("duration") or ""
            meta_parts = []
            if res_str:
                meta_parts.append(t("nof_spec", res=res_str))
            if dur_str:
                meta_parts.append(t("nof_dur", dur=dur_str))
            meta_text = " | ".join(meta_parts) if meta_parts else t("nof_mp4_ok")
            lbl_meta = QLabel(meta_text)
            lbl_meta.setStyleSheet(f"color: {th['text_secondary']}; font-size: 11px; border: none;")
            card_layout.addWidget(lbl_meta)
        else:
            reason = self.task.get("error_reason") or self.task.get("error_msg") or t("nof_fail_msg")
            lbl_err = QLabel(t("nof_reason", err=reason))
            lbl_err.setWordWrap(True)
            err_col = "#dc2626" if is_light else "#fca5a5"
            lbl_err.setStyleSheet(f"color: {err_col}; font-size: 11px; border: none;")
            card_layout.addWidget(lbl_err)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)

        if self.is_success:
            btn_play = QPushButton(t("nof_play"))
            btn_play.setIcon(get_icon("play", "#ffffff", 12))
            btn_play.setStyleSheet("""
                QPushButton {
                    background-color: #16a34a;
                    border: none;
                    border-radius: 4px;
                    color: #ffffff;
                    font-weight: 600;
                    font-size: 11px;
                    padding: 4px 10px;
                }
                QPushButton:hover {
                    background-color: #15803d;
                }
            """)
            btn_play.clicked.connect(self._action_play)
            btn_row.addWidget(btn_play)

            btn_folder = QPushButton(t("nof_open_dir"))
            btn_folder.setIcon(get_icon("folder", th["text_secondary"], 12))
            btn_folder.setStyleSheet(f"""
                QPushButton {{
                    background-color: {th['bg_card']};
                    border: 1px solid {th['border']};
                    border-radius: 4px;
                    color: {th['text']};
                    font-size: 11px;
                    padding: 4px 10px;
                }}
                QPushButton:hover {{
                    background-color: {th['bg_hover']};
                }}
            """)
            btn_folder.clicked.connect(self._action_open_dir)
            btn_row.addWidget(btn_folder)
        else:
            btn_view_log = QPushButton(t("nof_view_log"))
            btn_view_log.setIcon(get_icon("log", "#ffffff", 12))
            btn_view_log.setStyleSheet("""
                QPushButton {
                    background-color: #dc2626;
                    border: none;
                    border-radius: 4px;
                    color: #ffffff;
                    font-weight: 600;
                    font-size: 11px;
                    padding: 4px 12px;
                }
                QPushButton:hover {
                    background-color: #b91c1c;
                }
            """)
            btn_view_log.clicked.connect(self._action_view_log)
            btn_row.addWidget(btn_view_log)

        btn_row.addStretch()

        btn_dismiss = QPushButton(t("nof_got_it"))
        btn_dismiss.setStyleSheet(f"""
            QPushButton {{
                background: transparent;
                border: 1px solid {th['border']};
                border-radius: 4px;
                color: {th['text_secondary']};
                font-size: 11px;
                padding: 4px 10px;
            }}
            QPushButton:hover {{
                background: {th['bg_hover']};
                color: {th['text']};
            }}
        """)
        btn_dismiss.clicked.connect(self.close)
        btn_row.addWidget(btn_dismiss)

        card_layout.addLayout(btn_row)
        main_layout.addWidget(self.card)

    def _position_bottom_right(self):
        screen = QApplication.primaryScreen()
        if screen:
            rect = screen.availableGeometry()
            x = rect.x() + rect.width() - self.width() - 20
            y = rect.y() + rect.height() - self.height() - 20
            self.move(x, y)

    def _on_tick(self):
        self._auto_close_seconds -= 1
        if self._auto_close_seconds <= 0:
            self._timer.stop()
            self.close()
        else:
            self.lbl_countdown.setText(f"{self._auto_close_seconds}s")

    def _action_play(self):
        out_p = self.output_file or self.task.get("output_file", "")
        if out_p and os.path.exists(out_p):
            try:
                os.startfile(out_p)
            except Exception:
                pass
        self.close()

    def _action_open_dir(self):
        out_p = self.output_file or self.task.get("output_file", "")
        if out_p and os.path.exists(out_p):
            try:
                if os.name == "nt":
                    subprocess.Popen(["explorer", "/select," + os.path.normpath(out_p)])
                else:
                    subprocess.Popen(["xdg-open", os.path.dirname(out_p)])
            except Exception:
                pass
        else:
            s_dir = self.task.get("save_dir", "")
            if s_dir and os.path.exists(s_dir):
                try:
                    os.startfile(s_dir)
                except Exception:
                    pass
        self.close()

    def _action_view_log(self):
        self.close()
        dlg = TaskLogDialog(self.task, self.parent())
        dlg.exec_()
