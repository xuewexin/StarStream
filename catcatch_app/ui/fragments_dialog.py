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

from catcatch_app.core.config import config, get_temp_segments_dir, clean_filename
from catcatch_app.core.cache_cleaner import (
    get_fragment_folders, delete_fragment_folder, clean_all_fragment_folders
)
from catcatch_app.core.download_file import format_size
from catcatch_app.core.ffmpeg_engine import merge_segments_to_mp4, probe_media_info
from catcatch_app.core.download_stream import _inspect_tmp_m3u8_and_segments, inspect_segment_folder_gaps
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

        btn_sel_all = QPushButton("全选")
        btn_sel_all.clicked.connect(self.table.selectAll)
        btn_row.addWidget(btn_sel_all)

        btn_sel_none = QPushButton("全不选")
        btn_sel_none.clicked.connect(self.table.clearSelection)
        btn_row.addWidget(btn_sel_none)

        self.btn_merge_mp4 = QPushButton("合成转码 MP4")
        self.btn_merge_mp4.setIcon(get_icon("video", "#ffffff", 16))
        self.btn_merge_mp4.setStyleSheet("background-color: #2563eb; color: #ffffff; font-weight: bold; padding: 6px 14px;")
        self.btn_merge_mp4.clicked.connect(self._merge_selected_to_mp4)
        btn_row.addWidget(self.btn_merge_mp4)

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

                item_cnt_txt = t("frag_files_fmt", n=f["ts_count"])
                gaps = inspect_segment_folder_gaps(f["path"])
                if gaps.get("missing_ranges"):
                    item_cnt_txt += f" (缺 {gaps['missing_ranges']})"
                item_cnt = QTableWidgetItem(item_cnt_txt)
                if gaps.get("missing_ranges"):
                    item_cnt.setToolTip(f"缺失分片区间: {gaps['missing_ranges']}\n可在浏览器扩展选择该目录补齐分片并合成 MP4")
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

    def _merge_selected_to_mp4(self):
        selected_rows = sorted({idx.row() for idx in self.table.selectedIndexes()})
        if not selected_rows:
            QMessageBox.information(self, t("notice"), "请先在列表中选中一个分片文件夹！")
            return
        item = self.table.item(selected_rows[0], 0)
        if not item:
            return
        folder_path = item.data(Qt.UserRole)
        folder_name = item.text()
        if not folder_path or not os.path.isdir(folder_path):
            return

        reply = QMessageBox.question(
            self,
            "合成转码 MP4",
            f"是否将分片目录「{folder_name}」合成为完整 MP4？\n\n点击「Yes」使用 H.264/AAC 标准转码兼容模式（修复花屏/断流）；\n点击「No」使用极速无损混流封装模式（-c copy）。",
            QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel,
            QMessageBox.No
        )
        if reply == QMessageBox.Cancel:
            return
        use_transcode = (reply == QMessageBox.Yes)

        expected_dur, _, seg_groups = _inspect_tmp_m3u8_and_segments(folder_path)
        if not seg_groups:
            QMessageBox.warning(self, t("notice"), "该目录下未发现有效的 .ts / .m4s 分片文件。")
            return

        init_bytes = b""
        for cand_init in ("init.mp4", "init.m4s", "init_map.bin"):
            for r, _, files in os.walk(folder_path):
                if cand_init in files:
                    try:
                        with open(os.path.join(r, cand_init), "rb") as rf:
                            init_bytes = rf.read()
                        break
                    except Exception:
                        pass
            if init_bytes:
                break

        save_dir = config.get("save_dir")
        os.makedirs(save_dir, exist_ok=True)
        out_name = clean_filename(f"merged_{folder_name.lstrip('.')}")
        out_mp4 = os.path.join(save_dir, f"{out_name}.mp4")

        self.btn_merge_mp4.setEnabled(False)
        self.btn_merge_mp4.setText("正在合成中...")
        from PyQt5.QtWidgets import QApplication
        QApplication.processEvents()
        try:
            ok, msg = merge_segments_to_mp4(
                seg_groups,
                out_mp4,
                init_map_bytes=init_bytes,
                transcode=use_transcode,
                expected_duration=expected_dur,
                work_dir=folder_path
            )
            if ok and os.path.isfile(out_mp4):
                info = probe_media_info(out_mp4)
                QMessageBox.information(
                    self,
                    "合成完成",
                    f"已成功合成完整 MP4：\n{out_mp4}\n\n时长: {info.get('duration_str', '未知')} | 大小: {format_size(os.path.getsize(out_mp4))}"
                )
            else:
                QMessageBox.warning(self, "合成失败", f"FFmpeg 合成失败：{msg}")
        finally:
            self.btn_merge_mp4.setEnabled(True)
            self.btn_merge_mp4.setText("合成转码 MP4")
