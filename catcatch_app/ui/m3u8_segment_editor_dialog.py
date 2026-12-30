"""
StarStream Downloader - M3U8 Ad Filter & Segment Editor Dialog
支持查看 M3U8 全部片段与不连续插播广告段，用户可勾选删除指定广告/片段或选择保留全部（不操作）
"""
from PyQt5.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QTableWidget, QTableWidgetItem, QHeaderView, QFrame, QMessageBox
)
from PyQt5.QtCore import Qt, QThread, pyqtSignal, QUrl
from PyQt5.QtGui import QColor, QDesktopServices

from catcatch_app.core.download_stream import analyze_m3u8_segments, preview_single_segment
from catcatch_app.ui.icons import get_icon, get_app_icon
from catcatch_app.ui.styles import get_current_theme


class _PreviewSegmentWorker(QThread):
    done_sig = pyqtSignal(dict)

    def __init__(self, seg_info: dict, headers=None, proxy=""):
        super().__init__()
        self.seg_info = seg_info
        self.headers = headers or {}
        self.proxy = proxy or ""

    def run(self):
        res = preview_single_segment(self.seg_info, headers=self.headers, proxy=self.proxy)
        self.done_sig.emit(res)


class _AnalyzeM3u8Worker(QThread):
    done_sig = pyqtSignal(dict)

    def __init__(self, m3u8_url, headers=None, proxy="", task_data=None):
        super().__init__()
        self.m3u8_url = m3u8_url
        self.headers = headers or {}
        self.proxy = proxy or ""
        self.task_data = task_data

    def run(self):
        res = analyze_m3u8_segments(self.m3u8_url, headers=self.headers, proxy=self.proxy, task_data=self.task_data)
        self.done_sig.emit(res)


