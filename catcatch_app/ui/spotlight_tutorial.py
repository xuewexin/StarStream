"""
StarStream Downloader - Interactive Spotlight Tutorial Overlay
圈出一个按键一个按键进行交互式教学的新手引导遮罩层
"""
from PyQt5.QtWidgets import QWidget, QLabel, QPushButton, QVBoxLayout, QHBoxLayout, QFrame
from PyQt5.QtCore import Qt, QRect, QRectF, QEvent
from PyQt5.QtGui import QPainter, QPainterPath, QColor, QPen

from catcatch_app.core.config import config
from catcatch_app.ui.styles import get_current_theme


class SpotlightTutorialOverlay(QWidget):
    """覆盖在主窗口上的聚光灯按键逐个引导组件"""
    def __init__(self, main_window):
        super().__init__(main_window)
        self.mw = main_window
        self.steps = self._build_steps()
        self.step_idx = 0

        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, False)
        self.setGeometry(main_window.rect())
        main_window.installEventFilter(self)

        th = get_current_theme()
        self.card = QFrame(self)
        self.card.setFixedWidth(340)
        self.card.setStyleSheet(
            f"QFrame {{ background-color: {th['bg_panel']}; border: 2px solid {th['accent']}; "
            f"border-radius: 12px; }}"
        )
        cl = QVBoxLayout(self.card)
        cl.setContentsMargins(16, 14, 16, 14)
        cl.setSpacing(8)

        self.lbl_badge = QLabel("步骤 1")
        self.lbl_badge.setStyleSheet(f"color: {th['accent']}; font-size: 11.5px; font-weight: 700; border: none; background: transparent;")
        cl.addWidget(self.lbl_badge)

        self.lbl_title = QLabel("")
        self.lbl_title.setStyleSheet(f"color: {th['text_main']}; font-size: 15px; font-weight: 700; border: none; background: transparent;")
        self.lbl_title.setWordWrap(True)
        cl.addWidget(self.lbl_title)

        self.lbl_desc = QLabel("")
        self.lbl_desc.setStyleSheet(f"color: {th['text_muted']}; font-size: 12.5px; line-height: 1.5; border: none; background: transparent;")
        self.lbl_desc.setWordWrap(True)
        cl.addWidget(self.lbl_desc)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        self.btn_skip = QPushButton("跳过")
        self.btn_skip.clicked.connect(self.finish_tutorial)
        btn_row.addWidget(self.btn_skip)

        btn_row.addStretch()
        self.btn_prev = QPushButton("上一步")
        self.btn_prev.clicked.connect(self._prev_step)
        btn_row.addWidget(self.btn_prev)

        self.btn_next = QPushButton("下一步")
        self.btn_next.setProperty("class", "primary")
        self.btn_next.clicked.connect(self._next_step)
        btn_row.addWidget(self.btn_next)
        cl.addLayout(btn_row)

        self._apply_step()
        self.show()
        self.raise_()

    def _build_steps(self):
        return [
            (lambda: self.mw.toolbar.widgetForAction(self.mw.act_new),
             "新建下载任务",
             "点击此按钮可直接粘贴 M3U8、MP4、音频、图片或文档直链，同时支持快速编辑片段与去广告。"),
            (lambda: self.mw.toolbar.widgetForAction(self.mw.act_parser),
             "全网视频 / 合集深度解析",
             "粘贴网页播放地址即可提取真实直链、抓出 B站/影视多集列表，并自动应用你的网站偏好。"),
            (lambda: self.mw.toolbar.widgetForAction(self.mw.act_start),
             "开始 / 继续下载",
             "选中列表任务后点此立即开始或断点续传，多线程并发与自适应限速突破会同步生效。"),
            (lambda: self.mw.btn_more_tools,
             "更多工具箱与分片管理",
             "收纳了 FFmpeg 超级工具箱、批量转换、临时分片管理、缓存清理、桌面悬浮球和扩展安装教程。"),
            (lambda: self.mw.toolbar.widgetForAction(self.mw.act_proxy),
             "多节点代理一键配置",
             "可配置直连、跟随系统或 Clash/v2rayN/sing-box 代理池，支持自动探活与智能分流。"),
            (lambda: self.mw.toolbar.widgetForAction(self.mw.act_settings),
             "系统设置与网站偏好中心",
             "可管理并发线程、全局令牌刷新开关、自动去广告、网站默认配置与视频名称位置记忆。"),
            (lambda: self.mw.btn_theme,
             "皮肤主题与多语言",
             "支持深色/浅色等 5 套高对比度主题、自定义背景壁纸与 10 国语言即时切换。"),
            (lambda: self.mw.table,
             "下载任务列表与详情操作",
             "右键或双击任务可打开「任务详情与编辑」，查看报错、未下载分片、修改名字/代理/格式、关闭单任务令牌刷新或一键补齐分片。"),
        ]

    def eventFilter(self, obj, event):
        if obj is self.mw and event.type() in (QEvent.Resize, QEvent.Move):
            self.setGeometry(self.mw.rect())
            self._position_card()
            self.update()
        return super().eventFilter(obj, event)

    def _target_rect(self) -> QRect:
        getter = self.steps[self.step_idx][0]
        w = None
        try:
            w = getter()
        except Exception:
            w = None
        if w is not None and w.isVisible():
            tl = w.mapTo(self.mw, w.rect().topLeft())
            r = QRect(tl, w.size())
            # 列表区域过大时仅圈出表头与前几行区域以免遮挡文字卡片
            if w is self.mw.table and r.height() > 180:
                r.setHeight(150)
            return r.adjusted(-6, -6, 6, 6)
        return QRect(self.width() // 2 - 80, 50, 160, 44)

    def _apply_step(self):
        _, title, desc = self.steps[self.step_idx]
        self.lbl_badge.setText(f"按钮教学 {self.step_idx + 1} / {len(self.steps)}")
        self.lbl_title.setText(title)
        self.lbl_desc.setText(desc)
        self.btn_prev.setVisible(self.step_idx > 0)
        self.btn_next.setText("完成教学" if self.step_idx == len(self.steps) - 1 else "下一步")
        self.card.adjustSize()
        self._position_card()
        self.update()

    def _position_card(self):
        hole = self._target_rect()
        cw, ch = self.card.width(), max(160, self.card.sizeHint().height())
        x = max(16, min(self.width() - cw - 16, hole.center().x() - cw // 2))
        y_below = hole.bottom() + 16
        y_above = hole.top() - ch - 16
        if y_below + ch <= self.height() - 16:
            y = y_below
        elif y_above >= 16:
            y = y_above
        else:
            y = max(16, min(self.height() - ch - 16, self.height() // 2 - ch // 2))
        self.card.move(x, y)

    def _prev_step(self):
        if self.step_idx > 0:
            self.step_idx -= 1
            self._apply_step()

    def _next_step(self):
        if self.step_idx < len(self.steps) - 1:
            self.step_idx += 1
            self._apply_step()
        else:
            self.finish_tutorial()

    def finish_tutorial(self):
        config.set("has_seen_spotlight_guide", True)
        try:
            self.mw.removeEventFilter(self)
        except Exception:
            pass
        self.hide()
        self.deleteLater()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        hole = self._target_rect()

        outer = QPainterPath()
        outer.setFillRule(Qt.OddEvenFill)
        outer.addRect(QRectF(self.rect()))
        radius = min(hole.width(), hole.height()) / 2.0 if max(hole.width(), hole.height()) < 96 else 12.0
        outer.addRoundedRect(QRectF(hole), radius, radius)

        painter.fillPath(outer, QColor(8, 12, 22, 185))

        th = get_current_theme()
        pen = QPen(QColor(th.get("accent", "#38bdf8")), 3.0)
        painter.setPen(pen)
        painter.drawRoundedRect(QRectF(hole), radius, radius)
        painter.end()
