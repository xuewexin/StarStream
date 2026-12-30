# -*- coding: utf-8 -*-
"""
StarStream Danmaku Engine
=========================
Crawls existing danmaku (Bilibili Protobuf seg.so & XML, AcFun JSON, DPlayer JSON,
standard XML/ASS) and converts / merges them with video files via FFmpeg.

Inspired by open-source danmaku standards (bilibili-API-collect, danmaku2ass,
DanmakuFactory, biliass) using zero extra third-party dependencies.
"""

from __future__ import annotations

import gzip
import html
import json
import math
import os
import re
import shutil
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zlib
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional, Tuple


@dataclass
class DanmakuItem:
    time_sec: float
    mode: int = 1          # 1/2/3=R2L scroll, 4=bottom, 5=top, 6=L2R scroll
    font_size: int = 25
    color: int = 0xFFFFFF  # RGB 24-bit
    timestamp: int = 0
    text: str = ""
    dmid: str = ""


_DEFAULT_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


def _http_get(url: str, headers: Optional[Dict[str, str]] = None, timeout: int = 15) -> bytes:
    hdrs = {
        "User-Agent": _DEFAULT_UA,
        "Accept": "*/*",
        "Accept-Encoding": "gzip, deflate",
    }
    if "bilibili.com" in url or "b23.tv" in url:
        hdrs.setdefault("Referer", "https://www.bilibili.com/")
    elif "acfun.cn" in url:
        hdrs.setdefault("Referer", "https://www.acfun.cn/")
    if headers:
        hdrs.update(headers)
    req = urllib.request.Request(url, headers=hdrs, method="GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read()
        enc = (resp.headers.get("Content-Encoding") or "").lower()
        if enc == "gzip":
            raw = gzip.decompress(raw)
        elif enc == "deflate":
            try:
                raw = zlib.decompress(raw, -zlib.MAX_WBITS)
            except Exception:
                raw = zlib.decompress(raw)
        return raw


def _http_post_form(
    url: str, data: Dict[str, str], headers: Optional[Dict[str, str]] = None, timeout: int = 15
) -> bytes:
    hdrs = {
        "User-Agent": _DEFAULT_UA,
        "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
        "Accept": "application/json, text/plain, */*",
    }
    if headers:
        hdrs.update(headers)
    encoded = urllib.parse.urlencode(data).encode("utf-8")
    req = urllib.request.Request(url, data=encoded, headers=hdrs, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read()
        enc = (resp.headers.get("Content-Encoding") or "").lower()
        if enc == "gzip":
            raw = gzip.decompress(raw)
        elif enc == "deflate":
            try:
                raw = zlib.decompress(raw, -zlib.MAX_WBITS)
            except Exception:
                raw = zlib.decompress(raw)
        return raw


# ── Pure-Python Protobuf Wire Decoder for Bilibili seg.so ─────────────────────

def _read_varint(buf: bytes, pos: int) -> Tuple[int, int]:
    result = 0
    shift = 0
    n = len(buf)
    while pos < n:
        b = buf[pos]
        pos += 1
        result |= (b & 0x7F) << shift
        if not (b & 0x80):
            return result, pos
        shift += 7
        if shift > 70:
            break
    raise ValueError("Invalid protobuf varint")


def _skip_field(buf: bytes, pos: int, wire_type: int) -> int:
    if wire_type == 0:
        _, pos = _read_varint(buf, pos)
        return pos
    if wire_type == 1:
        return pos + 8
    if wire_type == 2:
        ln, pos = _read_varint(buf, pos)
        return pos + ln
    if wire_type == 5:
        return pos + 4
    raise ValueError(f"Unsupported protobuf wire_type: {wire_type}")


def _decode_danmaku_elem(elem_bytes: bytes) -> Optional[DanmakuItem]:
    pos = 0
    n = len(elem_bytes)
    dmid = ""
    progress_ms = 0
    mode = 1
    fontsize = 25
    color = 0xFFFFFF
    content = ""
    ctime = 0
    while pos < n:
        tag, pos = _read_varint(elem_bytes, pos)
        field_num = tag >> 3
        wire_type = tag & 0x07
        if field_num == 1 and wire_type == 0:
            val, pos = _read_varint(elem_bytes, pos)
            if not dmid:
                dmid = str(val)
        elif field_num == 2 and wire_type == 0:
            progress_ms, pos = _read_varint(elem_bytes, pos)
        elif field_num == 3 and wire_type == 0:
            mode, pos = _read_varint(elem_bytes, pos)
        elif field_num == 4 and wire_type == 0:
            fontsize, pos = _read_varint(elem_bytes, pos)
        elif field_num == 5 and wire_type == 0:
            color, pos = _read_varint(elem_bytes, pos)
        elif field_num == 7 and wire_type == 2:
            ln, pos = _read_varint(elem_bytes, pos)
            content = elem_bytes[pos : pos + ln].decode("utf-8", errors="replace")
            pos += ln
        elif field_num == 8 and wire_type == 0:
            ctime, pos = _read_varint(elem_bytes, pos)
        elif field_num == 12 and wire_type == 2:
            ln, pos = _read_varint(elem_bytes, pos)
            dmid = elem_bytes[pos : pos + ln].decode("utf-8", errors="replace")
            pos += ln
        else:
            pos = _skip_field(elem_bytes, pos, wire_type)

    text = content.strip()
    if not text:
        return None
    return DanmakuItem(
        time_sec=max(0.0, progress_ms / 1000.0),
        mode=int(mode) if mode in (1, 2, 3, 4, 5, 6) else 1,
        font_size=int(fontsize) if fontsize > 0 else 25,
        color=int(color) & 0xFFFFFF,
        timestamp=int(ctime),
        text=text,
        dmid=dmid,
    )


def parse_bilibili_seg_protobuf(payload: bytes) -> List[DanmakuItem]:
    """Decode Bilibili DmSegMobileReply protobuf binary response."""
    items: List[DanmakuItem] = []
    pos = 0
    n = len(payload)
    while pos < n:
        tag, pos = _read_varint(payload, pos)
        field_num = tag >> 3
        wire_type = tag & 0x07
        if field_num == 1 and wire_type == 2:
            ln, pos = _read_varint(payload, pos)
            elem_bytes = payload[pos : pos + ln]
            pos += ln
            item = _decode_danmaku_elem(elem_bytes)
            if item is not None:
                items.append(item)
        else:
            pos = _skip_field(payload, pos, wire_type)
    return items


# ── XML & JSON Parsers ────────────────────────────────────────────────────────

def parse_danmaku_xml(xml_content: str) -> List[DanmakuItem]:
    """Parse standard Bilibili / DPlayer / Niconico <d p="...">text</d> XML."""
    text_clean = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", xml_content or "")
    items: List[DanmakuItem] = []
    try:
        root = ET.fromstring(text_clean.encode("utf-8"))
        for elem in root.iter("d"):
            p_attr = elem.attrib.get("p", "")
            raw_txt = "".join(elem.itertext()).strip()
            if not raw_txt or not p_attr:
                continue
            parts = p_attr.split(",")
            try:
                t_sec = max(0.0, float(parts[0]))
                mode = int(float(parts[1])) if len(parts) > 1 else 1
                fsize = int(float(parts[2])) if len(parts) > 2 else 25
                color = int(float(parts[3])) & 0xFFFFFF if len(parts) > 3 else 0xFFFFFF
                ts = int(float(parts[4])) if len(parts) > 4 else 0
                dmid = parts[7] if len(parts) > 7 else ""
                items.append(
                    DanmakuItem(
                        time_sec=t_sec,
                        mode=mode if mode in (1, 2, 3, 4, 5, 6) else 1,
                        font_size=fsize if fsize > 0 else 25,
                        color=color,
                        timestamp=ts,
                        text=html.unescape(raw_txt),
                        dmid=str(dmid),
                    )
                )
            except Exception:
                continue
    except Exception:
        # Regex fallback if XML contains malformed tags
        pattern = re.compile(r'<d\s+[^>]*p=["\']([^"\']+)["\'][^>]*>(.*?)</d>', re.S | re.I)
        for p_attr, raw_txt in pattern.findall(text_clean):
            txt = html.unescape(re.sub(r"<[^>]+>", "", raw_txt)).strip()
            if not txt:
                continue
            parts = p_attr.split(",")
            try:
                items.append(
                    DanmakuItem(
                        time_sec=max(0.0, float(parts[0])),
                        mode=int(float(parts[1])) if len(parts) > 1 else 1,
                        font_size=int(float(parts[2])) if len(parts) > 2 else 25,
                        color=int(float(parts[3])) & 0xFFFFFF if len(parts) > 3 else 0xFFFFFF,
                        timestamp=int(float(parts[4])) if len(parts) > 4 else 0,
                        text=txt,
                        dmid=parts[7] if len(parts) > 7 else "",
                    )
                )
            except Exception:
                continue
    items.sort(key=lambda x: x.time_sec)
    return items


def parse_danmaku_json(json_text: str) -> List[DanmakuItem]:
    """Parse DPlayer JSON (`{"data": [[t, mode, color, user, text], ...]}`) or dict lists."""
    items: List[DanmakuItem] = []
    obj = json.loads(json_text)
    rows = obj.get("data", obj) if isinstance(obj, dict) else obj
    if not isinstance(rows, list):
        return items
    for row in rows:
        try:
            if isinstance(row, list) and len(row) >= 5:
                t_sec = max(0.0, float(row[0]))
                m_raw = int(row[1]) if str(row[1]).isdigit() else 1
                # DPlayer mode: 0=scroll, 1=top, 2=bottom
                mode = {0: 1, 1: 5, 2: 4}.get(m_raw, 1)
                c_raw = row[2]
                if isinstance(c_raw, str) and c_raw.startswith("#"):
                    color = int(c_raw[1:], 16) & 0xFFFFFF
                else:
                    color = int(c_raw) & 0xFFFFFF
                txt = str(row[4]).strip()
                if txt:
                    items.append(DanmakuItem(time_sec=t_sec, mode=mode, color=color, text=txt))
            elif isinstance(row, dict):
                txt = str(row.get("body") or row.get("content") or row.get("text") or "").strip()
                if not txt:
                    continue
                pos_ms = row.get("position")
                if pos_ms is not None:
                    t_sec = max(0.0, float(pos_ms) / 1000.0)
                else:
                    t_sec = max(0.0, float(row.get("time") or row.get("progress") or 0))
                mode = int(row.get("mode", 1))
                color = int(row.get("color", 0xFFFFFF)) & 0xFFFFFF
                items.append(
                    DanmakuItem(
                        time_sec=t_sec,
                        mode=mode if mode in (1, 2, 3, 4, 5, 6) else 1,
                        color=color,
                        text=txt,
                        dmid=str(row.get("danmakuId") or row.get("id") or ""),
                    )
                )
        except Exception:
            continue
    items.sort(key=lambda x: x.time_sec)
    return items


# ── Platform Crawlers ─────────────────────────────────────────────────────────

def _resolve_bilibili_meta(url_or_id: str, headers: Optional[Dict[str, str]] = None) -> Dict:
    """Resolve Bilibili CID, duration, and title from URL, BV/av/ep/ss, or cid."""
    raw = (url_or_id or "").strip()
    meta: Dict = {"cid": 0, "duration": 0, "title": "", "bvid": ""}

    # Direct comment xml URL
    m_cid_xml = re.search(r"(?:comment\.bilibili\.com/|oid=)(\d+)", raw)
    if m_cid_xml:
        meta["cid"] = int(m_cid_xml.group(1))
        return meta

    # Resolve b23.tv short link
    if "b23.tv/" in raw:
        try:
            req = urllib.request.Request(raw, headers={"User-Agent": _DEFAULT_UA})
            with urllib.request.urlopen(req, timeout=10) as r:
                raw = r.geturl()
        except Exception:
            pass

    parsed = urllib.parse.urlparse(raw) if "://" in raw else None
    qs = urllib.parse.parse_qs(parsed.query) if parsed else {}
    p_idx = 1
    if "p" in qs:
        try:
            p_idx = max(1, int(qs["p"][0]))
        except Exception:
            p_idx = 1
    if "cid" in qs:
        try:
            meta["cid"] = int(qs["cid"][0])
        except Exception:
            pass

    m_bv = re.search(r"(BV[0-9A-Za-z]{10})", raw)
    m_av = re.search(r"\bav(\d+)\b", raw, re.I)
    m_ep = re.search(r"/ep(\d+)", raw)
    m_ss = re.search(r"/ss(\d+)", raw)

    if (m_ep or m_ss) and not meta["cid"]:
        param = f"ep_id={m_ep.group(1)}" if m_ep else f"season_id={m_ss.group(1)}"
        try:
            data = json.loads(
                _http_get(f"https://api.bilibili.com/pgc/view/web/season?{param}", headers=headers).decode("utf-8")
            )
            eps = (data.get("result") or {}).get("episodes") or []
            target_ep = eps[0] if eps else None
            if m_ep and eps:
                for ep in eps:
                    if str(ep.get("id")) == m_ep.group(1):
                        target_ep = ep
                        break
            if target_ep:
                meta["cid"] = int(target_ep.get("cid") or 0)
                meta["duration"] = int((target_ep.get("duration") or 0) / 1000)
                meta["title"] = target_ep.get("share_copy") or target_ep.get("long_title") or target_ep.get("title") or ""
                meta["bvid"] = target_ep.get("bvid") or ""
        except Exception:
            pass

    if (m_bv or m_av) and not meta["cid"]:
        query = f"bvid={m_bv.group(1)}" if m_bv else f"aid={m_av.group(1)}"
        try:
            data = json.loads(
                _http_get(f"https://api.bilibili.com/x/web-interface/view?{query}", headers=headers).decode("utf-8")
            )
            d = data.get("data") or {}
            meta["title"] = d.get("title") or ""
            meta["bvid"] = d.get("bvid") or (m_bv.group(1) if m_bv else "")
            meta["duration"] = int(d.get("duration") or 0)
            pages = d.get("pages") or []
            if pages:
                page = pages[min(p_idx - 1, len(pages) - 1)]
                meta["cid"] = int(page.get("cid") or d.get("cid") or 0)
                meta["duration"] = int(page.get("duration") or meta["duration"])
            else:
                meta["cid"] = int(d.get("cid") or 0)
        except Exception:
            pass

        # Pure numeric input fallback (treat as cid)
    if not meta["cid"] and re.fullmatch(r"\d{6,14}", raw):
        meta["cid"] = int(raw)

    # Pagelist fallback if view API blocked/empty and BV known
    if not meta["cid"] and m_bv:
        try:
            pl_data = json.loads(
                _http_get(f"https://api.bilibili.com/x/web-interface/pagelist?bvid={m_bv.group(1)}", headers=headers).decode("utf-8")
            )
            pl = pl_data.get("data") or []
            if pl:
                page = pl[min(p_idx - 1, len(pl) - 1)]
                meta["cid"] = int(page.get("cid") or 0)
                if not meta["duration"]:
                    meta["duration"] = int(page.get("duration") or 0)
                if not meta["title"]:
                    meta["title"] = page.get("part") or m_bv.group(1)
        except Exception:
            pass

    return meta


def _inject_bili_pool_cookie(headers: Optional[Dict[str, str]]) -> Dict[str, str]:
    hdrs = dict(headers or {})
    if any(k.lower() == "cookie" and v for k, v in hdrs.items()):
        return hdrs
    try:
        from catcatch_app.core.server import get_cached_browser_credentials
        for dom in ("www.bilibili.com", "bilibili.com", "api.bilibili.com"):
            cred = get_cached_browser_credentials(dom)
            if cred and cred.get("cookie"):
                hdrs["Cookie"] = cred["cookie"]
                if cred.get("userAgent") and "User-Agent" not in hdrs:
                    hdrs["User-Agent"] = cred["userAgent"]
                break
    except Exception:
        pass
    return hdrs


def crawl_bilibili_danmaku(
    url_or_id: str,
    cid: int = 0,
    headers: Optional[Dict[str, str]] = None,
    max_segments: int = 30,
) -> Tuple[List[DanmakuItem], Dict]:
    """Crawl Bilibili danmaku via Protobuf seg.so (primary) and XML (fallback)."""
    headers = _inject_bili_pool_cookie(headers)
    meta = _resolve_bilibili_meta(url_or_id, headers=headers)
    if cid > 0:
        meta["cid"] = cid
    target_cid = int(meta.get("cid") or 0)
    if target_cid <= 0:
        raise ValueError("未能解析出 B 站视频 CID，请检查视频链接（支持 BV/av/ep/ss/cid）")

    duration = int(meta.get("duration") or 0)
    expected_segs = max(1, min(max_segments, math.ceil(duration / 360.0))) if duration > 0 else max_segments

    items: List[DanmakuItem] = []
    seen = set()

    # 1. Try Protobuf seg.so segments (gives full historical/high-density danmaku)
    seg_failed = False
    for seg_idx in range(1, expected_segs + 1):
        seg_url = f"https://api.bilibili.com/x/v2/dm/web/seg.so?type=1&oid={target_cid}&segment_index={seg_idx}"
        try:
            raw = _http_get(seg_url, headers=headers, timeout=12)
            if not raw or len(raw) < 4:
                break
            chunk = parse_bilibili_seg_protobuf(raw)
            if not chunk and duration <= 0:
                break
            for dm in chunk:
                key = dm.dmid or f"{dm.time_sec:.2f}:{dm.text}"
                if key not in seen:
                    seen.add(key)
                    items.append(dm)
        except urllib.error.HTTPError as e:
            if e.code in (400, 404) and seg_idx > 1:
                break
            seg_failed = True
            break
        except Exception:
            if seg_idx == 1:
                seg_failed = True
            break

    # 2. Fallback / supplement via comment.bilibili.com/{cid}.xml
    if not items or seg_failed:
        for xml_url in (
            f"https://comment.bilibili.com/{target_cid}.xml",
            f"https://api.bilibili.com/x/v1/dm/list.so?oid={target_cid}",
        ):
            try:
                raw = _http_get(xml_url, headers=headers, timeout=15)
                try:
                    xml_str = raw.decode("utf-8")
                except UnicodeDecodeError:
                    xml_str = raw.decode("gbk", errors="replace")
                xml_items = parse_danmaku_xml(xml_str)
                for dm in xml_items:
                    key = dm.dmid or f"{dm.time_sec:.2f}:{dm.text}"
                    if key not in seen:
                        seen.add(key)
                        items.append(dm)
                if xml_items:
                    break
            except Exception:
                continue

    items.sort(key=lambda x: x.time_sec)
    meta["count"] = len(items)
    return items, meta


def crawl_acfun_danmaku(url_or_id: str, headers: Optional[Dict[str, str]] = None) -> Tuple[List[DanmakuItem], Dict]:
    """Crawl AcFun video danmaku via page info + new-danmaku/list."""
    url = url_or_id.strip()
    if re.fullmatch(r"(ac)?\d+", url, re.I):
        num = re.sub(r"\D", "", url)
        url = f"https://www.acfun.cn/v/ac{num}"

    html_text = _http_get(url, headers=headers).decode("utf-8", errors="replace")
    m_vid = re.search(r'"danmakuId"\s*:\s*(\d+)', html_text) or re.search(r'"videoId"\s*:\s*(\d+)', html_text)
    m_title = re.search(r'"title"\s*:\s*"([^"]+)"', html_text)
    title = m_title.group(1) if m_title else "AcFun Video"
    if not m_vid:
        raise ValueError("未能从 AcFun 页面解析出 danmakuId")
    vid = m_vid.group(1)

    items: List[DanmakuItem] = []
    try:
        raw = _http_post_form(
            "https://www.acfun.cn/rest/pc-direct/new-danmaku/list",
            {"resourceId": vid, "resourceType": "9", "enableAdvanced": "true", "count": "5000"},
            headers={"Referer": url, **(headers or {})},
        ).decode("utf-8", errors="replace")
        data = json.loads(raw)
        rows = data.get("danmakus") or []
        for row in rows:
            txt = str(row.get("body") or "").strip()
            if not txt:
                continue
            mode = int(row.get("mode", 1))
            items.append(
                DanmakuItem(
                    time_sec=max(0.0, float(row.get("position", 0)) / 1000.0),
                    mode=mode if mode in (1, 2, 3, 4, 5, 6) else 1,
                    font_size=int(row.get("size", 25) or 25),
                    color=int(row.get("color", 0xFFFFFF)) & 0xFFFFFF,
                    text=txt,
                    dmid=str(row.get("danmakuId") or ""),
                )
            )
    except Exception:
        pass

    items.sort(key=lambda x: x.time_sec)
    return items, {"cid": vid, "title": title, "count": len(items)}


def crawl_danmaku_auto(
    source: str,
    cid: int = 0,
    headers: Optional[Dict[str, str]] = None,
) -> Tuple[List[DanmakuItem], Dict]:
    """
    Auto-detect danmaku source:
    - Local file (.xml / .json / .ass)
    - Bilibili URL / BV / av / ep / ss / comment.bilibili.com
    - AcFun URL / acXXX
    - Direct XML / JSON URL
    - Webpage containing embedded danmaku XML/JSON/cid
    """
    src = (source or "").strip()
    if not src and cid <= 0:
        raise ValueError("请提供视频网址、BV号、CID 或本地弹幕文件路径")

    # Local file
    if src and os.path.isfile(src):
        ext = os.path.splitext(src)[1].lower()
        with open(src, "r", encoding="utf-8", errors="replace") as f:
            content = f.read()
        if ext == ".json":
            items = parse_danmaku_json(content)
        elif ext == ".ass":
            items = parse_danmaku_ass(content)
        else:
            items = parse_danmaku_xml(content)
        return items, {"source": src, "title": os.path.splitext(os.path.basename(src))[0], "count": len(items)}

    lower = src.lower()
    if (
        cid > 0
        or "bilibili.com" in lower
        or "b23.tv" in lower
        or re.search(r"\bBV[0-9A-Za-z]{10}\b", src)
        or re.fullmatch(r"av\d+", src, re.I)
    ):
        return crawl_bilibili_danmaku(src, cid=cid, headers=headers)

    if "acfun.cn" in lower or re.fullmatch(r"ac\d+", src, re.I):
        return crawl_acfun_danmaku(src, headers=headers)

    # Generic URL: try XML/JSON or scan page HTML
    if src.startswith("http://") or src.startswith("https://"):
        raw = _http_get(src, headers=headers, timeout=15)
        text = raw.decode("utf-8", errors="replace")
        stripped = text.lstrip()
        if stripped.startswith("{") or stripped.startswith("["):
            items = parse_danmaku_json(text)
            return items, {"source": src, "title": "JSON Danmaku", "count": len(items)}
        if "<d " in text and "p=" in text:
            items = parse_danmaku_xml(text)
            return items, {"source": src, "title": "XML Danmaku", "count": len(items)}

        # Page HTML heuristics (embedded bilibili cid or danmaku XML/JSON url)
        m_xml_url = re.search(r'https?://[^\s"\'<>]+?(?:danmaku|comment)[^\s"\'<>]*?\.(?:xml|json)[^\s"\'<>]*', text, re.I)
        if m_xml_url:
            return crawl_danmaku_auto(m_xml_url.group(0), headers=headers)
        m_bili_cid = re.search(r'"cid"\s*:\s*(\d{7,13})', text)
        if m_bili_cid and ("bili" in lower or "cid" in lower):
            return crawl_bilibili_danmaku("", cid=int(m_bili_cid.group(1)), headers=headers)

        raise ValueError("该链接未识别到支持的弹幕接口（当前原生支持 B站、AcFun、DPlayer JSON 及标准 XML/ASS）")

    raise ValueError("无法识别的弹幕来源格式")


# ── Exporters (XML & Collision-Free ASS) ──────────────────────────────────────

def save_danmaku_xml(items: List[DanmakuItem], out_xml: str) -> str:
    """Save danmaku items to standard Bilibili-compatible XML format."""
    os.makedirs(os.path.dirname(os.path.abspath(out_xml)), exist_ok=True)
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        "<i>",
        "  <chatserver>chat.bilibili.com</chatserver>",
        "  <chatid>0</chatid>",
        "  <mission>0</mission>",
        "  <maxlimit>8000</maxlimit>",
        "  <state>0</state>",
    ]
    for dm in sorted(items, key=lambda x: x.time_sec):
        ts = dm.timestamp or int(time.time())
        p_str = f"{dm.time_sec:.3f},{dm.mode},{dm.font_size},{dm.color},{ts},0,0,{dm.dmid or 0}"
        esc_txt = html.escape(dm.text.replace("\r", " ").replace("\n", " "))
        lines.append(f'  <d p="{p_str}">{esc_txt}</d>')
    lines.append("</i>")
    with open(out_xml, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    return out_xml


def _format_ass_time(sec: float) -> str:
    sec = max(0.0, sec)
    cs = int(round(sec * 100))
    h = cs // 360000
    cs %= 360000
    m = cs // 6000
    cs %= 6000
    s = cs // 100
    cs %= 100
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def _ass_color(rgb: int) -> str:
    r = (rgb >> 16) & 0xFF
    g = (rgb >> 8) & 0xFF
    b = rgb & 0xFF
    return f"&H00{b:02X}{g:02X}{r:02X}"


def _estimate_text_width(text: str, font_px: int) -> float:
    w = 0.0
    for ch in text:
        w += font_px * (1.0 if ord(ch) > 127 else 0.56)
    return max(float(font_px), w)


def convert_danmaku_to_ass(
    items: List[DanmakuItem],
    out_ass: str,
    width: int = 1920,
    height: int = 1080,
    font_name: str = "Microsoft YaHei",
    font_size: int = 44,
    alpha: float = 0.85,
    duration_scroll: float = 8.0,
    duration_fixed: float = 4.5,
    max_lines: int = 14,
    density_limit: int = 0,
) -> str:
    """
    Convert DanmakuItem list into collision-free ASS subtitles with
    scrolling R2L / top / bottom track allocation.
    """
    os.makedirs(os.path.dirname(os.path.abspath(out_ass)), exist_ok=True)
    alpha = min(1.0, max(0.1, float(alpha)))
    ass_alpha = f"{int(round((1.0 - alpha) * 255)):02X}"
    line_height = max(24, int(round(font_size * 1.18)))
    track_count = max(4, min(max_lines, (height - 40) // line_height))

    # Track state arrays store earliest time that a track can accept another item safely
    scroll_tracks: List[Tuple[float, float]] = [(0.0, 0.0) for _ in range(track_count)]
    top_tracks: List[float] = [0.0 for _ in range(track_count)]
    bottom_tracks: List[float] = [0.0 for _ in range(track_count)]

    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
Aspect Ratio: {width}:{height}
Collisions: Normal
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: R2L,{font_name},{font_size},&H{ass_alpha}FFFFFF,&H00FFFFFF,&H{ass_alpha}000000,&H{ass_alpha}000000,1,0,0,0,100,100,0,0,1,2.0,1.0,7,0,0,0,1
Style: TOP,{font_name},{font_size},&H{ass_alpha}FFFFFF,&H00FFFFFF,&H{ass_alpha}000000,&H{ass_alpha}000000,1,0,0,0,100,100,0,0,1,2.0,1.0,8,0,0,0,1
Style: BTM,{font_name},{font_size},&H{ass_alpha}FFFFFF,&H00FFFFFF,&H{ass_alpha}000000,&H{ass_alpha}000000,1,0,0,0,100,100,0,0,1,2.0,1.0,2,0,0,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""

    events: List[str] = []
    sorted_items = sorted(items, key=lambda x: x.time_sec)
    active_window: List[float] = []

    for dm in sorted_items:
        t0 = max(0.0, dm.time_sec)
        if density_limit > 0:
            active_window = [t for t in active_window if t > t0]
            if len(active_window) >= density_limit:
                continue

        clean_txt = (
            dm.text.replace("\\", "\\\\")
            .replace("{", r"\{")
            .replace("}", r"\}")
            .replace("\r\n", r"\N")
            .replace("\n", r"\N")
        )
        scale = max(0.65, min(1.5, (dm.font_size or 25) / 25.0))
        eff_font = max(18, int(round(font_size * scale)))
        txt_w = _estimate_text_width(dm.text, eff_font)
        color_tag = f"\\c{_ass_color(dm.color)}" if (dm.color & 0xFFFFFF) != 0xFFFFFF else ""
        size_tag = f"\\fs{eff_font}" if eff_font != font_size else ""

        if dm.mode == 5:  # Top fixed
            dur = duration_fixed
            chosen = -1
            for idx in range(track_count):
                if top_tracks[idx] <= t0:
                    chosen = idx
                    break
            if chosen < 0:
                chosen = min(range(track_count), key=lambda i: top_tracks[i])
            top_tracks[chosen] = t0 + dur
            y = 18 + chosen * line_height
            tag = f"{{\\an8\\pos({width // 2},{y}){color_tag}{size_tag}}}"
            events.append(f"Dialogue: 1,{_format_ass_time(t0)},{_format_ass_time(t0 + dur)},TOP,,0,0,0,,{tag}{clean_txt}")
        elif dm.mode == 4:  # Bottom fixed
            dur = duration_fixed
            chosen = -1
            for idx in range(track_count):
                if bottom_tracks[idx] <= t0:
                    chosen = idx
                    break
            if chosen < 0:
                chosen = min(range(track_count), key=lambda i: bottom_tracks[i])
            bottom_tracks[chosen] = t0 + dur
            y = height - 24 - chosen * line_height
            tag = f"{{\\an2\\pos({width // 2},{y}){color_tag}{size_tag}}}"
            events.append(f"Dialogue: 1,{_format_ass_time(t0)},{_format_ass_time(t0 + dur)},BTM,,0,0,0,,{tag}{clean_txt}")
        else:  # Scrolling (R2L / L2R)
            dur = duration_scroll
            total_dist = width + txt_w
            speed = total_dist / max(1.0, dur)
            chosen = -1
            for idx in range(track_count):
                prev_leave_right, prev_end = scroll_tracks[idx]
                # Allow entering when previous text cleared the right edge AND faster new text won't catch it before exit
                if prev_leave_right <= t0:
                    time_to_left_edge = width / speed
                    if t0 + time_to_left_edge >= prev_end - 0.15:
                        chosen = idx
                        break
            if chosen < 0:
                chosen = min(range(track_count), key=lambda i: scroll_tracks[i][0])
            leave_right = t0 + (txt_w + 36.0) / speed
            scroll_tracks[chosen] = (leave_right, t0 + dur)
            y = 14 + chosen * line_height
            if dm.mode == 6:
                x1, x2 = int(-txt_w), int(width + 20)
            else:
                x1, x2 = int(width + 10), int(-txt_w - 20)
            tag = f"{{\\an7\\move({x1},{y},{x2},{y}){color_tag}{size_tag}}}"
            events.append(f"Dialogue: 0,{_format_ass_time(t0)},{_format_ass_time(t0 + dur)},R2L,,0,0,0,,{tag}{clean_txt}")

        if density_limit > 0:
            active_window.append(t0 + dur)

    with open(out_ass, "w", encoding="utf-8-sig") as f:
        f.write(header + "\n".join(events) + "\n")
    return out_ass


def _parse_ass_time_sec(ts: str) -> float:
    m = re.match(r"(\d+):(\d+):(\d+)(?:\.(\d+))?", (ts or "").strip())
    if not m:
        return 0.0
    h, mi, s = int(m.group(1)), int(m.group(2)), int(m.group(3))
    frac = m.group(4) or "0"
    cs = int(frac[:2].ljust(2, "0"))
    return h * 3600 + mi * 60 + s + cs / 100.0


def parse_danmaku_ass(ass_content: str) -> List[DanmakuItem]:
    """Parse ASS subtitle Events back into DanmakuItem list (for SRT export & Python renderer)."""
    items: List[DanmakuItem] = []
    for raw_line in (ass_content or "").splitlines():
        line = raw_line.strip()
        if not line.startswith("Dialogue:"):
            continue
        parts = line.split(",", 9)
        if len(parts) < 10:
            continue
        t_sec = _parse_ass_time_sec(parts[1])
        style_name = parts[3].strip().upper()
        body = parts[9]
        mode = 1
        if "TOP" in style_name or r"\an8" in body:
            mode = 5
        elif "BTM" in style_name or r"\an2" in body:
            mode = 4
        color = 0xFFFFFF
        m_col = re.search(r"\\c&H(?:[0-9A-Fa-f]{2})?([0-9A-Fa-f]{2})([0-9A-Fa-f]{2})([0-9A-Fa-f]{2})", body)
        if m_col:
            bb, gg, rr = int(m_col.group(1), 16), int(m_col.group(2), 16), int(m_col.group(3), 16)
            color = (rr << 16) | (gg << 8) | bb
        txt = re.sub(r"\{[^}]*\}", "", body).replace(r"\N", " ").replace(r"\n", " ")
        txt = txt.replace(r"\{", "{").replace(r"\}", "}").replace("\\\\", "\\").strip()
        if txt:
            items.append(DanmakuItem(time_sec=t_sec, mode=mode, color=color, text=txt))
    items.sort(key=lambda x: x.time_sec)
    return items


def save_danmaku_srt(items: List[DanmakuItem], out_srt: str, duration_sec: float = 4.0) -> str:
    """Export clean SRT subtitle file so MP4 `-c:s mov_text` soft-muxing works on any FFmpeg build."""
    os.makedirs(os.path.dirname(os.path.abspath(out_srt)), exist_ok=True)

    def _fmt_srt(sec: float) -> str:
        ms_tot = max(0, int(round(sec * 1000)))
        h = ms_tot // 3600000
        ms_tot %= 3600000
        m = ms_tot // 60000
        ms_tot %= 60000
        s = ms_tot // 1000
        ms = ms_tot % 1000
        return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"

    blocks: List[str] = []
    for idx, dm in enumerate(sorted(items, key=lambda x: x.time_sec), 1):
        t0 = max(0.0, dm.time_sec)
        t1 = t0 + duration_sec
        blocks.append(f"{idx}\n{_fmt_srt(t0)} --> {_fmt_srt(t1)}\n{dm.text.strip()}\n")
    with open(out_srt, "w", encoding="utf-8") as f:
        f.write("\n".join(blocks))
    return out_srt


_FFMPEG_FILTER_CACHE: Dict[Tuple[str, str], bool] = {}


def _ffmpeg_has_filter(ffmpeg_bin: str, filter_name: str) -> bool:
    key = (os.path.abspath(ffmpeg_bin), filter_name)
    if key in _FFMPEG_FILTER_CACHE:
        return _FFMPEG_FILTER_CACHE[key]
    ok = False
    try:
        kwargs: Dict = {
            "stderr": subprocess.STDOUT,
            "stdin": subprocess.DEVNULL,
            "text": True,
            "encoding": "utf-8",
            "errors": "replace",
            "timeout": 8,
        }
        if os.name == "nt":
            kwargs["creationflags"] = 0x08000000
        out = subprocess.check_output([ffmpeg_bin, "-hide_banner", "-filters"], **kwargs)
        ok = bool(re.search(rf"\b{re.escape(filter_name)}\b", out))
    except Exception:
        ok = False
    _FFMPEG_FILTER_CACHE[key] = ok
    return ok


def _ffmpeg_has_encoder(ffmpeg_bin: str, encoder_name: str) -> bool:
    key = (os.path.abspath(ffmpeg_bin), f"enc:{encoder_name}")
    if key in _FFMPEG_FILTER_CACHE:
        return _FFMPEG_FILTER_CACHE[key]
    ok = False
    try:
        kwargs: Dict = {
            "stderr": subprocess.STDOUT,
            "stdin": subprocess.DEVNULL,
            "text": True,
            "encoding": "utf-8",
            "errors": "replace",
            "timeout": 8,
        }
        if os.name == "nt":
            kwargs["creationflags"] = 0x08000000
        out = subprocess.check_output([ffmpeg_bin, "-hide_banner", "-encoders"], **kwargs)
        ok = bool(re.search(rf"\b{re.escape(encoder_name)}\b", out))
    except Exception:
        ok = False
    _FFMPEG_FILTER_CACHE[key] = ok
    return ok


def _burn_danmaku_python_ffmpeg(
    video_path: str,
    items: List[DanmakuItem],
    output_path: str,
    ffmpeg_bin: str,
    font_size: int = 44,
    alpha: float = 0.85,
    max_lines: int = 14,
    progress_cb: Optional[Callable[[str], None]] = None,
) -> str:
    """
    Pure-Python PyQt5 QPainter + OpenCV + FFmpeg rawvideo pipe danmaku burn-in renderer.
    Used automatically when the local FFmpeg build lacks libass (`ass`/`subtitles` filter).
    """
    import cv2
    import numpy as np
    from PyQt5.QtCore import Qt
    from PyQt5.QtGui import QColor, QFont, QFontMetrics, QImage, QPainter, QPainterPath

    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        raise RuntimeError(f"无法读取视频帧进行弹幕渲染: {video_path}")

    proc = None
    try:
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 1920)
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 1080)
        # libx264 + yuv420p 强制要求偶数宽高
        width = max(2, width - (width % 2))
        height = max(2, height - (height % 2))
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
        if fps <= 0 or fps > 240:
            fps = 30.0
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)

        scale_h = max(0.55, height / 1080.0)
        eff_base_px = max(18, int(round(font_size * scale_h * 0.72)))
        line_height = max(24, int(round(eff_base_px * 1.25)))
        track_count = max(4, min(max_lines, (height - 32) // line_height))
        dur_scroll = 8.0
        dur_fixed = 4.5
        alpha_val = min(1.0, max(0.15, float(alpha)))

        font = QFont("Microsoft YaHei UI" if os.name == "nt" else "Sans Serif")
        font.setPixelSize(eff_base_px)
        font.setBold(True)
        fm = QFontMetrics(font)

        scroll_tracks: List[Tuple[float, float]] = [(0.0, 0.0) for _ in range(track_count)]
        top_tracks: List[float] = [0.0 for _ in range(track_count)]
        bottom_tracks: List[float] = [0.0 for _ in range(track_count)]

        # Pre-render sprite cache: same (text, color) shares bitmap bytes
        sprite_cache: Dict[Tuple[str, int], Tuple[np.ndarray, np.ndarray, int, int]] = {}

        def _render_sprite(text: str, rgb: int):
            ckey = (text, rgb)
            cached = sprite_cache.get(ckey)
            if cached is not None:
                return cached
            tw = max(16, fm.horizontalAdvance(text) + 12)
            th = max(20, int(round(eff_base_px * 1.45)))
            img = QImage(tw, th, QImage.Format_ARGB32)
            img.fill(0)
            painter = QPainter(img)
            painter.setRenderHint(QPainter.Antialiasing, True)
            painter.setRenderHint(QPainter.TextAntialiasing, True)
            painter.setFont(font)
            base_y = int(round(fm.ascent() + 3))
            path = QPainterPath()
            path.addText(6.0, float(base_y), font, text)
            from PyQt5.QtGui import QPen
            pen = QPen(QColor(0, 0, 0, 225), max(2.0, eff_base_px * 0.11), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
            painter.strokePath(path, pen)
            r = (rgb >> 16) & 0xFF
            g = (rgb >> 8) & 0xFF
            b = rgb & 0xFF
            painter.fillPath(path, QColor(r, g, b, 255))
            painter.end()

            ptr = img.constBits()
            ptr.setsize(img.byteCount())
            arr = np.frombuffer(ptr, dtype=np.uint8).reshape((th, tw, 4)).copy()
            bgr = arr[:, :, :3]
            a_f = (arr[:, :, 3:4].astype(np.float32) / 255.0) * alpha_val
            res = (bgr, a_f, tw, th)
            if len(sprite_cache) < 2500:
                sprite_cache[ckey] = res
            return res

        # Build scheduled tracks [(start, end, mode, x1, x2, y, bgr, a_f, sw, sh)]
        scheduled: List[Tuple[float, float, int, int, int, int, np.ndarray, np.ndarray, int, int]] = []
        for dm in sorted(items, key=lambda x: x.time_sec):
            t0 = max(0.0, dm.time_sec)
            bgr, a_f, sw, sh = _render_sprite(dm.text, dm.color & 0xFFFFFF)
            if dm.mode == 5:
                chosen = next((i for i in range(track_count) if top_tracks[i] <= t0), min(range(track_count), key=lambda i: top_tracks[i]))
                top_tracks[chosen] = t0 + dur_fixed
                x1 = (width - sw) // 2
                y = 14 + chosen * line_height
                scheduled.append((t0, t0 + dur_fixed, 5, x1, x1, y, bgr, a_f, sw, sh))
            elif dm.mode == 4:
                chosen = next((i for i in range(track_count) if bottom_tracks[i] <= t0), min(range(track_count), key=lambda i: bottom_tracks[i]))
                bottom_tracks[chosen] = t0 + dur_fixed
                x1 = (width - sw) // 2
                y = height - 18 - sh - chosen * line_height
                scheduled.append((t0, t0 + dur_fixed, 4, x1, x1, y, bgr, a_f, sw, sh))
            else:
                speed = (width + sw) / max(1.0, dur_scroll)
                chosen = -1
                for idx in range(track_count):
                    prev_leave, prev_end = scroll_tracks[idx]
                    if prev_leave <= t0 and t0 + (width / speed) >= prev_end - 0.15:
                        chosen = idx
                        break
                if chosen < 0:
                    chosen = min(range(track_count), key=lambda i: scroll_tracks[i][0])
                scroll_tracks[chosen] = (t0 + (sw + 28.0) / speed, t0 + dur_scroll)
                y = 12 + chosen * line_height
                x1, x2 = (-sw, width + 10) if dm.mode == 6 else (width + 10, -sw - 10)
                scheduled.append((t0, t0 + dur_scroll, 1, x1, x2, y, bgr, a_f, sw, sh))

        scheduled.sort(key=lambda x: x[0])
        use_ffmpeg_pipe = _ffmpeg_has_encoder(ffmpeg_bin, "libx264")
        import tempfile
        tmp_vid_no_audio = None
        writer = None
        err_log_file = None

        if use_ffmpeg_pipe:
            cmd = [
                ffmpeg_bin,
                "-y",
                "-f", "rawvideo",
                "-vcodec", "rawvideo",
                "-pix_fmt", "bgr24",
                "-s", f"{width}x{height}",
                "-r", f"{fps:.3f}",
                "-i", "pipe:0",
                "-i", video_path,
                "-map", "0:v:0",
                "-map", "1:a?",
                "-c:v", "libx264",
                "-crf", "20",
                "-preset", "veryfast",
                "-pix_fmt", "yuv420p",
                "-c:a", "copy",
                "-movflags", "+faststart",
                output_path,
            ]
            err_log_file = tempfile.NamedTemporaryFile(mode="w+b", suffix=".log", delete=False)
            popen_kw: Dict = {
                "stdin": subprocess.PIPE,
                "stdout": subprocess.DEVNULL,
                "stderr": err_log_file,
            }
            if os.name == "nt":
                popen_kw["creationflags"] = 0x08000000
            proc = subprocess.Popen(cmd, **popen_kw)
        else:
            fd, tmp_vid_no_audio = tempfile.mkstemp(suffix=".mp4")
            os.close(fd)
            writer = cv2.VideoWriter(tmp_vid_no_audio, cv2.VideoWriter_fourcc(*"mp4v"), fps, (width, height))
            if not writer.isOpened():
                raise RuntimeError("OpenCV VideoWriter 初始化失败，请安装完整版 FFmpeg 后重试")

        active: List[Tuple[float, float, int, int, int, int, np.ndarray, np.ndarray, int, int]] = []
        next_idx = 0
        n_sched = len(scheduled)
        f_idx = 0
        last_log = 0.0

        while True:
            ret, frame = cap.read()
            if not ret or frame is None:
                break
            cur_t = f_idx / fps
            while next_idx < n_sched and scheduled[next_idx][0] <= cur_t:
                active.append(scheduled[next_idx])
                next_idx += 1
            if active:
                active = [it for it in active if it[1] >= cur_t]
                for st, ed, _md, x1, x2, y0, bgr, a_f, sw, sh in active:
                    prog = (cur_t - st) / max(0.01, ed - st)
                    x0 = int(round(x1 + (x2 - x1) * prog))
                    if x0 >= width or x0 + sw <= 0 or y0 >= height or y0 + sh <= 0:
                        continue
                    fx1 = max(0, x0)
                    fy1 = max(0, y0)
                    fx2 = min(width, x0 + sw)
                    fy2 = min(height, y0 + sh)
                    sx1 = fx1 - x0
                    sy1 = fy1 - y0
                    sx2 = sx1 + (fx2 - fx1)
                    sy2 = sy1 + (fy2 - fy1)
                    if fx2 <= fx1 or fy2 <= fy1:
                        continue
                    roi = frame[fy1:fy2, fx1:fx2].astype(np.float32)
                    a_roi = a_f[sy1:sy2, sx1:sx2]
                    frame[fy1:fy2, fx1:fx2] = (roi * (1.0 - a_roi) + bgr[sy1:sy2, sx1:sx2] * a_roi).astype(np.uint8)

            if frame.shape[1] != width or frame.shape[0] != height:
                frame = cv2.resize(frame, (width, height))
            if proc is not None and proc.stdin is not None:
                proc.stdin.write(frame.tobytes())
            elif writer is not None:
                writer.write(frame)
            f_idx += 1
            now = time.time()
            if progress_cb and now - last_log >= 1.5:
                last_log = now
                pct = f" ({min(99, int(f_idx * 100 / total_frames))}%)" if total_frames > 0 else ""
                progress_cb(f"[弹幕绘制] 第 {f_idx} 帧{pct}")

        if proc is not None:
            proc.stdin.close()
            rc = proc.wait()
            err_tail = ""
            if err_log_file is not None:
                try:
                    err_log_file.close()
                    with open(err_log_file.name, "r", encoding="utf-8", errors="replace") as ef:
                        err_tail = ef.read()[-400:]
                except Exception:
                    pass
                finally:
                    try:
                        os.remove(err_log_file.name)
                    except Exception:
                        pass
            if rc != 0 or not os.path.isfile(output_path):
                raise RuntimeError(f"FFmpeg 弹幕烧录失败 (code={rc}): {err_tail}")
        elif writer is not None and tmp_vid_no_audio:
            writer.release()
            mux_kw: Dict = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.PIPE}
            if os.name == "nt":
                mux_kw["creationflags"] = 0x08000000
            rc_mux = subprocess.run(
                [ffmpeg_bin, "-y", "-i", tmp_vid_no_audio, "-i", video_path, "-map", "0:v:0", "-map", "1:a?", "-c", "copy", "-movflags", "+faststart", output_path],
                **mux_kw,
            )
            try:
                os.remove(tmp_vid_no_audio)
            except Exception:
                pass
            if rc_mux.returncode != 0 or not os.path.isfile(output_path):
                raise RuntimeError(f"FFmpeg 音轨封装失败 (code={rc_mux.returncode})")
        return output_path
    finally:
        try:
            cap.release()
        except Exception:
            pass
        if 'writer' in locals() and writer is not None:
            try:
                writer.release()
            except Exception:
                pass
        if 'tmp_vid_no_audio' in locals() and tmp_vid_no_audio and os.path.isfile(tmp_vid_no_audio):
            try:
                os.remove(tmp_vid_no_audio)
            except Exception:
                pass
        if 'err_log_file' in locals() and err_log_file is not None:
            try:
                err_log_file.close()
                if os.path.isfile(err_log_file.name):
                    os.remove(err_log_file.name)
            except Exception:
                pass
        if proc is not None and proc.poll() is None:
            try:
                if proc.stdin and not proc.stdin.closed:
                    proc.stdin.close()
            except Exception:
                pass
            try:
                proc.wait(timeout=3)
            except Exception:
                try:
                    proc.kill()
                    proc.wait(timeout=2)
                except Exception:
                    pass


# ── FFmpeg Resolution Probe & Burn/Soft Merge ─────────────────────────────────

def _resolve_ffmpeg(ffmpeg_path: Optional[str] = None) -> str:
    """Resolve FFmpeg binary, preferring a full build with libass/libx264 over stripped mux-only copies."""
    cands: List[str] = []
    if ffmpeg_path and os.path.isfile(ffmpeg_path):
        cands.append(os.path.abspath(ffmpeg_path))
    exe_name = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"
    for p_dir in (os.environ.get("PATH") or "").split(os.pathsep):
        p_dir = p_dir.strip('"')
        if p_dir:
            fp = os.path.join(p_dir, exe_name)
            if os.path.isfile(fp) and os.path.abspath(fp) not in cands:
                cands.append(os.path.abspath(fp))
    for extra in (
        r"E:\ffmpeg\bin\ffmpeg.exe",
        r"C:\ffmpeg\bin\ffmpeg.exe",
        os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), exe_name),
        os.path.join(os.getcwd(), exe_name),
    ):
        if os.path.isfile(extra) and os.path.abspath(extra) not in cands:
            cands.append(os.path.abspath(extra))

    for c in cands:
        if _ffmpeg_has_filter(c, "ass"):
            return c
    for c in cands:
        if _ffmpeg_has_encoder(c, "libx264"):
            return c
    if cands:
        return cands[0]
    raise FileNotFoundError("未找到 ffmpeg 可执行文件")


def _probe_video_resolution(video_path: str, ffmpeg_bin: str) -> Tuple[int, int]:
    """Best-effort probe of video width/height using ffprobe or ffmpeg."""
    ffprobe_bin = re.sub(r"ffmpeg(\.exe)?$", r"ffprobe\1", ffmpeg_bin, flags=re.I)
    if os.path.isfile(ffprobe_bin) or shutil.which("ffprobe"):
        bin_to_use = ffprobe_bin if os.path.isfile(ffprobe_bin) else "ffprobe"
        try:
            kwargs: Dict = {
                "stderr": subprocess.PIPE,
                "stdin": subprocess.DEVNULL,
                "text": True,
                "encoding": "utf-8",
                "errors": "replace",
                "timeout": 8,
            }
            if os.name == "nt":
                kwargs["creationflags"] = 0x08000000
            out = subprocess.check_output(
                [bin_to_use, "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height", "-of", "csv=s=x:p=0", video_path],
                **kwargs,
            ).strip()
            m = re.match(r"(\d+)x(\d+)", out)
            if m:
                return max(640, int(m.group(1))), max(360, int(m.group(2)))
        except Exception:
            pass
    return 1920, 1080


def escape_ffmpeg_filter_path(path: str) -> str:
    """Escape file path for FFmpeg libass filter on Windows & POSIX."""
    p = os.path.abspath(path).replace("\\", "/")
    p = p.replace(":", "\\:")
    p = p.replace("'", "\\'")
    p = p.replace(",", "\\,")
    p = p.replace("[", "\\[")
    p = p.replace("]", "\\]")
    return p


def build_merge_command(
    ffmpeg_bin: str,
    video_path: str,
    ass_path: str,
    output_path: str,
    mode: str = "burn",
) -> List[str]:
    """Build FFmpeg CLI arguments for hardcoded burn-in, MKV ASS soft-mux, or MP4 mov_text soft-mux."""
    if mode in ("soft", "soft_mp4"):
        sub_codec = "mov_text" if (mode == "soft_mp4" or os.path.splitext(output_path)[1].lower() == ".mp4") else "ass"
        return [
            ffmpeg_bin,
            "-y",
            "-i", video_path,
            "-i", ass_path,
            "-map", "0:v",
            "-map", "0:a?",
            "-map", "1:0",
            "-c", "copy",
            "-c:s", sub_codec,
            "-metadata:s:s:0", "title=Danmaku",
            output_path,
        ]
    escaped_ass = escape_ffmpeg_filter_path(ass_path)
    return [
        ffmpeg_bin,
        "-y",
        "-i", video_path,
        "-vf", f"ass='{escaped_ass}'",
        "-c:v", "libx264",
        "-crf", "20",
        "-preset", "veryfast",
        "-c:a", "copy",
        "-movflags", "+faststart",
        output_path,
    ]


def merge_danmaku_with_video(
    video_path: str,
    danmaku_path: str,
    output_path: Optional[str] = None,
    mode: str = "burn",
    ffmpeg_path: Optional[str] = None,
    font_size: int = 44,
    alpha: float = 0.85,
    max_lines: int = 14,
    progress_cb: Optional[Callable[[str], None]] = None,
) -> str:
    """
    Merge a danmaku file (.xml / .json / .ass) with a video file via FFmpeg.
    - mode="burn": hardcode subtitles into MP4 (uses FFmpeg libass if available, else built-in Python QPainter+OpenCV+FFmpeg rawpipe)
    - mode="soft": lossless MKV mux (`-c copy -c:s ass`)
    - mode="soft_mp4": lossless MP4 mux (`-c copy -c:s mov_text` via SRT)
    """
    if not os.path.isfile(video_path):
        raise FileNotFoundError(f"视频文件不存在: {video_path}")
    if not os.path.isfile(danmaku_path):
        raise FileNotFoundError(f"弹幕文件不存在: {danmaku_path}")

    ffmpeg_bin = _resolve_ffmpeg(ffmpeg_path)
    dm_ext = os.path.splitext(danmaku_path)[1].lower()
    with open(danmaku_path, "r", encoding="utf-8", errors="replace") as f:
        raw_txt = f.read()
    if dm_ext == ".json":
        items = parse_danmaku_json(raw_txt)
    elif dm_ext == ".ass":
        items = parse_danmaku_ass(raw_txt)
    else:
        items = parse_danmaku_xml(raw_txt)

    if not items and dm_ext != ".ass":
        raise ValueError("弹幕文件中没有可解析的弹幕内容")

    ass_path = danmaku_path
    if dm_ext != ".ass":
        w, h = _probe_video_resolution(video_path, ffmpeg_bin)
        ass_path = os.path.splitext(danmaku_path)[0] + ".ass"
        convert_danmaku_to_ass(items, ass_path, width=w, height=h, font_size=font_size, alpha=alpha, max_lines=max_lines)

    base, ext = os.path.splitext(video_path)
    if not output_path:
        if mode == "soft":
            output_path = f"{base}_danmaku.mkv"
        elif mode == "soft_mp4":
            output_path = f"{base}_danmaku_soft.mp4"
        else:
            output_path = f"{base}_danmaku{ext or '.mp4'}"
    elif mode == "soft" and os.path.splitext(output_path)[1].lower() not in (".mkv", ".mks"):
        output_path = os.path.splitext(output_path)[0] + ".mkv"

    # 若为硬压烧录但本地 ffmpeg.exe 不包含 libass/subtitles 滤镜，自动切换内置无依赖 QPainter+OpenCV 弹幕烧录管线
    if mode == "burn" and not _ffmpeg_has_filter(ffmpeg_bin, "ass"):
        if progress_cb:
            progress_cb("[弹幕合并] 当前 FFmpeg 未内置 libass，已切换 StarStream 高速直绘烧录引擎...")
        return _burn_danmaku_python_ffmpeg(
            video_path, items, output_path, ffmpeg_bin,
            font_size=font_size, alpha=alpha, max_lines=max_lines, progress_cb=progress_cb
        )

    sub_input = ass_path
    if mode == "soft_mp4" or (mode == "soft" and os.path.splitext(output_path)[1].lower() == ".mp4"):
        sub_input = os.path.splitext(ass_path)[0] + ".srt"
        save_danmaku_srt(items, sub_input)

    cmd = build_merge_command(ffmpeg_bin, video_path, sub_input, output_path, mode=mode)
    if progress_cb:
        progress_cb(f"[弹幕合并] 正在运行 FFmpeg ({'硬压烧录 MP4' if mode == 'burn' else '无损封装字幕轨'})...")

    popen_kwargs: Dict = {
        "stdout": subprocess.PIPE,
        "stderr": subprocess.STDOUT,
        "stdin": subprocess.DEVNULL,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
    }
    if os.name == "nt":
        popen_kwargs["creationflags"] = 0x08000000

    proc = subprocess.Popen(cmd, **popen_kwargs)
    last_lines: List[str] = []
    try:
        if proc.stdout:
            for line in proc.stdout:
                s = line.strip()
                if s:
                    last_lines.append(s)
                    if len(last_lines) > 20:
                        last_lines.pop(0)
                    if progress_cb and ("time=" in s or "frame=" in s):
                        progress_cb(f"[弹幕合并] {s[:90]}")
        ret = proc.wait()
    finally:
        if proc.poll() is None:
            try:
                proc.kill()
            except Exception:
                pass
            try:
                proc.wait(timeout=3)
            except Exception:
                pass
        if proc.stdout:
            try:
                proc.stdout.close()
            except Exception:
                pass
    if ret != 0 or not os.path.isfile(output_path):
        tail = "\n".join(last_lines[-5:])
        raise RuntimeError(f"FFmpeg 弹幕合并失败 (code={ret}):\n{tail}")
    return output_path
