"""
StarStream Downloader - Cache Clean Dialog
下载缓存与临时分块文件清理交互窗口
"""
from PyQt5.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QCheckBox, QGroupBox, QMessageBox
)
from PyQt5.QtCore import Qt, QTimer

from catcatch_app.core.cache_cleaner import scan_cache, clean_cache
from catcatch_app.core.download_file import format_size
from catcatch_app.core.i18n import t
from catcatch_app.ui.icons import get_icon, get_app_icon
from catcatch_app.ui.styles import get_current_theme


class CacheCleanDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(t("cc_title"))
        self.setWindowIcon(get_app_icon())
        self.setFixedWidth(480)
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowContextHelpButtonHint)

        self._init_ui()
        QTimer.singleShot(10, self._refresh_scan)

    def _init_ui(self):
        th = get_current_theme()
        layout = QVBoxLayout(self)
        layout.setSpacing(14)

        self.info_box = QGroupBox(t("cc_group_stat"))
        info_layout = QVBoxLayout(self.info_box)
        info_layout.setSpacing(6)

        self.lbl_size = QLabel(t("cc_scanning"))
        self.lbl_size.setStyleSheet(f"font-size: 16px; font-weight: 700; color: {th['accent']}; margin: 4px 0;")
        info_layout.addWidget(self.lbl_size)

        self.lbl_detail = QLabel()
        self.lbl_detail.setStyleSheet(f"color: {th['text_muted']}; font-size: 12px;")
        info_layout.addWidget(self.lbl_detail)

        layout.addWidget(self.info_box)

        opt_box = QGroupBox(t("cc_group_opts"))
        opt_layout = QVBoxLayout(opt_box)
        opt_layout.setSpacing(10)

        self.cb_temp_files = QCheckBox(t("cc_chk_tmp"))
        self.cb_temp_files.setChecked(True)
        opt_layout.addWidget(self.cb_temp_files)

        self.cb_error_tasks = QCheckBox(t("cc_chk_err"))
        self.cb_error_tasks.setChecked(True)
        opt_layout.addWidget(self.cb_error_tasks)

        self.cb_completed_tasks = QCheckBox(t("cc_chk_done"))
        self.cb_completed_tasks.setChecked(False)
        opt_layout.addWidget(self.cb_completed_tasks)

        layout.addWidget(opt_box)

        btn_layout = QHBoxLayout()
        btn_layout.setSpacing(10)

        btn_rescan = QPushButton(t("cc_rescan"))
        btn_rescan.setIcon(get_icon("stream", th["text_muted"], 16))
        btn_rescan.clicked.connect(self._refresh_scan)
        btn_layout.addWidget(btn_rescan)

        btn_frags = QPushButton(t("cc_frag_mgr"))
        btn_frags.setIcon(get_icon("folder", th["text_muted"], 16))
        btn_frags.clicked.connect(self._open_fragments_dialog)
        btn_layout.addWidget(btn_frags)

        btn_layout.addStretch()

        btn_cancel = QPushButton(t("cancel"))
        btn_cancel.clicked.connect(self.reject)
        btn_layout.addWidget(btn_cancel)

        self.btn_clean = QPushButton(t("cc_clean_now"))
        self.btn_clean.setIcon(get_icon("clean", "#ffffff", 16))
        self.btn_clean.setProperty("class", "primary")
        self.btn_clean.setStyleSheet("background-color: #e11d48; color: #ffffff; font-weight: 600; padding: 6px 16px;")
        self.btn_clean.clicked.connect(self._execute_clean)
        btn_layout.addWidget(self.btn_clean)

        layout.addLayout(btn_layout)

    def _refresh_scan(self):
        stats = scan_cache()
        total_sz = format_size(stats["total_bytes"])
        self.lbl_size.setText(t("cc_size_lbl", size=total_sz))

        f_cnt = len(stats["temp_files"])
        d_cnt = len(stats["temp_dirs"])
        err_cnt = stats.get("error_tasks", 0)
        done_cnt = stats.get("completed_tasks", 0)

        self.lbl_detail.setText(t("cc_detail_lbl", files=f_cnt, dirs=d_cnt, err=err_cnt, done=done_cnt))

        if stats["total_bytes"] == 0 and err_cnt == 0:
            self.btn_clean.setText(t("cc_clean_none"))
        else:
            self.btn_clean.setText(t("cc_clean_now"))

    def _open_fragments_dialog(self):
        from catcatch_app.ui.fragments_dialog import FragmentsDialog
        dlg = FragmentsDialog(self)
        dlg.exec_()
        self._refresh_scan()

    def _execute_clean(self):
        del_files = self.cb_temp_files.isChecked()
        del_error = self.cb_error_tasks.isChecked()
        del_done = self.cb_completed_tasks.isChecked()

        if not del_files and not del_error and not del_done:
            QMessageBox.information(self, t("notice"), t("cc_select_one"))
            return

        res = clean_cache(
            clean_temp_files=del_files,
            clean_completed_tasks=del_done,
            clean_error_tasks=del_error
        )

        freed_str = format_size(res["freed_bytes"])
        msg = t("cc_done_msg", files=res["deleted_files_count"], freed=freed_str)
        if res["cleared_tasks_count"] > 0:
            msg += t("cc_done_tasks", count=res["cleared_tasks_count"])

        QMessageBox.information(self, t("cc_done_title"), msg)
        self.accept()
