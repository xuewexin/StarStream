"""
CatCatch Downloader - Universal Web Video Parser Engine (全网视频一键提取引擎)
支持直接输入/粘贴网页分享链接 (Bilibili, 抖音无水印, 快手, 小红书, 微博, 通用HTML5视频网页)
支持同系列视频/音频合集探测与批量入队爬取 (B站多P/UP合集/番剧/音频歌单, YouTube列表, 通用剧集/网课网页)
无需打开浏览器，自动逆向解析并提取真实高清音视频直链与 M3U8 清单
"""
import os
import re
import json
import base64
import html as html_lib
import time
import threading
import urllib.parse
import requests

from .config import config, should_bypass_proxy


IMAGE_EXTS = (
    ".jpg", ".jpeg", ".jfif", ".png", ".apng", ".webp", ".gif",
    ".bmp", ".avif", ".heic", ".heif", ".jxl", ".svg", ".ico", ".tif", ".tiff"
)
VIDEO_EXTS = (".mp4", ".flv", ".webm", ".mkv", ".ts", ".avi", ".mov", ".m4v", ".3gp")
AUDIO_EXTS = (".mp3", ".m4a", ".aac", ".wav", ".flac", ".ogg", ".opus", ".wma")
FILE_EXTS = (
    ".pdf", ".zip", ".rar", ".7z", ".tar", ".gz", ".bz2", ".xz", ".iso",
    ".apk", ".exe", ".msi", ".dmg", ".deb", ".rpm", ".pkg",
    ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx",
    ".txt", ".md", ".csv", ".json", ".xml", ".yaml", ".yml", ".toml", ".sql", ".log",
    ".epub", ".srt", ".ass", ".vtt", ".lrc",
    ".ttf", ".otf", ".woff", ".woff2",
    ".psd", ".ai", ".sketch", ".fig", ".glb", ".gltf", ".obj", ".stl"
)

CONTENT_TYPE_EXT_MAP = {
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/png": ".png",
    "image/apng": ".apng",
    "image/webp": ".webp",
    "image/gif": ".gif",
    "image/bmp": ".bmp",
    "image/avif": ".avif",
    "image/heic": ".heic",
    "image/heif": ".heif",
    "image/jxl": ".jxl",
    "image/svg+xml": ".svg",
    "image/x-icon": ".ico",
    "image/vnd.microsoft.icon": ".ico",
    "image/tiff": ".tiff",
    "video/mp4": ".mp4",
    "video/webm": ".webm",
    "video/x-flv": ".flv",
    "video/quicktime": ".mov",
    "video/mp2t": ".ts",
    "video/x-matroska": ".mkv",
    "audio/mpeg": ".mp3",
    "audio/mp3": ".mp3",
    "audio/mp4": ".m4a",
    "audio/x-m4a": ".m4a",
    "audio/aac": ".aac",
    "audio/flac": ".flac",
    "audio/wav": ".wav",
    "audio/x-wav": ".wav",
    "audio/ogg": ".ogg",
    "audio/opus": ".opus",
    "application/pdf": ".pdf",
    "application/zip": ".zip",
    "application/x-zip-compressed": ".zip",
    "application/x-rar-compressed": ".rar",
    "application/vnd.rar": ".rar",
    "application/x-7z-compressed": ".7z",
    "application/x-tar": ".tar",
    "application/gzip": ".gz",
    "application/x-bzip2": ".bz2",
    "application/x-xz": ".xz",
    "application/epub+zip": ".epub",
    "application/vnd.android.package-archive": ".apk",
    "application/msword": ".doc",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
    "application/vnd.ms-excel": ".xls",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": ".xlsx",
    "application/vnd.ms-powerpoint": ".ppt",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation": ".pptx",
    "application/json": ".json",
    "application/xml": ".xml",
    "text/xml": ".xml",
    "text/csv": ".csv",
    "text/plain": ".txt",
    "text/markdown": ".md",
    "text/vtt": ".vtt",
    "application/x-subrip": ".srt",
    "font/ttf": ".ttf",
    "font/otf": ".otf",
    "font/woff": ".woff",
    "font/woff2": ".woff2",
    "model/gltf-binary": ".glb",
    "model/gltf+json": ".gltf",
}


def _infer_url_extension(url: str, content_type: str = "", default_ext: str = "") -> str:
    """根据 URL 路径、常见图片/格式查询参数与 HTTP Content-Type 推断准确扩展名"""
    clean_ct = (content_type or "").split(";")[0].strip().lower()
    if clean_ct in CONTENT_TYPE_EXT_MAP:
        return CONTENT_TYPE_EXT_MAP[clean_ct]
    try:
        parsed = urllib.parse.urlparse(url or "")
        path_ext = os.path.splitext(parsed.path.lower())[1]
        if path_ext in IMAGE_EXTS + VIDEO_EXTS + AUDIO_EXTS + FILE_EXTS:
            return path_ext
        qs = urllib.parse.parse_qs(parsed.query)
        for qk in ("format", "fm", "fmt", "ext", "wx_fmt", "tp"):
            qv = (qs.get(qk) or [""])[0].strip().lower().lstrip(".")
            if qv and f".{qv}" in IMAGE_EXTS + VIDEO_EXTS + AUDIO_EXTS + FILE_EXTS:
                return f".{qv}"
        low_path = parsed.path.lower()
        # 识别 CDN 模板内嵌格式（例如 ~tplv-dy-aweme-images:q75.webp / ~noop.gif / !nd_dft_wgth_...webp）避免动图误判为 .jpg
        m_tpl = re.search(r'[~!](?:[^/?#]*?[.:_-])(gif|apng|webp|avif|png|jpe?g|heic|heif|bmp|jxl)(?=$|[/?#!&])', (url or "").lower())
        if m_tpl:
            t_ext = "." + m_tpl.group(1).replace("jpeg", "jpg")
            if t_ext in IMAGE_EXTS:
                return t_ext
        if any(tag in (url or "").lower() for tag in (".image", "douyinpic.com", "byteimg.com", "xhscdn.com/spectrum", "sns-webpic")):
            if clean_ct.startswith("image/"):
                return "." + clean_ct.split("/", 1)[1].split("+")[0]
            return ".jpg" if low_path.endswith(".image") else (default_ext or ".jpg")
    except Exception:
        pass
    if clean_ct.startswith("image/"):
        return "." + clean_ct.split("/", 1)[1].split("+")[0]
    if clean_ct.startswith("audio/"):
        return ".m4a"
    if clean_ct.startswith("video/"):
        return ".mp4"
    return default_ext


def _classify_direct_resource(url: str, content_type: str = "", content_disposition: str = ""):
    """识别直接可下载的流媒体/视频/音频/图片/文档/压缩包等链接；若疑似 HTML 网页则返回 None"""
    lower_url = (url or "").strip().lower()
    lower_path = lower_url.split("?")[0].split("#")[0]
    clean_ct = (content_type or "").split(";")[0].strip().lower()

    fname = ""
    if content_disposition:
        m_cd = re.search(r'filename\*?=(?:UTF-8\'\')?["\']?([^"\';\r\n]+)', content_disposition, re.I)
        if m_cd:
            fname = urllib.parse.unquote(m_cd.group(1)).strip()

    ext = _infer_url_extension(url, clean_ct)
    if fname and "." in fname:
        cd_ext = os.path.splitext(fname)[1].lower()
        if cd_ext in IMAGE_EXTS + VIDEO_EXTS + AUDIO_EXTS + FILE_EXTS:
            ext = cd_ext

    base_name = os.path.splitext(fname or os.path.basename(lower_path))[0]
    base_name = urllib.parse.unquote(base_name).strip()

    if ".m3u8" in lower_path or ".mpd" in lower_path or clean_ct in ("application/vnd.apple.mpegurl", "application/x-mpegurl", "application/dash+xml"):
        return "m3u8", ".mp4", "自适应", base_name or "m3u8_stream"
    if ext in VIDEO_EXTS or clean_ct.startswith("video/"):
        return "video", ext or ".mp4", "原画", base_name or "video_file"
    if ext in AUDIO_EXTS or clean_ct.startswith("audio/"):
        return "audio", ext or ".m4a", "无损/高音质", base_name or "audio_file"
    if ext in IMAGE_EXTS or clean_ct.startswith("image/") or (
        not clean_ct and any(k in lower_url for k in ("douyinpic.com", "sns-webpic", "xhscdn.com/spectrum", "~tplv-"))
        and lower_path.endswith(".image")
    ):
        img_ext = ext if ext in IMAGE_EXTS else ".jpg"
        label = f"动图 ({img_ext.lstrip('.').upper()})" if img_ext in (".gif", ".apng") else f"原图 ({img_ext.lstrip('.').upper()})"
        return "image", img_ext, label, base_name or "image_file"
    if ext in FILE_EXTS:
        return "file", ext, f"文件 ({ext.lstrip('.').upper()})", base_name or "resource_file"

    if clean_ct and "html" not in clean_ct and "xhtml" not in clean_ct and "javascript" not in clean_ct and "css" not in clean_ct:
        if any(clean_ct.startswith(p) for p in ("application/", "font/", "text/plain", "text/csv", "text/markdown", "model/")):
            f_ext = ext or ".bin"
            return "file", f_ext, f"文件 ({f_ext.lstrip('.').upper()})", base_name or "resource_file"

    return None


def _build_session(target_url: str = "", proxy: str = "", extra_headers: dict = None) -> requests.Session:
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    }
    low_target = (target_url or "").lower()
    if any(k in low_target for k in ("91porn", "91p", "gcjp", "wyc.")):
        headers["Accept-Language"] = "zh-CN,zh;q=0.9,en;q=0.8"
    if extra_headers:
        for k, v in extra_headers.items():
            if v:
                headers[k] = v

    if "91porn" in low_target:
        ck = headers.get("Cookie", "")
        if "language=" not in ck:
            headers["Cookie"] = (f"{ck}; language=cn_CN").lstrip("; ")

    from .download_file import _TolerantSSLAdapter
    session = requests.Session()
    session.trust_env = False  # 禁用环境变量中可能损坏的 SOCKS 代理，保证国内域名直连通畅
    adapter = _TolerantSSLAdapter(pool_connections=32, pool_maxsize=32)
    session.mount("http://", adapter)
    session.mount("https://", adapter)
    session.headers.update(headers)

    if proxy and proxy not in ["none", "direct"]:
        session.proxies.update({"http": proxy, "https": proxy})

    if target_url and should_bypass_proxy(target_url):
        session.proxies.clear()
        session.trust_env = False

    return session


def _apply_site_prefs_and_config(target_url: str, res: dict) -> dict:
    """结合网站默认配置与用户记录的下载偏好，将同位置视频与正确标题置顶并附加默认输出格式。"""
    if not isinstance(res, dict):
        return res
    try:
        from .config import (
            _normalize_page_key,
            score_stream_with_site_preferences,
        )
        site_cfg = config.get_site_config(target_url)
        if site_cfg:
            res["site_config"] = site_cfg
            if site_cfg.get("target_format") and not res.get("target_format"):
                res["target_format"] = site_cfg["target_format"]
            if site_cfg.get("proxy") and not res.get("used_proxy"):
                res["preferred_proxy"] = site_cfg["proxy"]
            if "auto_filter_ads" in site_cfg and site_cfg["auto_filter_ads"] is not None:
                res.setdefault("auto_filter_ads", bool(site_cfg["auto_filter_ads"]))
            if "token_refresh" in site_cfg and site_cfg["token_refresh"] is not None:
                res.setdefault("token_refresh_enabled", bool(site_cfg["token_refresh"]))

        all_prefs = config.get_site_preferences(target_url)
        prefs = [p for p in all_prefs if (p.get("pref_mode") or "prefer") != "exclude"]
        if prefs:
            page_key = _normalize_page_key(target_url)
            exact_pref = next((p for p in prefs if page_key and p.get("page_key") == page_key), None)
            if exact_pref:
                pref_title = (exact_pref.get("title") or "").strip()
                pref_video = (exact_pref.get("video_url") or "").strip()
                if pref_title:
                    cands = [pref_title]
                    if res.get("title") and res["title"] not in cands:
                        cands.append(res["title"])
                    for c in (res.get("title_candidates") or []):
                        if c and c not in cands:
                            cands.append(c)
                    res["title"] = pref_title
                    res["title_candidates"] = cands[:12]
                if pref_video:
                    if not res.get("success") or not res.get("url"):
                        res["success"] = True
                        res["url"] = pref_video
                        res["media_type"] = exact_pref.get("media_type") or ("m3u8" if ".m3u8" in pref_video.lower() else "video")
                        res["error"] = ""
                    elif res.get("url") != pref_video:
                        alt_list = list(res.get("alternate_urls") or [])
                        if res["url"] not in alt_list:
                            alt_list.insert(0, res["url"])
                        res["alternate_urls"] = alt_list
                        res["url"] = pref_video
                        res["media_type"] = exact_pref.get("media_type") or ("m3u8" if ".m3u8" in pref_video.lower() else "video")
                if exact_pref.get("target_format") and not res.get("target_format"):
                    res["target_format"] = exact_pref["target_format"]
                if exact_pref.get("auto_filter_ads") is not None:
                    res["auto_filter_ads"] = bool(exact_pref["auto_filter_ads"])
                if exact_pref.get("token_refresh") is not None:
                    res["token_refresh_enabled"] = bool(exact_pref["token_refresh"])
            else:
                # 仅当站点偏好中有同位置记录时，调整多候选流排序和标题优先级
                cur_u = res.get("url") or ""
                alts = list(res.get("alternate_urls") or [])
                if alts:
                    all_streams = [cur_u] + [a for a in alts if a != cur_u]
                    all_streams.sort(
                        key=lambda su: score_stream_with_site_preferences(target_url, su, res.get("title", "")),
                        reverse=True,
                    )
                    if all_streams[0] and all_streams[0] != cur_u:
                        res["url"] = all_streams[0]
                        res["alternate_urls"] = all_streams[1:]
                # 将匹配同位置的偏好标题置于候选列表靠前参考（不覆盖同页显式提取的正片标题，除非当前标题为空/通用）
                if not res.get("title") or _GENERIC_TITLE_RE.match(res.get("title", "")):
                    for p in prefs:
                        if p.get("title"):
                            res["title"] = p["title"]
                            break
    except Exception:
        pass
    return res


def parse_video_url(url: str, proxy: str = "", extra_headers: dict = None) -> dict:
    """
    通用视频解析主入口
    输入: 任意平台视频链接或分享文本
    返回: {
        "success": bool,
        "title": str,
        "url": str,              # 提取出的直链或 m3u8
        "audio_url": str,        # 可选独立音频流
        "media_type": str,        # "m3u8" or "video" or "audio" or "bili_dash"
        "duration": int,          # 秒
        "resolution": str,
        "cover": str,
        "headers": dict,
        "series": dict,           # 可选同系列合集信息 {has_series, series_title, series_type, total, current_index, episodes}
        "error": str
    }
    """
    url = url.strip()
    # 从粘贴的混合文本中提取第一条 http/https 链接
    m_url = re.search(r'https?://[^\s<>"]+', url)
    if m_url:
        target_url = m_url.group(0)
    else:
        target_url = url

    session = _build_session(target_url, proxy=proxy, extra_headers=extra_headers)

    domain = urllib.parse.urlparse(target_url).netloc.lower()
    lower_path = target_url.lower().split("?")[0]

    # 0. 若输入本身即为 m3u8 / 视频 / 音频 / 图片 / 文档压缩包等直接资源链接，直接规范化返回
    direct_hit = _classify_direct_resource(target_url)
    if direct_hit:
        m_type, ext, res_lbl, base_name = direct_hit
        out_res = {
            "success": True,
            "title": base_name,
            "url": target_url,
            "media_type": m_type,
            "format": ext.lstrip(".") if ext else ("m4a" if m_type == "audio" else "mp4"),
            "duration": 0,
            "resolution": res_lbl,
            "headers": {"Referer": target_url} if m_type in ("image", "file") else {},
            "error": "",
        }
        if m_type == "image":
            out_res["cover"] = target_url
        return _apply_site_prefs_and_config(target_url, out_res)

    # 1. 抖音无水印解析
    if "douyin.com" in domain or "iesdouyin.com" in domain:
        res = _parse_douyin(target_url, session)

    # 1.5 TikTok 无水印解析
    elif any(d in domain for d in ("tiktok.com", "tiktokv.com", "musical.ly")):
        res = _parse_tiktok(target_url, session)

    # 2. 哔哩哔哩 Bilibili 解析 (支持分P / 合集 / 番剧 / 音频歌单)
    elif "bilibili.com" in domain or "b23.tv" in domain or "bili2233.cn" in domain:
        res = _parse_bilibili(target_url, session)

    # 3. 快手 Kuaishou 解析
    elif "kuaishou.com" in domain or "chenzhongtech.com" in domain:
        res = _parse_kuaishou(target_url, session)

    # 4. 小红书 Xiaohongshu 解析
    elif "xiaohongshu.com" in domain or "xhslink.com" in domain:
        res = _parse_xiaohongshu(target_url, session)

    # 5. YouTube / Playlist 检测
    elif "youtube.com" in domain or "youtu.be" in domain:
        res = _parse_youtube_or_ytdlp(target_url, session)

    # 6. 通用网页媒体与同系列剧集探测
    else:
        res = _parse_generic_web(target_url, session)

    return _apply_site_prefs_and_config(target_url, res)


def _extract_json_object(text, marker):
    idx = text.find(marker)
    if idx == -1:
        return None
    brace = text.find("{", idx)
    if brace == -1:
        return None
    depth = 0
    in_str = False
    esc = False
    for i in range(brace, min(len(text), brace + 2500000)):
        ch = text[i]
        if esc:
            esc = False
            continue
        if ch == "\\" and in_str:
            esc = True
            continue
        if ch == '"':
            in_str = not in_str
            continue
        if not in_str:
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    raw_slice = text[brace:i + 1]
                    try:
                        return json.loads(raw_slice)
                    except Exception:
                        try:
                            from .motion_photo import sanitize_js_json_literals
                            return json.loads(sanitize_js_json_literals(raw_slice))
                        except Exception:
                            return None
    return None


def _find_douyin_item(obj):
    if isinstance(obj, dict):
        vid = obj.get("video")
        if isinstance(vid, dict) and ("play_addr" in vid or "video_model" in vid or "bit_rate" in vid or "playAddr" in vid):
            return obj
        imgs = obj.get("images") if isinstance(obj.get("images"), list) else obj.get("imageList")
        if isinstance(imgs, list) and len(imgs) > 0:
            return obj
        for v in obj.values():
            found = _find_douyin_item(v)
            if found:
                return found
    elif isinstance(obj, list):
        for v in obj:
            found = _find_douyin_item(v)
            if found:
                return found
    return None


def _pick_best_douyin_image_url(img_node: dict) -> str:
    if not isinstance(img_node, dict):
        return ""
    def _is_wm_img(u: str) -> bool:
        lu = u.lower()
        return any(k in lu for k in ("tplv-dy-water", "watermark=1", "is_watermark=1", "/watermark/"))

    no_wm_cands = []
    fallback_cands = []
    # 严格优先 url_list / urlList（无水印原图）；绝不因扩展名过滤跨入带水印的 download_url_list
    for k in ("url_list", "urlList"):
        lst = img_node.get(k)
        if isinstance(lst, list):
            for u in lst:
                su = _decode_douyin_url(str(u))
                if su and su.startswith("http"):
                    if _is_wm_img(su):
                        fallback_cands.append(su)
                    else:
                        no_wm_cands.append(su)
    if not no_wm_cands:
        for k in ("url", "uri", "src"):
            v = img_node.get(k)
            if isinstance(v, str) and v.startswith("http"):
                su = _strip_douyin_watermark_url(v)
                if _is_wm_img(su):
                    fallback_cands.append(su)
                else:
                    no_wm_cands.append(su)
    if not no_wm_cands:
        for k in ("download_url_list", "downloadUrlList"):
            lst = img_node.get(k)
            if isinstance(lst, list):
                for u in lst:
                    su = _decode_douyin_url(str(u))
                    if su and su.startswith("http") and not _is_wm_img(su):
                        fallback_cands.append(su)

    pool = no_wm_cands if no_wm_cands else fallback_cands
    if not pool:
        return ""
    for u in pool:
        low = u.lower().split("?")[0]
        if any(ext in low for ext in (".jpg", ".jpeg", ".png", ".webp")):
            return u
    for u in pool:
        if ".heic" not in u.lower():
            return u
    return pool[0]


def _extract_douyin_gallery(item: dict, fallback_title: str, req_ua: str):
    """提取抖音图文作品的全部图片、实况视频与背景音乐"""
    if not isinstance(item, dict):
        return None
    raw_imgs = item.get("images") if isinstance(item.get("images"), list) else item.get("imageList")
    if not isinstance(raw_imgs, list) or not raw_imgs:
        return None

    desc = (item.get("desc") or item.get("title") or fallback_title or "抖音图文").strip()
    clean_desc = re.sub(r'[\r\n\t]+', ' ', desc)[:80]
    headers = {"User-Agent": req_ua, "Referer": "https://www.douyin.com/"}

    episodes = []
    first_img = ""
    img_count = 0
    for idx, im in enumerate(raw_imgs):
        im_url = im if (isinstance(im, str) and im.startswith("http")) else _pick_best_douyin_image_url(im)
        if not im_url:
            continue
        img_count += 1
        if not first_img:
            first_img = im_url
        ext = _infer_url_extension(im_url, default_ext=".jpg")
        live_v, live_a, live_res, live_dur = ("", "", "", 0)
        if isinstance(im, dict) and isinstance(im.get("video"), dict):
            live_v, live_a, live_res, live_dur = _extract_douyin_streams({"video": im["video"]})
        if live_v:
            # 动态实况图：合并静态封面 + 动态视频为单一 live_photo 条目，下载阶段封装为标准原生实况图 (MVIMG_*.jpg)
            episodes.append({
                "index": len(episodes) + 1,
                "title": f"{clean_desc}_图{img_count:02d}_实况图" if clean_desc else f"图{img_count:02d}_实况图",
                "url": live_v,
                "audio_url": live_a or "",
                "page_url": live_v,
                "duration": live_dur,
                "cover": im_url,
                "cover_url": im_url,
                "media_type": "live_photo",
                "format": "jpg",
                "resolution": f"动态实况图 ({live_res})" if live_res else "动态实况图",
            })
        else:
            episodes.append({
                "index": len(episodes) + 1,
                "title": f"{clean_desc}_图{img_count:02d}" if clean_desc else f"图片_{img_count:02d}",
                "url": im_url,
                "page_url": im_url,
                "duration": 0,
                "cover": im_url,
                "media_type": "image",
                "format": ext.lstrip("."),
                "resolution": "原图",
            })

    if not episodes or not first_img:
        return None

    music = item.get("music") if isinstance(item.get("music"), dict) else {}
    m_urls = ((music.get("play_url") or music.get("playUrl") or {}).get("url_list")) or []
    if not m_urls and isinstance(music.get("play_url") or music.get("playUrl"), dict):
        m_urls = (music.get("play_url") or music.get("playUrl")).get("urlList") or []
    if m_urls:
        bgm_url = _decode_douyin_url(str(m_urls[0]))
        if bgm_url:
            bgm_title = (music.get("title") or "背景音乐").strip()
            bgm_ext = _infer_url_extension(bgm_url, default_ext=".mp3")
            episodes.append({
                "index": len(episodes) + 1,
                "title": f"BGM - {bgm_title}",
                "url": bgm_url,
                "page_url": bgm_url,
                "duration": int(music.get("duration") or 0),
                "cover": first_img,
                "media_type": "audio",
                "format": bgm_ext.lstrip("."),
                "resolution": "原声音乐",
            })

    first_ext = _infer_url_extension(first_img, default_ext=".jpg")
    series_obj = None
    if len(episodes) > 1:
        series_obj = {
            "has_series": True,
            "series_title": clean_desc or "抖音图文资源合集",
            "series_type": "gallery",
            "total": len(episodes),
            "current_index": 0,
            "episodes": episodes,
        }

    first_ep = episodes[0]
    live_count = sum(1 for e in episodes if e.get("media_type") == "live_photo")
    if live_count > 0:
        res_label = (
            f"动态实况图共 {live_count} 张" if live_count == img_count
            else f"图文共 {img_count} 张 (含 {live_count} 张实况图)"
        )
    else:
        res_label = f"图文共 {img_count} 张" if img_count > 1 else "高清原图"

    return {
        "success": True,
        "title": clean_desc or "抖音图文",
        "url": first_ep["url"],
        "audio_url": first_ep.get("audio_url", ""),
        "media_type": first_ep.get("media_type", "image"),
        "format": first_ep.get("format", first_ext.lstrip(".")),
        "duration": first_ep.get("duration", 0),
        "resolution": res_label,
        "cover": first_ep.get("cover", first_img),
        "cover_url": first_ep.get("cover_url", first_img),
        "headers": headers,
        "series": series_obj,
        "error": "",
    }


