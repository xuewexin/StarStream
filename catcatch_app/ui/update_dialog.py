"""
CatCatch Downloader - Software Update Check & Hot Overwrite Dialog
检测 GitHub Releases 最新版本，提示更新日志，支持暂不更新与一键覆盖式热更新
"""
import os
import sys
import json
import time
import urllib.request
import subprocess
from PyQt5.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QTextEdit, QProgressBar, QMessageBox, QApplication,
    QLineEdit, QFileDialog, QGroupBox
)
from PyQt5.QtCore import Qt, QThread, pyqtSignal
from PyQt5.QtGui import QFont

from catcatch_app.core.config import config, ROOT_DIR, APP_VERSION
from catcatch_app.core.i18n import t
from catcatch_app.ui.icons import get_icon, get_app_icon
from catcatch_app.ui.styles import get_current_theme, get_standard_font
from catcatch_app.core.download_file import format_size


def compare_versions(v1: str, v2: str) -> int:
    """比较语义化版本号，例如 v3.1.2 与 v3.1.1。v1 > v2 返回 1, v1 == v2 返回 0, v1 < v2 返回 -1"""
    clean_v1 = [int(x) for x in re.findall(r'\d+', v1)]
    clean_v2 = [int(x) for x in re.findall(r'\d+', v2)]
    max_len = max(len(clean_v1), len(clean_v2))
    clean_v1.extend([0] * (max_len - len(clean_v1)))
    clean_v2.extend([0] * (max_len - len(clean_v2)))
    for a, b in zip(clean_v1, clean_v2):
        if a > b:
            return 1
        elif a < b:
            return -1
    return 0


import re


class UpdateCheckerThread(QThread):
    update_available = pyqtSignal(str, str, str, str)  # tag, title, body, download_url
    check_finished = pyqtSignal(bool, str)

    def run(self):
        url = "https://api.github.com/repos/xuewexin/StarStream/releases/latest"
        headers = {"User-Agent": "StarStream-App", "Accept": "application/vnd.github.v3+json"}
        try:
            import requests
            from ..core.config import config, detect_local_active_proxies
            eff_proxy = config.get_effective_proxy(validate=True)
            data = None
            attempts = [eff_proxy] if eff_proxy else [""]
            if not eff_proxy:
                actives = detect_local_active_proxies()
                if actives:
                    attempts.append(actives[0]["url"])
            last_err = None
            for p_url in attempts:
                try:
                    s = requests.Session()
                    if p_url:
                        p_norm = "socks5h://" + p_url[9:] if p_url.lower().startswith("socks5://") else p_url
                        s.proxies = {"http": p_norm, "https": p_norm}
                    else:
                        s.trust_env = False
                    resp = s.get(url, headers=headers, timeout=5)
                    if resp.status_code == 200:
                        data = resp.json()
                        break
                except Exception as req_ex:
                    last_err = req_ex
            if data is None:
                raise last_err or Exception("无法连接更新服务器")
            tag = data.get("tag_name", "").strip()
            title = data.get("name") or tag
            body = data.get("body", "")

            download_url = ""
            for asset in data.get("assets", []):
                aname = asset.get("name", "").lower()
                if aname.endswith(".zip") and "portable" in aname:
                    download_url = asset.get("browser_download_url", "")
                    break
            if not download_url:
                for asset in data.get("assets", []):
                    if asset.get("name", "").lower().endswith(".zip"):
                        download_url = asset.get("browser_download_url", "")
                        break

            # 检查是否有更新
            if tag and compare_versions(tag, APP_VERSION) > 0:
                self.update_available.emit(tag, title, body, download_url)
                self.check_finished.emit(True, t("upd_new_ver", tag=tag))
            else:
                self.check_finished.emit(False, t("upd_latest", ver=APP_VERSION))
        except Exception as e:
            self.check_finished.emit(False, str(e))


