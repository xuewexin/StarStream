"""
StarStream Downloader - Unified Site Config & Preferences Dialog
网站默认配置与偏好记忆统一管理窗口：
- 合并为单页一体化配置，按网络域名分组折叠展示旗下所有保留/排除偏好
- 支持随时修改已有站点规则与已保存的偏好条目（含去广告与令牌刷新开关、排除偏好）
"""
from PyQt5.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
    QComboBox, QTreeWidget, QTreeWidgetItem, QHeaderView, QGroupBox,
    QFormLayout, QMessageBox, QSpinBox
)
from PyQt5.QtCore import Qt
from PyQt5.QtGui import QColor

from catcatch_app.core.config import config, extract_site_domain
from catcatch_app.ui.icons import get_icon, get_app_icon
from catcatch_app.ui.styles import get_current_theme


DOWNLOAD_TYPE_OPTIONS = [
    ("auto", "自动识别"),
    ("m3u8", "优先流媒体 (M3U8)"),
    ("video", "优先视频直链 (MP4/MKV)"),
    ("audio", "优先音频 (MP3/M4A)"),
    ("image", "优先图片/图集"),
    ("file", "常规文件/压缩包"),
]

TARGET_FORMAT_OPTIONS = [
    ("auto", "自动 (默认 MP4)"),
    ("mp4", "MP4"),
    ("mkv", "MKV"),
    ("mov", "MOV"),
    ("ts", "TS"),
    ("flv", "FLV"),
    ("mp3", "MP3 (转音频)"),
    ("m4a", "M4A (转音频)"),
    ("original", "保持原格式"),
]