class M3u8SegmentEditorDialog(QDialog):
    """M3U8 片段查看、广告识别与手动删片编辑器"""
    def __init__(self, m3u8_url, headers=None, proxy="", excluded_segments=None, keep_all=False, task_data=None, parent=None):
        super().__init__(parent)
        self.m3u8_url = m3u8_url
        self.headers = headers or {}
        self.proxy = proxy or ""
        self.task_data = task_data
        self.excluded_segments = sorted({int(x) for x in (excluded_segments or []) if int(x) > 0})
        self.keep_all_segments = bool(keep_all)
        self._analysis = {}

        self.setWindowTitle("M3U8 片段编辑与广告清理")
        self.setWindowIcon(get_app_icon())
        self.resize(820, 560)
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowContextHelpButtonHint)

        self._init_ui()
        self._start_analyze()

    def _init_ui(self):
        th = get_current_theme()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        banner = QFrame()
        banner.setStyleSheet(f"background:{th['bg_card']};border:1px solid {th['border']};border-radius:8px;padding:8px;")
        bl = QVBoxLayout(banner)
        bl.setContentsMargins(8, 6, 8, 6)
        self.lbl_summary = QLabel("正在解析 M3U8 清单并扫描疑似插播广告片段...")
        self.lbl_summary.setStyleSheet(f"color:{th['accent']};font-weight:700;font-size:13px;border:none;background:transparent;")
        bl.addWidget(self.lbl_summary)
        self.lbl_hint = QLabel("提示：勾选「删除」的片段将在下载与合并时被跳过；如不想修改，请点击右下角「保留全部（不操作）」。")
        self.lbl_hint.setWordWrap(True)
        self.lbl_hint.setStyleSheet(f"color:{th['text_muted']};font-size:11.5px;border:none;background:transparent;")
        bl.addWidget(self.lbl_hint)
        layout.addWidget(banner)

        quick_row = QHBoxLayout()
        self.btn_sel_all = QPushButton("全选")
        self.btn_sel_all.clicked.connect(self._check_all)
        quick_row.addWidget(self.btn_sel_all)

        self.btn_sel_ads = QPushButton("勾选全部疑似广告片段")
        self.btn_sel_ads.setIcon(get_icon("clean", "#f59e0b", 15))
        self.btn_sel_ads.clicked.connect(self._check_all_ads)
        quick_row.addWidget(self.btn_sel_ads)

        self.btn_clear_checks = QPushButton("全不选")
        self.btn_clear_checks.clicked.connect(self._uncheck_all)
        quick_row.addWidget(self.btn_clear_checks)

        self.btn_rescan = QPushButton("重新扫描")
        self.btn_rescan.setIcon(get_icon("refresh", th["text_muted"], 15))
        self.btn_rescan.clicked.connect(self._start_analyze)
        quick_row.addWidget(self.btn_rescan)
        quick_row.addStretch()

        self.lbl_checked = QLabel("已勾选删除: 0 片")
        self.lbl_checked.setStyleSheet(f"color:{th['text_main']};font-weight:600;")
        quick_row.addWidget(self.lbl_checked)
        layout.addLayout(quick_row)

        self.table = QTableWidget()
        self.table.setColumnCount(7)
        self.table.setHorizontalHeaderLabels(["删除", "序号", "分段组", "时长", "片段文件/来源路径", "识别状态", "试看确认"])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(4, QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(5, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(6, QHeaderView.ResizeToContents)
        self.table.verticalHeader().setDefaultSectionSize(32)
        self.table.verticalHeader().setVisible(False)
        self.table.setAlternatingRowColors(True)
        self.table.itemChanged.connect(self._on_item_changed)
        layout.addWidget(self.table, 1)

        btn_row = QHBoxLayout()
        self.btn_keep_all = QPushButton("保留全部（不操作）")
        self.btn_keep_all.clicked.connect(self._accept_keep_all)
        btn_row.addWidget(self.btn_keep_all)

        btn_row.addStretch()
        btn_cancel = QPushButton("取消")
        btn_cancel.clicked.connect(self.reject)
        btn_row.addWidget(btn_cancel)

        self.btn_apply = QPushButton("应用删片设置")
        self.btn_apply.setProperty("class", "primary")
        self.btn_apply.clicked.connect(self._accept_selected)
        btn_row.addWidget(self.btn_apply)
        layout.addLayout(btn_row)

    def _start_analyze(self):
        if hasattr(self, "_worker") and self._worker is not None and self._worker.isRunning():
            return
        self.lbl_summary.setText("正在解析 M3U8 清单并扫描疑似插播广告片段...")
        self.table.setRowCount(0)
        self._worker = _AnalyzeM3u8Worker(self.m3u8_url, self.headers, self.proxy, self.task_data)
        self._worker.done_sig.connect(self._on_analyzed)
        self._worker.start()

    def _on_analyzed(self, res: dict):
        self._analysis = res or {}
        if not res.get("success"):
            self.lbl_summary.setText(f"解析失败: {res.get('error') or '无法拉取清单'}")
            return
        segs = res.get("segments") or []
        ad_cnt = res.get("ad_count", 0)
        ad_dur = res.get("ad_duration", 0.0)
        tot_dur = res.get("total_duration", 0.0)
        self.lbl_summary.setText(
            f"共 {len(segs)} 个片段 (总时长 {tot_dur:.1f}s) · 自动检出 {ad_cnt} 个疑似广告片段 ({ad_dur:.1f}s)"
        )
        preset_excl = set(self.excluded_segments)
        if not preset_excl and not self.keep_all_segments and ad_cnt > 0:
            preset_excl = set(res.get("ad_indices") or [])

        self.table.blockSignals(True)
        self.table.setUpdatesEnabled(False)
        try:
            self.table.setRowCount(len(segs))
            for r, s in enumerate(segs):
                idx1 = s["index"]
                chk = QTableWidgetItem()
                chk.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled | Qt.ItemIsSelectable)
                chk.setCheckState(Qt.Checked if idx1 in preset_excl else Qt.Unchecked)
                chk.setData(Qt.UserRole, idx1)

                it_idx = QTableWidgetItem(f"#{idx1}")
                it_idx.setTextAlignment(Qt.AlignCenter)
                it_grp = QTableWidgetItem(f"第 {s['group'] + 1} 段")
                it_grp.setTextAlignment(Qt.AlignCenter)
                it_dur = QTableWidgetItem(f"{s['duration']:.2f}s")
                it_dur.setTextAlignment(Qt.AlignCenter)
                it_path = QTableWidgetItem(f"{s['prefix']}/{s['filename']}")
                it_path.setToolTip(s["url"])

                if s["is_ad"]:
                    it_st = QTableWidgetItem(s["ad_reason"] or "疑似广告")
                    it_st.setForeground(QColor("#f59e0b"))
                else:
                    it_st = QTableWidgetItem("正片片段")
                    it_st.setForeground(QColor("#4ade80"))

                for it in (it_idx, it_grp, it_dur, it_path, it_st):
                    it.setFlags(it.flags() & ~Qt.ItemIsEditable)

                self.table.setItem(r, 0, chk)
                self.table.setItem(r, 1, it_idx)
                self.table.setItem(r, 2, it_grp)
                self.table.setItem(r, 3, it_dur)
                self.table.setItem(r, 4, it_path)
                self.table.setItem(r, 5, it_st)

                btn_prev = QPushButton("试看")
                btn_prev.setStyleSheet("QPushButton { padding: 3px 10px; font-size: 11px; min-height: 20px; }")
                btn_prev.clicked.connect(lambda _=False, seg_data=dict(s): self._preview_segment(seg_data))
                self.table.setCellWidget(r, 6, btn_prev)
        finally:
            self.table.setUpdatesEnabled(True)
            self.table.blockSignals(False)
        self._update_checked_count()

    def _preview_segment(self, seg_info: dict):
        if not hasattr(self, "_active_prev_workers"):
            self._active_prev_workers = []
        idx1 = seg_info.get("index", 1)
        self.lbl_hint.setText(f"正在拉取并解码第 #{idx1} 个分片，请稍候...")
        worker = _PreviewSegmentWorker(seg_info, headers=self.headers, proxy=self.proxy)
        self._active_prev_workers.append(worker)
        self._prev_worker = worker

        def _done(res: dict):
            if res.get("success") and res.get("file_path"):
                self.lbl_hint.setText(f"已打开第 #{idx1} 个分片本地试看（如确认为广告，请勾选左侧删除框）。")
                QDesktopServices.openUrl(QUrl.fromLocalFile(res["file_path"]))
            else:
                self.lbl_hint.setText(f"第 #{idx1} 分片试看失败: {res.get('error') or '未知错误'}")

        worker.done_sig.connect(_done)
        worker.finished.connect(lambda w=worker: self._active_prev_workers.remove(w) if w in self._active_prev_workers else None)
        worker.start()

    def closeEvent(self, event):
        if hasattr(self, "_worker") and self._worker is not None and self._worker.isRunning():
            self._worker.wait(1500)
        for w in list(getattr(self, "_active_prev_workers", [])):
            if w.isRunning():
                w.wait(1500)
        super().closeEvent(event)

    def _on_item_changed(self, item):
        if item and item.column() == 0:
            self._update_checked_count()

    def _update_checked_count(self):
        cnt = 0
        for r in range(self.table.rowCount()):
            it = self.table.item(r, 0)
            if it and it.checkState() == Qt.Checked:
                cnt += 1
        self.lbl_checked.setText(f"已勾选删除: {cnt} 片")

    def _check_all(self):
        self.table.blockSignals(True)
        for r in range(self.table.rowCount()):
            it = self.table.item(r, 0)
            if it:
                it.setCheckState(Qt.Checked)
        self.table.blockSignals(False)
        self._update_checked_count()

    def _check_all_ads(self):
        ad_set = set(self._analysis.get("ad_indices") or [])
        self.table.blockSignals(True)
        for r in range(self.table.rowCount()):
            it = self.table.item(r, 0)
            if it and it.data(Qt.UserRole) in ad_set:
                it.setCheckState(Qt.Checked)
        self.table.blockSignals(False)
        self._update_checked_count()

    def _uncheck_all(self):
        self.table.blockSignals(True)
        for r in range(self.table.rowCount()):
            it = self.table.item(r, 0)
            if it:
                it.setCheckState(Qt.Unchecked)
        self.table.blockSignals(False)
        self._update_checked_count()

    def _accept_keep_all(self):
        self.excluded_segments = []
        self.keep_all_segments = True
        self.accept()

    def _accept_selected(self):
        sel = []
        for r in range(self.table.rowCount()):
            it = self.table.item(r, 0)
            if it and it.checkState() == Qt.Checked:
                sel.append(int(it.data(Qt.UserRole)))
        if len(sel) >= self.table.rowCount() and self.table.rowCount() > 0:
            QMessageBox.warning(self, "提示", "不能删除全部分片，请至少保留正片片段或选择「保留全部（不操作）」。")
            return
        self.excluded_segments = sorted(sel)
        self.keep_all_segments = (len(sel) == 0)
        self.accept()