class DownloadUpdateThread(QThread):
    progress = pyqtSignal(int, str)  # percent, status_str
    finished = pyqtSignal(bool, str)  # success, file_path_or_msg

    def __init__(self, download_url, dest_path):
        super().__init__()
        self.download_url = download_url
        self.dest_path = dest_path
        self._is_cancelled = False

    def cancel(self):
        self._is_cancelled = True

    def run(self):
        try:
            import ipaddress
            from urllib.parse import urlparse
            import requests

            host = (urlparse(self.download_url).hostname or "").strip().lower()
            is_local = host in ("localhost", "127.0.0.1", "::1")
            if not is_local and host:
                try:
                    ip_obj = ipaddress.ip_address(host)
                    is_local = ip_obj.is_private or ip_obj.is_loopback
                except ValueError:
                    pass

            req_kwargs = {
                "headers": {"User-Agent": "StarStream-App"},
                "stream": True,
                "timeout": 30,
            }
            if is_local:
                req_kwargs["proxies"] = {"http": None, "https": None}

            with requests.get(self.download_url, **req_kwargs) as resp:
                resp.raise_for_status()
                total_size = int(resp.headers.get("Content-Length", 0))
                downloaded = 0
                last_time = time.time()
                last_downloaded = 0

                with open(self.dest_path, "wb") as f:
                    for chunk in resp.iter_content(chunk_size=64 * 1024):
                        if self._is_cancelled:
                            return
                        if not chunk:
                            continue
                        f.write(chunk)
                        downloaded += len(chunk)

                        now = time.time()
                        if now - last_time >= 0.3:
                            speed = (downloaded - last_downloaded) / (now - last_time)
                            last_time = now
                            last_downloaded = downloaded

                            pct = int((downloaded / total_size) * 100) if total_size > 0 else 50
                            status_str = f"{format_size(downloaded)} / {format_size(total_size)} ({format_size(speed)}/s)"
                            self.progress.emit(pct, status_str)

            self.progress.emit(100, t("upd_dl_done", mb=downloaded / (1024 * 1024)))
            self.finished.emit(True, self.dest_path)
        except Exception as e:
            self.finished.emit(False, str(e))


def apply_zip_hot_update(parent_widget, zip_path: str, remove_zip: bool = True) -> bool:
    """生成批处理脚本覆盖解压更新包并自动重启当前运行入口（兼容源码直跑与 EXE 打包）"""
    bat_path = os.path.join(ROOT_DIR, "update_and_restart.bat")
    if getattr(sys, "frozen", False):
        restart_cmd = f'start "" "{os.path.join(ROOT_DIR, "StarStream.exe")}"'
    else:
        run_py = os.path.join(ROOT_DIR, "run_app.py")
        restart_cmd = f'start "" "{sys.executable}" "{run_py}"'
    try:
        with open(bat_path, "w", encoding="ansi", errors="ignore") as f:
            f.write("@echo off\r\n")
            f.write("chcp 65001 >nul\r\n")
            f.write("echo ========================================\r\n")
            f.write("echo 正在执行星流媒体下载器覆盖式热更新...\r\n")
            f.write("echo ========================================\r\n")
            f.write("timeout /t 2 /nobreak >nul\r\n")
            f.write(f'tar -xf "{zip_path}" -C "{ROOT_DIR}"\r\n')
            if remove_zip:
                f.write(f'if exist "{zip_path}" del /f /q "{zip_path}"\r\n')
            f.write("echo 更新解压完成，正在重启星流客户端...\r\n")
            f.write(f"{restart_cmd}\r\n")
            f.write('del "%~f0"\r\n')
            f.write("exit\r\n")

        creationflags = subprocess.CREATE_NEW_CONSOLE if os.name == "nt" else 0
        subprocess.Popen(["cmd.exe", "/c", bat_path], cwd=ROOT_DIR, creationflags=creationflags)
        QApplication.instance().quit()
        return True
    except Exception as e:
        QMessageBox.warning(parent_widget, t("upd_bat_fail_title"), t("upd_bat_fail_msg", err=e, path=zip_path))
        return False


