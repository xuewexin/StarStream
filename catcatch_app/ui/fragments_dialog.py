"""
StarStream Downloader - Fragments Manager Dialog
专用临时分片文件夹管理中心 (查看、整理、打开与批量删除切片文件)
"""
import os
import subprocess
from PyQt5.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QTableWidget, QTableWidgetItem,
    QHeaderView, QMessageBox, QWidget
)
from PyQt5.QtCore import Qt, QTimer

from catcatch_app.core.config import get_temp_segments_dir
from catcatch_app.core.cache_cleaner import (
    get_fragment_folders, delete_fragment_folder, clean_all_fragment_folders
)
from catcatch_app.core.download_file import format_size
from catcatch_app.core.i18n import t
from catcatch_app.ui.icons import get_icon, get_app_icon
from catcatch_app.ui.styles import get_current_theme


class FragmentsDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(t("frag_title"))
        self.setWindowIcon(get_app_icon())
        self.resize(760, 480)
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowContextHelpButtonHint)

        self._init_ui()
        QTimer.singleShot(10, self.refresh_list)

    def _init_ui(self):
        th = get_current_theme()
        layout = QVBoxLayout(self)
        layout.setSpacing(12)
        layout.setContentsMargins(16, 16, 16, 16)

        top_box = QWidget()
        top_layout = QVBoxLayout(top_box)
        top_layout.setContentsMargins(0, 0, 0, 0)
        top_layout.setSpacing(6)

        title_row = QHBoxLayout()
        title_icon = QLabel()
        title_icon.setPixmap(get_icon("folder", th["accent"], 18).pixmap(18, 18))
        title_lbl = QLabel(t("frag_dir_hdr"))
        title_lbl.setStyleSheet(f"font-size: 15px; font-weight: bold; color: {th['accent']};")
        title_row.addWidget(title_icon)
        title_row.addWidget(title_lbl, 1)
        top_layout.addLayout(title_row)

        dir_row = QHBoxLayout()
        self.lbl_path = QLabel(get_temp_segments_dir())
        self.lbl_path.setStyleSheet(
            f"color: {th['text_secondary']}; background: {th['bg_card']}; "
            f"border: 1px solid {th['border']}; padding: 6px 10px; border-radius: 4px;"
        )
        dir_row.addWidget(self.lbl_path, 1)

        btn_open = QPushButton(t("frag_open_dir"))
        btn_open.setIcon(get_icon("folder", th["text_secondary"], 16))
        btn_open.clicked.connect(self._open_in_explorer)
        dir_row.addWidget(btn_open)

        btn_rescan = QPushButton(t("frag_refresh"))
        btn_rescan.setIcon(get_icon("refresh", th["text_secondary"], 16))
        btn_rescan.clicked.connect(self.refresh_list)
        dir_row.addWidget(btn_rescan)

        top_layout.addLayout(dir_row)
        layout.addWidget(top_box)

        self.lbl_stats = QLabel(t("frag_scanning"))
        self.lbl_stats.setStyleSheet(f"color: {th['text_secondary']}; font-size: 13px; font-weight: 500;")
        layout.addWidget(self.lbl_stats)

        self.table = QTableWidget()
        self.table.setColumnCount(5)
        self.table.setHorizontalHeaderLabels([
            t("frag_col_name"), t("frag_col_files"), t("frag_col_size"),
            t("frag_col_time"), t("frag_col_loc")
        ])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeToContents)
        self.table.verticalHeader().setVisible(False)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setSelectionMode(QTableWidget.ExtendedSelection)
        layout.addWidget(self.table)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)

        self.btn_del_selected = QPushButton(t("frag_del_sel"))
        self.btn_del_selected.setIcon(get_icon("delete", "#ffffff", 16))
        self.btn_del_selected.setStyleSheet("background-color: #be123c; color: #ffffff; padding: 6px 14px;")
        self.btn_del_selected.clicked.connect(self._delete_selected)
        btn_row.addWidget(self.btn_del_selected)

        self.btn_clear_all = QPushButton(t("frag_clear_all"))
        self.btn_clear_all.setIcon(get_icon("clean", "#ffffff", 16))
        self.btn_clear_all.setStyleSheet("background-color: #dc2626; color: #ffffff; font-weight: bold; padding: 6px 16px;")
        self.btn_clear_all.clicked.connect(self._clear_all)
        btn_row.addWidget(self.btn_clear_all)

        btn_row.addStretch()

        btn_close = QPushButton(t("frag_close"))
        btn_close.clicked.connect(self.accept)
        btn_row.addWidget(btn_close)

        layout.addLayout(btn_row)

    def refresh_list(self):
        self.lbl_path.setText(get_temp_segments_dir())
        folders = get_fragment_folders()
        self.table.setUpdatesEnabled(False)
        try:
            self.table.setRowCount(len(folders))

            total_bytes = sum(f["size"] for f in folders)
            total_ts = sum(f["ts_count"] for f in folders)

            self.lbl_stats.setText(t("frag_summary", dirs=len(folders), files=total_ts, size=format_size(total_bytes)))

            for row, f in enumerate(folders):
                item_name = QTableWidgetItem(f["name"])
                item_name.setData(Qt.UserRole, f["path"])
                item_name.setToolTip(f["path"])

                item_cnt = QTableWidgetItem(t("frag_files_fmt", n=f["ts_count"]))
                item_cnt.setTextAlignment(Qt.AlignCenter)

                item_sz = QTableWidgetItem(format_size(f["size"]))
                item_sz.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)

                item_time = QTableWidgetItem(f["mod_time"])
                item_time.setTextAlignment(Qt.AlignCenter)

                state_str = t("frag_loc_root") if f.get("is_orphan") else t("frag_loc_main")
                item_state = QTableWidgetItem(state_str)
                item_state.setTextAlignment(Qt.AlignCenter)
                if f.get("is_orphan"):
                    item_state.setForeground(Qt.red)

                self.table.setItem(row, 0, item_name)
                self.table.setItem(row, 1, item_cnt)
                self.table.setItem(row, 2, item_sz)
                self.table.setItem(row, 3, item_time)
                self.table.setItem(row, 4, item_state)
        finally:
            self.table.setUpdatesEnabled(True)

    def _open_in_explorer(self):
        d = get_temp_segments_dir()
        try:
            if os.name == "nt":
                os.startfile(d)
            else:
                subprocess.Popen(["xdg-open", d])
        except Exception as e:
            QMessageBox.warning(self, t("frag_open_fail"), t("frag_open_err", err=e))

    def _delete_selected(self):
        selected_rows = sorted({idx.row() for idx in self.table.selectedIndexes()}, reverse=True)
        if not selected_rows:
            QMessageBox.information(self, t("notice"), t("frag_sel_warn"))
            return

        if QMessageBox.question(
            self,
            t("frag_del_title"),
            t("frag_del_msg", count=len(selected_rows)),
            QMessageBox.Yes | QMessageBox.No
        ) != QMessageBox.Yes:
            return

        deleted_count = 0
        for r in selected_rows:
            item = self.table.item(r, 0)
            if item:
                path = item.data(Qt.UserRole)
                if path and delete_fragment_folder(path):
                    deleted_count += 1

        self.refresh_list()
        QMessageBox.information(self, t("frag_del_ok_title"), t("frag_del_ok_msg", count=deleted_count))

    def _clear_all(self):
        folders = get_fragment_folders()
        if not folders:
            QMessageBox.information(self, t("notice"), t("frag_empty_msg"))
            return

        if QMessageBox.question(
            self,
            t("frag_clr_title"),
            t("frag_clr_msg", count=len(folders)),
            QMessageBox.Yes | QMessageBox.No
        ) != QMessageBox.Yes:
            return

        res = clean_all_fragment_folders()
        self.refresh_list()
        QMessageBox.information(self, t("frag_clr_ok_title"), t("frag_clr_ok_msg", count=res["deleted_count"], size=format_size(res["freed_bytes"])))
