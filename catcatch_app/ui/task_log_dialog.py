"""
CatCatch Downloader - Task Log & Error Diagnostic Dialog
提供任务全生命周期控制台日志查看、出错原因深度诊断与排查建议
"""
import os
import subprocess
from PyQt5.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, 
    QPlainTextEdit, QFrame, QApplication, QWidget, QSizePolicy, QMessageBox
)
from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtGui import QFont, QColor

from .icons import get_icon, get_app_icon
from .styles import get_current_theme, get_standard_font
from ..core.i18n import t
from ..core.logger import get_logs_dir, get_master_error_log_path, diagnose_error


class TaskLogDialog(QDialog):
    def __init__(self, task_data, parent=None):
        super().__init__(parent)
        self.task = dict(task_data)
        self.setWindowTitle(t("tl_title", title=(self.task.get("title") or t("tl_detail"))[:30]))
        self.setWindowIcon(get_app_icon())
        self.resize(800, 580)
        self.setMinimumSize(650, 450)
        self._init_ui()

    def _init_ui(self):
        th = get_current_theme()
        is_light = bool(th.get("is_light"))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(14)

        # 1. 顶部任务信息摘要卡片
        info_frame = QFrame()
        info_frame.setObjectName("taskInfoCard")
        info_frame.setStyleSheet(f"""
            QFrame#taskInfoCard {{
                background-color: {th['bg_card']};
                border: 1px solid {th['border']};
                border-radius: 8px;
            }}
        """)
        info_layout = QVBoxLayout(info_frame)
        info_layout.setContentsMargins(12, 10, 12, 10)
        info_layout.setSpacing(6)

        # 标题栏与状态指示
        title_row = QHBoxLayout()
        lbl_icon = QLabel()
        status = self.task.get("status", "waiting")
        is_error = status == "error"
        if is_error:
            lbl_icon.setPixmap(get_icon("alert", "#ef4444" if is_light else "#f87171", 20).pixmap(20, 20))
        elif status == "completed":
            lbl_icon.setPixmap(get_icon("check", "#16a34a" if is_light else "#4ade80", 20).pixmap(20, 20))
        else:
            lbl_icon.setPixmap(get_icon("log", th["accent"], 20).pixmap(20, 20))
        title_row.addWidget(lbl_icon)

        title_text = self.task.get("title") or t("tl_unnamed")
        lbl_title = QLabel(title_text)
        lbl_title.setStyleSheet(f"font-weight: 700; font-size: 14px; color: {th['text_main']}; border: none; background: transparent;")
        title_row.addWidget(lbl_title, 1)

        # 状态胶囊
        if is_light:
            status_colors = {
                "completed": (t("tl_st_done"), "#dcfce7", "#15803d"),
                "error": (t("tl_st_err"), "#fee2e2", "#b91c1c"),
                "downloading": (t("tl_st_dl"), "#dbeafe", "#1d4ed8"),
                "waiting": (t("tl_st_wait"), "#fef3c7", "#b45309"),
                "paused": (t("tl_st_pause"), "#e2e8f0", "#475569"),
            }
        else:
            status_colors = {
                "completed": (t("tl_st_done"), "#065f46", "#34d399"),
                "error": (t("tl_st_err"), "#7f1d1d", "#f87171"),
                "downloading": (t("tl_st_dl"), "#1e3a8a", "#60a5fa"),
                "waiting": (t("tl_st_wait"), "#78350f", "#fbbf24"),
                "paused": (t("tl_st_pause"), "#374151", "#9ca3af"),
            }
        st_text, bg_col, text_col = status_colors.get(status, (status, th["bg_input"], th["text_muted"]))
        lbl_status_badge = QLabel(st_text)
        lbl_status_badge.setStyleSheet(f"""
            background-color: {bg_col};
            color: {text_col};
            font-size: 11px;
            font-weight: 600;
            padding: 3px 10px;
            border-radius: 10px;
            border: none;
        """)
        title_row.addWidget(lbl_status_badge)
        info_layout.addLayout(title_row)

        # 详细参数
        url_val = self.task.get("url", "")
        media_t = (self.task.get("media_type") or t("tl_unknown")).upper()
        res_val = self.task.get("resolution") or "--"
        dur_val = self.task.get("duration") or "--"
        meta_row = QHBoxLayout()
        meta_lbl = QLabel(t("tl_meta_fmt", fmt=media_t, res=res_val, dur=dur_val, tid=self.task.get("id", "--")))
        meta_lbl.setStyleSheet(f"color: {th['text_muted']}; font-size: 11px; border: none; background: transparent;")
        meta_row.addWidget(meta_lbl, 1)

        btn_copy_url = QPushButton(t("tl_copy_url"))
        btn_copy_url.setIcon(get_icon("copy", th["text_muted"], 12))
        btn_copy_url.setStyleSheet(f"""
            QPushButton {{
                background: {th['bg_input']};
                border: 1px solid {th['border']};
                border-radius: 4px;
                color: {th['text_main']};
                font-size: 11px;
                padding: 3px 10px;
            }}
            QPushButton:hover {{
                border-color: {th['accent']};
                color: {th['accent']};
            }}
        """)
        btn_copy_url.clicked.connect(self._copy_url)
        meta_row.addWidget(btn_copy_url)
        info_layout.addLayout(meta_row)

        layout.addWidget(info_frame)

        # 2. 智能错误诊断卡片 (仅当存在错误时展示)
        error_msg = self.task.get("error_msg", "")
        error_reason = self.task.get("error_reason", "")
        error_hint = self.task.get("error_hint", "")

        logs = self._get_task_logs()

        if is_error and not error_reason:
            error_reason, error_hint = diagnose_error(logs, error_msg, url_val)

        if is_error or error_reason:
            diag_bg = "#fef2f2" if is_light else "#2a1215"
            diag_bdr = "#fca5a5" if is_light else "#7f1d1d"
            diag_hdr_col = "#b91c1c" if is_light else "#fca5a5"
            diag_frame = QFrame()
            diag_frame.setObjectName("diagAlertCard")
            diag_frame.setStyleSheet(f"""
                QFrame#diagAlertCard {{
                    background-color: {diag_bg};
                    border: 1px solid {diag_bdr};
                    border-radius: 8px;
                }}
            """)
            diag_layout = QVBoxLayout(diag_frame)
            diag_layout.setContentsMargins(12, 10, 12, 10)
            diag_layout.setSpacing(6)

            diag_header = QHBoxLayout()
            lbl_warn_ico = QLabel()
            lbl_warn_ico.setPixmap(get_icon("alert", "#dc2626" if is_light else "#f87171", 16).pixmap(16, 16))
            diag_header.addWidget(lbl_warn_ico)

            lbl_diag_title = QLabel(f"{t('tl_diag_hdr')} {error_reason}")
            lbl_diag_title.setStyleSheet(f"font-weight: 700; color: {diag_hdr_col}; font-size: 13px; border: none; background: transparent;")
            diag_header.addWidget(lbl_diag_title, 1)
            diag_layout.addLayout(diag_header)

            if error_hint:
                lbl_hint = QLabel(error_hint)
                lbl_hint.setWordWrap(True)
                lbl_hint.setStyleSheet(f"color: {th['text_main']}; font-size: 12px; line-height: 1.4; border: none; background: transparent;")
                diag_layout.addWidget(lbl_hint)

            if error_msg and error_msg != error_reason:
                lbl_raw = QLabel(f"{t('tl_raw_err_hdr')} {error_msg}")
                lbl_raw.setWordWrap(True)
                lbl_raw.setStyleSheet(f"color: {th['text_muted']}; font-size: 11px; border: none; background: transparent;")
                diag_layout.addWidget(lbl_raw)

            layout.addWidget(diag_frame)

        # 3. 运行日志区域
        log_header_row = QHBoxLayout()
        lbl_log_title = QLabel(t("tl_console_hdr"))
        lbl_log_title.setStyleSheet(f"font-weight: 600; color: {th['text_main']}; font-size: 12px;")
        log_header_row.addWidget(lbl_log_title, 1)

        self.lbl_toast = QLabel("")
        self.lbl_toast.setStyleSheet(f"color: {'#16a34a' if is_light else '#4ade80'}; font-size: 11px; font-weight: 600;")
        log_header_row.addWidget(self.lbl_toast)

        layout.addLayout(log_header_row)

        self.log_text = QPlainTextEdit()
        self.log_text.setReadOnly(True)
        self.log_text.setFont(get_standard_font(9))
        log_fg = "#1e293b" if is_light else "#4ade80"
        self.log_text.setStyleSheet(f"""
            QPlainTextEdit {{
                background-color: {th['bg_input']};
                color: {log_fg};
                border: 1px solid {th['border']};
                border-radius: 6px;
                padding: 10px;
                selection-background-color: {th['selected_bg']};
                selection-color: {th['selected_text']};
            }}
        """)

        if logs:
            self.log_text.setPlainText("\n".join(logs))
            self.log_text.verticalScrollBar().setValue(self.log_text.verticalScrollBar().maximum())
        else:
            self.log_text.setPlainText(t("tl_no_logs"))

        layout.addWidget(self.log_text, 1)

        # 4. 底部按钮工具栏
        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)

        btn_copy_log = QPushButton(t("tl_copy_all"))
        btn_copy_log.setIcon(get_icon("copy", th["text_main"], 14))
        btn_copy_log.clicked.connect(self._copy_all_info)
        btn_row.addWidget(btn_copy_log)

        btn_open_err = QPushButton(t("tl_open_summary"))
        btn_open_err.setIcon(get_icon("log", th["accent"], 14))
        btn_open_err.clicked.connect(self._open_master_log)
        btn_row.addWidget(btn_open_err)

        btn_open_folder = QPushButton(t("tl_open_dir"))
        btn_open_folder.setIcon(get_icon("folder", th["text_muted"], 14))
        btn_open_folder.clicked.connect(self._open_logs_dir)
        btn_row.addWidget(btn_open_folder)

        if self.task.get("verification_required") or "人机验证" in str(error_reason) or "412" in str(error_reason):
            btn_verify = QPushButton(t("tl_verify_btn"))
            btn_verify.setIcon(get_icon("globe", "#ffffff", 14))
            btn_verify.setStyleSheet("""
                QPushButton {
                    background-color: #d97706;
                    border: 1px solid #f59e0b;
                    border-radius: 6px;
                    color: #ffffff;
                    font-weight: 700;
                    font-size: 12px;
                    padding: 6px 14px;
                }
                QPushButton:hover {
                    background-color: #b45309;
                }
            """)
            btn_verify.clicked.connect(self._open_browser_verification)
            btn_row.addWidget(btn_verify)

        btn_row.addStretch()

        btn_close = QPushButton(t("close"))
        btn_close.setProperty("class", "primary")
        btn_close.clicked.connect(self.accept)
        btn_row.addWidget(btn_close)

        layout.addLayout(btn_row)

    def _get_task_logs(self):
        logs = self.task.get("logs")
        if isinstance(logs, list) and logs:
            return logs

        task_id = self.task.get("id")
        if task_id:
            p = os.path.join(get_logs_dir(), f"task_{task_id}.log")
            if os.path.exists(p):
                try:
                    with open(p, "r", encoding="utf-8", errors="ignore") as f:
                        return f.read().splitlines()
                except Exception:
                    pass

        return []

    def _copy_url(self):
        url = self.task.get("url", "")
        if url:
            QApplication.clipboard().setText(url)
            self._show_toast(t("tl_copied_url"))

    def _copy_all_info(self):
        title = self.task.get("title", "")
        url = self.task.get("url", "")
        task_id = self.task.get("id", "")
        err_reason = self.task.get("error_reason", "")
        err_hint = self.task.get("error_hint", "")
        err_msg = self.task.get("error_msg", "")
        log_content = self.log_text.toPlainText()

        report = [
            t("tl_report_hdr"),
            t("tl_rep_id", id=task_id),
            t("tl_rep_title", title=title),
            t("tl_rep_url", url=url),
            t("tl_rep_st", st=self.task.get("status", "")),
        ]
        if err_reason:
            report.append(t("tl_rep_diag", diag=err_reason))
        if err_hint:
            report.append(t("tl_rep_hint", hint=err_hint))
        if err_msg:
            report.append(t("tl_rep_raw", raw=err_msg))
        report.append(t("tl_rep_logs"))
        report.append(log_content)

        QApplication.clipboard().setText("\n".join(report))
        self._show_toast(t("tl_copied_report"))

    def _open_master_log(self):
        log_p = get_master_error_log_path()
        if not os.path.exists(log_p):
            try:
                with open(log_p, "w", encoding="utf-8") as f:
                    f.write(t("mw_err_log_empty"))
            except Exception:
                pass
        try:
            os.startfile(log_p)
        except Exception as e:
            self._show_toast(t("tl_open_fail", err=e))

    def _open_logs_dir(self):
        logs_dir = get_logs_dir()
        try:
            os.startfile(logs_dir)
        except Exception as e:
            self._show_toast(t("tl_open_dir_fail", err=e))

    def _show_toast(self, msg):
        self.lbl_toast.setText(msg)
        QTimer.singleShot(2500, lambda: self.lbl_toast.setText(""))

    def _open_browser_verification(self):
        v_url = self.task.get("verification_url") or self.task.get("referer") or self.task.get("pageUrl") or self.task.get("url") or ""
        if not v_url or v_url.startswith("blob:"):
            v_url = self.task.get("pageUrl") or self.task.get("referer") or "https://www.bilibili.com/"
        from PyQt5.QtGui import QDesktopServices
        from PyQt5.QtCore import QUrl
        QDesktopServices.openUrl(QUrl(v_url))
        QMessageBox.information(self, t("tl_verify_title"), t("tl_verify_msg"))