def _clean_resource_watermark_url(raw_url: str) -> str:
    """全平台通用资源无水印净化（仅针对安全参数与非签名链接，避免破坏 CDN 鉴权签名）"""
    if not raw_url or not isinstance(raw_url, str):
        return ""
    u = _strip_douyin_watermark_url(raw_url)
    if not u.startswith(("http://", "https://")):
        return u
    # 1. 快手 watermark=1 -> 0
    u = _strip_kuaishou_watermark_url(u)
    # 2. 小红书图片去水印模板后缀（保留静态/动图原画）
    u = re.sub(r'!nd_(?:dft|prv)_wlteh_', '!nd_dft_wgth_', u)
    # 3. 微博图床缩略/水印规格升级为无水印原图 large（兼容 GIF 动图）
    if "sinaimg.cn/" in u.lower():
        u = re.sub(r'(sinaimg\.cn/)(?:mw690|mw1024|bmiddle|orj360|orj480|thumb150|thumb180|wap180|small|square)(/)', r'\1large\2', u, flags=re.I)
    # 4. 非签名通用云存储图片处理水印指令清理（OSS / COS / 七牛）
    try:
        p = urllib.parse.urlparse(u)
        q_low = (p.query or "").lower()
        has_sig = any(k in q_low for k in ("signature=", "x-signature=", "x-expires=", "sign=", "auth_key=", "q-sign-algorithm=", "tk=", "token=", "e="))
        if not has_sig and any(k in q_low for k in ("watermark", "x-oss-process", "imagemogr2", "imageview2")):
            pairs = urllib.parse.parse_qsl(p.query, keep_blank_values=True)
            new_pairs = []
            changed = False
            for k, v in pairs:
                kl = k.lower()
                if kl in ("watermark", "is_watermark", "wm", "logo_name"):
                    changed = True
                    continue
                if kl == "x-oss-process" and "/watermark" in v.lower():
                    v2 = re.sub(r'/watermark,[^/]*', '', v, flags=re.I)
                    if v2 != v:
                        changed = True
                    if v2 and v2.lower() != "image":
                        new_pairs.append((k, v2))
                    continue
                if kl in ("imagemogr2", "imageview2") and "/watermark" in v.lower():
                    v2 = re.sub(r'/watermark/[^/]*', '', v, flags=re.I)
                    if v2 != v:
                        changed = True
                    if v2:
                        new_pairs.append((k, v2))
                    continue
                new_pairs.append((k, v))
            if changed:
                u = urllib.parse.urlunparse(p._replace(query=urllib.parse.urlencode(new_pairs)))
    except Exception:
        pass
    return u


def _pick_best_srcset_url(srcset_val: str) -> str:
    """从 srcset 属性中选出分辨率/倍率最高的资源地址（支持动图 WebP/GIF/AVIF 高清源）"""
    if not srcset_val:
        return ""
    best_u = ""
    best_score = -1.0
    for part in str(srcset_val).split(","):
        toks = part.strip().split()
        if not toks:
            continue
        cand = toks[0].strip()
        if not cand or cand.startswith("data:"):
            continue
        score = 1.0
        if len(toks) > 1:
            desc = toks[1].lower()
            m_w = re.match(r'^(\d+)w$', desc)
            m_x = re.match(r'^([\d.]+)x$', desc)
            if m_w:
                score = float(m_w.group(1))
            elif m_x:
                score = float(m_x.group(1)) * 1000.0
        if score >= best_score:
            best_score = score
            best_u = cand
    return best_u


def _strip_douyin_watermark_url(raw_url: str) -> str:
    """将抖音/TikTok 播放链接统一净化为无水印直链（playwm -> play，并清理非签名链的水印参数）"""
    if not raw_url or not isinstance(raw_url, str):
        return ""
    u = raw_url.strip().replace("\\u0026", "&").replace("\\u002F", "/").replace("\\/", "/").replace("playwm", "play")
    if not u.startswith(("http://", "https://")):
        return u
    try:
        p = urllib.parse.urlparse(u)
        q_lower = (p.query or "").lower()
        is_play_ep = bool(re.search(r"/aweme/v\d+/play/?$", p.path or "", re.I))
        has_sig = any(k in q_lower for k in ("signature=", "x-expires=", "tk=", "is_ssr=", "x-signature="))
        if is_play_ep or (not has_sig and ("watermark=" in q_lower or "logo_name=" in q_lower or "is_watermark=" in q_lower)):
            pairs = urllib.parse.parse_qsl(p.query, keep_blank_values=True)
            cleaned = []
            for k, v in pairs:
                kl = k.lower()
                if kl == "logo_name":
                    continue
                if kl in ("watermark", "is_watermark"):
                    cleaned.append((k, "0"))
                else:
                    cleaned.append((k, v))
            new_q = urllib.parse.urlencode(cleaned, doseq=True)
            u = urllib.parse.urlunparse((p.scheme, p.netloc, p.path, p.params, new_q, p.fragment))
    except Exception:
        pass
    return u


def _decode_douyin_url(raw_val: str) -> str:
    if not raw_val or not isinstance(raw_val, str):
        return ""
    s = raw_val.strip()
    if s.startswith(("http://", "https://")):
        return _strip_douyin_watermark_url(s)
    if s.startswith("//"):
        return _strip_douyin_watermark_url("https:" + s)
    try:
        pad = "=" * (-len(s) % 4)
        decoded = base64.b64decode(s + pad).decode("utf-8", errors="ignore").strip()
        if decoded.startswith(("http://", "https://")):
            return _strip_douyin_watermark_url(decoded)
        if decoded.startswith("//"):
            return _strip_douyin_watermark_url("https:" + decoded)
    except Exception:
        pass
    return ""


def _extract_douyin_streams(item: dict):
    """提取抖音 item 中最高画质视频流与分离音轨（兼容 video_model / bit_rate_audio / play_addr）"""
    if not isinstance(item, dict):
        return "", "", "1080P", 0
    video = item.get("video") if isinstance(item.get("video"), dict) else {}
    raw_dur = item.get("duration") or video.get("duration") or 0
    try:
        dur_num = float(raw_dur)
        dur_sec = int(dur_num / 1000) if dur_num > 1000 else int(dur_num)
    except Exception:
        dur_sec = 0

    best_v_url = ""
    best_v_score = -1
    best_height = int(video.get("height") or 0)
    best_a_url = ""
    best_a_br = -1

    # 1. video_model (DASH 动态音画分离模型，URL 可能为 Base64)
    vm_raw = video.get("video_model")
    vm = None
    if isinstance(vm_raw, dict):
        vm = vm_raw
    elif isinstance(vm_raw, str) and vm_raw.strip().startswith("{"):
        try:
            vm = json.loads(vm_raw)
        except Exception:
            vm = None
    if isinstance(vm, dict):
        dyn = vm.get("dynamic_video") if isinstance(vm.get("dynamic_video"), dict) else vm
        for v_node in (dyn.get("dynamic_video_list") or []):
            if not isinstance(v_node, dict):
                continue
            cand = _decode_douyin_url(v_node.get("main_url") or v_node.get("backup_url") or "")
            if not cand:
                continue
            vw = int(v_node.get("vwidth") or v_node.get("width") or 0)
            vh = int(v_node.get("vheight") or v_node.get("height") or 0)
            br = int(v_node.get("bitrate") or 0)
            codec = str(v_node.get("codec_type") or "")
            score = min(vw, vh) * 10000000 + br + (5000 if "h264" in codec else 0)
            if score > best_v_score:
                best_v_score = score
                best_v_url = cand
                if vh or vw:
                    best_height = min(vw, vh) if (vw and vh) else max(vw, vh)

        for a_node in (dyn.get("dynamic_audio_list") or []):
            if not isinstance(a_node, dict):
                continue
            cand_a = _decode_douyin_url(a_node.get("main_url") or a_node.get("backup_url") or "")
            if not cand_a:
                continue
            br = int(a_node.get("bitrate") or 0)
            if br >= best_a_br:
                best_a_br = br
                best_a_url = cand_a

    # 2. bit_rate & bit_rate_audio
    for b_node in (video.get("bit_rate") or []):
        if not isinstance(b_node, dict):
            continue
        pa = b_node.get("play_addr") if isinstance(b_node.get("play_addr"), dict) else {}
        urls = pa.get("url_list") or []
        cand = _decode_douyin_url(urls[0]) if urls else ""
        if not cand:
            continue
        vw = int(pa.get("width") or b_node.get("width") or 0)
        vh = int(pa.get("height") or b_node.get("height") or 0)
        br = int(b_node.get("bit_rate") or 0)
        score = min(vw, vh) * 10000000 + br
        if score > best_v_score:
            best_v_score = score
            best_v_url = cand
            if vh or vw:
                best_height = min(vw, vh) if (vw and vh) else max(vw, vh)

    for a_node in (video.get("bit_rate_audio") or []):
        if not isinstance(a_node, dict):
            continue
        meta = a_node.get("audio_meta") if isinstance(a_node.get("audio_meta"), dict) else a_node
        ul = meta.get("url_list")
        cand_a = ""
        if isinstance(ul, dict):
            cand_a = _decode_douyin_url(ul.get("main_url") or ul.get("backup_url") or "")
        elif isinstance(ul, list) and ul:
            cand_a = _decode_douyin_url(ul[0])
        elif isinstance(meta.get("play_addr"), dict) and meta["play_addr"].get("url_list"):
            cand_a = _decode_douyin_url(meta["play_addr"]["url_list"][0])
        if cand_a:
            br = int(a_node.get("bit_rate") or meta.get("bitrate") or 0)
            if br >= best_a_br:
                best_a_br = br
                best_a_url = cand_a

    # 3. 兜底 play_addr_h264 / play_addr（优先 H.264 提升跨平台与相册实况图兼容性）
    if not best_v_url:
        for pa_key in ("play_addr_h264", "play_addr"):
            pa_urls = ((video.get(pa_key) or {}).get("url_list")) or []
            if pa_urls:
                best_v_url = _decode_douyin_url(str(pa_urls[0]))
                if best_v_url:
                    break

    res_label = f"{best_height}P" if best_height > 0 else "1080P"
    return best_v_url, best_a_url, res_label, dur_sec


def _douyin_urls_from_node(node):
    """递归收集一个 play_addr / url_list 类节点中的全部直链（保持原有顺序，自动 Base64 解码）"""
    out = []
    if isinstance(node, str):
        u = _decode_douyin_url(node)
        if u:
            out.append(u)
    elif isinstance(node, list):
        for v in node:
            out.extend(_douyin_urls_from_node(v))
    elif isinstance(node, dict):
        for key in ("url_list", "main_url", "backup_url", "backup_url_list", "backup_urls", "urls", "src", "url", "play_url"):
            if key in node:
                out.extend(_douyin_urls_from_node(node[key]))
    seen = set()
    uniq = []
    for u in out:
        if u not in seen:
            seen.add(u)
            uniq.append(u)
    return uniq


def _douyin_item_duration(item):
    video = item.get("video") if isinstance(item.get("video"), dict) else {}
    raw_dur = item.get("duration") or video.get("duration") or 0
    try:
        dur_num = float(raw_dur)
        return int(dur_num / 1000) if dur_num > 1000 else int(dur_num)
    except Exception:
        return 0


def _collect_douyin_stream_candidates(item):
    """
    收集抖音 aweme item 中全部视频 / 音频直链候选，按画质从高到低排列。
    返回 (video_cands, audio_cands)，每项为 {"url","width","height","bitrate"}。
    同一画质的多个 CDN 地址全部保留，供下载阶段逐条探测（会话签名链对下载器不可用）。
    """
    v_out, a_out = [], []
    if not isinstance(item, dict):
        return v_out, a_out
    video = item.get("video") if isinstance(item.get("video"), dict) else {}

    def _int(v):
        try:
            return int(v or 0)
        except Exception:
            return 0

    def add_v(urls, w=0, h=0, br=0, src=0):
        for u in urls:
            v_out.append({"url": u, "width": _int(w), "height": _int(h), "bitrate": _int(br), "_src": src})

    def add_a(urls, br=0, src=0):
        for u in urls:
            a_out.append({"url": u, "bitrate": _int(br), "_src": src})

    # 1. video_model (DASH 动态音画分离模型，URL 可能为 Base64)
    vm_raw = video.get("video_model")
    vm = None
    if isinstance(vm_raw, dict):
        vm = vm_raw
    elif isinstance(vm_raw, str) and vm_raw.strip().startswith("{"):
        try:
            vm = json.loads(vm_raw)
        except Exception:
            vm = None
    if isinstance(vm, dict):
        dyn = vm.get("dynamic_video") if isinstance(vm.get("dynamic_video"), dict) else vm
        for v_node in (dyn.get("dynamic_video_list") or []):
            if isinstance(v_node, dict):
                add_v(
                    _douyin_urls_from_node(v_node),
                    v_node.get("vwidth") or v_node.get("width"),
                    v_node.get("vheight") or v_node.get("height"),
                    v_node.get("bitrate"),
                    0,
                )
        for a_node in (dyn.get("dynamic_audio_list") or []):
            if isinstance(a_node, dict):
                add_a(_douyin_urls_from_node(a_node), a_node.get("bitrate"), 0)

    # 2. bit_rate / bit_rate_audio (多画质列表)
    for b_node in (video.get("bit_rate") or []):
        if not isinstance(b_node, dict):
            continue
        pa = b_node.get("play_addr") if isinstance(b_node.get("play_addr"), dict) else b_node
        add_v(
            _douyin_urls_from_node(pa),
            pa.get("width") or b_node.get("width"),
            pa.get("height") or b_node.get("height"),
            b_node.get("bit_rate"),
            1,
        )
    for a_node in (video.get("bit_rate_audio") or []):
        if not isinstance(a_node, dict):
            continue
        meta = a_node.get("audio_meta") if isinstance(a_node.get("audio_meta"), dict) else a_node
        urls = _douyin_urls_from_node(meta) or _douyin_urls_from_node(meta.get("play_addr"))
        add_a(urls, a_node.get("bit_rate") or meta.get("bitrate"), 1)

    # 3. 兜底 play_addr_h264 / play_addr
    for key, src in (("play_addr_h264", 3), ("play_addr", 2)):
        pa = video.get(key)
        if isinstance(pa, dict):
            add_v(_douyin_urls_from_node(pa), pa.get("width"), pa.get("height"), 0, src)

    def _dedup(lst):
        seen, out = set(), []
        for c in lst:
            if c["url"] in seen:
                continue
            seen.add(c["url"])
            out.append(c)
        return out

    def _short_side(c):
        w, h = c["width"], c["height"]
        return min(w, h) if (w and h) else max(w, h)

    v_out = _dedup(v_out)
    a_out = _dedup(a_out)
    # 画质(短边)降序 -> 码率降序 -> 来源优先级(数值小者优先)
    v_out.sort(key=lambda c: (_short_side(c), c["bitrate"], -c["_src"]), reverse=True)
    a_out.sort(key=lambda c: (c["bitrate"], -c["_src"]), reverse=True)
    for c in v_out + a_out:
        c.pop("_src", None)
    return v_out, a_out


def _fetch_douyin_share_item(aweme_id, session, ua, attempts=3):
    """
    请求移动端分享页并提取 aweme 条目（视频 / 图文两种路径）。
    分享页对新会话的前 1~2 次请求只返回占位页（服务端借此下发 Cookie），带 Cookie 再请求才会内嵌数据，
    因此在同一会话内重试几次（与安卓端保持 Cookie 的做法一致）。
    """
    aweme_id = str(aweme_id or "").strip()
    if not aweme_id.isdigit():
        return None
    headers = {
        "User-Agent": ua,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    }
    paths = (f"https://www.iesdouyin.com/share/video/{aweme_id}/", f"https://www.iesdouyin.com/share/note/{aweme_id}/")
    attempts = max(1, int(attempts or 1))
    for i in range(attempts):
        for s_url in paths:
            try:
                resp = session.get(s_url, headers=headers, timeout=8)
                router_data = _extract_json_object(resp.text, "_ROUTER_DATA")
                found = _find_douyin_item(router_data) if router_data else None
                if found:
                    return found
            except Exception:
                pass
        if i < attempts - 1:
            time.sleep(0.5)
    return None


def _fetch_douyin_detail_api(aweme_id, session, ua):
    """
    通过 so.douyin.com 详情接口获取完整 aweme_detail（包含图文作品的 images[i].video 实况视频流与 clip_type/live_photo_type）。
    iesdouyin /share/note/ 页面会裁剪掉实况视频节点，此接口可无签名直取完整实况资源。
    """
    aweme_id = str(aweme_id or "").strip()
    if not aweme_id.isdigit():
        return None
    api_url = f"https://so.douyin.com/aweme/v1/web/aweme/detail/?aweme_id={aweme_id}&aid=6383"
    headers = {
        "User-Agent": ua,
        "Referer": "https://www.iesdouyin.com/",
        "Accept": "application/json, text/plain, */*",
    }
    try:
        resp = session.get(api_url, headers=headers, timeout=8)
        if resp.status_code == 200 and resp.text.strip().startswith("{"):
            data = resp.json() or {}
            detail = data.get("aweme_detail")
            if isinstance(detail, dict) and (detail.get("images") or detail.get("video") or detail.get("aweme_id")):
                return detail
    except Exception:
        pass
    return None


def _rank_douyin_candidates(cands):
    """候选按可下载性分级稳定排序（普通直链 > 播放接口 > 会话签名链），同级保持画质顺序"""
    try:
        from .douyin_adapter import douyin_url_tier
        return sorted(cands, key=lambda c: douyin_url_tier(c.get("url")))
    except Exception:
        return list(cands)


def resolve_douyin_by_aweme_id(aweme_id, session=None, proxy=""):
    """
    按抖音视频 ID (aweme_id) 经移动端分享页重新解析出普通直链，供下载阶段的抖音适配兜底调用。
    返回: {"success", "aweme_id", "title", "video_urls", "audio_urls", "resolution", "duration", "headers", "error"}
    """
    aweme_id = str(aweme_id or "").strip()
    base = {"success": False, "aweme_id": aweme_id, "title": "", "video_urls": [], "audio_urls": [],
            "resolution": "", "duration": 0, "headers": {}, "error": ""}
    if not aweme_id.isdigit():
        base["error"] = "无效的视频 ID"
        return base
    own_session = session is None
    if own_session:
        session = _build_session(f"https://www.iesdouyin.com/share/video/{aweme_id}/", proxy=proxy)
    mob_ua = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1"
    item = None
    try:
        item = _fetch_douyin_detail_api(aweme_id, session, mob_ua)
        if item is None:
            item = _fetch_douyin_share_item(aweme_id, session, mob_ua, attempts=3)
        if item is None:
            # 兜底：移动端分享接口
            api_url = f"https://www.iesdouyin.com/web/api/v2/aweme/iteminfo/?item_ids={aweme_id}"
            api_resp = session.get(api_url, headers={"User-Agent": mob_ua}, timeout=6)
            if api_resp.status_code == 200 and api_resp.text.strip():
                item_list = (api_resp.json() or {}).get("item_list") or []
                item = item_list[0] if item_list else None
    except Exception as e:
        base["error"] = f"分享页请求失败: {type(e).__name__}: {e}"
        return base
    finally:
        if own_session:
            try:
                session.close()
            except Exception:
                pass

    if not item:
        base["error"] = "分享页未返回该视频的数据"
        return base
    v_cands, a_cands = _collect_douyin_stream_candidates(item)
    v_cands = _rank_douyin_candidates(v_cands)
    a_cands = _rank_douyin_candidates(a_cands)
    v_urls = [c["url"] for c in v_cands if c["url"]]
    a_urls = [c["url"] for c in a_cands if c["url"]]
    height = v_cands[0]["height"] if v_cands else 0
    base.update({
        "success": bool(v_urls),
        "title": re.sub(r'[\r\n\t]+', ' ', (item.get("desc") or "").strip())[:80],
        "video_urls": v_urls,
        "audio_urls": a_urls,
        "resolution": f"{height}P" if height > 0 else "",
        "duration": _douyin_item_duration(item),
        "headers": {"User-Agent": mob_ua, "Referer": "https://www.douyin.com/"},
        "error": "" if v_urls else "分享页数据中不含视频直链",
    })
    return base


