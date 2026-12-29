"""
CatCatch Downloader - Main Window (现代专业 IDM 风格主控程序)
彻底去除 Emoji 符号，采用全矢量高精度 SVG 图标，集成全局多节点代理实时指示与切换
"""
import os
import re
import subprocess
import webbrowser
from PyQt5.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QSplitter,
    QTreeWidget, QTreeWidgetItem, QTableWidget, QTableWidgetItem,
    QToolBar, QAction, QStatusBar, QLabel, QLineEdit, QMenu,
    QMessageBox, QHeaderView, QProgressBar, QSystemTrayIcon,
    QApplication, QPushButton, QDialog, QFileDialog, QToolButton,
    QSlider, QInputDialog, QCheckBox, QComboBox, QSpinBox, QFormLayout,
    QDialogButtonBox, QAbstractItemView
)
from PyQt5.QtCore import Qt, QTimer, QSize, QUrl, pyqtSignal
from PyQt5.QtGui import QIcon, QColor, QFont, QPainter, QPixmap, QPen, QPainterPath
try:
    from PyQt5.QtMultimedia import QMediaPlayer, QMediaContent
    from PyQt5.QtMultimediaWidgets import QVideoWidget
    HAS_QTMULTIMEDIA = True
except Exception:
    HAS_QTMULTIMEDIA = False

from catcatch_app.core.config import (
    config, get_nm3u8dl_status, NM3U8DL_RE_DOWNLOAD_URL,
    detect_local_active_proxies, APP_VERSION
)
from catcatch_app.core.task_manager import task_manager
from catcatch_app.core.server import local_server
from catcatch_app.core.ffmpeg_engine import is_ffmpeg_available, get_ffmpeg_path
from catcatch_app.core.download_file import format_size
from catcatch_app.ui.styles import (
    DARK_THEME, THEMES, get_theme_stylesheet, get_current_theme,
    get_standard_font, build_qt_palette
)
from catcatch_app.ui.icons import get_icon, get_app_icon
from catcatch_app.ui.new_task_dialog import NewTaskDialog
from catcatch_app.ui.ffmpeg_toolbox_dialog import FFmpegToolboxDialog
from catcatch_app.ui.settings_dialog import SettingsDialog
from catcatch_app.ui.cache_clean_dialog import CacheCleanDialog
from catcatch_app.ui.fragments_dialog import FragmentsDialog
from catcatch_app.ui.batch_convert_dialog import BatchConvertDialog
from catcatch_app.ui.extension_tutorial_dialog import ExtensionTutorialDialog
from catcatch_app.ui.task_log_dialog import TaskLogDialog
from catcatch_app.ui.video_parser_dialog import VideoParserDialog
from catcatch_app.ui.notify_dialog import DownloadNotifyDialog
from catcatch_app.ui.floating_widget import FloatingWidget
from catcatch_app.ui.shutdown_dialog import ShutdownDialog
from catcatch_app.ui.mobile_connect_dialog import MobileConnectDialog
from catcatch_app.ui.update_dialog import UpdateCheckerThread, UpdateDialog, DirectPullUpdateDialog
from catcatch_app.core.preview_engine import play_task_preview, generate_task_preview
from catcatch_app.core.logger import get_logs_dir, get_master_error_log_path
from catcatch_app.core.i18n import (
    t, get_current_language, set_current_language, SUPPORTED_LANGUAGES, register_language_listener
)