class UpdateDialog(QDialog):
    def __init__(self, latest_tag, title, body, download_url, parent=None):
        super().__init__(parent)
        self.latest_tag = latest_tag
        self.release_title = title
        self.release_body = body
        self.download_url = download_url
        self.download_thread = None

        self.setWindowTitle(t("upd_title"))
        self.setWindowIcon(get_app_icon())
        self.resize(540, 420)
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowContextHelpButtonHint)

        self._init_ui()

    def _init_ui(self):
        th = get_current_theme()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(14)

        # 头部
        header = QHBoxLayout()
        icon_lbl = QLabel()
        icon_lbl.setPixmap(get_icon("download", th["accent"], 32).pixmap(32, 32))
        header.addWidget(icon_lbl)

        title_box = QVBoxLayout()
        title_box.setSpacing(2)
        v_title = QLabel(t("upd_found_hdr", tag=self.latest_tag))
        v_title.setFont(get_standard_font(12, bold=True))
        v_title.setStyleSheet(f"color: {th['accent']};")

        sub_title = QLabel(t("upd_cur_ver", ver=APP_VERSION))
        sub_title.setStyleSheet(f"color: {th['text_muted']}; font-size: 11px;")
        title_box.addWidget(v_title)
        title_box.addWidget(sub_title)
        header.addLayout(title_box, 1)

        layout.addLayout(header)

        # 更新日志卡片
        log_lbl = QLabel(t("upd_notes_hdr"))
        log_lbl.setStyleSheet(f"color: {th['text_main']}; font-weight: 600; font-size: 12px;")
        layout.addWidget(log_lbl)

        self.log_edit = QTextEdit()
        self.log_edit.setReadOnly(True)
        self.log_edit.setPlainText(self.release_body or t("upd_notes_empty"))
        self.log_edit.setStyleSheet(f"""
            QTextEdit {{
                background-color: {th['bg_input']};
                color: {th['text_main']};
                border: 1px solid {th['border']};
                border-radius: 6px;
                padding: 10px;
                font-size: 12px;
                line-height: 1.5;
            }}
        """)
        layout.addWidget(self.log_edit, 1)

        # 进度条区 (初始隐藏)
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setTextVisible(True)
        self.progress_bar.setFixedHeight(18)
        self.progress_bar.setVisible(False)
        layout.addWidget(self.progress_bar)

        self.lbl_download_status = QLabel("")
        self.lbl_download_status.setStyleSheet(f"color: {th['text_muted']}; font-size: 11px;")
        self.lbl_download_status.setVisible(False)
        layout.addWidget(self.lbl_download_status)

        # 底部操作按钮
        btn_layout = QHBoxLayout()
        btn_layout.setSpacing(10)
        btn_layout.addStretch()

        self.btn_skip = QPushButton(t("upd_skip"))
        self.btn_skip.setIcon(get_icon("close", th["text_muted"], 14))
        self.btn_skip.clicked.connect(self.reject)
        btn_layout.addWidget(self.btn_skip)

        self.btn_update = QPushButton(t("upd_btn_go"))
        self.btn_update.setIcon(get_icon("download", th["accent_text"], 16))
        self.btn_update.setProperty("class", "primary")
        self.btn_update.clicked.connect(self._start_update)
        btn_layout.addWidget(self.btn_update)

        layout.addLayout(btn_layout)

    def _start_update(self):
        if not self.download_url:
            QMessageBox.information(
                self,
                t("notice"),
                t("upd_no_asset", tag=self.latest_tag)
            )
            return

        self.btn_update.setEnabled(False)
        self.btn_update.setText(t("upd_downloading"))
        self.btn_skip.setEnabled(False)
        self.progress_bar.setVisible(True)
        self.lbl_download_status.setVisible(True)
        self.lbl_download_status.setText(t("upd_connecting"))

        dest_zip = os.path.join(ROOT_DIR, "StarStream_Update.zip")
        self.download_thread = DownloadUpdateThread(self.download_url, dest_zip)
        self.download_thread.progress.connect(self._on_download_progress)
        self.download_thread.finished.connect(self._on_download_finished)
        self.download_thread.start()

    def _on_download_progress(self, percent, status_str):
        self.progress_bar.setValue(percent)
        self.lbl_download_status.setText(status_str)

    def _on_download_finished(self, success, result):
        if not success:
            QMessageBox.critical(self, t("upd_dl_fail_title"), t("upd_dl_fail_msg", err=result))
            self.btn_update.setEnabled(True)
            self.btn_update.setText(t("upd_retry"))
            self.btn_skip.setEnabled(True)
            return

        self.lbl_download_status.setText(t("upd_applying"))
        if not apply_zip_hot_update(self, result, remove_zip=True):
            self.btn_update.setEnabled(True)
            self.btn_skip.setEnabled(True)