def _extract_douyin_item_from_html(raw_html: str):
    """兼容桌面 SSR (__pace_f / RENDER_DATA / unescaped JSON) 中的 aweme 对象提取"""
    for candidate in (raw_html, urllib.parse.unquote(raw_html)):
        for marker in ("_ROUTER_DATA", "RENDER_DATA"):
            obj = _extract_json_object(candidate, marker)
            found = _find_douyin_item(obj) if obj else None
            if found:
                return found
        # 查找转义/非转义 JSON 片段中的 play_addr / video_model
        normalized = candidate.replace('\\"', '"').replace('\\\\', '\\') if '\\"aweme_id\\"' in candidate else candidate
        for kw in ('"aweme_id"', '"video_model"', '"bit_rate_audio"'):
            pos = normalized.find(kw)
            if pos == -1:
                continue
            for back in range(pos, max(-1, pos - 600), -1):
                if normalized[back] == "{":
                    obj = _extract_json_object(normalized[back:], "{")
                    found = _find_douyin_item(obj) if obj else None
                    if found:
                        return found
                    break
    return None


def _parse_douyin(url, session):
    """解析抖音无水印视频直链与分离音画双流 (手机分享页 _ROUTER_DATA -> __pace_f/RENDER_DATA -> 移动端接口 -> yt-dlp -> 浏览器嗅探)"""
    mob_ua = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1"
    try:
        # 优先使用移动端 UA 跟进短链，避免桌面端触发 JS 人机挑战页
        resp = session.get(url, headers={"User-Agent": mob_ua}, allow_redirects=True, timeout=8)
        final_url = resp.url

        m_vid = (
            re.search(r'/(?:video|note|slides)/(\d+)', final_url)
            or re.search(r'(?:item_ids|modal_id|aweme_id)=(\d+)', final_url)
            or re.search(r'/(?:video|note|slides)/(\d+)', url)
            or re.search(r'(?:item_ids|modal_id|aweme_id)=(\d+)', url)
            or re.search(r'"aweme_?[iI]d"\s*:\s*"(\d+)"', resp.text or "")
        )
        vid_hint = m_vid.group(1) if m_vid else ""
        html = resp.text
        m_title = re.search(r'<title>([^<]+)</title>', html)
        title = m_title.group(1).replace(" - 抖音", "").strip() if m_title else "抖音视频"
        title = re.sub(r'[\r\n\t]+', ' ', title).strip()

        def _build_dy_result(item_obj, fallback_title: str, req_ua: str):
            gallery_res = _extract_douyin_gallery(item_obj, fallback_title, req_ua)
            if gallery_res:
                return gallery_res
            v_cands, a_cands = _collect_douyin_stream_candidates(item_obj)
            if not v_cands:
                return None
            desc = (item_obj.get("desc") or fallback_title or "douyin_video").strip()
            dy_headers = {"User-Agent": req_ua, "Referer": "https://www.douyin.com/"}

            # 抖音直链分"普通直链"与"会话签名链"两类，后者对下载器一律 403。
            # 这里按 可下载性分级 > 画质 逐条轻量探测，锁定第一条真正可下载的直链，其余候选一并交给下载阶段兜底。
            v_ranked = _rank_douyin_candidates(v_cands)
            a_ranked = _rank_douyin_candidates(a_cands)

            def _pick_downloadable(cands):
                if not cands:
                    return "", None, None
                try:
                    from .douyin_adapter import probe_media_url
                except Exception:
                    probe_media_url = None
                if probe_media_url is not None:
                    for c in cands[:8]:
                        info = probe_media_url(session, c["url"], dy_headers, timeout=6.0)
                        if info.get("ok"):
                            return (info.get("final_url") or c["url"]), info, c
                return cands[0]["url"], None, cands[0]

            v_url, _v_info, v_pick = _pick_downloadable(v_ranked)
            a_url, _a_info, a_pick = _pick_downloadable(a_ranked)
            best_height = int((v_pick or {}).get("height") or 0)
            res_lbl = f"{best_height}P" if best_height > 0 else "1080P"
            return {
                "success": True,
                "title": re.sub(r'[\r\n\t]+', ' ', desc)[:80],
                "url": v_url,
                "audio_url": a_url,
                "media_type": "dual_dash" if a_url else "video",
                "duration": _douyin_item_duration(item_obj),
                "resolution": res_lbl,
                "headers": dy_headers,
                "aweme_id": str(item_obj.get("aweme_id") or item_obj.get("awemeId") or vid_hint or ""),
                "url_list": [c["url"] for c in v_ranked if c["url"] != v_url][:12],
                "audio_url_list": [c["url"] for c in a_ranked if c["url"] != a_url][:12],
                "error": ""
            }

        # 引擎 0: 优先请求 so.douyin.com 完整详情接口（保留实况图 images[i].video 动态流与高清源）
        # 若失败再回退至移动端 iesdouyin /share/video/{id}/ 或 /share/note/{id}/ 内嵌 _ROUTER_DATA
        if m_vid:
            vid = m_vid.group(1)
            try:
                detail_item = _fetch_douyin_detail_api(vid, session, mob_ua)
                res_dict = _build_dy_result(detail_item, title or f"douyin_{vid}", mob_ua) if detail_item else None
                if res_dict:
                    return res_dict
            except Exception:
                pass
            try:
                item = _fetch_douyin_share_item(vid, session, mob_ua, attempts=3)
                res_dict = _build_dy_result(item, title or f"douyin_{vid}", mob_ua) if item else None
                if res_dict:
                    return res_dict
            except Exception:
                pass

        # 引擎 1: 从网页源码提取完整 aweme JSON（含 __pace_f / RENDER_DATA / 音画分离），再兜底正则提取直链
        html_item = _extract_douyin_item_from_html(html)
        if html_item:
            res_dict = _build_dy_result(html_item, title, mob_ua)
            if res_dict:
                return res_dict

        # 引擎 1b: 从网页源码直接正则匹配非 download_addr 的无水印视频直链
        def _find_clean_play_regex(src_html: str) -> str:
            for pat in (
                r'"play_addr"\s*:\s*\{\s*"uri"\s*:\s*"[^"]*"\s*,\s*"url_list"\s*:\s*\[\s*"([^"]+)"',
                r'playAddr"\s*:\s*\[\s*\{\s*"src"\s*:\s*"([^"]+)"',
                r'"(https://[^\s"\'<>]+\.douyinvod\.com/[^\s"\'<>]+)"',
            ):
                for mr in re.finditer(pat, src_html):
                    cand = mr.group(1)
                    ctx = src_html[max(0, mr.start() - 80):mr.start()].lower()
                    if "download_addr" in ctx or "downloadaddr" in ctx:
                        continue
                    cleaned = _strip_douyin_watermark_url(cand)
                    if cleaned.startswith("http"):
                        return cleaned
            return ""

        raw_video_url = _find_clean_play_regex(html)
        if not raw_video_url:
            unquoted_html = urllib.parse.unquote(html)
            raw_video_url = _find_clean_play_regex(unquoted_html)

        if raw_video_url:
            return {
                "success": True,
                "title": title,
                "url": raw_video_url,
                "media_type": "video",
                "duration": 0,
                "resolution": "1080P",
                "headers": {"Referer": "https://www.douyin.com/"},
                "error": ""
            }

        # 引擎 2: 尝试移动端官方分享接口
        if m_vid:
            vid = m_vid.group(1)
            api_url = f"https://www.iesdouyin.com/web/api/v2/aweme/iteminfo/?item_ids={vid}"
            headers_mob = {
                "User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 16_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148"
            }
            try:
                api_resp = session.get(api_url, headers=headers_mob, timeout=6)
                if api_resp.status_code == 200 and api_resp.text.strip():
                    data = api_resp.json()
                    item_list = data.get("item_list", [])
                    if item_list:
                        item = item_list[0]
                        res_dict = _build_dy_result(item, title, headers_mob["User-Agent"])
                        if res_dict:
                            return res_dict
            except Exception:
                pass

        # 引擎 3: 尝试调用本地 yt-dlp 解析引擎
        try:
            import yt_dlp
            ydl_proxy = session.proxies.get("https") or session.proxies.get("http") or ""
            ydl_opts = {
                'quiet': True,
                'no_warnings': True,
                'skip_download': True,
                'extract_flat': False,
                'socket_timeout': 6
            }
            if ydl_proxy:
                ydl_opts['proxy'] = ydl_proxy
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(final_url, download=False)
                picked_u, picked_hdrs, picked_res = _pick_clean_ytdlp_url(info)
                if picked_u:
                    return {
                        "success": True,
                        "title": info.get("title") or title,
                        "url": _strip_douyin_watermark_url(picked_u),
                        "media_type": "video",
                        "duration": int(info.get("duration") or 0),
                        "resolution": picked_res or "1080P",
                        "headers": picked_hdrs or info.get("http_headers", {}),
                        "error": ""
                    }
        except Exception:
            pass

        # 引擎 4: 针对强风控平台的市面大厂最佳解决方案 (指引浏览器自动嗅探)
        return {
            "success": False,
            "title": title,
            "url": final_url,
            "target_browser_url": final_url,
            "need_browser": True,
            "error": "该视频触发了抖音动态JS安全防护(Argus/VMP)。请点击右侧【在浏览器中打开并嗅探】，星流浏览器插件将全自动无水印捕获并极速下载！"
        }

    except Exception as e:
        return {
            "success": False,
            "title": "",
            "url": url,
            "target_browser_url": url,
            "need_browser": True,
            "error": f"抖音解析异常: {e}。建议直接点击【在浏览器中打开并嗅探】"
        }


_BILI_DESKTOP_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
_BILI_WBI_MIXIN_TAB = [
    46, 47, 18, 2, 53, 8, 23, 32, 15, 50, 10, 31, 58, 3, 45, 35, 27, 43, 5, 49,
    33, 9, 42, 19, 29, 28, 14, 39, 12, 38, 41, 13, 37, 48, 7, 16, 24, 55, 40,
    61, 26, 17, 0, 1, 60, 51, 30, 4, 22, 25, 54, 21, 56, 59, 6, 63, 57, 62, 11,
    36, 20, 34, 44, 52,
]
_bili_wbi_cache = {"mixin_key": "", "ts": 0.0}


def _merge_cookie_strings(*parts) -> str:
    jar = {}
    for raw in parts:
        if not raw or not isinstance(raw, str):
            continue
        for seg in raw.split(";"):
            if "=" not in seg:
                continue
            k, v = seg.split("=", 1)
            k = k.strip()
            v = v.strip()
            if k and v:
                jar[k] = v
    return "; ".join(f"{k}={v}" for k, v in jar.items())


def _prepare_bili_headers(session, base_headers: dict = None) -> dict:
    """构建 B站 桌面端请求头：同步浏览器登录 Cookie 并自动通过 SPI 接口种入 buvid3/buvid4 防止 412 / -352"""
    hdrs = {
        "Referer": "https://www.bilibili.com/",
        "User-Agent": _BILI_DESKTOP_UA,
    }
    sess_cookie = "; ".join(f"{c.name}={c.value}" for c in getattr(session, "cookies", []) if getattr(c, "name", "") and getattr(c, "value", ""))
    cred_cookie = ""
    try:
        from catcatch_app.core.server import get_cached_browser_credentials
        for _bdom in ("www.bilibili.com", "bilibili.com", "api.bilibili.com"):
            _bcred = get_cached_browser_credentials(_bdom)
            if _bcred and _bcred.get("cookie"):
                cred_cookie = _bcred["cookie"]
                break
    except Exception:
        pass
    merged = _merge_cookie_strings(
        (base_headers or {}).get("Cookie", ""),
        getattr(session, "headers", {}).get("Cookie", ""),
        sess_cookie,
        cred_cookie,
    )
    if "buvid3=" not in merged:
        try:
            r_spi = session.get("https://api.bilibili.com/x/frontend/finger/spi", headers=hdrs, timeout=6)
            if r_spi.status_code == 200:
                spi_data = (r_spi.json() or {}).get("data") or {}
                b3 = (spi_data.get("b_3") or "").strip()
                b4 = (spi_data.get("b_4") or "").strip()
                if b3:
                    merged = _merge_cookie_strings(merged, f"buvid3={b3}; buvid4={b4}; b_nut={int(time.time())}")
        except Exception:
            pass
    if merged:
        hdrs["Cookie"] = merged
    return hdrs


def _get_bili_wbi_mixin_key(session, headers_bili: dict) -> str:
    now = time.time()
    if _bili_wbi_cache["mixin_key"] and now - _bili_wbi_cache["ts"] < 600:
        return _bili_wbi_cache["mixin_key"]
    try:
        r = session.get("https://api.bilibili.com/x/web-interface/nav", headers=headers_bili, timeout=6)
        if r.status_code == 200:
            wbi_img = ((r.json() or {}).get("data") or {}).get("wbi_img") or {}
            img_url = wbi_img.get("img_url") or ""
            sub_url = wbi_img.get("sub_url") or ""
            if img_url and sub_url:
                img_key = img_url.rsplit("/", 1)[-1].split(".")[0]
                sub_key = sub_url.rsplit("/", 1)[-1].split(".")[0]
                raw = img_key + sub_key
                if len(raw) >= 64:
                    mk = "".join(raw[i] for i in _BILI_WBI_MIXIN_TAB)[:32]
                    _bili_wbi_cache["mixin_key"] = mk
                    _bili_wbi_cache["ts"] = now
                    return mk
    except Exception:
        pass
    return _bili_wbi_cache["mixin_key"]


def _sign_bili_wbi_query(params: dict, mixin_key: str) -> str:
    import hashlib
    signed = dict(params)
    signed["wts"] = str(int(time.time()))
    items = sorted((k, re.sub(r"[!'()*]", "", str(v))) for k, v in signed.items())
    query = urllib.parse.urlencode(items)
    w_rid = hashlib.md5((query + mixin_key).encode("utf-8")).hexdigest()
    return f"{query}&w_rid={w_rid}"


def _rank_bili_urls(item_obj: dict) -> list:
    cands = []
    for k in ("baseUrl", "base_url"):
        v = item_obj.get(k)
        if isinstance(v, str) and v.strip() and v.strip() not in cands:
            cands.append(v.strip())
    for k in ("backupUrl", "backup_url"):
        arr = item_obj.get(k)
        if isinstance(arr, list):
            for v in arr:
                if isinstance(v, str) and v.strip() and v.strip() not in cands:
                    cands.append(v.strip())

    def _tier(u_s):
        low = u_s.lower()
        is_pcdn = ("mcdn" in low or "mountaintoys.cn" in low or "szbdyd.com" in low or re.search(r":\d{4,5}/", low) is not None)
        is_upos = ("upos-" in low or "bilivideo.com" in low) and not is_pcdn
        return 0 if is_upos else (2 if is_pcdn else 1)

    cands.sort(key=_tier)
    return cands


def _pick_bili_dash_pair(dash_data: dict):
    if not isinstance(dash_data, dict):
        return None
    videos = dash_data.get("video") or []
    audios = dash_data.get("audio") or []
    if not videos:
        return None

    def _bili_v_score(v_obj):
        qid = int(v_obj.get("id") or 0)
        cid_num = int(v_obj.get("codecid") or 0)
        codecs = str(v_obj.get("codecs") or "").lower()
        # 同清晰度优先 H.264 (codecid=7 / avc1) 兼容播放器与硬件解码
        c_rank = 2 if (cid_num == 7 or codecs.startswith("avc")) else (1 if (cid_num == 12 or codecs.startswith(("hev", "hvc"))) else 0)
        return (qid, c_rank, int(v_obj.get("bandwidth") or 0))

    best_video = max(videos, key=_bili_v_score)
    v_cands = _rank_bili_urls(best_video)
    v_url = v_cands[0] if v_cands else ""
    if not v_url:
        return None

    a_url = ""
    a_cands = []
    if audios:
        aac_pool = [
            a for a in audios
            if str(a.get("codecs") or "").lower().startswith("mp4a") or int(a.get("id") or 0) in (30216, 30232, 30280)
        ]
        best_audio = max(aac_pool or audios, key=lambda a: int(a.get("id") or 0))
        a_cands = _rank_bili_urls(best_audio)
        a_url = a_cands[0] if a_cands else ""

    q_id = int(best_video.get("id") or 80)
    q_name = "1080P" if q_id >= 80 else ("720P" if q_id >= 64 else ("480P" if q_id >= 32 else "360P"))
    if q_id >= 127:
        q_name = "8K"
    elif q_id >= 120:
        q_name = "4K"
    elif q_id == 116:
        q_name = "1080P60"
    elif q_id == 112:
        q_name = "1080P+"

    return {
        "success": True,
        "url": v_url,
        "audio_url": a_url,
        "video_url_list": v_cands,
        "audio_url_list": a_cands,
        "media_type": "bili_dash" if a_url else "video",
        "resolution": q_name,
    }


def _fetch_bili_playurl(session, bvid, cid, headers_bili, is_pgc=False, ep_id=0, aid=0):
    """获取 B站 指定 bvid/aid+cid (或番剧 ep_id+cid) 的最高画质视频与独立音频流"""
    has_sess = "SESSDATA=" in (headers_bili.get("Cookie") or "")
    id_param = f"bvid={bvid}" if bvid else f"aid={aid}"

    def _try_api(api_url: str):
        try:
            r = session.get(api_url, headers=headers_bili, timeout=8)
            if r.status_code != 200 or not r.text.lstrip().startswith("{"):
                return None
            resp_json = r.json()
            if resp_json.get("code") != 0:
                return None
            raw_data = resp_json.get("result") if is_pgc else resp_json.get("data")
            if not isinstance(raw_data, dict):
                return None
            dash_data = raw_data.get("dash")
            if dash_data:
                picked = _pick_bili_dash_pair(dash_data)
                if picked:
                    return picked
            durl_list = raw_data.get("durl") or []
            if durl_list and isinstance(durl_list[0], dict) and durl_list[0].get("url"):
                u0 = durl_list[0]["url"]
                q_id = int(raw_data.get("quality") or 80)
                q_lbl = "1080P" if q_id >= 80 else ("720P" if q_id >= 64 else "480P")
                return {
                    "success": True,
                    "url": u0,
                    "audio_url": "",
                    "video_url_list": [u0] + list(durl_list[0].get("backup_url") or []),
                    "audio_url_list": [],
                    "media_type": "video",
                    "resolution": q_lbl,
                }
        except Exception:
            pass
        return None

    # 1. 构建 DASH 请求链：已登录优先 WBI (可解锁 4K/1080P60/1080P+)，未登录优先带 try_look=1 解锁 1080P
    api_candidates = []
    if is_pgc and ep_id:
        api_candidates.append(f"https://api.bilibili.com/pgc/player/web/playurl?ep_id={ep_id}&cid={cid}&qn=120&fnval=4048&fourk=1&try_look=1")
        api_candidates.append(f"https://api.bilibili.com/pgc/player/web/playurl?ep_id={ep_id}&cid={cid}&qn=80&fnval=4048&fourk=1")
    else:
        std_url = f"https://api.bilibili.com/x/player/playurl?{id_param}&cid={cid}&qn=80&fnval=4048&fnver=0&fourk=1&try_look=1"
        mk = _get_bili_wbi_mixin_key(session, headers_bili)
        wbi_url = ""
        if mk:
            wbi_params = {"cid": cid, "qn": 127 if has_sess else 80, "fnval": 4048, "fnver": 0, "fourk": 1, "try_look": 1}
            if bvid:
                wbi_params["bvid"] = bvid
            else:
                wbi_params["avid"] = aid
            wbi_url = f"https://api.bilibili.com/x/player/wbi/playurl?{_sign_bili_wbi_query(wbi_params, mk)}"
        if has_sess and wbi_url:
            api_candidates.extend([wbi_url, std_url])
        else:
            api_candidates.append(std_url)
            if wbi_url:
                api_candidates.append(wbi_url)

    for api_u in api_candidates:
        hit = _try_api(api_u)
        if hit:
            return hit

    # 2. 兜底 mp4/flv durl & html5 MP4 单流接口
    fallback_apis = (
        [
            f"https://api.bilibili.com/pgc/player/web/playurl?ep_id={ep_id}&cid={cid}&qn=80&fnval=0&fourk=1&try_look=1",
            f"https://api.bilibili.com/pgc/player/web/playurl?ep_id={ep_id}&cid={cid}&qn=80&fnval=1&platform=html5&high_quality=1",
        ]
        if (is_pgc and ep_id)
        else [
            f"https://api.bilibili.com/x/player/playurl?{id_param}&cid={cid}&qn=80&fnval=0&fnver=0&fourk=1&try_look=1",
            f"https://api.bilibili.com/x/player/playurl?{id_param}&cid={cid}&qn=80&fnval=1&platform=html5&high_quality=1",
        ]
    )
    for api_u in fallback_apis:
        hit = _try_api(api_u)
        if hit:
            return hit

    return {"success": False}


def _extract_bili_series(v_data, bvid, cur_page_num=1):
    """从 B站 view API 数据中提取多P分集或 UP主合集 (ugc_season)"""
    pages = v_data.get("pages") or []
    ugc_season = v_data.get("ugc_season")
    base_title = v_data.get("title", f"bilibili_{bvid}")
    cover = v_data.get("pic", "")

    # 1. 多P分集
    if len(pages) > 1:
        episodes = []
        for idx, p in enumerate(pages):
            p_num = p.get("page", idx + 1)
            part_title = p.get("part") or f"P{p_num}"
            episodes.append({
                "index": idx + 1,
                "title": part_title,
                "page_url": f"https://www.bilibili.com/video/{bvid}?p={p_num}",
                "duration": int(p.get("duration") or 0),
                "bvid": bvid,
                "cid": int(p.get("cid") or 0),
                "cover": cover,
                "media_type": "bili_dash",
            })
        return {
            "has_series": True,
            "series_title": base_title,
            "series_type": "bili_pages",
            "total": len(episodes),
            "current_index": max(0, min(len(episodes) - 1, cur_page_num - 1)),
            "episodes": episodes,
        }

    # 2. UP主视频合集 / 播单 (ugc_season)
    if ugc_season and ugc_season.get("sections"):
        episodes = []
        cur_idx = 0
        counter = 0
        for sec in ugc_season.get("sections", []):
            for ep in sec.get("episodes", []):
                counter += 1
                ep_bvid = ep.get("bvid") or ""
                ep_cid = int(ep.get("cid") or 0)
                ep_title = ep.get("title") or (ep.get("arc") or {}).get("title") or f"第{counter}集"
                arc = ep.get("arc") or {}
                if ep_bvid == bvid:
                    cur_idx = len(episodes)
                episodes.append({
                    "index": counter,
                    "title": ep_title,
                    "page_url": f"https://www.bilibili.com/video/{ep_bvid}",
                    "duration": int(arc.get("duration") or 0),
                    "bvid": ep_bvid,
                    "cid": ep_cid,
                    "cover": arc.get("pic") or ugc_season.get("cover") or cover,
                    "media_type": "bili_dash",
                })
        if len(episodes) > 1:
            return {
                "has_series": True,
                "series_title": ugc_season.get("title") or base_title,
                "series_type": "bili_season",
                "total": len(episodes),
                "current_index": cur_idx,
                "episodes": episodes,
            }

    return None


