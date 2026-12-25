"""
CatCatch Downloader - Theme Engine & Custom Background Styling
支持多款精致主题切换 (暗黑曜石、暗夜星河、青黛碧玉、赛博暗金、皓月晨曦) 与自定义壁纸半透明毛玻璃特效
"""
import hashlib
import math
import os
import struct
import sys
import tempfile
import zlib
from PyQt5.QtGui import QFont, QPalette, QColor
from catcatch_app.core.config import config


_INDICATOR_ICON_CACHE = {}


def _parse_hex_rgb(hex_color, fallback=(255, 255, 255)):
    s = (hex_color or "").strip().lstrip("#")
    if len(s) == 6:
        try:
            return int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16)
        except ValueError:
            pass
    return fallback


def _dist_point_to_segment(px, py, ax, ay, bx, by):
    vx, vy = bx - ax, by - ay
    wx, wy = px - ax, py - ay
    seg_len2 = vx * vx + vy * vy
    if seg_len2 <= 1e-9:
        return math.hypot(px - ax, py - ay)
    t_val = max(0.0, min(1.0, (wx * vx + wy * vy) / seg_len2))
    proj_x = ax + t_val * vx
    proj_y = ay + t_val * vy
    return math.hypot(px - proj_x, py - proj_y)


def _write_rgba_png(path, width, height, rgba_bytes):
    def _chunk(tag, data):
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack("!I", len(data)) + tag + data + struct.pack("!I", crc)

    raw_rows = bytearray()
    stride = width * 4
    for y in range(height):
        raw_rows.append(0)
        start = y * stride
        raw_rows.extend(rgba_bytes[start:start + stride])

    ihdr = struct.pack("!IIBBBBB", width, height, 8, 6, 0, 0, 0)
    png_data = (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", ihdr)
        + _chunk(b"IDAT", zlib.compress(bytes(raw_rows), 9))
        + _chunk(b"IEND", b"")
    )
    with open(path, "wb") as f:
        f.write(png_data)