class DirectPullUpdateDialog(QDialog):
    """免 GitHub Releases 的直接拉取覆盖热更新窗口 (支持局域网/直链 Zip、Git Pull、本地包覆盖)"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("直接拉取覆盖更新 (免安装包 / 免 GitHub)")
        self.setWindowIcon(get_app_icon())
        self.resize(560, 400)
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowContextHelpButtonHint)
        self.download_thread = None
        self._init_ui()

    def _init_ui(self):
        th = get_current_theme()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)

        mode_str = "EXE 独立程序" if getattr(sys, "frozen", False) else "Python 源码热加载模式"
        hdr = QLabel(f"当前版本: {APP_VERSION}  |  运行模式: {mode_str}")
        hdr.setFont(get_standard_font(11, bold=True))
        hdr.setStyleSheet(f"color: {th['accent']};")
        layout.addWidget(hdr)

        tip = QLabel("保留所有任务记录、配置与已下载文件，直接拉取最新代码或覆盖包热替换并重启。")
        tip.setWordWrap(True)
        tip.setStyleSheet(f"color: {th['text_muted']}; font-size: 11.5px;")
        layout.addWidget(tip)

        # 1. 局域网 / HTTP 直链拉取
        url_group = QGroupBox("方式一：局域网 / HTTP 直链拉取覆盖包")
        url_lay = QVBoxLayout(url_group)
        row_u = QHBoxLayout()
        self.ed_url = QLineEdit(config.get("update_source_url", ""))
        self.ed_url.setPlaceholderText("输入主机地址 (如 http://192.168.1.5:18910) 或 .zip 直链")
        row_u.addWidget(self.ed_url, 1)
        self.btn_pull_url = QPushButton("拉取并覆盖重启")
        self.btn_pull_url.setProperty("class", "primary")
        self.btn_pull_url.clicked.connect(self._pull_from_url)
        row_u.addWidget(self.btn_pull_url)
        url_lay.addLayout(row_u)
        layout.addWidget(url_group)

        # 2. 本地 Git 直接拉取 / 本地 Zip 覆盖
        ops_group = QGroupBox("方式二：Git 直接拉取 或 本地压缩包覆盖")
        ops_lay = QHBoxLayout(ops_group)
        self.btn_git_pull = QPushButton("Git Pull 直接拉取更新")
        self.btn_git_pull.clicked.connect(self._pull_from_git)
        has_git = os.path.isdir(os.path.join(ROOT_DIR, ".git"))
        self.btn_git_pull.setEnabled(has_git)
        if not has_git:
            self.btn_git_pull.setToolTip("当前目录未检测到 .git 仓库")
        ops_lay.addWidget(self.btn_git_pull)

        self.btn_local_zip = QPushButton("选择本地 .zip 覆盖更新")
        self.btn_local_zip.clicked.connect(self._apply_local_zip)
        ops_lay.addWidget(self.btn_local_zip)
        layout.addWidget(ops_group)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setVisible(False)
        layout.addWidget(self.progress_bar)

        self.log_box = QTextEdit()
        self.log_box.setReadOnly(True)
        self.log_box.setPlaceholderText("更新执行日志将显示在这里...")
        layout.addWidget(self.log_box, 1)

        btn_close = QPushButton("关闭")
        btn_close.clicked.connect(self.reject)
        row_b = QHBoxLayout()
        row_b.addStretch()
        row_b.addWidget(btn_close)
        layout.addLayout(row_b)

    def _append_log(self, msg: str):
        self.log_box.append(msg)

    def _pull_from_url(self):
        raw = self.ed_url.text().strip().rstrip("/")
        if not raw.startswith("http"):
            QMessageBox.warning(self, "提示", "请输入有效的 http:// 或 https:// 更新源地址")
            return
        config.set("update_source_url", raw)
        dl_url = raw if raw.lower().endswith(".zip") else f"{raw}/api/update/pc/latest.zip"
        self._append_log(f"正在从 {dl_url} 拉取更新包...")
        self.btn_pull_url.setEnabled(False)
        self.progress_bar.setVisible(True)
        self.progress_bar.setValue(0)
        dest_zip = os.path.join(ROOT_DIR, "StarStream_Update.zip")
        self.download_thread = DownloadUpdateThread(dl_url, dest_zip)
        self.download_thread.progress.connect(lambda pct, st: (self.progress_bar.setValue(pct), self._append_log(f"进度 {pct}% - {st}") if pct in (25, 50, 75, 100) else None))
        self.download_thread.finished.connect(self._on_url_pull_done)
        self.download_thread.start()

    def _on_url_pull_done(self, ok: bool, res: str):
        self.btn_pull_url.setEnabled(True)
        if not ok:
            self._append_log(f"拉取失败: {res}")
            QMessageBox.critical(self, "拉取失败", f"无法下载更新包：\n{res}")
            return
        self._append_log("拉取完成，正在执行覆盖解压并重启...")
        apply_zip_hot_update(self, res, remove_zip=True)

    def _pull_from_git(self):
        self._append_log("正在执行 git pull --ff-only ...")
        flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        try:
            res = subprocess.run(
                ["git", "pull", "--ff-only"],
                cwd=ROOT_DIR,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                creationflags=flags,
                timeout=30,
            )
            out = (res.stdout or "").strip()
            self._append_log(out or f"退出码: {res.returncode}")
            if res.returncode != 0:
                QMessageBox.warning(self, "Git 拉取提示", f"Git 拉取未完成：\n{out}")
                return
            if "Already up to date" in out or "已经是最新的" in out:
                QMessageBox.information(self, "提示", "当前仓库代码已是最新状态。")
                return
            if getattr(sys, "frozen", False):
                QMessageBox.information(self, "源码已拉取", "仓库源码已更新到最新！当前运行的是打包版 EXE，如需生效请使用 run_app.py 启动或重新打包 EXE。")
                return
            if QMessageBox.question(self, "拉取成功", "代码已覆盖更新完成，是否立即重启星流客户端？") == QMessageBox.Yes:
                bat_path = os.path.join(ROOT_DIR, "restart_py.bat")
                with open(bat_path, "w", encoding="ansi", errors="ignore") as f:
                    f.write("@echo off\r\ntimeout /t 1 /nobreak >nul\r\n")
                    f.write(f'start "" "{sys.executable}" "{os.path.join(ROOT_DIR, "run_app.py")}"\r\ndel "%~f0"\r\nexit\r\n')
                subprocess.Popen(["cmd.exe", "/c", bat_path], cwd=ROOT_DIR, creationflags=flags)
                QApplication.instance().quit()
        except Exception as e:
            self._append_log(f"执行异常: {e}")

    def _apply_local_zip(self):
        path, _ = QFileDialog.getOpenFileName(self, "选择更新压缩包", ROOT_DIR, "Zip Archives (*.zip)")
        if not path:
            return
        self._append_log(f"准备使用本地包覆盖: {path}")
        apply_zip_hot_update(self, path, remove_zip=False)
