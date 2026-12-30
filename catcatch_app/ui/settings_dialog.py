"""
CatCatch Downloader - Settings Dialog (系统与多代理池配置中心)
包含：路径设置、并发引擎、无代理/系统代理/多节点手动代理配置管理与测速
"""
import os
import time
import socket
import urllib.request
import urllib.parse
import subprocess
import webbrowser
import requests
from PyQt5.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QComboBox, QFileDialog, QSpinBox, QCheckBox,
    QGroupBox, QMessageBox, QRadioButton, QButtonGroup,
    QTableWidget, QTableWidgetItem, QHeaderView, QWidget, QInputDialog,
    QSlider, QTabWidget
)
from PyQt5.QtCore import Qt, QThread, pyqtSignal

from catcatch_app.core.config import (
    config, ROOT_DIR, detect_system_proxy, normalize_proxy_url,
    get_nm3u8dl_status, NM3U8DL_RE_DOWNLOAD_URL, get_temp_segments_dir,
    detect_local_active_proxies
)
from catcatch_app.core.browser_helper import (
    get_extension_dir, set_custom_extension_dir, is_valid_extension_dir
)
from catcatch_app.core.ffmpeg_engine import is_ffmpeg_available, get_ffmpeg_path
from catcatch_app.ui.icons import get_icon, get_app_icon
from catcatch_app.ui.styles import THEMES, get_current_theme, get_standard_font
from catcatch_app.ui.cache_clean_dialog import CacheCleanDialog
from catcatch_app.ui.extension_tutorial_dialog import ExtensionTutorialDialog
from catcatch_app.core.i18n import t, SUPPORTED_LANGUAGES, get_current_language, set_current_language


class AsyncProxyTester(QThread):
    finished = pyqtSignal(bool, str, str)

    def __init__(self, proxy_url):
        super().__init__()
        self.proxy_url = proxy_url

    def run(self):
        proxy_url = normalize_proxy_url(self.proxy_url)
        if not proxy_url:
            self.finished.emit(False, t("st_proxy_test_title"), t("pt_empty"))
            return

        host = proxy_url
        port = ""
        try:
            parsed = urllib.parse.urlsplit(proxy_url)
            host = parsed.hostname or "127.0.0.1"
            default_port = 1080 if "socks" in (parsed.scheme or "") else 80
            port = parsed.port or default_port

            sock = socket.create_connection((host, port), timeout=2.0)
            sock.close()
        except Exception as sock_err:
            msg = t("pt_conn_fail_msg", host=host, port=port, err=sock_err)
            self.finished.emit(False, t("pt_conn_fail_title"), msg)
            return

        t0 = time.time()
        sess = requests.Session()
        sess.proxies = {"http": proxy_url, "https": proxy_url}
        try:
            last_err = ""
            for target in ["http://cp.cloudflare.com/generate_204", "http://www.google.com/generate_204"]:
                try:
                    resp = sess.get(target, timeout=3.5)
                    if resp.status_code in [200, 204]:
                        cost = int((time.time() - t0) * 1000)
                        msg = t("pt_ok_intl", url=proxy_url, cost=cost)
                        self.finished.emit(True, t("pt_ok_title"), msg)
                        return
                except Exception as e:
                    last_err = str(e)

            t1 = time.time()
            for target in ["http://www.baidu.com", "http://connect.rom.miui.com/generate_204"]:
                try:
                    resp = sess.get(target, timeout=3.5)
                    if resp.status_code in [200, 204]:
                        cost = int((time.time() - t1) * 1000)
                        msg = t("pt_ok_domestic", url=proxy_url, cost=cost)
                        self.finished.emit(True, t("pt_ok_title"), msg)
                        return
                except Exception as e:
                    last_err = str(e)

            fail_msg = t("pt_ext_fail_msg", url=proxy_url, err=last_err)
            self.finished.emit(False, t("pt_ext_fail_title"), fail_msg)
        finally:
            try:
                sess.close()
            except Exception:
                pass


