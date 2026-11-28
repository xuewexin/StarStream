"""
CatCatch Downloader - Mobile LAN Connect & QR Code Dialog (手机局域网互联与扫码推流)
生成高清晰度二维码与局域网 IP 直达链接，支持手机跨端无线提交视频下载任务
"""
import socket
import webbrowser
from io import BytesIO
from PyQt5.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QApplication, QMessageBox, QFrame
)
from PyQt5.QtCore import Qt
from PyQt5.QtGui import QPixmap

from catcatch_app.core.config import config
from catcatch_app.core.i18n import t
from catcatch_app.ui.icons import get_icon, get_app_icon
from catcatch_app.ui.styles import get_current_theme, get_standard_font


def get_local_lan_ip():
    """获取本机当前在局域网 Wi-Fi / 有线连接中的真实 IPv4 地址"""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


class MobileConnectDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(t("mob_title"))
        self.setWindowIcon(get_app_icon())
        self.setFixedWidth(440)
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowContextHelpButtonHint)

        self.lan_ip = get_local_lan_ip()
        self.port = int(config.get("server_port", 18910))
        self.mobile_url = f"http://{self.lan_ip}:{self.port}"
        self.cur_theme = get_current_theme()

        self._init_ui()

    def _init_ui(self):
        th = self.cur_theme
        layout = QVBoxLayout(self)
        layout.setSpacing(14)
        layout.setContentsMargins(24, 20, 24, 20)

        title_row = QHBoxLayout()
        title_icon = QLabel()
        title_icon.setPixmap(get_icon("phone", "#22c55e", 20).pixmap(20, 20))
        title_lbl = QLabel(t("mob_hdr"))
        title_lbl.setFont(get_standard_font(12, bold=True))
        title_lbl.setStyleSheet(f"color: {th['text']};")
        title_row.addWidget(title_icon)
        title_row.addWidget(title_lbl, 1)
        layout.addLayout(title_row)

        desc_lbl = QLabel(t("mob_desc"))
        desc_lbl.setStyleSheet(f"color: {th['text_muted']}; font-size: 12px; line-height: 1.4;")
        desc_lbl.setWordWrap(True)
        layout.addWidget(desc_lbl)

        qr_frame = QFrame()
        qr_frame.setObjectName("qrCard")
        qr_frame.setStyleSheet(f"""
            QFrame#qrCard {{
                background: {th['bg_card']};
                border: 1px solid {th['border']};
                border-radius: 12px;
            }}
        """)
        qr_layout = QVBoxLayout(qr_frame)
        qr_layout.setContentsMargins(14, 14, 14, 14)
        qr_layout.setAlignment(Qt.AlignCenter)

        self.qr_label = QLabel()
        self.qr_label.setAlignment(Qt.AlignCenter)
        self._render_qr_code()
        qr_layout.addWidget(self.qr_label)

        layout.addWidget(qr_frame)

        url_box = QFrame()
        url_box.setObjectName("urlBox")
        url_box.setStyleSheet(f"""
            QFrame#urlBox {{
                background: {th['bg_panel']};
                border: 1px solid {th['border']};
                border-radius: 8px;
            }}
        """)
        url_row = QHBoxLayout(url_box)
        url_row.setContentsMargins(12, 8, 12, 8)

        self.lbl_url = QLabel(self.mobile_url)
        self.lbl_url.setFont(get_standard_font(11, bold=True))
        self.lbl_url.setStyleSheet(f"color: {th['accent']}; border: none;")
        url_row.addWidget(self.lbl_url, 1)

        copy_btn = QPushButton(t("mob_copy"))
        copy_btn.setFixedWidth(68)
        copy_btn.clicked.connect(self._copy_url)
        url_row.addWidget(copy_btn)

        layout.addWidget(url_box)

        btn_row = QHBoxLayout()
        open_browser_btn = QPushButton(t("mob_open_pc"))
        open_browser_btn.setIcon(get_icon("globe", th["accent"], 14))
        open_browser_btn.clicked.connect(lambda: webbrowser.open(self.mobile_url))

        close_btn = QPushButton(t("mob_close"))
        close_btn.clicked.connect(self.accept)

        btn_row.addWidget(open_browser_btn)
        btn_row.addWidget(close_btn)
        layout.addLayout(btn_row)

    def _render_qr_code(self):
        th = self.cur_theme
        try:
            import qrcode
            qr = qrcode.QRCode(box_size=6, border=2)
            qr.add_data(self.mobile_url)
            qr.make(fit=True)
            img = qr.make_image(fill_color=th["accent"], back_color=th["bg_card"])
            buf = BytesIO()
            img.save(buf, format="PNG")
            buf.seek(0)

            pix = QPixmap()
            pix.loadFromData(buf.getvalue(), "PNG")
            self.qr_label.setPixmap(pix)
        except Exception as e:
            self.qr_label.setText(t("mob_qr_fail", err=e))
            self.qr_label.setStyleSheet("color: #ef4444; font-size: 11px;")

    def _copy_url(self):
        clipboard = QApplication.clipboard()
        clipboard.setText(self.mobile_url)
        QMessageBox.information(self, t("mob_copy_ok"), t("mob_copy_msg", url=self.mobile_url))
