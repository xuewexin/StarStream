"""
CatCatch Downloader - FFmpeg Toolbox Dialog (内置 FFmpeg 视音频超级工具箱)
无 Emoji、全矢量图标、现代工程级界面设计
"""
import os
from PyQt5.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QComboBox, QFileDialog, QTabWidget, QWidget,
    QProgressBar, QTextEdit, QGroupBox, QMessageBox, QSpinBox,
    QFrame
)
from PyQt5.QtCore import Qt, pyqtSignal, QObject

from catcatch_app.core.config import config
from catcatch_app.core.i18n import t
from catcatch_app.core.ffmpeg_engine import (
    is_ffmpeg_available, probe_media_info, transcode,
    mux_video_audio, extract_audio, trim_media, repair_media
)
from catcatch_app.core.video_enhancer import (
    find_realesrgan_path, download_realesrgan_engine,
    enhance_video_fast, enhance_video_ai
)
from catcatch_app.ui.icons import get_icon, get_app_icon
from catcatch_app.ui.styles import get_current_theme, get_standard_font
from catcatch_app.ui.batch_convert_dialog import BatchConvertDialog


class WorkerBridge(QObject):
    progress_sig = pyqtSignal(float, str, str)
    log_sig = pyqtSignal(str)
    finished_sig = pyqtSignal(bool, str)
    ai_done_sig = pyqtSignal(bool, str)