def _ensure_indicator_icons(accent_hex, accent_hover_hex, accent_text_hex, border_hex, bg_hex):
    """生成纯 Python 抗锯齿复选框对勾与圆形单选框指示器 PNG，缓存至临时目录"""
    sig = f"v1|{accent_hex}|{accent_hover_hex}|{accent_text_hex}|{border_hex}|{bg_hex}"
    cached = _INDICATOR_ICON_CACHE.get(sig)
    if cached and all(os.path.exists(p) for p in cached.values()):
        return cached

    icon_dir = os.path.join(tempfile.gettempdir(), "starstream_ui_icons")
    os.makedirs(icon_dir, exist_ok=True)
    digest = hashlib.md5(sig.encode("utf-8")).hexdigest()[:10]
    size = 32
    center = (size - 1) * 0.5

    fg_r, fg_g, fg_b = _parse_hex_rgb(accent_text_hex, (255, 255, 255))
    acc_r, acc_g, acc_b = _parse_hex_rgb(accent_hex, (59, 130, 246))
    hov_r, hov_g, hov_b = _parse_hex_rgb(accent_hover_hex, (96, 165, 250))
    bdr_r, bdr_g, bdr_b = _parse_hex_rgb(border_hex, (100, 116, 139))
    bg_r, bg_g, bg_b = _parse_hex_rgb(bg_hex, (22, 32, 51))

    # 1. Checked checkbox checkmark (transparent background + anti-aliased stroke)
    chk_path = os.path.join(icon_dir, f"chk_on_{digest}.png")
    if not os.path.exists(chk_path):
        buf = bytearray(size * size * 4)
        stroke_half = 2.05
        for y in range(size):
            for x in range(size):
                d1 = _dist_point_to_segment(x, y, 7.2, 16.2, 13.3, 22.3)
                d2 = _dist_point_to_segment(x, y, 13.3, 22.3, 24.8, 9.8)
                d = min(d1, d2)
                alpha = max(0.0, min(1.0, stroke_half + 0.65 - d))
                if alpha > 0.0:
                    idx = (y * size + x) * 4
                    buf[idx] = fg_r
                    buf[idx + 1] = fg_g
                    buf[idx + 2] = fg_b
                    buf[idx + 3] = int(round(alpha * 255))
        _write_rgba_png(chk_path, size, size, buf)

    def _build_radio_ring(path, ring_rgb):
        if os.path.exists(path):
            return
        buf = bytearray(size * size * 4)
        r_outer = 13.5
        r_inner = 10.6
        rr, rg, rb = ring_rgb
        for y in range(size):
            for x in range(size):
                dist = math.hypot(x - center, y - center)
                outer_cov = max(0.0, min(1.0, r_outer + 0.7 - dist))
                if outer_cov <= 0.0:
                    continue
                ring_mix = max(0.0, min(1.0, (dist - r_inner + 0.6) / 1.2))
                cr = int(round(bg_r * (1.0 - ring_mix) + rr * ring_mix))
                cg = int(round(bg_g * (1.0 - ring_mix) + rg * ring_mix))
                cb = int(round(bg_b * (1.0 - ring_mix) + rb * ring_mix))
                idx = (y * size + x) * 4
                buf[idx] = cr
                buf[idx + 1] = cg
                buf[idx + 2] = cb
                buf[idx + 3] = int(round(outer_cov * 255))
        _write_rgba_png(path, size, size, buf)

    radio_off_path = os.path.join(icon_dir, f"rad_off_{digest}.png")
    _build_radio_ring(radio_off_path, (bdr_r, bdr_g, bdr_b))

    radio_hover_path = os.path.join(icon_dir, f"rad_hov_{digest}.png")
    _build_radio_ring(radio_hover_path, (hov_r, hov_g, hov_b))

    radio_on_path = os.path.join(icon_dir, f"rad_on_{digest}.png")
    if not os.path.exists(radio_on_path):
        buf = bytearray(size * size * 4)
        r_outer = 13.5
        r_dot = 5.3
        for y in range(size):
            for x in range(size):
                dist = math.hypot(x - center, y - center)
                outer_cov = max(0.0, min(1.0, r_outer + 0.7 - dist))
                if outer_cov <= 0.0:
                    continue
                dot_mix = max(0.0, min(1.0, r_dot + 0.65 - dist))
                cr = int(round(acc_r * (1.0 - dot_mix) + fg_r * dot_mix))
                cg = int(round(acc_g * (1.0 - dot_mix) + fg_g * dot_mix))
                cb = int(round(acc_b * (1.0 - dot_mix) + fg_b * dot_mix))
                idx = (y * size + x) * 4
                buf[idx] = cr
                buf[idx + 1] = cg
                buf[idx + 2] = cb
                buf[idx + 3] = int(round(outer_cov * 255))
        _write_rgba_png(radio_on_path, size, size, buf)

    def _build_chevron(path, up_dir=True):
        if os.path.exists(path):
            return
        c_size = 16
        buf = bytearray(c_size * c_size * 4)
        cr, cg, cb = bdr_r, bdr_g, bdr_b
        y_tip = 5.5 if up_dir else 10.5
        y_arm = 10.5 if up_dir else 5.5
        for y in range(c_size):
            for x in range(c_size):
                d1 = _dist_point_to_segment(x, y, 4.0, y_arm, 8.0, y_tip)
                d2 = _dist_point_to_segment(x, y, 8.0, y_tip, 12.0, y_arm)
                dist = min(d1, d2)
                alpha = max(0.0, min(1.0, 1.4 - dist))
                if alpha > 0.0:
                    idx = (y * c_size + x) * 4
                    buf[idx] = max(0, cr - 45)
                    buf[idx + 1] = max(0, cg - 45)
                    buf[idx + 2] = max(0, cb - 45)
                    buf[idx + 3] = int(round(alpha * 255))
        _write_rgba_png(path, c_size, c_size, buf)

    chev_up_path = os.path.join(icon_dir, f"chev_up_{digest}.png")
    chev_dn_path = os.path.join(icon_dir, f"chev_dn_{digest}.png")
    _build_chevron(chev_up_path, up_dir=True)
    _build_chevron(chev_dn_path, up_dir=False)

    result = {
        "chk_on": chk_path.replace("\\", "/"),
        "rad_off": radio_off_path.replace("\\", "/"),
        "rad_hov": radio_hover_path.replace("\\", "/"),
        "rad_on": radio_on_path.replace("\\", "/"),
        "chev_up": chev_up_path.replace("\\", "/"),
        "chev_dn": chev_dn_path.replace("\\", "/"),
    }
    _INDICATOR_ICON_CACHE[sig] = result
    return result