def _parse_bili_bangumi(final_url, session, headers_bili=None):
    """解析 B站 番剧 / 纪录片 / 剧集单集与全集列表"""
    m_ep = re.search(r'/ep(\d+)', final_url)
    m_ss = re.search(r'/ss(\d+)', final_url)
    if not m_ep and not m_ss:
        return None

    headers_bili = headers_bili or _prepare_bili_headers(session)
    param = f"ep_id={m_ep.group(1)}" if m_ep else f"season_id={m_ss.group(1)}"
    api_url = f"https://api.bilibili.com/pgc/view/web/season?{param}"
    try:
        res = session.get(api_url, headers=headers_bili, timeout=8).json()
        if res.get("code") != 0 or not res.get("result"):
            return None

        result = res["result"]
        season_title = result.get("season_title") or result.get("title") or "B站番剧合集"
        eps_raw = result.get("episodes") or []
        if not eps_raw and isinstance(result.get("section"), list):
            for sec in result["section"]:
                if isinstance(sec, dict) and sec.get("episodes"):
                    eps_raw = sec["episodes"]
                    break
        if not eps_raw:
            return None

        target_ep_id = int(m_ep.group(1)) if m_ep else 0
        cur_ep = eps_raw[0]
        cur_idx = 0
        episodes = []
        for idx, ep in enumerate(eps_raw):
            ep_id = int(ep.get("id") or 0)
            ep_cid = int(ep.get("cid") or 0)
            ep_bvid = ep.get("bvid") or ""
            ep_name = ep.get("share_copy") or ep.get("long_title") or ep.get("title") or f"第{idx + 1}话"
            if target_ep_id and ep_id == target_ep_id:
                cur_ep = ep
                cur_idx = idx
            episodes.append({
                "index": idx + 1,
                "title": ep_name,
                "page_url": ep.get("link") or f"https://www.bilibili.com/bangumi/play/ep{ep_id}",
                "duration": int((ep.get("duration") or 0) / 1000) if (ep.get("duration") or 0) > 10000 else int(ep.get("duration") or 0),
                "bvid": ep_bvid,
                "cid": ep_cid,
                "ep_id": ep_id,
                "is_pgc": True,
                "cover": ep.get("cover") or result.get("cover") or "",
                "media_type": "bili_dash",
            })

        stream_info = _fetch_bili_playurl(
            session, cur_ep.get("bvid", ""), int(cur_ep.get("cid") or 0),
            headers_bili, is_pgc=True, ep_id=int(cur_ep.get("id") or 0)
        )
        series_obj = None
        if len(episodes) > 1:
            series_obj = {
                "has_series": True,
                "series_title": season_title,
                "series_type": "bili_bangumi",
                "total": len(episodes),
                "current_index": cur_idx,
                "episodes": episodes,
            }

        if stream_info.get("success"):
            return {
                "success": True,
                "title": cur_ep.get("share_copy") or f"{season_title} - {cur_ep.get('title', '')}".strip(" -"),
                "url": stream_info["url"],
                "audio_url": stream_info.get("audio_url", ""),
                "url_list": stream_info.get("video_url_list", []),
                "audio_url_list": stream_info.get("audio_url_list", []),
                "media_type": stream_info.get("media_type", "bili_dash"),
                "duration": episodes[cur_idx]["duration"],
                "resolution": stream_info.get("resolution", "1080P"),
                "cover": cur_ep.get("cover") or result.get("cover", ""),
                "headers": {"Referer": "https://www.bilibili.com/", "User-Agent": headers_bili["User-Agent"], **({"Cookie": headers_bili["Cookie"]} if headers_bili.get("Cookie") else {})},
                "page_url": final_url,
                "series": series_obj,
                "error": ""
            }
        elif series_obj:
            return {
                "success": False,
                "title": season_title,
                "url": final_url,
                "cover": result.get("cover", ""),
                "series": series_obj,
                "need_browser": True,
                "error": "该番剧需大会员或登录凭证，已识别全部剧集列表！可在浏览登录后用插件同步 Cookie 一键全套抓取。"
            }
    except Exception:
        pass
    return None


def _parse_bili_audio(final_url, session, headers_bili=None):
    """解析 B站 音频单曲 (au...) 与音频专辑/歌单 (am...)"""
    headers_bili = headers_bili or _prepare_bili_headers(session)
    m_am = re.search(r'/audio/am(\d+)', final_url)
    m_au = re.search(r'/audio/au(\d+)', final_url)

    try:
        if m_am:
            menu_id = m_am.group(1)
            info_res = session.get(
                f"https://www.bilibili.com/audio/music-service-c/web/menu/info?sid={menu_id}",
                headers=headers_bili, timeout=8
            ).json()
            songs_res = session.get(
                f"https://www.bilibili.com/audio/music-service-c/web/song/of-menu?sid={menu_id}&pn=1&ps=100",
                headers=headers_bili, timeout=8
            ).json()
            menu_title = ((info_res.get("data") or {}).get("title")) or f"B站音频合集_{menu_id}"
            cover = ((info_res.get("data") or {}).get("cover")) or ""
            songs = ((songs_res.get("data") or {}).get("data")) or []
            if not songs:
                return None

            episodes = []
            for idx, s in enumerate(songs):
                sid = s.get("id")
                episodes.append({
                    "index": idx + 1,
                    "title": s.get("title") or f"音频_{sid}",
                    "page_url": f"https://www.bilibili.com/audio/au{sid}",
                    "duration": int(s.get("duration") or 0),
                    "audio_sid": sid,
                    "cover": s.get("cover") or cover,
                    "media_type": "audio",
                })

            first_sid = songs[0].get("id")
            first_url = _fetch_bili_audio_stream(session, first_sid, headers_bili)
            return {
                "success": bool(first_url),
                "title": songs[0].get("title") or menu_title,
                "url": first_url or episodes[0]["page_url"],
                "media_type": "audio",
                "duration": episodes[0]["duration"],
                "resolution": "高品质音频",
                "cover": cover,
                "headers": {"Referer": "https://www.bilibili.com", "User-Agent": headers_bili["User-Agent"]},
                "series": {
                    "has_series": len(episodes) > 1,
                    "series_title": menu_title,
                    "series_type": "bili_audio",
                    "total": len(episodes),
                    "current_index": 0,
                    "episodes": episodes,
                },
                "error": "" if first_url else "已提取音频歌单，部分曲目可能需要登录后获取播放链接"
            }

        elif m_au:
            sid = m_au.group(1)
            info_res = session.get(
                f"https://www.bilibili.com/audio/music-service-c/web/song/info?sid={sid}",
                headers=headers_bili, timeout=8
            ).json()
            s_data = info_res.get("data") or {}
            title = s_data.get("title") or f"au{sid}"
            stream_url = _fetch_bili_audio_stream(session, sid, headers_bili)
            if stream_url:
                return {
                    "success": True,
                    "title": title,
                    "url": stream_url,
                    "media_type": "audio",
                    "duration": int(s_data.get("duration") or 0),
                    "resolution": "高品质音频",
                    "cover": s_data.get("cover") or "",
                    "headers": {"Referer": "https://www.bilibili.com", "User-Agent": headers_bili["User-Agent"]},
                    "error": ""
                }
    except Exception:
        pass
    return None


def _fetch_bili_audio_stream(session, sid, headers_bili):
    try:
        u_res = session.get(
            f"https://www.bilibili.com/audio/music-service-c/web/url?sid={sid}&privilege=2&quality=2",
            headers=headers_bili, timeout=8
        ).json()
        cdns = ((u_res.get("data") or {}).get("cdns")) or []
        return cdns[0] if cdns else ""
    except Exception:
        return ""


def _build_gallery_or_files_result(
    items: list,
    title: str,
    headers: dict,
    series_type: str = "gallery",
    used_proxy: str = "",
    title_candidates: list = None,
):
    """将提取到的一组图片/附件资源封装为标准解析结果（单条直接返回，多条附带 series 供勾选批量下载）"""
    if not items:
        return None
    clean_title = re.sub(r'[\r\n\t]+', ' ', (title or "网页资源").strip())[:80] or "网页资源"
    episodes = []
    seen_urls = set()
    for it in items:
        u = _clean_resource_watermark_url((it.get("url") or "").strip())
        if not u or not u.startswith("http") or u in seen_urls:
            continue
        seen_urls.add(u)
        m_type = it.get("media_type") or "file"
        default_ext = ".jpg" if m_type == "image" else (".m4a" if m_type == "audio" else (".mp4" if m_type == "video" else ".bin"))
        ext = it.get("ext") or _infer_url_extension(u, default_ext=default_ext)
        idx = len(episodes) + 1
        ep_title = (it.get("title") or "").strip() or (f"{clean_title}_{idx:02d}" if clean_title else f"资源_{idx:02d}")
        default_res = (
            f"动图 ({ext.lstrip('.').upper()})" if ext.lower() in (".gif", ".apng")
            else ("原图" if m_type == "image" else f"文件 ({ext.lstrip('.').upper()})")
        )
        episodes.append({
            "index": idx,
            "title": ep_title,
            "url": u,
            "audio_url": _clean_resource_watermark_url(it.get("audio_url") or "") if it.get("audio_url") else "",
            "page_url": u,
            "duration": int(it.get("duration") or 0),
            "cover": it.get("cover_url") or it.get("cover") or (u if m_type == "image" else ""),
            "cover_url": it.get("cover_url") or it.get("cover") or "",
            "media_type": m_type,
            "format": ext.lstrip("."),
            "resolution": it.get("resolution") or default_res,
        })
    if not episodes:
        return None
    first = episodes[0]
    img_cnt = sum(1 for e in episodes if e["media_type"] == "image")
    live_cnt = sum(1 for e in episodes if e["media_type"] == "live_photo")
    total_visual = img_cnt + live_cnt
    if live_cnt > 0 and total_visual == len(episodes):
        res_label = (
            f"动态实况图共 {live_cnt} 张" if live_cnt == total_visual and live_cnt > 1
            else (f"动态实况图" if len(episodes) == 1 else f"图文共 {total_visual} 张 (含 {live_cnt} 张实况图)")
        )
    else:
        res_label = (
            f"图文共 {img_cnt} 张" if img_cnt > 1 and len(episodes) == img_cnt
            else (f"共 {len(episodes)} 项资源" if len(episodes) > 1 else first["resolution"])
        )
    series_obj = None
    if len(episodes) > 1:
        series_obj = {
            "has_series": True,
            "series_title": clean_title,
            "series_type": series_type,
            "total": len(episodes),
            "current_index": 0,
            "episodes": episodes,
        }
    return {
        "success": True,
        "title": clean_title,
        "title_candidates": title_candidates or [clean_title],
        "url": first["url"],
        "audio_url": first.get("audio_url", ""),
        "media_type": first["media_type"],
        "format": first["format"],
        "cover": first.get("cover", ""),
        "cover_url": first.get("cover_url", ""),
        "duration": 0,
        "resolution": res_label,
        "cover": first["cover"],
        "headers": headers,
        "series": series_obj,
        "used_proxy": used_proxy,
        "error": "",
    }


def _extract_bili_opus_or_article(final_url: str, html: str, session):
    """提取 B站 动态/Opus/专栏图文中的高清配图（过滤头像与装饰图标）"""
    if not html or not any(k in final_url for k in ("/opus/", "t.bilibili.com", "/read/cv", "h.bilibili.com")):
        return None
    hdrs = {
        "Referer": "https://www.bilibili.com/",
        "User-Agent": session.headers.get("User-Agent", "Mozilla/5.0"),
    }
    m_t = re.search(r'<meta[^>]+(?:property|name)=["\'](?:og:title|title)["\'][^>]+content=["\']([^"\']+)["\']', html, re.I)
    if not m_t:
        m_t = re.search(r'<title>([^<]+)</title>', html, re.I)
    title = (m_t.group(1).replace("_哔哩哔哩_bilibili", "").replace("- 哔哩哔哩", "").strip() if m_t else "B站动态图文")
    unesc = _unescape_web_html(html)
    img_items = []
    seen = set()
    for pat in (
        r'["\'](https?://[^"\'<>\s]+\.hdslb\.com/bfs/(?:new_dyn|opus|article|album|archive)/[^"\'<>\s]+?\.(?:jpg|jpeg|png|webp|gif|avif)[^"\'<>\s]*)["\']',
        r'property=["\']og:image["\'][^>]+content=["\'](https?://[^"\']+)["\']',
        r'<img[^>]+(?:src|data-src)=["\'](https?:?//[^"\']+\.hdslb\.com/bfs/(?:new_dyn|opus|article|album)/[^"\']+)["\']',
    ):
        for m in re.finditer(pat, unesc, re.I):
            u = m.group(1).strip()
            if u.startswith("//"):
                u = "https:" + u
            low = u.lower()
            if any(bad in low for bad in ("/bfs/face/", "/bfs/garb/", "/bfs/sycp/", "/bfs/activity", "@1e_", "@48w_", "favicon", "avatar")):
                continue
            clean_u = re.sub(r'@[0-9]+w_[^"\'\s]*$', '', u)
            if clean_u not in seen:
                seen.add(clean_u)
                img_items.append({"url": clean_u, "media_type": "image"})
    return _build_gallery_or_files_result(img_items, title, hdrs, series_type="gallery") if img_items else None


def _parse_bilibili(url, session):
    """解析 B站 视频/番剧/音频合集 (自动识别 BV/av 号、b23 短链、分P cid、同系列合集、WBI/try_look 高清音视频流与 HTML 内嵌兜底)"""
    try:
        headers_bili = _prepare_bili_headers(session)
        req_url = re.sub(r'://m\.bilibili\.com/', '://www.bilibili.com/', url, flags=re.I)
        resp = session.get(req_url, headers=headers_bili, allow_redirects=True, timeout=8)
        final_url = re.sub(r'://m\.bilibili\.com/', '://www.bilibili.com/', resp.url or req_url, flags=re.I)
        page_html = resp.text or ""
        if final_url != (resp.url or ""):
            try:
                desk_resp = session.get(final_url, headers=headers_bili, allow_redirects=True, timeout=8)
                final_url = desk_resp.url or final_url
                if desk_resp.text:
                    page_html = desk_resp.text
            except Exception:
                pass

        # 1. 番剧 / 纪录片
        if "/bangumi/play/" in final_url:
            pgm_res = _parse_bili_bangumi(final_url, session, headers_bili=headers_bili)
            if pgm_res:
                return pgm_res

        # 2. 音频单曲 / 歌单合集
        if "/audio/" in final_url:
            au_res = _parse_bili_audio(final_url, session, headers_bili=headers_bili)
            if au_res:
                return au_res

        # 3. 提取 BV 号或 av 号（兼容 URL 路径、查询参数及 HTML 内嵌 canonical / __INITIAL_STATE__）
        m_bv = re.search(r'(BV[a-zA-Z0-9]+)', final_url) or re.search(r'[?&]bvid=(BV[a-zA-Z0-9]+)', final_url)
        m_aid = re.search(r'/video/av(\d+)', final_url, re.I) or re.search(r'[?&]aid=(\d+)', final_url)
        if not m_bv and not m_aid and page_html:
            m_bv = re.search(r'https?://www\.bilibili\.com/video/(BV[a-zA-Z0-9]+)', page_html)
            if not m_bv:
                m_aid = re.search(r'"aid"\s*:\s*(\d{3,})', page_html)

        if not m_bv and not m_aid:
            opus_res = _extract_bili_opus_or_article(final_url, page_html, session)
            if opus_res:
                return opus_res
            return _parse_generic_web(final_url, session)

        bvid = m_bv.group(1) if m_bv else ""
        aid = int(m_aid.group(1)) if m_aid else 0

        # 提取 ?p=N 分集号
        parsed_q = urllib.parse.parse_qs(urllib.parse.urlparse(final_url).query)
        try:
            target_p = max(1, int((parsed_q.get("p") or ["1"])[0]))
        except Exception:
            target_p = 1

        # 调用 B站公共 Web 接口获取基本信息、pages 分P 与 ugc_season 合集（失败时降级到 HTML __INITIAL_STATE__）
        view_api = (
            f"https://api.bilibili.com/x/web-interface/view?bvid={bvid}"
            if bvid else
            f"https://api.bilibili.com/x/web-interface/view?aid={aid}"
        )
        v_data = None
        api_err_msg = ""
        try:
            vr = session.get(view_api, headers=headers_bili, timeout=8)
            if vr.status_code == 200 and vr.text.lstrip().startswith("{"):
                view_resp = vr.json()
                if view_resp.get("code") == 0 and isinstance(view_resp.get("data"), dict):
                    v_data = view_resp["data"]
                    if not bvid:
                        bvid = v_data.get("bvid") or ""
                    if not aid:
                        aid = int(v_data.get("aid") or 0)
                else:
                    api_err_msg = view_resp.get("message") or f"code={view_resp.get('code')}"
        except Exception as _ve:
            api_err_msg = str(_ve)

        if v_data is None and page_html and "videoData" in page_html:
            init_obj = _extract_json_object(page_html, "window.__INITIAL_STATE__")
            if isinstance(init_obj, dict) and isinstance(init_obj.get("videoData"), dict):
                v_data = init_obj["videoData"]
                if not bvid:
                    bvid = v_data.get("bvid") or ""
                if not aid:
                    aid = int(v_data.get("aid") or 0)

        if v_data is None:
            return {"success": False, "title": "", "url": "", "error": f"B站接口错误: {api_err_msg or '未能获取视频信息'}"}

        title = v_data.get("title") or (f"bilibili_{bvid}" if bvid else f"bilibili_av{aid}")
        pages = v_data.get("pages") or []
        cid = int(v_data.get("cid") or 0)
        duration = int(v_data.get("duration") or 0)

        if pages and 1 <= target_p <= len(pages):
            p_info = pages[target_p - 1]
            cid = int(p_info.get("cid") or cid)
            duration = int(p_info.get("duration") or duration)
            if len(pages) > 1 and p_info.get("part"):
                title = f"{title} - P{target_p} {p_info.get('part')}"

        cover = v_data.get("pic", "")
        if cover.startswith("http://"):
            cover = "https://" + cover[7:]
        series_info = _extract_bili_series(v_data, bvid, cur_page_num=target_p) if bvid else None

        stream_info = _fetch_bili_playurl(session, bvid, cid, headers_bili, aid=aid) if cid else {"success": False}
        if not stream_info.get("success") and page_html and "__playinfo__" in page_html:
            pi_obj = _extract_json_object(page_html, "window.__playinfo__")
            pi_data = (pi_obj or {}).get("data") or (pi_obj or {}).get("result") or {}
            if isinstance(pi_data, dict):
                if pi_data.get("dash"):
                    picked = _pick_bili_dash_pair(pi_data["dash"])
                    if picked:
                        stream_info = picked
                elif pi_data.get("durl"):
                    d0 = pi_data["durl"][0]
                    if isinstance(d0, dict) and d0.get("url"):
                        stream_info = {
                            "success": True,
                            "url": d0["url"],
                            "audio_url": "",
                            "video_url_list": [d0["url"]] + list(d0.get("backup_url") or []),
                            "audio_url_list": [],
                            "media_type": "video",
                            "resolution": "720P",
                        }

        if stream_info.get("success"):
            out_hdrs = {
                "Referer": "https://www.bilibili.com/",
                "User-Agent": headers_bili["User-Agent"],
            }
            if headers_bili.get("Cookie"):
                out_hdrs["Cookie"] = headers_bili["Cookie"]
            return {
                "success": True,
                "title": title,
                "url": stream_info["url"],
                "audio_url": stream_info.get("audio_url", ""),
                "url_list": stream_info.get("video_url_list", []),
                "audio_url_list": stream_info.get("audio_url_list", []),
                "media_type": stream_info.get("media_type", "video"),
                "duration": duration,
                "resolution": stream_info.get("resolution", "1080P"),
                "cover": cover,
                "headers": out_hdrs,
                "page_url": final_url,
                "series": series_info,
                "error": ""
            }

        return {
            "success": False,
            "title": title,
            "url": "",
            "cover": cover,
            "series": series_info,
            "need_browser": True,
            "error": f"未能提取到 B站视频流({api_err_msg or '可能需登录或大会员'})，请在内置浏览器或扩展中登录后嗅探！"
        }

    except Exception as e:
        return {"success": False, "title": "", "url": "", "error": f"B站解析异常: {e}"}


def _parse_youtube_or_ytdlp(url, session):
    """解析 YouTube 单视频 / 播放列表 (Playlist) 或 yt-dlp 支持的其他站点"""
    try:
        import yt_dlp
        ydl_proxy = session.proxies.get("https") or session.proxies.get("http") or ""
        ydl_opts = {
            "quiet": True,
            "no_warnings": True,
            "skip_download": True,
            "extract_flat": "in_playlist",
            "socket_timeout": 8,
        }
        if ydl_proxy:
            ydl_opts["proxy"] = ydl_proxy
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)
            if not info:
                return _parse_generic_web(url, session)

            # 若为播放列表/合集
            if info.get("_type") == "playlist" or info.get("entries"):
                entries = [e for e in (info.get("entries") or []) if e]
                episodes = []
                for idx, e in enumerate(entries[:200]):
                    ep_url = e.get("url") or e.get("webpage_url") or ""
                    if ep_url and not ep_url.startswith("http") and e.get("id"):
                        ep_url = f"https://www.youtube.com/watch?v={e['id']}"
                    episodes.append({
                        "index": idx + 1,
                        "title": e.get("title") or f"Video {idx + 1}",
                        "page_url": ep_url,
                        "duration": int(e.get("duration") or 0),
                        "cover": e.get("thumbnail") or "",
                        "media_type": "video",
                    })
                first_res = _parse_youtube_single(episodes[0]["page_url"], session=session) if episodes else {}
                return {
                    "success": bool(first_res.get("url")),
                    "title": info.get("title") or (episodes[0]["title"] if episodes else "Playlist"),
                    "url": first_res.get("url") or (episodes[0]["page_url"] if episodes else url),
                    "audio_url": first_res.get("audio_url", ""),
                    "media_type": first_res.get("media_type", "video"),
                    "duration": first_res.get("duration", 0),
                    "resolution": first_res.get("resolution", "1080P"),
                    "cover": first_res.get("cover", ""),
                    "headers": first_res.get("headers", {}),
                    "series": {
                        "has_series": len(episodes) > 1,
                        "series_title": info.get("title") or "YouTube 播放列表",
                        "series_type": "yt_playlist",
                        "total": len(episodes),
                        "current_index": 0,
                        "episodes": episodes,
                    } if len(episodes) > 1 else None,
                    "error": "" if first_res.get("url") else "已读取列表，若单集解析受阻可配合浏览器扩展嗅探",
                }
            else:
                return _parse_youtube_single(url, pre_info=info, session=session)
    except Exception:
        vid = _extract_youtube_video_id(url)
        if vid:
            it_res = _parse_youtube_innertube(vid, session=session, page_url=url)
            if it_res:
                return it_res
        return _parse_generic_web(url, session)


