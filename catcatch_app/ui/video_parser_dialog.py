"""
CatCatch Downloader - Universal Video Parser Workbench (全网短视频一键提取工作台)
支持 B站、抖音无水印、快手、小红书、通用 HTML5 视频页面快速逆向解析与高清下载
"""
import os
import re
import webbrowser
import urllib.request
from io import BytesIO
from PyQt5.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QComboBox, QGroupBox, QApplication, QMessageBox,
    QFrame, QTextEdit, QProgressBar, QListWidget, QListWidgetItem, QCheckBox
)
from PyQt5.QtCore import Qt, QThread, pyqtSignal, QTimer
from PyQt5.QtGui import QFont, QPixmap, QColor, QImage

from catcatch_app.core.config import config
from catcatch_app.core.task_manager import task_manager
from catcatch_app.core.video_parser import parse_video_url, submit_series_downloads
from catcatch_app.ui.icons import get_icon, get_app_icon
from catcatch_app.ui.styles import get_current_theme, get_standard_font
from catcatch_app.core.i18n import t


class AsyncParseThread(QThread):
    finished = pyqtSignal(dict)
    failed = pyqtSignal(str)

    def __init__(self, raw_input, proxy=""):
        super().__init__()
        self.raw_input = raw_input
        self.proxy = proxy

    def run(self):
        try:
            res = parse_video_url(self.raw_input, proxy=self.proxy)
            if res.get("success") or (res.get("series") and res["series"].get("has_series")):
                self.finished.emit(res)
            else:
                self.failed.emit(res.get("error") or t("nt_parse_fail"))
        except Exception as e:
            self.failed.emit(str(e))