def get_standard_font_family():
    """返回各操作系统最清晰标准的无衬线中文字体名称，杜绝回退到宋体/点阵或等宽字体"""
    if sys.platform.startswith("win"):
        return "Microsoft YaHei UI"
    elif sys.platform == "darwin":
        return "PingFang SC"
    return "Noto Sans CJK SC"


def get_standard_font(size=9, bold=False):
    weight = QFont.Bold if bold else QFont.Normal
    return QFont(get_standard_font_family(), size, weight)


def get_css_font_stack():
    if sys.platform.startswith("win"):
        return '"Microsoft YaHei UI", "微软雅黑", "Segoe UI", sans-serif'
    elif sys.platform == "darwin":
        return '"PingFang SC", "Hiragino Sans GB", -apple-system, sans-serif'
    return '"Noto Sans CJK SC", "Microsoft YaHei", sans-serif'


THEMES = {
    "dark": {
        "id": "dark",
        "name": "深海曜石 (护眼深色)",
        "icon_color": "#3b82f6",
        "bg_main": "#0e131d",
        "bg_panel": "#151c2b",
        "bg_tree": "#111725",
        "bg_card": "#1b2436",
        "bg_alt_row": "#121826",
        "bg_hover": "#232f46",
        "bg_selected": "#1d4ed8",
        "selected_text": "#ffffff",
        "border": "#2d3b54",
        "border_subtle": "#1b2436",
        "border_focus": "#38bdf8",
        "accent": "#3b82f6",
        "accent_hover": "#60a5fa",
        "accent_text": "#ffffff",
        "accent_gradient_end": "#38bdf8",
        "text": "#f1f5f9",
        "text_secondary": "#cbd5e1",
        "text_muted": "#94a3b8",
        "header_text": "#cbd5e1",
        "progress_bg": "#151c2b",
        "progress_text": "#ffffff",
        "scroll_handle": "#31415c",
        "scroll_handle_hover": "#4b6288",
        "is_light": False,
    },
    "midnight": {
        "id": "midnight",
        "name": "星云靛蓝 (柔和冷紫)",
        "icon_color": "#8b5cf6",
        "bg_main": "#101220",
        "bg_panel": "#17192e",
        "bg_tree": "#131528",
        "bg_card": "#1f223d",
        "bg_alt_row": "#141629",
        "bg_hover": "#2b2f54",
        "bg_selected": "#6d28d9",
        "selected_text": "#ffffff",
        "border": "#363b66",
        "border_subtle": "#222544",
        "border_focus": "#a78bfa",
        "accent": "#8b5cf6",
        "accent_hover": "#a78bfa",
        "accent_text": "#ffffff",
        "accent_gradient_end": "#38bdf8",
        "text": "#f3f4f8",
        "text_secondary": "#d6d9f0",
        "text_muted": "#9da4d0",
        "header_text": "#d6d9f0",
        "progress_bg": "#17192e",
        "progress_text": "#ffffff",
        "scroll_handle": "#363b66",
        "scroll_handle_hover": "#4f5694",
        "is_light": False,
    },
    "emerald": {
        "id": "emerald",
        "name": "青黛松烟 (柔和森绿)",
        "icon_color": "#10b981",
        "bg_main": "#0b1512",
        "bg_panel": "#11201b",
        "bg_tree": "#0d1a16",
        "bg_card": "#172b24",
        "bg_alt_row": "#0e1c17",
        "bg_hover": "#1f3a31",
        "bg_selected": "#047857",
        "selected_text": "#ecfdf5",
        "border": "#26473b",
        "border_subtle": "#152b23",
        "border_focus": "#34d399",
        "accent": "#10b981",
        "accent_hover": "#34d399",
        "accent_text": "#ffffff",
        "accent_gradient_end": "#34d399",
        "text": "#ecfdf5",
        "text_secondary": "#bae6d0",
        "text_muted": "#7bb69e",
        "header_text": "#a7f3d0",
        "progress_bg": "#11201b",
        "progress_text": "#ffffff",
        "scroll_handle": "#26473b",
        "scroll_handle_hover": "#366655",
        "is_light": False,
    },
    "cyberpunk": {
        "id": "cyberpunk",
        "name": "钛金琥珀 (温润暗金)",
        "icon_color": "#f59e0b",
        "bg_main": "#14120f",
        "bg_panel": "#1d1a15",
        "bg_tree": "#171511",
        "bg_card": "#26221b",
        "bg_alt_row": "#181511",
        "bg_hover": "#363026",
        "bg_selected": "#b45309",
        "selected_text": "#fffbeb",
        "border": "#423a2d",
        "border_subtle": "#29241b",
        "border_focus": "#fbbf24",
        "accent": "#f59e0b",
        "accent_hover": "#fbbf24",
        "accent_text": "#1c1917",
        "accent_gradient_end": "#fbbf24",
        "text": "#faf6ee",
        "text_secondary": "#e6d8be",
        "text_muted": "#b5a58b",
        "header_text": "#f3dfb8",
        "progress_bg": "#1d1a15",
        "progress_text": "#ffffff",
        "scroll_handle": "#423a2d",
        "scroll_handle_hover": "#5e5240",
        "is_light": False,
    },
    "light": {
        "id": "light",
        "name": "晨雾浅瓷 (护眼浅色)",
        "icon_color": "#2563eb",
        "bg_main": "#eef2f7",
        "bg_panel": "#f8fafc",
        "bg_tree": "#e5ebf3",
        "bg_card": "#ffffff",
        "bg_alt_row": "#f4f7fb",
        "bg_hover": "#dce4f0",
        "bg_selected": "#dbeafe",
        "selected_text": "#1e3a8a",
        "border": "#cdd7e6",
        "border_subtle": "#e2e8f0",
        "border_focus": "#2563eb",
        "accent": "#2563eb",
        "accent_hover": "#1d4ed8",
        "accent_text": "#ffffff",
        "accent_gradient_end": "#60a5fa",
        "text": "#1e293b",
        "text_secondary": "#475569",
        "text_muted": "#64748b",
        "header_text": "#475569",
        "progress_bg": "#dce4f0",
        "progress_text": "#1e293b",
        "scroll_handle": "#94a3b8",
        "scroll_handle_hover": "#64748b",
        "is_light": True,
    },
    "editorial": {
        "id": "editorial",
        "name": "海鸥极简 · 米白森绿 (同款UI)",
        "icon_color": "#28594B",
        "bg_main": "#F5F3EE",
        "bg_panel": "#FAF9F5",
        "bg_tree": "#EFECE5",
        "bg_card": "#FFFFFF",
        "bg_alt_row": "#FAF9F5",
        "bg_hover": "#EAE7DF",
        "bg_selected": "#E6F2EE",
        "selected_text": "#28594B",
        "border": "#E2DFD7",
        "border_subtle": "#EAE7DF",
        "border_focus": "#28594B",
        "accent": "#28594B",
        "accent_hover": "#204A3E",
        "accent_text": "#FFFFFF",
        "accent_gradient_end": "#357260",
        "text": "#1E2421",
        "text_secondary": "#4F5753",
        "text_muted": "#7B827E",
        "header_text": "#4F5753",
        "progress_bg": "#EAE7DF",
        "progress_text": "#1E2421",
        "scroll_handle": "#C8C3B8",
        "scroll_handle_hover": "#9D988E",
        "is_light": True,
    }
}


