"""
StarStream Downloader - Task Detail & Inline Editor Dialog
下载列表单任务完整详情查看、名称/网址/代理/转换格式修改、令牌刷新开关、缺失分片统计与一键补齐分片
"""
import os
from PyQt5.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QComboBox, QGroupBox, QFormLayout, QFrame,
    QMessageBox, QApplication, QCheckBox
)
from PyQt5.QtCore import Qt

from catcatch_app.core.config import config, detect_local_active_proxies, clean_filename
from catcatch_app.core.task_manager import task_manager
from catcatch_app.core.download_stream import inspect_task_segment_details, is_token_refresh_enabled, reexport_completed_task
from catcatch_app.core.download_file import format_size, convert_output_to_target_format
from catcatch_app.core.logger import diagnose_error
from catcatch_app.ui.icons import get_icon, get_app_icon
from catcatch_app.ui.styles import get_current_theme


FORMAT_OPTIONS = [
    ("auto", "自动 (默认 MP4)"),
    ("mp4", "MP4 (标准通用)"),
    ("mkv", "MKV (无损封装)"),
    ("mov", "MOV (剪辑友好)"),
    ("ts", "TS (原始传输流)"),
    ("flv", "FLV"),
    ("mp3", "MP3 (仅提取音频)"),
    ("m4a", "M4A (提取 AAC 音频)"),
    ("original", "保持原始格式"),
]