class VideoParserDialog(QDialog):
    _cover_ready_sig = pyqtSignal(object)
    _cover_fail_sig = pyqtSignal()
    _dm_crawl_done_sig = pyqtSignal(bool, str)

    def __init__(self, parent=None, initial_url=""):
        super().__init__(parent)
        self.setWindowTitle(t("vp_window_title"))
        self.setWindowIcon(get_app_icon())
        self.setMinimumWidth(760)
        self.resize(800, 620)
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowContextHelpButtonHint)

        self._current_result = None
        self._current_series = None
        self._parse_thread = None

        self._cover_ready_sig.connect(self._on_cover_ready)
        self._cover_fail_sig.connect(lambda: self.cover_lbl.setText(t("vp_no_cover")))
        self._dm_crawl_done_sig.connect(self._on_dm_crawl_done)

        self._init_ui()
        if initial_url:
            self.input_edit.setText(initial_url)
            QTimer.singleShot(50, self._start_parse)
        else:
            QTimer.singleShot(50, self._check_clipboard)

    def _init_ui(self):
        th = get_current_theme()
        layout = QVBoxLayout(self)
        layout.setSpacing(12)
        layout.setContentsMargins(22, 18, 22, 18)

        # 1. 顶部平台特性提示区
        header_frame = QFrame()
        header_frame.setObjectName("vpHeaderCard")
        header_frame.setStyleSheet(f"""
            QFrame#vpHeaderCard {{
                background-color: {th['bg_card']};
                border: 1px solid {th['border']};
                border-radius: 10px;
            }}
        """)
        h_layout = QVBoxLayout(header_frame)
        h_layout.setContentsMargins(16, 12, 16, 12)
        h_layout.setSpacing(8)

        title_row = QHBoxLayout()
        title_icon = QLabel()
        title_icon.setPixmap(get_icon("zap", th["accent"], 18).pixmap(18, 18))
        title_lbl = QLabel(t("vp_banner_title"))
        title_lbl.setFont(get_standard_font(11, bold=True))
        title_lbl.setStyleSheet(f"color: {th['text_main']}; border: none; background: transparent;")
        title_row.addWidget(title_icon)
        title_row.addWidget(title_lbl, 1)
        h_layout.addLayout(title_row)

        badge_row = QHBoxLayout()
        badge_row.setSpacing(8)
        badges = [
            t("vp_badge_bilibili"),
            t("vp_badge_douyin"),
            t("vp_badge_kuaishou"),
            t("vp_badge_xiaohongshu"),
            t("vp_badge_web"),
            t("vp_badge_series"),
        ]
        chip_style = (
            f"background-color: {th['bg_input']}; "
            f"border: 1px solid {th['border']}; "
            "border-radius: 12px; "
            "padding: 3px 10px; "
            f"color: {th['text_main']}; "
            "font-size: 11px; "
            "font-weight: 500;"
        )
        for idx, b_name in enumerate(badges):
            b_lbl = QLabel(b_name)
            if idx == len(badges) - 1:
                b_lbl.setStyleSheet(
                    f"background-color: {th['selected_bg']}; "
                    f"border: 1px solid {th['accent']}; "
                    f"border-radius: 12px; padding: 3px 10px; color: {th['selected_text']}; font-size: 11px; font-weight: 600;"
                )
            else:
                b_lbl.setStyleSheet(chip_style)
            badge_row.addWidget(b_lbl)
        badge_row.addStretch()
        h_layout.addLayout(badge_row)
        layout.addWidget(header_frame)

        # 2. 粘贴输入区域
        input_group = QGroupBox(t("vp_input_group"))
        in_layout = QVBoxLayout(input_group)
        in_layout.setSpacing(8)

        self.input_edit = QTextEdit()
        self.input_edit.setMaximumHeight(66)
        self.input_edit.setPlaceholderText(t("vp_placeholder"))
        in_layout.addWidget(self.input_edit)

        action_row = QHBoxLayout()
        paste_btn = QPushButton(t("vp_paste"))
        paste_btn.setIcon(get_icon("copy", th["text_muted"], 14))
        paste_btn.clicked.connect(self._paste_clipboard)

        clear_btn = QPushButton(t("vp_clear"))
        clear_btn.clicked.connect(lambda: self.input_edit.clear())

        self.parse_btn = QPushButton(t("vp_parse_btn"))
        self.parse_btn.setIcon(get_icon("zap", th["accent_text"], 16))
        self.parse_btn.setFont(get_standard_font(10, bold=True))
        self.parse_btn.setProperty("class", "primary")
        self.parse_btn.clicked.connect(self._start_parse)

        self.browser_btn = QPushButton(t("vp_browser_btn"))
        self.browser_btn.setIcon(get_icon("globe", th["text_muted"], 16))
        self.browser_btn.setToolTip(t("vp_browser_tooltip"))
        self.browser_btn.clicked.connect(self._open_in_browser)

        action_row.addWidget(paste_btn)
        action_row.addWidget(clear_btn)
        action_row.addStretch()
        action_row.addWidget(self.browser_btn)
        action_row.addWidget(self.parse_btn)
        in_layout.addLayout(action_row)

        layout.addWidget(input_group)

        # 进度与状态条
        self.pbar = QProgressBar()
        self.pbar.setRange(0, 0)
        self.pbar.setFixedHeight(3)
        self.pbar.setTextVisible(False)
        self.pbar.hide()
        layout.addWidget(self.pbar)

        self.status_lbl = QLabel("")
        self.status_lbl.setStyleSheet(f"color: {th['accent']}; font-size: 11px;")
        layout.addWidget(self.status_lbl)

        # 3. 解析结果卡片展示区
        self.result_group = QGroupBox(t("vp_result_group"))
        res_layout = QVBoxLayout(self.result_group)
        res_layout.setSpacing(10)

        media_card = QHBoxLayout()
        self.cover_lbl = QLabel(t("vp_no_cover"))
        self.cover_lbl.setFixedSize(148, 96)
        self.cover_lbl.setAlignment(Qt.AlignCenter)
        self.cover_lbl.setStyleSheet(f"background: {th['bg_input']}; border: 1px solid {th['border']}; border-radius: 8px; color: {th['text_muted']};")
        media_card.addWidget(self.cover_lbl)

        info_col = QVBoxLayout()
        info_col.setSpacing(6)

        title_row = QHBoxLayout()
        title_row.addWidget(QLabel(t("vp_field_title")))
        self.title_edit = QLineEdit()
        self.title_edit.setPlaceholderText(t("vp_placeholder_title"))
        title_row.addWidget(self.title_edit, 1)
        info_col.addLayout(title_row)

        self.title_cand_row = QFrame()
        cand_row_lay = QHBoxLayout(self.title_cand_row)
        cand_row_lay.setContentsMargins(0, 0, 0, 0)
        cand_row_lay.setSpacing(6)
        cand_lbl = QLabel("备选标题:")
        cand_lbl.setStyleSheet(f"color: {th['text_muted']}; font-size: 11px;")
        self.title_cand_combo = QComboBox()
        self.title_cand_combo.setToolTip("从网页抓取的其他候选标题中快速切换（仍可直接在上方文本框修改）")
        self.title_cand_combo.currentIndexChanged.connect(self._on_title_cand_picked)
        cand_row_lay.addWidget(cand_lbl)
        cand_row_lay.addWidget(self.title_cand_combo, 1)
        self.title_cand_row.hide()
        info_col.addWidget(self.title_cand_row)

        url_row = QHBoxLayout()
        url_row.addWidget(QLabel(t("vp_field_url")))
        self.url_display = QLineEdit()
        self.url_display.setPlaceholderText(t("vp_placeholder_url"))
        url_row.addWidget(self.url_display, 1)
        info_col.addLayout(url_row)

        meta_row = QHBoxLayout()
        meta_row.setSpacing(8)
        meta_chip_style = (
            f"background-color: {th['bg_input']}; "
            f"border: 1px solid {th['border']}; "
            "border-radius: 10px; "
            "padding: 2px 10px; "
            f"color: {th['text_muted']}; "
            "font-size: 11px;"
        )
        self.tag_platform = QLabel(f"{t('vp_tag_platform')} --")
        self.tag_platform.setStyleSheet(meta_chip_style)
        self.tag_res = QLabel(f"{t('vp_tag_quality')} --")
        self.tag_res.setStyleSheet(meta_chip_style)
        self.tag_dur = QLabel(f"{t('vp_tag_duration')} --")
        self.tag_dur.setStyleSheet(meta_chip_style)

        meta_row.addWidget(self.tag_platform)
        meta_row.addWidget(self.tag_res)
        meta_row.addWidget(self.tag_dur)
        meta_row.addStretch()
        info_col.addLayout(meta_row)

        media_card.addLayout(info_col, 1)
        res_layout.addLayout(media_card)

        # 底部下载与复制操作栏
        btn_bar = QHBoxLayout()
        self.copy_link_btn = QPushButton(t("vp_copy_url"))
        self.copy_link_btn.setEnabled(False)
        self.copy_link_btn.setIcon(get_icon("copy", th["text_muted"], 14))
        self.copy_link_btn.clicked.connect(self._copy_parsed_url)

        self.copy_b64_btn = QPushButton(t("vp_copy_base64"))
        self.copy_b64_btn.setEnabled(False)
        self.copy_b64_btn.setIcon(get_icon("code", th["accent"], 14))
        self.copy_b64_btn.clicked.connect(self._copy_parsed_b64_url)

        self.edit_segs_btn = QPushButton("片段/去广告")
        self.edit_segs_btn.setEnabled(False)
        self.edit_segs_btn.setIcon(get_icon("stream", th["accent"], 14))
        self.edit_segs_btn.clicked.connect(self._open_segment_editor)

        self.save_pref_btn = QPushButton("记住网站偏好")
        self.save_pref_btn.setIcon(get_icon("star", "#f5c518", 14))
        self.save_pref_btn.clicked.connect(self._save_site_pref)

        self.crawl_dm_btn = QPushButton("单独爬弹幕")
        self.crawl_dm_btn.setIcon(get_icon("code", th["accent"], 14))
        self.crawl_dm_btn.setToolTip("爬取当前页面视频已有原生弹幕文件 (XML + ASS)")
        self.crawl_dm_btn.clicked.connect(self._crawl_danmaku_only)

        self.dm_mode_combo = QComboBox()
        self.dm_mode_combo.setToolTip("下载视频时是否同步保存站内原生弹幕文件（不强制重新封装视频）")
        self.dm_mode_combo.addItem("弹幕: 暂不爬取", "")
        self.dm_mode_combo.addItem("弹幕: 同步下载原生弹幕 (XML+ASS，不封装)", "save_only")

        self.live_photo_combo = QComboBox()
        self.live_photo_combo.setToolTip("按目标手机系统选择动态实况图封装格式（也可以直接导出通用 .gif 动态图）")
        from catcatch_app.core.motion_photo import LIVE_PHOTO_PROFILES
        for _key, _label in LIVE_PHOTO_PROFILES:
            self.live_photo_combo.addItem(f"实况格式: {_label}", _key)
        self.live_photo_combo.hide()

        self.download_btn = QPushButton(t("vp_add_download"))
        self.download_btn.setIcon(get_icon("download", th["accent_text"], 16))
        self.download_btn.setEnabled(False)
        self.download_btn.setFont(get_standard_font(10, bold=True))
        self.download_btn.setProperty("class", "primary")
        self.download_btn.clicked.connect(self._submit_to_downloader)

        btn_bar.addWidget(self.copy_link_btn)
        btn_bar.addWidget(self.copy_b64_btn)
        btn_bar.addWidget(self.edit_segs_btn)
        btn_bar.addWidget(self.save_pref_btn)
        btn_bar.addWidget(self.crawl_dm_btn)
        btn_bar.addWidget(self.dm_mode_combo)
        btn_bar.addWidget(self.live_photo_combo)
        btn_bar.addStretch()
        btn_bar.addWidget(self.download_btn)
        res_layout.addLayout(btn_bar)

        layout.addWidget(self.result_group)

        # 4. 同系列 / 合集选集批量爬取区 (仅检测到系列/合集时动态展开)
        self.series_group = QGroupBox(t("vp_series_title"))
        self.series_group.hide()
        ser_layout = QVBoxLayout(self.series_group)
        ser_layout.setSpacing(8)

        ser_top = QHBoxLayout()
        self.series_title_lbl = QLabel(t("vp_series_list"))
        self.series_title_lbl.setStyleSheet(f"color: {th['accent']}; font-weight: 600; font-size: 12px;")
        ser_top.addWidget(self.series_title_lbl, 1)

        ser_btn_qss = "QPushButton { padding: 4px 10px; font-size: 11.5px; min-height: 22px; }"
        btn_sel_all = QPushButton(t("vp_sel_all"))
        btn_sel_all.setStyleSheet(ser_btn_qss)
        btn_sel_all.clicked.connect(lambda: self._series_toggle_all(True))
        btn_sel_none = QPushButton(t("vp_sel_none"))
        btn_sel_none.setStyleSheet(ser_btn_qss)
        btn_sel_none.clicked.connect(lambda: self._series_toggle_all(False))
        btn_sel_after = QPushButton(t("vp_sel_after"))
        btn_sel_after.setStyleSheet(ser_btn_qss)
        btn_sel_after.clicked.connect(self._series_select_from_current)

        self.range_input = QLineEdit()
        self.range_input.setPlaceholderText(t("vp_range_ph"))
        self.range_input.setMinimumWidth(88)
        self.range_input.setMaximumWidth(120)
        self.range_input.setMinimumHeight(28)
        btn_range_apply = QPushButton(t("vp_range_apply"))
        btn_range_apply.setStyleSheet(ser_btn_qss)
        btn_range_apply.clicked.connect(self._series_apply_range)

        ser_top.addWidget(btn_sel_all)
        ser_top.addWidget(btn_sel_none)
        ser_top.addWidget(btn_sel_after)
        ser_top.addWidget(self.range_input)
        ser_top.addWidget(btn_range_apply)
        ser_layout.addLayout(ser_top)

        self.series_list = QListWidget()
        self.series_list.setMinimumHeight(140)
        self.series_list.setMaximumHeight(200)
        self.series_list.setStyleSheet(f"""
            QListWidget {{
                background-color: {th['bg_input']};
                border: 1px solid {th['border']};
                border-radius: 6px;
                padding: 4px;
            }}
            QListWidget::item {{
                padding: 5px 8px;
                border-radius: 4px;
                color: {th['text_main']};
            }}
            QListWidget::item:hover {{
                background-color: {th['bg_hover']};
            }}
        """)
        self.series_list.itemChanged.connect(self._update_series_btn_count)
        ser_layout.addWidget(self.series_list)

        ser_bottom = QHBoxLayout()
        self.chk_series_subdir = QCheckBox(t("vp_sub_dir"))
        self.chk_series_subdir.setChecked(True)
        self.chk_series_prefix = QCheckBox(t("vp_num_prefix"))
        self.chk_series_prefix.setChecked(True)

        self.series_download_btn = QPushButton(t("vp_dl_selected", count=0))
        self.series_download_btn.setIcon(get_icon("download", th["accent_text"], 15))
        self.series_download_btn.setProperty("class", "primary")
        self.series_download_btn.clicked.connect(self._submit_series_downloads)

        ser_bottom.addWidget(self.chk_series_subdir)
        ser_bottom.addWidget(self.chk_series_prefix)
        ser_bottom.addStretch()
        ser_bottom.addWidget(self.series_download_btn)
        ser_layout.addLayout(ser_bottom)

        layout.addWidget(self.series_group, 1)

    def _check_clipboard(self):
        cb = QApplication.clipboard()
        text = cb.text().strip()
        if any(k in text for k in ["bilibili.com", "b23.tv", "douyin.com", "v.douyin.com", "kuaishou.com", "xiaohongshu.com"]):
            self.input_edit.setText(text)
            self._start_parse()

    def _paste_clipboard(self):
        cb = QApplication.clipboard()
        self.input_edit.setText(cb.text().strip())

    def _start_parse(self):
        text = self.input_edit.toPlainText().strip()
        if not text:
            QMessageBox.warning(self, t("notice"), t("vp_enter_link"))
            return

        self.parse_btn.setEnabled(False)
        self.pbar.show()
        self.status_lbl.setText(t("vp_parsing_hint"))
        self.status_lbl.setStyleSheet(f"color: {get_current_theme()['accent']}; font-size: 11px;")

        eff_proxy = config.get_effective_proxy()
        self._parse_thread = AsyncParseThread(text, proxy=eff_proxy)
        self._parse_thread.finished.connect(self._on_parse_success)
        self._parse_thread.failed.connect(self._on_parse_failed)
        self._parse_thread.start()

    def _on_title_cand_picked(self, idx: int):
        if idx < 0:
            return
        val = self.title_cand_combo.itemData(idx)
        if val:
            self.title_edit.setText(val)

    def _on_parse_success(self, res):
        self.parse_btn.setEnabled(True)
        self.pbar.hide()
        self._current_result = res

        best_title = res.get("title", "")
        self.title_edit.setText(best_title)
        cands = list(res.get("title_candidates") or [])
        if best_title and best_title not in cands:
            cands.insert(0, best_title)
        self.title_cand_combo.blockSignals(True)
        self.title_cand_combo.clear()
        if len(cands) > 1:
            for i, c in enumerate(cands):
                label = f"★ 默认推荐: {c}" if i == 0 else f"备选 {i}: {c}"
                self.title_cand_combo.addItem(label, c)
            self.title_cand_combo.setCurrentIndex(0)
            self.title_cand_row.show()
        else:
            self.title_cand_row.hide()
        self.title_cand_combo.blockSignals(False)

        self.url_display.setText(res.get("url", ""))

        # 平台识别
        u = (res.get("url") or "").lower()
        orig = self.input_edit.toPlainText().lower()
        platform = t("vp_plat_generic")
        if "douyin" in orig or "douyinvod" in u: platform = t("vp_plat_douyin")
        elif "bilibili" in orig or "bilivideo" in u or "b23.tv" in orig: platform = "Bilibili"
        elif "kuaishou" in orig or "kwaicdn" in u: platform = t("vp_plat_kuaishou")
        elif "xiaohongshu" in orig or "xhscdn" in u: platform = t("vp_plat_xhs")
        elif "youtube" in orig or "youtu.be" in orig: platform = "YouTube"

        self.tag_platform.setText(f"{t('vp_tag_platform')} {platform}")
        self.tag_res.setText(f"{t('vp_tag_quality')} {res.get('resolution') or t('vp_plat_best')}")
        dur = res.get("duration", 0)
        self.tag_dur.setText(f"{t('vp_tag_duration')} {dur // 60:02d}:{dur % 60:02d}" if dur > 0 else f"{t('vp_tag_duration')} --")

        # 异步加载封面/图片预览
        cover_url = res.get("cover") or (res.get("url") if res.get("media_type") == "image" else "")
        if cover_url:
            self._load_cover(cover_url, res.get("headers") or {})
        else:
            self.cover_lbl.setText(t("vp_no_cover"))

        has_single_url = bool(res.get("success") and res.get("url"))
        self.copy_link_btn.setEnabled(has_single_url)
        self.copy_b64_btn.setEnabled(has_single_url)
        self.edit_segs_btn.setEnabled(has_single_url and (res.get("media_type") == "m3u8" or ".m3u8" in u))
        self.download_btn.setEnabled(has_single_url)

        # 同系列 / 合集列表自动展开
        series = res.get("series")
        self._populate_series_panel(series)

        has_live = (res.get("media_type") == "live_photo") or any(
            (e.get("media_type") == "live_photo") for e in ((series or {}).get("episodes") or [])
        )
        self.live_photo_combo.setVisible(has_live)
        self.dm_mode_combo.setVisible(not has_live)
        self.crawl_dm_btn.setVisible(not has_live)

        if has_single_url:
            if series and series.get("has_series"):
                self.status_lbl.setText(t("vp_series_found_ok", count=series.get("total", 0)))
            else:
                self.status_lbl.setText(t("vp_success_hint"))
            self.status_lbl.setStyleSheet("color: #22c55e; font-size: 11px;")
        elif series and series.get("has_series"):
            self.status_lbl.setText(res.get("error") or t("vp_series_found_only", count=series.get("total", 0)))
            self.status_lbl.setStyleSheet("color: #d97706; font-size: 11px;")

    def _populate_series_panel(self, series):
        self._current_series = series
        self.series_list.blockSignals(True)
        self.series_list.clear()

        if not series or not series.get("has_series") or not series.get("episodes"):
            self.series_list.blockSignals(False)
            self.series_group.hide()
            self.resize(800, 580)
            return

        episodes = series["episodes"]
        cur_idx = int(series.get("current_index") or 0)
        s_title = series.get("series_title") or t("vp_series_list")
        s_type = series.get("series_type") or ""
        if s_type in ("gallery", "resource_list"):
            self.series_title_lbl.setText(f"{s_title} (共 {len(episodes)} 项资源)")
        else:
            self.series_title_lbl.setText(t("vp_series_total", title=s_title, count=len(episodes)))

        th = get_current_theme()
        type_badge_map = {"image": "[图片] ", "live_photo": "[实况图] ", "audio": "[音频] ", "file": "[文件] ", "dual_dash": "[实况/双流] "}
        for i, ep in enumerate(episodes):
            dur = int(ep.get("duration") or 0)
            dur_str = f"  [{dur // 60:02d}:{dur % 60:02d}]" if dur > 0 else ""
            cur_mark = t("vp_cur_ep") if i == cur_idx else ""
            t_badge = type_badge_map.get(ep.get("media_type") or "", "")
            if (ep.get("media_type") or "") == "image" and str(ep.get("format") or "").lower().lstrip(".") in ("gif", "apng"):
                t_badge = "[动图] "
            label = f"{int(ep.get('index') or (i + 1)):02d}. {t_badge}{ep.get('title') or t('vp_ep_fmt', idx=i+1)}{dur_str}{cur_mark}"
            item = QListWidgetItem(label)
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked)
            item.setData(Qt.UserRole, ep)
            if i == cur_idx:
                item.setForeground(QColor(th["accent"]))
            self.series_list.addItem(item)

        self.series_list.blockSignals(False)
        self.series_group.show()
        self._update_series_btn_count()
        self.resize(820, 760)

    def _series_toggle_all(self, checked: bool):
        state = Qt.Checked if checked else Qt.Unchecked
        self.series_list.blockSignals(True)
        for i in range(self.series_list.count()):
            self.series_list.item(i).setCheckState(state)
        self.series_list.blockSignals(False)
        self._update_series_btn_count()

    def _series_select_from_current(self):
        cur_idx = int((self._current_series or {}).get("current_index") or 0)
        self.series_list.blockSignals(True)
        for i in range(self.series_list.count()):
            self.series_list.item(i).setCheckState(Qt.Checked if i >= cur_idx else Qt.Unchecked)
        self.series_list.blockSignals(False)
        self._update_series_btn_count()

    def _series_apply_range(self):
        raw = self.range_input.text().strip()
        m = re.match(r'^(\d+)\s*[-~到]\s*(\d+)$', raw)
        if not m:
            QMessageBox.information(self, t("notice"), t("vp_range_err"))
            return
        start_idx = max(1, int(m.group(1))) - 1
        end_idx = min(self.series_list.count(), int(m.group(2))) - 1
        self.series_list.blockSignals(True)
        for i in range(self.series_list.count()):
            self.series_list.item(i).setCheckState(Qt.Checked if start_idx <= i <= end_idx else Qt.Unchecked)
        self.series_list.blockSignals(False)
        self._update_series_btn_count()

    def _update_series_btn_count(self):
        cnt = 0
        for i in range(self.series_list.count()):
            if self.series_list.item(i).checkState() == Qt.Checked:
                cnt += 1
        s_type = (self._current_series or {}).get("series_type") or ""
        if s_type in ("gallery", "resource_list"):
            self.series_download_btn.setText(f"一键下载选中资源 ({cnt} 项)")
        else:
            self.series_download_btn.setText(t("vp_dl_selected", count=cnt))
        self.series_download_btn.setEnabled(cnt > 0)

    def _submit_series_downloads(self):
        if not self._current_series:
            return
        selected_eps = []
        for i in range(self.series_list.count()):
            it = self.series_list.item(i)
            if it.checkState() == Qt.Checked:
                ep = it.data(Qt.UserRole)
                if ep:
                    selected_eps.append(ep)
        if not selected_eps:
            return

        series_title = self._current_series.get("series_title") or self.title_edit.text().strip() or t("vp_series_list")
        target_dir = submit_series_downloads(
            episodes=selected_eps,
            series_title=series_title,
            save_dir=config.get("save_dir"),
            create_subdir=self.chk_series_subdir.isChecked(),
            add_index_prefix=self.chk_series_prefix.isChecked(),
            proxy=config.get_effective_proxy(),
            extra_headers=(self._current_result or {}).get("headers") or {},
            live_photo_profile=(self.live_photo_combo.currentData() or "google"),
        )
        QMessageBox.information(
            self, t("notice"),
            t("vp_series_started", title=series_title, count=len(selected_eps), dir=target_dir)
        )
        self.accept()

    def _open_in_browser(self):
        text = self.input_edit.toPlainText().strip()
        m = re.search(r'https?://[^\s<>"]+', text)
        url = m.group(0) if m else text
        if not url.startswith("http"):
            QMessageBox.warning(self, t("notice"), t("vp_enter_web_link"))
            return
        webbrowser.open(url)
        self.status_lbl.setText(t("vp_browser_hint"))
        self.status_lbl.setStyleSheet(f"color: {get_current_theme()['accent']}; font-size: 11px;")

    def _on_parse_failed(self, msg):
        self.parse_btn.setEnabled(True)
        self.pbar.hide()
        self._populate_series_panel(None)
        if "安全防护" in msg or "风控" in msg or "浏览器" in msg:
            self.status_lbl.setText(f"{t('notice')}: {msg}")
            self.status_lbl.setStyleSheet("color: #fbbf24; font-size: 11px; font-weight: 500;")
        else:
            self.status_lbl.setText(f"{t('notice')}: {msg}")
            self.status_lbl.setStyleSheet("color: #f87171; font-size: 11px;")

    def _on_cover_ready(self, qimg):
        try:
            pix = QPixmap.fromImage(qimg)
            if not pix.isNull():
                scaled = pix.scaled(148, 96, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
                self.cover_lbl.setPixmap(scaled)
        except Exception:
            self.cover_lbl.setText(t("vp_no_cover"))

    def _load_cover(self, url, extra_headers=None):
        def _fetch():
            try:
                from PyQt5.QtGui import QImage
                hdrs = {"User-Agent": "Mozilla/5.0"}
                if isinstance(extra_headers, dict):
                    for k, v in extra_headers.items():
                        if v:
                            hdrs[k] = v
                req = urllib.request.Request(url, headers=hdrs)
                with urllib.request.urlopen(req, timeout=5) as resp:
                    data = resp.read()
                    qimg = QImage()
                    if qimg.loadFromData(data) and not qimg.isNull():
                        try:
                            self._cover_ready_sig.emit(qimg)
                        except RuntimeError:
                            return
                    else:
                        try:
                            self._cover_fail_sig.emit()
                        except RuntimeError:
                            return
            except Exception:
                try:
                    self._cover_fail_sig.emit()
                except RuntimeError:
                    pass
        import threading
        threading.Thread(target=_fetch, daemon=True).start()

    def closeEvent(self, event):
        if self._parse_thread and self._parse_thread.isRunning():
            self._parse_thread.wait(1500)
        super().closeEvent(event)

    def _open_segment_editor(self):
        url = self.url_display.text().strip() or (self._current_result or {}).get("url", "")
        if not url or ".m3u8" not in url.lower():
            QMessageBox.information(self, t("notice"), "当前解析结果不是 M3U8 流媒体，无需片段编辑。")
            return
        from catcatch_app.ui.m3u8_segment_editor_dialog import M3u8SegmentEditorDialog
        dlg = M3u8SegmentEditorDialog(
            m3u8_url=url,
            headers=(self._current_result or {}).get("headers") or {},
            proxy=config.get_effective_proxy(),
            excluded_segments=getattr(self, "_excluded_segments", []),
            keep_all=getattr(self, "_keep_all_segments", False),
            parent=self,
        )
        if dlg.exec_() == QDialog.Accepted:
            self._excluded_segments = list(dlg.excluded_segments)
            self._keep_all_segments = bool(dlg.keep_all_segments)

    def _save_site_pref(self):
        raw_page = self.input_edit.toPlainText().strip()
        m = re.search(r'https?://[^\s<>"]+', raw_page)
        page_u = m.group(0) if m else raw_page
        title = self.title_edit.text().strip()
        v_url = self.url_display.text().strip()
        if not page_u:
            QMessageBox.information(self, t("notice"), "请先输入或解析网站地址")
            return
        from catcatch_app.ui.site_prefs_dialog import SiteConfigAndPrefsDialog
        dlg = SiteConfigAndPrefsDialog(self, initial_url=page_u, initial_title=title, initial_video_url=v_url, initial_tab=1)
        dlg.exec_()

    def _copy_parsed_url(self):
        url = self.url_display.text().strip()
        if url:
            QApplication.clipboard().setText(url)
            QMessageBox.information(self, t("notice"), t("vp_copy_success"))

    def _copy_parsed_b64_url(self):
        url = self.url_display.text().strip()
        if url:
            import base64
            b64_str = base64.b64encode(url.encode("utf-8")).decode("utf-8")
            QApplication.clipboard().setText(b64_str)
            QMessageBox.information(self, t("notice"), t("vp_copy_b64_success"))

    def _submit_to_downloader(self):
        if not self._current_result:
            return
        url = self.url_display.text().strip() or self._current_result.get("url")
        title = self.title_edit.text().strip() or self._current_result.get("title") or "video"
        audio_url = self._current_result.get("audio_url", "")
        from catcatch_app.core.video_parser import _infer_url_extension
        media_type = self._current_result.get("media_type") or ("bili_dash" if audio_url else ("m3u8" if ".m3u8" in url else "video"))
        headers = self._current_result.get("headers", {})
        fmt = (
            self._current_result.get("format")
            or _infer_url_extension(url, default_ext=(".jpg" if media_type == "image" else (".m4a" if media_type == "audio" else ".mp4"))).lstrip(".")
        )

        raw_input_txt = self.input_edit.toPlainText().strip()
        m_page_u = re.search(r'https?://[^\s<>"]+', raw_input_txt)
        clean_page_url = self._current_result.get("page_url") or (m_page_u.group(0) if m_page_u else raw_input_txt)

        task_info = {
            "url": url,
            "audio_url": audio_url,
            "cover_url": self._current_result.get("cover_url") or self._current_result.get("cover") or "",
            "live_photo_profile": (self.live_photo_combo.currentData() or "google"),
            "title": title,
            "save_name": title,
            "save_dir": config.get("save_dir"),
            "media_type": media_type,
            "resolution": self._current_result.get("resolution", ""),
            "duration": self._current_result.get("duration", 0),
            "format": fmt,
            "target_format": self._current_result.get("target_format", ""),
            "headers": headers,
            "pageUrl": clean_page_url,
            "danmaku_merge_mode": self.dm_mode_combo.currentData() or "",
            "danmaku_source": self.input_edit.toPlainText().strip() or url,
            "excluded_segments": getattr(self, "_excluded_segments", []),
            "keep_all_segments": getattr(self, "_keep_all_segments", False),
            "thread_count": config.get("max_threads_per_task", 16),
            "proxy": self._current_result.get("preferred_proxy") or self._current_result.get("used_proxy") or config.get_effective_proxy(),
            # 抖音/YouTube 适配：视频 ID 与候选直链（兼容 url_list/video_urls 与 audio_url_list/audio_urls）
            "aweme_id": self._current_result.get("aweme_id", ""),
            "video_url_list": [u for u in (self._current_result.get("url_list") or self._current_result.get("video_urls") or []) if isinstance(u, str) and u.strip()],
            "audio_url_list": [u for u in (self._current_result.get("audio_url_list") or self._current_result.get("audio_urls") or []) if isinstance(u, str) and u.strip()],
        }

        task_manager.add_task(task_info, auto_start=True)
        QMessageBox.information(self, t("notice"), f"{t('pushed_queue')}:\n{title}")
        self.accept()

    def _crawl_danmaku_only(self):
        raw_page = self.input_edit.toPlainText().strip()
        m = re.search(r'https?://[^\s<>"]+', raw_page)
        src = m.group(0) if m else (raw_page or self.url_display.text().strip())
        if not src:
            QMessageBox.information(self, t("notice"), "请先输入或解析视频网页链接（支持 B站 / AcFun / XML 链接）")
            return
        self.crawl_dm_btn.setEnabled(False)
        self.status_lbl.setText("正在爬取视频现有弹幕并生成 ASS+XML...")
        title = re.sub(r'[\\/*?:"<>|]', "_", (self.title_edit.text().strip() or "danmaku")).strip() or "danmaku"
        headers = (self._current_result or {}).get("headers") or {}

        def _work():
            try:
                from catcatch_app.core.danmaku_engine import crawl_danmaku_auto, save_danmaku_xml, convert_danmaku_to_ass
                items, meta = crawl_danmaku_auto(src, headers=headers)
                if not items:
                    raise ValueError("未抓取到任何弹幕数据")
                base = os.path.join(config.get("save_dir"), re.sub(r'[\\/*?:"<>|]', "_", meta.get("title") or title) or title)
                xml_p = save_danmaku_xml(items, f"{base}.xml")
                ass_p = convert_danmaku_to_ass(items, f"{base}.ass")
                self._dm_crawl_done_sig.emit(True, f"成功爬取 {len(items)} 条弹幕！\nASS: {ass_p}\nXML: {xml_p}")
            except Exception as ex:
                self._dm_crawl_done_sig.emit(False, str(ex))

        import threading
        threading.Thread(target=_work, daemon=True).start()

    def _on_dm_crawl_done(self, ok: bool, msg: str):
        self.crawl_dm_btn.setEnabled(True)
        if ok:
            self.status_lbl.setText("弹幕爬取完成")
            QMessageBox.information(self, "弹幕爬取完成", msg)
        else:
            self.status_lbl.setText(f"弹幕爬取失败: {msg}")
            QMessageBox.warning(self, t("notice"), f"弹幕爬取失败:\n{msg}")