class BuiltInPreviewDialog(QDialog):
    """内置媒体预览播放器（支持 0.25x~16.0x 倍速与音量调节/最高 800 倍音频增益）"""
    _open_instances = []

    @classmethod
    def release_locks_for_path(cls, target_path=None):
        """释放正在预览目标路径（或全部）的内置播放器文件句柄"""
        norm_target = os.path.abspath(target_path).lower() if target_path else ""
        for dlg in list(cls._open_instances):
            try:
                cur_orig = os.path.abspath(getattr(dlg, "orig_video_path", "") or "").lower()
                cur_vid = os.path.abspath(getattr(dlg, "video_path", "") or "").lower()
                if not norm_target or norm_target in (cur_orig, cur_vid):
                    dlg._release_media()
                    if dlg.isVisible():
                        dlg.reject()
            except Exception:
                pass

    def __init__(self, video_path: str, title: str = "媒体预览", parent=None):
        super().__init__(parent)
        self.orig_video_path = video_path
        self.video_path = video_path
        self._boost_tmp_files = []
        self._media_released = False
        BuiltInPreviewDialog._open_instances.append(self)
        self.setWindowTitle(f"内置预览 - {title}")
        self.resize(900, 580)
        self._dragging = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        self.video_widget = QVideoWidget(self)
        self.video_widget.setStyleSheet("background-color: #000000; border-radius: 6px;")
        layout.addWidget(self.video_widget, 1)

        self.player = QMediaPlayer(self, QMediaPlayer.VideoSurface)
        self.player.setVideoOutput(self.video_widget)

        # 进度条
        pos_row = QHBoxLayout()
        self.pos_slider = QSlider(Qt.Horizontal)
        self.pos_slider.setRange(0, 0)
        self.time_lbl = QLabel("00:00 / 00:00")
        self.time_lbl.setMinimumWidth(95)
        pos_row.addWidget(self.pos_slider, 1)
        pos_row.addWidget(self.time_lbl)
        layout.addLayout(pos_row)

        # 控制栏（播放/暂停 + 最高16x倍速 + 音量 + 最高800倍增益 + 外部播放器兜底）
        ctrl_row = QHBoxLayout()
        self.play_btn = QPushButton("暂停")
        self.play_btn.clicked.connect(self._toggle_play)

        ctrl_row.addWidget(self.play_btn)
        ctrl_row.addWidget(QLabel("倍速:"))
        self.speed_combo = QComboBox()
        self.speed_combo.setEditable(True)
        for r in ("0.5x", "0.75x", "1.0x", "1.25x", "1.5x", "2.0x", "3.0x", "4.0x", "8.0x", "12.0x", "16.0x"):
            self.speed_combo.addItem(r, float(r[:-1]))
        self.speed_combo.setCurrentText("1.0x")
        self.speed_combo.currentIndexChanged.connect(self._on_speed_changed)
        if self.speed_combo.lineEdit():
            self.speed_combo.lineEdit().editingFinished.connect(self._on_speed_changed)
        ctrl_row.addWidget(self.speed_combo)

        self.mute_btn = QPushButton("静音")
        self.mute_btn.setCheckable(True)
        self.mute_btn.toggled.connect(self._on_mute_toggled)
        ctrl_row.addWidget(self.mute_btn)

        ctrl_row.addWidget(QLabel("音量:"))
        self.vol_slider = QSlider(Qt.Horizontal)
        self.vol_slider.setRange(0, 100)
        self.vol_slider.setValue(100)
        self.vol_slider.setMaximumWidth(120)
        self.vol_val_lbl = QLabel("100%")
        self.vol_slider.valueChanged.connect(self._on_volume_changed)
        ctrl_row.addWidget(self.vol_slider)
        ctrl_row.addWidget(self.vol_val_lbl)

        ctrl_row.addWidget(QLabel("放大:"))
        self.boost_spin = QSpinBox()
        self.boost_spin.setRange(1, 800)
        self.boost_spin.setValue(1)
        self.boost_spin.setSuffix("倍")
        self.boost_spin.setToolTip("调用内置 FFmpeg 放大音轨并限幅防破音（最高 800 倍）")
        ctrl_row.addWidget(self.boost_spin)
        self.apply_boost_btn = QPushButton("应用增益")
        self.apply_boost_btn.clicked.connect(self._apply_audio_boost)
        ctrl_row.addWidget(self.apply_boost_btn)

        ctrl_row.addStretch()
        self.ext_btn = QPushButton("系统播放器打开")
        self.ext_btn.clicked.connect(self._open_external)
        ctrl_row.addWidget(self.ext_btn)
        layout.addLayout(ctrl_row)

        self.pos_slider.sliderPressed.connect(lambda: setattr(self, "_dragging", True))
        self.pos_slider.sliderReleased.connect(self._seek_released)
        self.player.positionChanged.connect(self._on_pos_changed)
        self.player.durationChanged.connect(self._on_dur_changed)
        self.player.stateChanged.connect(self._on_state_changed)

        self.player.setVolume(100)
        self.player.setMedia(QMediaContent(QUrl.fromLocalFile(video_path)))
        self.player.play()

    @staticmethod
    def _fmt_ms(ms: int) -> str:
        s = max(0, int(ms // 1000))
        return f"{s // 60:02d}:{s % 60:02d}"

    def _toggle_play(self):
        if self.player.state() == QMediaPlayer.PlayingState:
            self.player.pause()
        else:
            self.player.play()

    def _on_state_changed(self, state):
        self.play_btn.setText("暂停" if state == QMediaPlayer.PlayingState else "播放")

    def _on_speed_changed(self):
        txt = (self.speed_combo.currentText() or "1.0").strip().lower().rstrip("x")
        try:
            rate = max(0.25, min(16.0, float(txt)))
        except Exception:
            rate = float(self.speed_combo.currentData() or 1.0)
        self.player.setPlaybackRate(rate)

    def _on_mute_toggled(self, muted: bool):
        self.player.setMuted(muted)
        self.mute_btn.setText("取消静音" if muted else "静音")

    def _on_volume_changed(self, val: int):
        self.player.setVolume(val)
        self.vol_val_lbl.setText(f"{val}%")
        if val > 0 and self.mute_btn.isChecked():
            self.mute_btn.setChecked(False)

    def _apply_audio_boost(self):
        mult = int(self.boost_spin.value())
        cur_pos = self.player.position()
        cur_rate = self.player.playbackRate() or 1.0
        if mult <= 1:
            self.video_path = self.orig_video_path
            self.player.setMedia(QMediaContent(QUrl.fromLocalFile(self.orig_video_path)))
            self.player.setPlaybackRate(cur_rate)
            self.player.setPosition(cur_pos)
            self.player.play()
            return
        ff_exe = get_ffmpeg_path()
        if not ff_exe or not os.path.exists(ff_exe):
            QMessageBox.information(self, "提示", "未检测到内置 FFmpeg，无法生成多倍音频增益")
            return
        import tempfile
        out_path = os.path.join(tempfile.gettempdir(), f"starstream_boost_{os.getpid()}_{mult}x.mp4")
        flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        cmd = [
            ff_exe, "-y", "-i", self.orig_video_path,
            "-c:v", "copy",
            "-af", f"volume={mult},alimiter=limit=0.95",
            "-c:a", "aac", "-b:a", "192k",
            out_path
        ]
        try:
            self.apply_boost_btn.setEnabled(False)
            res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=flags, timeout=60)
            if res.returncode == 0 and os.path.exists(out_path) and os.path.getsize(out_path) > 0:
                self._boost_tmp_files.append(out_path)
                self.video_path = out_path
                self.player.setMedia(QMediaContent(QUrl.fromLocalFile(out_path)))
                self.player.setPlaybackRate(cur_rate)
                self.player.setPosition(cur_pos)
                self.player.play()
            else:
                QMessageBox.warning(self, "增益失败", "音频增益处理失败，请检查文件是否含有效音轨")
        except Exception as e:
            QMessageBox.warning(self, "增益失败", str(e))
        finally:
            self.apply_boost_btn.setEnabled(True)

    def _on_dur_changed(self, dur: int):
        self.pos_slider.setRange(0, max(0, dur))

    def _on_pos_changed(self, pos: int):
        if not self._dragging:
            self.pos_slider.setValue(pos)
        self.time_lbl.setText(f"{self._fmt_ms(pos)} / {self._fmt_ms(self.player.duration())}")

    def _seek_released(self):
        self._dragging = False
        self.player.setPosition(self.pos_slider.value())

    def _open_external(self):
        self.player.pause()
        try:
            os.startfile(self.video_path)
        except Exception:
            pass

    def _release_media(self):
        """彻底释放播放器占用的文件句柄（必须先 stop 再 setMedia(QMediaContent())，Windows 下才能立刻解除文件占用）"""
        if getattr(self, "_media_released", False):
            return
        self._media_released = True
        if self in BuiltInPreviewDialog._open_instances:
            try:
                BuiltInPreviewDialog._open_instances.remove(self)
            except ValueError:
                pass
        player = getattr(self, "player", None)
        if player is not None:
            try:
                player.stop()
            except Exception:
                pass
            try:
                player.setMedia(QMediaContent())
            except Exception:
                pass

    def done(self, r):
        self._release_media()
        super().done(r)

    def closeEvent(self, event):
        self._release_media()
        for p in self._boost_tmp_files:
            try:
                if os.path.exists(p):
                    os.remove(p)
            except Exception:
                pass
        super().closeEvent(event)
        # 关闭即销毁播放器与窗口，确保不再占用任何文件
        self.deleteLater()


def parse_speed_to_bytes(spd_str):
    if not spd_str:
        return 0.0
    s = str(spd_str).strip()
    # 严格校验: 必须明确含有速率时间分母 /s, ps 或 bps，绝不可将纯文件大小 (如 1.60GB) 算作速率！
    if not re.search(r"(?:/s|ps|bps)", s, re.I):
        return 0.0
    m = re.search(r"([\d\.]+)\s*([KMGkmg]?)(?:i?[Bb])(?:/s|ps)", s, re.I)
    if m:
        try:
            val = float(m.group(1))
            unit = m.group(2).upper()
            factors = {"": 1, "K": 1024, "M": 1024 * 1024, "G": 1024 * 1024 * 1024}
            return val * factors.get(unit, 1)
        except Exception:
            return 0.0
    m2 = re.search(r"([\d\.]+)\s*(kbps|mbps|gbps|bps)", s, re.I)
    if m2:
        try:
            val = float(m2.group(1))
            unit = m2.group(2).lower()
            if unit == "kbps":
                return val / 8 * 1024
            elif unit == "mbps":
                return val / 8 * 1024 * 1024
            elif unit == "gbps":
                return val / 8 * 1024 * 1024 * 1024
            return val / 8
        except Exception:
            return 0.0
    return 0.0


class SidebarTreeWidget(QTreeWidget):
    """自定义左侧分类导航树：清除 Qt 选中高亮在分支缩进区的矩形溢出，并绘制矢量折叠箭头"""

    def drawBranches(self, painter: QPainter, rect, index):
        t = get_current_theme()
        bg_col = QColor(t["bg_tree"])
        bg_p = config.get("custom_background_image", "")
        if bg_p and os.path.exists(bg_p):
            bg_col.setAlpha(219)
        painter.save()
        painter.setCompositionMode(QPainter.CompositionMode_Source)
        painter.fillRect(rect, bg_col)
        painter.setCompositionMode(QPainter.CompositionMode_SourceOver)
        item = self.itemFromIndex(index)
        if item and item.childCount() > 0:
            painter.setRenderHint(QPainter.Antialiasing, True)
            painter.setPen(QPen(QColor(t["text_muted"]), 1.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            cx = rect.center().x()
            cy = rect.center().y()
            path = QPainterPath()
            if self.isExpanded(index):
                path.moveTo(cx - 4, cy - 2)
                path.lineTo(cx, cy + 2.5)
                path.lineTo(cx + 4, cy - 2)
            else:
                path.moveTo(cx - 2, cy - 4)
                path.lineTo(cx + 2.5, cy)
                path.lineTo(cx - 2, cy + 4)
            painter.drawPath(path)
        painter.restore()


class MainWindow(QMainWindow):
    _lang_changed_signal = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self.setWindowTitle(t("mw_title_full", version=APP_VERSION))
        self.setWindowIcon(get_app_icon())
        self._cached_bg_pixmap = None

        self.current_category = "all"
        self.search_keyword = ""
        self._active_notifiers = []
        self._checked_task_ids = set()

        self._init_ui()
        self._init_tray()
        self._connect_signals()
        self.apply_theme()
        self._lang_changed_signal.connect(self._on_language_changed_ui, Qt.AutoConnection)
        register_language_listener(lambda code: self._lang_changed_signal.emit(code))

        # 先填充状态栏真实文本（均已走本地缓存或非阻塞检查），避免 show() 后状态栏撑宽窗口产生“先窄后弹开”闪烁
        self._async_init_status()

        # 根据屏幕可用空间确定初始窗口尺寸与最小尺寸，并在 show() 前完成布局激活与居中
        screen = QApplication.primaryScreen()
        avail = screen.availableGeometry() if screen else None
        target_w = min(1180, avail.width() - 40) if avail else 1180
        target_h = min(720, avail.height() - 40) if avail else 720
        target_w = max(960, target_w)
        target_h = max(600, target_h)
        self.setMinimumSize(960, 600)
        self.resize(target_w, target_h)
        self._adapt_toolbar(target_w)
        if hasattr(self, "_main_splitter") and self._main_splitter:
            self._main_splitter.setSizes([256, max(400, target_w - 256)])
        self.refresh_table()
        self._fit_title_column_to_viewport()
        self.ensurePolished()
        if self.layout():
            self.layout().activate()
        if avail:
            self.move(
                avail.x() + max(0, (avail.width() - target_w) // 2),
                avail.y() + max(0, (avail.height() - target_h) // 2),
            )
        QTimer.singleShot(50, self._restore_hscroll_pos)

        # 初始化桌面极简悬浮小窗与手机扫码推流 (悬浮窗独立顶层，主窗口隐藏/最小化到托盘时依然常驻桌面)
        self.floating_widget = FloatingWidget(None)
        self.floating_widget.request_show_main.connect(self._restore_from_floating)
        self.floating_widget.request_new_task_url.connect(self._on_floating_new_task)
        self.floating_widget.request_open_batch_convert.connect(self._action_batch_convert)
        self.floating_widget.request_open_ffmpeg_toolbox.connect(self._action_ffmpeg_toolbox)
        self.floating_widget.request_open_video_parser.connect(self._action_open_video_parser)
        if config.get("show_floating_widget", False):
            self.floating_widget.show()

        # 启动后异步检查软件版本更新
        QTimer.singleShot(1500, self._check_update_on_startup)
        # 启动后按需展示聚光灯按键新手引导，或按周周期弹出 Star & 分享提示
        QTimer.singleShot(650, self._maybe_show_startup_guide_or_star)

        self.speed_timer = QTimer(self)
        self.speed_timer.timeout.connect(self._update_status_stats)
        self.speed_timer.start(1000)

    def _maybe_show_startup_guide_or_star(self):
        if self.isHidden():
            return
        if not config.get("has_seen_spotlight_guide", False):
            self._action_spotlight_tutorial()
            return
        try:
            from catcatch_app.ui.star_share_dialog import should_show_star_prompt, StarShareDialog
            if should_show_star_prompt():
                dlg = StarShareDialog(self)
                dlg.exec_()
        except Exception:
            pass

    def _action_spotlight_tutorial(self):
        from catcatch_app.ui.spotlight_tutorial import SpotlightTutorialOverlay
        if hasattr(self, "_spotlight_overlay") and self._spotlight_overlay:
            try:
                self._spotlight_overlay.close()
                self._spotlight_overlay.deleteLater()
            except Exception:
                pass
        self._spotlight_overlay = SpotlightTutorialOverlay(self)

    def _action_site_prefs(self, initial_url="", initial_title="", initial_video_url="", initial_tab=0):
        from catcatch_app.ui.site_prefs_dialog import SiteConfigAndPrefsDialog
        dlg = SiteConfigAndPrefsDialog(
            self,
            initial_url=initial_url,
            initial_title=initial_title,
            initial_video_url=initial_video_url,
            initial_tab=initial_tab,
        )
        dlg.exec_()

    def _check_update_on_startup(self):
        if not config.get("auto_check_update", True):
            return
        self._update_checker = UpdateCheckerThread(self)
        self._update_checker.update_available.connect(self._on_update_found)
        self._update_checker.start()

    def _action_check_update_manual(self):
        self.statusBar().showMessage("正在检查 GitHub 最新版本...", 3000)
        self._manual_update_checker = UpdateCheckerThread(self)
        self._manual_found = False

        def _on_avail(tag, title, body, dl_url):
            self._manual_found = True
            self._on_update_found(tag, title, body, dl_url)

        def _on_done(has_upd, msg):
            if not self._manual_found:
                QMessageBox.information(self, t("upd_title"), msg)

        self._manual_update_checker.update_available.connect(_on_avail)
        self._manual_update_checker.check_finished.connect(_on_done)
        self._manual_update_checker.start()

    def _on_update_found(self, tag, title, body, download_url):
        dlg = UpdateDialog(tag, title, body, download_url, self)
        dlg.exec_()

    def _async_init_status(self):
        self._update_ffmpeg_label()
        self._update_nm3u8dl_label()
        self._update_proxy_label()

    def _init_ui(self):
        # 1. 顶部专业工具栏
        self._create_toolbar()

        # 2. 中央主体分栏
        central_widget = QWidget()
        central_widget.setObjectName("centralWidget")
        main_layout = QVBoxLayout(central_widget)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        splitter = QSplitter(Qt.Horizontal)
        splitter.setHandleWidth(1)
        splitter.setChildrenCollapsible(False)
        self._main_splitter = splitter

        # 左侧导航分类树
        self.tree = SidebarTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setIndentation(16)
        self.tree.setFocusPolicy(Qt.NoFocus)
        self.tree.setMinimumWidth(248)
        self.tree.setMaximumWidth(300)
        self.tree.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._build_tree_nodes()
        self.tree.itemClicked.connect(self._on_tree_item_clicked)
        self.tree.itemDoubleClicked.connect(self._on_tree_item_clicked)
        splitter.addWidget(self.tree)

        # 右侧任务表格区域
        right_container = QWidget()
        right_container.setObjectName("rightContainer")
        right_layout = QVBoxLayout(right_container)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(0)

        self.table = QTableWidget()
        self.table.setColumnCount(11)
        self.table.setHorizontalHeaderLabels([
            t("col_id"), t("col_title"), t("col_quality"), t("col_duration"), t("col_type"),
            t("col_size"), t("col_progress"), t("col_speed"), t("col_eta"), t("col_status"), t("col_created")
        ])
        hdr = self.table.horizontalHeader()
        hdr.setSectionResizeMode(QHeaderView.Interactive)
        hdr.setMinimumSectionSize(40)
        hdr.setStretchLastSection(False)
        hdr.sectionClicked.connect(self._on_header_section_clicked)
        if self.table.horizontalHeaderItem(0):
            self.table.horizontalHeaderItem(0).setToolTip(t("mw_hdr_id_tip"))
        if self.table.horizontalHeaderItem(9):
            self.table.horizontalHeaderItem(9).setToolTip(t("mw_hdr_status_tip"))

        self._default_col_widths = {
            0: 56, 1: 320, 2: 98, 3: 86, 4: 86,
            5: 112, 6: 148, 7: 100, 8: 88, 9: 92, 10: 152
        }
        self._restoring_col_widths = True
        self._fitting_title_col = False
        saved_widths = config.get("table_column_widths", {})
        if not isinstance(saved_widths, dict):
            saved_widths = {}
        for col_idx, default_w in self._default_col_widths.items():
            raw_w = saved_widths.get(str(col_idx), saved_widths.get(col_idx))
            try:
                w = int(raw_w) if raw_w is not None else default_w
            except (TypeError, ValueError):
                w = default_w
            self.table.setColumnWidth(col_idx, max(40, w))
        self._user_title_col_width = max(40, int(self.table.columnWidth(1)))
        self._restoring_col_widths = False
        self._col_save_timer = QTimer(self)
        self._col_save_timer.setSingleShot(True)
        self._col_save_timer.timeout.connect(self._save_column_widths)
        hdr.sectionResized.connect(self._on_column_resized)

        self.table.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.table.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.table.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)

        self._hscroll_restored = False
        self._hscroll_save_timer = QTimer(self)
        self._hscroll_save_timer.setSingleShot(True)
        self._hscroll_save_timer.timeout.connect(self._save_hscroll_pos)
        self.table.horizontalScrollBar().valueChanged.connect(self._on_hscroll_changed)

        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(46)
        self.table.verticalHeader().setMinimumSectionSize(40)
        self.table.setShowGrid(False)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionMode(QTableWidget.ExtendedSelection)
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._show_context_menu)
        self.table.cellDoubleClicked.connect(self._on_cell_double_clicked)
        self.table.itemChanged.connect(self._on_table_item_changed)
        self.table.itemSelectionChanged.connect(self._update_batch_selection_label)

        right_layout.addWidget(self.table)
        splitter.addWidget(right_container)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([256, 944])
        splitter.splitterMoved.connect(lambda pos, idx: QTimer.singleShot(0, self._fit_title_column_to_viewport))

        main_layout.addWidget(splitter)
        self.setCentralWidget(central_widget)

        # 3. 底部状态栏 (微胶囊徽章布局)
        self.status_bar = QStatusBar()
        self.setStatusBar(self.status_bar)

        self.lbl_server_status = QLabel(t("mw_srv_ready", port=config.get("server_port", 18910)))
        self.lbl_server_status.setStyleSheet(
            "color: #4ade80; font-weight: 600; margin-left: 8px; "
            "background: rgba(74, 222, 128, 0.1); border: 1px solid rgba(74, 222, 128, 0.25); "
            "border-radius: 9px; padding: 2px 9px; font-size: 11px;"
        )
        self.status_bar.addWidget(self.lbl_server_status)

        self.lbl_ffmpeg_status = QLabel(t("mw_ff_checking"))
        self.lbl_ffmpeg_status.setStyleSheet("color: #94a3b8; margin-left: 10px; font-size: 11.5px;")
        self.status_bar.addWidget(self.lbl_ffmpeg_status)

        # N_m3u8DL 引擎状态指示交互按钮 (未检测到时醒目提示并一键直达下载)
        self.btn_nm3u8dl_status = QPushButton(t("mw_eng_checking"))
        self.btn_nm3u8dl_status.clicked.connect(self._on_nm3u8dl_status_clicked)
        self.status_bar.addWidget(self.btn_nm3u8dl_status)

        # 代理状态指示交互按钮 (点击直达代理配置)
        self.btn_proxy_status = QPushButton(t("mw_proxy_checking"))
        self.btn_proxy_status.setIcon(get_icon("globe", "#9ca3af", 14))
        self.btn_proxy_status.setStyleSheet("border: none; background: transparent; color: #94a3b8; padding: 2px 8px; font-size: 11.5px;")
        self.btn_proxy_status.clicked.connect(self._action_proxy_settings)
        self.status_bar.addWidget(self.btn_proxy_status)

        self.lbl_stats = QLabel(t("mw_task_count", count=0))
        self.lbl_stats.setStyleSheet("color: #94a3b8; margin-left: 10px; font-size: 11.5px;")
        self.status_bar.addWidget(self.lbl_stats)

        btn_sb_all = QPushButton("全选")
        btn_sb_all.setCursor(Qt.PointingHandCursor)
        btn_sb_all.setStyleSheet("QPushButton { border: 1px solid rgba(148,163,184,0.35); border-radius: 4px; background: transparent; color: #94a3b8; padding: 1px 8px; font-size: 11px; margin-left: 6px; } QPushButton:hover { color: #e2e8f0; border-color: #38bdf8; }")
        btn_sb_all.clicked.connect(lambda: self._on_batch_select_all_clicked(True))
        self.status_bar.addWidget(btn_sb_all)

        btn_sb_none = QPushButton("全不选")
        btn_sb_none.setCursor(Qt.PointingHandCursor)
        btn_sb_none.setStyleSheet("QPushButton { border: 1px solid rgba(148,163,184,0.35); border-radius: 4px; background: transparent; color: #94a3b8; padding: 1px 8px; font-size: 11px; margin-left: 4px; } QPushButton:hover { color: #e2e8f0; border-color: #38bdf8; }")
        btn_sb_none.clicked.connect(lambda: self._on_batch_select_all_clicked(False))
        self.status_bar.addWidget(btn_sb_none)

        self.status_bar.addPermanentWidget(QLabel())

        # 计划电源管理: 全部完成后自动关机
        self.chk_auto_shutdown = QCheckBox(t("cb_auto_shutdown"))
        self.chk_auto_shutdown.setToolTip(t("cb_auto_shutdown_tip"))
        self.chk_auto_shutdown.setStyleSheet("color: #94a3b8; font-size: 11.5px; margin-right: 12px;")
        self.chk_auto_shutdown.setChecked(config.get("auto_shutdown_on_finish", False))
        self.chk_auto_shutdown.toggled.connect(lambda v: config.set("auto_shutdown_on_finish", v))
        self.status_bar.addPermanentWidget(self.chk_auto_shutdown)

        self.lbl_global_speed = QLabel("0.00 KB/s")
        self.lbl_global_speed.setStyleSheet(
            "color: #38bdf8; font-weight: 700; font-size: 12px; margin-right: 10px; "
            "background: rgba(56, 189, 248, 0.12); border: 1px solid rgba(56, 189, 248, 0.28); "
            "border-radius: 9px; padding: 2px 10px;"
        )
        self.status_bar.addPermanentWidget(self.lbl_global_speed)

    def _create_toolbar(self):
        self.toolbar = QToolBar(t("mw_toolbar_title"))
        self.toolbar.setMovable(False)
        self.toolbar.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.addToolBar(self.toolbar)

        # 新建任务
        self.act_new = QAction(get_icon("add", "#f4f4f5", 18), t("new_download"), self)
        self.act_new.setShortcut("Ctrl+N")
        self.act_new.triggered.connect(self._action_new_task)
        self.toolbar.addAction(self.act_new)

        # 全网短视频提取工作台
        self.act_parser = QAction(get_icon("zap", "#38bdf8", 18), t("video_parser"), self)
        self.act_parser.setToolTip(t("tip_video_parser"))
        self.act_parser.triggered.connect(self._action_open_video_parser)
        self.toolbar.addAction(self.act_parser)

        self.toolbar.addSeparator()

        # 开始 / 暂停 / 删除
        self.act_start = QAction(get_icon("play", "#3875f6", 18), t("start"), self)
        self.act_start.triggered.connect(self._action_start_selected)
        self.toolbar.addAction(self.act_start)

        self.act_pause = QAction(get_icon("pause", "#d4d4d8", 18), t("pause"), self)
        self.act_pause.triggered.connect(self._action_pause_selected)
        self.toolbar.addAction(self.act_pause)

        self.act_delete = QAction(get_icon("delete", "#f87171", 18), t("delete"), self)
        self.act_delete.setShortcut("Delete")
        self.act_delete.triggered.connect(self._action_delete_selected)
        self.toolbar.addAction(self.act_delete)

        self.toolbar.addSeparator()

        # 打开所在文件夹
        self.act_open_dir = QAction(get_icon("folder", "#d4d4d8", 18), t("open_dir"), self)
        self.act_open_dir.triggered.connect(self._action_open_dir)
        self.toolbar.addAction(self.act_open_dir)

        # 实用工具下拉菜单 (将次级工具紧凑收纳，避免工具栏横向溢出挤掉设置与代理按钮)
        self.btn_more_tools = QToolButton(self)
        self.btn_more_tools.setIcon(get_icon("toolbox", "#38bdf8", 18))
        self.btn_more_tools.setText(t("tools_menu"))
        self.btn_more_tools.setToolTip(t("tip_more_tools"))
        self.btn_more_tools.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.btn_more_tools.setPopupMode(QToolButton.InstantPopup)
        tools_menu = QMenu(self)

        self.act_batch = tools_menu.addAction(get_icon("refresh", "#38bdf8", 16), t("batch_convert"))
        self.act_batch.triggered.connect(self._action_batch_convert)

        self.act_ffmpeg = tools_menu.addAction(get_icon("toolbox", "#38bdf8", 16), t("ffmpeg_box"))
        self.act_ffmpeg.triggered.connect(self._action_ffmpeg_toolbox)

        self.act_fragments = tools_menu.addAction(get_icon("stream", "#38bdf8", 16), t("fragments_mgr"))
        self.act_fragments.triggered.connect(self._action_manage_fragments)

        self.act_site_prefs = tools_menu.addAction(get_icon("star", "#f5c518", 16), "网站默认配置与偏好记忆")
        self.act_site_prefs.triggered.connect(lambda: self._action_site_prefs())

        tools_menu.addSeparator()

        self.act_spotlight = tools_menu.addAction(get_icon("info", "#38bdf8", 16), "按钮引导教程 (逐键聚光灯教学)")
        self.act_spotlight.triggered.connect(self._action_spotlight_tutorial)

        tools_menu.addSeparator()

        self.act_floating = tools_menu.addAction(get_icon("monitor", "#38bdf8", 16), t("floating_widget"))
        self.act_floating.triggered.connect(self._toggle_floating_widget)

        self.act_mobile = tools_menu.addAction(get_icon("phone", "#22c55e", 16), t("mobile_connect"))
        self.act_mobile.triggered.connect(self._action_show_mobile_connect)

        self.act_ext = tools_menu.addAction(get_icon("extension", "#38bdf8", 16), t("install_ext"))
        self.act_ext.triggered.connect(self._action_extension_tutorial)

        tools_menu.addSeparator()

        self.act_clean = tools_menu.addAction(get_icon("clean", "#d4d4d8", 16), t("clean_cache"))
        self.act_clean.triggered.connect(self._action_clean_cache)

        self.act_patrol = tools_menu.addAction(get_icon("refresh", "#38bdf8", 16), t("mw_tip_patrol"))
        self.act_patrol.triggered.connect(self._action_patrol_now)

        self.act_view_errors = tools_menu.addAction(get_icon("log", "#38bdf8", 16), t("error_logs"))
        self.act_view_errors.triggered.connect(self._action_open_master_error_log)

        self.act_check_update = tools_menu.addAction(get_icon("refresh", "#38bdf8", 16), "检查软件更新 (自动覆盖更新)")
        self.act_check_update.triggered.connect(self._action_check_update_manual)

        self.act_direct_update = tools_menu.addAction(get_icon("download", "#38bdf8", 16), "直接拉取覆盖更新 (免GitHub)")
        self.act_direct_update.triggered.connect(self._action_direct_update)

        self.act_disclaimer = tools_menu.addAction(get_icon("info", "#d4d4d8", 16), t("disclaimer"))
        self.act_disclaimer.triggered.connect(self._action_show_disclaimer)

        self.btn_more_tools.setMenu(tools_menu)
        self.toolbar.addWidget(self.btn_more_tools)

        self.toolbar.addSeparator()

        # 核心直达: 代理配置 (直接呼出网络与多节点代理设置)
        self.act_proxy = QAction(get_icon("globe", "#38bdf8", 18), t("proxy_settings"), self)
        self.act_proxy.setToolTip(t("tip_proxy_settings"))
        self.act_proxy.triggered.connect(self._action_proxy_settings)
        self.toolbar.addAction(self.act_proxy)

        # 核心直达: 系统设置 (呼出核心路径与并发偏好设置)
        self.act_settings = QAction(get_icon("settings", "#38bdf8", 18), t("sys_settings"), self)
        self.act_settings.setToolTip(t("tip_sys_settings"))
        self.act_settings.triggered.connect(lambda: self._action_settings(0))
        self.toolbar.addAction(self.act_settings)

        self.toolbar.addSeparator()

        # 主题皮肤与背景壁纸
        self.btn_theme = QToolButton(self)
        self.btn_theme.setIcon(get_icon("palette", "#38bdf8", 18))
        self.btn_theme.setIconSize(QSize(18, 18))
        self.btn_theme.setText(t("theme_bg"))
        self.btn_theme.setToolTip(t("tip_theme_bg"))
        self.btn_theme.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.btn_theme.setPopupMode(QToolButton.InstantPopup)
        self.btn_theme.setMenu(self._create_theme_menu())
        self.toolbar.addWidget(self.btn_theme)

        # 界面多语言切换 (10国主流语言)
        self.btn_lang = QToolButton(self)
        self.btn_lang.setIcon(get_icon("globe", "#38bdf8", 18))
        self.btn_lang.setIconSize(QSize(18, 18))
        self.btn_lang.setText(t("language"))
        self.btn_lang.setToolTip(t("tip_language"))
        self.btn_lang.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.btn_lang.setPopupMode(QToolButton.InstantPopup)
        self.btn_lang.setMenu(self._create_language_menu())
        self.toolbar.addWidget(self.btn_lang)

        # 搜索框
        spacer = QWidget()
        spacer.setFixedWidth(8)
        self.toolbar.addWidget(spacer)

        self.search_edit = QLineEdit()
        self.search_edit.setObjectName("toolbarSearchEdit")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.setPlaceholderText(t("search_placeholder"))
        self.search_edit.setFixedWidth(175)
        self.search_edit.textChanged.connect(self._on_search_text_changed)
        self.toolbar.addWidget(self.search_edit)

        # 初始根据窗口宽度自适应工具栏
        self._adapt_toolbar()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._adapt_toolbar(event.size().width())
        QTimer.singleShot(0, self._fit_title_column_to_viewport)

    def _adapt_toolbar(self, width=None):
        if not hasattr(self, "toolbar") or not self.toolbar:
            return
        if width is None:
            width = self.width()

        is_compact = width < 1280
        is_small = width < 1050
        is_ultra = width < 850

        # 1. 动态调节搜索框宽度，为操作按钮留出充足横向空间
        if is_ultra:
            self.search_edit.setFixedWidth(75)
        elif is_small:
            self.search_edit.setFixedWidth(90)
        elif is_compact:
            self.search_edit.setFixedWidth(120)
        else:
            self.search_edit.setFixedWidth(160)

        # 2. 现代专业下载器工具栏自适应策略:
        # 小窗模式 (< 1050px) 下工具栏全局切换为纯图标呈现，收拢至 ~500px，在 800px 窗口下永不折叠
        self.toolbar.setToolButtonStyle(Qt.ToolButtonIconOnly if is_small else Qt.ToolButtonTextBesideIcon)

        secondary_acts = [
            self.act_start, self.act_pause, self.act_delete,
            self.act_open_dir, self.act_proxy, self.act_settings
        ]
        for act in secondary_acts:
            btn = self.toolbar.widgetForAction(act)
            if btn and isinstance(btn, QToolButton):
                btn.setToolButtonStyle(Qt.ToolButtonIconOnly)

        if hasattr(self, "btn_more_tools") and self.btn_more_tools:
            self.btn_more_tools.setToolButtonStyle(Qt.ToolButtonIconOnly)
        if hasattr(self, "btn_theme") and self.btn_theme:
            self.btn_theme.setToolButtonStyle(Qt.ToolButtonIconOnly)
        if hasattr(self, "btn_lang") and self.btn_lang:
            self.btn_lang.setToolButtonStyle(Qt.ToolButtonIconOnly)

        # 3. 核心大按钮 (新建任务与视频提取):
        btn_new = self.toolbar.widgetForAction(self.act_new)
        if btn_new and isinstance(btn_new, QToolButton):
            btn_new.setToolButtonStyle(Qt.ToolButtonIconOnly if is_small else Qt.ToolButtonTextBesideIcon)

        btn_parser = self.toolbar.widgetForAction(self.act_parser)
        if btn_parser and isinstance(btn_parser, QToolButton):
            btn_parser.setToolButtonStyle(Qt.ToolButtonIconOnly if is_compact else Qt.ToolButtonTextBesideIcon)

    def _build_tree_nodes(self):
        self.tree.clear()

        # 分类大项
        cat_root = QTreeWidgetItem(self.tree, [t("tasks_cat")])
        cat_root.setIcon(0, get_icon("folder", "#71717a", 16))
        cat_root.setFlags(cat_root.flags() & ~Qt.ItemIsSelectable)
        cat_root.setExpanded(True)

        self.node_all = QTreeWidgetItem(cat_root, [t("all_tasks"), "all"])
        self.node_all.setIcon(0, get_icon("file", "#a1a1aa", 16))

        self.node_downloading = QTreeWidgetItem(cat_root, [t("downloading"), "downloading"])
        self.node_downloading.setIcon(0, get_icon("download", "#3875f6", 16))

        self.node_completed = QTreeWidgetItem(cat_root, [t("completed"), "completed"])
        self.node_completed.setIcon(0, get_icon("check", "#4ade80", 16))

        self.node_paused = QTreeWidgetItem(cat_root, [t("paused"), "paused"])
        self.node_paused.setIcon(0, get_icon("pause", "#a1a1aa", 16))

        self.node_error = QTreeWidgetItem(cat_root, [t("failed"), "error"])
        self.node_error.setIcon(0, get_icon("alert", "#f87171", 16))

        # 格式媒体大项
        type_root = QTreeWidgetItem(self.tree, [t("media_types")])
        type_root.setIcon(0, get_icon("toolbox", "#71717a", 16))
        type_root.setFlags(type_root.flags() & ~Qt.ItemIsSelectable)
        type_root.setExpanded(True)

        self.node_m3u8 = QTreeWidgetItem(type_root, [t("stream_media"), "m3u8"])
        self.node_m3u8.setIcon(0, get_icon("stream", "#a1a1aa", 16))

        self.node_video = QTreeWidgetItem(type_root, [t("video_files"), "video"])
        self.node_video.setIcon(0, get_icon("video", "#a1a1aa", 16))

        self.node_audio = QTreeWidgetItem(type_root, [t("audio_files"), "audio"])
        self.node_audio.setIcon(0, get_icon("audio", "#a1a1aa", 16))

        self.node_file = QTreeWidgetItem(type_root, [t("regular_files"), "file"])
        self.node_file.setIcon(0, get_icon("file", "#a1a1aa", 16))

        # 便捷工具大项
        tools_root = QTreeWidgetItem(self.tree, [t("common_tools")])
        tools_root.setIcon(0, get_icon("toolbox", "#71717a", 16))
        tools_root.setFlags(tools_root.flags() & ~Qt.ItemIsSelectable)
        tools_root.setExpanded(True)

        self.node_parser = QTreeWidgetItem(tools_root, [t("workbench"), "tool_parser"])
        self.node_parser.setIcon(0, get_icon("zap", "#a1a1aa", 16))

        self.node_batch = QTreeWidgetItem(tools_root, [t("batch_convert"), "tool_batch"])
        self.node_batch.setIcon(0, get_icon("refresh", "#a1a1aa", 16))

        self.node_ffmpeg = QTreeWidgetItem(tools_root, [t("ffmpeg_box"), "tool_ffmpeg"])
        self.node_ffmpeg.setIcon(0, get_icon("toolbox", "#a1a1aa", 16))

        self.tree.setCurrentItem(self.node_all)

    def _build_tray_menu(self):
        tray_menu = QMenu(self)
        act_show = QAction(t("tray_show"), tray_menu)
        act_show.triggered.connect(self._restore_and_activate)
        act_new = QAction(t("tray_new"), tray_menu)
        act_new.triggered.connect(self._action_new_task)
        act_clean = QAction(t("tray_clean"), tray_menu)
        act_clean.triggered.connect(self._action_clean_cache)
        act_ext = QAction(t("tray_ext"), tray_menu)
        act_ext.triggered.connect(self._action_extension_tutorial)
        act_ff = QAction(t("tray_ff"), tray_menu)
        act_ff.triggered.connect(self._action_ffmpeg_toolbox)
        act_quit = QAction(t("tray_quit"), tray_menu)
        act_quit.triggered.connect(self.quit_app)

        tray_menu.addAction(act_show)
        tray_menu.addAction(act_new)
        tray_menu.addAction(act_clean)
        tray_menu.addAction(act_ext)
        tray_menu.addAction(act_ff)
        tray_menu.addSeparator()
        tray_menu.addAction(act_quit)
        return tray_menu

    def _init_tray(self):
        # 严格保证全局仅创建一个 QSystemTrayIcon；语言刷新时只更新提示与菜单，防止托盘图标重复堆叠
        if hasattr(self, "tray") and self.tray is not None:
            self.tray.setToolTip(t("mw_tray_tip"))
            old_menu = self.tray.contextMenu()
            self.tray.setContextMenu(self._build_tray_menu())
            if old_menu is not None:
                old_menu.deleteLater()
            if not self.tray.isVisible():
                self.tray.show()
            return

        self.tray = QSystemTrayIcon(self)
        self.tray.setIcon(get_app_icon())
        self.tray.setToolTip(t("mw_tray_tip"))
        self.tray.setContextMenu(self._build_tray_menu())
        self.tray.activated.connect(self._on_tray_activated)
        self.tray.show()

    def _restore_and_activate(self):
        self.showNormal()
        self.activateWindow()
        self.raise_()

    def _on_tray_activated(self, reason):
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):
            self._restore_and_activate()

    def closeEvent(self, event):
        if getattr(self, "_hscroll_restored", False):
            self._save_hscroll_pos()
        if hasattr(self, "_col_save_timer") and self._col_save_timer.isActive():
            self._col_save_timer.stop()
            self._save_column_widths()
        if config.get("close_to_tray", True):
            event.ignore()
            if hasattr(self, 'floating_widget') and self.floating_widget:
                if hasattr(self.floating_widget, '_dashboard') and self.floating_widget._dashboard.isVisible():
                    self.floating_widget._dashboard.hide()
            if hasattr(self, '_active_notifiers'):
                for n in list(self._active_notifiers):
                    try:
                        n.close()
                    except Exception:
                        pass
                self._active_notifiers.clear()
            self.hide()
            if hasattr(self, 'tray') and self.tray.isVisible():
                self.tray.showMessage(
                    t("mw_tray_tip"),
                    t("mw_tray_hidden"),
                    QSystemTrayIcon.Information,
                    2000
                )
        else:
            event.accept()
            self.quit_app()

    def quit_app(self):
        """安全彻底退出应用，确保保存所有状态并释放端口"""
        try:
            if getattr(self, "_hscroll_restored", False):
                self._save_hscroll_pos()
            if hasattr(self, "_col_save_timer") and self._col_save_timer.isActive():
                self._col_save_timer.stop()
                self._save_column_widths()
        except Exception:
            pass
        try:
            if hasattr(self, 'floating_widget') and self.floating_widget:
                if hasattr(self.floating_widget, '_dashboard') and self.floating_widget._dashboard:
                    self.floating_widget._dashboard.close()
                self.floating_widget.close()
        except Exception:
            pass
        try:
            task_manager.stop_all()
        except Exception:
            pass
        try:
            local_server.stop()
        except Exception:
            pass
        try:
            if hasattr(self, "tray") and self.tray is not None:
                self.tray.hide()
                old_menu = self.tray.contextMenu()
                self.tray.setContextMenu(None)
                if old_menu is not None:
                    old_menu.deleteLater()
        except Exception:
            pass
        try:
            task_manager.save_tasks(immediate=True)
        except Exception:
            pass
        QApplication.instance().quit()

    def _connect_signals(self):
        task_manager.task_added.connect(self._on_task_added)
        task_manager.task_updated.connect(self._on_task_updated)
        task_manager.task_status_changed.connect(self._on_task_status_changed)
        task_manager.task_completed.connect(self._on_task_completed)
        task_manager.task_failed.connect(self._on_task_failed)
        task_manager.task_removed.connect(self._on_task_removed)

    def _update_ffmpeg_label(self):
        from catcatch_app.ui.styles import get_current_theme
        is_light = bool(get_current_theme().get("is_light"))
        ok, msg = is_ffmpeg_available()
        if ok:
            self.lbl_ffmpeg_status.setText(t("status_ffmpeg_ready"))
            self.lbl_ffmpeg_status.setStyleSheet(f"color: {'#16a34a' if is_light else '#4ade80'}; margin-left: 14px;")
        else:
            self.lbl_ffmpeg_status.setText(t("status_ffmpeg_not_ready"))
            self.lbl_ffmpeg_status.setStyleSheet(f"color: {'#dc2626' if is_light else '#f87171'}; margin-left: 14px;")

    def _update_nm3u8dl_label(self):
        from catcatch_app.ui.styles import get_current_theme
        is_light = bool(get_current_theme().get("is_light"))
        status = get_nm3u8dl_status()
        if status["found"]:
            eng = status["engine"] or "RE"
            self.btn_nm3u8dl_status.setText(t("status_nm3u8dl_ready", eng=eng))
            col_ok = "#16a34a" if is_light else "#4ade80"
            self.btn_nm3u8dl_status.setIcon(get_icon("check", col_ok, 14))
            self.btn_nm3u8dl_status.setStyleSheet(
                f"border: none; background: transparent; color: {col_ok}; font-weight: 500; margin-left: 14px; padding: 2px 6px; font-size: 12px;"
            )
            self.btn_nm3u8dl_status.setToolTip(t("mw_eng_tip", path=status["active_path"]))
        else:
            self.btn_nm3u8dl_status.setText(t("status_nm3u8dl_missing"))
            col_warn = "#d97706" if is_light else "#fbbf24"
            self.btn_nm3u8dl_status.setIcon(get_icon("info", col_warn, 14))
            self.btn_nm3u8dl_status.setStyleSheet(
                f"border: 1px solid #f59e0b; background: rgba(245, 158, 11, 0.15); color: {col_warn}; font-weight: 600; border-radius: 4px; margin-left: 14px; padding: 2px 8px; font-size: 12px;"
            )
            self.btn_nm3u8dl_status.setToolTip(t("mw_eng_missing_tip"))

    def _on_nm3u8dl_status_clicked(self):
        status = get_nm3u8dl_status()
        if not status["found"]:
            self._show_nm3u8dl_download_dialog(status)
        else:
            self._action_settings(0)

    def _show_nm3u8dl_download_dialog(self, status=None):
        if status is None:
            status = get_nm3u8dl_status()
        from catcatch_app.ui.styles import get_current_theme
        th = get_current_theme()
        dlg = QDialog(self)
        dlg.setWindowTitle(t("mw_eng_guide_title"))
        dlg.setWindowIcon(get_app_icon())
        dlg.setFixedWidth(560)
        l = QVBoxLayout(dlg)
        l.setSpacing(12)

        t_lbl = QLabel(t("mw_eng_guide_hdr"))
        t_lbl.setStyleSheet("font-size: 15px; font-weight: 700; color: #f59e0b;")
        l.addWidget(t_lbl)

        d_lbl = QLabel(t("mw_eng_guide_desc"))
        d_lbl.setWordWrap(True)
        d_lbl.setStyleSheet(f"color: {th['text_muted']}; font-size: 12px; line-height: 1.5;")
        l.addWidget(d_lbl)

        btn_row = QHBoxLayout()
        btn_github = QPushButton(t("mw_eng_dl_github"))
        btn_github.setIcon(get_icon("globe", th["accent_text"], 16))
        btn_github.setProperty("class", "primary")
        btn_github.clicked.connect(lambda: webbrowser.open(NM3U8DL_RE_DOWNLOAD_URL))
        btn_row.addWidget(btn_github)

        btn_mirror = QPushButton(t("mw_eng_dl_mirror"))
        btn_mirror.setIcon(get_icon("zap", th["accent"], 16))
        btn_mirror.clicked.connect(lambda: webbrowser.open(status.get("mirror_url", NM3U8DL_RE_DOWNLOAD_URL)))
        btn_row.addWidget(btn_mirror)
        l.addLayout(btn_row)

        action_box = QHBoxLayout()
        btn_pick = QPushButton(t("mw_eng_browse_exe"))
        btn_pick.setIcon(get_icon("folder", th["text_main"], 16))
        
        def _pick_file():
            f, _ = QFileDialog.getOpenFileName(dlg, t("mw_eng_select_exe"), os.getcwd(), t("st_re_filter"))
            if f and os.path.exists(f):
                if "RE" in os.path.basename(f).upper():
                    config.set("re_cli_path", f)
                    config.set("stream_engine", "RE")
                else:
                    config.set("v3_cli_path", f)
                    config.set("stream_engine", "V3")
                self._update_nm3u8dl_label()
                QMessageBox.information(dlg, t("mw_success"), t("mw_eng_set_ok", path=f))
                dlg.accept()

        btn_pick.clicked.connect(_pick_file)
        action_box.addWidget(btn_pick)

        btn_scan = QPushButton(t("mw_eng_rescan"))
        btn_scan.setIcon(get_icon("refresh", th["text_main"], 16))
        def _do_rescan():
            new_st = config.rescan_tools()
            self._update_nm3u8dl_label()
            if new_st["found"]:
                QMessageBox.information(dlg, t("st_scan_ok_title"), t("mw_eng_scan_ok", path=new_st["active_path"]))
                dlg.accept()
            else:
                QMessageBox.warning(dlg, t("mw_not_found"), t("mw_eng_scan_fail"))

        btn_scan.clicked.connect(_do_rescan)
        action_box.addWidget(btn_scan)
        l.addLayout(action_box)

        btn_close = QPushButton(t("mw_eng_later"))
        btn_close.clicked.connect(dlg.reject)
        l.addWidget(btn_close)

        dlg.exec_()

    def _update_proxy_label(self):
        mode = config.get("proxy_mode", "none")
        if mode == "none":
            self.btn_proxy_status.setText(t("status_proxy_direct"))
        elif mode == "system":
            self.btn_proxy_status.setText(t("status_proxy_system"))
        else:
            active_p = config.get_effective_proxy(validate=False)
            self.btn_proxy_status.setText(t("status_proxy_custom", proxy=active_p if active_p else t("status_proxy_direct")))

    def _on_tree_item_clicked(self, item, col):
        code = item.text(1)
        if not code:
            return
        if code == "tool_parser":
            self._action_open_video_parser()
            return
        elif code == "tool_batch":
            self._action_batch_convert()
            return
        elif code == "tool_ffmpeg":
            self._action_ffmpeg_toolbox()
            return
        self.current_category = code
        self.refresh_table()

    def _on_search_text_changed(self, text):
        self.search_keyword = text.strip().lower()
        self.refresh_table()

    def _filter_task(self, t):
        status = t.get("status")
        media = t.get("media_type")

        if self.current_category == "all":
            pass
        elif self.current_category in ["downloading", "completed", "paused", "error"]:
            if status != self.current_category:
                return False
        elif self.current_category in ["m3u8", "video", "audio", "file"]:
            if self.current_category in ["m3u8", "video"] and media in ("bili_dash", "dual_dash"):
                pass
            elif self.current_category == "file" and media == "image":
                pass
            elif media != self.current_category:
                return False

        if self.search_keyword:
            name = (t.get("title") or "").lower()
            url = (t.get("url") or "").lower()
            if self.search_keyword not in name and self.search_keyword not in url:
                return False

        return True

    def refresh_table(self):
        # 智能防抖合并 16ms 内的高频刷新，避免连续操作阻塞界面导致按钮卡顿
        if not hasattr(self, "_refresh_timer"):
            self._refresh_timer = QTimer(self)
            self._refresh_timer.setSingleShot(True)
            self._refresh_timer.timeout.connect(self._do_refresh_table)
        if not self._refresh_timer.isActive():
            self._refresh_timer.start(16)

    def _do_refresh_table(self):
        tasks = task_manager.get_all_tasks()
        filtered = [t for t in tasks if self._filter_task(t)]

        self.table.setUpdatesEnabled(False)
        try:
            cur_count = self.table.rowCount()
            new_count = len(filtered)
            if cur_count != new_count:
                self.table.setRowCount(new_count)
            for row, t in enumerate(filtered):
                self._render_row(row, t)
        finally:
            self.table.setUpdatesEnabled(True)
            self._update_batch_selection_label()

    def _set_cell_item(self, row, col, text, color=None, font=None, align=None, tooltip=None, role_data=None, checkable=False, checked=False):
        item = self.table.item(row, col)
        if item is None:
            item = QTableWidgetItem()
            self.table.setItem(row, col, item)
        self.table.blockSignals(True)
        try:
            item.setText(str(text))
            if col == 1:
                item.setFlags(Qt.ItemIsSelectable | Qt.ItemIsEnabled | Qt.ItemIsEditable)
            elif checkable:
                item.setFlags(Qt.ItemIsSelectable | Qt.ItemIsEnabled | Qt.ItemIsUserCheckable)
                item.setCheckState(Qt.Checked if checked else Qt.Unchecked)
            else:
                item.setFlags(Qt.ItemIsSelectable | Qt.ItemIsEnabled)
            if color is not None:
                item.setForeground(color)
            if font is not None:
                item.setFont(font)
            if align is not None:
                item.setTextAlignment(align)
            if tooltip is not None:
                item.setToolTip(tooltip)
            if role_data is not None:
                item.setData(Qt.UserRole, role_data)
        finally:
            self.table.blockSignals(False)
        return item

    def _render_row(self, row, t_task):
        cur_theme = THEMES.get(config.get("theme", "dark"), THEMES["dark"])
        is_light = cur_theme.get("is_light", False)
        text_col = QColor(cur_theme.get("text", "#f8fafc"))
        text_sec_col = QColor(cur_theme.get("text_secondary", "#cbd5e1"))

        # 0. 序号 + 批量勾选框
        self._set_cell_item(
            row, 0, str(row + 1), color=text_sec_col, align=Qt.AlignCenter,
            role_data=t_task["id"], checkable=True, checked=(t_task["id"] in self._checked_task_ids)
        )

        # 1. 任务名称
        title = t_task.get("title") or t_task.get("save_name") or t("mw_unnamed")
        self._set_cell_item(row, 1, title, color=text_col, tooltip=t_task.get("url", ""))

        # 2. 规格/分辨率
        res = t_task.get("resolution", "")
        res_text = res if res else "-"
        res_color = text_sec_col
        res_font = None
        if "4K" in res or "2160" in res:
            res_color = QColor("#f43f5e")
            res_font = get_standard_font(9, bold=True)
        elif "1080" in res:
            res_color = QColor("#a855f7" if not is_light else "#7c3aed")
            res_font = get_standard_font(9, bold=True)
        elif "720" in res:
            res_color = QColor("#38bdf8" if not is_light else "#0284c7")
        self._set_cell_item(row, 2, res_text, color=res_color, font=res_font, align=Qt.AlignCenter)

        # 3. 视频时长
        dur = t_task.get("duration", "")
        self._set_cell_item(row, 3, dur if dur else "-", color=text_sec_col, align=Qt.AlignCenter)

        # 4. 类型：已完成时优先显示真实输出文件扩展名（如 MP4/MKV/MP3），避免显示截断的 [M...
        out_f = t_task.get("output_file") or ""
        out_ext = os.path.splitext(out_f)[1].lstrip(".").upper() if out_f else ""
        raw_mtype = (t_task.get("media_type") or t_task.get("format") or "file").upper()
        if t_task.get("status") == "completed" and out_ext:
            mtype_disp = out_ext
        elif raw_mtype in ("BILI_DASH", "DUAL_DASH", "DASH"):
            mtype_disp = t("mw_type_dual")
        elif raw_mtype == "VIDEO":
            mtype_disp = (t_task.get("target_format") or t_task.get("format") or "MP4").upper()
        else:
            mtype_disp = raw_mtype

        type_col = text_sec_col
        if mtype_disp == "M3U8":
            type_col = QColor("#a78bfa" if not is_light else "#5B21B6")
        elif mtype_disp in ("VIDEO", "MP4", "MKV", "MOV", "TS", "FLV"):
            type_col = QColor("#3875f6" if not is_light else "#28594B")
        elif raw_mtype in ("BILI_DASH", "DUAL_DASH", "DASH"):
            type_col = QColor("#ec4899" if not is_light else "#28594B")
        elif mtype_disp in ("AUDIO", "MP3", "M4A", "FLAC", "WAV"):
            type_col = QColor("#34d399" if not is_light else "#15803D")
        self._set_cell_item(row, 4, mtype_disp, color=type_col, align=Qt.AlignCenter)

        # 5. 文件大小
        tot = t_task.get("total_bytes", 0)
        cur = t_task.get("downloaded_bytes", 0)
        cur_p = t_task.get("cur_parts", 0)
        tot_p = t_task.get("tot_parts", 0)
        st_val = t_task.get("status", "waiting")

        if st_val == "downloading" and cur > 0:
            p_info = f" ({cur_p}/{tot_p})" if tot_p > 0 else ""
            if tot > cur:
                size_str = f"{format_size(cur)} / ~{format_size(tot)}{p_info}"
            else:
                size_str = f"{format_size(cur)}{p_info}"
        elif tot > 0:
            size_str = format_size(tot)
        else:
            size_str = t("st_unknown")
        self._set_cell_item(row, 5, size_str, color=text_col, align=Qt.AlignRight | Qt.AlignVCenter)

        # 6. 下载进度条
        prog = float(t_task.get("progress", 0.0))
        pbar = self.table.cellWidget(row, 6)
        if not pbar or not isinstance(pbar, QProgressBar):
            pbar = QProgressBar()
            pbar.setRange(0, 100)
            pbar.setTextVisible(True)
            self.table.setCellWidget(row, 6, pbar)
        pbar.setValue(int(prog))
        pbar.setFormat(f"{prog:.1f}%")

        # 7. 实时下载速度 (非活跃下载状态时展示标准占位符，避免在多语言下与状态列冗余冲突)
        spd_str = t_task.get("speed", "")
        st_val = t_task.get("status", "waiting")
        if st_val in ["completed", "paused", "waiting"] or spd_str in ["完成", "Completed", "Done", "已暂停", "Paused", t("mw_st_completed"), t("mw_st_paused")]:
            spd_str = "--"
        elif st_val == "error" or spd_str in ["失败", "Failed", "Error", t("mw_st_failed")]:
            spd_str = t("st_failed")
        self._set_cell_item(row, 7, spd_str, color=QColor("#38bdf8" if not is_light else "#0284c7") if st_val == "downloading" else text_sec_col, align=Qt.AlignRight | Qt.AlignVCenter)

        # 8. 剩余时间
        self._set_cell_item(row, 8, t_task.get("eta", ""), color=text_sec_col, align=Qt.AlignCenter)

        # 9. 状态
        status = t_task.get("status", "waiting")
        if is_light:
            status_map = {
                "waiting": (t("st_waiting"), "#d97706"),
                "downloading": (t("st_downloading"), "#2563eb"),
                "paused": (t("st_paused"), "#64748b"),
                "completed": (t("st_completed"), "#16a34a"),
                "error": (t("st_failed"), "#dc2626")
            }
        else:
            status_map = {
                "waiting": (t("st_waiting"), "#fbbf24"),
                "downloading": (t("st_downloading"), "#38bdf8"),
                "paused": (t("st_paused"), "#94a3b8"),
                "completed": (t("st_completed"), "#4ade80"),
                "error": (t("st_failed"), "#f87171")
            }
        text_status, color_status = status_map.get(status, (status, "#f8fafc" if not is_light else "#0f172a"))

        tip = ""
        if t_task.get("verification_required"):
            text_status = t("mw_st_verify")
            color_status = "#d97706" if is_light else "#f59e0b"
            tip = t("mw_verify_tip")
            self._set_cell_item(row, 9, text_status, color=QColor(color_status), align=Qt.AlignCenter, tooltip=tip)
        else:
            if status == "error":
                err_title = t_task.get("error_reason") or t_task.get("error_msg") or t("mw_err_default")
                err_hint = t_task.get("error_hint", "")
                tip = f"{t('mw_err_reason_hdr')}\n{err_title}"
                if err_hint:
                    tip += f"\n\n{t('mw_err_hint_hdr')}\n{err_hint}"
                tip += "\n\n" + t("mw_err_log_tip")
            self._set_cell_item(row, 9, text_status, color=QColor(color_status), align=Qt.AlignCenter, tooltip=tip)

        # 10. 添加时间
        self._set_cell_item(row, 10, t_task.get("created_at", ""), color=text_sec_col, align=Qt.AlignCenter)

    def _find_row_by_task_id(self, task_id):
        for r in range(self.table.rowCount()):
            it = self.table.item(r, 0)
            if it and it.data(Qt.UserRole) == task_id:
                return r
        return -1

    def _get_selected_task_ids(self):
        # 优先采用批量勾选的任务；若未勾选，则回退采用当前高亮选中的表格行
        checked_ids = []
        visible_ids = []
        for r in range(self.table.rowCount()):
            it = self.table.item(r, 0)
            if it:
                tid = it.data(Qt.UserRole)
                if tid:
                    visible_ids.append(tid)
                    if it.checkState() == Qt.Checked:
                        checked_ids.append(tid)
        if checked_ids:
            return checked_ids

        selected_rows = set()
        for idx in self.table.selectedIndexes():
            selected_rows.add(idx.row())
        ids = []
        for r in sorted(selected_rows):
            it = self.table.item(r, 0)
            if it and it.data(Qt.UserRole):
                ids.append(it.data(Qt.UserRole))
        return ids

    def _fit_title_column_to_viewport(self):
        """窗口变宽时自动拉宽「任务名称」列填满右侧空白；窗口变窄时保持用户设定宽度并保留横向滚动条。"""
        if not hasattr(self, "table") or not self.table:
            return
        vp_w = self.table.viewport().width()
        if vp_w <= 0:
            return
        others_w = sum(
            self.table.columnWidth(c)
            for c in range(self.table.columnCount())
            if c != 1
        )
        base_title_w = max(40, int(getattr(self, "_user_title_col_width", 320)))
        desired_w = max(base_title_w, vp_w - others_w)
        if self.table.columnWidth(1) != desired_w:
            self._fitting_title_col = True
            try:
                self.table.setColumnWidth(1, desired_w)
            finally:
                self._fitting_title_col = False

    def _on_column_resized(self, logical_index, old_size, new_size):
        if getattr(self, "_restoring_col_widths", False) or getattr(self, "_fitting_title_col", False):
            return
        if logical_index == 1:
            self._user_title_col_width = max(40, int(new_size))
        else:
            QTimer.singleShot(0, self._fit_title_column_to_viewport)
        if hasattr(self, "_col_save_timer"):
            self._col_save_timer.start(300)

    def _save_column_widths(self):
        if not hasattr(self, "table") or not self.table:
            return
        widths = {}
        for col in range(self.table.columnCount()):
            if col == 1:
                w = max(40, int(getattr(self, "_user_title_col_width", self.table.columnWidth(1))))
            else:
                w = int(self.table.columnWidth(col))
            if w >= 40:
                widths[str(col)] = w
        if widths:
            config.set("table_column_widths", widths)

    def _on_hscroll_changed(self, value):
        if not getattr(self, "_hscroll_restored", False):
            return
        if hasattr(self, "_hscroll_save_timer"):
            self._hscroll_save_timer.start(250)

    def _save_hscroll_pos(self):
        if not hasattr(self, "table") or not self.table:
            return
        try:
            pos = max(0, int(self.table.horizontalScrollBar().value()))
            config.set("table_hscroll_pos", pos)
        except Exception:
            pass

    def _restore_hscroll_pos(self):
        if not hasattr(self, "table") or not self.table:
            return
        try:
            hsb = self.table.horizontalScrollBar()
            saved = int(config.get("table_hscroll_pos", 0) or 0)
            self._fit_title_column_to_viewport()
            if saved > 0:
                self.table.updateGeometries()
                hsb.setValue(min(saved, max(0, hsb.maximum())))
        except Exception:
            pass
        finally:
            self._hscroll_restored = True

    def _on_header_section_clicked(self, col):
        if col == 0:
            row_total = self.table.rowCount()
            all_checked = row_total > 0 and all(
                self.table.item(r, 0) and self.table.item(r, 0).checkState() == Qt.Checked
                for r in range(row_total)
            )
            self._on_batch_select_all_clicked(not all_checked)
        elif col == 9:
            self._action_patrol_now()

    def _update_batch_selection_label(self):
        return

    def _on_batch_select_all_clicked(self, checked):
        self.table.blockSignals(True)
        try:
            for r in range(self.table.rowCount()):
                it = self.table.item(r, 0)
                if it:
                    tid = it.data(Qt.UserRole)
                    it.setCheckState(Qt.Checked if checked else Qt.Unchecked)
                    if tid:
                        if checked:
                            self._checked_task_ids.add(tid)
                        else:
                            self._checked_task_ids.discard(tid)
        finally:
            self.table.blockSignals(False)

    def _action_patrol_now(self):
        res = task_manager.run_patrol(force_cleanup=True)
        self.refresh_table()
        self.statusBar().showMessage(
            t("mw_patrol_done", fixed=res.get("fixed", 0), cleaned=res.get("cleaned", 0), kicked=res.get("kicked", 0)),
            5000
        )

    def _action_batch_settings(self):
        ids = self._get_selected_task_ids()
        dlg = QDialog(self)
        dlg.setWindowTitle(t("mw_batch_dlg_title_sel", count=len(ids)) if ids else t("mw_batch_dlg_title_all"))
        dlg.setMinimumWidth(460)
        layout = QVBoxLayout(dlg)
        layout.setSpacing(12)

        scope_lbl = QLabel(
            t("mw_batch_scope_sel", count=len(ids))
            if ids else
            t("mw_batch_scope_all")
        )
        scope_lbl.setWordWrap(True)
        layout.addWidget(scope_lbl)

        form = QFormLayout()
        form.setSpacing(10)

        sp_concurrent = QSpinBox()
        sp_concurrent.setRange(1, 10)
        sp_concurrent.setValue(int(config.get("max_concurrent_tasks", 3)))
        form.addRow(t("mw_batch_concurrent"), sp_concurrent)

        chk_threads = QCheckBox(t("mw_batch_chk_threads"))
        sp_threads = QSpinBox()
        sp_threads.setRange(1, 32)
        sp_threads.setValue(int(config.get("max_threads_per_task", 16)))
        sp_threads.setEnabled(False)
        chk_threads.toggled.connect(sp_threads.setEnabled)
        th_row = QHBoxLayout()
        th_row.addWidget(chk_threads)
        th_row.addWidget(sp_threads)
        form.addRow(t("mw_batch_threads"), th_row)

        chk_proxy = QCheckBox(t("mw_batch_chk_proxy"))
        cb_proxy = QComboBox()
        cb_proxy.addItem(t("mw_ctx_proxy_follow"), "GLOBAL")
        cb_proxy.addItem(t("cfg_proxy_direct"), "DIRECT")
        for p in config.get_proxies_list():
            cb_proxy.addItem(f"{p.get('name', t('nt_proxy'))} ({p.get('url', '')})", p.get("url", ""))
        cb_proxy.setEnabled(False)
        chk_proxy.toggled.connect(cb_proxy.setEnabled)
        px_row = QHBoxLayout()
        px_row.addWidget(chk_proxy)
        px_row.addWidget(cb_proxy, 1)
        form.addRow(t("mw_batch_proxy"), px_row)

        chk_dir = QCheckBox(t("mw_batch_chk_dir"))
        ed_dir = QLineEdit(config.get("save_dir"))
        ed_dir.setEnabled(False)
        btn_browse = QPushButton(t("browse"))
        btn_browse.setEnabled(False)
        def _pick_dir():
            d = QFileDialog.getExistingDirectory(dlg, t("mw_batch_dir_dlg"), ed_dir.text() or config.get("save_dir"))
            if d:
                ed_dir.setText(d)
        btn_browse.clicked.connect(_pick_dir)
        def _toggle_dir(en):
            ed_dir.setEnabled(en)
            btn_browse.setEnabled(en)
        chk_dir.toggled.connect(_toggle_dir)
        dir_row = QHBoxLayout()
        dir_row.addWidget(ed_dir, 1)
        dir_row.addWidget(btn_browse)
        form.addRow(chk_dir, dir_row)

        layout.addLayout(form)

        chk_auto_mp4 = QCheckBox(t("mw_batch_auto_mp4"))
        chk_auto_mp4.setChecked(bool(config.get("auto_convert_mp4", True)))
        layout.addWidget(chk_auto_mp4)

        chk_restart = QCheckBox(t("mw_batch_restart"))
        chk_restart.setChecked(True)
        layout.addWidget(chk_restart)

        btns = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        btns.button(QDialogButtonBox.Ok).setText(t("mw_batch_apply"))
        btns.button(QDialogButtonBox.Cancel).setText(t("cancel"))
        btns.accepted.connect(dlg.accept)
        btns.rejected.connect(dlg.reject)
        layout.addWidget(btns)

        if dlg.exec_() != QDialog.Accepted:
            return

        config.set("max_concurrent_tasks", sp_concurrent.value())
        config.set("auto_convert_mp4", chk_auto_mp4.isChecked())

        updates = {}
        if chk_threads.isChecked():
            updates["thread_count"] = sp_threads.value()
            config.set("max_threads_per_task", sp_threads.value())
        if chk_proxy.isChecked():
            updates["proxy"] = cb_proxy.currentData()
        if chk_dir.isChecked() and ed_dir.text().strip():
            os.makedirs(ed_dir.text().strip(), exist_ok=True)
            updates["save_dir"] = ed_dir.text().strip()

        target_ids = ids if ids else [
            t_item["id"] for t_item in task_manager.get_all_tasks()
            if t_item.get("status") != "completed"
        ]
        updated_cnt = 0
        if updates and target_ids:
            updated_cnt = task_manager.batch_update_tasks(
                target_ids, updates, restart_active=chk_restart.isChecked()
            )
        task_manager._schedule_next()
        self.refresh_table()
        self.statusBar().showMessage(
            t("mw_batch_applied", conc=sp_concurrent.value(), count=updated_cnt),
            4500
        )

    def _on_task_added(self, task):
        self.refresh_table()

    def _on_task_updated(self, task_id, task):
        row = self._find_row_by_task_id(task_id)
        if row >= 0:
            # 6: 进度条（仅在值变化时更新，避免无意义的 Qt 重绘阻塞主线程）
            pbar = self.table.cellWidget(row, 6)
            if pbar:
                prog = float(task.get("progress", 0.0))
                int_prog = int(prog)
                fmt_prog = f"{prog:.1f}%"
                if pbar.value() != int_prog:
                    pbar.setValue(int_prog)
                if pbar.format() != fmt_prog:
                    pbar.setFormat(fmt_prog)
            
            # 7: 实时速度
            it_spd = self.table.item(row, 7)
            if it_spd:
                spd_val = task.get("speed", "")
                st_val = task.get("status", "waiting")
                if st_val in ["completed", "paused", "waiting"] or spd_val in ["完成", "Completed", "Done", "已暂停", "Paused", t("mw_st_completed"), t("mw_st_paused")]:
                    spd_val = "--"
                elif st_val == "error" or spd_val in ["失败", "Failed", "Error", t("mw_st_failed")]:
                    spd_val = t("st_failed")
                if it_spd.text() != spd_val:
                    it_spd.setText(spd_val)
            
            # 8: 剩余时间
            it_eta = self.table.item(row, 8)
            if it_eta:
                eta_val = task.get("eta", "")
                if it_eta.text() != eta_val:
                    it_eta.setText(eta_val)

            # 5: 文件大小
            tot = task.get("total_bytes", 0)
            cur = task.get("downloaded_bytes", 0)
            cur_p = task.get("cur_parts", 0)
            tot_p = task.get("tot_parts", 0)
            it_sz = self.table.item(row, 5)
            if it_sz:
                st_val = task.get("status", "waiting")
                new_sz = None
                if st_val == "downloading" and cur > 0:
                    p_info = f" ({cur_p}/{tot_p})" if tot_p > 0 else ""
                    if tot > cur:
                        new_sz = f"{format_size(cur)} / ~{format_size(tot)}{p_info}"
                    else:
                        new_sz = f"{format_size(cur)}{p_info}"
                elif tot > 0:
                    new_sz = format_size(tot)
                if new_sz is not None and it_sz.text() != new_sz:
                    it_sz.setText(new_sz)

            # 2: 规格/分辨率
            res = task.get("resolution", "")
            if res:
                it_res = self.table.item(row, 2)
                if it_res and it_res.text() in ["-", ""]:
                    it_res.setText(res)
                    from catcatch_app.ui.styles import get_standard_font
                    if "4K" in res or "2160" in res:
                        it_res.setForeground(QColor("#f43f5e"))
                        it_res.setFont(get_standard_font(9, bold=True))
                    elif "1080" in res:
                        it_res.setForeground(QColor("#a855f7"))
                        it_res.setFont(get_standard_font(9, bold=True))
                    elif "720" in res:
                        it_res.setForeground(QColor("#38bdf8"))

            # 3: 视频时长
            dur = task.get("duration", "")
            if dur:
                it_dur = self.table.item(row, 3)
                if it_dur and it_dur.text() in ["-", ""]:
                    it_dur.setText(dur)

    def _on_task_status_changed(self, task_id, new_status):
        self.refresh_table()

    def _on_task_completed(self, task_id, output_path):
        self.refresh_table()
        task = task_manager.get_task(task_id)
        title = task.get("title") if task else t("mw_unnamed")

        if config.get("notify_on_complete", True):
            self.tray.showMessage(
                t("mw_notify_ok"),
                t("mw_notify_ok_msg", title=title),
                QSystemTrayIcon.Information,
                4000
            )

            # 屏幕右下角现代化桌面弹窗提醒
            if task:
                try:
                    notifier = DownloadNotifyDialog(task, is_success=True, parent=self)
                    self._active_notifiers.append(notifier)
                    notifier.show()
                except Exception as e:
                    print(f"[Notifier] 弹窗展示异常: {e}")

        # 检查是否全部下载完成并触发计划关机
        if hasattr(self, "chk_auto_shutdown") and self.chk_auto_shutdown.isChecked():
            all_ts = task_manager.get_all_tasks()
            active_or_waiting = [t for t in all_ts if t.get("status") in ["downloading", "waiting"]]
            if not active_or_waiting:
                try:
                    sd = ShutdownDialog(self)
                    sd.exec_()
                except Exception as e:
                    print(f"[AutoShutdown] 触发异常: {e}")

    def _on_task_failed(self, task_id, error_msg):
        self.refresh_table()
        task = task_manager.get_task(task_id)
        title = task.get("title") if task else t("mw_unnamed")
        err_reason = task.get("error_reason") or error_msg or t("mw_err_default")

        if config.get("notify_on_error", True):
            self.tray.showMessage(
                t("mw_notify_fail"),
                t("mw_notify_fail_msg", title=title, err=err_reason),
                QSystemTrayIcon.Warning,
                5000
            )

            # 屏幕右下角现代化桌面弹窗提醒
            if task:
                try:
                    notifier = DownloadNotifyDialog(task, is_success=False, parent=self)
                    self._active_notifiers.append(notifier)
                    notifier.show()
                except Exception as e:
                    print(f"[Notifier] 弹窗展示异常: {e}")

    def _on_task_removed(self, task_id):
        self.refresh_table()

    def _update_status_stats(self):
        tasks = task_manager.get_all_tasks()
        total_tasks = len(tasks)
        downloading_tasks = [t for t in tasks if t["status"] == "downloading"]
        active_count = len(downloading_tasks)
        completed_count = sum(1 for t in tasks if t["status"] == "completed")

        self.lbl_stats.setText(t("status_stats", total=total_tasks, downloading=active_count, completed=completed_count))

        total_speed_bytes = sum(parse_speed_to_bytes(t.get("speed", "")) for t in downloading_tasks)
        if total_speed_bytes > 0:
            sp_display = t("status_total_speed", speed=f"{format_size(total_speed_bytes)}/s")
            self.lbl_global_speed.setText(sp_display)
        else:
            speeds = [t.get("speed", "") for t in downloading_tasks if t.get("speed")]
            if speeds:
                sp_display = t("status_total_speed", speed=' + '.join(speeds[:2]))
                self.lbl_global_speed.setText(sp_display)
            else:
                sp_display = "0.00 KB/s"
                self.lbl_global_speed.setText("0.00 KB/s")

        # 同步悬浮窗实时网速与任务统计
        if hasattr(self, "floating_widget") and self.floating_widget.isVisible():
            prefix = t("status_total_speed", speed="").strip()
            clean_sp = sp_display.replace(prefix, "").strip(": ").strip()
            self.floating_widget.update_stats(clean_sp, active_count, total_tasks)

    def _show_context_menu(self, pos):
        ids = self._get_selected_task_ids()
        if not ids:
            return

        menu = QMenu(self)
        if len(ids) > 1:
            hdr_act = menu.addAction(t("mw_ctx_sel_hint", count=len(ids)))
            hdr_act.setEnabled(False)
            menu.addSeparator()

        act_run = menu.addAction(get_icon("play", "#3875f6", 14), t("ctx_start"))
        act_run.triggered.connect(self._action_start_selected)

        act_pau = menu.addAction(get_icon("pause", "#d4d4d8", 14), t("ctx_pause"))
        act_pau.triggered.connect(self._action_pause_selected)

        act_task_set = menu.addAction(get_icon("settings", "#d4d4d8", 14), t("mw_ctx_settings_all") if len(ids) <= 1 else t("mw_ctx_settings_sel", count=len(ids)))
        act_task_set.triggered.connect(self._action_batch_settings)

        act_break = menu.addAction(get_icon("zap", "#f59e0b", 14), t("ctx_break_throttle", default=t("mw_ctx_break_throttle")))
        act_break.triggered.connect(self._action_break_throttle_selected)

        act_verify = menu.addAction(get_icon("globe", "#f59e0b", 14), t("mw_ctx_verify"))
        act_verify.triggered.connect(self._action_open_browser_verification_for_selected)

        if len(ids) == 1:
            act_detail = menu.addAction(get_icon("info", "#38bdf8", 14), "任务详情与编辑 (名称/代理/格式/补分片/去广告)")
            act_detail.triggered.connect(self._action_open_task_detail)

            act_series = menu.addAction(get_icon("zap", "#a855f7", 14), t("mw_ctx_series"))
            act_series.triggered.connect(self._action_crawl_series_for_selected)

            act_rename = menu.addAction(get_icon("edit", "#38bdf8", 14), t("ctx_rename", default=t("mw_ctx_rename")))
            act_rename.triggered.connect(self._action_rename_selected)

        act_tok_menu = menu.addMenu(get_icon("zap", "#f59e0b", 14), "令牌刷新开关 (当前任务)")
        act_tok_glob = act_tok_menu.addAction("跟随全局设置 (默认开启)")
        act_tok_glob.triggered.connect(lambda: self._set_token_refresh_for_selected(ids, None))
        act_tok_on = act_tok_menu.addAction("强制开启此任务令牌刷新")
        act_tok_on.triggered.connect(lambda: self._set_token_refresh_for_selected(ids, True))
        act_tok_off = act_tok_menu.addAction("关闭此任务令牌刷新")
        act_tok_off.triggered.connect(lambda: self._set_token_refresh_for_selected(ids, False))

        menu.addSeparator()
        act_sel_all = menu.addAction(get_icon("check", "#d4d4d8", 14), t("mw_ctx_sel_all"))
        act_sel_all.triggered.connect(lambda: self._on_batch_select_all_clicked(True))
        act_unsel = menu.addAction(get_icon("clean", "#d4d4d8", 14), "全不选 (取消全部勾选)")
        act_unsel.triggered.connect(lambda: self._on_batch_select_all_clicked(False))

        menu.addSeparator()

        # --- 针对选中任务的独立代理切换子菜单 ---
        menu_proxy = menu.addMenu(get_icon("globe", "#38bdf8", 14), t("ctx_proxy"))

        act_direct = menu_proxy.addAction(get_icon("check", "#a1a1aa", 12), t("ctx_direct"))
        act_direct.triggered.connect(lambda: self._set_proxy_for_selected(ids, "DIRECT"))

        eff_p = config.get_effective_proxy(validate=False)
        eff_desc = f"{t('cfg_proxy_default', default=t('mw_ctx_proxy_follow'))} ({eff_p if eff_p else t('ctx_direct')})"
        act_global = menu_proxy.addAction(get_icon("settings", "#a1a1aa", 12), eff_desc)
        act_global.triggered.connect(lambda: self._set_proxy_for_selected(ids, "GLOBAL"))

        menu_proxy.addSeparator()

        proxies_list = config.get_proxies_list()
        for p in proxies_list:
            p_name = p.get("name", t("nt_proxy"))
            p_url = p.get("url", "")
            act_p = menu_proxy.addAction(get_icon("link", "#38bdf8", 12), f"{p_name} ({p_url})")
            act_p.triggered.connect(lambda checked=False, u=p_url: self._set_proxy_for_selected(ids, u))

        actives = detect_local_active_proxies()
        if actives:
            menu_proxy.addSeparator()
            for act in actives:
                if not any(p.get("url") == act["url"] for p in proxies_list):
                    act_local = menu_proxy.addAction(get_icon("zap", "#22c55e", 12), t("mw_ctx_proxy_online", name=act["name"], url=act["url"]))
                    act_local.triggered.connect(lambda checked=False, u=act["url"]: self._set_proxy_for_selected(ids, u))

        menu_proxy.addSeparator()
        act_custom = menu_proxy.addAction(get_icon("edit", "#f59e0b", 12), t("ctx_custom_proxy"))
        act_custom.triggered.connect(lambda: self._prompt_custom_proxy_for_selected(ids))

        menu.addSeparator()

        # --- 边下边播实时画面预览 (针对下载中/有临时分片未完成的任务) ---
        act_preview = menu.addAction(get_icon("play", "#38bdf8", 14), t("ctx_preview"))
        act_preview.triggered.connect(self._action_preview_selected)

        menu.addSeparator()

        act_open_f = menu.addAction(get_icon("video", "#d4d4d8", 14), t("ctx_open_file"))
        act_open_f.triggered.connect(self._action_play_file)

        act_open_d = menu.addAction(get_icon("folder", "#d4d4d8", 14), t("ctx_open_dir"))
        act_open_d.triggered.connect(self._action_open_dir)

        menu.addSeparator()

        act_ff = menu.addAction(get_icon("toolbox", "#d4d4d8", 14), t("ctx_ffmpeg"))
        act_ff.triggered.connect(self._action_ffmpeg_toolbox_for_selected)

        act_dm = menu.addAction(get_icon("code", get_current_theme()["accent"], 14), "爬取现有弹幕 / 合并到视频")
        act_dm.triggered.connect(self._action_danmaku_for_selected)

        act_batch = menu.addAction(get_icon("refresh", "#38bdf8", 14), t("ctx_convert"))
        act_batch.triggered.connect(self._action_batch_convert_for_selected)

        act_copy = menu.addAction(get_icon("copy", "#d4d4d8", 14), t("ctx_copy_link"))
        act_copy.triggered.connect(self._action_copy_url)

        act_copy_b64 = menu.addAction(get_icon("code", "#38bdf8", 14), t("ctx_copy_base64"))
        act_copy_b64.triggered.connect(self._action_copy_base64_url)

        menu.addSeparator()

        act_log = menu.addAction(get_icon("log", "#38bdf8", 14), t("ctx_view_log"))
        act_log.triggered.connect(self._action_view_task_log)

        menu.addSeparator()

        act_del = menu.addAction(get_icon("delete", "#f87171", 14), t("ctx_del_list"))
        act_del.triggered.connect(lambda: self._delete_tasks(ids, delete_file=False))

        act_del_all = menu.addAction(get_icon("delete", "#f87171", 14), t("ctx_del_file"))
        act_del_all.triggered.connect(self._action_delete_tasks_with_files)

        menu.exec_(self.table.mapToGlobal(pos))

    def _action_open_task_detail(self):
        ids = self._get_selected_task_ids()
        if not ids:
            return
        task = task_manager.get_task(ids[0])
        if not task:
            return
        from catcatch_app.ui.task_detail_dialog import TaskDetailDialog
        dlg = TaskDetailDialog(task, self)
        dlg.exec_()
        self.refresh_table()

    def _set_token_refresh_for_selected(self, ids, val):
        for tid in ids:
            task_manager.update_task(tid, {"token_refresh_enabled": val})
        desc = "跟随全局" if val is None else ("开启" if val else "关闭")
        self.statusBar().showMessage(f"已将选中 {len(ids)} 个任务的令牌刷新设置为: {desc}", 3000)

    def _action_rename_selected(self):
        ids = self._get_selected_task_ids()
        if not ids:
            return
        task_id = ids[0]
        task = task_manager.get_task(task_id)
        if not task:
            return
        cur_title = task.get("title") or ""
        new_title, ok = QInputDialog.getText(self, "重命名任务", "请输入新的任务名称:", QLineEdit.Normal, cur_title)
        if ok and new_title.strip():
            clean_name = new_title.strip()
            task["title"] = clean_name
            task["save_name"] = re.sub(r'[\\/*?:"<>|]', '_', clean_name).strip()
            task_manager.update_task(task_id, {"title": clean_name, "save_name": task["save_name"]})
            task_manager.save_tasks()
            self.refresh_table()

    def _on_table_item_changed(self, item):
        if not item:
            return
        if item.column() == 0:
            tid = item.data(Qt.UserRole)
            if tid:
                if item.checkState() == Qt.Checked:
                    self._checked_task_ids.add(tid)
                else:
                    self._checked_task_ids.discard(tid)
            self._update_batch_selection_label()
            return
        if item.column() != 1:
            return
        row = item.row()
        it_id = self.table.item(row, 0)
        if not it_id:
            return
        task_id = it_id.data(Qt.UserRole)
        new_title = item.text().strip()
        if not task_id or not new_title:
            return
        task = task_manager.get_task(task_id)
        if task and task.get("title") != new_title:
            task["title"] = new_title
            task["save_name"] = re.sub(r'[\\/*?:"<>|]', '_', new_title).strip()
            task_manager.update_task(task_id, {"title": new_title, "save_name": task["save_name"]})
            task_manager.save_tasks()

    def _on_cell_double_clicked(self, row, col):
        it = self.table.item(row, 0)
        if it:
            t_id = it.data(Qt.UserRole)
            task = task_manager.get_task(t_id)
            if task:
                if task.get("verification_required"):
                    self._action_open_browser_verification_for_selected()
                    return
                if task.get("status") == "completed" and task.get("output_file"):
                    out_p = task["output_file"]
                    if os.path.exists(out_p):
                        os.startfile(out_p)
                elif task.get("status") == "downloading":
                    ok, msg = play_task_preview(t_id)
                    if not ok:
                        self._show_task_log(task)
                else:
                    from catcatch_app.ui.task_detail_dialog import TaskDetailDialog
                    dlg = TaskDetailDialog(task, self)
                    dlg.exec_()
                    self.refresh_table()

    def _restore_from_floating(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def _on_floating_new_task(self, url):
        dlg = NewTaskDialog(None if self.isHidden() else self, initial_url=url)
        if dlg.exec_():
            if not self.isHidden():
                self.showNormal()
                self.raise_()
                self.activateWindow()

    def _toggle_floating_widget(self):
        if self.floating_widget.isVisible():
            self.floating_widget._action_close_floating()
            self.statusBar().showMessage(t("mw_float_hidden"), 2000)
        else:
            self.floating_widget.setAttribute(Qt.WA_TransparentForMouseEvents, False)
            self.floating_widget.setEnabled(True)
            self.floating_widget.show()
            config.set("show_floating_widget", True)
            self.statusBar().showMessage(t("mw_float_shown"), 3000)

    def _action_show_mobile_connect(self):
        dlg = MobileConnectDialog(self)
        dlg.exec_()

    def _action_direct_update(self):
        dlg = DirectPullUpdateDialog(self)
        dlg.exec_()

    def _action_preview_selected(self):
        ids = self._get_selected_task_ids()
        if not ids:
            return
        task_id = ids[0]
        task = task_manager.get_task(task_id)
        save_path = (task or {}).get("output_file") or (task or {}).get("output_path") or ""
        if save_path and os.path.exists(save_path) and os.path.getsize(save_path) > 0:
            ok, video_path, msg = True, save_path, "已加载完成视频"
        else:
            ok, video_path, msg = generate_task_preview(task_id)
        if ok and video_path and os.path.exists(video_path):
            self.statusBar().showMessage(t("mw_preview_started", title=msg), 4000)
            if HAS_QTMULTIMEDIA:
                dlg = None
                try:
                    dlg = BuiltInPreviewDialog(video_path, (task or {}).get("title") or os.path.basename(video_path), self)
                    dlg.exec_()
                    return
                except Exception:
                    pass
                finally:
                    if dlg is not None:
                        try:
                            dlg._release_media()
                            dlg.deleteLater()
                        except Exception:
                            pass
            ok2, msg2 = play_task_preview(task_id)
            if not ok2:
                QMessageBox.information(self, t("mw_preview_title"), t("mw_preview_fail", msg=msg2))
        else:
            QMessageBox.information(
                self, t("mw_preview_title"),
                t("mw_preview_fail", msg=msg)
            )

    def _action_view_task_log(self):
        ids = self._get_selected_task_ids()
        if not ids:
            return
        task = task_manager.get_task(ids[0])
        if task:
            self._show_task_log(task)

    def _show_task_log(self, task):
        dlg = TaskLogDialog(task, self)
        dlg.exec_()

    def _action_open_master_error_log(self):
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
            QMessageBox.warning(self, t("mw_open_log_title"), t("mw_open_log_fail", err=e, path=log_p))

    def _action_open_video_parser(self):
        dlg = VideoParserDialog(None if self.isHidden() else self)
        dlg.exec_()
        self.refresh_table()

    def _action_crawl_series_for_selected(self):
        ids = self._get_selected_task_ids()
        if not ids:
            return
        task = task_manager.get_task(ids[0])
        if not task:
            return
        target_url = (task.get("pageUrl") or task.get("referer") or task.get("url") or "").strip()
        dlg = VideoParserDialog(self, initial_url=target_url)
        dlg.exec_()
        self.refresh_table()

    def _action_new_task(self):
        dlg = NewTaskDialog(self)
        dlg.exec_()

    def _action_start_selected(self):
        ids = self._get_selected_task_ids()
        if not ids:
            return
        self.table.setUpdatesEnabled(False)
        try:
            for t_id in ids:
                task_manager.start_task(t_id)
        finally:
            self.table.setUpdatesEnabled(True)
            self.refresh_table()

    def _action_pause_selected(self):
        ids = self._get_selected_task_ids()
        if not ids:
            return
        self.table.setUpdatesEnabled(False)
        try:
            for t_id in ids:
                task_manager.pause_task(t_id)
        finally:
            self.table.setUpdatesEnabled(True)
            self.refresh_table()

    def _action_break_throttle_selected(self):
        ids = self._get_selected_task_ids()
        if not ids:
            return
        for t_id in ids:
            task_manager.break_task_throttle(t_id)
        self.statusBar().showMessage(t("mw_throttle_msg", count=len(ids)), 4000)
        self.refresh_table()

    def _action_open_browser_verification_for_selected(self):
        ids = self._get_selected_task_ids()
        if not ids:
            return
        t_id = ids[0]
        task = task_manager.get_task(t_id)
        if not task:
            return
        v_url = task.get("verification_url") or task.get("referer") or task.get("pageUrl") or task.get("url") or ""
        if not v_url or v_url.startswith("blob:"):
            v_url = task.get("pageUrl") or task.get("referer") or "https://www.bilibili.com/"

        from PyQt5.QtGui import QDesktopServices
        from PyQt5.QtCore import QUrl
        QDesktopServices.openUrl(QUrl(v_url))

        msg = t("mw_verify_dlg_msg", url=v_url[:90])
        ret = QMessageBox.information(
            self, t("mw_verify_dlg_title"), msg,
            QMessageBox.Ok | QMessageBox.Cancel, QMessageBox.Ok
        )
        if ret == QMessageBox.Ok:
            task["verification_required"] = False
            task_manager.break_task_throttle(t_id)
            try:
                from ..core.server import clear_access_abnormality
                clear_access_abnormality(t_id)
            except Exception:
                pass
            self.refresh_table()
            self.statusBar().showMessage(t("mw_verify_done"), 4000)

    def _set_proxy_for_selected(self, ids, proxy_str):
        for t_id in ids:
            task_manager.update_task_proxy(t_id, proxy_str, restart_if_active=True)
        self.refresh_table()
        proxy_desc = t("mw_proxy_direct_lbl") if proxy_str == "DIRECT" else (t("mw_proxy_global_lbl") if proxy_str == "GLOBAL" else proxy_str)
        self.statusBar().showMessage(t("mw_proxy_updated", count=len(ids), proxy=proxy_desc), 3500)

    def _prompt_custom_proxy_for_selected(self, ids):
        if not ids:
            return
        from PyQt5.QtWidgets import QInputDialog
        text, ok = QInputDialog.getText(
            self, t("mw_proxy_custom_title"),
            t("mw_proxy_custom_prompt"),
            text="http://127.0.0.1:1080"
        )
        if ok and text.strip():
            self._set_proxy_for_selected(ids, text.strip())

    def _action_delete_selected(self):
        ids = self._get_selected_task_ids()
        if not ids:
            return
        msg_box = QMessageBox(self)
        msg_box.setIcon(QMessageBox.Question)
        msg_box.setWindowTitle(t("confirm_del_title"))
        msg_box.setText(t("confirm_del_msg", count=len(ids)))
        cb_del_file = QCheckBox("同时彻底删除本地已下载的视频/文件")
        msg_box.setCheckBox(cb_del_file)
        msg_box.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
        msg_box.setDefaultButton(QMessageBox.Yes)
        if msg_box.exec_() == QMessageBox.Yes:
            self._delete_tasks(ids, delete_file=cb_del_file.isChecked())

    def _action_delete_tasks_with_files(self):
        ids = self._get_selected_task_ids()
        if not ids:
            return
        ret = QMessageBox.question(
            self, t("confirm_del_title"), t("confirm_del_file_msg", count=len(ids)),
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No
        )
        if ret == QMessageBox.Yes:
            self._delete_tasks(ids, delete_file=True)

    def _delete_tasks(self, ids, delete_file=False):
        if not ids:
            return
        locked_files = []
        if delete_file:
            for t_id in ids:
                t_obj = task_manager.get_task(t_id)
                out_p = (t_obj or {}).get("output_file") or ""
                if out_p:
                    BuiltInPreviewDialog.release_locks_for_path(out_p)
        self._checked_task_ids.difference_update(ids)
        self.table.setUpdatesEnabled(False)
        try:
            for t_id in ids:
                t_obj = task_manager.get_task(t_id)
                out_p = (t_obj or {}).get("output_file") or ""
                task_manager.remove_task(t_id, delete_file=delete_file)
                if delete_file and out_p and os.path.exists(out_p):
                    locked_files.append(os.path.basename(out_p))
        finally:
            self.table.setUpdatesEnabled(True)
            self.refresh_table()
        if locked_files:
            QMessageBox.warning(
                self,
                "部分文件删除受限",
                f"任务记录已移除，但以下文件可能正被外部播放器或系统进程占用，请先关闭外部播放窗口后手动删除：\n{', '.join(locked_files[:5])}"
            )

    def _action_open_dir(self):
        ids = self._get_selected_task_ids()
        target_dir = config.get("save_dir")
        if ids:
            task = task_manager.get_task(ids[0])
            if task and task.get("save_dir") and os.path.exists(task.get("save_dir")):
                target_dir = task.get("save_dir")
        if os.path.exists(target_dir):
            os.startfile(target_dir)

    def _action_play_file(self):
        ids = self._get_selected_task_ids()
        if not ids:
            return
        task = task_manager.get_task(ids[0])
        if task and task.get("output_file") and os.path.exists(task.get("output_file")):
            os.startfile(task.get("output_file"))
        else:
            QMessageBox.information(self, t("notice"), t("mw_file_moving"))

    def _action_ffmpeg_toolbox(self):
        dlg = FFmpegToolboxDialog(self)
        dlg.exec_()

    def _action_ffmpeg_toolbox_for_selected(self):
        ids = self._get_selected_task_ids()
        preset = ""
        if ids:
            t = task_manager.get_task(ids[0])
            if t and t.get("output_file") and os.path.exists(t.get("output_file")):
                preset = t.get("output_file")
        dlg = FFmpegToolboxDialog(self, preset_file=preset)
        dlg.exec_()

    def _action_danmaku_for_selected(self):
        ids = self._get_selected_task_ids()
        preset = ""
        dm_src = ""
        if ids:
            t = task_manager.get_task(ids[0])
            if t:
                if t.get("output_file") and os.path.exists(t.get("output_file")):
                    preset = t.get("output_file")
                dm_src = t.get("pageUrl") or t.get("referer") or t.get("url") or ""
        dlg = FFmpegToolboxDialog(self, preset_file=preset, preset_danmaku_source=dm_src, initial_tab="danmaku")
        dlg.exec_()

    def _action_batch_convert(self):
        dlg = BatchConvertDialog(None if self.isHidden() else self)
        dlg.exec_()

    def _action_batch_convert_for_selected(self):
        ids = self._get_selected_task_ids()
        selected_files = []
        for tid in ids:
            t = task_manager.get_task(tid)
            if t and t.get("output_file") and os.path.exists(t.get("output_file")):
                selected_files.append(t.get("output_file"))
        dlg = BatchConvertDialog(self, preset_files=selected_files)
        dlg.exec_()

    def _action_copy_url(self):
        ids = self._get_selected_task_ids()
        if not ids:
            return
        task = task_manager.get_task(ids[0])
        if task and task.get("url"):
            QApplication.clipboard().setText(task["url"])
            self.statusBar().showMessage(t("status_copied_link", default="原下载链接已复制"), 2000)

    def _action_copy_base64_url(self):
        ids = self._get_selected_task_ids()
        if not ids:
            return
        task = task_manager.get_task(ids[0])
        if task and task.get("url"):
            import base64
            b64_str = base64.b64encode(task["url"].encode("utf-8")).decode("utf-8")
            QApplication.clipboard().setText(b64_str)
            self.statusBar().showMessage(t("status_copied_base64"), 2000)

    def _action_manage_fragments(self):
        dlg = FragmentsDialog(self)
        dlg.exec_()

    def _action_clean_cache(self):
        dlg = CacheCleanDialog(self)
        if dlg.exec_() == CacheCleanDialog.Accepted:
            self.refresh_table()

    def _action_extension_tutorial(self):
        dlg = ExtensionTutorialDialog(self)
        dlg.exec_()

    def _action_settings(self, initial_tab=0):
        dlg = SettingsDialog(self, initial_tab=initial_tab)
        if dlg.exec_() == SettingsDialog.Accepted:
            self._update_ffmpeg_label()
            self._update_nm3u8dl_label()
            self._update_proxy_label()
            self.refresh_table()

    def _action_proxy_settings(self):
        self._action_settings(initial_tab=1)

    def _action_show_disclaimer(self):
        from catcatch_app.ui.disclaimer_dialog import DisclaimerDialog
        dlg = DisclaimerDialog(self)
        dlg.exec_()

    def paintEvent(self, event):
        bg_path = config.get("custom_background_image", "")
        if bg_path and os.path.exists(bg_path):
            painter = QPainter(self)
            pix = getattr(self, "_cached_bg_pixmap", None)
            if pix is None:
                pix = QPixmap(bg_path)
                self._cached_bg_pixmap = pix

            if pix and not pix.isNull():
                scaled = pix.scaled(self.size(), Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
                x = (self.width() - scaled.width()) // 2
                y = (self.height() - scaled.height()) // 2
                painter.drawPixmap(x, y, scaled)

                opacity = float(config.get("background_opacity", 0.45))
                opacity = max(0.05, min(0.95, opacity))
                th = get_current_theme()
                mask_color = QColor(th["bg_main"])
                mask_color.setAlpha(int(opacity * 255))
                painter.fillRect(self.rect(), mask_color)
            painter.end()
        super().paintEvent(event)

    def _update_status_bar_theme(self):
        th = get_current_theme()
        muted = th["text_muted"]
        accent = th["accent"]
        if hasattr(self, "lbl_server_status"):
            self.lbl_server_status.setStyleSheet(f"color: {muted}; margin-left: 8px;")
        if hasattr(self, "btn_proxy_status"):
            self.btn_proxy_status.setStyleSheet(f"color: {accent}; margin-left: 14px; border: none; background: transparent;")
        if hasattr(self, "lbl_stats"):
            self.lbl_stats.setStyleSheet(f"color: {muted}; margin-left: 14px; margin-right: 14px;")
        if hasattr(self, "lbl_global_speed"):
            self.lbl_global_speed.setStyleSheet(
                f"color: {accent}; font-weight: 700; font-size: 12px; margin-right: 10px; "
                f"background: {th['bg_card']}; border: 1px solid {th['border']}; "
                "border-radius: 9px; padding: 2px 10px;"
            )

    def apply_theme(self, theme_key=None):
        if theme_key:
            config.set("theme", theme_key)

        pal = build_qt_palette()
        qss = get_theme_stylesheet()
        self.setPalette(pal)
        self.setStyleSheet(qss)
        app = QApplication.instance()
        if app:
            app.setPalette(pal)
            app.setStyleSheet(qss)
        if hasattr(self, "search_edit"):
            self.search_edit.setPalette(pal)

        self._cached_bg_pixmap = None
        self._update_toolbar_icons()
        self._update_status_bar_theme()
        self._update_ffmpeg_label()
        self._update_nm3u8dl_label()
        if hasattr(self, "btn_theme"):
            self.btn_theme.setMenu(self._create_theme_menu())
        if hasattr(self, "floating_widget") and self.floating_widget and hasattr(self.floating_widget, "apply_theme"):
            self.floating_widget.apply_theme()
        self.refresh_table()
        self.update()

    def _update_toolbar_icons(self):
        cur_theme = THEMES.get(config.get("theme", "dark"), THEMES["dark"])
        accent = cur_theme["accent"]
        btn_icon_col = "#475569" if cur_theme["is_light"] else "#d4d4d8"
        text_col = cur_theme["text"]

        if hasattr(self, "act_new"):
            self.act_new.setIcon(get_icon("add", text_col, 18))
        if hasattr(self, "act_start"):
            self.act_start.setIcon(get_icon("play", accent, 18))
        if hasattr(self, "act_pause"):
            self.act_pause.setIcon(get_icon("pause", btn_icon_col, 18))
        if hasattr(self, "act_delete"):
            self.act_delete.setIcon(get_icon("delete", "#f87171", 18))
        if hasattr(self, "act_open_dir"):
            self.act_open_dir.setIcon(get_icon("folder", btn_icon_col, 18))
        if hasattr(self, "act_fragments"):
            self.act_fragments.setIcon(get_icon("stream", accent, 18))
        if hasattr(self, "act_ffmpeg"):
            self.act_ffmpeg.setIcon(get_icon("toolbox", btn_icon_col, 18))
        if hasattr(self, "act_batch"):
            self.act_batch.setIcon(get_icon("refresh", accent, 18))
        if hasattr(self, "act_clean"):
            self.act_clean.setIcon(get_icon("clean", btn_icon_col, 18))
        if hasattr(self, "act_view_errors"):
            self.act_view_errors.setIcon(get_icon("log", accent, 18))
        if hasattr(self, "act_ext"):
            self.act_ext.setIcon(get_icon("extension", accent, 18))
        if hasattr(self, "act_floating"):
            self.act_floating.setIcon(get_icon("monitor", accent, 18))
        if hasattr(self, "act_mobile"):
            self.act_mobile.setIcon(get_icon("phone", "#22c55e", 18))
        if hasattr(self, "act_disclaimer"):
            self.act_disclaimer.setIcon(get_icon("info", btn_icon_col, 18))
        if hasattr(self, "btn_theme"):
            self.btn_theme.setIcon(get_icon("palette", accent, 18))
        if hasattr(self, "btn_lang"):
            self.btn_lang.setIcon(get_icon("globe", accent, 18))
        if hasattr(self, "btn_more_tools"):
            self.btn_more_tools.setIcon(get_icon("toolbox", accent, 18))
        if hasattr(self, "act_proxy"):
            self.act_proxy.setIcon(get_icon("globe", accent, 18))
        if hasattr(self, "act_settings"):
            self.act_settings.setIcon(get_icon("settings", btn_icon_col, 18))

    def _create_theme_menu(self):
        menu = QMenu(self)
        cur_theme_id = config.get("theme", "dark")

        # 1. 预设多主题选择
        for k, v in THEMES.items():
            prefix = "• " if k == cur_theme_id else "  "
            t_label = t(f"theme_name_{k}", default=v["name"])
            act = menu.addAction(get_icon("palette", v["accent"], 14), f"{prefix}{t_label}")
            act.triggered.connect(lambda checked=False, tid=k: self._on_theme_selected(tid))

        menu.addSeparator()

        # 2. 自定义背景壁纸选项
        has_bg = bool(config.get("custom_background_image") and os.path.exists(config.get("custom_background_image")))
        act_set_bg = menu.addAction(get_icon("image", "#38bdf8", 14), t("theme_set_bg"))
        act_set_bg.triggered.connect(self._action_set_custom_background)

        act_op = menu.addAction(get_icon("settings", "#a1a1aa", 14), t("theme_adjust_opacity"))
        act_op.triggered.connect(self._action_adjust_background_opacity)

        if has_bg:
            act_clear_bg = menu.addAction(get_icon("delete", "#f87171", 14), t("theme_clear_bg"))
            act_clear_bg.triggered.connect(self._action_clear_custom_background)

        menu.addSeparator()
        act_more = menu.addAction(get_icon("settings", "#a1a1aa", 14), t("theme_center"))
        act_more.triggered.connect(self._action_settings)

        return menu

    def _on_theme_selected(self, theme_id):
        self.apply_theme(theme_id)
        theme_name = t(f"theme_name_{theme_id}", default=THEMES.get(theme_id, {}).get("name", theme_id))
        self.statusBar().showMessage(t("theme_switched", name=theme_name), 3000)

    def _action_set_custom_background(self):
        file_path, _ = QFileDialog.getOpenFileName(
            self, t("theme_bg_choose"), "",
            t("theme_bg_filter")
        )
        if file_path:
            config.set("custom_background_image", file_path)
            self.apply_theme()
            self.statusBar().showMessage(t("theme_bg_applied"), 4000)

    def _action_clear_custom_background(self):
        config.set("custom_background_image", "")
        self.apply_theme()
        self.statusBar().showMessage(t("theme_bg_cleared"), 3000)

    def _action_adjust_background_opacity(self):
        cur_op = int(config.get("background_opacity", 0.45) * 100)
        val, ok = QInputDialog.getInt(
            self, t("theme_opacity_title"),
            t("theme_opacity_prompt"),
            value=cur_op, min=10, max=90, step=5
        )
        if ok:
            config.set("background_opacity", val / 100.0)
            self.apply_theme()
            self.statusBar().showMessage(t("theme_opacity_updated", val=val), 3000)

    def _create_language_menu(self):
        menu = QMenu(self)
        cur_lang = get_current_language()
        for code, label in SUPPORTED_LANGUAGES:
            prefix = "• " if code == cur_lang else "  "
            act = menu.addAction(f"{prefix}{label}")
            act.triggered.connect(lambda checked=False, c=code: self._on_language_selected(c))
        return menu

    def _on_language_selected(self, code):
        if code == get_current_language():
            return
        set_current_language(code)

    def _on_language_changed_ui(self, code):
        try:
            from catcatch_app.core.qt_translator import install_qt_translator
            app = QApplication.instance()
            if app is not None:
                install_qt_translator(app, code)
                app.setApplicationName(t("app_title"))
        except Exception:
            pass
        self._retranslate_ui()

    def _retranslate_ui(self):
        self.setWindowTitle(t("mw_title_full", version=APP_VERSION))
        self.act_new.setText(t("new_download"))
        self.act_new.setToolTip(t("tip_new_task"))
        self.act_parser.setText(t("video_parser"))
        self.act_parser.setToolTip(t("tip_video_parser"))
        self.act_start.setText(t("start"))
        self.act_pause.setText(t("pause"))
        self.act_delete.setText(t("delete"))
        self.act_open_dir.setText(t("open_dir"))
        self.btn_more_tools.setText(t("tools_menu"))
        self.btn_more_tools.setToolTip(t("tip_more_tools"))
        self.act_batch.setText(t("batch_convert"))
        self.act_ffmpeg.setText(t("ffmpeg_box"))
        self.act_fragments.setText(t("fragments_mgr"))
        self.act_floating.setText(t("floating_widget"))
        self.act_mobile.setText(t("mobile_connect"))
        self.act_ext.setText(t("install_ext"))
        self.act_clean.setText(t("clean_cache"))
        if hasattr(self, "act_patrol") and self.act_patrol:
            self.act_patrol.setText(t("mw_tip_patrol"))
        self.act_view_errors.setText(t("error_logs"))
        self.act_disclaimer.setText(t("disclaimer"))
        self.act_proxy.setText(t("proxy_settings"))
        self.act_proxy.setToolTip(t("tip_proxy_settings"))
        self.act_settings.setText(t("sys_settings"))
        self.act_settings.setToolTip(t("tip_sys_settings"))
        self.btn_theme.setText(t("theme_bg"))
        self.btn_theme.setToolTip(t("tip_theme_bg"))
        old_theme_menu = self.btn_theme.menu()
        self.btn_theme.setMenu(self._create_theme_menu())
        if old_theme_menu is not None:
            old_theme_menu.deleteLater()
        self.btn_lang.setText(t("language"))
        self.btn_lang.setToolTip(t("tip_language"))
        old_lang_menu = self.btn_lang.menu()
        self.btn_lang.setMenu(self._create_language_menu())
        if old_lang_menu is not None:
            old_lang_menu.deleteLater()

        if hasattr(self, "chk_auto_shutdown") and self.chk_auto_shutdown:
            self.chk_auto_shutdown.setText(t("cb_auto_shutdown"))
            self.chk_auto_shutdown.setToolTip(t("cb_auto_shutdown_tip"))

        self.table.setHorizontalHeaderLabels([
            t("col_id"), t("col_title"), t("col_quality"), t("col_duration"), t("col_type"),
            t("col_size"), t("col_progress"), t("col_speed"), t("col_eta"), t("col_status"), t("col_created")
        ])
        if self.table.horizontalHeaderItem(0):
            self.table.horizontalHeaderItem(0).setToolTip(t("mw_hdr_id_tip"))
        if self.table.horizontalHeaderItem(9):
            self.table.horizontalHeaderItem(9).setToolTip(t("mw_hdr_status_tip"))
        self.search_edit.setPlaceholderText(t("search_placeholder"))
        self.lbl_server_status.setText(t("status_port", port=config.get("server_port", 18910)))
        self._update_ffmpeg_label()
        self._update_nm3u8dl_label()
        self._update_proxy_label()
        self._update_status_bar_theme()
        self._update_status_stats()
        self._adapt_toolbar()
        self._build_tree_nodes()
        if hasattr(self, "floating_widget") and self.floating_widget:
            if hasattr(self.floating_widget, "retranslate_ui"):
                self.floating_widget.retranslate_ui()
            if hasattr(self.floating_widget, "apply_theme"):
                self.floating_widget.apply_theme()
            self.floating_widget.update()
        if hasattr(self, "tray") and self.tray:
            self._init_tray()
        self.refresh_table()