def _is_ytdlp_hls_format(f: dict) -> bool:
    proto = str(f.get("protocol") or "").lower()
    u = str(f.get("url") or "").lower()
    return ("m3u8" in proto) or "/hls_playlist/" in u or ".m3u8" in u.split("?")[0]


def _pick_clean_ytdlp_url(info: dict):
    """从 yt-dlp 解析结果中筛选无水印格式（显式避开 watermark / download_addr 与 HLS 清单混入直链）"""
    if not isinstance(info, dict):
        return "", {}, ""
    formats = info.get("formats") or []
    clean_cands = []
    hls_cands = []
    for f in formats:
        if not isinstance(f, dict) or not f.get("url"):
            continue
        f_desc = f"{f.get('format_id', '')} {f.get('format_note', '')} {f.get('format', '')}".lower()
        if any(bad in f_desc for bad in ("watermark", "download_addr", "watermarked")):
            continue
        vcodec = (f.get("vcodec") or "").lower()
        acodec = (f.get("acodec") or "").lower()
        if vcodec == "none":
            continue
        has_both = 1 if (acodec and acodec != "none") else 0
        ext_score = 2 if (f.get("ext") or "").lower() == "mp4" else 1
        h = int(f.get("height") or 0)
        tbr = float(f.get("tbr") or 0)
        item = ((has_both, ext_score, h, tbr), f)
        if _is_ytdlp_hls_format(f):
            hls_cands.append(item)
        else:
            clean_cands.append(item)
    pool = clean_cands or hls_cands
    if pool:
        pool.sort(key=lambda x: x[0], reverse=True)
        best = pool[0][1]
        bh = int(best.get("height") or 0)
        return best["url"], (best.get("http_headers") or info.get("http_headers") or {}), (f"{bh}P" if bh > 0 else "高清")
    u = info.get("url") or ""
    bh = int(info.get("height") or 0)
    return u, (info.get("http_headers") or {}), (f"{bh}P" if bh > 0 else "高清")


def _extract_youtube_video_id(url: str) -> str:
    s = str(url or "").strip()
    if not s:
        return ""
    m = re.search(r"(?:youtu\\.be/|/shorts/|/embed/|/live/|/v/|[?&]v=)([A-Za-z0-9_-]{11})", s)
    return m.group(1) if m else ""


def _pick_youtube_ytdlp_streams(info: dict):
    """从 yt-dlp 解析结果中同时提取最优画质直链视频轨与音轨（排除 m3u8_native 避免误当作原始 m4s/mp4 混流）"""
    if not isinstance(info, dict):
        return "", "", {}, "", [], []
    formats = info.get("formats") or []
    base_hdrs = dict(info.get("http_headers") or {})
    v_cands = []
    a_cands = []
    prog_cands = []
    hls_cands = []
    for f in formats:
        if not isinstance(f, dict) or not f.get("url"):
            continue
        f_desc = f"{f.get('format_id', '')} {f.get('format_note', '')} {f.get('format', '')}".lower()
        if any(bad in f_desc for bad in ("watermark", "download_addr", "watermarked", "storyboard")):
            continue
        vc = (f.get("vcodec") or "").lower()
        ac = (f.get("acodec") or "").lower()
        ext = (f.get("ext") or "").lower()
        h = int(f.get("height") or 0)
        tbr = float(f.get("tbr") or f.get("vbr") or f.get("abr") or 0)
        if _is_ytdlp_hls_format(f):
            if vc and vc != "none":
                hls_cands.append(((h, tbr), f))
            continue
        if vc and vc != "none":
            if ac and ac != "none":
                ext_s = 2 if ext == "mp4" else 1
                prog_cands.append(((ext_s, h, tbr), f))
            else:
                # 优先 H.264/MP4 以兼容多数播放器，其次高分辨率
                c_s = 2 if ("avc" in vc or ext == "mp4") else 1
                v_cands.append(((h, c_s, tbr), f))
        elif ac and ac != "none":
            ext_s = 2 if ext in ("m4a", "mp4") or "mp4a" in ac else 1
            a_cands.append(((ext_s, tbr), f))

    v_cands.sort(key=lambda x: x[0], reverse=True)
    a_cands.sort(key=lambda x: x[0], reverse=True)
    prog_cands.sort(key=lambda x: x[0], reverse=True)
    hls_cands.sort(key=lambda x: x[0], reverse=True)

    # 若仅需标清直链或无独立音频，采用 progressive；若有更高画质自适应轨+音轨则返回 dual_dash
    if v_cands and a_cands:
        best_v = v_cands[0][1]
        best_a = a_cands[0][1]
        bh = int(best_v.get("height") or 0)
        hdrs = dict(best_v.get("http_headers") or base_hdrs)
        v_list = [c[1]["url"] for c in v_cands[:8]]
        a_list = [c[1]["url"] for c in a_cands[:6]]
        return best_v["url"], best_a["url"], hdrs, (f"{bh}P" if bh > 0 else "1080P"), v_list, a_list

    if prog_cands:
        best = prog_cands[0][1]
        bh = int(best.get("height") or 0)
        return best["url"], "", (best.get("http_headers") or base_hdrs), (f"{bh}P" if bh > 0 else "720P"), [c[1]["url"] for c in prog_cands[:6]], []

    if hls_cands:
        best = hls_cands[0][1]
        bh = int(best.get("height") or 0)
        return best["url"], "", (best.get("http_headers") or base_hdrs), (f"{bh}P" if bh > 0 else "1080P"), [c[1]["url"] for c in hls_cands[:6]], []

    u, hdrs, res = _pick_clean_ytdlp_url(info)
    return u, "", hdrs, res, ([u] if u else []), []


def _parse_youtube_streaming_obj(player_obj: dict, page_url: str = ""):
    if not isinstance(player_obj, dict):
        return None
    sd = player_obj.get("streamingData") or {}
    vd = player_obj.get("videoDetails") or {}
    title = str(vd.get("title") or "").strip() or "YouTube Video"
    duration = int(float(vd.get("lengthSeconds") or 0))
    thumbs = ((vd.get("thumbnail") or {}).get("thumbnails") or [])
    cover = str(thumbs[-1].get("url") or "").strip() if thumbs else ""

    vids = []
    auds = []
    prog = []
    for f in (sd.get("adaptiveFormats") or []):
        if not isinstance(f, dict):
            continue
        u = str(f.get("url") or "").strip()
        if not u.startswith("http"):
            continue
        mt = str(f.get("mimeType") or "").lower()
        br = int(f.get("bitrate") or 0)
        if mt.startswith("video/"):
            h = int(f.get("height") or 0)
            c_s = 2 if ("avc1" in mt or "video/mp4" in mt) else 1
            vids.append(((h, c_s, br), u, h))
        elif mt.startswith("audio/"):
            a_s = 2 if ("audio/mp4" in mt or "mp4a" in mt) else 1
            auds.append(((a_s, br), u))
    for f in (sd.get("formats") or []):
        if not isinstance(f, dict):
            continue
        u = str(f.get("url") or "").strip()
        if not u.startswith("http"):
            continue
        h = int(f.get("height") or 0)
        br = int(f.get("bitrate") or 0)
        prog.append(((h, br), u, h))

    vids.sort(key=lambda x: x[0], reverse=True)
    auds.sort(key=lambda x: x[0], reverse=True)
    prog.sort(key=lambda x: x[0], reverse=True)

    hdrs = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
        "Referer": page_url or "https://www.youtube.com/",
    }
    if vids and auds:
        bh = vids[0][2]
        return {
            "success": True,
            "title": title,
            "url": vids[0][1],
            "audio_url": auds[0][1],
            "media_type": "dual_dash",
            "duration": duration,
            "resolution": f"{bh}P" if bh > 0 else "1080P",
            "cover": cover,
            "headers": hdrs,
            "video_urls": [v[1] for v in vids[:8]],
            "audio_urls": [a[1] for a in auds[:6]],
            "error": "",
        }
    if prog:
        bh = prog[0][2]
        return {
            "success": True,
            "title": title,
            "url": prog[0][1],
            "audio_url": "",
            "media_type": "video",
            "duration": duration,
            "resolution": f"{bh}P" if bh > 0 else "720P",
            "cover": cover,
            "headers": hdrs,
            "video_urls": [p[1] for p in prog[:6]],
            "audio_urls": [],
            "error": "",
        }
    return None


def _get_cached_site_cookie(*domains) -> str:
    try:
        from catcatch_app.core.server import get_cached_browser_credentials
        for dom in domains:
            cred = get_cached_browser_credentials(dom)
            if cred and cred.get("cookie"):
                return cred["cookie"]
    except Exception:
        pass
    return ""


def _parse_youtube_innertube(video_id: str, session=None, page_url: str = ""):
    if not video_id:
        return None
    sess = session or _build_session("https://www.youtube.com/")
    yt_cookie = _merge_cookie_strings(
        getattr(sess, "headers", {}).get("Cookie", ""),
        _get_cached_site_cookie("www.youtube.com", "youtube.com", "m.youtube.com"),
    )
    clients = [
        (
            "ANDROID_VR",
            "1.60.19",
            "Mozilla/5.0 (Linux; Android 14; Quest 3) AppleWebKit/537.36 (KHTML, like Gecko) OculusBrowser/36.0.0.0 Chrome/131.0.0.0 VR Safari/537.36",
            {"clientName": "ANDROID_VR", "clientVersion": "1.60.19", "osName": "Android", "osVersion": "14", "androidSdkVersion": 34},
        ),
        (
            "IOS",
            "19.45.4",
            "com.google.ios.youtube/19.45.4 (iPhone16,2; U; CPU iOS 18_1_0 like Mac OS X;)",
            {"clientName": "IOS", "clientVersion": "19.45.4", "deviceMake": "Apple", "deviceModel": "iPhone16,2", "osName": "iPhone", "osVersion": "18.1.0.22B83"},
        ),
    ]
    proxy_candidates = [""]
    if not sess.proxies:
        try:
            from .config import detect_local_active_proxies
            for act in detect_local_active_proxies():
                if act.get("url"):
                    proxy_candidates.append(act["url"])
        except Exception:
            pass

    for px in proxy_candidates:
        px_kw = {"proxies": {"http": px, "https": px}} if px else {}
        for _, _, ua, ctx_client in clients:
            try:
                payload = {
                    "videoId": video_id,
                    "context": {"client": {**ctx_client, "hl": "zh-CN", "gl": "US"}},
                    "contentCheckOk": True,
                    "racyCheckOk": True,
                }
                it_hdrs = {"User-Agent": ua, "Content-Type": "application/json", "Origin": "https://www.youtube.com"}
                if yt_cookie:
                    it_hdrs["Cookie"] = yt_cookie
                resp = sess.post(
                    "https://www.youtube.com/youtubei/v1/player?prettyPrint=false",
                    json=payload,
                    headers=it_hdrs,
                    timeout=8,
                    **px_kw,
                )
                if resp.status_code == 200:
                    parsed = _parse_youtube_streaming_obj(resp.json(), page_url=page_url)
                    if parsed:
                        parsed["headers"]["User-Agent"] = ua
                        if px:
                            parsed["used_proxy"] = px
                        return parsed
            except Exception:
                continue

    # 兜底：抓 watch 页 ytInitialPlayerResponse JSON
    try:
        r_page, used_p = _fetch_with_proxy_fallback(sess, page_url or f"https://www.youtube.com/watch?v={video_id}", timeout=8)
        if r_page is not None and r_page.status_code == 200:
            idx = r_page.text.find("ytInitialPlayerResponse")
            if idx != -1:
                brace = r_page.text.find("{", idx)
                if brace != -1:
                    player_obj, _ = json.JSONDecoder().raw_decode(r_page.text[brace:])
                    parsed = _parse_youtube_streaming_obj(player_obj, page_url=page_url)
                    if parsed:
                        if used_p:
                            parsed["used_proxy"] = used_p
                        return parsed
    except Exception:
        pass
    return None


def _parse_youtube_single(url, pre_info=None, session=None):
    try:
        import yt_dlp
        ydl_proxy = (session.proxies.get("https") or session.proxies.get("http") or "") if session is not None else ""
        if pre_info and (pre_info.get("url") or pre_info.get("formats")):
            info = pre_info
        else:
            ydl_opts = {"quiet": True, "no_warnings": True, "skip_download": True, "socket_timeout": 8}
            if ydl_proxy:
                ydl_opts["proxy"] = ydl_proxy
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(url, download=False)
        picked_u, picked_au, picked_hdrs, picked_res, v_list, a_list = _pick_youtube_ytdlp_streams(info)
        if picked_u:
            is_hls = ".m3u8" in picked_u.split("?")[0].lower() or "/hls_playlist/" in picked_u.lower()
            m_type = "m3u8" if is_hls else ("dual_dash" if picked_au else "video")
            return {
                "success": True,
                "title": info.get("title") or "YouTube Video",
                "url": picked_u,
                "audio_url": "" if is_hls else picked_au,
                "media_type": m_type,
                "duration": int(info.get("duration") or 0),
                "resolution": picked_res or "高清",
                "cover": info.get("thumbnail") or "",
                "headers": picked_hdrs,
                "video_urls": v_list,
                "audio_urls": [] if is_hls else a_list,
                "error": "",
            }
    except Exception:
        pass

    vid = _extract_youtube_video_id(url)
    if vid:
        it_res = _parse_youtube_innertube(vid, session=session, page_url=url)
        if it_res:
            return it_res
    return {"success": False, "url": ""}


def _find_tiktok_item(obj):
    if isinstance(obj, dict):
        vid = obj.get("video")
        if isinstance(vid, dict) and (vid.get("playAddr") or vid.get("bitrateInfo") or obj.get("imagePost")):
            return obj
        if "itemStruct" in obj and isinstance(obj["itemStruct"], dict):
            return obj["itemStruct"]
        for v in obj.values():
            found = _find_tiktok_item(v)
            if found:
                return found
    elif isinstance(obj, list):
        for v in obj:
            found = _find_tiktok_item(v)
            if found:
                return found
    return None


def _parse_tiktok(url, session):
    """TikTok 无水印视频与图集解析（提取 bitrateInfo / playAddr 原画流，规避带水印 downloadAddr）"""
    desktop_ua = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    try:
        resp, _used_p = _fetch_with_proxy_fallback(session, url, headers={"User-Agent": desktop_ua, "Referer": "https://www.tiktok.com/"}, timeout=10)
        final_url = resp.url or url
        html = resp.text or ""
        unesc = _unescape_web_html(html)
        m_title = re.search(r'<title>([^<]+)</title>', html, re.I)
        title = (m_title.group(1).replace(" | TikTok", "").strip() if m_title else "") or "TikTok Video"

        item = None
        for marker in ('<script id="__UNIVERSAL_DATA_FOR_REHYDRATION__"', '<script id="SIGI_STATE"', '"itemInfo"'):
            obj = _extract_json_object(html, marker)
            item = _find_tiktok_item(obj) if obj else None
            if item:
                break

        if isinstance(item, dict):
            desc = re.sub(r'[\r\n\t]+', ' ', str(item.get("desc") or title)).strip()[:80]
            img_post = item.get("imagePost") if isinstance(item.get("imagePost"), dict) else {}
            imgs = img_post.get("images") or []
            if isinstance(imgs, list) and imgs:
                tk_imgs = []
                for im in imgs:
                    ul = (((im.get("imageURL") or {}).get("urlList")) if isinstance(im, dict) else None) or []
                    if ul:
                        tk_imgs.append({"url": _strip_douyin_watermark_url(str(ul[0])), "media_type": "image"})
                gal = _build_gallery_or_files_result(tk_imgs, desc or title, {"User-Agent": desktop_ua, "Referer": "https://www.tiktok.com/"}, series_type="gallery")
                if gal:
                    return gal

            video = item.get("video") if isinstance(item.get("video"), dict) else {}
            v_cands = []
            for br in (video.get("bitrateInfo") or []):
                if not isinstance(br, dict):
                    continue
                pa = br.get("PlayAddr") or br.get("playAddr") or {}
                urls = pa.get("UrlList") or pa.get("urlList") or []
                for u in urls:
                    cu = _strip_douyin_watermark_url(str(u))
                    if cu.startswith("http") and "watermark=1" not in cu.lower():
                        h = int(pa.get("Height") or pa.get("height") or video.get("height") or 0)
                        w = int(pa.get("Width") or pa.get("width") or video.get("width") or 0)
                        b_rate = int(br.get("Bitrate") or br.get("bitrate") or 0)
                        v_cands.append(((min(w, h) if (w and h) else max(w, h), b_rate), cu, h))
            pa_direct = video.get("playAddr")
            if not v_cands and isinstance(pa_direct, dict):
                for u in (pa_direct.get("UrlList") or pa_direct.get("urlList") or []):
                    cu = _strip_douyin_watermark_url(str(u))
                    if cu.startswith("http") and "watermark=1" not in cu.lower():
                        h = int(pa_direct.get("Height") or pa_direct.get("height") or video.get("height") or 0)
                        w = int(pa_direct.get("Width") or pa_direct.get("width") or video.get("width") or 0)
                        ss = min(w, h) if (w and h) else max(w, h)
                        v_cands.append(((ss, 0), cu, h))
            if not v_cands and isinstance(pa_direct, str) and pa_direct.startswith("http"):
                cu = _strip_douyin_watermark_url(pa_direct)
                h = int(video.get("height") or 0)
                w = int(video.get("width") or 0)
                ss = min(w, h) if (w and h) else max(w, h)
                v_cands.append(((ss, 0), cu, h))
            if v_cands:
                v_cands.sort(key=lambda x: x[0], reverse=True)
                best_u = v_cands[0][1]
                best_h = v_cands[0][2]
                return {
                    "success": True,
                    "title": desc or title,
                    "url": best_u,
                    "alternate_urls": [x[1] for x in v_cands[1:6] if x[1] != best_u],
                    "media_type": "video",
                    "duration": int(video.get("duration") or 0),
                    "resolution": f"{best_h}P" if best_h > 0 else "1080P",
                    "cover": str(video.get("originCover") or video.get("cover") or ""),
                    "headers": {"User-Agent": desktop_ua, "Referer": "https://www.tiktok.com/"},
                    "error": "",
                }

        # Regex 兜底抓取 playAddr（明确跳过 downloadAddr）
        m_pa = re.search(r'"playAddr"\s*:\s*"(https?://[^"]+)"', unesc)
        if m_pa:
            clean_u = _strip_douyin_watermark_url(m_pa.group(1))
            return {
                "success": True,
                "title": title,
                "url": clean_u,
                "media_type": "video",
                "duration": 0,
                "resolution": "1080P",
                "headers": {"User-Agent": desktop_ua, "Referer": "https://www.tiktok.com/"},
                "error": "",
            }

        # yt-dlp 兜底并剔除带水印格式
        try:
            import yt_dlp
            ydl_proxy = _used_p or session.proxies.get("https") or session.proxies.get("http") or ""
            ydl_opts = {"quiet": True, "no_warnings": True, "skip_download": True, "socket_timeout": 8}
            if ydl_proxy:
                ydl_opts["proxy"] = ydl_proxy
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(final_url, download=False)
                picked_u, picked_hdrs, picked_res = _pick_clean_ytdlp_url(info)
                if picked_u:
                    return {
                        "success": True,
                        "title": info.get("title") or title,
                        "url": _strip_douyin_watermark_url(picked_u),
                        "media_type": "video",
                        "duration": int(info.get("duration") or 0),
                        "resolution": picked_res or "1080P",
                        "cover": info.get("thumbnail") or "",
                        "headers": picked_hdrs or {"User-Agent": desktop_ua, "Referer": "https://www.tiktok.com/"},
                        "error": "",
                    }
        except Exception:
            pass

        return {
            "success": False,
            "title": title,
            "url": final_url,
            "target_browser_url": final_url,
            "need_browser": True,
            "error": "TikTok 页面启用了访问验证或脚本渲染，请点击【在浏览器中打开并嗅探】自动捕获无水印原画流",
        }
    except Exception as e:
        return {"success": False, "title": "", "url": "", "error": f"TikTok 解析失败: {e}"}


def _strip_kuaishou_watermark_url(raw_u: str) -> str:
    if not raw_u or not isinstance(raw_u, str):
        return ""
    u = raw_u.strip().replace("\\u0026", "&").replace("\\u002F", "/").replace("\\/", "/")
    if u.startswith("//"):
        u = "https:" + u
    try:
        p = urllib.parse.urlparse(u)
        q_low = (p.query or "").lower()
        if "watermark=1" in q_low or "watermark=true" in q_low:
            pairs = [(k, ("0" if k.lower() == "watermark" else v)) for k, v in urllib.parse.parse_qsl(p.query, keep_blank_values=True)]
            u = urllib.parse.urlunparse((p.scheme, p.netloc, p.path, p.params, urllib.parse.urlencode(pairs, doseq=True), p.fragment))
    except Exception:
        pass
    return u