class FFmpegToolboxDialog(QDialog):
    def __init__(self, parent=None, preset_file="", preset_danmaku_source="", initial_tab=None):
        super().__init__(parent)
        self.setWindowTitle(t("ff_title"))
        self.setWindowIcon(get_app_icon())
        self.resize(740, 620)
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowContextHelpButtonHint)
        self._preset_dm_source = preset_danmaku_source
        self._initial_tab = initial_tab

        self.bridge = WorkerBridge()
        self.bridge.ai_done_sig.connect(self._on_ai_dl_done)
        self.bridge.progress_sig.connect(self._on_progress)
        self.bridge.log_sig.connect(self._on_log)
        self.bridge.finished_sig.connect(self._on_finished)

        self.current_task = None
        self._init_ui(preset_file)
        self._check_ffmpeg_status()

    def _init_ui(self, preset_file):
        th = get_current_theme()
        main_layout = QVBoxLayout(self)
        main_layout.setSpacing(10)

        # 状态指示条
        self.status_banner = QLabel(t("ff_detecting"))
        self.status_banner.setStyleSheet(f"padding: 6px 12px; background-color: {th['bg_card']}; color: {th['text_main']}; border: 1px solid {th['border']}; border-radius: 4px; font-weight: 500;")
        main_layout.addWidget(self.status_banner)

        # 选项卡
        self.tabs = QTabWidget()
        self.tabs.addTab(self._create_convert_tab(preset_file), t("ff_tab_convert"))
        self.tabs.addTab(self._create_batch_tab(preset_file), t("ff_tab_batch"))
        self.tabs.addTab(self._create_mux_tab(preset_file), t("ff_tab_mux"))
        self.tabs.addTab(self._create_extract_tab(preset_file), t("ff_tab_audio"))
        self.tabs.addTab(self._create_trim_tab(preset_file), t("ff_tab_cut"))
        self.tabs.addTab(self._create_repair_tab(preset_file), t("ff_tab_repair"))
        self.tabs.addTab(self._create_enhance_tab(preset_file), t("ff_tab_enhance"))
        self.dm_tab = self._create_danmaku_tab(preset_file)
        self.tabs.addTab(self.dm_tab, "弹幕爬取与合并")
        self.tabs.addTab(self._create_probe_tab(preset_file), t("ff_tab_probe"))
        if getattr(self, "_initial_tab", None) == "danmaku":
            self.tabs.setCurrentWidget(self.dm_tab)
        main_layout.addWidget(self.tabs)

        # 底部执行输出
        exec_group = QGroupBox(t("ff_log_grp"))
        exec_layout = QVBoxLayout(exec_group)

        prog_layout = QHBoxLayout()
        self.prog_bar = QProgressBar()
        self.prog_bar.setRange(0, 100)
        self.prog_bar.setValue(0)
        self.spd_label = QLabel("")
        prog_layout.addWidget(self.prog_bar, 4)
        prog_layout.addWidget(self.spd_label, 1)
        exec_layout.addLayout(prog_layout)

        self.log_text = QTextEdit()
        self.log_text.setReadOnly(True)
        self.log_text.setMaximumHeight(130)
        self.log_text.setFont(get_standard_font(9))
        self.log_text.setStyleSheet(f"background-color: {th['bg_input']}; color: {th['text_main']}; font-size: 11px; border: 1px solid {th['border']};")
        exec_layout.addWidget(self.log_text)

        btn_row = QHBoxLayout()
        self.open_dir_btn = QPushButton(t("ff_open_out"))
        self.open_dir_btn.setIcon(get_icon("folder", th["text_muted"], 16))
        self.open_dir_btn.clicked.connect(self._open_output_dir)
        self.open_dir_btn.setEnabled(False)
        self.cancel_btn = QPushButton(t("ff_stop"))
        self.cancel_btn.setIcon(get_icon("stop", th["text_muted"], 16))
        self.cancel_btn.clicked.connect(self._cancel_task)
        self.cancel_btn.setEnabled(False)
        self.close_btn = QPushButton(t("ff_close"))
        self.close_btn.clicked.connect(self.close)

        btn_row.addWidget(self.open_dir_btn)
        btn_row.addStretch()
        btn_row.addWidget(self.cancel_btn)
        btn_row.addWidget(self.close_btn)
        exec_layout.addLayout(btn_row)

        main_layout.addWidget(exec_group)
        self.last_output_file = ""

    def _check_ffmpeg_status(self):
        th = get_current_theme()
        is_light = bool(th.get("is_light"))
        ok, msg = is_ffmpeg_available()
        if ok:
            self.status_banner.setText(t("ff_ready_banner", path=msg))
            bg = "#dcfce7" if is_light else "#14241e"
            fg = "#15803d" if is_light else "#4ade80"
            bdr = "#86efac" if is_light else "#166534"
            self.status_banner.setStyleSheet(f"padding: 6px 12px; background-color: {bg}; color: {fg}; border: 1px solid {bdr}; border-radius: 4px; font-weight: 500;")
        else:
            self.status_banner.setText(t("ff_miss_banner", msg=msg))
            bg = "#fee2e2" if is_light else "#2e171b"
            fg = "#b91c1c" if is_light else "#f87171"
            bdr = "#fca5a5" if is_light else "#991b1b"
            self.status_banner.setStyleSheet(f"padding: 6px 12px; background-color: {bg}; color: {fg}; border: 1px solid {bdr}; border-radius: 4px; font-weight: 500;")

    # 1. 批量转换 Tab
    def _create_batch_tab(self, preset_file):
        th = get_current_theme()
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(16)

        info_box = QFrame()
        info_box.setStyleSheet(f"background-color: {th['bg_card']}; border: 1px solid {th['border']}; border-radius: 8px; padding: 18px;")
        ib_layout = QVBoxLayout(info_box)
        ib_layout.setSpacing(12)

        title_row = QHBoxLayout()
        title_icon = QLabel()
        title_icon.setPixmap(get_icon("refresh", th["accent"], 18).pixmap(18, 18))
        title = QLabel(t("ff_batch_hdr"))
        title.setStyleSheet(f"font-size: 15px; font-weight: 700; color: {th['text_main']}; border: none; background: transparent;")
        title_row.addWidget(title_icon)
        title_row.addWidget(title, 1)
        ib_layout.addLayout(title_row)

        desc = QLabel(t("ff_batch_desc"))
        desc.setWordWrap(True)
        desc.setStyleSheet(f"color: {th['text_muted']}; line-height: 1.6; font-size: 12px; border: none; background: transparent;")
        ib_layout.addWidget(desc)

        btn_open = QPushButton(t("ff_batch_open_btn"))
        btn_open.setIcon(get_icon("refresh", th["accent_text"], 14))
        btn_open.setProperty("class", "primary")
        def open_dialog():
            files = [preset_file] if preset_file and os.path.exists(preset_file) else None
            dlg = BatchConvertDialog(self, preset_files=files)
            dlg.exec_()
        btn_open.clicked.connect(open_dialog)
        ib_layout.addWidget(btn_open, 0, Qt.AlignLeft)

        layout.addWidget(info_box)
        layout.addStretch()
        return widget

    # 2. 单文件格式转换 Tab
    def _create_convert_tab(self, preset_file):
        th = get_current_theme()
        widget = QWidget()
        layout = QVBoxLayout(widget)

        in_row = QHBoxLayout()
        in_row.addWidget(QLabel(t("ff_in_file")))
        self.conv_in_edit = QLineEdit(preset_file)
        conv_browse_in = QPushButton(t("ff_browse"))
        conv_browse_in.setIcon(get_icon("folder", th["text_muted"], 16))
        conv_browse_in.clicked.connect(lambda: self._choose_file(self.conv_in_edit))
        in_row.addWidget(self.conv_in_edit)
        in_row.addWidget(conv_browse_in)
        layout.addLayout(in_row)

        param_box = QGroupBox(t("ff_params"))
        p_layout = QVBoxLayout(param_box)

        r1 = QHBoxLayout()
        r1.addWidget(QLabel(t("ff_tgt_fmt")))
        self.conv_fmt_combo = QComboBox()
        self.conv_fmt_combo.addItems([t("ff_mp4_rec"), "MKV", "TS", "MOV", "FLV", "WebM"])
        r1.addWidget(self.conv_fmt_combo)

        r1.addWidget(QLabel(t("ff_vcodec")))
        self.conv_vcodec_combo = QComboBox()
        self.conv_vcodec_combo.addItems([t("ff_vc_copy"), t("ff_vc_264"), t("ff_vc_265")])
        r1.addWidget(self.conv_vcodec_combo)
        p_layout.addLayout(r1)

        r2 = QHBoxLayout()
        r2.addWidget(QLabel(t("ff_acodec")))
        self.conv_acodec_combo = QComboBox()
        self.conv_acodec_combo.addItems([t("ff_ac_copy"), t("ff_ac_aac"), "MP3"])
        r2.addWidget(self.conv_acodec_combo)

        r2.addWidget(QLabel(t("ff_crf")))
        self.conv_crf_spin = QSpinBox()
        self.conv_crf_spin.setRange(15, 35)
        self.conv_crf_spin.setValue(23)
        r2.addWidget(self.conv_crf_spin)
        p_layout.addLayout(r2)

        layout.addWidget(param_box)

        out_row = QHBoxLayout()
        out_row.addWidget(QLabel(t("ff_out_path")))
        self.conv_out_edit = QLineEdit()
        self.conv_in_edit.textChanged.connect(lambda p_txt: self._auto_fill_out(p_txt, self.conv_out_edit, ".mp4"))
        conv_browse_out = QPushButton(t("ff_save_as"))
        conv_browse_out.clicked.connect(lambda: self._save_file(self.conv_out_edit))
        out_row.addWidget(self.conv_out_edit)
        out_row.addWidget(conv_browse_out)
        layout.addLayout(out_row)

        btn_row = QHBoxLayout()
        self.conv_start_btn = QPushButton(t("ff_start_convert"))
        self.conv_start_btn.setIcon(get_icon("play", th["accent_text"], 16))
        self.conv_start_btn.setProperty("class", "primary")
        self.conv_start_btn.clicked.connect(self._start_convert)
        btn_row.addStretch()
        btn_row.addWidget(self.conv_start_btn)
        layout.addLayout(btn_row)
        layout.addStretch()

        if preset_file:
            self._auto_fill_out(preset_file, self.conv_out_edit, ".mp4")

        return widget

    # 2. 音视频混流 Tab
    def _create_mux_tab(self, preset_file):
        th = get_current_theme()
        widget = QWidget()
        layout = QVBoxLayout(widget)

        r1 = QHBoxLayout()
        r1.addWidget(QLabel(t("ff_v_stream")))
        self.mux_v_edit = QLineEdit(preset_file)
        btn_v = QPushButton(t("ff_browse"))
        btn_v.setIcon(get_icon("folder", th["text_muted"], 16))
        btn_v.clicked.connect(lambda: self._choose_file(self.mux_v_edit))
        r1.addWidget(self.mux_v_edit)
        r1.addWidget(btn_v)
        layout.addLayout(r1)

        r2 = QHBoxLayout()
        r2.addWidget(QLabel(t("ff_a_stream")))
        self.mux_a_edit = QLineEdit()
        btn_a = QPushButton(t("ff_browse"))
        btn_a.setIcon(get_icon("folder", th["text_muted"], 16))
        btn_a.clicked.connect(lambda: self._choose_file(self.mux_a_edit))
        r2.addWidget(self.mux_a_edit)
        r2.addWidget(btn_a)
        layout.addLayout(r2)

        r3 = QHBoxLayout()
        r3.addWidget(QLabel(t("ff_mux_out")))
        self.mux_out_edit = QLineEdit()
        self.mux_v_edit.textChanged.connect(lambda p_txt: self._auto_fill_out(p_txt, self.mux_out_edit, "_mux.mp4"))
        btn_out = QPushButton(t("ff_save_as"))
        btn_out.clicked.connect(lambda: self._save_file(self.mux_out_edit))
        r3.addWidget(self.mux_out_edit)
        r3.addWidget(btn_out)
        layout.addLayout(r3)

        btn_row = QHBoxLayout()
        self.mux_start_btn = QPushButton(t("ff_start_mux"))
        self.mux_start_btn.setIcon(get_icon("play", th["accent_text"], 16))
        self.mux_start_btn.setProperty("class", "primary")
        self.mux_start_btn.clicked.connect(self._start_mux)
        btn_row.addStretch()
        btn_row.addWidget(self.mux_start_btn)
        layout.addLayout(btn_row)
        layout.addStretch()

        return widget

    # 3. 提取音频 Tab
    def _create_extract_tab(self, preset_file):
        th = get_current_theme()
        widget = QWidget()
        layout = QVBoxLayout(widget)

        r1 = QHBoxLayout()
        r1.addWidget(QLabel(t("ff_in_video")))
        self.ext_in_edit = QLineEdit(preset_file)
        btn_in = QPushButton(t("ff_browse"))
        btn_in.setIcon(get_icon("folder", th["text_muted"], 16))
        btn_in.clicked.connect(lambda: self._choose_file(self.ext_in_edit))
        r1.addWidget(self.ext_in_edit)
        r1.addWidget(btn_in)
        layout.addLayout(r1)

        r2 = QHBoxLayout()
        r2.addWidget(QLabel(t("ff_tgt_audio")))
        self.ext_fmt_combo = QComboBox()
        self.ext_fmt_combo.addItems(["MP3", "M4A / AAC", "WAV", "FLAC", t("ff_aud_copy")])
        self.ext_fmt_combo.currentIndexChanged.connect(self._on_extract_fmt_change)
        r2.addWidget(self.ext_fmt_combo)

        r2.addWidget(QLabel(t("ff_bitrate")))
        self.ext_br_combo = QComboBox()
        self.ext_br_combo.addItems(["320k", "256k", "192k", "128k"])
        self.ext_br_combo.setCurrentIndex(2)
        r2.addWidget(self.ext_br_combo)
        layout.addLayout(r2)

        r3 = QHBoxLayout()
        r3.addWidget(QLabel(t("ff_out_path")))
        self.ext_out_edit = QLineEdit()
        self.ext_in_edit.textChanged.connect(lambda p_txt: self._auto_fill_out(p_txt, self.ext_out_edit, ".mp3"))
        btn_out = QPushButton(t("ff_save_as"))
        btn_out.clicked.connect(lambda: self._save_file(self.ext_out_edit))
        r3.addWidget(self.ext_out_edit)
        r3.addWidget(btn_out)
        layout.addLayout(r3)

        btn_row = QHBoxLayout()
        self.ext_start_btn = QPushButton(t("ff_start_extract"))
        self.ext_start_btn.setIcon(get_icon("play", th["accent_text"], 16))
        self.ext_start_btn.setProperty("class", "primary")
        self.ext_start_btn.clicked.connect(self._start_extract)
        btn_row.addStretch()
        btn_row.addWidget(self.ext_start_btn)
        layout.addLayout(btn_row)
        layout.addStretch()

        return widget

    def _on_extract_fmt_change(self, idx):
        ext_map = {0: ".mp3", 1: ".m4a", 2: ".wav", 3: ".flac", 4: ".aac"}
        ext = ext_map.get(idx, ".mp3")
        self._auto_fill_out(self.ext_in_edit.text(), self.ext_out_edit, ext)

    # 4. 剪切 Tab
    def _create_trim_tab(self, preset_file):
        th = get_current_theme()
        widget = QWidget()
        layout = QVBoxLayout(widget)

        r1 = QHBoxLayout()
        r1.addWidget(QLabel(t("ff_in_file")))
        self.trim_in_edit = QLineEdit(preset_file)
        btn_in = QPushButton(t("ff_browse"))
        btn_in.setIcon(get_icon("folder", th["text_muted"], 16))
        btn_in.clicked.connect(lambda: self._choose_file(self.trim_in_edit))
        r1.addWidget(self.trim_in_edit)
        r1.addWidget(btn_in)
        layout.addLayout(r1)

        r2 = QHBoxLayout()
        r2.addWidget(QLabel(t("ff_start_t")))
        self.trim_start_edit = QLineEdit("00:00:00")
        r2.addWidget(self.trim_start_edit)

        r2.addWidget(QLabel(t("ff_end_t")))
        self.trim_end_edit = QLineEdit("00:01:00")
        r2.addWidget(self.trim_end_edit)
        layout.addLayout(r2)

        r3 = QHBoxLayout()
        r3.addWidget(QLabel(t("ff_out_path")))
        self.trim_out_edit = QLineEdit()
        self.trim_in_edit.textChanged.connect(lambda p_txt: self._auto_fill_out(p_txt, self.trim_out_edit, "_cut.mp4"))
        btn_out = QPushButton(t("ff_save_as"))
        btn_out.clicked.connect(lambda: self._save_file(self.trim_out_edit))
        r3.addWidget(self.trim_out_edit)
        r3.addWidget(btn_out)
        layout.addLayout(r3)

        btn_row = QHBoxLayout()
        self.trim_start_btn = QPushButton(t("ff_start_cut"))
        self.trim_start_btn.setIcon(get_icon("play", th["accent_text"], 16))
        self.trim_start_btn.setProperty("class", "primary")
        self.trim_start_btn.clicked.connect(self._start_trim)
        btn_row.addStretch()
        btn_row.addWidget(self.trim_start_btn)
        layout.addLayout(btn_row)
        layout.addStretch()

        return widget

    # 5. 修复 Tab
    def _create_repair_tab(self, preset_file):
        th = get_current_theme()
        widget = QWidget()
        layout = QVBoxLayout(widget)

        tip = QLabel(t("ff_rep_tip"))
        tip.setWordWrap(True)
        tip.setStyleSheet(f"color: {th['text_muted']}; font-size: 12px;")
        layout.addWidget(tip)

        r1 = QHBoxLayout()
        r1.addWidget(QLabel(t("ff_rep_in")))
        self.rep_in_edit = QLineEdit(preset_file)
        btn_in = QPushButton(t("ff_browse"))
        btn_in.setIcon(get_icon("folder", th["text_muted"], 16))
        btn_in.clicked.connect(lambda: self._choose_file(self.rep_in_edit))
        r1.addWidget(self.rep_in_edit)
        r1.addWidget(btn_in)
        layout.addLayout(r1)

        r2 = QHBoxLayout()
        r2.addWidget(QLabel(t("ff_rep_out")))
        self.rep_out_edit = QLineEdit()
        self.rep_in_edit.textChanged.connect(lambda p_txt: self._auto_fill_out(p_txt, self.rep_out_edit, "_fixed.mp4"))
        btn_out = QPushButton(t("ff_save_as"))
        btn_out.clicked.connect(lambda: self._save_file(self.rep_out_edit))
        r2.addWidget(self.rep_out_edit)
        r2.addWidget(btn_out)
        layout.addLayout(r2)

        btn_row = QHBoxLayout()
        self.rep_start_btn = QPushButton(t("ff_start_rep"))
        self.rep_start_btn.setIcon(get_icon("play", th["accent_text"], 16))
        self.rep_start_btn.setProperty("class", "primary")
        self.rep_start_btn.clicked.connect(self._start_repair)
        btn_row.addStretch()
        btn_row.addWidget(self.rep_start_btn)
        layout.addLayout(btn_row)
        layout.addStretch()

        return widget

    # 7. 画质高清增强 / 本地免费超分 Tab
    def _create_enhance_tab(self, preset_file):
        th = get_current_theme()
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setSpacing(12)

        r1 = QHBoxLayout()
        r1.addWidget(QLabel(t("ff_low_video")))
        self.enh_in_edit = QLineEdit(preset_file)
        btn_in = QPushButton(t("ff_browse"))
        btn_in.setIcon(get_icon("folder", th["text_muted"], 16))
        btn_in.clicked.connect(lambda: (self._choose_file(self.enh_in_edit), self._auto_fill_out(self.enh_in_edit.text(), self.enh_out_edit, "_HD.mp4")))
        r1.addWidget(self.enh_in_edit)
        r1.addWidget(btn_in)
        layout.addLayout(r1)

        r2 = QHBoxLayout()
        r2.addWidget(QLabel(t("ff_out_path")))
        self.enh_out_edit = QLineEdit()
        if preset_file:
            self._auto_fill_out(preset_file, self.enh_out_edit, "_HD.mp4")
        btn_out = QPushButton(t("ff_save_as"))
        btn_out.setIcon(get_icon("folder", th["text_muted"], 16))
        btn_out.clicked.connect(lambda: self._save_file(self.enh_out_edit))
        r2.addWidget(self.enh_out_edit)
        r2.addWidget(btn_out)
        layout.addLayout(r2)

        r3 = QHBoxLayout()
        r3.addWidget(QLabel(t("ff_enh_mode")))
        self.enh_mode_combo = QComboBox()
        self.enh_mode_combo.addItem(t("ff_enh_fast"), "fast")
        self.enh_mode_combo.addItem(t("ff_enh_ai"), "ai")
        r3.addWidget(self.enh_mode_combo, 1)

        r3.addWidget(QLabel(t("ff_enh_scale")))
        self.enh_scale_combo = QComboBox()
        self.enh_scale_combo.addItem(t("st_scale_2x"), 2)
        self.enh_scale_combo.addItem(t("st_scale_4x"), 4)
        r3.addWidget(self.enh_scale_combo)
        layout.addLayout(r3)

        r4 = QHBoxLayout()
        r4.addWidget(QLabel(t("ff_ai_model")))
        self.enh_model_combo = QComboBox()
        self.enh_model_combo.addItem(t("ff_model_lite"), "realesr-animevideov3")
        self.enh_model_combo.addItem(t("ff_model_fine"), "realesrgan-x4plus")
        r4.addWidget(self.enh_model_combo, 1)

        self.ai_status_label = QLabel()
        self.btn_dl_ai = QPushButton(t("ff_dl_ai"))
        self.btn_dl_ai.setIcon(get_icon("download", th["accent"], 16))
        self.btn_dl_ai.clicked.connect(self._download_ai_engine)
        r4.addWidget(self.ai_status_label)
        r4.addWidget(self.btn_dl_ai)
        layout.addLayout(r4)

        tip = QLabel(t("ff_enh_note"))
        tip.setWordWrap(True)
        tip.setStyleSheet(f"color: {th['text_muted']}; font-size: 11px;")
        layout.addWidget(tip)

        btn_row = QHBoxLayout()
        self.enh_start_btn = QPushButton(t("ff_start_enh"))
        self.enh_start_btn.setIcon(get_icon("play", th["accent_text"], 16))
        self.enh_start_btn.setProperty("class", "primary")
        self.enh_start_btn.clicked.connect(self._start_enhance)
        btn_row.addStretch()
        btn_row.addWidget(self.enh_start_btn)
        layout.addLayout(btn_row)
        layout.addStretch()

        self._refresh_ai_status()
        return widget

    def _refresh_ai_status(self):
        is_light = bool(get_current_theme().get("is_light"))
        exe = find_realesrgan_path()
        if exe:
            self.ai_status_label.setText(t("ff_ai_ok"))
            self.ai_status_label.setStyleSheet(f"color: {'#16a34a' if is_light else '#4ade80'}; font-size: 11.5px;")
            self.btn_dl_ai.setVisible(False)
        else:
            self.ai_status_label.setText(t("ff_ai_none"))
            self.ai_status_label.setStyleSheet(f"color: {'#d97706' if is_light else '#fbbf24'}; font-size: 11.5px;")
            self.btn_dl_ai.setVisible(True)

    def _download_ai_engine(self):
        self.btn_dl_ai.setEnabled(False)
        self.prog_bar.setValue(0)
        self.log_text.append(t("ff_ai_dl_start"))

        def on_prog(pct, msg):
            self.bridge.progress_sig.emit(pct, msg, "")

        def on_done(ok, msg):
            self.bridge.ai_done_sig.emit(ok, msg)

        download_realesrgan_engine(on_progress=on_prog, on_finished=on_done)

    def _on_ai_dl_done(self, ok, msg):
        self.bridge.log_sig.emit(t("ff_ai_dl_ok", msg=msg) if ok else t("ff_ai_dl_fail", msg=msg))
        self._refresh_ai_status()
        self.btn_dl_ai.setEnabled(True)
        if ok:
            self.bridge.progress_sig.emit(100.0, t("ff_ai_ready_msg"), "")

    def _start_enhance(self):
        inp = self.enh_in_edit.text().strip()
        out = self.enh_out_edit.text().strip()
        if not inp or not os.path.exists(inp):
            QMessageBox.warning(self, t("notice"), t("ff_warn_enh"))
            return
        if not out:
            QMessageBox.warning(self, t("notice"), t("ff_warn_out"))
            return

        mode = self.enh_mode_combo.currentData() or "fast"
        scale = int(self.enh_scale_combo.currentData() or 2)
        model = self.enh_model_combo.currentData() or "realesr-animevideov3"

        if mode == "ai" and not find_realesrgan_path():
            QMessageBox.information(self, t("notice"), t("ff_warn_no_ai"))
            return

        self._before_task(out)
        if mode == "ai":
            self.current_task = enhance_video_ai(
                inp, out, scale=scale, model=model,
                on_progress=lambda p, s, st: self.bridge.progress_sig.emit(p, s, st),
                on_log=lambda l: self.bridge.log_sig.emit(l),
                on_finished=lambda ok, m: self.bridge.finished_sig.emit(ok, m)
            )
        else:
            self.current_task = enhance_video_fast(
                inp, out, scale=scale, denoise=True, sharpen=True,
                on_progress=lambda p, s, st: self.bridge.progress_sig.emit(p, s, st),
                on_log=lambda l: self.bridge.log_sig.emit(l),
                on_finished=lambda ok, m: self.bridge.finished_sig.emit(ok, m)
            )

    # 6. 媒体探查 Tab
    def _create_probe_tab(self, preset_file):
        th = get_current_theme()
        widget = QWidget()
        layout = QVBoxLayout(widget)

        r1 = QHBoxLayout()
        r1.addWidget(QLabel(t("ff_probe_file")))
        self.probe_in_edit = QLineEdit(preset_file)
        btn_in = QPushButton(t("ff_browse"))
        btn_in.setIcon(get_icon("folder", th["text_muted"], 16))
        btn_in.clicked.connect(lambda: self._choose_file(self.probe_in_edit))
        btn_probe = QPushButton(t("ff_probe_btn"))
        btn_probe.setIcon(get_icon("search", th["text_muted"], 16))
        btn_probe.clicked.connect(self._probe_file)
        r1.addWidget(self.probe_in_edit)
        r1.addWidget(btn_in)
        r1.addWidget(btn_probe)
        layout.addLayout(r1)

        self.probe_info_text = QTextEdit()
        self.probe_info_text.setReadOnly(True)
        self.probe_info_text.setFont(get_standard_font(9))
        self.probe_info_text.setStyleSheet(f"background-color: {th['bg_input']}; color: {th['text_main']}; border: 1px solid {th['border']};")
        layout.addWidget(self.probe_info_text)

        if preset_file:
            self._probe_file()

        return widget

    def _auto_fill_out(self, in_file, out_edit, suffix_or_ext):
        if not in_file:
            return
        base, ext = os.path.splitext(in_file)
        if suffix_or_ext.startswith("."):
            out_file = f"{base}_converted{suffix_or_ext}"
        else:
            out_file = f"{base}{suffix_or_ext}"
        out_edit.setText(out_file)

    def _choose_file(self, edit):
        f, _ = QFileDialog.getOpenFileName(self, t("ff_sel_file"), config.get("save_dir"), t("ff_all_media"))
        if f:
            edit.setText(f)

    def _save_file(self, edit):
        f, _ = QFileDialog.getSaveFileName(self, t("ff_save_file"), edit.text() or config.get("save_dir"))
        if f:
            edit.setText(f)

    def _before_task(self, output_file):
        self.last_output_file = output_file
        self.prog_bar.setValue(0)
        self.spd_label.setText(t("ff_preparing"))
        self.log_text.clear()
        self.open_dir_btn.setEnabled(False)
        self.cancel_btn.setEnabled(True)

    def _on_progress(self, pct, spd, time_str):
        self.prog_bar.setValue(int(pct))
        if spd:
            self.spd_label.setText(f"{spd} ({int(pct)}%)")

    def _on_log(self, line):
        self.log_text.append(line)

    def _on_finished(self, success, msg):
        self.cancel_btn.setEnabled(False)
        if success:
            self.prog_bar.setValue(100)
            self.spd_label.setText(t("ff_done_title"))
            self.open_dir_btn.setEnabled(True)
            QMessageBox.information(self, t("ff_done_title"), t("ff_done_msg", out=self.last_output_file))
        else:
            self.spd_label.setText(t("ff_err_title"))
            QMessageBox.critical(self, t("ff_fail_title"), t("ff_fail_msg", msg=msg))

    def _cancel_task(self):
        if self.current_task:
            self.current_task.cancel()
            self.cancel_btn.setEnabled(False)
            self.spd_label.setText(t("ff_stopped"))

    def _open_output_dir(self):
        if self.last_output_file and os.path.exists(os.path.dirname(self.last_output_file)):
            os.startfile(os.path.dirname(self.last_output_file))

    def _start_convert(self):
        inp = self.conv_in_edit.text().strip()
        out = self.conv_out_edit.text().strip()
        if not inp or not os.path.exists(inp):
            QMessageBox.warning(self, t("notice"), t("ff_warn_in"))
            return
        if not out:
            QMessageBox.warning(self, t("notice"), t("ff_warn_out"))
            return

        vcodec_map = {0: "copy", 1: "libx264", 2: "libx265"}
        vcodec = vcodec_map.get(self.conv_vcodec_combo.currentIndex(), "copy")
        acodec_map = {0: "copy", 1: "aac", 2: "libmp3lame"}
        acodec = acodec_map.get(self.conv_acodec_combo.currentIndex(), "copy")

        self._before_task(out)
        self.current_task = transcode(
            inp, out, vcodec=vcodec, acodec=acodec, crf=self.conv_crf_spin.value(),
            on_progress=lambda p, s, st: self.bridge.progress_sig.emit(p, s, st),
            on_log=lambda l: self.bridge.log_sig.emit(l),
            on_finished=lambda s, m: self.bridge.finished_sig.emit(s, m)
        )

    def _start_mux(self):
        v = self.mux_v_edit.text().strip()
        a = self.mux_a_edit.text().strip()
        out = self.mux_out_edit.text().strip()
        if not v or not os.path.exists(v):
            QMessageBox.warning(self, t("notice"), t("ff_warn_v"))
            return
        if not a or not os.path.exists(a):
            QMessageBox.warning(self, t("notice"), t("ff_warn_a"))
            return
        if not out:
            QMessageBox.warning(self, t("notice"), t("ff_warn_out"))
            return

        self._before_task(out)
        self.current_task = mux_video_audio(
            v, a, out,
            on_progress=lambda p, s, st: self.bridge.progress_sig.emit(p, s, st),
            on_log=lambda l: self.bridge.log_sig.emit(l),
            on_finished=lambda s, m: self.bridge.finished_sig.emit(s, m)
        )

    def _start_extract(self):
        inp = self.ext_in_edit.text().strip()
        out = self.ext_out_edit.text().strip()
        if not inp or not os.path.exists(inp):
            QMessageBox.warning(self, t("notice"), t("ff_warn_vid"))
            return
        if not out:
            QMessageBox.warning(self, t("notice"), t("ff_warn_aud_out"))
            return

        fmt_map = {0: "mp3", 1: "m4a", 2: "wav", 3: "flac", 4: "copy"}
        fmt_name = fmt_map.get(self.ext_fmt_combo.currentIndex(), "mp3")
        br = self.ext_br_combo.currentText().split()[0]

        self._before_task(out)
        self.current_task = extract_audio(
            inp, out, format_name=fmt_name, bitrate=br,
            on_progress=lambda p, s, st: self.bridge.progress_sig.emit(p, s, st),
            on_log=lambda l: self.bridge.log_sig.emit(l),
            on_finished=lambda s, m: self.bridge.finished_sig.emit(s, m)
        )

    def _start_trim(self):
        inp = self.trim_in_edit.text().strip()
        out = self.trim_out_edit.text().strip()
        s = self.trim_start_edit.text().strip()
        e = self.trim_end_edit.text().strip()
        if not inp or not os.path.exists(inp):
            QMessageBox.warning(self, t("notice"), t("ff_warn_vid"))
            return
        if not out:
            QMessageBox.warning(self, t("notice"), t("ff_warn_out"))
            return

        self._before_task(out)
        self.current_task = trim_media(
            inp, out, s, e, is_duration=False, copy_codec=True,
            on_progress=lambda p, sp, st: self.bridge.progress_sig.emit(p, sp, st),
            on_log=lambda l: self.bridge.log_sig.emit(l),
            on_finished=lambda ok, m: self.bridge.finished_sig.emit(ok, m)
        )

    def _start_repair(self):
        inp = self.rep_in_edit.text().strip()
        out = self.rep_out_edit.text().strip()
        if not inp or not os.path.exists(inp):
            QMessageBox.warning(self, t("notice"), t("ff_warn_rep"))
            return
        if not out:
            QMessageBox.warning(self, t("notice"), t("ff_warn_rep_out"))
            return

        self._before_task(out)
        self.current_task = repair_media(
            inp, out,
            on_progress=lambda p, s, st: self.bridge.progress_sig.emit(p, s, st),
            on_log=lambda l: self.bridge.log_sig.emit(l),
            on_finished=lambda ok, m: self.bridge.finished_sig.emit(ok, m)
        )

    def _create_danmaku_tab(self, preset_file):
        th = get_current_theme()
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setSpacing(10)

        hint = QLabel("支持自动爬取 B站 (BV/av/ep/ss/CID)、AcFun、DPlayer JSON 或本地 XML/ASS 弹幕，并可一键硬压烧录 MP4 或无损封装 MKV。")
        hint.setWordWrap(True)
        hint.setStyleSheet(f"color: {th['text_muted']}; font-size: 11.5px;")
        layout.addWidget(hint)

        r1 = QHBoxLayout()
        r1.addWidget(QLabel("弹幕来源 (网址/BV/文件):"))
        self.dm_src_edit = QLineEdit(getattr(self, "_preset_dm_source", "") or "")
        self.dm_src_edit.setPlaceholderText("粘贴视频网页链接 / BV号 / CID，或右侧选择本地 .xml / .json / .ass")
        btn_src = QPushButton(t("ff_browse"))
        btn_src.clicked.connect(lambda: self._choose_danmaku_file(self.dm_src_edit))
        self.dm_crawl_btn = QPushButton("仅爬取 ASS+XML")
        self.dm_crawl_btn.clicked.connect(self._start_danmaku_crawl_only)
        r1.addWidget(self.dm_src_edit, 1)
        r1.addWidget(btn_src)
        r1.addWidget(self.dm_crawl_btn)
        layout.addLayout(r1)

        r2 = QHBoxLayout()
        r2.addWidget(QLabel("目标视频文件 (可选):"))
        self.dm_vid_edit = QLineEdit(preset_file or "")
        self.dm_vid_edit.textChanged.connect(self._sync_danmaku_out_path)
        btn_vid = QPushButton(t("ff_browse"))
        btn_vid.clicked.connect(lambda: self._choose_file(self.dm_vid_edit))
        r2.addWidget(self.dm_vid_edit, 1)
        r2.addWidget(btn_vid)
        layout.addLayout(r2)

        r3 = QHBoxLayout()
        r3.addWidget(QLabel("输出文件路径:"))
        self.dm_out_edit = QLineEdit()
        btn_out = QPushButton(t("ff_save_as"))
        btn_out.clicked.connect(self._choose_danmaku_out)
        r3.addWidget(self.dm_out_edit, 1)
        r3.addWidget(btn_out)
        layout.addLayout(r3)

        r4 = QHBoxLayout()
        r4.addWidget(QLabel("合并方式:"))
        self.dm_mode_combo = QComboBox()
        self.dm_mode_combo.addItem("硬压烧录到 MP4 (全播放器/手机直接显示弹幕)", "burn")
        self.dm_mode_combo.addItem("无损软封装 MKV (极速无需重编码，支持开关弹幕轨)", "soft")
        self.dm_mode_combo.addItem("无损软封装 MP4 (mov_text 字幕轨，无需重编码)", "soft_mp4")
        self.dm_mode_combo.currentIndexChanged.connect(self._sync_danmaku_out_path)
        r4.addWidget(self.dm_mode_combo, 1)
        r4.addWidget(QLabel("字号:"))
        self.dm_font_spin = QSpinBox()
        self.dm_font_spin.setRange(22, 72)
        self.dm_font_spin.setValue(44)
        r4.addWidget(self.dm_font_spin)
        layout.addLayout(r4)

        self._sync_danmaku_out_path()

        btn_row = QHBoxLayout()
        self.dm_merge_btn = QPushButton("一键爬取弹幕并合并到视频")
        self.dm_merge_btn.setIcon(get_icon("play", th["accent_text"], 16))
        self.dm_merge_btn.setProperty("class", "primary")
        self.dm_merge_btn.clicked.connect(self._start_danmaku_merge)
        btn_row.addStretch()
        btn_row.addWidget(self.dm_merge_btn)
        layout.addLayout(btn_row)
        layout.addStretch()
        return widget

    def _choose_danmaku_file(self, edit):
        f, _ = QFileDialog.getOpenFileName(self, "选择本地弹幕文件", config.get("save_dir"), "弹幕文件 (*.xml *.ass *.json);;所有文件 (*.*)")
        if f:
            edit.setText(f)

    def _choose_danmaku_out(self):
        mode = self.dm_mode_combo.currentData() or "burn"
        flt = "Matroska (*.mkv)" if mode == "soft" else "MP4 (*.mp4)"
        f, _ = QFileDialog.getSaveFileName(self, "保存合并后的视频", self.dm_out_edit.text().strip() or config.get("save_dir"), flt)
        if f:
            self.dm_out_edit.setText(f)

    def _sync_danmaku_out_path(self):
        vid = self.dm_vid_edit.text().strip() if hasattr(self, "dm_vid_edit") else ""
        if not vid:
            return
        base, _ = os.path.splitext(vid)
        mode = self.dm_mode_combo.currentData() or "burn"
        if mode == "soft":
            self.dm_out_edit.setText(f"{base}_danmaku.mkv")
        elif mode == "soft_mp4":
            self.dm_out_edit.setText(f"{base}_danmaku_soft.mp4")
        else:
            self.dm_out_edit.setText(f"{base}_danmaku.mp4")

    def _start_danmaku_crawl_only(self):
        src = self.dm_src_edit.text().strip()
        if not src:
            QMessageBox.warning(self, t("notice"), "请先填写视频网址、BV号或本地 XML/JSON 路径")
            return
        self._before_task(config.get("save_dir"))
        self.bridge.progress_sig.emit(15.0, "爬取中", "")

        vid_path_snap = self.dm_vid_edit.text().strip()
        font_sz_snap = self.dm_font_spin.value()
        def _work():
            try:
                from catcatch_app.core.danmaku_engine import crawl_danmaku_auto, save_danmaku_xml, convert_danmaku_to_ass
                items, meta = crawl_danmaku_auto(src)
                if not items:
                    raise ValueError("未获取到任何弹幕数据")
                safe_t = "".join(c if c not in '\\/*?:"<>|' else "_" for c in (meta.get("title") or "danmaku")).strip() or "danmaku"
                out_dir = os.path.dirname(vid_path_snap) if os.path.isfile(vid_path_snap) else config.get("save_dir")
                os.makedirs(out_dir, exist_ok=True)
                xml_p = save_danmaku_xml(items, os.path.join(out_dir, f"{safe_t}.xml"))
                ass_p = convert_danmaku_to_ass(items, os.path.join(out_dir, f"{safe_t}.ass"), font_size=font_sz_snap)
                self.last_output_file = ass_p
                self.bridge.log_sig.emit(f"[弹幕爬取] 成功获取 {len(items)} 条弹幕")
                self.bridge.log_sig.emit(f"[XML] {xml_p}")
                self.bridge.log_sig.emit(f"[ASS] {ass_p}")
                self.bridge.progress_sig.emit(100.0, "完成", "")
                self.bridge.finished_sig.emit(True, f"成功爬取 {len(items)} 条弹幕并导出 ASS/XML！")
            except Exception as ex:
                self.bridge.finished_sig.emit(False, str(ex))

        import threading
        threading.Thread(target=_work, daemon=True).start()

    def _start_danmaku_merge(self):
        src = self.dm_src_edit.text().strip()
        vid = self.dm_vid_edit.text().strip()
        out = self.dm_out_edit.text().strip()
        if not src:
            QMessageBox.warning(self, t("notice"), "请提供弹幕来源（视频链接 / BV号 / XML / ASS 文件）")
            return
        if not vid or not os.path.isfile(vid):
            QMessageBox.warning(self, t("notice"), t("ff_warn_vid"))
            return
        mode = self.dm_mode_combo.currentData() or "burn"
        font_sz = self.dm_font_spin.value()
        self._before_task(out or vid)
        self.bridge.progress_sig.emit(10.0, "准备弹幕", "")

        def _work():
            try:
                from catcatch_app.core.danmaku_engine import (
                    crawl_danmaku_auto, save_danmaku_xml, convert_danmaku_to_ass,
                    merge_danmaku_with_video, _probe_video_resolution, _resolve_ffmpeg
                )
                if os.path.isfile(src) and os.path.splitext(src)[1].lower() == ".ass":
                    dm_file = src
                    self.bridge.log_sig.emit(f"[弹幕] 直接使用本地 ASS 弹幕: {dm_file}")
                else:
                    self.bridge.log_sig.emit(f"[弹幕] 正在抓取来源: {src}")
                    items, meta = crawl_danmaku_auto(src)
                    if not items:
                        raise ValueError("未获取到任何弹幕数据")
                    base_no_ext = os.path.splitext(vid)[0]
                    save_danmaku_xml(items, f"{base_no_ext}.xml")
                    try:
                        w, h = _probe_video_resolution(vid, _resolve_ffmpeg(config.get("ffmpeg_path") or None))
                    except Exception:
                        w, h = 1920, 1080
                    dm_file = convert_danmaku_to_ass(items, f"{base_no_ext}.ass", width=w, height=h, font_size=font_sz)
                    self.bridge.log_sig.emit(f"[弹幕] 已抓取 {len(items)} 条弹幕 -> {dm_file}")

                self.bridge.progress_sig.emit(45.0, "合并渲染中", "")
                res_path = merge_danmaku_with_video(
                    vid, dm_file, output_path=out or None, mode=mode,
                    ffmpeg_path=config.get("ffmpeg_path") or None,
                    font_size=font_sz,
                    progress_cb=lambda msg: self.bridge.log_sig.emit(msg),
                )
                self.last_output_file = res_path
                self.bridge.progress_sig.emit(100.0, "完成", "")
                self.bridge.finished_sig.emit(True, f"弹幕已成功合并到视频:\n{res_path}")
            except Exception as ex:
                self.bridge.finished_sig.emit(False, str(ex))

        import threading
        threading.Thread(target=_work, daemon=True).start()

    def _probe_file(self):
        inp = self.probe_in_edit.text().strip()
        if not inp or not os.path.exists(inp):
            return
        info = probe_media_info(inp)
        res = t("ff_probe_hdr")
        res += f"{info.get('duration_str')} " + t("ff_probe_dur", s=info.get("duration"))
        res += t("ff_probe_res", r=info.get("resolution"))
        res += t("ff_probe_vc", v=info.get("vcodec"))
        res += t("ff_probe_ac", a=info.get("acodec"))
        res += t("ff_probe_fps", f=info.get("fps"))
        res += t("ff_probe_br", b=info.get("bitrate")) + "\n"
        res += t("ff_probe_raw")
        res += info.get("raw", "")
        self.probe_info_text.setText(res)