def build_qt_palette(theme_key=None):
    """生成完整 QPalette（显式包含 PlaceholderText，彻底消除深色输入框黑字占位符问题）"""
    if theme_key is None:
        theme_key = config.get("theme", "editorial")
    t = THEMES.get(theme_key, THEMES["editorial"])
    pal = QPalette()
    bg_main = QColor(t["bg_main"])
    bg_card = QColor(t["bg_card"])
    bg_panel = QColor(t["bg_panel"])
    fg_text = QColor(t["text"])
    fg_muted = QColor(t["text_muted"])
    sel_bg = QColor(t["bg_selected"])
    sel_fg = QColor(t["selected_text"])

    for grp in (QPalette.Active, QPalette.Inactive, QPalette.Disabled):
        text_col = fg_muted if grp == QPalette.Disabled else fg_text
        pal.setColor(grp, QPalette.Window, bg_main)
        pal.setColor(grp, QPalette.WindowText, text_col)
        pal.setColor(grp, QPalette.Base, bg_card)
        pal.setColor(grp, QPalette.AlternateBase, QColor(t["bg_alt_row"]))
        pal.setColor(grp, QPalette.ToolTipBase, bg_panel)
        pal.setColor(grp, QPalette.ToolTipText, fg_text)
        pal.setColor(grp, QPalette.Text, text_col)
        pal.setColor(grp, QPalette.Button, bg_card)
        pal.setColor(grp, QPalette.ButtonText, text_col)
        pal.setColor(grp, QPalette.Highlight, sel_bg)
        pal.setColor(grp, QPalette.HighlightedText, sel_fg)
        if hasattr(QPalette, "PlaceholderText"):
            pal.setColor(grp, QPalette.PlaceholderText, fg_muted)
    return pal