class TaskDetailDialog(QDialog):
    def __init__(self, task_data: dict, parent=None):
        super().__init__(parent)
        self.task_id = task_data.get("id", "")
        self.task = task_manager.get_task(self.task_id) or dict(task_data)
        self._orig_excl = list(self.task.get("excluded_segments") or [])
        self._orig_ads = self.task.get("auto_filter_ads")
        self._excluded_segments = list(self._orig_excl)
        self._keep_all_segments = bool(self.task.get("keep_all_segments", False))

        self.setWindowTitle(f"任务详情与编辑 - {(self.task.get('title') or '未命名')[:32]}")
        self.setWindowIcon(get_app_icon())
        self.resize(680, 620)
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowContextHelpButtonHint)

        self._init_ui()
        self._refresh_segment_info()

    def _init_ui(self):
        th = get_current_theme()
        is_light = bool(th.get("is_light"))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        # 1. 错误诊断卡片（如有异常或失败）
        status = self.task.get("status", "waiting")
        err_msg = (self.task.get("error_msg") or "").strip()
        err_reason = (self.task.get("error_reason") or "").strip()
        if status == "error" or err_msg or err_reason:
            if not err_reason:
                err_reason, err_hint = diagnose_error(self.task.get("logs") or [], err_msg, self.task.get("url", ""))
            else:
                err_hint = self.task.get("error_hint") or ""
            diag = QFrame()
            diag.setStyleSheet(
                f"background:{'#fef2f2' if is_light else '#2a1215'};"
                f"border:1px solid {'#fca5a5' if is_light else '#7f1d1d'};border-radius:8px;padding:8px;"
            )
            dl = QVBoxLayout(diag)
            dl.setContentsMargins(8, 6, 8, 6)
            lbl_e = QLabel(f"报错信息：{err_reason or err_msg}")
            lbl_e.setWordWrap(True)
            lbl_e.setStyleSheet(f"color:{'#b91c1c' if is_light else '#fca5a5'};font-weight:700;border:none;background:transparent;")
            dl.addWidget(lbl_e)
            if err_hint or (err_msg and err_msg != err_reason):
                lbl_d = QLabel(f"{err_hint}\n{err_msg}".strip())
                lbl_d.setWordWrap(True)
                lbl_d.setStyleSheet(f"color:{th['text_main']};font-size:11.5px;border:none;background:transparent;")
                dl.addWidget(lbl_d)
            layout.addWidget(diag)

        # 2. 基本信息与可编辑参数
        form_grp = QGroupBox("任务信息与参数修改")
        form = QFormLayout(form_grp)
        form.setSpacing(10)

        self.ed_title = QLineEdit(self.task.get("title") or "")
        form.addRow("任务名称:", self.ed_title)

        url_row = QHBoxLayout()
        self.ed_url = QLineEdit(self.task.get("url") or "")
        btn_cp_u = QPushButton("复制")
        btn_cp_u.clicked.connect(lambda: QApplication.clipboard().setText(self.ed_url.text().strip()))
        url_row.addWidget(self.ed_url, 1)
        url_row.addWidget(btn_cp_u)
        form.addRow("下载网址:", url_row)

        page_u = (self.task.get("pageUrl") or self.task.get("referer") or "").strip()
        self.ed_page = QLineEdit(page_u)
        self.ed_page.setPlaceholderText("来源网页地址 (用于网站偏好与防盗链 Referer)")
        form.addRow("来源网页:", self.ed_page)

        self.cmb_proxy = QComboBox()
        self.cmb_proxy.setEditable(True)
        self.cmb_proxy.addItem("跟随全局代理设置", "")
        self.cmb_proxy.addItem("直连 (不使用代理)", "DIRECT")
        for p in config.get_proxies_list():
            self.cmb_proxy.addItem(f"{p.get('name')} ({p.get('url')})", p.get("url"))
        for act in detect_local_active_proxies():
            if self.cmb_proxy.findData(act["url"]) == -1:
                self.cmb_proxy.addItem(f"{act['name']} ({act['url']})", act["url"])
        cur_p = (self.task.get("proxy") or "").strip()
        p_idx = self.cmb_proxy.findData(cur_p)
        if p_idx >= 0:
            self.cmb_proxy.setCurrentIndex(p_idx)
        elif cur_p:
            self.cmb_proxy.setCurrentText(cur_p)
        form.addRow("代理节点:", self.cmb_proxy)

        self.cmb_fmt = QComboBox()
        for k, lbl in FORMAT_OPTIONS:
            self.cmb_fmt.addItem(lbl, k)
        cur_fmt = (self.task.get("target_format") or self.task.get("format") or "auto").lower()
        f_idx = self.cmb_fmt.findData(cur_fmt)
        self.cmb_fmt.setCurrentIndex(f_idx if f_idx >= 0 else 0)
        form.addRow("目标格式:", self.cmb_fmt)

        self.cmb_tok = QComboBox()
        glob_on = bool(config.get("auto_token_refresh", True))
        self.cmb_tok.addItem(f"跟随全局设置 (当前全局: {'开启' if glob_on else '关闭'})", "global")
        self.cmb_tok.addItem("强制开启此任务令牌刷新", "on")
        self.cmb_tok.addItem("关闭此任务令牌刷新", "off")
        tok_val = self.task.get("token_refresh_enabled")
        if tok_val is True:
            self.cmb_tok.setCurrentIndex(1)
        elif tok_val is False:
            self.cmb_tok.setCurrentIndex(2)
        else:
            self.cmb_tok.setCurrentIndex(0)
        form.addRow("令牌刷新:", self.cmb_tok)

        self.cmb_ads = QComboBox()
        glob_ads = bool(config.get("auto_filter_m3u8_ads", True))
        self.cmb_ads.addItem(f"跟随全局设置 (当前全局: {'开启' if glob_ads else '关闭'})", "global")
        self.cmb_ads.addItem("开启此任务删除广告片段", "on")
        self.cmb_ads.addItem("关闭此任务删广告 (保留全部)", "off")
        ads_val = self.task.get("auto_filter_ads")
        if ads_val is True:
            self.cmb_ads.setCurrentIndex(1)
        elif ads_val is False:
            self.cmb_ads.setCurrentIndex(2)
        else:
            self.cmb_ads.setCurrentIndex(0)
        form.addRow("视频去广告:", self.cmb_ads)

        self.cb_keep_source = QCheckBox("对已完成文件改格式或删广告重新导出时，保留原源文件")
        self.cb_keep_source.setChecked(True)
        self.cb_keep_source.setVisible(status == "completed")
        form.addRow("导出选项:", self.cb_keep_source)

        meta_txt = (
            f"状态: {status} | 进度: {float(self.task.get('progress') or 0):.1f}% | "
            f"已下大小: {format_size(int(self.task.get('downloaded_bytes') or 0))} | "
            f"类型: {(self.task.get('media_type') or 'unknown').upper()}"
        )
        lbl_meta = QLabel(meta_txt)
        lbl_meta.setStyleSheet(f"color:{th['text_muted']};font-size:11.5px;")
        form.addRow("运行状态:", lbl_meta)

        out_p = (self.task.get("output_file") or "").strip()
        if out_p:
            lbl_out = QLabel(out_p)
            lbl_out.setWordWrap(True)
            lbl_out.setStyleSheet(f"color:{th['text_muted']};font-size:11px;")
            form.addRow("输出文件:", lbl_out)

        layout.addWidget(form_grp)

        # 3. 分片状态、去广告与补齐分片面板
        seg_grp = QGroupBox("分片进度、广告剔除与补齐分片")
        seg_lay = QVBoxLayout(seg_grp)
        self.lbl_seg_summary = QLabel("正在检查分片缓存目录...")
        self.lbl_seg_summary.setWordWrap(True)
        self.lbl_seg_summary.setStyleSheet(f"color:{th['text_main']};font-size:12px;")
        seg_lay.addWidget(self.lbl_seg_summary)

        self.lbl_missing_detail = QLabel("")
        self.lbl_missing_detail.setWordWrap(True)
        self.lbl_missing_detail.setStyleSheet("color:#f59e0b;font-size:11.5px;")
        seg_lay.addWidget(self.lbl_missing_detail)

        seg_btns = QHBoxLayout()
        self.btn_edit_segs = QPushButton("查看/删减广告片段")
        self.btn_edit_segs.setIcon(get_icon("stream", th["accent"], 15))
        self.btn_edit_segs.clicked.connect(self._open_segment_editor)
        seg_btns.addWidget(self.btn_edit_segs)

        self.btn_complete_missing = QPushButton("一键补齐缺失分片并合并")
        self.btn_complete_missing.setIcon(get_icon("download", "#4ade80", 15))
        self.btn_complete_missing.clicked.connect(self._complete_missing)
        seg_btns.addWidget(self.btn_complete_missing)

        btn_save_pref = QPushButton("记录为网站偏好(名字+位置)")
        btn_save_pref.setIcon(get_icon("star", "#f5c518", 15))
        btn_save_pref.clicked.connect(self._save_as_site_pref)
        seg_btns.addWidget(btn_save_pref)
        seg_btns.addStretch()
        seg_lay.addLayout(seg_btns)
        layout.addWidget(seg_grp)

        # 4. 底部操作按钮
        bot = QHBoxLayout()
        btn_log = QPushButton("查看控制台日志")
        btn_log.setIcon(get_icon("log", th["accent"], 15))
        btn_log.clicked.connect(self._open_logs)
        bot.addWidget(btn_log)

        bot.addStretch()
        btn_cancel = QPushButton("关闭")
        btn_cancel.clicked.connect(self.reject)
        bot.addWidget(btn_cancel)

        self.btn_save = QPushButton("保存修改并应用")
        self.btn_save.setProperty("class", "primary")
        self.btn_save.clicked.connect(self._save_changes)
        bot.addWidget(self.btn_save)
        layout.addLayout(bot)

    def _refresh_segment_info(self):
        is_m3u8 = (self.task.get("media_type") == "m3u8") or (".m3u8" in (self.task.get("url") or "").lower())
        self.btn_edit_segs.setEnabled(is_m3u8)
        self.btn_complete_missing.setEnabled(is_m3u8)
        if not is_m3u8:
            self.lbl_seg_summary.setText("当前任务为直链/单文件媒体，无 HLS 分片列表。")
            self.lbl_missing_detail.setText("")
            return
        info = inspect_task_segment_details(self.task)
        tot = info["total_segments"]
        dl = info["downloaded_count"]
        miss_str = info["missing_ranges"]
        excl = self._excluded_segments or info["excluded_segments"]
        self.lbl_seg_summary.setText(
            f"分片统计：总片数 {tot if tot > 0 else '未知'} | 已缓存 {dl} 片 | 缓存目录: {os.path.basename(info['cache_dir'] or '') or '--'}"
        )
        parts = []
        if miss_str:
            parts.append(f"未下载/缺失分片：{miss_str}")
        elif tot > 0 and dl >= tot:
            parts.append("所有需要下载的分片均已就绪。")
        if excl:
            _, ex_s = format_index_ranges_safe(excl)
            parts.append(f"已手动剔除广告/无用片段：{ex_s}")
        self.lbl_missing_detail.setText(" | ".join(parts))

    def _open_segment_editor(self):
        from catcatch_app.ui.m3u8_segment_editor_dialog import M3u8SegmentEditorDialog
        dlg = M3u8SegmentEditorDialog(
            m3u8_url=self.ed_url.text().strip() or self.task.get("url", ""),
            headers=self.task.get("headers") or {},
            proxy=self._resolved_proxy(),
            excluded_segments=self._excluded_segments,
            keep_all=self._keep_all_segments,
            task_data=self.task,
            parent=self,
        )
        if dlg.exec_() == QDialog.Accepted:
            self._excluded_segments = list(dlg.excluded_segments)
            self._keep_all_segments = bool(dlg.keep_all_segments)
            task_manager.update_task(self.task_id, {
                "excluded_segments": self._excluded_segments,
                "keep_all_segments": self._keep_all_segments,
            })
            self._refresh_segment_info()

    def _resolved_proxy(self) -> str:
        idx = self.cmb_proxy.currentIndex()
        data = self.cmb_proxy.itemData(idx)
        txt = self.cmb_proxy.currentText().strip()
        if idx >= 0 and self.cmb_proxy.itemText(idx) == txt and data is not None:
            return str(data)
        return txt

    def _apply_form_to_task(self):
        new_title = self.ed_title.text().strip()
        new_url = self.ed_url.text().strip()
        new_page = self.ed_page.text().strip()
        new_proxy = self._resolved_proxy()
        new_fmt = str(self.cmb_fmt.currentData() or "auto")
        tok_choice = self.cmb_tok.currentData()
        tok_enabled = None if tok_choice == "global" else (tok_choice == "on")
        ads_choice = self.cmb_ads.currentData()
        ads_enabled = None if ads_choice == "global" else (ads_choice == "on")

        if new_title and new_title != self.task.get("title"):
            task_manager.rename_task(self.task_id, new_title)

        updates = {
            "url": new_url or self.task.get("url", ""),
            "pageUrl": new_page,
            "referer": new_page or self.task.get("referer", ""),
            "proxy": new_proxy,
            "target_format": "" if new_fmt == "auto" else new_fmt,
            "token_refresh_enabled": tok_enabled,
            "auto_filter_ads": ads_enabled,
            "excluded_segments": self._excluded_segments,
            "keep_all_segments": self._keep_all_segments,
        }
        task_manager.update_task(self.task_id, updates)
        self.task = task_manager.get_task(self.task_id) or self.task

    def _save_changes(self):
        old_out = (self.task.get("output_file") or "").strip()
        old_fmt = os.path.splitext(old_out)[1].lower().lstrip(".") if old_out else ""
        self._apply_form_to_task()
        # 重命名可能已移动磁盘上的输出文件，重新获取最新 output_file 防止跳过重导出
        old_out = (self.task.get("output_file") or old_out).strip()
        old_fmt = os.path.splitext(old_out)[1].lower().lstrip(".") if old_out else old_fmt
        t_fmt = (self.task.get("target_format") or "").strip().lower()
        fmt_changed = bool(t_fmt and t_fmt not in ("auto", "original") and old_out and os.path.isfile(old_out) and old_fmt != t_fmt)
        excl_changed = (list(self._excluded_segments) != list(self._orig_excl)) or (self.task.get("auto_filter_ads") != self._orig_ads)
        keep_src = self.cb_keep_source.isChecked()

        if self.task.get("status") == "completed" and (fmt_changed or excl_changed):
            res = reexport_completed_task(
                self.task,
                new_target_format=t_fmt,
                keep_source=keep_src,
                exclusions_changed=excl_changed,
            )
            if res.get("success") and res.get("output_file"):
                task_manager.update_task(self.task_id, {
                    "output_file": res["output_file"],
                    "format": res.get("format") or t_fmt or old_fmt or "mp4",
                })
                src_note = "已保留原源文件" if keep_src else "已删除原源文件"
                QMessageBox.information(
                    self, "已重新导出新文件",
                    f"已按新配置重新导出：{os.path.basename(res['output_file'])}\n（{src_note}）"
                )
            elif res.get("need_redownload"):
                if QMessageBox.question(
                    self, "重新下载去广告并导出",
                    "该已完成任务的本地分片缓存已被清理，是否立即按新的广告删片规则重新下载并导出一份新文件？",
                    QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes
                ) == QMessageBox.Yes:
                    if not keep_src and old_out and os.path.isfile(old_out):
                        try:
                            os.remove(old_out)
                        except Exception:
                            pass
                    task_manager.update_task(self.task_id, {
                        "status": "paused",
                        "progress": 0.0,
                        "downloaded_bytes": 0,
                        "output_file": "",
                        "error_msg": "",
                    })
                    task_manager.start_task(self.task_id)
            elif res.get("error"):
                QMessageBox.warning(self, "重新导出提示", res["error"])
        self.accept()

    def _complete_missing(self):
        self._apply_form_to_task()
        task_manager.complete_task_missing_segments(self.task_id)
        QMessageBox.information(self, "补齐分片", "已加入下载队列，将自动跳过已缓存分片，仅补下载缺失分片并合并输出。")
        self.accept()

    def _save_as_site_pref(self):
        page_u = self.ed_page.text().strip() or self.ed_url.text().strip()
        title = self.ed_title.text().strip()
        v_url = self.ed_url.text().strip()
        t_fmt = str(self.cmb_fmt.currentData() or "")
        if not page_u:
            QMessageBox.information(self, "提示", "请先填写来源网页或下载网址")
            return
        config.record_site_preference(
            page_url=page_u,
            title=title,
            video_url=v_url,
            media_type=self.task.get("media_type", ""),
            target_format="" if t_fmt in ("auto", "original") else t_fmt,
        )
        QMessageBox.information(self, "已记录网站偏好", f"已记住该网站的视频名称与位置偏好！下次搜索/抓取同站点时将优先匹配并置顶。")

    def _open_logs(self):
        from catcatch_app.ui.task_log_dialog import TaskLogDialog
        dlg = TaskLogDialog(self.task, self)
        dlg.exec_()


def format_index_ranges_safe(indices):
    from catcatch_app.core.download_stream import format_index_ranges
    return format_index_ranges(indices)