class SiteConfigAndPrefsDialog(QDialog):
    def __init__(self, parent=None, initial_url="", initial_title="", initial_video_url="", initial_tab=0):
        super().__init__(parent)
        self._editing_pref_id = ""
        self._expanded_domains = set()
        if initial_url:
            d0 = extract_site_domain(initial_url)
            if d0:
                self._expanded_domains.add(d0)

        self.setWindowTitle("网站规则与下载偏好统一管理")
        self.setWindowIcon(get_app_icon())
        self.resize(840, 660)
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowContextHelpButtonHint)

        self._init_ui(initial_url, initial_title, initial_video_url)
        self._refresh_tree()

    def _init_ui(self, initial_url, initial_title, initial_video_url):
        th = get_current_theme()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)

        # ==================== 上半区：同一网站的默认规则 + 偏好录入/编辑 ====================
        edit_grp = QGroupBox("当前网站默认配置与偏好规则（同域名统一归类保存，可点击下方列表条目修改）")
        ef = QFormLayout(edit_grp)
        ef.setSpacing(8)

        self.ed_domain_or_page = QLineEdit(initial_url)
        self.ed_domain_or_page.setPlaceholderText("输入网站域名或参考网页地址，如 https://example.com/video/123")
        ef.addRow("网站/参考网页:", self.ed_domain_or_page)

        # 站点级默认配置行
        site_row = QHBoxLayout()
        self.cmb_dl_type = QComboBox()
        for k, lbl in DOWNLOAD_TYPE_OPTIONS:
            self.cmb_dl_type.addItem(lbl, k)
        self.cmb_cfg_fmt = QComboBox()
        for k, lbl in TARGET_FORMAT_OPTIONS:
            self.cmb_cfg_fmt.addItem(lbl, k)
        self.ed_cfg_proxy = QLineEdit()
        self.ed_cfg_proxy.setPlaceholderText("代理 (留空跟随全局 / DIRECT)")

        site_row.addWidget(QLabel("类型:"))
        site_row.addWidget(self.cmb_dl_type)
        site_row.addWidget(QLabel("格式:"))
        site_row.addWidget(self.cmb_cfg_fmt)
        site_row.addWidget(self.ed_cfg_proxy, 1)
        ef.addRow("域名默认下载:", site_row)

        sw_row = QHBoxLayout()
        self.cmb_ads = QComboBox()
        self.cmb_ads.addItem("去广告: 开启 (默认)", True)
        self.cmb_ads.addItem("去广告: 关闭 (保留全部分片)", False)

        self.cmb_tok = QComboBox()
        self.cmb_tok.addItem("自动刷新令牌: 跟随全局", None)
        self.cmb_tok.addItem("自动刷新令牌: 开启", True)
        self.cmb_tok.addItem("自动刷新令牌: 关闭", False)

        btn_save_cfg = QPushButton("保存域名默认配置")
        btn_save_cfg.clicked.connect(self._save_site_config)

        sw_row.addWidget(self.cmb_ads)
        sw_row.addWidget(self.cmb_tok)
        sw_row.addStretch()
        sw_row.addWidget(btn_save_cfg)
        ef.addRow("广告与令牌策略:", sw_row)

        # 偏好记忆（可添加多条 · 支持设置优先级与优先/排除模式）
        pref_r1 = QHBoxLayout()
        self.cmb_pref_mode = QComboBox()
        self.cmb_pref_mode.addItem("优先保留偏好 (优先抓取该位置名称与视频)", "prefer")
        self.cmb_pref_mode.addItem("排除偏好 (屏蔽匹配的资源/广告流或关键词)", "exclude")
        self.ed_pref_title = QLineEdit(initial_title)
        self.ed_pref_title.setPlaceholderText("正片正确名称，或需排除的资源标题关键词（如：片头广告）")
        self.sp_priority = QSpinBox()
        self.sp_priority.setRange(0, 999)
        self.sp_priority.setValue(0)
        self.sp_priority.setToolTip("优先级数字越大越先匹配（0 表示默认按时间先后顺序）")
        self.sp_priority.setPrefix("优先级:")
        pref_r1.addWidget(self.cmb_pref_mode)
        pref_r1.addWidget(self.ed_pref_title, 1)
        pref_r1.addWidget(self.sp_priority)
        ef.addRow("偏好类型与名称:", pref_r1)

        self.ed_pref_video = QLineEdit(initial_video_url)
        self.ed_pref_video.setPlaceholderText("视频流地址或位置特征，如 https://cdn.example.com/media/1080p.m3u8")
        ef.addRow("视频流地址/位置:", self.ed_pref_video)

        loc_r = QHBoxLayout()
        self.ed_pref_tloc = QLineEdit()
        self.ed_pref_tloc.setPlaceholderText("标题网页位置 (可选，留空自动探测，如 id:title_box>h1)")
        self.ed_pref_vloc = QLineEdit()
        self.ed_pref_vloc.setPlaceholderText("视频网页位置 (可选，如 tag:video_source 或 path:/media/)")
        loc_r.addWidget(self.ed_pref_tloc, 1)
        loc_r.addWidget(self.ed_pref_vloc, 1)
        ef.addRow("网页位置定位:", loc_r)

        act_r = QHBoxLayout()
        self.lbl_edit_hint = QLabel("新增偏好条目")
        self.lbl_edit_hint.setStyleSheet(f"color:{th['accent']};font-size:11.5px;font-weight:600;")
        act_r.addWidget(self.lbl_edit_hint)
        act_r.addStretch()

        self.btn_cancel_edit = QPushButton("取消编辑")
        self.btn_cancel_edit.setVisible(False)
        self.btn_cancel_edit.clicked.connect(self._clear_pref_edit)
        act_r.addWidget(self.btn_cancel_edit)

        self.btn_save_pref = QPushButton("添加偏好到该域名下")
        self.btn_save_pref.setProperty("class", "primary")
        self.btn_save_pref.clicked.connect(self._save_site_pref)
        act_r.addWidget(self.btn_save_pref)
        ef.addRow("偏好操作:", act_r)

        layout.addWidget(edit_grp)

        # ==================== 下半区：按域名折叠展示的统一列表 ====================
        tree_hdr = QHBoxLayout()
        lbl_tree = QLabel("已保存的域名规则与偏好（点击域名左侧箭头折叠/展开旗下偏好，点击条目可直接修改）：")
        lbl_tree.setStyleSheet(f"color:{th['text_muted']};font-size:11.5px;")
        tree_hdr.addWidget(lbl_tree, 1)

        btn_exp_all = QPushButton("全部展开")
        btn_exp_all.clicked.connect(lambda: self.tree.expandAll())
        btn_col_all = QPushButton("全部折叠")
        btn_col_all.clicked.connect(lambda: self.tree.collapseAll())
        tree_hdr.addWidget(btn_exp_all)
        tree_hdr.addWidget(btn_col_all)
        layout.addLayout(tree_hdr)

        self.tree = QTreeWidget()
        self.tree.setColumnCount(5)
        self.tree.setHeaderLabels(["域名 / 偏好类型", "名称或关键词", "定位特征 / 配置摘要", "视频地址 / 代理", "去广告 · 令牌 · 格式"])
        self.tree.header().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.tree.header().setSectionResizeMode(1, QHeaderView.Stretch)
        self.tree.header().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.tree.header().setSectionResizeMode(3, QHeaderView.Stretch)
        self.tree.header().setSectionResizeMode(4, QHeaderView.ResizeToContents)
        self.tree.itemClicked.connect(self._on_tree_item_clicked)
        self.tree.itemExpanded.connect(self._on_domain_expanded)
        self.tree.itemCollapsed.connect(self._on_domain_collapsed)
        layout.addWidget(self.tree, 1)

        bot = QHBoxLayout()
        btn_del = QPushButton("删除选中域名规则或偏好")
        btn_del.setIcon(get_icon("trash", "#f87171", 15))
        btn_del.clicked.connect(self._delete_selected)
        bot.addWidget(btn_del)
        bot.addStretch()
        btn_close = QPushButton("完成")
        btn_close.clicked.connect(self.accept)
        bot.addWidget(btn_close)
        layout.addLayout(bot)

    def _on_domain_expanded(self, item):
        kind, val = item.data(0, Qt.UserRole) or ("", "")
        if kind == "domain" and val:
            self._expanded_domains.add(val)

    def _on_domain_collapsed(self, item):
        kind, val = item.data(0, Qt.UserRole) or ("", "")
        if kind == "domain" and val in self._expanded_domains:
            self._expanded_domains.discard(val)

    def _refresh_tree(self):
        self.tree.clear()
        cfgs = config.get("site_configs") or {}
        prefs = config.get_site_preferences() or []

        domains = list(cfgs.keys())
        for p in prefs:
            d = (p.get("domain") or "").lower()
            if d and d not in domains:
                domains.append(d)

        for dom in domains:
            c = cfgs.get(dom) or {}
            dom_prefs = [p for p in prefs if (p.get("domain") or "").lower() == dom.lower()]
            dl_t = c.get("download_type", "auto")
            t_fmt = c.get("target_format", "auto")
            ads_on = c.get("auto_filter_ads", True)
            tok = c.get("token_refresh")
            tok_s = "跟随全局" if tok is None else ("开" if tok else "关")
            proxy_s = c.get("proxy", "") or "跟随全局"

            parent = QTreeWidgetItem([
                f"{dom}",
                "同站容器 (1条规则 + " + f"{len(dom_prefs)}条偏好)",
                "--",
                "--",
                "点击下方条目单独修改",
            ])
            parent.setData(0, Qt.UserRole, ("domain", dom))
            f0 = parent.font(0)
            f0.setBold(True)
            parent.setFont(0, f0)

            rule_item = QTreeWidgetItem([
                "[网站规则 · 唯一]",
                "此域名默认下载策略",
                f"类型:{dl_t}",
                proxy_s,
                f"删广告:{'开' if ads_on else '关'} | 令牌:{tok_s} | {t_fmt}",
            ])
            rule_item.setData(0, Qt.UserRole, ("rule", dom))
            rule_item.setForeground(0, QColor("#fbbf24"))
            parent.addChild(rule_item)

            for idx_p, p in enumerate(dom_prefs):
                is_excl = (p.get("pref_mode") or "prefer") == "exclude"
                prio = int(p.get("priority") or 0)
                prio_lbl = f"P{prio}" if prio > 0 else f"#{idx_p + 1}(时间)"
                tag = f"[排除|{prio_lbl}]" if is_excl else f"[偏好|{prio_lbl}]"
                loc_parts = []
                if p.get("title_locator"):
                    loc_parts.append(f"标:{p['title_locator']}")
                if p.get("video_locator"):
                    loc_parts.append(f"流:{p['video_locator']}")
                if not loc_parts:
                    loc_parts.append(f"{p.get('video_host', '')}{p.get('video_path_prefix', '')}")
                p_ads = p.get("auto_filter_ads")
                p_tok = p.get("token_refresh")
                ads_txt = "继承" if p_ads is None else ("开" if p_ads else "关")
                tok_txt = "继承" if p_tok is None else ("开" if p_tok else "关")

                child = QTreeWidgetItem([
                    tag,
                    p.get("title", "") or "(按位置/链接匹配)",
                    " | ".join(x for x in loc_parts if x) or "--",
                    p.get("video_url", "") or "--",
                    f"删广告:{ads_txt} | 令牌:{tok_txt} | {p.get('target_format', '') or 'auto'}",
                ])
                child.setData(0, Qt.UserRole, ("pref", p.get("id", "")))
                if is_excl:
                    child.setForeground(0, QColor("#f87171"))
                else:
                    child.setForeground(0, QColor("#38bdf8"))
                parent.addChild(child)

            self.tree.addTopLevelItem(parent)
            if dom in self._expanded_domains:
                parent.setExpanded(True)

    def _on_tree_item_clicked(self, item, _col):
        kind, val = item.data(0, Qt.UserRole) or ("", "")
        if kind in ("domain", "rule"):
            dom = val
            c = config.get_site_config(dom)
            self.ed_domain_or_page.setText(dom)
            self._load_site_cfg_to_form(c)
            self._clear_pref_edit()
        elif kind == "pref":
            p = next((x for x in (config.get_site_preferences() or []) if x.get("id") == val), None)
            if not p:
                return
            self._editing_pref_id = p.get("id", "")
            self.ed_domain_or_page.setText(p.get("page_url") or p.get("domain") or "")
            self._load_site_cfg_to_form(config.get_site_config(p.get("domain", "")))

            m_idx = self.cmb_pref_mode.findData(p.get("pref_mode") or "prefer")
            if m_idx >= 0:
                self.cmb_pref_mode.setCurrentIndex(m_idx)
            self.sp_priority.setValue(int(p.get("priority") or 0))
            self.ed_pref_title.setText(p.get("title", ""))
            self.ed_pref_video.setText(p.get("video_url", ""))
            self.ed_pref_tloc.setText(p.get("title_locator", ""))
            self.ed_pref_vloc.setText(p.get("video_locator", ""))

            fmt_v = p.get("target_format") or "auto"
            f_idx = self.cmb_cfg_fmt.findData(fmt_v)
            if f_idx >= 0:
                self.cmb_cfg_fmt.setCurrentIndex(f_idx)
            if p.get("auto_filter_ads") is not None:
                a_idx = self.cmb_ads.findData(bool(p.get("auto_filter_ads")))
                if a_idx >= 0:
                    self.cmb_ads.setCurrentIndex(a_idx)
            if p.get("token_refresh") is not None:
                t_idx = self.cmb_tok.findData(bool(p.get("token_refresh")))
                if t_idx >= 0:
                    self.cmb_tok.setCurrentIndex(t_idx)

            self.lbl_edit_hint.setText(f"正在编辑已存偏好 [{p.get('domain')}]")
            self.btn_save_pref.setText("更新此偏好")
            self.btn_cancel_edit.setVisible(True)

    def _load_site_cfg_to_form(self, c: dict):
        c = c or {}
        idx1 = self.cmb_dl_type.findData(c.get("download_type", "auto"))
        if idx1 >= 0:
            self.cmb_dl_type.setCurrentIndex(idx1)
        idx2 = self.cmb_cfg_fmt.findData(c.get("target_format", "auto"))
        if idx2 >= 0:
            self.cmb_cfg_fmt.setCurrentIndex(idx2)
        self.ed_cfg_proxy.setText(c.get("proxy", ""))
        ads_idx = self.cmb_ads.findData(bool(c.get("auto_filter_ads", True)))
        if ads_idx >= 0:
            self.cmb_ads.setCurrentIndex(ads_idx)
        tok_idx = self.cmb_tok.findData(c.get("token_refresh"))
        if tok_idx >= 0:
            self.cmb_tok.setCurrentIndex(tok_idx)

    def _clear_pref_edit(self):
        self._editing_pref_id = ""
        self.sp_priority.setValue(0)
        self.lbl_edit_hint.setText("新增偏好条目")
        self.btn_save_pref.setText("添加偏好到该域名下")
        self.btn_cancel_edit.setVisible(False)

    def _save_site_config(self):
        dom = extract_site_domain(self.ed_domain_or_page.text().strip())
        if not dom:
            QMessageBox.information(self, "提示", "请输入有效的网站域名或网址")
            return
        cfg = {
            "download_type": str(self.cmb_dl_type.currentData() or "auto"),
            "target_format": str(self.cmb_cfg_fmt.currentData() or "auto"),
            "proxy": self.ed_cfg_proxy.text().strip(),
            "auto_filter_ads": bool(self.cmb_ads.currentData()),
            "token_refresh": self.cmb_tok.currentData(),
        }
        config.set_site_config(dom, cfg)
        self._expanded_domains.add(dom)
        self._refresh_tree()

    def _save_site_pref(self):
        page_u = self.ed_domain_or_page.text().strip()
        dom = extract_site_domain(page_u)
        title = self.ed_pref_title.text().strip()
        v_url = self.ed_pref_video.text().strip()
        t_loc = self.ed_pref_tloc.text().strip()
        v_loc = self.ed_pref_vloc.text().strip()
        pref_mode = str(self.cmb_pref_mode.currentData() or "prefer")
        if not dom or (not title and not v_url and not t_loc and not v_loc):
            QMessageBox.information(self, "提示", "请填写网站域名/地址，以及名称、视频地址或网页位置之一")
            return

        # 若尚未设置该域名的默认配置，同时按当前选项初始化一条默认配置
        if not config.get_site_config(dom):
            config.set_site_config(dom, {
                "download_type": str(self.cmb_dl_type.currentData() or "auto"),
                "target_format": str(self.cmb_cfg_fmt.currentData() or "auto"),
                "proxy": self.ed_cfg_proxy.text().strip(),
                "auto_filter_ads": bool(self.cmb_ads.currentData()),
                "token_refresh": self.cmb_tok.currentData(),
            })

        html_txt = ""
        if pref_mode == "prefer" and page_u.startswith(("http://", "https://")) and (not t_loc or not v_loc):
            try:
                from catcatch_app.core.video_parser import _build_session, _fetch_with_proxy_fallback
                sess = _build_session(page_u)
                r, _ = _fetch_with_proxy_fallback(sess, page_u, timeout=6)
                if r is not None and r.status_code == 200:
                    html_txt = r.text or ""
            except Exception:
                pass

        t_fmt = str(self.cmb_cfg_fmt.currentData() or "")
        saved = config.record_site_preference(
            page_url=page_u,
            title=title,
            video_url=v_url,
            target_format="" if t_fmt in ("auto", "original") else t_fmt,
            title_locator=t_loc,
            video_locator=v_loc,
            html_text=html_txt,
            pref_mode=pref_mode,
            auto_filter_ads=self.cmb_ads.currentData(),
            token_refresh=self.cmb_tok.currentData(),
            pref_id=self._editing_pref_id,
            priority=int(self.sp_priority.value()),
        )
        if saved:
            if not t_loc and saved.get("title_locator"):
                self.ed_pref_tloc.setText(saved["title_locator"])
            if not v_loc and saved.get("video_locator"):
                self.ed_pref_vloc.setText(saved["video_locator"])
            self._expanded_domains.add(dom)
        self._clear_pref_edit()
        self._refresh_tree()

    def _delete_selected(self):
        items = self.tree.selectedItems()
        if not items:
            return
        for it in items:
            kind, val = it.data(0, Qt.UserRole) or ("", "")
            if kind == "pref" and val:
                config.delete_site_preference(val)
            elif kind == "rule" and val:
                config.delete_site_config(val)
            elif kind == "domain" and val:
                if QMessageBox.question(
                    self, "确认删除",
                    f"确定删除域名「{val}」的默认配置及旗下全部偏好记录吗？",
                    QMessageBox.Yes | QMessageBox.No, QMessageBox.No
                ) == QMessageBox.Yes:
                    config.delete_site_config(val)
                    for p in list(config.get_site_preferences(val)):
                        config.delete_site_preference(p.get("id", ""))
        self._clear_pref_edit()
        self._refresh_tree()