def get_current_theme():
    theme_key = config.get("theme", "editorial")
    if theme_key not in THEMES:
        theme_key = "editorial"
    base = dict(THEMES[theme_key])
    base.setdefault("text_main", base["text"])
    base.setdefault("selected_bg", base["bg_selected"])
    base.setdefault("bg_input", base["bg_panel"])
    return base


def hex_to_rgba(hex_str, alpha=0.85):
    hex_clean = hex_str.lstrip('#')
    if len(hex_clean) == 6:
        r = int(hex_clean[0:2], 16)
        g = int(hex_clean[2:4], 16)
        b = int(hex_clean[4:6], 16)
        return f"rgba({r}, {g}, {b}, {alpha:.2f})"
    return hex_str


def get_theme_stylesheet(theme_key=None, has_custom_bg=None):
    if theme_key is None:
        theme_key = config.get("theme", "editorial")
    if theme_key not in THEMES:
        theme_key = "editorial"
    t = THEMES[theme_key]

    if has_custom_bg is None:
        bg_p = config.get("custom_background_image", "")
        has_custom_bg = bool(bg_p and os.path.exists(bg_p))

    if has_custom_bg:
        bg_window = "transparent"
        bg_central = "transparent"
        bg_panel_css = hex_to_rgba(t["bg_panel"], 0.90)
        bg_tree_css = hex_to_rgba(t["bg_tree"], 0.86)
        bg_table_css = hex_to_rgba(t["bg_main"], 0.82)
        bg_alt_row_css = hex_to_rgba(t["bg_alt_row"], 0.86)
        bg_header_css = hex_to_rgba(t["bg_tree"], 0.94)
        bg_card_css = hex_to_rgba(t["bg_card"], 0.90)
        bg_status_css = hex_to_rgba(t["bg_tree"], 0.92)
        bg_item_selected = hex_to_rgba(t["bg_selected"], 0.90)
        bg_item_hover = hex_to_rgba(t["bg_hover"], 0.88)
    else:
        bg_window = t["bg_main"]
        bg_central = t["bg_main"]
        bg_panel_css = t["bg_panel"]
        bg_tree_css = t["bg_tree"]
        bg_table_css = t["bg_main"]
        bg_alt_row_css = t["bg_alt_row"]
        bg_header_css = t["bg_tree"]
        bg_card_css = t["bg_card"]
        bg_status_css = t["bg_tree"]
        bg_item_selected = t["bg_selected"]
        bg_item_hover = t["bg_hover"]

    font_family = get_css_font_stack()
    btn_text_hover = "#ffffff" if not t["is_light"] else "#0f172a"
    dialog_bg = t["bg_main"] if not has_custom_bg else hex_to_rgba(t["bg_main"], 0.95)
    chk_mark_bg = t["accent"]
    chk_bg = t["bg_card"]
    ind_icons = _ensure_indicator_icons(
        t["accent"], t["accent_hover"], t["accent_text"], t["border"], chk_bg
    )

    return f"""
/* 全局基础字体与前景配色 (强制标准无衬线字体，避免回退宋体/点阵字体) */
QWidget {{
    font-family: {font_family};
    font-size: 13px;
    color: {t["text"]};
}}

QMainWindow {{
    background-color: {bg_window};
    color: {t["text"]};
}}

QDialog, QMessageBox, QInputDialog {{
    background-color: {dialog_bg};
    color: {t["text"]};
}}

QLabel {{
    color: {t["text"]};
    background-color: transparent;
}}

QCheckBox, QRadioButton {{
    color: {t["text"]};
    background-color: transparent;
    spacing: 8px;
    min-height: 20px;
    padding: 2px 0px;
}}

QCheckBox::indicator {{
    width: 16px;
    height: 16px;
    border-radius: 4px;
    border: 1.5px solid {t["border"]};
    background-color: {chk_bg};
}}

QCheckBox::indicator:hover {{
    border-color: {t["accent"]};
}}

QCheckBox::indicator:checked {{
    background-color: {chk_mark_bg};
    border: 1.5px solid {chk_mark_bg};
    border-radius: 4px;
    image: url({ind_icons["chk_on"]});
}}

QCheckBox::indicator:checked:hover {{
    background-color: {t["accent_hover"]};
    border-color: {t["accent_hover"]};
}}

QCheckBox::indicator:disabled {{
    background-color: {t["bg_panel"]};
    border-color: {t["border_subtle"]};
}}

QRadioButton::indicator {{
    width: 16px;
    height: 16px;
    border: none;
    background: transparent;
    image: url({ind_icons["rad_off"]});
}}

QRadioButton::indicator:hover {{
    image: url({ind_icons["rad_hov"]});
}}

QRadioButton::indicator:checked {{
    border: none;
    background: transparent;
    image: url({ind_icons["rad_on"]});
}}

QToolTip {{
    background-color: {t["bg_panel"]};
    color: {t["text"]};
    border: 1px solid {t["border"]};
    padding: 5px 9px;
    border-radius: 5px;
    font-family: {font_family};
    font-size: 12px;
}}

QWidget#centralWidget, QWidget#rightContainer, QSplitter {{
    background-color: {bg_central};
}}

QSplitter::handle {{
    background-color: {t["border"]};
    width: 1px;
    margin: 0px;
}}

QSplitter::handle:hover {{
    background-color: {t["accent"]};
}}

/* 顶部主工具栏与自适应扩展 */
QToolBar {{
    background-color: {bg_panel_css};
    border-bottom: 1px solid {t["border"]};
    padding: 6px 10px;
    spacing: 6px;
}}

QToolBar QToolButton {{
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 7px;
    padding: 6px 10px;
    color: {t["text"]};
    font-weight: 500;
}}

QToolBar QToolButton:hover {{
    background-color: {t["bg_hover"]};
    border: 1px solid {t["border"]};
}}

QToolBar QToolButton:pressed {{
    background-color: {bg_item_selected};
}}

QToolBar::separator {{
    background-color: {t["border"]};
    width: 1px;
    margin: 6px 4px;
}}

QToolBarExtension {{
    background-color: {bg_card_css};
    border: 1px solid {t["border"]};
    border-radius: 6px;
    padding: 4px;
    margin: 2px;
}}

QToolBarExtension:hover {{
    background-color: {t["bg_hover"]};
    border-color: {t["accent"]};
}}

QToolButton {{
    background-color: transparent;
    color: {t["text_secondary"]};
    border: 1px solid transparent;
    border-radius: 6px;
    padding: 5px 8px;
    font-weight: 500;
}}

QToolButton:hover {{
    background-color: {t["bg_hover"]};
    border-color: {t["border"]};
    color: {btn_text_hover};
}}

QToolButton:pressed, QToolButton:on, QToolButton:checked, QToolButton:open {{
    background-color: {t["bg_hover"]};
    border-color: {t["accent"]};
    color: {btn_text_hover};
}}

/* 按钮通用控件 */
QPushButton {{
    background-color: {bg_card_css};
    color: {t["text"]};
    border: 1px solid {t["border"]};
    border-radius: 6px;
    padding: 6px 14px;
    font-weight: 500;
    min-height: 18px;
}}

QPushButton:hover {{
    background-color: {t["bg_hover"]};
    border-color: {t["accent"]};
    color: {btn_text_hover};
}}

QPushButton:pressed {{
    background-color: {t["accent"]};
    color: #ffffff;
}}

QPushButton:disabled {{
    background-color: {t["bg_panel"]};
    color: {t["text_muted"]};
    border-color: {t["border_subtle"]};
}}

QPushButton.primary {{
    background-color: {t["accent"]};
    color: {t["accent_text"]};
    border: 1px solid {t["accent"]};
    font-weight: 600;
}}

QPushButton.primary:hover {{
    background-color: {t["accent_hover"]};
    border-color: {t["accent_hover"]};
    color: {t["accent_text"]};
}}

QPushButton.primary:pressed {{
    background-color: {t["accent"]};
}}

/* 文本与下拉输入 */
QLineEdit, QTextEdit, QPlainTextEdit, QSpinBox, QComboBox {{
    background-color: {bg_card_css};
    color: {t["text"]};
    border: 1px solid {t["border"]};
    border-radius: 6px;
    padding: 6px 10px;
    selection-background-color: {t["bg_selected"]};
    selection-color: {t["selected_text"]};
}}

QLineEdit#toolbarSearchEdit {{
    border-radius: 15px;
    padding: 5px 12px;
    font-size: 12.5px;
    background-color: {bg_card_css};
    color: {t["text"]};
    border: 1px solid {t["border"]};
}}

QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus, QSpinBox:focus, QComboBox:focus {{
    border-color: {t["border_focus"]};
}}

QSpinBox {{
    padding: 4px 22px 4px 10px;
    min-height: 22px;
}}

QSpinBox::up-button, QSpinBox::down-button {{
    subcontrol-origin: border;
    background-color: transparent;
    border: none;
    border-left: 1px solid {t["border_subtle"]};
    width: 20px;
}}

QSpinBox::up-button {{
    subcontrol-position: top right;
    border-top-right-radius: 6px;
}}

QSpinBox::down-button {{
    subcontrol-position: bottom right;
    border-bottom-right-radius: 6px;
}}

QSpinBox::up-button:hover, QSpinBox::down-button:hover {{
    background-color: {t["bg_hover"]};
}}

QSpinBox::up-arrow {{
    image: url({ind_icons["chev_up"]});
    width: 10px;
    height: 10px;
}}

QSpinBox::down-arrow {{
    image: url({ind_icons["chev_dn"]});
    width: 10px;
    height: 10px;
}}

QComboBox::drop-down {{
    border: none;
    width: 24px;
}}

QComboBox::down-arrow {{
    image: url({ind_icons["chev_dn"]});
    width: 11px;
    height: 11px;
}}

QComboBox QAbstractItemView {{
    background-color: {t["bg_panel"]};
    color: {t["text"]};
    border: 1px solid {t["border"]};
    selection-background-color: {t["bg_selected"]};
    selection-color: {t["selected_text"]};
    outline: none;
    padding: 4px;
}}

/* 左侧分类导航树 */
QTreeWidget {{
    background-color: {bg_tree_css};
    color: {t["text_secondary"]};
    border-right: 1px solid {t["border"]};
    border-top: none;
    border-bottom: none;
    border-left: none;
    padding: 8px 6px;
    outline: none;
}}

QTreeWidget::item {{
    padding: 7px 10px;
    border-radius: 7px;
    margin: 2px 2px;
    color: {t["text_secondary"]};
    font-weight: 500;
}}

QTreeWidget::item:hover {{
    background-color: {bg_item_hover};
    color: {t["text"]};
}}

QTreeWidget::item:selected,
QTreeWidget::item:selected:active,
QTreeWidget::item:selected:!active {{
    background-color: {bg_item_selected};
    color: {t["selected_text"]};
    font-weight: 600;
}}

/* 中央多任务表格 */
QTableWidget {{
    background-color: {bg_table_css};
    alternate-background-color: {bg_alt_row_css};
    color: {t["text"]};
    border: none;
    border-radius: 0px;
    gridline-color: transparent;
    selection-background-color: {bg_item_selected};
    selection-color: {t["selected_text"]};
    outline: none;
}}

QTableWidget::item {{
    padding: 7px 6px;
    border-bottom: 1px solid {t["border_subtle"]};
    color: {t["text"]};
}}

QTableWidget::item:hover {{
    background-color: {bg_item_hover};
}}

QTableWidget QLineEdit {{
    background-color: {t["bg_card"]};
    color: {t["text"]};
    border: 1.5px solid {t["accent"]};
    border-radius: 4px;
    padding: 2px 8px;
    font-size: 13px;
    min-height: 26px;
    selection-background-color: {t["bg_selected"]};
    selection-color: {t["selected_text"]};
}}

QTableWidget::item:selected {{
    background-color: {bg_item_selected};
    color: {t["selected_text"]};
}}

QHeaderView::section {{
    background-color: {bg_header_css};
    color: {t["header_text"]};
    padding: 9px 8px;
    border: none;
    border-bottom: 1px solid {t["border"]};
    border-right: 1px solid {t["border_subtle"]};
    font-weight: 600;
    font-size: 12px;
}}

/* 进度条 (流光胶囊渐变) */
QProgressBar {{
    border: 1px solid {t["border"]};
    border-radius: 7px;
    text-align: center;
    background-color: {t["progress_bg"]};
    color: {t["progress_text"]};
    font-size: 11px;
    font-weight: 600;
    min-height: 14px;
    max-height: 14px;
}}

QProgressBar::chunk {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {t["accent"]}, stop:1 {t["accent_gradient_end"]});
    border-radius: 6px;
}}

/* 细致滚动条 */
QScrollBar:vertical {{
    border: none;
    background: transparent;
    width: 8px;
    margin: 0px;
}}

QScrollBar::handle:vertical {{
    background: {t["scroll_handle"]};
    min-height: 24px;
    border-radius: 4px;
}}

QScrollBar::handle:vertical:hover {{
    background: {t["scroll_handle_hover"]};
}}

QScrollBar:horizontal {{
    border: none;
    background: transparent;
    height: 9px;
    margin: 0px;
}}

QScrollBar::handle:horizontal {{
    background: {t["scroll_handle"]};
    min-width: 28px;
    border-radius: 4px;
}}

QScrollBar::handle:horizontal:hover {{
    background: {t["scroll_handle_hover"]};
}}

QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal,
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    width: 0px;
    height: 0px;
}}

/* 选项卡 TabWidget */
QTabWidget::pane {{
    border: 1px solid {t["border"]};
    border-radius: 6px;
    background-color: {bg_tree_css};
}}

QTabBar::tab {{
    background-color: {t["bg_panel"]};
    color: {t["text_muted"]};
    border: 1px solid {t["border"]};
    border-bottom: none;
    border-top-left-radius: 6px;
    border-top-right-radius: 6px;
    padding: 8px 16px;
    margin-right: 4px;
    font-weight: 500;
}}

QTabBar::tab:selected {{
    background-color: {bg_card_css};
    color: {t["accent"]};
    font-weight: 600;
    border-color: {t["accent"]};
}}

/* 状态栏 */
QStatusBar {{
    background-color: {bg_status_css};
    color: {t["text_muted"]};
    border-top: 1px solid {t["border"]};
    font-size: 12px;
    padding: 3px 8px;
}}

/* 分组框 */
QGroupBox {{
    border: 1px solid {t["border"]};
    border-radius: 6px;
    margin-top: 12px;
    padding-top: 12px;
    font-weight: 600;
    color: {t["text"]};
}}

QGroupBox::title {{
    subcontrol-origin: margin;
    subcontrol-position: top left;
    left: 10px;
    padding: 0 4px;
    color: {t["accent"]};
}}

/* 滑动条 Slider */
QSlider::groove:horizontal {{
    height: 6px;
    background: {t["border"]};
    border-radius: 3px;
}}

QSlider::sub-page:horizontal {{
    background: {t["accent"]};
    border-radius: 3px;
}}

QSlider::handle:horizontal {{
    background: {t["accent"]};
    border: 2px solid #ffffff;
    width: 14px;
    margin-top: -5px;
    margin-bottom: -5px;
    border-radius: 7px;
}}

/* 右键上下文菜单 */
QMenu {{
    background-color: {t["bg_panel"]};
    color: {t["text"]};
    border: 1px solid {t["border"]};
    border-radius: 6px;
    padding: 4px 0;
}}

QMenu::item {{
    padding: 6px 22px;
    color: {t["text"]};
    background-color: transparent;
}}

QMenu::item:disabled {{
    color: {t["text_muted"]};
}}

QMenu::item:selected {{
    background-color: {t["bg_selected"]};
    color: {t["selected_text"]};
}}

QMenu::separator {{
    height: 1px;
    background-color: {t["border"]};
    margin: 4px 6px;
}}
"""


DARK_THEME = get_theme_stylesheet("dark", False)