def _parse_kuaishou(url, session):
    """快手无水印短视频与图集解析（支持网页版 short-video SSR + GraphQL visionVideoDetail + 移动端分享页）"""
    try:
        desk_ua = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
        mob_ua = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1"
        is_web_detail = any(k in (url or "").lower() for k in ("www.kuaishou.com/short-video", "www.kuaishou.com/f/", "/fw/photo/"))
        primary_ua = desk_ua if is_web_detail else mob_ua
        ks_cookie = _merge_cookie_strings(
            getattr(session, "headers", {}).get("Cookie", ""),
            _get_cached_site_cookie("www.kuaishou.com", "kuaishou.com"),
        )
        req_hdrs = {"User-Agent": primary_ua, "Referer": "https://www.kuaishou.com/"}
        if ks_cookie:
            req_hdrs["Cookie"] = ks_cookie
        resp = session.get(url, headers=req_hdrs, allow_redirects=True, timeout=8)
        html = resp.text or ""
        final_u = resp.url or url
        if "srcNoMark" not in html and "photoUrl" not in html and "mainMvUrls" not in html:
            alt_ua = mob_ua if primary_ua == desk_ua else desk_ua
            alt_hdrs = {"User-Agent": alt_ua, "Referer": "https://www.kuaishou.com/"}
            if ks_cookie:
                alt_hdrs["Cookie"] = ks_cookie
            resp_alt = session.get(final_u, headers=alt_hdrs, allow_redirects=True, timeout=8)
            if resp_alt.text and len(resp_alt.text) > len(html):
                html = resp_alt.text
                resp = resp_alt
                final_u = resp_alt.url or final_u

        unesc = _unescape_web_html(html)
        m_cap = re.search(r'"(?:caption|shareDesc|title)"\s*:\s*"([^"\\]{2,120})"', unesc)
        m_title = re.search(r'<title>([^<]+)</title>', html, re.I)
        title = (m_cap.group(1).strip() if m_cap else "") or (m_title.group(1).split("-")[0].strip() if m_title else "") or "快手视频"
        title = re.sub(r'[\r\n\t]+', ' ', title).strip()[:80]

        # 1. 快手无水印字段提取：srcNoMark > photoUrl > h265Url/mainMvUrls > adaptationSet/representation > kwaicdn MP4
        vid_cands = []
        for prio, pat in (
            (6, r'"srcNoMark"\s*:\s*"(https?:[^"]+)"'),
            (5, r'"photoUrl"\s*:\s*"(https?:[^"]+)"'),
            (4, r'"mainMvUrls"\s*:\s*\[\s*\{[^}]*?"url"\s*:\s*"(https?:[^"]+)"'),
            (3, r'"representation"\s*:\s*\[[\s\S]{0,600}?"url"\s*:\s*"(https?:[^"]+)"'),
            (2, r'"url"\s*:\s*"(https?://[^"]*(?:kwaicdn|kwimgs|yximgs)\.com[^"]*\.(?:mp4|m3u8)[^"]*)"'),
            (1, r'"url"\s*:\s*"(https?://[^"]+\.mp4[^"]*)"'),
            (0, r'src="(https?://[^"]+\.mp4[^"]*)"'),
        ):
            for m in re.finditer(pat, unesc):
                cand = _strip_kuaishou_watermark_url(m.group(1))
                low = cand.lower()
                if not cand.startswith("http"):
                    continue
                if any(bad in low for bad in ("avatar", "thumb", "poster", "/watermark/", "watermark=1", "ad_video")):
                    continue
                ctx = unesc[max(0, m.start() - 60):m.start()].lower()
                if "downloadurl" in ctx:
                    continue
                vid_cands.append((prio, cand))

        # 2. 若快手网页版 (www.kuaishou.com/short-video/<photoId>) 为客户端渲染，主动调用 GraphQL visionVideoDetail
        if not vid_cands:
            m_pid = (
                re.search(r'/(?:short-video|photo|fw/photo)/([A-Za-z0-9_-]{6,32})', final_u)
                or re.search(r'/(?:short-video|photo|fw/photo)/([A-Za-z0-9_-]{6,32})', url)
                or re.search(r'"photoId"\s*:\s*"([A-Za-z0-9_-]{6,32})"', unesc)
            )
            if m_pid:
                pid = m_pid.group(1)
                gql_hdrs = {
                    "User-Agent": desk_ua,
                    "Referer": final_u,
                    "Origin": "https://www.kuaishou.com",
                    "Content-Type": "application/json",
                }
                try:
                    from catcatch_app.core.server import get_cached_browser_credentials
                    _kcred = get_cached_browser_credentials("www.kuaishou.com") or get_cached_browser_credentials("kuaishou.com")
                    if _kcred and _kcred.get("cookie"):
                        gql_hdrs["Cookie"] = _kcred["cookie"]
                except Exception:
                    pass
                gql_payload = {
                    "operationName": "visionVideoDetail",
                    "variables": {"photoId": pid, "page": "detail"},
                    "query": (
                        "query visionVideoDetail($photoId: String, $page: String, $webPageArea: String) {"
                        " visionVideoDetail(photoId: $photoId, page: $page, webPageArea: $webPageArea) {"
                        " status type photo { id caption photoUrl h265Url manifest { adaptationSet { representation { url backupUrl } } } } } }"
                    ),
                }
                try:
                    gr = session.post("https://www.kuaishou.com/graphql", json=gql_payload, headers=gql_hdrs, timeout=8)
                    if gr.status_code == 200:
                        gjson = gr.json() or {}
                        p_obj = ((gjson.get("data") or {}).get("visionVideoDetail") or {}).get("photo") or {}
                        if p_obj.get("caption"):
                            title = re.sub(r'[\r\n\t]+', ' ', str(p_obj["caption"])).strip()[:80] or title
                        for k in ("photoUrl", "h265Url"):
                            u_cand = _strip_kuaishou_watermark_url(p_obj.get(k) or "")
                            if u_cand.startswith("http"):
                                vid_cands.append((6 if k == "photoUrl" else 4, u_cand))
                        for aset in ((p_obj.get("manifest") or {}).get("adaptationSet") or []):
                            for rep in (aset.get("representation") or []):
                                for ru in ([rep.get("url")] + list(rep.get("backupUrl") or [])):
                                    rclean = _strip_kuaishou_watermark_url(ru or "")
                                    if rclean.startswith("http"):
                                        vid_cands.append((5, rclean))
                except Exception:
                    pass

        if vid_cands:
            vid_cands.sort(key=lambda x: x[0], reverse=True)
            best_u = vid_cands[0][1]
            return {
                "success": True,
                "title": title,
                "url": best_u,
                "alternate_urls": [u for _p, u in vid_cands[1:6] if u != best_u],
                "media_type": "m3u8" if ".m3u8" in best_u.lower() else "video",
                "duration": 0,
                "resolution": "高清",
                "headers": {"Referer": "https://www.kuaishou.com/", "User-Agent": primary_ua},
                "error": ""
            }

        # 快手图集 (atlas) 提取
        atlas_obj = _extract_json_object(unesc, '"atlas"') or _extract_json_object(html, '"atlas"')
        if isinstance(atlas_obj, dict) and isinstance(atlas_obj.get("list"), list) and atlas_obj["list"]:
            cdns = atlas_obj.get("cdn") or atlas_obj.get("cdnList") or []
            cdn_host = ""
            if isinstance(cdns, list) and cdns:
                first_c = cdns[0]
                cdn_host = first_c.get("cdn") if isinstance(first_c, dict) else str(first_c)
            ks_imgs = []
            for path_item in atlas_obj["list"]:
                p_str = str(path_item).strip()
                if not p_str:
                    continue
                img_u = p_str if p_str.startswith("http") else (f"https://{cdn_host.rstrip('/')}/{p_str.lstrip('/')}" if cdn_host else "")
                if img_u:
                    ks_imgs.append({"url": _strip_kuaishou_watermark_url(img_u), "media_type": "image"})
            ks_res = _build_gallery_or_files_result(ks_imgs, title or "快手图集", {"Referer": "https://www.kuaishou.com/"}, series_type="gallery")
            if ks_res:
                return ks_res

        if any(k in (html or "").lower() for k in ("h5-share/client/assets/", "open-in-browser-line-up")) and not atlas_obj:
            return {
                "success": False,
                "title": title,
                "url": final_u,
                "target_browser_url": final_u,
                "need_browser": True,
                "error": "快手当前链接需网页验证或作品已失效，请点击【在浏览器中打开并嗅探】！",
            }
        return _parse_generic_web(resp.url, session)
    except Exception as e:
        return {"success": False, "title": "", "url": "", "error": f"快手解析失败: {e}"}


def _resolve_xhs_clean_image_url(raw_u: str, session=None, probe_cache: dict = None) -> str:
    """将小红书带水印后缀 (!nd_dft_wlteh_... / !nd_prv_wlteh_...) 尝试安全替换为无水印原画后缀 (!nd_dft_wgth_...)"""
    u = str(raw_u or "").strip().replace("\\u0026", "&").replace("\\u002F", "/").replace("\\/", "/")
    if not u.startswith("http"):
        return ""
    clean_cand = re.sub(r'!nd_(?:dft|prv)_wlteh_', '!nd_dft_wgth_', u)
    if clean_cand != u and session is not None:
        key = clean_cand.split("?")[0]
        if probe_cache is not None and key in probe_cache:
            return clean_cand if probe_cache[key] else u
        ok_probe = False
        try:
            hr = session.head(clean_cand, headers={"Referer": "https://www.xiaohongshu.com/"}, timeout=2.5, allow_redirects=True)
            ok_probe = hr.status_code in (200, 206)
        except Exception:
            ok_probe = False
        if probe_cache is not None:
            probe_cache[key] = ok_probe
        return clean_cand if ok_probe else u
    return clean_cand


def _parse_xiaohongshu(url, session):
    """小红书无水印视频与原画图集解析"""
    try:
        xhs_cookie = _merge_cookie_strings(
            getattr(session, "headers", {}).get("Cookie", ""),
            _get_cached_site_cookie("www.xiaohongshu.com", "xiaohongshu.com"),
        )
        req_hdrs = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
            "Referer": "https://www.xiaohongshu.com/",
        }
        if xhs_cookie:
            req_hdrs["Cookie"] = xhs_cookie
        resp = session.get(url, headers=req_hdrs, allow_redirects=True, timeout=8)
        final_u = resp.url or url
        html = resp.text or ""
        unesc = _unescape_web_html(html)

        is_xhs_blocked = (
            "/404" in final_u
            or "error_code=300031" in final_u
            or "你访问的页面不见了" in html
            or "当前笔记暂时无法浏览" in html
            or "当前笔记暂时无法浏览" in final_u
        )
        if is_xhs_blocked:
            return {
                "success": False,
                "title": "小红书笔记",
                "url": url,
                "target_browser_url": url,
                "need_browser": True,
                "error": "小红书触发访问校验或缺少有效 xsec_token / 登录凭证，请使用【在浏览器中打开并嗅探】或粘贴带完整 xsec_token 的分享链接",
            }

        m_title = re.search(r'<meta[^>]+name=["\']description["\'][^>]+content=["\']([^"\']+)["\']', html, re.I)
        title = m_title.group(1)[:60].strip() if m_title else "小红书视频"

        # 0. 小红书图文/实况动图结构化解析：同时提取无水印原图与 Live Photo 实况视频
        m_xhs_t = re.search(r'<title>([^<]+)</title>', html, re.I)
        xhs_title = title
        if m_xhs_t and (not xhs_title or xhs_title == "小红书视频"):
            xhs_title = m_xhs_t.group(1).replace("- 小红书", "").strip() or "小红书图文"
        probe_cache = {}
        init_state = _extract_json_object(unesc, "window.__INITIAL_STATE__")
        if isinstance(init_state, dict):
            xhs_struct_items = []
            seen_s_urls = set()

            def _walk_xhs_imglist(obj):
                if isinstance(obj, dict):
                    il = obj.get("imageList")
                    if isinstance(il, list) and il:
                        for idx_im, node in enumerate(il, 1):
                            if not isinstance(node, dict):
                                continue
                            raw_im = node.get("urlDefault") or node.get("url") or node.get("urlPre") or ""
                            cl_im = ""
                            if isinstance(raw_im, str) and raw_im.startswith("http"):
                                cl_im = _resolve_xhs_clean_image_url(raw_im, session=session, probe_cache=probe_cache)
                            # 提取实况图 Live Photo：若含动态视频流，合成为单一 live_photo 条目（封面 + 动态视频 -> 原生实况图）
                            live_u = ""
                            if node.get("livePhoto") or node.get("stream"):
                                st_obj = node.get("stream") if isinstance(node.get("stream"), dict) else {}
                                for ck in ("h264", "h265", "av1"):
                                    arr = st_obj.get(ck)
                                    if isinstance(arr, list) and arr and isinstance(arr[0], dict):
                                        mu = arr[0].get("masterUrl") or ((arr[0].get("backupUrls") or [""])[0])
                                        if isinstance(mu, str) and mu.startswith("http"):
                                            live_u = _clean_resource_watermark_url(mu)
                                            break
                            if live_u and live_u not in seen_s_urls:
                                seen_s_urls.add(live_u)
                                if cl_im:
                                    seen_s_urls.add(cl_im)
                                xhs_struct_items.append({
                                    "url": live_u,
                                    "cover_url": cl_im,
                                    "cover": cl_im,
                                    "media_type": "live_photo",
                                    "ext": ".jpg",
                                    "resolution": "动态实况图",
                                    "title": f"{xhs_title}_图{idx_im:02d}_实况图",
                                })
                            elif cl_im and cl_im not in seen_s_urls:
                                seen_s_urls.add(cl_im)
                                xhs_struct_items.append({"url": cl_im, "media_type": "image", "title": f"{xhs_title}_图{idx_im:02d}"})
                        return
                    for v in obj.values():
                        _walk_xhs_imglist(v)
                elif isinstance(obj, list):
                    for v in obj:
                        _walk_xhs_imglist(v)

            _walk_xhs_imglist(init_state)
            has_xhs_video_in_html = bool(
                re.search(r'"originVideoKey"\s*:\s*"[^"]+"', unesc)
                or re.search(r'"masterUrl"\s*:\s*"https?://[^"]+xhscdn\.com/[^"]+\.mp4[^"]*"', unesc, re.I)
            )
            if xhs_struct_items and (any(x["media_type"] in ("live_photo", "video") for x in xhs_struct_items) or not has_xhs_video_in_html):
                s_res = _build_gallery_or_files_result(xhs_struct_items, xhs_title or "小红书图文", {"Referer": "https://www.xiaohongshu.com/"}, series_type="gallery")
                if s_res:
                    return s_res

        # 1. stream.h264 / h265 masterUrl 无水印流或 originVideoKey 原画直链（优先完整签名流）
        m_master = re.search(r'"masterUrl"\s*:\s*"(https?://[^"]+xhscdn\.com/[^"]+\.mp4[^"]*)"', unesc, re.I)
        if m_master:
            v_url = _strip_kuaishou_watermark_url(m_master.group(1))
            return {
                "success": True,
                "title": title,
                "url": v_url,
                "media_type": "video",
                "duration": 0,
                "resolution": "高清",
                "headers": {"Referer": "https://www.xiaohongshu.com/"},
                "error": ""
            }

        m_video = re.search(r'"originVideoKey"\s*:\s*"([^"]+)"', unesc)
        if m_video:
            v_key = m_video.group(1).lstrip("/")
            video_url = f"https://sns-video-bd.xhscdn.com/{v_key}"
            return {
                "success": True,
                "title": title,
                "url": video_url,
                "media_type": "video",
                "duration": 0,
                "resolution": "高清",
                "headers": {"Referer": "https://www.xiaohongshu.com/"},
                "error": ""
            }

        # 2. 小红书图文笔记解析：优先 urlDefault 并按图片主干去重，避免重复抓取带水印缩略图 urlPre
        xhs_title = title
        m_xhs_t = re.search(r'<title>([^<]+)</title>', html, re.I)
        if m_xhs_t and (not xhs_title or xhs_title == "小红书视频"):
            xhs_title = m_xhs_t.group(1).replace("- 小红书", "").strip() or "小红书图文"
        xhs_imgs = []
        seen_stems = set()
        probe_cache = {}
        for pat in (
            r'"urlDefault"\s*:\s*"(https?://[^"]+(?:xhscdn\.com|xiaohongshu\.com)[^"]+)"',
            r'"url"\s*:\s*"(https?://[^"]+(?:xhscdn\.com|xiaohongshu\.com)[^"]+)"',
            r'<meta[^>]+(?:name|property)=["\']og:image["\'][^>]+content=["\'](https?://[^"\']+)["\']',
            r'"urlPre"\s*:\s*"(https?://[^"]+(?:xhscdn\.com|xiaohongshu\.com)[^"]+)"',
        ):
            for m in re.finditer(pat, unesc, re.I):
                u = m.group(1).strip()
                low_u = u.lower()
                if any(bad in low_u for bad in ("avatar", "favicon", "logo", "emoji", "fe-static.xhscdn.com", "/as/v1/", "/as/v2/", "formula-static")):
                    continue
                stem = u.split("!")[0].split("?")[0].rsplit("/", 1)[-1] or u
                if stem in seen_stems:
                    continue
                seen_stems.add(stem)
                clean_img = _resolve_xhs_clean_image_url(u, session=session, probe_cache=probe_cache)
                xhs_imgs.append({"url": clean_img or u, "media_type": "image"})
        xhs_res = _build_gallery_or_files_result(xhs_imgs, xhs_title or "小红书图文", {"Referer": "https://www.xiaohongshu.com/"}, series_type="gallery")
        if xhs_res:
            return xhs_res

        if any(k in (html or "").lower() for k in ("h5-share/client/assets/", "open-in-browser-line-up")) and not atlas_obj:
            return {
                "success": False,
                "title": title,
                "url": final_u,
                "target_browser_url": final_u,
                "need_browser": True,
                "error": "快手当前链接需网页验证或作品已失效，请点击【在浏览器中打开并嗅探】！",
            }
        return _parse_generic_web(resp.url, session)
    except Exception as e:
        return {"success": False, "title": "", "url": "", "error": f"小红书解析异常: {e}"}


def _extract_generic_series(html: str, base_url: str, page_title: str = ""):
    """
    通用网页 HTML 同系列剧集/课程/播客列表智能探测
    在连续剧网站、网课平台、播客专辑页中识别 "第N集/第N讲/P1/01" 或路径同构的选集链接群
    """
    if not html or not base_url:
        return None

    try:
        parsed_base = urllib.parse.urlparse(base_url)
        base_host = parsed_base.netloc.lower()
        base_path = parsed_base.path.rstrip("/")

        # 抓取所有 <a href="...">文本</a> (兼容双引号、单引号及无引号属性值)
        anchor_pattern = re.compile(r'<a\b[^>]*?href=(?:["\']([^"\'#]+)["\']|([^\s>"\'#]+))[^>]*>(.*?)</a>', re.I | re.S)
        ep_label_re = re.compile(
            r'(第\s*\d+\s*[集话期章讲节课部回]|EP?\s*\d+|P\d+|^\d{1,3}$|^(?:集|话|期|课)\s*\d+|番外|先导|预告|全集)',
            re.I
        )

        # 提取当前页面路径前缀模式用于同构匹配（如 /play/12345-1-1.html -> /play/12345-1-）
        path_prefix_re = re.sub(r'\d+(?=(?:\.[a-z]+)?$)', '', base_path)

        candidates = []
        seen_idx_map = {}
        noise_re = re.compile(r'(次觀看|次观看|views|已完結|已完结|全\s*\d+\s*集)', re.I)
        action_prefix_re = re.compile(
            r'^(?:從|从|立即|开始|開始|观看|觀看|正在).*?(?:開始|开始|播放|观看|觀看)$|^(?:上一集|下一集|播放|正在播放)$',
            re.I
        )

        for m in anchor_pattern.finditer(html):
            raw_href = (m.group(1) or m.group(2) or "").strip()
            if not raw_href or raw_href.startswith(("javascript:", "mailto:", "tel:")):
                continue
            raw_text = re.sub(r'<[^>]+>', ' ', m.group(3))
            raw_text = re.sub(r'\s+', ' ', raw_text).strip()
            if not raw_text or len(raw_text) > 50 or noise_re.search(raw_text):
                continue

            abs_url = urllib.parse.urljoin(base_url, raw_href)
            p_abs = urllib.parse.urlparse(abs_url)
            if p_abs.netloc.lower() != base_host:
                continue

            abs_path = p_abs.path.rstrip("/")
            is_ep_text = bool(ep_label_re.search(raw_text))
            is_same_pattern = bool(
                path_prefix_re and len(path_prefix_re) > 3 and
                abs_path.startswith(path_prefix_re) and abs_path != path_prefix_re
            )

            if is_ep_text or is_same_pattern:
                if abs_url in seen_idx_map:
                    old_item = candidates[seen_idx_map[abs_url]]
                    if action_prefix_re.match(old_item["title"]) and not action_prefix_re.match(raw_text):
                        old_item["title"] = raw_text
                    continue
                seen_idx_map[abs_url] = len(candidates)
                candidates.append({
                    "title": raw_text,
                    "page_url": abs_url,
                    "is_ep_text": is_ep_text,
                    "is_same_pattern": is_same_pattern,
                })

        # 优先取同构路径或至少 2 条以上有效选集
        same_pat = [c for c in candidates if c["is_same_pattern"]]
        pool = same_pat if len(same_pat) >= 2 else [c for c in candidates if c["is_ep_text"]]

        if len(pool) < 2:
            return None

        episodes = []
        cur_idx = 0
        # 优先从 "系列 · 剧名" 或剧集共同前缀提取真实剧集名，避免只取到站点品牌名（如“黄果短剧”）
        clean_series_title = ""
        m_ser_name = re.search(r'(?:系列|合集|剧集)\s*[·:：]\s*([^|—\-]+)', page_title)
        if m_ser_name:
            clean_series_title = m_ser_name.group(1).strip()
        if not clean_series_title and pool:
            ep0_base = re.sub(r'\s*[·\-—]\s*第?\s*\d+\s*[集话期章节].*$', '', pool[0]["title"]).strip()
            if ep0_base and len(ep0_base) >= 2 and all(ep0_base in p["title"] for p in pool[:min(3, len(pool))]):
                clean_series_title = ep0_base
        if not clean_series_title:
            clean_series_title = re.sub(r'\s*[-_|—].*$', '', page_title).strip() or "网页同系列合集"

        # 若剧集标题包含明确的 "第N集/话" 编号，按集数升序排列
        def _ep_sort_key(item_tuple):
            i, it = item_tuple
            m_num = re.search(r'第\s*(\d+)\s*[集话期章节]', it["title"])
            return (0, int(m_num.group(1)), i) if m_num else (1, i, i)

        ordered_pool = [it for _, it in sorted(enumerate(pool[:150]), key=_ep_sort_key)]
        for idx, item in enumerate(ordered_pool):
            if item["page_url"] == base_url:
                cur_idx = idx
            episodes.append({
                "index": idx + 1,
                "title": item["title"],
                "page_url": item["page_url"],
                "duration": 0,
                "cover": "",
                "media_type": "video",
            })

        return {
            "has_series": True,
            "series_title": clean_series_title,
            "series_type": "web_series",
            "total": len(episodes),
            "current_index": cur_idx,
            "episodes": episodes,
        }
    except Exception:
        return None


def _decode_embedded_ev_payload(html: str, page_url: str):
    """提取并解码网页中嵌入的 ev:{d:"...", k:N} (Base64 + 字符偏移) 加密媒体配置"""
    m_ev = re.search(r'ev:.*?\{d:\s*["\']([^"\']+)["\']\s*,\s*k:\s*(\d+)\}', html)
    if not m_ev:
        return None
    try:
        import base64
        raw_d = m_ev.group(1)
        shift_k = int(m_ev.group(2))
        decoded_raw = base64.b64decode(raw_d).decode("latin1")
        json_str = "".join(chr(ord(ch) - shift_k) for ch in decoded_raw)
        obj = json.loads(json_str)
        v_url = (obj.get("videoUrl") or obj.get("url") or "").strip()
        if v_url:
            abs_v_url = urllib.parse.urljoin(page_url, v_url)
            parsed = urllib.parse.urlparse(page_url)
            origin = f"{parsed.scheme}://{parsed.netloc}" if parsed.scheme and parsed.netloc else ""
            return {
                "url": abs_v_url,
                "media_type": "m3u8" if ("hls" in abs_v_url.lower() or "m3u8" in abs_v_url.lower()) else "video",
                "headers": {"Referer": page_url, **({"Origin": origin} if origin else {})},
            }
    except Exception:
        pass
    return None