class SettingsDialog(QDialog):
    def __init__(self, parent=None, initial_tab=0):
        super().__init__(parent)
        self.setWindowTitle(t("settings_window_title"))
        self.setWindowIcon(get_app_icon())
        self.resize(780, 560)
        self.setMinimumWidth(740)
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowContextHelpButtonHint)

        self._init_ui(initial_tab)
        self._load_values()

    def _init_ui(self, initial_tab=0):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(14, 14, 14, 14)
        main_layout.setSpacing(12)

        self.tab_widget = QTabWidget()
        self.tab_widget.setIconSize(self.tab_widget.iconSize())

        # ==================== Tab 0: 核心与路径 ====================
        tab_core = QWidget()
        core_layout = QVBoxLayout(tab_core)
        core_layout.setContentsMargins(12, 12, 12, 12)
        core_layout.setSpacing(12)

        path_group = QGroupBox(t("st_group_paths"))
        path_layout = QVBoxLayout(path_group)
        path_layout.setSpacing(10)

        # 保存目录
        r1 = QHBoxLayout()
        r1.addWidget(QLabel(t("st_save_dir")))
        self.save_edit = QLineEdit()
        btn_save = QPushButton(t("browse"))
        btn_save.setIcon(get_icon("folder", "#a1a1aa", 16))
        btn_save.clicked.connect(self._browse_save_dir)
        r1.addWidget(self.save_edit)
        r1.addWidget(btn_save)
        path_layout.addLayout(r1)

        # 临时分片目录
        r1_sub = QHBoxLayout()
        r1_sub.addWidget(QLabel(t("st_temp_dir")))
        self.temp_edit = QLineEdit()
        btn_temp = QPushButton(t("browse"))
        btn_temp.setIcon(get_icon("folder", "#a1a1aa", 16))
        btn_temp.clicked.connect(self._browse_temp_dir)
        btn_open_temp = QPushButton(t("st_btn_organize_frags"))
        btn_open_temp.setIcon(get_icon("stream", "#a1a1aa", 16))
        btn_open_temp.clicked.connect(self._open_fragments_mgr)
        r1_sub.addWidget(self.temp_edit)
        r1_sub.addWidget(btn_temp)
        r1_sub.addWidget(btn_open_temp)
        path_layout.addLayout(r1_sub)

        # FFmpeg
        r2 = QHBoxLayout()
        r2.addWidget(QLabel(t("st_ffmpeg_path")))
        self.ff_edit = QLineEdit()
        btn_ff = QPushButton(t("browse"))
        btn_ff.setIcon(get_icon("toolbox", "#a1a1aa", 16))
        btn_ff.clicked.connect(self._browse_ffmpeg)
        btn_test_ff = QPushButton(t("st_btn_validate"))
        btn_test_ff.setIcon(get_icon("check", "#a1a1aa", 16))
        btn_test_ff.clicked.connect(self._test_ffmpeg)
        r2.addWidget(self.ff_edit)
        r2.addWidget(btn_ff)
        r2.addWidget(btn_test_ff)
        path_layout.addLayout(r2)

        # M3U8 CLI 引擎选择与路径
        r3 = QHBoxLayout()
        r3.addWidget(QLabel(t("st_engine_select")))
        self.engine_combo = QComboBox()
        self.engine_combo.addItems([
            t("st_engine_re"),
            t("st_engine_v3"),
            t("st_engine_native")
        ])
        r3.addWidget(self.engine_combo, 1)

        btn_rescan_tools = QPushButton(t("st_rescan_tools"))
        btn_rescan_tools.setIcon(get_icon("refresh", "#a1a1aa", 16))
        btn_rescan_tools.clicked.connect(self._rescan_tools)
        r3.addWidget(btn_rescan_tools)
        path_layout.addLayout(r3)

        # N_m3u8DL-RE 路径与官方获取
        r4 = QHBoxLayout()
        r4.addWidget(QLabel(t("st_re_path")))
        self.re_edit = QLineEdit()
        self.re_edit.setPlaceholderText(t("st_re_placeholder"))
        btn_re = QPushButton(t("browse"))
        btn_re.setIcon(get_icon("folder", "#a1a1aa", 16))
        btn_re.clicked.connect(self._browse_re)
        btn_dl_re = QPushButton(t("st_get_re"))
        btn_dl_re.setIcon(get_icon("download", get_current_theme()["accent_text"], 16))
        btn_dl_re.setProperty("class", "primary")
        btn_dl_re.clicked.connect(self._download_nm3u8dl)
        r4.addWidget(self.re_edit, 1)
        r4.addWidget(btn_re)
        r4.addWidget(btn_dl_re)
        path_layout.addLayout(r4)

        core_layout.addWidget(path_group)

        # 媒体格式与自动转码 (FFmpeg)
        media_group = QGroupBox(t("st_group_media"))
        media_layout = QVBoxLayout(media_group)
        self.auto_convert_mp4_cb = QCheckBox(t("st_auto_mp4"))
        self.attach_metadata_cb = QCheckBox(t("st_attach_meta"))
        media_layout.addWidget(self.auto_convert_mp4_cb)
        media_layout.addWidget(self.attach_metadata_cb)

        self.auto_enhance_cb = QCheckBox(t("st_auto_enhance"))
        media_layout.addWidget(self.auto_enhance_cb)

        enh_row = QHBoxLayout()
        enh_row.addWidget(QLabel(t("st_enhance_mode")))
        self.enhance_mode_combo = QComboBox()
        self.enhance_mode_combo.setMinimumContentsLength(32)
        self.enhance_mode_combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.enhance_mode_combo.addItem(t("st_enhance_fast"), "fast")
        self.enhance_mode_combo.addItem(t("st_enhance_ai"), "ai")
        enh_row.addWidget(self.enhance_mode_combo, 1)

        enh_row.addWidget(QLabel(t("st_enhance_scale")))
        self.enhance_scale_combo = QComboBox()
        self.enhance_scale_combo.addItem(t("st_scale_2x"), 2)
        self.enhance_scale_combo.addItem(t("st_scale_4x"), 4)
        enh_row.addWidget(self.enhance_scale_combo)
        media_layout.addLayout(enh_row)
        self.auto_enhance_cb.toggled.connect(lambda c: (self.enhance_mode_combo.setEnabled(c), self.enhance_scale_combo.setEnabled(c)))
        core_layout.addWidget(media_group)

        core_layout.addStretch()

        # ==================== Tab 1: 网络与多节点代理 ====================
        tab_proxy = QWidget()
        proxy_layout = QVBoxLayout(tab_proxy)
        proxy_layout.setContentsMargins(12, 12, 12, 12)
        proxy_layout.setSpacing(10)

        proxy_group = QGroupBox(t("st_group_proxy"))
        pg_layout = QVBoxLayout(proxy_group)
        pg_layout.setSpacing(10)

        # 代理模式单选
        mode_row = QHBoxLayout()
        self.btn_group = QButtonGroup(self)
        self.radio_none = QRadioButton(t("st_proxy_direct"))
        self.radio_system = QRadioButton(t("st_proxy_system"))
        self.radio_manual = QRadioButton(t("st_proxy_manual"))

        self.btn_group.addButton(self.radio_none, 0)
        self.btn_group.addButton(self.radio_system, 1)
        self.btn_group.addButton(self.radio_manual, 2)

        mode_row.addWidget(self.radio_none)
        mode_row.addWidget(self.radio_system)
        mode_row.addWidget(self.radio_manual)
        mode_row.addStretch()
        pg_layout.addLayout(mode_row)

        # 系统代理实时探测提示
        self.lbl_system_proxy_info = QLabel()
        self.lbl_system_proxy_info.setStyleSheet("color: #71717a; font-size: 11px;")
        pg_layout.addWidget(self.lbl_system_proxy_info)

        # 手动代理表格与控制区
        self.manual_widget = QWidget()
        manual_layout = QVBoxLayout(self.manual_widget)
        manual_layout.setContentsMargins(0, 4, 0, 0)
        manual_layout.setSpacing(8)

        sel_row = QHBoxLayout()
        sel_row.addWidget(QLabel(t("st_active_proxy")))
        self.active_proxy_combo = QComboBox()
        self.active_proxy_combo.currentIndexChanged.connect(self._on_active_proxy_changed)
        sel_row.addWidget(self.active_proxy_combo, 1)
        btn_test_active = QPushButton(t("st_test_proxy"))
        btn_test_active.setIcon(get_icon("check", "#a1a1aa", 16))
        btn_test_active.clicked.connect(self._test_active_proxy)
        sel_row.addWidget(btn_test_active)
        manual_layout.addLayout(sel_row)

        # 代理节点列表
        self.proxy_table = QTableWidget()
        self.proxy_table.setColumnCount(3)
        self.proxy_table.setHorizontalHeaderLabels([t("st_col_node_name"), t("st_col_node_url"), t("st_col_action")])
        self.proxy_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Interactive)
        self.proxy_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.proxy_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Fixed)
        self.proxy_table.setColumnWidth(0, 180)
        self.proxy_table.setColumnWidth(2, 90)
        self.proxy_table.verticalHeader().setVisible(False)
        self.proxy_table.verticalHeader().setDefaultSectionSize(38)
        self.proxy_table.setMinimumHeight(150)
        manual_layout.addWidget(self.proxy_table)

        btn_proxy_row = QHBoxLayout()
        self.btn_add_proxy = QPushButton(t("st_add_proxy"))
        self.btn_add_proxy.setIcon(get_icon("add", "#a1a1aa", 16))
        self.btn_add_proxy.clicked.connect(self._add_proxy)
        self.btn_del_proxy = QPushButton(t("st_del_proxy"))
        self.btn_del_proxy.setIcon(get_icon("delete", "#a1a1aa", 16))
        self.btn_del_proxy.clicked.connect(self._del_proxy)
        self.btn_scan_proxy = QPushButton(t("st_scan_proxy"))
        self.btn_scan_proxy.setIcon(get_icon("refresh", "#a1a1aa", 16))
        self.btn_scan_proxy.clicked.connect(self._auto_scan_active_proxies)
        btn_proxy_row.addWidget(self.btn_add_proxy)
        btn_proxy_row.addWidget(self.btn_del_proxy)
        btn_proxy_row.addWidget(self.btn_scan_proxy)
        btn_proxy_row.addStretch()
        manual_layout.addLayout(btn_proxy_row)

        pg_layout.addWidget(self.manual_widget)
        self.radio_none.toggled.connect(self._update_proxy_ui_state)
        self.radio_system.toggled.connect(self._update_proxy_ui_state)
        self.radio_manual.toggled.connect(self._update_proxy_ui_state)

        proxy_layout.addWidget(proxy_group)

        # 浏览器扩展同步提示
        lbl_ext_proxy_sync = QLabel(t("st_ext_proxy_sync_tip"))
        lbl_ext_proxy_sync.setStyleSheet("color: #71717a; font-size: 11px;")
        proxy_layout.addWidget(lbl_ext_proxy_sync)
        proxy_layout.addStretch()

        # ==================== Tab 2: 并发与扩展 ====================
        tab_perf = QWidget()
        perf_layout = QVBoxLayout(tab_perf)
        perf_layout.setContentsMargins(12, 12, 12, 12)
        perf_layout.setSpacing(12)

        perf_group = QGroupBox(t("st_group_perf"))
        p_layout = QVBoxLayout(perf_group)

        p_row = QHBoxLayout()
        p_row.addWidget(QLabel(t("st_max_tasks")))
        self.max_tasks_spin = QSpinBox()
        self.max_tasks_spin.setRange(1, 10)
        p_row.addWidget(self.max_tasks_spin)

        p_row.addWidget(QLabel(t("st_max_threads")))
        self.max_threads_spin = QSpinBox()
        self.max_threads_spin.setRange(1, 64)
        p_row.addWidget(self.max_threads_spin)

        p_row.addWidget(QLabel(t("st_port")))
        self.port_spin = QSpinBox()
        self.port_spin.setRange(1024, 65535)
        p_row.addWidget(self.port_spin)
        p_layout.addLayout(p_row)

        spd_row = QHBoxLayout()
        spd_row.addWidget(QLabel("全局下载限速 (0=不限速):"))
        self.speed_limit_spin = QSpinBox()
        self.speed_limit_spin.setRange(0, 1048576)
        self.speed_limit_spin.setSingleStep(512)
        self.speed_limit_spin.setSuffix(" KB/s")
        self.speed_limit_spin.setToolTip("限制客户端总下载速率，避免占满宽带影响浏览器或其他软件（例如 5120 ≈ 5 MB/s）")
        spd_row.addWidget(self.speed_limit_spin)
        spd_hint = QLabel("提示：建议设为带宽 70%（如 5120 ≈ 5 MB/s），避免影响其他软件")
        spd_hint.setStyleSheet("color: #71717a; font-size: 11px;")
        spd_row.addWidget(spd_hint, 1)
        p_layout.addLayout(spd_row)

        c_row1 = QHBoxLayout()
        self.del_tmp_cb = QCheckBox(t("st_del_tmp"))
        self.auto_start_cb = QCheckBox(t("st_auto_start"))
        c_row1.addWidget(self.del_tmp_cb)
        c_row1.addWidget(self.auto_start_cb)
        c_row1.addStretch()
        p_layout.addLayout(c_row1)

        c_row2 = QHBoxLayout()
        self.notify_cb = QCheckBox(t("st_notify"))
        self.auto_check_update_cb = QCheckBox("每次启动自动检查更新")
        c_row2.addWidget(self.notify_cb)
        c_row2.addWidget(self.auto_check_update_cb)
        c_row2.addStretch()
        p_layout.addLayout(c_row2)

        c_row3 = QHBoxLayout()
        self.auto_token_refresh_cb = QCheckBox("自动令牌刷新 (防限速与Cookie续期，默认开启)")
        self.auto_filter_ads_cb = QCheckBox("自动识别并过滤 M3U8 插播广告片段")
        c_row3.addWidget(self.auto_token_refresh_cb)
        c_row3.addWidget(self.auto_filter_ads_cb)
        c_row3.addStretch()
        p_layout.addLayout(c_row3)

        c_row4 = QHBoxLayout()
        btn_site_prefs = QPushButton("管理网站默认配置与下载偏好...")
        btn_site_prefs.setIcon(get_icon("star", "#f5c518", 15))
        btn_site_prefs.clicked.connect(self._open_site_prefs)
        c_row4.addWidget(btn_site_prefs)
        c_row4.addStretch()
        p_layout.addLayout(c_row4)
        perf_layout.addWidget(perf_group)

        ext_group = QGroupBox(t("st_group_cache"))
        ext_layout = QVBoxLayout(ext_group)

        cache_row = QHBoxLayout()
        cache_row.addWidget(QLabel(t("st_cache_label")))
        btn_clean_cache = QPushButton(t("st_scan_clean"))
        btn_clean_cache.setIcon(get_icon("clean", "#a1a1aa", 16))
        btn_clean_cache.clicked.connect(self._open_clean_dialog)
        cache_row.addWidget(btn_clean_cache)
        cache_row.addStretch()
        ext_layout.addLayout(cache_row)

        ext_row = QHBoxLayout()
        ext_row.addWidget(QLabel(t("st_ext_dir")))
        self.ext_edit = QLineEdit()
        self.ext_edit.setPlaceholderText(t("st_ext_placeholder"))
        btn_browse_ext = QPushButton(t("browse"))
        btn_browse_ext.setIcon(get_icon("folder", "#a1a1aa", 16))
        btn_browse_ext.clicked.connect(self._browse_extension_dir)
        btn_ext = QPushButton(t("st_ext_tutorial"))
        btn_ext.setIcon(get_icon("extension", "#38bdf8", 16))
        btn_ext.clicked.connect(self._open_extension_tutorial)
        ext_row.addWidget(self.ext_edit, 1)
        ext_row.addWidget(btn_browse_ext)
        ext_row.addWidget(btn_ext)
        ext_layout.addLayout(ext_row)

        perf_layout.addWidget(ext_group)
        perf_layout.addStretch()

        # ==================== Tab 3: 外观与壁纸 ====================
        tab_theme = QWidget()
        theme_layout = QVBoxLayout(tab_theme)
        theme_layout.setContentsMargins(12, 12, 12, 12)
        theme_layout.setSpacing(12)

        theme_group = QGroupBox(t("st_group_theme"))
        t_group_layout = QVBoxLayout(theme_group)

        lang_row = QHBoxLayout()
        lang_row.addWidget(QLabel(t("st_lang")))
        self.lang_combo = QComboBox()
        for code, name in SUPPORTED_LANGUAGES:
            self.lang_combo.addItem(name, code)
        lang_row.addWidget(self.lang_combo, 1)
        t_group_layout.addLayout(lang_row)

        t_row = QHBoxLayout()
        t_row.addWidget(QLabel(t("st_theme")))
        self.theme_combo = QComboBox()
        for k, v in THEMES.items():
            self.theme_combo.addItem(t(f"theme_name_{k}", default=v["name"]), k)
        t_row.addWidget(self.theme_combo, 1)
        t_group_layout.addLayout(t_row)

        bg_row = QHBoxLayout()
        bg_row.addWidget(QLabel(t("st_bg_image")))
        self.bg_edit = QLineEdit()
        self.bg_edit.setPlaceholderText(t("st_bg_placeholder"))
        btn_browse_bg = QPushButton(t("st_browse_img"))
        btn_browse_bg.setIcon(get_icon("image", "#a1a1aa", 16))
        btn_browse_bg.clicked.connect(self._browse_bg_image)
        btn_clear_bg = QPushButton(t("st_clear_bg"))
        btn_clear_bg.setIcon(get_icon("clean", "#a1a1aa", 16))
        btn_clear_bg.clicked.connect(self._clear_bg_image)
        bg_row.addWidget(self.bg_edit, 1)
        bg_row.addWidget(btn_browse_bg)
        bg_row.addWidget(btn_clear_bg)
        t_group_layout.addLayout(bg_row)

        op_row = QHBoxLayout()
        op_row.addWidget(QLabel(t("st_bg_opacity")))
        self.opacity_slider = QSlider(Qt.Horizontal)
        self.opacity_slider.setRange(10, 90)
        self.opacity_slider.setValue(45)
        self.lbl_opacity_val = QLabel("45%")
        self.lbl_opacity_val.setFixedWidth(40)
        self.opacity_slider.valueChanged.connect(lambda val: self.lbl_opacity_val.setText(f"{val}%"))
        op_row.addWidget(self.opacity_slider, 1)
        op_row.addWidget(self.lbl_opacity_val)
        t_group_layout.addLayout(op_row)

        lbl_theme_hint = QLabel(t("st_theme_tip"))
        lbl_theme_hint.setStyleSheet("color: #71717a; font-size: 11px;")
        t_group_layout.addWidget(lbl_theme_hint)

        theme_layout.addWidget(theme_group)
        theme_layout.addStretch()

        # 添加到 QTabWidget
        self.tab_widget.addTab(tab_core, get_icon("folder", "#38bdf8", 16), t("tab_core"))
        self.tab_widget.addTab(tab_proxy, get_icon("globe", "#38bdf8", 16), t("tab_proxy"))
        self.tab_widget.addTab(tab_perf, get_icon("settings", "#38bdf8", 16), t("tab_perf"))
        self.tab_widget.addTab(tab_theme, get_icon("palette", "#38bdf8", 16), t("tab_appearance"))

        if 0 <= initial_tab < self.tab_widget.count():
            self.tab_widget.setCurrentIndex(initial_tab)

        main_layout.addWidget(self.tab_widget)

        # 底部操作按钮
        btn_layout = QHBoxLayout()
        btn_layout.addStretch()
        cancel_btn = QPushButton(t("cancel"))
        cancel_btn.clicked.connect(self.reject)
        save_btn = QPushButton(t("save_settings"))
        save_btn.setProperty("class", "primary")
        save_btn.clicked.connect(self._save_settings)

        btn_layout.addWidget(cancel_btn)
        btn_layout.addWidget(save_btn)
        main_layout.addLayout(btn_layout)

    def _load_values(self):
        self.save_edit.setText(config.get("save_dir", ""))
        self.temp_edit.setText(config.get("temp_segments_dir", get_temp_segments_dir()))
        self.ff_edit.setText(get_ffmpeg_path())
        self.re_edit.setText(config.get("re_cli_path", ""))
        self.ext_edit.setText(get_extension_dir())

        eng = config.get("stream_engine", "RE")
        if eng == "V3":
            self.engine_combo.setCurrentIndex(1)
        elif eng == "INTERNAL":
            self.engine_combo.setCurrentIndex(2)
        else:
            self.engine_combo.setCurrentIndex(0)

        # 加载代理模式
        mode = config.get("proxy_mode", "none")
        if mode == "system":
            self.radio_system.setChecked(True)
        elif mode == "manual":
            self.radio_manual.setChecked(True)
        else:
            self.radio_none.setChecked(True)

        sys_p = detect_system_proxy()
        if sys_p:
            self.lbl_system_proxy_info.setText(t("st_sys_proxy_on", proxy=sys_p))
        else:
            self.lbl_system_proxy_info.setText(t("st_sys_proxy_off"))

        self._refresh_proxy_table()
        self._update_proxy_ui_state()

        self.max_tasks_spin.setValue(config.get("max_concurrent_tasks", 3))
        self.max_threads_spin.setValue(config.get("max_threads_per_task", 8))
        self.speed_limit_spin.setValue(int(config.get("speed_limit_kbps", 0) or 0))
        self.port_spin.setValue(int(config.get("server_port", 18910)))
        self.del_tmp_cb.setChecked(config.get("del_tmp_files", True))
        self.auto_start_cb.setChecked(config.get("auto_start_tasks", True))
        self.notify_cb.setChecked(config.get("notify_on_complete", True))
        self.auto_check_update_cb.setChecked(config.get("auto_check_update", True))
        self.auto_token_refresh_cb.setChecked(config.get("auto_token_refresh", True))
        self.auto_filter_ads_cb.setChecked(config.get("auto_filter_m3u8_ads", True))
        self.auto_convert_mp4_cb.setChecked(config.get("auto_convert_mp4", True))
        self.attach_metadata_cb.setChecked(config.get("attach_metadata", True))
        enh_on = bool(config.get("auto_enhance_video", False))
        self.auto_enhance_cb.setChecked(enh_on)
        em_idx = self.enhance_mode_combo.findData(config.get("enhance_mode", "fast"))
        if em_idx >= 0:
            self.enhance_mode_combo.setCurrentIndex(em_idx)
        es_idx = self.enhance_scale_combo.findData(int(config.get("enhance_scale", 2) or 2))
        if es_idx >= 0:
            self.enhance_scale_combo.setCurrentIndex(es_idx)
        self.enhance_mode_combo.setEnabled(enh_on)
        self.enhance_scale_combo.setEnabled(enh_on)

        cur_lang = get_current_language()
        l_idx = self.lang_combo.findData(cur_lang)
        if l_idx >= 0:
            self.lang_combo.setCurrentIndex(l_idx)

        cur_theme = config.get("theme", "dark")
        idx = self.theme_combo.findData(cur_theme)
        if idx >= 0:
            self.theme_combo.setCurrentIndex(idx)
        self.bg_edit.setText(config.get("custom_background_image", ""))
        op_pct = int(config.get("background_opacity", 0.45) * 100)
        op_pct = max(10, min(90, op_pct))
        self.opacity_slider.setValue(op_pct)
        self.lbl_opacity_val.setText(f"{op_pct}%")

    def _browse_bg_image(self):
        f, _ = QFileDialog.getOpenFileName(
            self, t("theme_bg_choose"), "",
            t("theme_bg_filter")
        )
        if f:
            self.bg_edit.setText(f)

    def _clear_bg_image(self):
        self.bg_edit.setText("")

    def _update_proxy_ui_state(self):
        is_manual = self.radio_manual.isChecked()
        self.manual_widget.setEnabled(is_manual)

    def _refresh_proxy_table(self):
        proxies = config.get_proxies_list()
        self.proxy_table.setRowCount(len(proxies))
        self.active_proxy_combo.clear()

        active_id = config.get("active_proxy_id")
        active_idx = 0

        for r, p in enumerate(proxies):
            self.proxy_table.setItem(r, 0, QTableWidgetItem(p.get("name", "")))
            self.proxy_table.setItem(r, 1, QTableWidgetItem(p.get("url", "")))
            
            btn_test = QPushButton(t("st_btn_test"))
            btn_test.setStyleSheet("padding: 2px 10px; margin: 3px 6px;")
            btn_test.clicked.connect(lambda _, url=p.get("url", ""): self._test_single_proxy(url))
            self.proxy_table.setCellWidget(r, 2, btn_test)

            self.active_proxy_combo.addItem(f"{p.get('name')} ({p.get('url')})", p.get("id"))
            if p.get("id") == active_id:
                active_idx = r

        if proxies:
            self.active_proxy_combo.setCurrentIndex(active_idx)

    def _on_active_proxy_changed(self, idx):
        if idx >= 0:
            pid = self.active_proxy_combo.itemData(idx)
            config.set("active_proxy_id", pid)

    def _add_proxy(self):
        name, ok1 = QInputDialog.getText(self, t("st_add_proxy_title"), t("st_add_proxy_name"))
        if not ok1 or not name.strip():
            return
        url, ok2 = QInputDialog.getText(self, t("st_add_proxy_title"), t("st_add_proxy_url"))
        if not ok2 or not url.strip():
            return
        config.add_proxy(name.strip(), url.strip())
        self._refresh_proxy_table()

    def _del_proxy(self):
        cur_row = self.proxy_table.currentRow()
        if cur_row < 0:
            QMessageBox.information(self, t("notice"), t("st_del_proxy_warn"))
            return
        proxies = config.get_proxies_list()
        if cur_row < len(proxies):
            pid = proxies[cur_row].get("id")
            config.delete_proxy(pid)
            self._refresh_proxy_table()

    def _test_active_proxy(self):
        eff = config.get_effective_proxy()
        if not eff:
            QMessageBox.information(self, t("st_proxy_test_title"), t("st_proxy_empty"))
            return
        self._test_single_proxy(eff)

    def _test_single_proxy(self, proxy_url):
        if not hasattr(self, "_active_proxy_testers"):
            self._active_proxy_testers = []
        tester = AsyncProxyTester(proxy_url)
        self._active_proxy_testers.append(tester)
        self._proxy_tester = tester
        tester.finished.connect(self._on_proxy_test_finished)
        tester.finished.connect(lambda *_, w=tester: self._active_proxy_testers.remove(w) if w in self._active_proxy_testers else None)
        tester.start()

    def closeEvent(self, event):
        for w in list(getattr(self, "_active_proxy_testers", [])):
            if w.isRunning():
                w.wait(1500)
        super().closeEvent(event)

    def _on_proxy_test_finished(self, success, title, msg):
        if success:
            QMessageBox.information(self, title, msg)
        else:
            QMessageBox.warning(self, title, msg)

    def _browse_save_dir(self):
        d = QFileDialog.getExistingDirectory(self, t("st_dir_save"), self.save_edit.text())
        if d:
            self.save_edit.setText(d)

    def _browse_temp_dir(self):
        d = QFileDialog.getExistingDirectory(self, t("st_dir_temp"), self.temp_edit.text())
        if d:
            self.temp_edit.setText(d)

    def _open_fragments_mgr(self):
        from catcatch_app.ui.fragments_dialog import FragmentsDialog
        dlg = FragmentsDialog(self)
        dlg.exec_()

    def _auto_scan_active_proxies(self):
        actives = detect_local_active_proxies()
        if not actives:
            QMessageBox.information(
                self,
                t("st_scan_none_title"),
                t("st_scan_none_msg")
            )
            return

        proxies = config.get_proxies_list()
        added_count = 0
        new_active_pid = None
        for a in actives:
            exists = any(p.get("url") == a["url"] for p in proxies)
            if not exists:
                pid = config.add_proxy(a["name"], a["url"])
                added_count += 1
                if not new_active_pid:
                    new_active_pid = pid
            else:
                for p in proxies:
                    if p.get("url") == a["url"]:
                        new_active_pid = p.get("id")
                        break

        if new_active_pid:
            config.set("active_proxy_id", new_active_pid)
            config.set("proxy_mode", "manual")
            self.radio_manual.setChecked(True)

        self._refresh_proxy_table()
        self._update_proxy_ui_state()

        active_names = "\n".join(f"• {a['name']}: {a['url']}" for a in actives)
        QMessageBox.information(
            self,
            t("st_scan_ok_title"),
            t("st_scan_ok_msg", count=len(actives), names=active_names)
        )

    def _browse_ffmpeg(self):
        f, _ = QFileDialog.getOpenFileName(self, t("st_ff_select"), self.ff_edit.text() or ROOT_DIR, "ffmpeg.exe (ffmpeg.exe)")
        if f:
            self.ff_edit.setText(f)

    def _test_ffmpeg(self):
        path = self.ff_edit.text().strip()
        if not path or not os.path.exists(path):
            valid_path = get_ffmpeg_path()
            if valid_path and os.path.exists(valid_path):
                path = valid_path
                self.ff_edit.setText(path)
            else:
                QMessageBox.warning(
                    self,
                    t("st_ff_fail_title"),
                    t("st_ff_fail_msg")
                )
                return

        creationflags = 0
        if os.name == "nt":
            creationflags = subprocess.CREATE_NO_WINDOW

        try:
            p = subprocess.run(
                [path, "-version"],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=5,
                creationflags=creationflags
            )
            stdout_str = p.stdout.decode("utf-8", errors="replace") if p.stdout else ""
            stderr_str = p.stderr.decode("utf-8", errors="replace") if p.stderr else ""
            output = stdout_str or stderr_str

            if p.returncode == 0 or "ffmpeg version" in output.lower():
                first = output.splitlines()[0] if output else t("st_ff_ready")
                QMessageBox.information(
                    self,
                    t("st_ff_ok_title"),
                    t("st_ff_ok_msg", path=path, ver=first)
                )
            else:
                err_msg = output or t("st_ff_code", code=p.returncode)
                QMessageBox.warning(self, t("st_ff_fail_title"), t("st_ff_ret_err", err=err_msg))
        except Exception as e:
            QMessageBox.critical(self, t("st_ff_exc_title"), t("st_ff_exc", err=e))

    def _browse_re(self):
        f, _ = QFileDialog.getOpenFileName(self, t("st_re_select"), self.re_edit.text() or ROOT_DIR, t("st_re_filter"))
        if f:
            self.re_edit.setText(f)

    def _download_nm3u8dl(self):
        webbrowser.open(NM3U8DL_RE_DOWNLOAD_URL)

    def _rescan_tools(self):
        st = config.rescan_tools()
        self.ff_edit.setText(config.get("ffmpeg_path", ""))
        self.re_edit.setText(config.get("re_cli_path", ""))
        if st["found"]:
            QMessageBox.information(self, t("st_scan_ok_title"), t("st_re_scan_ok", path=st["active_path"]))
        else:
            QMessageBox.warning(self, t("st_re_not_found"), t("st_re_scan_fail"))

    def _browse_extension_dir(self):
        d = QFileDialog.getExistingDirectory(self, t("st_ext_dir_sel"), self.ext_edit.text() or ROOT_DIR)
        if d:
            if is_valid_extension_dir(d):
                self.ext_edit.setText(d)
                set_custom_extension_dir(d)
                QMessageBox.information(self, t("st_ext_dir_title"), t("st_ext_dir_ok", path=d))
            else:
                reply = QMessageBox.question(
                    self, t("st_ext_dir_confirm"),
                    t("st_ext_dir_no_manifest", path=d),
                    QMessageBox.Yes | QMessageBox.No, QMessageBox.No
                )
                if reply == QMessageBox.Yes:
                    self.ext_edit.setText(d)
                    set_custom_extension_dir(d)

    def _save_settings(self):
        eng_idx = self.engine_combo.currentIndex()
        engine_str = "RE" if eng_idx == 0 else ("V3" if eng_idx == 1 else "INTERNAL")

        mode = "none"
        if self.radio_system.isChecked():
            mode = "system"
        elif self.radio_manual.isChecked():
            mode = "manual"

        ff_val = self.ff_edit.text().strip()
        if "_MEI" in ff_val or "AppData\\Local\\Temp" in ff_val:
            ff_val = ""
        re_val = self.re_edit.text().strip()
        if "_MEI" in re_val or "AppData\\Local\\Temp" in re_val:
            re_val = ""

        config.update({
            "save_dir": self.save_edit.text().strip(),
            "temp_segments_dir": self.temp_edit.text().strip() or get_temp_segments_dir(),
            "ffmpeg_path": ff_val,
            "re_cli_path": re_val,
            "extension_dir": self.ext_edit.text().strip(),
            "stream_engine": engine_str,
            "proxy_mode": mode,
            "max_concurrent_tasks": self.max_tasks_spin.value(),
            "max_threads_per_task": self.max_threads_spin.value(),
            "speed_limit_kbps": self.speed_limit_spin.value(),
            "del_tmp_files": self.del_tmp_cb.isChecked(),
            "auto_start_tasks": self.auto_start_cb.isChecked(),
            "auto_check_update": self.auto_check_update_cb.isChecked(),
            "auto_token_refresh": self.auto_token_refresh_cb.isChecked(),
            "auto_filter_m3u8_ads": self.auto_filter_ads_cb.isChecked(),
            "notify_on_complete": self.notify_cb.isChecked(),
            "notify_on_error": self.notify_cb.isChecked(),
            "auto_convert_mp4": self.auto_convert_mp4_cb.isChecked(),
            "attach_metadata": self.attach_metadata_cb.isChecked(),
            "auto_enhance_video": self.auto_enhance_cb.isChecked(),
            "enhance_mode": self.enhance_mode_combo.currentData() or "fast",
            "enhance_scale": self.enhance_scale_combo.currentData() or 2,
            "server_port": self.port_spin.value(),
            "theme": self.theme_combo.currentData() or "dark",
            "custom_background_image": self.bg_edit.text().strip(),
            "background_opacity": self.opacity_slider.value() / 100.0,
        })
        try:
            from catcatch_app.core.task_manager import task_manager
            new_tc = int(self.max_threads_spin.value())
            with task_manager._lock:
                for _t in task_manager._tasks:
                    if _t.get("status") in ("waiting", "paused"):
                        _t["thread_count"] = new_tc
            task_manager.save_tasks()
        except Exception:
            pass
        if self.parent() and hasattr(self.parent(), "apply_theme"):
            self.parent().apply_theme()

        chosen_lang = self.lang_combo.currentData() or "zh_CN"
        if chosen_lang != get_current_language():
            set_current_language(chosen_lang)

        self.accept()

    def _open_clean_dialog(self):
        dlg = CacheCleanDialog(self)
        dlg.exec_()

    def _open_extension_tutorial(self):
        dlg = ExtensionTutorialDialog(self)
        dlg.exec_()

    def _open_site_prefs(self):
        from catcatch_app.ui.site_prefs_dialog import SiteConfigAndPrefsDialog
        dlg = SiteConfigAndPrefsDialog(self)
        dlg.exec_()