def _unwrap_base64_document_write(html: str) -> str:
    """自动还原整页 Base64 编码 + document.write 混淆的网页 HTML (如泛影视 MacCMS 站)"""
    if not html or "document.write" not in html:
        return html
    m = re.search(r'<script[^>]*>\s*var\s+[a-zA-Z_]\w*\s*=\s*["\']([A-Za-z0-9+/=]{200,})["\']', html)
    if not m:
        return html
    try:
        import base64
        raw = base64.b64decode(m.group(1)).decode("utf-8", errors="replace")
        raw = raw.replace(r"\/", "/").replace(r'\"', '"').replace(r"\\", "\\")
        if raw.startswith('"') and raw.endswith('"'):
            raw = raw[1:-1]
        raw = re.sub(r"\\u([0-9a-fA-F]{4})", lambda x: chr(int(x.group(1), 16)), raw)
        if "<html" in raw.lower() or "player_aaaa" in raw or "<a " in raw.lower():
            return raw
    except Exception:
        pass
    return html


def _extract_player_aaaa(html: str, page_url: str):
    """提取 MacCMS 播放器配置 player_aaaa={...} 中的直链、标题与封面"""
    idx = html.find("player_aaaa")
    if idx == -1:
        return None
    brace_start = html.find("{", idx)
    if brace_start == -1:
        return None
    depth = 0
    in_str = False
    esc = False
    end_idx = -1
    for i in range(brace_start, min(len(html), brace_start + 8000)):
        ch = html[i]
        if esc:
            esc = False
            continue
        if ch == "\\" and in_str:
            esc = True
            continue
        if ch == '"':
            in_str = not in_str
            continue
        if not in_str:
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    end_idx = i + 1
                    break
    if end_idx == -1:
        return None
    try:
        obj = json.loads(html[brace_start:end_idx])
        v_url = (obj.get("url") or "").strip()
        if v_url and not v_url.startswith("http") and obj.get("encrypt") == 1:
            v_url = urllib.parse.unquote(v_url)
        elif v_url and not v_url.startswith("http") and obj.get("encrypt") == 2:
            import base64
            try:
                v_url = urllib.parse.unquote(base64.b64decode(v_url).decode("utf-8", errors="ignore"))
            except Exception:
                pass
        if v_url and v_url.startswith("http"):
            vod_data = obj.get("vod_data") or {}
            parsed = urllib.parse.urlparse(page_url)
            origin = f"{parsed.scheme}://{parsed.netloc}" if parsed.scheme and parsed.netloc else ""
            return {
                "url": v_url,
                "title": (vod_data.get("vod_name") or "").strip(),
                "cover": (vod_data.get("vod_pic") or "").strip(),
                "media_type": "m3u8" if (".m3u8" in v_url.lower() or "m3u8" in v_url.lower()) else "video",
                "headers": {"Referer": page_url, **({"Origin": origin} if origin else {})},
            }
    except Exception:
        pass
    return None


class _CurlResponseFallback:
    """当 requests 遇极端 TLS/Schannel 握手问题时，由 curl.exe 返回的兼容响应对象。"""
    def __init__(self, url: str, text: str, status_code: int = 200):
        self.url = url
        self.text = text
        self.status_code = status_code
        self.headers = {"Content-Type": "text/html; charset=utf-8"}


def _curl_get_text(url: str, headers: dict, proxy: str = "", timeout: int = 12):
    import shutil, subprocess
    curl_bin = shutil.which("curl.exe") or shutil.which("curl")
    if not curl_bin:
        return None
    cmd = [curl_bin, "-sS", "-L", "-m", str(timeout)]
    if proxy:
        cmd.extend(["-x", proxy])
    for k, v in (headers or {}).items():
        if v:
            cmd.extend(["-H", f"{k}: {v}"])
    cmd.append(url)
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    try:
        out = subprocess.check_output(cmd, creationflags=flags, timeout=timeout + 3)
        txt = out.decode("utf-8", errors="replace")
        if txt and len(txt) > 32:
            return _CurlResponseFallback(url, txt, 200)
    except Exception:
        pass
    return None


def _fetch_with_proxy_fallback(session, url: str, timeout: int = 10, headers: dict = None):
    """优先按当前会话拉取；若直连或某代理失败/被限流，自动切换直连/本机活跃代理/curl TLS 兜底"""
    used_proxy = ""
    if session.proxies:
        used_proxy = session.proxies.get("https") or session.proxies.get("http") or ""
    req_kw = {"headers": headers} if headers else {}
    first_err = None
    try:
        resp = session.get(url, timeout=timeout, **req_kw)
        if resp.status_code == 200 or should_bypass_proxy(url):
            return resp, used_proxy
        if resp.status_code not in (403, 429, 502, 503):
            return resp, used_proxy
        first_err = Exception(f"HTTP {resp.status_code}")
    except Exception as err:
        first_err = err
        if should_bypass_proxy(url):
            raise first_err

    candidates = []
    if used_proxy:
        candidates.append("")
    try:
        from .config import detect_local_active_proxies
        for act in detect_local_active_proxies():
            p_url = act.get("url")
            if p_url and p_url != used_proxy:
                candidates.append(p_url)
    except Exception:
        pass
    for p_url in candidates:
        try:
            if p_url:
                resp = session.get(url, proxies={"http": p_url, "https": p_url}, timeout=timeout, **req_kw)
            else:
                resp = session.get(url, proxies={"http": None, "https": None}, timeout=timeout, **req_kw)
            if resp.status_code == 200:
                return resp, p_url
        except Exception:
            continue
    # 最终 curl.exe TLS 容灾 (应对 Schannel/OpenSSL 特定站点 TLS 断流)
    merged_hdrs = dict(session.headers)
    if headers:
        merged_hdrs.update(headers)
    for p_try in ([used_proxy] if used_proxy else []) + [c for c in candidates if c != used_proxy] + [""]:
        c_resp = _curl_get_text(url, merged_hdrs, proxy=p_try, timeout=timeout)
        if c_resp is not None and "_vpass=1" not in (c_resp.text or "")[:300]:
            return c_resp, p_try
    if first_err:
        raise first_err
    return session.get(url, timeout=timeout, **req_kw), used_proxy


_GENERIC_TITLE_RE = re.compile(
    r"^(?:dplayer|ckplayer|artplayer|xgplayer|aliplayer|player|video|iframe|play|mp4|m3u8|media|91porn|chinese\s+homemade\s+video|播放器|视频播放|全屏视频播放器|无标题|untitled|index|default|首页|在线网络视频)$",
    re.I,
)


def _clean_site_title_suffix(text: str) -> str:
    s = html_lib.unescape(text or "")
    s = re.sub(r"<[^>]+>", " ", s)
    s = re.sub(r"[\r\n\t]+", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    s = re.sub(r"^(?:正在播放|当前播放|在线播放|高清观看|免费观看)[:：\s]*", "", s, flags=re.I)
    s = re.sub(r"\s*[-_—|]\s*(?:DPlayer|ckplayer|Artplayer|xgplayer|Aliplayer|网页播放器|H5播放器)\s*$", "", s, flags=re.I)
    s = re.sub(r"\s*[-_—|]\s*(?:Chinese\s+homemade\s+video|91\s*Porn|91视频|国产自拍).*$", "", s, flags=re.I)
    s = re.sub(r"\s*[-_—|]\s*(?:在线播放|在线观看|高清在线|免费在线|完整版在线|高清播放|高清观看|国产精品).*$", "", s, flags=re.I)
    s = re.sub(r"\s+第\s*\d+\s*[集话期章回](?:\s*[-_—|].*)?$", "", s, flags=re.I).strip()
    return s


def _extract_stream_context_titles(html_text: str, stream_url: str) -> list:
    """在多视频页面中，根据流地址或文件名定位所属卡片/区块的专属标题，避免全部落到页面第一个标题。"""
    if not html_text or not stream_url:
        return []
    from urllib.parse import urlparse
    out = []
    try:
        parsed = urlparse(stream_url)
        fname = (parsed.path or "").rstrip("/").split("/")[-1]
        stem = re.sub(r"\.[a-z0-9]{1,6}$", "", fname, flags=re.I)
        tokens = [stream_url]
        if parsed.path and len(parsed.path) > 6:
            tokens.append(parsed.path)
        if len(stem) >= 6 and not re.match(r"^(?:index|playlist|master|video|stream|chunklist)$", stem, re.I):
            tokens.append(stem)

        for tk in tokens:
            idx = html_text.find(tk)
            if idx == -1:
                continue
            win_start = max(0, idx - 600)
            win_end = min(len(html_text), idx + 600)
            win = html_text[win_start:win_end]
            local_pos = idx - win_start
            lbrace = win.rfind("{", 0, local_pos)
            rbrace = win.find("}", local_pos)
            if lbrace != -1 and rbrace != -1 and (rbrace - lbrace) < 900:
                win = win[lbrace:rbrace + 1]
                local_pos -= lbrace
            scored = []
            for pat in (
                r'["\'](?:title|video_title|vod_name|name|caption)["\']\s*:\s*["\']([^"\'\\]{2,120})["\']',
                r'(?:title|aria-label|data-title|alt)=["\']([^"\']{2,120})["\']',
                r'<h[1-5][^>]*>(.*?)</h[1-5]>',
            ):
                for m in re.finditer(pat, win, re.I | re.S):
                    val = _clean_site_title_suffix(m.group(1))
                    if val and len(val) >= 2 and not _GENERIC_TITLE_RE.match(val):
                        scored.append((abs(m.start() - local_pos), val))
            scored.sort(key=lambda x: x[0])
            for _, val in scored:
                if val not in out:
                    out.append(val)
            if out:
                break
    except Exception:
        pass
    return out[:4]


def _collect_html_title_candidates(html_text: str, page_url: str = "", preferred_titles=None, target_stream_url: str = "") -> list:
    """从网页 HTML 多维度抓取并去重排序相关标题（首选最可能是正片标题，保留其余供用户切换）"""
    cands = []
    seen = set()

    def push(raw: str, split_suffix: bool = True):
        if not raw or not isinstance(raw, str):
            return
        s = html_lib.unescape(raw)
        s = re.sub(r"<[^>]+>", " ", s)
        s = re.sub(r"[\r\n\t]+", " ", s)
        s = re.sub(r"\s+", " ", s).strip()
        if not s or len(s) < 2:
            return
        if len(s) > 120:
            s = s[:118].strip()
        if _GENERIC_TITLE_RE.match(s):
            return
        if split_suffix:
            cleaned = _clean_site_title_suffix(s)
            first_seg = re.split(r"\s*(?:\||—|–| - | _ )\s*", cleaned or s)[0].strip()
            if first_seg and 2 <= len(first_seg) < len(s) and not _GENERIC_TITLE_RE.match(first_seg) and first_seg.lower() not in seen:
                seen.add(first_seg.lower())
                cands.append(first_seg)
            if cleaned and len(cleaned) >= 2 and not _GENERIC_TITLE_RE.match(cleaned) and cleaned.lower() not in seen:
                seen.add(cleaned.lower())
                cands.append(cleaned)
        key = s.lower()
        if key not in seen:
            seen.add(key)
            cands.append(s)

    for pt in (preferred_titles or []):
        # 优先保留完整偏好标题，不因为片名中带 "-" 或 "|" 被提前截断
        push(pt, split_suffix=False)
        push(pt, split_suffix=True)

    if target_stream_url and html_text:
        for st_title in _extract_stream_context_titles(html_text, target_stream_url):
            push(st_title, split_suffix=True)

    if html_text:
        # 0. 高优站点视频详情标题容器 (如 91Porn #videodetails h4 / login_register_header / MacCMS 正在播放)
        for pat in (
            r'<div[^>]+id=["\']videodetails["\'][^>]*>.*?<h4[^>]*>(.*?)</h4>',
            r'<h4[^>]+class=["\'][^"\']*login_register_header[^"\']*["\'][^>]*>(.*?)</h4>',
            r'<div[^>]+class=["\'][^"\']*\btitle\b[^"\']*["\'][^>]*>\s*<li[^>]*>\s*(?:正在播放|当前播放)[:：]?\s*(.*?)</li>',
            r'<(?:div|span|p)[^>]+class=["\'][^"\']*(?:video[-_]?title|vod[-_]?name|detail[-_]?title|post[-_]?title|entry[-_]?title)[^"\']*["\'][^>]*>(.*?)</(?:div|span|p)>',
        ):
            for idx, m in enumerate(re.finditer(pat, html_text, re.I | re.S)):
                if idx >= 4:
                    break
                push(m.group(1), split_suffix=True)

        # 1. Meta 标签 (og:title, twitter:title, itemprop=name, name=title)
        for attr_key in ("og:title", "twitter:title", "name", "title"):
            for pat in (
                rf'<meta[^>]+(?:property|name|itemprop)=["\']{re.escape(attr_key)}["\'][^>]+content=["\']([^"\']+)["\']',
                rf'<meta[^>]+content=["\']([^"\']+)["\'][^>]+(?:property|name|itemprop)=["\']{re.escape(attr_key)}["\']',
            ):
                for m in re.finditer(pat, html_text, re.I):
                    push(m.group(1), split_suffix=True)

        # 2. JSON-LD 结构化数据
        for m in re.finditer(r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>', html_text, re.I | re.S):
            raw_json = m.group(1).strip()
            if not raw_json or len(raw_json) > 50000:
                continue
            try:
                obj = json.loads(raw_json)
                items = obj if isinstance(obj, list) else [obj]
                for it in items:
                    if isinstance(it, dict):
                        push(str(it.get("headline") or ""), split_suffix=True)
                        push(str(it.get("name") or ""), split_suffix=True)
            except Exception:
                pass

        # 3. 页面 H1 / H2 / 独立 H4
        for pat in (
            r'<h1\b[^>]*>(.*?)</h1>',
            r'<h2\b[^>]*>(.*?)</h2>',
            r'<h4\b[^>]*>(.*?)</h4>',
        ):
            for idx, m in enumerate(re.finditer(pat, html_text, re.I | re.S)):
                if idx >= 6:
                    break
                push(m.group(1), split_suffix=True)

        # 4. <title> 标签（清洗版优先 + 原始完整版保留备选）
        m_title = re.search(r'<title[^>]*>(.*?)</title>', html_text, re.I | re.S)
        if m_title:
            push(m_title.group(1), split_suffix=True)

        # 5. 短 meta description 首句作为最后参考
        for pat in (
            r'<meta[^>]+name=["\']description["\'][^>]+content=["\']([^"\']+)["\']',
            r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+name=["\']description["\']',
        ):
            m_desc = re.search(pat, html_text, re.I)
            if m_desc:
                first_line = re.split(r"[。！？\n]", m_desc.group(1).strip())[0].strip()
                if 4 <= len(first_line) <= 60:
                    push(first_line, split_suffix=False)
                break

    return cands[:12]


def _unescape_web_html(html: str) -> str:
    """还原常见 JS/JSON 斜杠与 Unicode/URI 转义及 strencode2 显式编码字面量。"""
    from urllib.parse import unquote
    s = html or ""
    if "strencode2(" in s:
        def _dec_strencode(m):
            inner = m.group(1)
            try:
                dec = unquote(inner)
                if "<source" in dec or "<video" in dec or "http" in dec:
                    return dec
            except Exception:
                pass
            return inner
        s = re.sub(r'strencode2\(\s*["\']([^"\']{20,4000})["\']', _dec_strencode, s)
    s = s.replace("\\/", "/").replace("\\u002F", "/").replace("\\u002f", "/").replace("\\u0026", "&")
    return html_lib.unescape(s)


def _extract_91porn_info(html_text: str, unescaped_html: str, page_url: str, title_candidates: list, used_proxy: str):
    """针对 91Porn 全站深度适配：中文标题清洗、时长提取、strencode2/player_one 直链提取与广告流过滤。"""
    low_u = (page_url or "").lower()
    if "91porn" not in low_u and "videodetails" not in (html_text or "").lower():
        return None

    m_vid = re.search(r'(?:VID=|vbV\s*=\s*|/mp43/|/mp4hd/|/m3u8/)(\d{5,10})', html_text or "")
    vid = m_vid.group(1) if m_vid else ""

    dur_sec = 0
    m_vd = re.search(r'videoDuration\s*=\s*([\d.]+)', html_text or "")
    if m_vd:
        try:
            dur_sec = int(float(m_vd.group(1)))
        except Exception:
            pass
    if dur_sec <= 0:
        m_hms = re.search(r'<span[^>]+class=["\']video-info-span["\'][^>]*>\s*(\d+):(\d{2})(?::(\d{2}))?\s*</span>', html_text or "")
        if m_hms:
            if m_hms.group(3) is not None:
                dur_sec = int(m_hms.group(1)) * 3600 + int(m_hms.group(2)) * 60 + int(m_hms.group(3))
            else:
                dur_sec = int(m_hms.group(1)) * 60 + int(m_hms.group(2))

    # 过滤掉 91Porn 广告图片/横幅链接，仅抓取真实 mp4/m3u8 视频流
    ad_host_re = re.compile(r'(?:jads\.co|juicyads|91selfie|xo4ivo|1rrl4h|l5ass3|rotator|ad_img)', re.I)
    stream_candidates = []
    for pat in (
        r'<(?:video|source)[^>]+(?:src|data-src)=["\'](https?://[^"\']+)["\']',
        r'["\'](https?://[^"\'<>\s]+\.(?:mp4|m3u8)(?:\?[^"\'<>\s]*)?)["\']',
    ):
        for m in re.finditer(pat, unescaped_html or "", re.I):
            su = html_lib.unescape(m.group(1).strip())
            if not su.startswith("http") or ad_host_re.search(su):
                continue
            if su not in stream_candidates:
                stream_candidates.append(su)

    def _score_91_stream(su: str) -> int:
        from .config import score_stream_with_site_preferences
        sc = score_stream_with_site_preferences(page_url, su, title_candidates[0] if title_candidates else "")
        low = su.lower()
        if vid and (f"/{vid}.mp4" in low or f"/{vid}/" in low):
            sc += 80
        if "/mp4hd/" in low or "/mp43/" in low or "labtcb" in low or "killcovid" in low:
            sc += 50
        if ".m3u8" in low or ".mp4" in low:
            sc += 20
        return sc

    if stream_candidates:
        stream_candidates.sort(key=_score_91_stream, reverse=True)
        best = stream_candidates[0]
        return {
            "success": True,
            "title": title_candidates[0] if title_candidates else "91Porn 视频",
            "title_candidates": title_candidates,
            "url": best,
            "alternate_urls": stream_candidates[1:6],
            "media_type": "m3u8" if ".m3u8" in best.lower() else "video",
            "duration": dur_sec,
            "resolution": "高清",
            "headers": {"Referer": page_url},
            "series": None,
            "used_proxy": used_proxy,
            "error": "",
        }

    # 若未找到视频流且页面提示需要登录 (最新10天内视频)
    if "最新视频仅限登录用户观看" in (html_text or "") or ("login.php" in (html_text or "") and "signup.php" in (html_text or "")):
        return {
            "success": False,
            "title": title_candidates[0] if title_candidates else "91Porn 视频",
            "title_candidates": title_candidates,
            "url": "",
            "duration": dur_sec,
            "used_proxy": used_proxy,
            "error": "该 91Porn 视频为近期新片（仅限登录用户观看），请在内置浏览器/扩展登录后抓取，或在网站偏好中记录直链地址",
        }
    return None


def _parse_generic_web(url, session):
    """通用网页 HTML5 音视频、图片/图集、文档/压缩包直链与同系列选集探测"""
    try:
        resp, used_proxy = _fetch_with_proxy_fallback(session, url, timeout=10)
        final_page_url = resp.url or url
        raw_preview_txt = resp.text or ""
        if resp.status_code == 429 or ("_vpass=1" in raw_preview_txt and len(raw_preview_txt) < 12000):
            return {
                "success": False,
                "title": "",
                "title_candidates": [],
                "url": "",
                "used_proxy": used_proxy,
                "error": "目标站点触发浏览器访问校验 (HTTP 429/_vpass)，请在软件内置浏览器或浏览器扩展中打开该播放页后一键推送抓取",
            }
        ct_header = resp.headers.get("Content-Type", "")
        cd_header = resp.headers.get("Content-Disposition", "")
        non_html_hit = _classify_direct_resource(final_page_url, content_type=ct_header, content_disposition=cd_header)
        if non_html_hit:
            m_type, ext, res_lbl, base_name = non_html_hit
            return {
                "success": True,
                "title": base_name,
                "title_candidates": [base_name],
                "url": final_page_url,
                "media_type": m_type,
                "format": ext.lstrip("."),
                "duration": 0,
                "resolution": res_lbl,
                "cover": final_page_url if m_type == "image" else "",
                "headers": {"Referer": url},
                "series": None,
                "used_proxy": used_proxy,
                "error": "",
            }

        html = _unwrap_base64_document_write(resp.text)
        unescaped_html = _unescape_web_html(html)

        # 读取本站点已记录的页面位置偏好规则（排除偏好 & 优先抓取偏好）
        from .config import extract_by_locator_from_html, score_stream_with_site_preferences, is_excluded_by_site_preferences
        loc_titles = []
        loc_streams = []
        for pref_item in (config.get_site_preferences(final_page_url) or []):
            if (pref_item.get("pref_mode") or "prefer") == "exclude":
                continue
            t_loc = (pref_item.get("title_locator") or "").strip()
            v_loc = (pref_item.get("video_locator") or "").strip()
            v_prefix = (pref_item.get("video_path_prefix") or "").strip()
            eff_vloc = v_loc or (f"path:{v_prefix}" if v_prefix else "")
            if t_loc or eff_vloc:
                lt, ls = extract_by_locator_from_html(html, t_loc, eff_vloc)
                if not lt and not ls and unescaped_html != html:
                    lt, ls = extract_by_locator_from_html(unescaped_html, t_loc, eff_vloc)
                for _t in lt:
                    if _t and _t not in loc_titles:
                        loc_titles.append(_t)
                for _s in ls:
                    if _s and not is_excluded_by_site_preferences(final_page_url, _s) and _s not in loc_streams:
                        loc_streams.append(_s)

        p4_info = _extract_player_aaaa(html, final_page_url)
        preferred = list(loc_titles)
        if p4_info and p4_info.get("title") and p4_info["title"] not in preferred:
            preferred.append(p4_info["title"])

        def _build_titles(stream_u=""):
            cands = _collect_html_title_candidates(html, final_page_url, preferred_titles=preferred, target_stream_url=stream_u)
            return cands, (cands[0] if cands else "在线网络视频")

        title_candidates, title = _build_titles("")
        series_info = _extract_generic_series(html, final_page_url, title)

        # -1. 91Porn 专项适配 (优先提取中文正片标题、时长与真实 mp4/m3u8 流，屏蔽广告)
        porn91_res = _extract_91porn_info(html, unescaped_html, final_page_url, title_candidates, used_proxy)
        if porn91_res is not None:
            if porn91_res.get("success") or porn91_res.get("error"):
                return porn91_res

        # 0. 若偏好位置规则直接定位到了本页对应视频地址，优先采用并置顶同位置标题
        if loc_streams:
            loc_streams.sort(key=lambda u: score_stream_with_site_preferences(final_page_url, u, title), reverse=True)
            best_loc_u = loc_streams[0]
            tc, t0 = _build_titles(best_loc_u)
            return {
                "success": True,
                "title": t0,
                "title_candidates": tc,
                "url": best_loc_u,
                "alternate_urls": loc_streams[1:6],
                "media_type": "m3u8" if ".m3u8" in best_loc_u.lower() else "video",
                "duration": 0,
                "resolution": "偏好位置优先",
                "headers": {"Referer": final_page_url},
                "series": series_info,
                "used_proxy": used_proxy,
                "error": "",
            }

        # 0. 提取嵌入的 MacCMS player_aaaa={...}
        if p4_info and p4_info.get("url"):
            tc, t0 = _build_titles(p4_info["url"])
            final_t = loc_titles[0] if loc_titles else (p4_info.get("title") or t0)
            if final_t and series_info:
                series_info["series_title"] = final_t
            return {
                "success": True,
                "title": final_t,
                "title_candidates": tc,
                "url": p4_info["url"],
                "media_type": p4_info["media_type"],
                "duration": 0,
                "resolution": "高清",
                "cover": p4_info.get("cover", ""),
                "headers": p4_info["headers"],
                "series": series_info,
                "used_proxy": used_proxy,
                "error": ""
            }

        # 1. 提取嵌入的 ev:{d,k} 加密媒体地址 (TanStack/SPA 视频站点)
        ev_info = _decode_embedded_ev_payload(html, final_page_url)
        if ev_info and ev_info.get("url"):
            tc, t0 = _build_titles(ev_info["url"])
            dur_val = 0
            m_dur = re.search(r'"duration"\s*:\s*"PT(\d+)S"|duration\s*:\s*([\d\.]+)', html)
            if m_dur:
                try:
                    dur_val = int(float(m_dur.group(1) or m_dur.group(2)))
                except Exception:
                    pass
            return {
                "success": True,
                "title": t0,
                "title_candidates": tc,
                "url": ev_info["url"],
                "media_type": ev_info["media_type"],
                "duration": dur_val,
                "resolution": "高清",
                "headers": ev_info["headers"],
                "series": series_info,
                "used_proxy": used_proxy,
                "error": ""
            }

        _noise_stream_re = re.compile(
            r'(?:jads\.co|juicyads|91selfie|exoclick|exosrv|doubleclick|googleads|popads|preroll|midroll|postroll|/ads?/|bvc_preview|storyboard|/thumb(?:nail)?s?/[-_.a-z0-9]*\.(?:mp4|webm|m3u8)|preview[-_]?(?:video|clip)|\.gif\.mp4)',
            re.I,
        )

        # 2. 检索全页所有 M3U8 清单地址（过滤排除偏好与广告/预览流，并按偏好位置/特征打分置顶）
        m3u8_cands = []
        for mm in re.finditer(r'["\'](https?://[^"\'<>\s]+\.m3u8(?:\?[^"\'<>\s]*)?)["\']', unescaped_html, re.I):
            u_cand = mm.group(1)
            if not _noise_stream_re.search(u_cand) and not is_excluded_by_site_preferences(final_page_url, u_cand, title) and u_cand not in m3u8_cands:
                m3u8_cands.append(u_cand)
        if m3u8_cands:
            m3u8_cands.sort(key=lambda u: score_stream_with_site_preferences(final_page_url, u, title), reverse=True)
            su = m3u8_cands[0]
            tc, t0 = _build_titles(su)
            return {
                "success": True,
                "title": t0,
                "title_candidates": tc,
                "url": su,
                "alternate_urls": m3u8_cands[1:6],
                "media_type": "m3u8",
                "duration": 0,
                "resolution": "自适应",
                "headers": {"Referer": final_page_url},
                "series": series_info,
                "used_proxy": used_proxy,
                "error": ""
            }

        # 3. 检索 HTML5 <video>/<source>、og:video 及脚本直链 (.mp4/.webm/.mkv)，优先 DOM 主播放器标签，过滤预览/广告噪声
        vid_cands = []
        vid_tag_priority = {}
        for prio, pat in (
            (3, r'property=["\']og:video(?::url|:secure_url)?["\'][^>]+content=["\'](https?://[^"\']+)["\']'),
            (2, r'<(?:video|source)[^>]+(?:src|data-src)=["\'](https?://[^"\']+)["\']'),
            (0, r'["\'](https?://[^"\'<>\s]+\.(?:mp4|webm|mkv|flv)(?:\?[^"\'<>\s]*)?)["\']'),
        ):
            for mv in re.finditer(pat, unescaped_html, re.I):
                u_cand = mv.group(1)
                if prio == 3:
                    cand_path = u_cand.split("?")[0].split("#")[0].lower()
                    if cand_path.endswith((".html", ".htm", ".php", ".swf")) or any(k in u_cand.lower() for k in ("player.bilibili.com", "/embed/", "player.html")):
                        continue
                if not _noise_stream_re.search(u_cand) and not is_excluded_by_site_preferences(final_page_url, u_cand, title):
                    if u_cand not in vid_cands:
                        vid_cands.append(u_cand)
                    vid_tag_priority[u_cand] = max(vid_tag_priority.get(u_cand, 0), prio)

        if vid_cands:
            vid_cands.sort(
                key=lambda u: (score_stream_with_site_preferences(final_page_url, u, title), vid_tag_priority.get(u, 0)),
                reverse=True,
            )
            su = vid_cands[0]
            tc, t0 = _build_titles(su)
            return {
                "success": True,
                "title": t0,
                "title_candidates": tc,
                "url": su,
                "alternate_urls": vid_cands[1:6],
                "media_type": "m3u8" if ".m3u8" in su.lower() else "video",
                "duration": 0,
                "resolution": "高清",
                "headers": {"Referer": final_page_url},
                "series": series_info,
                "used_proxy": used_proxy,
                "error": ""
            }

        m_audio = re.search(r'<audio[^>]+src=["\'](https?://[^"\']+\.(?:mp3|m4a|aac|wav|flac|ogg|opus|wma)[^"\']*)["\']', html, re.I)
        if not m_audio:
            m_audio = re.search(r'<audio\b[^>]*>.*?<source[^>]+src=["\'](https?://[^"\']+\.(?:mp3|m4a|aac|wav|flac|ogg|opus|wma)[^"\']*)["\']', html, re.I | re.S)
        if m_audio:
            return {
                "success": True,
                "title": title,
                "title_candidates": title_candidates,
                "url": _clean_resource_watermark_url(m_audio.group(1)),
                "media_type": "audio",
                "duration": 0,
                "resolution": "高音质",
                "headers": {"Referer": final_page_url},
                "series": series_info,
                "used_proxy": used_proxy,
                "error": ""
            }

        # StreamitVideoPlyr 异步流接口 (例如 huangguo123.com 等站点: streamApi + videoUid)
        m_sapi = re.search(r'var\s+streamApi\s*=\s*["\']([^"\']+)["\']', html)
        m_vuid = re.search(r'var\s+videoUid\s*=\s*["\']([^"\']+)["\']', html)
        if m_sapi and m_vuid:
            from urllib.parse import urljoin, quote
            ep_uid_m = re.search(r'var\s+currentEpisodeUid\s*=\s*["\']([^"\']*)["\']', html)
            api_base = urljoin(final_page_url, m_sapi.group(1))
            sep = "&" if "?" in api_base else "?"
            api_url = f"{api_base}{sep}video_uid={quote(m_vuid.group(1))}"
            if ep_uid_m and ep_uid_m.group(1):
                api_url += f"&episode_uid={quote(ep_uid_m.group(1))}"
            try:
                api_resp, _ = _fetch_with_proxy_fallback(session, api_url, timeout=12)
                if api_resp.status_code == 200:
                    j = api_resp.json()
                    plist = j.get("playlist") or []
                    if plist and isinstance(plist, list) and plist[0].get("url"):
                        s_url = str(plist[0]["url"]).strip()
                        u_type = str(plist[0].get("urlType") or "").lower()
                        m_type = "m3u8" if (u_type == "m3u8" or ".m3u8" in s_url.lower() or "/api/hls/" in s_url.lower()) else "video"
                        return {
                            "success": True,
                            "title": title,
                            "title_candidates": title_candidates,
                            "url": s_url,
                            "media_type": m_type,
                            "duration": 0,
                            "resolution": "高清",
                            "headers": {"Referer": final_page_url},
                            "series": series_info,
                            "used_proxy": used_proxy,
                            "error": "",
                        }
            except Exception:
                pass

        # 4. 提取网页中的高清图片/动图(GIF/WebP/APNG)/图集与文档/压缩包/字体/音频等全格式资源
        res_items = []
        seen_res = set()
        skip_img_re = re.compile(r'(?:favicon|logo|icon|avatar|emoji|spacer|blank\.gif|1x1|/assets/static/|badge|sprite)', re.I)
        wm_img_re = re.compile(r'(?:tplv-dy-water|watermark=1|is_watermark=1|_wlteh_|/watermark/)', re.I)

        def _push_web_res(raw_u: str, hint_type: str = "", item_title: str = "", allow_svg: bool = False):
            ru = html_lib.unescape((raw_u or "").strip())
            if not ru or ru.startswith(("data:", "javascript:", "blob:", "#")):
                return
            abs_u = urllib.parse.urljoin(final_page_url, ru)
            abs_u = _clean_resource_watermark_url(abs_u)
            if not abs_u.startswith(("http://", "https://")) or abs_u in seen_res:
                return
            low_u = abs_u.lower()
            if hint_type == "image" and (skip_img_re.search(low_u) or (not allow_svg and low_u.split("?")[0].endswith(".svg"))):
                return
            if hint_type == "image" and wm_img_re.search(low_u):
                return
            seen_res.add(abs_u)
            classified = _classify_direct_resource(abs_u)
            m_t = classified[0] if classified else (hint_type or "image")
            ext_t = classified[1] if classified else (".jpg" if m_t == "image" else ".bin")
            res_lbl = classified[2] if classified else None
            res_items.append({"url": abs_u, "media_type": m_t, "ext": ext_t, "title": item_title, "resolution": res_lbl})

        for pat in (
            r'<meta[^>]+(?:property|name)=["\'](?:og:image(?::url|:secure_url)?|twitter:image)["\'][^>]+content=["\']([^"\']+)["\']',
            r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+(?:property|name)=["\'](?:og:image(?::url|:secure_url)?|twitter:image)["\']',
        ):
            for m in re.finditer(pat, html, re.I):
                _push_web_res(m.group(1), "image")

        # 显式可下载链接（含文档、压缩包、字体、音频、动图、SVG、3D模型等）
        for m in re.finditer(r'<a\b[^>]+href=["\']([^"\'#]+)["\'][^>]*>(.*?)</a>', html, re.I | re.S):
            href_u = m.group(1).strip()
            abs_href = urllib.parse.urljoin(final_page_url, href_u)
            cls = _classify_direct_resource(abs_href)
            if cls and cls[0] in ("file", "audio", "video", "image"):
                anchor_txt = _clean_site_title_suffix(m.group(2))[:60]
                _push_web_res(abs_href, cls[0], anchor_txt, allow_svg=True)

        # <picture><source srcset="..."> 与 <img srcset="...">（优先最高分辨率 / 动图 WebP/GIF/AVIF）
        for m in re.finditer(r'<(?:source|img)\b[^>]*?\bsrcset=["\']([^"\']+)["\']', unescaped_html, re.I):
            best_ss = _pick_best_srcset_url(m.group(1))
            if best_ss:
                _push_web_res(best_ss, "image")
            if len(res_items) >= 100:
                break

        # 动图/原图懒加载属性与普通 <img>
        for m in re.finditer(r'<img\b[^>]*?(?:data-gif|data-webp|data-zoom-image|data-full|data-original|data-src|data-lazy-src|src)=["\']([^"\']+)["\']', unescaped_html, re.I):
            _push_web_res(m.group(1), "image")
            if len(res_items) >= 100:
                break

        # <embed src> / <object data> / CSS background-image: url(...)
        for m in re.finditer(r'<(?:embed|source)\b[^>]+src=["\']([^"\']+)["\']', html, re.I):
            abs_e = urllib.parse.urljoin(final_page_url, m.group(1).strip())
            cls_e = _classify_direct_resource(abs_e)
            if cls_e:
                _push_web_res(abs_e, cls_e[0], allow_svg=True)
        for m in re.finditer(r'<object\b[^>]+data=["\']([^"\']+)["\']', html, re.I):
            abs_o = urllib.parse.urljoin(final_page_url, m.group(1).strip())
            cls_o = _classify_direct_resource(abs_o)
            if cls_o:
                _push_web_res(abs_o, cls_o[0], allow_svg=True)
        for m in re.finditer(r'background(?:-image)?\s*:\s*[^;}]*url\(\s*["\']?([^"\')]+)["\']?\s*\)', html, re.I):
            abs_bg = urllib.parse.urljoin(final_page_url, m.group(1).strip())
            cls_bg = _classify_direct_resource(abs_bg)
            if cls_bg and cls_bg[0] == "image":
                _push_web_res(abs_bg, "image")
            if len(res_items) >= 120:
                break

        if res_items:
            web_res = _build_gallery_or_files_result(
                res_items,
                title,
                {"Referer": final_page_url},
                series_type="gallery" if all(r["media_type"] == "image" for r in res_items) else "resource_list",
                used_proxy=used_proxy,
                title_candidates=title_candidates,
            )
            if web_res:
                if series_info and not web_res.get("series"):
                    web_res["series"] = series_info
                return web_res

        return {
            "success": False,
            "title": title,
            "title_candidates": title_candidates,
            "url": "",
            "series": series_info,
            "used_proxy": used_proxy,
            "error": "未能在该网页中直接嗅探到公开媒体或文件直链，请在浏览器中打开并使用配套扩展嗅探！"
        }

    except Exception as e:
        return {"success": False, "title": "", "url": "", "error": f"网页请求失败: {e}"}


def parse_series_collection(url: str, proxy: str = "", extra_headers: dict = None) -> dict:
    """
    独立探测输入链接关联的同系列 / 合集列表
    返回: {"success": bool, "series": dict or None, "single_result": dict, "error": str}
    """
    res = parse_video_url(url, proxy=proxy, extra_headers=extra_headers)
    series = res.get("series")
    if series and series.get("has_series") and series.get("episodes"):
        return {
            "success": True,
            "series": series,
            "single_result": res,
            "error": ""
        }
    return {
        "success": False,
        "series": None,
        "single_result": res,
        "error": res.get("error") or "未检测到该资源所属的合集或系列列表"
    }


def resolve_episode_media(ep: dict, proxy: str = "", extra_headers: dict = None) -> dict:
    """
    解析合集中的单集条目真实可下载直链
    支持直链、B站 bvid+cid 精确提取、番剧 ep_id、音频 sid 及通用网页二级解析
    """
    direct_url = (ep.get("url") or "").strip()
    direct_cls = _classify_direct_resource(direct_url) if direct_url else None
    if direct_url and (direct_cls or ep.get("media_type") in ("image", "live_photo", "file", "audio", "video", "dual_dash", "m3u8")):
        direct_url = _clean_resource_watermark_url(direct_url)
        clean_aud = _clean_resource_watermark_url(ep.get("audio_url") or "") if ep.get("audio_url") else ""
        clean_cov = _clean_resource_watermark_url(ep.get("cover_url") or ep.get("cover") or "") if (ep.get("cover_url") or ep.get("cover")) else ""
        m_t = ep.get("media_type") or (direct_cls[0] if direct_cls else "video")
        ext = (ep.get("format") or (direct_cls[1].lstrip(".") if direct_cls else ("jpg" if m_t in ("image", "live_photo") else ("m4a" if m_t == "audio" else "mp4"))))
        return {
            "success": True,
            "title": ep.get("title") or "episode",
            "url": direct_url,
            "audio_url": clean_aud,
            "cover": clean_cov,
            "cover_url": clean_cov,
            "media_type": m_t,
            "format": ext,
            "duration": ep.get("duration") or 0,
            "headers": extra_headers or {},
        }

    page_url = (ep.get("page_url") or "").strip()
    session = _build_session(page_url or "https://www.bilibili.com", proxy=proxy, extra_headers=extra_headers)

    # B站精确 bvid + cid 或番剧 ep_id + cid 极速直解析（无需重复请求 view 接口）
    if (ep.get("bvid") or (ep.get("is_pgc") and ep.get("ep_id"))) and ep.get("cid"):
        headers_bili = _prepare_bili_headers(session)
        stream_info = _fetch_bili_playurl(
            session,
            ep.get("bvid", ""),
            int(ep["cid"]),
            headers_bili,
            is_pgc=bool(ep.get("is_pgc")),
            ep_id=int(ep.get("ep_id") or 0)
        )
        if stream_info.get("success"):
            out_hdrs = {"Referer": "https://www.bilibili.com/", "User-Agent": headers_bili["User-Agent"]}
            if headers_bili.get("Cookie"):
                out_hdrs["Cookie"] = headers_bili["Cookie"]
            return {
                "success": True,
                "title": ep.get("title") or ep.get("bvid") or f"ep{ep.get('ep_id')}",
                "url": stream_info["url"],
                "audio_url": stream_info.get("audio_url", ""),
                "url_list": stream_info.get("video_url_list", []),
                "audio_url_list": stream_info.get("audio_url_list", []),
                "media_type": stream_info.get("media_type", "bili_dash"),
                "duration": ep.get("duration") or 0,
                "resolution": stream_info.get("resolution", "1080P"),
                "headers": out_hdrs,
            }

    # B站音频专辑单曲 sid 精确提取
    if ep.get("audio_sid"):
        headers_bili = _prepare_bili_headers(session)
        a_url = _fetch_bili_audio_stream(session, ep["audio_sid"], headers_bili)
        if a_url:
            return {
                "success": True,
                "title": ep.get("title") or f"au{ep['audio_sid']}",
                "url": a_url,
                "audio_url": "",
                "media_type": "audio",
                "duration": ep.get("duration") or 0,
                "resolution": "高品质音频",
                "headers": headers_bili,
            }

    if page_url:
        return parse_video_url(page_url, proxy=proxy, extra_headers=extra_headers)

    return {"success": False, "error": "缺少有效的单集链接信息"}


def submit_series_downloads(
    episodes: list,
    series_title: str = "合集系列",
    save_dir: str = "",
    create_subdir: bool = True,
    add_index_prefix: bool = True,
    proxy: str = "",
    extra_headers: dict = None,
    live_photo_profile: str = "",
    on_progress=None,
    on_done=None
):
    """
    后台异步批量解析合集内选定剧集并依次推入 task_manager 下载队列
    带温和请求节流，防止短时间高并发触发站点 412 风控拦截
    """
    from .task_manager import task_manager

    base_dir = (save_dir or "").strip() or config.get("save_dir")
    safe_series = re.sub(r'[\\/*?:"<>|]', '_', (series_title or "合集系列")).strip()[:80] or "合集系列"
    target_dir = os.path.join(base_dir, safe_series) if create_subdir else base_dir
    os.makedirs(target_dir, exist_ok=True)

    total = len(episodes)

    def _worker():
        success_count = 0
        failed_list = []

        series_base = re.sub(r'[\\/*?:"<>|]', '_', (series_title or "").strip()).strip()[:50]
        for idx, ep in enumerate(episodes):
            raw_title = (ep.get("title") or f"第{idx + 1}集").strip()
            ep_idx = int(ep.get("index") or (idx + 1))
            clean_ep = re.sub(r'[\\/*?:"<>|]', '_', raw_title).strip()
            has_num_prefix = bool(re.match(rf"^(?:0?{ep_idx}(?:[\s._\-]|$)|第\s*0?{ep_idx}\s*[集话期章节讲回])", clean_ep))
            if series_base and series_base.lower() not in clean_ep.lower():
                ep_part = f"{ep_idx:02d}_{clean_ep}" if (add_index_prefix and not has_num_prefix) else clean_ep
                final_title = f"{series_base} - {ep_part}"
            else:
                prefix = f"{ep_idx:02d}_" if (add_index_prefix and not has_num_prefix) else ""
                final_title = f"{prefix}{clean_ep}"

            if on_progress:
                try:
                    on_progress(idx + 1, total, final_title)
                except Exception:
                    pass

            try:
                res = resolve_episode_media(ep, proxy=proxy, extra_headers=extra_headers)
                if res.get("success") and res.get("url"):
                    hdrs = dict(extra_headers or {})
                    hdrs.update(res.get("headers") or {})
                    if ep.get("page_url") and "Referer" not in hdrs:
                        hdrs["Referer"] = ep["page_url"]

                    res_mt = res.get("media_type") or ep.get("media_type") or "video"
                    res_fmt = (
                        res.get("format")
                        or ep.get("format")
                        or _infer_url_extension(res["url"], default_ext=(".jpg" if res_mt == "image" else (".m4a" if res_mt == "audio" else ".mp4"))).lstrip(".")
                    )
                    task_info = {
                        "url": res["url"],
                        "audio_url": res.get("audio_url", ""),
                        "cover_url": res.get("cover_url") or res.get("cover") or ep.get("cover_url") or ep.get("cover") or "",
                        "live_photo_profile": live_photo_profile or "",
                        "title": final_title,
                        "save_name": final_title,
                        "save_dir": target_dir,
                        "media_type": res_mt,
                        "resolution": res.get("resolution") or ep.get("resolution") or "",
                        "duration": res.get("duration") or ep.get("duration") or 0,
                        "format": res_fmt,
                        "headers": hdrs,
                        "pageUrl": ep.get("page_url", ""),
                        "referer": ep.get("page_url", ""),
                        "thread_count": config.get("max_threads_per_task", 16),
                        "proxy": res.get("used_proxy") or proxy or config.get_effective_proxy(),
                    }
                    task_manager.add_task(task_info, auto_start=True)
                    success_count += 1
                else:
                    failed_list.append(f"{final_title}: {res.get('error') or '未能直接提取直链'}")
            except Exception as ex:
                failed_list.append(f"{final_title}: {ex}")

            if idx < total - 1:
                time.sleep(0.25)

        if on_done:
            try:
                on_done(success_count, failed_list, target_dir)
            except Exception:
                pass

    t = threading.Thread(target=_worker, daemon=True)
    t.start()
    return target_dir
