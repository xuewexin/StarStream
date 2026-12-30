"""
CatCatch Downloader - Stream Download Engine (M3U8 / DASH / Live)
支持 N_m3u8DL-RE / N_m3u8DL-CLI v3 调度与实时输出捕获，附带纯 Python 并发流媒体下载降级引擎
"""
import os
import re
import sys
import json
import hashlib
import time
import shutil
import subprocess
import threading
import urllib.request
from urllib.parse import urljoin, urlparse
import requests

from .config import (
    config, find_nm3u8dl, get_temp_segments_dir,
    is_proxy_alive, detect_local_active_proxies, detect_system_proxy,
    normalize_proxy_url, should_bypass_proxy, clean_filename
)
from .download_file import format_size, get_requests_session, convert_output_to_target_format, global_rate_limiter
from .ffmpeg_engine import get_ffmpeg_path, concat_ts_list, probe_media_info, merge_segments_to_mp4


def _parse_duration_seconds(val):
    """解析多种时长表达 (秒数 / 46m59s / 01h25m20s / 01:30:00) 为秒"""
    if not val:
        return 0.0
    if isinstance(val, (int, float)):
        return float(val) if val > 0 else 0.0
    s = str(val).strip()
    if not s:
        return 0.0
    try:
        return float(s)
    except Exception:
        pass
    m_hms = re.match(r"^(?:(\d+)h)?(?:(\d+)m)?(?:(\d+(?:\.\d+)?)s)?$", s, re.I)
    if m_hms and any(m_hms.groups()):
        h = float(m_hms.group(1) or 0)
        m = float(m_hms.group(2) or 0)
        sec = float(m_hms.group(3) or 0)
        return h * 3600 + m * 60 + sec
    parts = s.split(":")
    if len(parts) in (2, 3):
        try:
            nums = [float(p) for p in parts]
            if len(nums) == 2:
                return nums[0] * 60 + nums[1]
            return nums[0] * 3600 + nums[1] * 60 + nums[2]
        except Exception:
            pass
    return 0.0


def _inspect_tmp_m3u8_and_segments(tmp_dir):
    """扫描 N_m3u8DL-RE 临时目录中的 raw.m3u8 与已下载分片，提取总时长与不连续标记"""
    expected_dur = 0.0
    has_disc = False
    seg_groups = []
    if not tmp_dir or not os.path.isdir(tmp_dir):
        return expected_dur, has_disc, seg_groups

    raw_m3u8 = ""
    for root, _, files in os.walk(tmp_dir):
        for fn in files:
            if fn.lower() == "raw.m3u8":
                raw_m3u8 = os.path.join(root, fn)
                break
        if raw_m3u8:
            break

    meta_path = os.path.join(tmp_dir, "seg_meta.json")
    indexing = "1based"
    meta_disc_groups = {}
    if os.path.isfile(meta_path):
        try:
            with open(meta_path, "r", encoding="utf-8") as mf:
                meta = json.load(mf)
            expected_dur = float(meta.get("expected_duration") or 0.0)
            indexing = meta.get("indexing") or "1based"
            if isinstance(meta.get("disc_groups"), dict):
                meta_disc_groups = meta["disc_groups"]
        except Exception:
            pass

    raw_seg_durs = {}
    raw_seg_groups = {}
    if raw_m3u8 and os.path.isfile(raw_m3u8):
        try:
            m3u8_dur_sum = 0.0
            with open(raw_m3u8, "r", encoding="utf-8", errors="ignore") as f:
                seg_idx = 0
                cur_grp = 0
                cur_dur = 0.0
                for line in f:
                    ls = line.strip()
                    if ls.startswith("#EXTINF:"):
                        try:
                            cur_dur = float(ls.split(":", 1)[1].split(",", 1)[0].strip())
                            m3u8_dur_sum += cur_dur
                        except Exception:
                            cur_dur = 0.0
                    elif ls.startswith("#EXT-X-DISCONTINUITY"):
                        has_disc = True
                        if seg_idx > 0:
                            cur_grp += 1
                    elif ls and not ls.startswith("#"):
                        raw_seg_durs[seg_idx] = cur_dur
                        raw_seg_groups[seg_idx] = cur_grp
                        seg_idx += 1
                        cur_dur = 0.0
            if m3u8_dur_sum > 0:
                expected_dur = m3u8_dur_sum
        except Exception:
            pass

    # 收集临时目录中的媒体分片文件（排除初始化头 init*，且若根目录已存在原生 segment_*.ts 则不混入 CLI 子目录，防止重复分片）
    root_native_segs = []
    sub_cli_segs = []
    for root, _, files in os.walk(tmp_dir):
        is_root = (os.path.abspath(root) == os.path.abspath(tmp_dir))
        for fn in files:
            low = fn.lower()
            if (
                low.endswith((".ts", ".m4s"))
                and not low.startswith(("combined", "_", "init"))
            ):
                fp = os.path.join(root, fn)
                if is_root and low.startswith("segment_"):
                    root_native_segs.append(fp)
                else:
                    sub_cli_segs.append(fp)
    media_files = root_native_segs if root_native_segs else sub_cli_segs

    def _nat_key(p):
        bn = os.path.basename(p)
        nums = re.findall(r"\d+", bn)
        return (int(nums[-1]) if nums else 0, bn)

    media_files.sort(key=_nat_key)

    if media_files:
        raw_nums = []
        for fp in media_files:
            nums = re.findall(r"\d+", os.path.basename(fp))
            if nums:
                raw_nums.append(int(nums[-1]))
        if indexing != "0based" and (os.path.exists(os.path.join(tmp_dir, "segment_00000.ts")) or (0 in raw_nums)):
            indexing = "0based"

        # 按每个分片的真实编号映射其 #EXT-X-DISCONTINUITY 分组，避免区间/删片下载时分组边界错位
        if raw_seg_groups or meta_disc_groups:
            cur_g = []
            prev_gid = None
            matched_dur_sum = 0.0
            matched_dur_cnt = 0
            for fp in media_files:
                nums = re.findall(r"\d+", os.path.basename(fp))
                raw_n = int(nums[-1]) if nums else 0
                idx0 = raw_n if indexing == "0based" else max(0, raw_n - 1)
                idx1 = idx0 + 1
                if idx0 in raw_seg_groups:
                    gid = raw_seg_groups[idx0]
                elif str(idx1) in meta_disc_groups:
                    gid = meta_disc_groups[str(idx1)]
                else:
                    gid = prev_gid if prev_gid is not None else 0
                if idx0 in raw_seg_durs:
                    matched_dur_sum += raw_seg_durs[idx0]
                    matched_dur_cnt += 1
                if prev_gid is not None and gid != prev_gid and cur_g:
                    seg_groups.append(cur_g)
                    cur_g = []
                cur_g.append(fp)
                prev_gid = gid
            if cur_g:
                seg_groups.append(cur_g)
            if matched_dur_cnt > 0 and matched_dur_sum > 0:
                expected_dur = matched_dur_sum
            if len(seg_groups) > 1:
                has_disc = True
        else:
            seg_groups = [media_files]

    return expected_dur, has_disc, seg_groups


def format_index_ranges(indices):
    """将 1-based 分片编号集合压缩为可读连续区间，例如 [1,2,3,5,10,11] -> ('#1~#3, #5, #10~#11')"""
    sorted_ids = sorted({int(x) for x in indices if int(x) > 0})
    if not sorted_ids:
        return [], ""
    intervals = []
    start = prev = sorted_ids[0]
    for x in sorted_ids[1:]:
        if x == prev + 1:
            prev = x
        else:
            intervals.append((start, prev))
            start = prev = x
    intervals.append((start, prev))

    parts = []
    for a, b in intervals[:12]:
        parts.append(f"#{a}" if a == b else f"#{a}~#{b}")
    summary = ", ".join(parts)
    if len(intervals) > 12:
        summary += f" 等共 {len(intervals)} 段（累计 {len(sorted_ids)} 片）"
    return intervals, summary


def inspect_segment_folder_gaps(folder_path):
    """
    分析临时分片目录已有切片与缺失编号区间 (统一返回 1-based 编号，直接对应扩展区间输入框)
    """
    res = {
        "present_count": 0,
        "total_segments": 0,
        "missing_count": 0,
        "missing_indices": [],
        "missing_ranges": "",
        "first_missing_range": None,
        "indexing": "1based",
    }
    if not folder_path or not os.path.isdir(folder_path):
        return res

    meta_total = 0
    indexing = "1based"
    seg_start = 1
    seg_end = 0
    excluded_set = set()
    meta_path = os.path.join(folder_path, "seg_meta.json")
    if os.path.isfile(meta_path):
        try:
            with open(meta_path, "r", encoding="utf-8") as mf:
                meta = json.load(mf)
            meta_total = int(meta.get("total_segments") or 0)
            indexing = meta.get("indexing") or "1based"
            seg_start = int(meta.get("segment_start") or 1)
            seg_end = int(meta.get("segment_end") or meta_total or 0)
            excluded_set = {int(x) for x in (meta.get("excluded_segments") or []) if int(x) > 0}
        except Exception:
            pass

    if meta_total <= 0:
        for r, _, files in os.walk(folder_path):
            if "raw.m3u8" in files:
                try:
                    with open(os.path.join(r, "raw.m3u8"), "r", encoding="utf-8", errors="ignore") as f:
                        meta_total = sum(1 for ln in f if ln.strip() and not ln.strip().startswith("#"))
                except Exception:
                    pass
                break

    raw_nums = []
    for r, _, files in os.walk(folder_path):
        for fn in files:
            low = fn.lower()
            if low.endswith((".ts", ".m4s")) and not low.startswith(("combined", "_")):
                nums = re.findall(r"\d+", fn)
                if nums:
                    raw_nums.append(int(nums[-1]))

    if not raw_nums and meta_total <= 0:
        return res

    if indexing != "0based" and (os.path.exists(os.path.join(folder_path, "segment_00000.ts")) or (0 in raw_nums)):
        indexing = "0based"

    present_1based = {n + 1 if indexing == "0based" else n for n in raw_nums}
    present_1based = {n for n in present_1based if n > 0}
    res["present_count"] = len(present_1based)
    res["indexing"] = indexing

    expected_end = max(meta_total, seg_end, max(present_1based) if present_1based else 0)
    res["total_segments"] = expected_end
    if expected_end > 0 and expected_end <= 50000:
        range_lo = seg_start if (seg_start > 1 and meta_total == 0) else 1
        missing = sorted(set(range(range_lo, expected_end + 1)) - present_1based - excluded_set)
        if missing:
            intervals, miss_str = format_index_ranges(missing)
            res["missing_count"] = len(missing)
            res["missing_indices"] = missing
            res["missing_ranges"] = miss_str
            res["first_missing_range"] = list(intervals[0]) if intervals else None
    return res


_VOLATILE_QUERY_KEYS = {
    "token", "auth_key", "sign", "sig", "signature", "expires", "expire",
    "e", "t", "ts", "wssecret", "wstime", "hdnea", "st", "h", "_", "nonce",
    "random", "r", "timestamp", "hash", "key", "md5", "verify"
}


def compute_video_key(url: str) -> str:
    """为同一视频 URL 生成稳定标识（自动剔除动态防盗链 token 参数，确保同一视频前后下载命中同一目录）"""
    if not url:
        return "unknown"
    try:
        from urllib.parse import parse_qsl, urlencode
        p = urlparse(str(url).strip())
        kept = [
            (k, v) for k, v in parse_qsl(p.query, keep_blank_values=False)
            if k.lower() not in _VOLATILE_QUERY_KEYS
        ]
        kept.sort()
        canon = f"{p.scheme.lower()}://{p.netloc.lower()}{p.path}"
        if kept:
            canon += "?" + urlencode(kept)
    except Exception:
        canon = str(url).strip().split("#")[0]
    return hashlib.md5(canon.encode("utf-8", errors="ignore")).hexdigest()[:10]


def strip_segment_suffix(name: str) -> str:
    """剥离末尾自动附加的 _segX-Y 或 [分片X-Y] 后缀，还原干净基础视频名称"""
    clean = re.sub(r"(?:_seg\d+(?:[-~_]\d+)+|\s*\[分片[^\]]+\])$", "", (name or "").strip(), flags=re.I).strip()
    return clean or "video"


def resolve_merge_output_name(name: str, merge_scope: str, seg_indices_1based=None, fallback_start: int = 0, fallback_end: int = 0) -> str:
    """
    统一输出文件名规则：
    - merge_scope == 'current_only': 基础视频名 + _seg<分片区间> 后缀
    - merge_scope == 'with_existing': 直接使用完整视频基础名称（不附带分片区间后缀）
    """
    base = clean_filename(strip_segment_suffix(name))
    if base.lower().endswith(".mp4"):
        base = base[:-4].strip() or "video"
    scope = (merge_scope or "with_existing").strip()
    if scope != "current_only":
        return base
    indices = sorted({int(i) for i in (seg_indices_1based or []) if int(i) > 0})
    if indices:
        intervals, _ = format_index_ranges(indices)
        parts = [str(a) if a == b else f"{a}-{b}" for a, b in intervals]
        tag = "_".join(parts)
    elif fallback_start > 0:
        a = int(fallback_start)
        b = max(a, int(fallback_end or a))
        tag = f"{a}" if a == b else f"{a}-{b}"
    else:
        return base
    return f"{base}_seg{tag}"


def resolve_video_segment_folder(url: str = "", title: str = "", temp_root: str = None, explicit_folder: str = "") -> str:
    """
    统一解析同一视频对应的分片目录：
    1. 若显式指定目标目录则直接使用；
    2. 否则先按 video_key / exact URL 匹配 Temp_Segments 中已有的同视频目录；
    3. 若尚未存在，则创建确定性的 vid_<hash10>_<短标题> 目录，使客户端完整下载、分片下载与扩展补下共用同一文件夹。
    """
    root = temp_root or get_temp_segments_dir()
    os.makedirs(root, exist_ok=True)
    if explicit_folder:
        clean_ef = os.path.basename(explicit_folder.strip())
        if clean_ef and clean_ef not in (".", ".."):
            return os.path.join(root, clean_ef)

    v_key = compute_video_key(url)
    # 1. 优先复用已有同视频目录
    try:
        for fn in os.listdir(root):
            d_path = os.path.join(root, fn)
            if not os.path.isdir(d_path):
                continue
            if fn.startswith(f"vid_{v_key}"):
                return d_path
            meta_p = os.path.join(d_path, "seg_meta.json")
            if os.path.isfile(meta_p):
                try:
                    with open(meta_p, "r", encoding="utf-8") as mf:
                        meta = json.load(mf) or {}
                    if (v_key != "unknown" and meta.get("video_key") == v_key) or (url and meta.get("url") == url):
                        return d_path
                except Exception:
                    pass
    except Exception:
        pass

    # 2. 创建按视频稳定的目录名
    safe_t = re.sub(r'[\\/*?:"<>|\s.]+', "_", strip_segment_suffix(title or "")).strip("_")
    if len(safe_t) > 24:
        safe_t = safe_t[:24].rstrip("_")
    folder_name = f"vid_{v_key}_{safe_t}" if safe_t else f"vid_{v_key}"
    return os.path.join(root, folder_name)


def is_loopback_url(url):
    """判断目标是否为本机地址（本机请求绝不能走代理）"""
    try:
        host = (urlparse(url).hostname or "").lower()
    except Exception:
        return False
    return host in ("127.0.0.1", "localhost", "::1", "0.0.0.0") or host.startswith("127.")


def is_token_refresh_enabled(task_data=None) -> bool:
    """检查单任务或全局是否启用自动令牌刷新（默认开启）。"""
    if isinstance(task_data, dict) and "token_refresh_enabled" in task_data and task_data["token_refresh_enabled"] is not None:
        return bool(task_data["token_refresh_enabled"])
    return bool(config.get("auto_token_refresh", True))


def is_ad_filter_enabled(task_data=None) -> bool:
    """检查单任务或全局是否启用自动识别并删除 M3U8 插播广告（默认开启）。"""
    if isinstance(task_data, dict):
        if task_data.get("keep_all_segments"):
            return False
        if "auto_filter_ads" in task_data and task_data["auto_filter_ads"] is not None:
            return bool(task_data["auto_filter_ads"])
    return bool(config.get("auto_filter_m3u8_ads", True))


def detect_m3u8_ad_indices(seg_entries):
    """
    智能识别 M3U8 中插入的广告分片（1-based 编号集合 + 原因映射）。
    输入 seg_entries: [(idx_0based, ts_url, key_cfg, seg_seq, disc_group, seg_dur, byte_range), ...]
    识别规则：
    1) 存在多个 #EXT-X-DISCONTINUITY 分段或路径前缀/密钥不一致时，找出主正片签名（总时长与片数最大者），
       将短时长异源分段（<30% 主时长或 <45s）标记为疑似广告。
    2) 同一分片路径/文件名在不同分段重复出现（如片头/片中/片尾循环广告 HeFSEJpL.ts）标记为广告。
    3) URL 明确包含 /ad/ /ads/ advert 等广告路径特征时标记为广告。
    """
    if not seg_entries or len(seg_entries) < 3:
        return set(), {}

    from collections import Counter, defaultdict

    def _sig_of(entry):
        u = entry[1]
        k = entry[2][1] if (entry[2] and len(entry[2]) > 1) else ""
        try:
            pu = urlparse(u)
            host = (pu.hostname or "").lower()
            parts = [p for p in (pu.path or "").split("/") if p]
            prefix = "/".join(parts[:-1][:3]) if len(parts) > 1 else ""
            fname = parts[-1] if parts else ""
            return host, prefix, k, fname
        except Exception:
            return "", "", k, ""

    groups = defaultdict(list)
    sig_durations = defaultdict(float)
    sig_counts = Counter()
    fname_groups = defaultdict(set)

    parsed_meta = []
    for e in seg_entries:
        host, prefix, k, fname = _sig_of(e)
        d_grp = e[4]
        dur = float(e[5] or 0.0)
        sig = (host, prefix, k)
        groups[d_grp].append((e, sig, fname, dur))
        sig_durations[sig] += max(dur, 1.0)
        sig_counts[sig] += 1
        if fname:
            fname_groups[fname].add(d_grp)
        parsed_meta.append((e, sig, fname, dur))

    total_dur = sum(sig_durations.values())
    main_sig = max(sig_durations.keys(), key=lambda s: (sig_durations[s], sig_counts[s]))

    ad_set = set()
    reasons = {}
    ad_url_re = re.compile(r"(?:/ad/|/ads/|/advert|/guanggao)", re.I)

    for e, sig, fname, dur in parsed_meta:
        idx1 = int(e[0]) + 1
        d_grp = e[4]
        u = e[1]
        if ad_url_re.search(u):
            ad_set.add(idx1)
            reasons[idx1] = "URL 含广告路径特征"
            continue
        if len(groups) > 1 and sig != main_sig:
            grp_dur = sum(item[3] for item in groups[d_grp])
            grp_cnt = len(groups[d_grp])
            repeated = bool(fname and len(fname_groups.get(fname, ())) >= 2)
            if repeated or (total_dur > 45 and grp_dur < total_dur * 0.28 and grp_dur <= 45.0) or (len(seg_entries) >= 15 and grp_cnt <= 10 and grp_dur <= 40.0):
                ad_set.add(idx1)
                why = []
                if sig[1] != main_sig[1]:
                    why.append("异源目录")
                if sig[2] != main_sig[2]:
                    why.append("独立密钥")
                if repeated:
                    why.append("重复插入")
                reasons[idx1] = f"疑似广告({'/'.join(why) or '不连续插播'}, {grp_dur:.1f}s)"
                continue
        if fname and len(fname_groups.get(fname, ())) >= 2 and len(groups) > 1 and sig != main_sig:
            ad_set.add(idx1)
            reasons[idx1] = "多处重复插播片段"

    return ad_set, reasons


def analyze_m3u8_segments(m3u8_url: str, headers: dict = None, proxy: str = "", task_data: dict = None) -> dict:
    """解析 M3U8 清单全部分片与不连续广告块详情，供用户预览删除指定分片或自动去广告。"""
    if not m3u8_url:
        return {"success": False, "error": "缺少 M3U8 地址"}
    try:
        sess = get_requests_session(proxy if proxy and proxy.lower() not in ("none", "direct", "system", "auto", "global") else None, pool_size=16)
        req_hdrs = {
            "User-Agent": (headers or {}).get("User-Agent") or "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36",
        }
        for k, v in (headers or {}).items():
            if v:
                req_hdrs[k] = v
        if task_data and not req_hdrs.get("Referer"):
            ref = task_data.get("referer") or task_data.get("pageUrl")
            if ref:
                req_hdrs["Referer"] = ref

        def _fetch_text(u):
            try:
                r = sess.get(u, headers=req_hdrs, timeout=12)
                if r.status_code == 200 and "#EXTM3U" in r.text[:512]:
                    return r.text
            except Exception:
                pass
            # 若带代理失败尝试直连
            if sess.proxies:
                try:
                    ds = get_requests_session(None, pool_size=8)
                    r = ds.get(u, headers=req_hdrs, timeout=10)
                    if r.status_code == 200 and "#EXTM3U" in r.text[:512]:
                        return r.text
                except Exception:
                    pass
            return ""

        base_url = m3u8_url
        text = ""
        if os.path.isfile(m3u8_url):
            with open(m3u8_url, "r", encoding="utf-8", errors="ignore") as f:
                text = f.read()
        else:
            text = _fetch_text(m3u8_url)
        if not text or "#EXTM3U" not in text[:512]:
            return {"success": False, "error": "无法获取有效 M3U8 清单"}

        lines = text.splitlines()
        for _ in range(2):
            if not any(l.strip().startswith("#EXT-X-STREAM-INF") for l in lines):
                break
            best_sub = None
            best_score = -1
            for i, raw_l in enumerate(lines):
                l = raw_l.strip()
                if l.startswith("#EXT-X-STREAM-INF"):
                    cand = next((lines[j].strip() for j in range(i + 1, len(lines)) if lines[j].strip() and not lines[j].strip().startswith("#")), "")
                    if cand:
                        rm = re.search(r"RESOLUTION=\s*(\d+)\s*x\s*(\d+)", l, re.I)
                        bm = re.search(r"(?:AVERAGE-)?BANDWIDTH=\s*(\d+)", l, re.I)
                        sc = (int(rm.group(2)) if rm else 0) * 100000000 + (int(bm.group(1)) if bm else 0)
                        if sc > best_score or best_sub is None:
                            best_score = sc
                            best_sub = urljoin(base_url, cand)
            if best_sub:
                sub_txt = _fetch_text(best_sub)
                if sub_txt:
                    base_url = best_sub
                    text = sub_txt
                    lines = text.splitlines()
                    continue
            break

        def _parse_attr(tag_line: str, attr: str) -> str:
            m = re.search(rf'{attr}=(?:"([^"]*)"|\'([^\']*)\'|([^,\s]+))', tag_line, re.I)
            return (m.group(1) or m.group(2) or m.group(3) or "").strip() if m else ""

        cur_key = None
        cur_dur = 0.0
        cur_disc = 0
        media_seq = 0
        map_url = ""
        map_byterange = ""
        has_byterange = False
        cur_byterange = ""
        seg_entries = []
        for raw_l in lines:
            l = raw_l.strip()
            if not l:
                continue
            if l.startswith("#EXT-X-MEDIA-SEQUENCE:"):
                try:
                    media_seq = int(l.split(":", 1)[1].strip())
                except Exception:
                    pass
            elif l.startswith("#EXT-X-DISCONTINUITY"):
                if seg_entries:
                    cur_disc += 1
            elif l.startswith("#EXTINF:"):
                try:
                    cur_dur = float(l.split(":", 1)[1].split(",", 1)[0].strip())
                except Exception:
                    cur_dur = 0.0
            elif l.startswith("#EXT-X-BYTERANGE:"):
                has_byterange = True
                cur_byterange = l.split(":", 1)[1].strip()
            elif l.startswith("#EXT-X-MAP:"):
                mu = _parse_attr(l, "URI")
                if mu:
                    map_url = urljoin(base_url, mu)
                map_byterange = _parse_attr(l, "BYTERANGE")
            elif l.startswith("#EXT-X-KEY:"):
                method = _parse_attr(l, "METHOD").upper()
                if method == "NONE" or not method:
                    cur_key = None
                else:
                    ku = urljoin(base_url, _parse_attr(l, "URI")) if _parse_attr(l, "URI") else ""
                    cur_key = (method, ku, _parse_attr(l, "IV"))
            elif not l.startswith("#"):
                full_u = urljoin(base_url, l)
                idx0 = len(seg_entries)
                seg_entries.append((idx0, full_u, cur_key, media_seq + idx0, cur_disc, cur_dur, cur_byterange))
                cur_dur = 0.0
                cur_byterange = ""

        ad_set, reasons = detect_m3u8_ad_indices(seg_entries)
        segs_out = []
        groups_map = {}
        for e in seg_entries:
            idx1 = e[0] + 1
            su = e[1]
            d_grp = e[4]
            dur = float(e[5] or 0.0)
            pu = urlparse(su)
            parts = [p for p in (pu.path or "").split("/") if p]
            prefix = "/" + "/".join(parts[:-1][:3]) if len(parts) > 1 else ""
            fname = parts[-1] if parts else su[-24:]
            is_ad = idx1 in ad_set
            k_info = e[2] or (None, "", "")
            segs_out.append({
                "index": idx1,
                "seq": e[3],
                "url": su,
                "duration": round(dur, 2),
                "group": d_grp,
                "prefix": prefix,
                "filename": fname,
                "is_ad": is_ad,
                "ad_reason": reasons.get(idx1, ""),
                "key_method": k_info[0] or "",
                "key_url": k_info[1] or "",
                "key_iv": k_info[2] or "",
                "map_url": map_url,
                "byterange": e[6] or "",
            })
            g = groups_map.setdefault(d_grp, {
                "group": d_grp, "count": 0, "duration": 0.0, "prefix": prefix,
                "start_idx": idx1, "end_idx": idx1, "is_ad": True, "ad_reason": ""
            })
            g["count"] += 1
            g["duration"] = round(g["duration"] + dur, 2)
            g["end_idx"] = idx1
            if not is_ad:
                g["is_ad"] = False
            elif not g["ad_reason"]:
                g["ad_reason"] = reasons.get(idx1, "疑似广告片段")

        return {
            "success": True,
            "playlist_url": base_url,
            "map_url": map_url,
            "map_byterange": map_byterange,
            "has_byterange": has_byterange,
            "total_segments": len(segs_out),
            "total_duration": round(sum(s["duration"] for s in segs_out), 2),
            "ad_count": len(ad_set),
            "ad_duration": round(sum(s["duration"] for s in segs_out if s["is_ad"]), 2),
            "ad_indices": sorted(ad_set),
            "groups": list(groups_map.values()),
            "segments": segs_out,
        }
    except Exception as e:
        return {"success": False, "error": str(e)}


def write_filtered_m3u8(ana: dict, excluded_indices: set, out_path: str) -> tuple:
    """
    将 analyze_m3u8_segments 解析结果剔除广告/指定分片后，写出带完整绝对地址与精确加密 IV 的本地 VOD m3u8，
    使 N_m3u8DL-RE.exe 可以全速原生并发下载去广告后的播放列表（避免退回低速纯 Python 引擎）。
    同时保留 #EXT-X-BYTERANGE、#EXT-X-MAP BYTERANGE 以及原播放列表查询鉴权参数。
    返回: (ok: bool, kept_count: int, skipped_count: int)
    """
    import math
    segs = list((ana or {}).get("segments") or [])
    if not segs:
        return False, 0, 0
    excl = {int(x) for x in (excluded_indices or ()) if int(x) > 0}
    kept = [s for s in segs if int(s.get("index") or 0) not in excl]
    if not kept:
        return False, 0, len(segs)

    playlist_url = (ana.get("playlist_url") or "").strip()
    pl_query = playlist_url.split("?", 1)[1] if "?" in playlist_url else ""

    def _with_pl_params(u: str) -> str:
        u = str(u or "").strip()
        if u and pl_query and "?" not in u and u.startswith(("http://", "https://")):
            return f"{u}?{pl_query}"
        return u

    has_br = bool(ana.get("has_byterange")) or any(bool(s.get("byterange")) for s in kept)
    max_dur = max([float(s.get("duration") or 0.0) for s in kept] + [1.0])
    target_dur = max(1, int(math.ceil(max_dur)))
    lines = [
        "#EXTM3U",
        f"#EXT-X-VERSION:{4 if has_br else 3}",
        f"#EXT-X-TARGETDURATION:{target_dur}",
        "#EXT-X-MEDIA-SEQUENCE:0",
        "#EXT-X-PLAYLIST-TYPE:VOD",
    ]
    map_url = _with_pl_params(ana.get("map_url") or "")
    map_br = (ana.get("map_byterange") or "").strip()
    if map_url:
        br_attr = f',BYTERANGE="{map_br}"' if map_br else ""
        lines.append(f'#EXT-X-MAP:URI="{map_url}"{br_attr}')

    prev_grp = None
    prev_key_tag = None
    for s in kept:
        cur_grp = s.get("group")
        if prev_grp is not None and cur_grp != prev_grp:
            lines.append("#EXT-X-DISCONTINUITY")
        cur_seq = int(s.get("seq") or 0)
        k_method = (s.get("key_method") or "").strip().upper()
        k_url = _with_pl_params(s.get("key_url") or "")
        k_iv = (s.get("key_iv") or "").strip()
        if not k_method or k_method == "NONE" or not k_url:
            key_tag = "#EXT-X-KEY:METHOD=NONE"
            if prev_key_tag and prev_key_tag != key_tag:
                lines.append(key_tag)
                prev_key_tag = key_tag
        else:
            # 无显式 IV 时，由于过滤了广告片且 #EXT-X-MEDIA-SEQUENCE 重置为 0，逐片写入原始 seq IV 确保 AES-128 解密 100% 精确
            iv_attr = f",IV={k_iv}" if k_iv else f",IV=0x{cur_seq:032x}"
            key_tag = f'#EXT-X-KEY:METHOD={k_method},URI="{k_url}"{iv_attr}'
            if key_tag != prev_key_tag:
                lines.append(key_tag)
                prev_key_tag = key_tag
        dur = float(s.get("duration") or 0.0)
        lines.append(f"#EXTINF:{dur:.3f},")
        seg_br = (s.get("byterange") or "").strip()
        if seg_br:
            lines.append(f"#EXT-X-BYTERANGE:{seg_br}")
        lines.append(_with_pl_params(s.get("url") or ""))
        prev_grp = cur_grp

    lines.append("#EXT-X-ENDLIST")
    try:
        os.makedirs(os.path.dirname(out_path), exist_ok=True)
        with open(out_path, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
        return True, len(kept), len(segs) - len(kept)
    except Exception:
        return False, 0, 0


def reexport_completed_task(task_data: dict, new_target_format: str = "", keep_source: bool = True, exclusions_changed: bool = False) -> dict:
    """
    对已完成任务在修改格式或删减广告片段后，重新导出一份新文件：
    - 若分片缓存仍在且需删减广告/指定片段，直接按新排除清单重混流导出并可选转格式；
    - 若仅变更目标格式且输出文件存在，调用 FFmpeg 重新导出为新文件；
    - 根据 keep_source 决定保留或删除原源文件；若缓存已清空且需删片，返回 need_redownload=True。
    """
    old_out = (task_data.get("output_file") or "").strip()
    fmt = (new_target_format or task_data.get("target_format") or "").strip().lower().lstrip(".")
    save_dir = (task_data.get("save_dir") or "").strip() or (os.path.dirname(old_out) if old_out else config.get("save_dir"))
    os.makedirs(save_dir, exist_ok=True)
    base_name = clean_filename(strip_segment_suffix(task_data.get("save_name") or task_data.get("title") or "video"))

    details = inspect_task_segment_details(task_data)
    cache_dir = details.get("cache_dir") or ""
    has_cache = bool(cache_dir and os.path.isdir(cache_dir) and details.get("downloaded_count", 0) > 0)

    if exclusions_changed and has_cache:
        excl = {int(x) for x in (task_data.get("excluded_segments") or []) if int(x) > 0}
        raw_m3u8_p = os.path.join(cache_dir, "raw.m3u8")
        if is_ad_filter_enabled(task_data) and os.path.isfile(raw_m3u8_p):
            ana = analyze_m3u8_segments(raw_m3u8_p, headers=task_data.get("headers") or {})
            if ana.get("success"):
                excl |= {int(x) for x in (ana.get("ad_indices") or [])}

        # 按文件名序号收集现存分片并剔除排除索引
        seg_files = []
        for fn in sorted(os.listdir(cache_dir)):
            low = fn.lower()
            if low.endswith((".ts", ".m4s")) and not low.startswith(("combined", "_")):
                nums = re.findall(r"\d+", fn)
                if nums:
                    raw_n = int(nums[-1])
                    idx1 = raw_n + 1 if details.get("indexing") == "0based" or "segment_00000" in low or os.path.exists(os.path.join(cache_dir, "segment_00000.ts")) else raw_n
                    if idx1 not in excl:
                        fp = os.path.join(cache_dir, fn)
                        if os.path.isfile(fp) and os.path.getsize(fp) > 0:
                            seg_files.append((idx1, fp))
        seg_files.sort(key=lambda x: x[0])
        if seg_files:
            tag = "_去广告" if excl else "_重导"
            ts_id = int(time.time()) % 10000
            cand_mp4 = os.path.join(save_dir, f"{base_name}{tag}_{ts_id}.mp4")
            seq = 1
            while os.path.exists(cand_mp4) or (old_out and os.path.abspath(cand_mp4) == os.path.abspath(old_out)):
                cand_mp4 = os.path.join(save_dir, f"{base_name}{tag}_{ts_id}_{seq}.mp4")
                seq += 1
            ok_merge, msg = merge_segments_to_mp4([p for _, p in seg_files], cand_mp4, work_dir=cache_dir)
            if ok_merge and os.path.isfile(cand_mp4) and os.path.getsize(cand_mp4) > 0:
                final_out = cand_mp4
                if fmt and fmt not in ("auto", "original", "mp4"):
                    final_out = convert_output_to_target_format(cand_mp4, fmt, del_src=True)
                if not keep_source and old_out and os.path.isfile(old_out) and os.path.abspath(old_out) != os.path.abspath(final_out):
                    try:
                        os.remove(old_out)
                    except Exception:
                        pass
                return {"success": True, "output_file": final_out, "format": fmt or "mp4", "need_redownload": False}
            return {"success": False, "error": msg or "分片重新封装失败", "need_redownload": False}

    if exclusions_changed and (".m3u8" in (task_data.get("url") or "").lower() or task_data.get("media_type") == "m3u8"):
        return {"success": False, "need_redownload": True, "old_output_file": old_out}

    if old_out and os.path.isfile(old_out) and fmt and fmt not in ("auto", "original"):
        cur_ext = os.path.splitext(old_out)[1].lower().lstrip(".")
        if cur_ext == fmt:
            # 同格式导出新副本（避开与原文件重名或冲突）
            ts_id = int(time.time()) % 10000
            dest = os.path.join(save_dir, f"{base_name}_export_{ts_id}.{fmt}")
            seq = 1
            while os.path.exists(dest) or os.path.abspath(dest) == os.path.abspath(old_out):
                dest = os.path.join(save_dir, f"{base_name}_export_{ts_id}_{seq}.{fmt}")
                seq += 1
            shutil.copy2(old_out, dest)
            if not keep_source:
                try:
                    os.remove(old_out)
                except Exception:
                    pass
            return {"success": True, "output_file": dest, "format": fmt, "need_redownload": False}
        converted = convert_output_to_target_format(old_out, fmt, del_src=(not keep_source))
        if converted and os.path.isfile(converted) and (os.path.abspath(converted) != os.path.abspath(old_out)):
            return {"success": True, "output_file": converted, "format": fmt, "need_redownload": False}
        return {"success": False, "error": "格式转换失败，请确认 FFmpeg 可用", "need_redownload": False}

    return {"success": False, "error": "未检测到需要重新导出的源文件或新格式", "need_redownload": False}


def preview_single_segment(seg_info: dict, headers: dict = None, proxy: str = "") -> dict:
    """下载并解密单个 M3U8 分片，转为临时 MP4 供用户点开确认是否为广告。"""
    import tempfile
    seg_url = (seg_info.get("url") or "").strip()
    if not seg_url:
        return {"success": False, "error": "缺少分片地址"}
    try:
        eff_proxy = proxy if proxy and proxy.lower() not in ("none", "direct", "system", "auto", "global") else None
        sess = get_requests_session(eff_proxy, pool_size=8)
        req_hdrs = {
            "User-Agent": (headers or {}).get("User-Agent") or "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36"
        }
        for k, v in (headers or {}).items():
            if v:
                req_hdrs[k] = v

        def _get_bytes(u):
            try:
                r = sess.get(u, headers=req_hdrs, timeout=12)
                if r.status_code in (200, 206):
                    return r.content
            except Exception:
                pass
            if sess.proxies:
                try:
                    ds = get_requests_session(None, pool_size=4)
                    r = ds.get(u, headers=req_hdrs, timeout=10)
                    if r.status_code in (200, 206):
                        return r.content
                except Exception:
                    pass
            return None

        raw = _get_bytes(seg_url)
        if not raw:
            return {"success": False, "error": "无法下载该分片内容（请检查代理或令牌）"}

        # 剥离 PNG 伪装头
        if raw[:8] == b"\x89PNG\r\n\x1a\n":
            iend = raw.find(b"IEND")
            if iend != -1 and iend + 8 < len(raw):
                raw = raw[iend + 8:]
        elif raw[:3] == b"\xff\xd8\xff" or raw[:4] == b"GIF8":
            lim = min(len(raw) - 377, 4096)
            for p in range(2, lim):
                if raw[p] == 0x47 and raw[p + 188] == 0x47 and raw[p + 376] == 0x47:
                    raw = raw[p:]
                    break

        k_method = (seg_info.get("key_method") or "").upper()
        k_url = (seg_info.get("key_url") or "").strip()
        k_iv = (seg_info.get("key_iv") or "").strip()
        if k_method and k_method != "NONE" and k_url:
            k_bytes = _get_bytes(k_url)
            if k_bytes and len(k_bytes) >= 16:
                iv = bytearray(16)
                if k_iv:
                    clean_iv = k_iv.lower().replace("0x", "").zfill(32)[:32]
                    iv = bytes.fromhex(clean_iv)
                else:
                    seq_n = int(seg_info.get("seq") or max(0, int(seg_info.get("index", 1)) - 1))
                    iv = seq_n.to_bytes(16, "big")
                key16 = k_bytes[:16]
                try:
                    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
                    dec = Cipher(algorithms.AES(key16), modes.CBC(iv)).decryptor()
                    aligned = len(raw) - (len(raw) % 16)
                    raw = dec.update(raw[:aligned]) + dec.finalize()
                except Exception:
                    try:
                        from Crypto.Cipher import AES
                        aligned = len(raw) - (len(raw) % 16)
                        raw = AES.new(key16, AES.MODE_CBC, iv).decrypt(raw[:aligned])
                    except Exception:
                        pass

        prev_dir = os.path.join(tempfile.gettempdir(), "starstream_seg_preview")
        os.makedirs(prev_dir, exist_ok=True)
        idx1 = int(seg_info.get("index") or 1)
        raw_ts = os.path.join(prev_dir, f"seg_{idx1}_{int(time.time())}.ts")
        map_url = (seg_info.get("map_url") or "").strip()
        init_bytes = _get_bytes(map_url) if map_url else b""
        with open(raw_ts, "wb") as f:
            if init_bytes:
                f.write(init_bytes)
            f.write(raw)

        ff = get_ffmpeg_path()
        out_mp4 = os.path.join(prev_dir, f"seg_{idx1}_{int(time.time())}.mp4")
        if ff and os.path.exists(ff):
            flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
            r = subprocess.run(
                [ff, "-y", "-i", raw_ts, "-c", "copy", "-movflags", "+faststart", out_mp4],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=flags, timeout=20
            )
            if r.returncode == 0 and os.path.exists(out_mp4) and os.path.getsize(out_mp4) > 256:
                try:
                    os.remove(raw_ts)
                except Exception:
                    pass
                return {"success": True, "file_path": out_mp4}
        return {"success": True, "file_path": raw_ts}
    except Exception as e:
        return {"success": False, "error": str(e)}


def inspect_task_segment_details(task_data: dict) -> dict:
    """汇总任务在临时分片目录中的分片进度、已下载数与未下载/缺失分片详情。"""
    url = (task_data.get("url") or "").strip()
    save_name = clean_filename(task_data.get("save_name") or task_data.get("title") or "video")
    tmp_dir = (task_data.get("tmp_dir") or "").strip()
    if not tmp_dir or not os.path.isdir(tmp_dir):
        tmp_dir = resolve_video_segment_folder(
            url=url,
            title=save_name,
            temp_root=get_temp_segments_dir(),
            explicit_folder=(task_data.get("target_folder") or "").strip(),
        )
    gaps = inspect_segment_folder_gaps(tmp_dir) if tmp_dir and os.path.isdir(tmp_dir) else {
        "total_segments": 0, "present_count": 0, "missing_indices": [], "missing_ranges": ""
    }
    return {
        "cache_dir": tmp_dir,
        "total_segments": gaps.get("total_segments", 0),
        "downloaded_count": gaps.get("present_count", 0),
        "missing_indices": gaps.get("missing_indices", []),
        "missing_ranges": gaps.get("missing_ranges", "") or (task_data.get("missing_segments_str") or ""),
        "excluded_segments": sorted({int(x) for x in (task_data.get("excluded_segments") or []) if int(x) > 0}),
    }


def refresh_task_credentials(task_data, proxy=None, on_log=None, force=False):
    """
    智能刷新流媒体凭证与会话 Cookie (严格跟随爬取该视频的真实浏览器特征与最新凭证)
    1. 动态对齐爬取浏览器（Edge / Chrome）的真实 User-Agent 与 Sec-CH-UA 客户端指纹
    2. 从浏览器扩展实时凭证池直接拉取目标域名最新的登录凭证与会话 Cookie
    3. 请求来源页 (Referer / pageUrl) 与原始清单获取重定向后携带的全新 Token/签名参数
    """
    if not force and not is_token_refresh_enabled(task_data):
        if on_log:
            on_log("[令牌刷新] 当前任务或全局已关闭自动令牌刷新，跳过自动续期")
        return False

    url = task_data.get("url", "")
    headers = dict(task_data.get("headers", {}))
    ref = task_data.get("referer") or task_data.get("pageUrl") or headers.get("Referer") or ""
    
    # 动态跟随爬取视频的浏览器特征，严禁写死单个固定 Chrome 版本
    browser_name = task_data.get("browser_name") or ""
    user_agent = task_data.get("user_agent") or headers.get("User-Agent") or ""
    if not user_agent:
        if browser_name == "Edge":
            user_agent = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36 Edg/131.0.0.0"
        else:
            user_agent = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"

    is_edge = "Edg/" in user_agent or browser_name == "Edge"
    ch_ua = '"Microsoft Edge";v="131", "Chromium";v="131", "Not_A Brand";v="24"' if is_edge else '"Google Chrome";v="131", "Chromium";v="131", "Not_A Brand";v="24"'

    proxies = None
    if proxy and proxy.lower() not in ["none", "direct", "system"]:
        proxies = {"http": proxy, "https": proxy}
    
    session = get_requests_session(proxy, pool_size=16)
    req_headers = {
        "User-Agent": user_agent,
        "Accept": "*/*",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        "sec-ch-ua": ch_ua,
        "sec-ch-ua-mobile": "?0",
        "sec-ch-ua-platform": '"Windows"'
    }

    # B站等主流平台严格校验 Referer 与 Origin（含 MCDN/PCDN 域名）
    if any(d in url.lower() for d in ["bilivideo.com", "bilivideo.cn", "bilibili.com", "hdslb.com", "mountaintoys.cn", "szbdyd.com", "/upgcxcode/"]):
        if not ref or not ref.startswith("http"):
            ref = "https://www.bilibili.com/"
        req_headers["Referer"] = ref
        req_headers["Origin"] = "https://www.bilibili.com"
    elif ref:
        req_headers["Referer"] = ref
        if headers.get("Origin"):
            req_headers["Origin"] = headers.get("Origin")

    if headers.get("Cookie"):
        req_headers["Cookie"] = headers.get("Cookie")

    refreshed_items = []

    # 步骤 0: 优先从浏览器扩展实时凭证池同步目标域名的最新 Cookie (跟随爬取浏览器)
    try:
        from .server import get_cached_browser_credentials, request_browser_token_refresh
        dom = ""
        if ref:
            dom = urlparse(ref).hostname or ""
        elif url:
            dom = urlparse(url).hostname or ""
        if dom:
            request_browser_token_refresh(dom)
            cached = get_cached_browser_credentials(dom)
            if cached and cached.get("cookie"):
                b_cookie = cached["cookie"]
                headers["Cookie"] = b_cookie
                task_data.setdefault("headers", {})["Cookie"] = b_cookie
                req_headers["Cookie"] = b_cookie
                refreshed_items.append(f"浏览器({cached.get('browserName') or 'Browser'})实时Cookie")
                if cached.get("userAgent"):
                    headers["User-Agent"] = cached["userAgent"]
                    task_data["user_agent"] = cached["userAgent"]
                    req_headers["User-Agent"] = cached["userAgent"]
    except Exception:
        pass
    
    # 步骤 1: 访问源页面拉取最新 Set-Cookie
    if ref and not is_loopback_url(ref):
        try:
            r_page = session.get(ref, headers=req_headers, proxies=proxies, timeout=5, verify=False)
            if r_page.cookies:
                cookie_dict = session.cookies.get_dict()
                old_cookie_str = headers.get("Cookie", "")
                old_cookies = {}
                for part in old_cookie_str.split(";"):
                    if "=" in part:
                        k, v = part.strip().split("=", 1)
                        old_cookies[k.strip()] = v.strip()
                old_cookies.update(cookie_dict)
                new_cookie_str = "; ".join(f"{k}={v}" for k, v in old_cookies.items())
                headers["Cookie"] = new_cookie_str
                task_data.setdefault("headers", {})["Cookie"] = new_cookie_str
                refreshed_items.append("源站会话 Cookie")
        except Exception:
            pass

    # 步骤 2: 重新请求主 M3U8 地址，获取更新后的 CDN 签名 URL 或重定向 Token（直链 M4S/MP4 仅作 1 字节 Range 探测，绝不拉取整片）
    if url and not is_loopback_url(url) and (".m3u8" in url.lower() or ".mpd" in url.lower()):
        try:
            with session.get(url, headers=req_headers, proxies=proxies, timeout=6, allow_redirects=True, stream=True, verify=False) as r_url:
                if r_url.url and r_url.url != url:
                    task_data["url"] = r_url.url
                    refreshed_items.append("最新 Token 重定向地址")
                if r_url.cookies:
                    cookie_dict = r_url.cookies.get_dict()
                    old_cookie_str = headers.get("Cookie", "")
                    old_cookies = {}
                    for part in old_cookie_str.split(";"):
                        if "=" in part:
                            k, v = part.strip().split("=", 1)
                            old_cookies[k.strip()] = v.strip()
                    old_cookies.update(cookie_dict)
                    new_cookie_str = "; ".join(f"{k}={v}" for k, v in old_cookies.items())
                    headers["Cookie"] = new_cookie_str
                    task_data.setdefault("headers", {})["Cookie"] = new_cookie_str
                    if "源站会话 Cookie" not in refreshed_items:
                        refreshed_items.append("CDN 节点 Cookie")
        except Exception:
            pass

    if refreshed_items and on_log:
        on_log(f"[凭证智能刷新] 已跟随爬取浏览器成功更新: {' + '.join(refreshed_items)}")
    return bool(refreshed_items)


class StreamDownloadTask:
    def __init__(self, task_data, on_progress=None, on_log=None, on_finished=None):
        self.task_data = task_data
        self.on_progress = on_progress  # cb(percent, speed_str, eta_str, downloaded_bytes, total_bytes)
        self.on_log = on_log            # cb(line)
        self.on_finished = on_finished  # cb(success, message, output_file)
        
        self.process = None
        self._proc_lock = threading.Lock()
        self._active_curl_procs = set()
        self._is_cancelled = False
        self._is_paused = False
        self._thread = None
        self.output_file = ""
        self._throttle_break_count = 0
        self._last_throttle_break_time = 0.0
        self._manual_throttle_break_requested = False
        self._skip_append_params = False
        self._rate_limit_retried = False
        self._duration_repair_attempted = False
        self._last_had_429 = False
        self._proxy_fallback_tried = False
        self._cli_retry_depth = 0

    def _kill_proc(self, proc):
        if not proc:
            return
        try:
            if os.name == 'nt':
                subprocess.run(
                    ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                    timeout=4,
                )
            else:
                proc.terminate()
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass

    def trigger_throttle_break(self):
        """外部主动触发打破限速与刷新凭证（非阻塞，避免卡住 UI 线程）"""
        self._manual_throttle_break_requested = True
        with self._proc_lock:
            proc = self.process
        if proc:
            threading.Thread(target=self._kill_proc, args=(proc,), daemon=True).start()

    def start(self):
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def pause(self):
        """暂停任务：终止当前进程但严格保留已下载分片，以便继续续传"""
        self._is_paused = True
        self.cancel(sync=False)

    def cancel(self, sync=False):
        """取消任务：默认非阻塞后台终止子进程，不跨线程关闭 stdout 管道（防止 Windows 下与 read() 死锁导致 UI 未响应）"""
        self._is_cancelled = True
        with self._proc_lock:
            proc = self.process
            curls = list(self._active_curl_procs)
            self._active_curl_procs.clear()
        if proc or curls:
            def _bg_kill():
                self._kill_proc(proc)
                for cp in curls:
                    self._kill_proc(cp)
            if sync:
                _bg_kill()
            else:
                threading.Thread(target=_bg_kill, daemon=True).start()

    def _run(self):
        # 若指定了分片下载区间、要求仅下载分片不合并、补充指定目录或要求转码 MP4，交由原生流媒体引擎精准处理
        if (
            self.task_data.get("segment_start")
            or self.task_data.get("segment_end")
            or self.task_data.get("transcode_mp4")
            or self.task_data.get("segments_only")
            or self.task_data.get("auto_merge") is False
            or self.task_data.get("target_folder")
        ):
            if self.on_log:
                self.on_log("[精准分片引擎] 检测到指定分片区间/仅分片/补全或转码配置，启用星流原生引擎执行...")
            self._run_internal_python()
            return

        # 优先使用 N_m3u8DL-RE
        engine_type = self.task_data.get("engine", config.get("stream_engine", "RE"))
        re_path = config.get("re_cli_path", "")
        v3_path = config.get("v3_cli_path", "")

        used_cli = ""
        if engine_type == "RE" and re_path and os.path.exists(re_path):
            used_cli = re_path
        elif engine_type == "V3" and v3_path and os.path.exists(v3_path):
            used_cli = v3_path
        elif re_path and os.path.exists(re_path):
            used_cli = re_path
        elif v3_path and os.path.exists(v3_path):
            used_cli = v3_path
        
        # 若此前记录失效，实时动态搜寻全盘与常用路径
        if not used_cli:
            found_exe, found_type = find_nm3u8dl(prefer="RE" if engine_type == "RE" else "V3")
            if found_exe and os.path.exists(found_exe):
                used_cli = found_exe
                if found_type == "RE":
                    config.set("re_cli_path", found_exe)
                else:
                    config.set("v3_cli_path", found_exe)

        # 仅在仅分片模式/禁止合并/显式强制内置引擎时跳过 CLI；
        # 去广告与手动删片/区间下载优先生成干净本地 filtered.m3u8 交给 N_m3u8DL-RE 全速并发下载！
        has_exclusions = bool(self.task_data.get("excluded_segments"))
        has_seg_range = bool(self.task_data.get("segment_start") or self.task_data.get("segment_end"))
        if used_cli and (
            bool(self.task_data.get("segments_only"))
            or (self.task_data.get("auto_merge") is False)
            or has_seg_range
            or bool(self.task_data.get("force_internal_engine"))
        ):
            used_cli = ""

        self._filtered_m3u8_path = ""
        url_lower = (self.task_data.get("url") or "").lower()
        need_m3u8_filter = (
            used_cli
            and "RE" in os.path.basename(used_cli).upper()
            and ".m3u8" in url_lower
            and (has_exclusions or is_ad_filter_enabled(self.task_data))
        )
        if need_m3u8_filter:
            try:
                pre_ana = analyze_m3u8_segments(
                    self.task_data.get("url"),
                    headers=self.task_data.get("headers"),
                    proxy=self.task_data.get("proxy", ""),
                    task_data=self.task_data,
                )
                if pre_ana.get("success"):
                    excl_set = {int(x) for x in (self.task_data.get("excluded_segments") or []) if int(x) > 0}
                    if is_ad_filter_enabled(self.task_data):
                        excl_set |= {int(x) for x in (pre_ana.get("ad_indices") or []) if int(x) > 0}
                    if excl_set:
                        save_name_tmp = re.sub(r'[\\/*?:"<>|]', '_', (self.task_data.get("save_name") or "video")).strip()
                        tmp_dir_pre = resolve_video_segment_folder(
                            url=self.task_data.get("url"),
                            title=save_name_tmp,
                            temp_root=get_temp_segments_dir(),
                            explicit_folder=(self.task_data.get("target_folder") or "").strip(),
                        )
                        filt_path = os.path.join(tmp_dir_pre, "filtered.m3u8")
                        ok_f, kept_cnt, skip_cnt = write_filtered_m3u8(pre_ana, excl_set, filt_path)
                        if ok_f and kept_cnt > 0 and skip_cnt > 0:
                            self._filtered_m3u8_path = filt_path
                            if self.on_log:
                                self.on_log(
                                    f"[极速去广告] 识别并过滤 {skip_cnt} 个广告/排除分片（保留 {kept_cnt} 片），继续由 N_m3u8DL-RE 全速并发下载..."
                                )
            except Exception:
                pass
        elif used_cli and has_exclusions:
            used_cli = ""

        if used_cli:
            self._run_cli(used_cli)
        else:
            if self.on_log and not (has_exclusions or has_seg_range):
                self.on_log("[提示] 启动内置星流 M3U8 流媒体引擎（支持智能去广告、逐片密钥与断点补全）...")
            self._run_internal_python()

    def _run_cli(self, cli_path):
        is_re = "RE" in os.path.basename(cli_path).upper()
        save_dir = self.task_data.get("save_dir") or config.get("save_dir")
        save_name = self.task_data.get("save_name") or "video"
        # 过滤非法字符
        save_name = re.sub(r'[\\/*?:"<>|]', '_', save_name).strip()
        url = self.task_data.get("url")

        # 确保下载输出目录与分片缓存专用目录均存在
        os.makedirs(save_dir, exist_ok=True)
        temp_segments_dir = get_temp_segments_dir()
        os.makedirs(temp_segments_dir, exist_ok=True)
        self.output_file = os.path.join(save_dir, f"{save_name}.mp4")

        # 代理检测与自适应防断自愈机制
        from urllib.parse import urlparse
        from .config import detect_system_proxy, normalize_proxy_url
        task_p = (self.task_data.get("proxy") or "").strip()
        proxy = ""
        if task_p.upper() in ["DIRECT", "NONE"]:
            proxy = ""
        elif task_p.upper() in ["SYSTEM", "__SYSTEM__"]:
            sys_p = detect_system_proxy()
            proxy = sys_p if sys_p else ""
        elif task_p.upper() in ["AUTO", "DEFAULT", "GLOBAL", ""] or not task_p:
            proxy = config.get_effective_proxy(validate=True)
            if not proxy:
                proxy = detect_system_proxy()
        else:
            proxy = normalize_proxy_url(task_p)

        # 本机/局域网回环目标强制直连：避免把 127.0.0.1 流量塞进外部代理导致必然失败
        if proxy and is_loopback_url(url):
            if self.on_log:
                self.on_log("[代理策略] 目标为本机地址，已强制直连（忽略代理设置）")
            proxy = ""
        elif proxy and should_bypass_proxy(url):
            if self.on_log:
                self.on_log("[智能分流] 目标为国内高速 CDN 节点，已自动切换极速直连模式（规避海外代理拦截与 IP 绑定报错）")
            proxy = ""
        elif proxy and config.get("proxy_mode", "none") != "manual" and task_p.upper() in ("SYSTEM", "__SYSTEM__", "AUTO", "DEFAULT", "GLOBAL", ""):
            _req_h = {k: v for k, v in (self.task_data.get("headers") or {}).items() if v}
            _direct_ok = False
            with requests.Session() as _ds:
                _ds.trust_env = False
                try:
                    _pr = _ds.head(url, headers=_req_h, allow_redirects=True, timeout=1.5)
                    if _pr.status_code < 500:
                        _direct_ok = True
                except Exception:
                    # 部分国内 CDN 会丢弃 HEAD 请求，补充 1 字节 Range GET 快速探测，避免误走慢速代理
                    try:
                        _gh = dict(_req_h)
                        _gh["Range"] = "bytes=0-0"
                        with _ds.get(url, headers=_gh, stream=True, timeout=1.5) as _gr:
                            if _gr.status_code < 500:
                                _direct_ok = True
                    except Exception:
                        pass
            if _direct_ok:
                if self.on_log:
                    self.on_log("[极速直连] 探测到当前视频直连畅通，跳过本地代理限速节点并启用全速下载")
                proxy = ""

        # 严格过滤与探活：若指定的代理无法连通（如端口已关闭或配置过时），自动秒级探测本机在线代理兜底！
        if proxy and proxy.lower() not in ["none", "direct", "system"]:
            is_alive, check_msg = is_proxy_alive(proxy, timeout=0.5)
            if not is_alive:
                if self.on_log:
                    self.on_log(f"[代理探活警告] 当前配置代理 ({proxy}) 无法连通 ({check_msg})！正在自动搜寻可用代理...")
                actives = detect_local_active_proxies()
                if actives:
                    proxy = actives[0]["url"]
                    if self.on_log:
                        self.on_log(f"[代理智能切换] 已自动切换为活跃在线代理: {proxy} ({actives[0]['name']})")
                else:
                    sys_p = detect_system_proxy()
                    if sys_p and is_proxy_alive(sys_p, timeout=0.5)[0]:
                        proxy = sys_p
                        if self.on_log:
                            self.on_log(f"[代理智能切换] 自动切换为有效系统代理: {proxy}")
                    else:
                        if self.on_log:
                            self.on_log(f"[代理降级提示] 未发现其它活跃代理，尝试直连拉取...")
                        proxy = ""

        cli_input = self._filtered_m3u8_path if (is_re and getattr(self, "_filtered_m3u8_path", "") and os.path.isfile(self._filtered_m3u8_path)) else url
        cmd = [cli_path, cli_input]

        # 关联 ffmpeg 与准备同一视频统一的分片临时目录
        ffmpeg_exe = get_ffmpeg_path()
        task_id = self.task_data.get("id") or str(int(time.time()))
        task_tmp_dir = resolve_video_segment_folder(
            url=url,
            title=save_name,
            temp_root=temp_segments_dir,
            explicit_folder=(self.task_data.get("target_folder") or "").strip(),
        )
        os.makedirs(task_tmp_dir, exist_ok=True)
        self.task_data["tmp_dir"] = task_tmp_dir

        # 清理此前失败留下的 0 字节或破损同名输出文件，防止后台 FFmpeg 陷入等待覆盖提示卡死
        for tc in [os.path.join(save_dir, f"{save_name}.mp4"), os.path.join(save_dir, f"{save_name}.mkv"), os.path.join(save_dir, f"{save_name}.ts")]:
            if os.path.exists(tc):
                try:
                    if os.path.getsize(tc) < 1024 * 1024:
                        os.remove(tc)
                except Exception:
                    pass

        if is_re:
            cmd.extend(["--save-dir", save_dir])
            cmd.extend(["--save-name", save_name])
            # 将分片临时文件收拢存放到专用的单任务独立临时目录，避免根目录被多任务占用竞争
            cmd.extend(["--tmp-dir", task_tmp_dir])
            # 必须始终强制传递 --auto-select，彻底防止非控制台环境下因交互提示而崩溃
            cmd.append("--auto-select")
            cmd.append("--no-ansi-color")
            # 关键：仅当直接拉取远程 M3U8 时附加 --append-url-params；本地 filtered.m3u8 内已是完整分片地址，不再重复附加
            if not self._skip_append_params and cli_input == url:
                cmd.append("--append-url-params")
            retry_cnt = "12" if self._rate_limit_retried else "8"
            req_timeout = "25" if self._rate_limit_retried else "15"
            cmd.extend(["--download-retry-count", retry_cnt])
            cmd.extend(["--http-request-timeout", req_timeout])

            if not self.task_data.get("del_after_done", config.get("del_tmp_files", True)):
                cmd.extend(["--del-after-done", "false"])

            if ffmpeg_exe:
                cmd.extend(["--ffmpeg-binary-path", ffmpeg_exe])
            
            raw_thread = self.task_data.get("thread_count", config.get("max_threads_per_task", 8))
            try:
                tc_int = int(raw_thread)
            except Exception:
                tc_int = 8
            if self._rate_limit_retried:
                tc_int = min(tc_int, 2)
                if self.on_log:
                    self.on_log(f"[防限流调优] 已将并发线程降为 {tc_int} 并延长重试次数至 {retry_cnt} 次，避免触发 CDN 429 频率封锁")
            elif proxy and tc_int > 16:
                tc_int = 16
                if self.on_log:
                    self.on_log(f"[并发调优] 代理链路下将并发收敛至 {tc_int} 线程，避免代理拥塞导致限速及影响其他软件网速")
            elif self._throttle_break_count >= 2 and getattr(self, "_last_had_429", False) and tc_int > 16:
                tc_int = 16
                if self.on_log:
                    self.on_log(f"[并发调优] 检测到频繁 429 流控限制，自适应调整并发线程为 {tc_int} 以规避 CDN 频次封锁")
            cmd.extend(["--thread-count", str(tc_int)])

            # 全局下载限速 (KB/s) 支持：按并发上限均分给 N_m3u8DL-RE，避免占满宽带影响其他软件
            try:
                global_limit_kbps = int(config.get("speed_limit_kbps", 0) or 0)
            except Exception:
                global_limit_kbps = 0
            if global_limit_kbps > 0:
                try:
                    conc_div = max(1, int(config.get("max_concurrent_tasks", 1) or 1))
                except Exception:
                    conc_div = 1
                per_task_kbps = max(128, int(global_limit_kbps / conc_div))
                cmd.extend(["-R", f"{per_task_kbps}K"])
                if self.on_log:
                    self.on_log(f"[带宽限速] 已启用全局限速 {global_limit_kbps} KB/s（当前任务分配 {per_task_kbps} KB/s）")

            # 请求头与防盗链智能修补
            headers = dict(self.task_data.get("headers", {}))
            if not headers.get("Referer"):
                ref = self.task_data.get("referer") or self.task_data.get("pageUrl")
                if ref:
                    headers["Referer"] = ref
                elif "cdnplay.mom" in url:
                    headers["Referer"] = "https://huangguo01.net/"

            if headers.get("Referer") and not headers.get("Origin"):
                try:
                    ref_parsed = urlparse(headers["Referer"])
                    if ref_parsed.scheme and ref_parsed.netloc:
                        headers["Origin"] = f"{ref_parsed.scheme}://{ref_parsed.netloc}"
                except Exception:
                    pass

            if not headers.get("User-Agent"):
                headers["User-Agent"] = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"

            for k, v in headers.items():
                if v and str(v).strip():
                    cmd.extend(["-H", f"{k}: {str(v).strip()}"])

            # 严格安全校验：只有格式规范的 URL (http/https/socks4/socks5) 才允许传入 --custom-proxy
            valid_proxy_schemes = ("http://", "https://", "socks5://", "socks4://", "socks4a://")
            if proxy and proxy.lower().startswith(valid_proxy_schemes):
                cmd.extend(["--custom-proxy", proxy])
            else:
                # 关键：没有可用代理时必须显式禁用系统代理，否则下载器会继承失效的系统代理导致全部 502
                cmd.extend(["--use-system-proxy", "false"])

            # 针对无 #EXT-X-ENDLIST 的 HLS 流（如特定流媒体站点），按点播方式下载，避免误入直播死循环或崩溃
            cmd.append("--live-perform-as-vod")

            if config.get("auto_convert_mp4", True):
                cmd.extend(["-M", "format=mp4"])

            base_url = self.task_data.get("baseUrl")
            if base_url:
                cmd.extend(["--base-url", base_url])
        else:
            # V3 命令行语法
            cmd.extend(["--workDir", save_dir])
            cmd.extend(["--saveName", save_name])
            cmd.extend(["--tmpDir", task_tmp_dir])
            if self.task_data.get("del_after_done", config.get("del_tmp_files", True)):
                cmd.append("--enableDelAfterDone")
            
            headers = dict(self.task_data.get("headers", {}))
            if not headers.get("Referer"):
                ref = self.task_data.get("referer") or self.task_data.get("pageUrl")
                if ref:
                    headers["Referer"] = ref
            if not headers.get("User-Agent"):
                headers["User-Agent"] = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
            header_strs = [f"{k}:{str(v).strip()}" for k, v in headers.items() if v and str(v).strip()]
            if header_strs:
                cmd.extend(["--headers", "|".join(header_strs)])

            valid_proxy_schemes = ("http://", "https://", "socks5://", "socks4://", "socks4a://")
            if proxy and proxy.lower().startswith(valid_proxy_schemes):
                cmd.extend(["--proxyAddress", proxy])

        if self.on_log:
            self.on_log(f"启动下载引擎: {'N_m3u8DL-RE' if is_re else 'N_m3u8DL-CLI'}")
            self.on_log(f"分片存储目录: {task_tmp_dir}")
            self.on_log("命令: " + " ".join(f'"{c}"' if " " in c else c for c in cmd))

        creationflags = 0
        if os.name == "nt":
            creationflags = subprocess.CREATE_NO_WINDOW

        try:
            # 注意: 工作目录 cwd 必须设为 save_dir，绝对不能设为 task_tmp_dir 或 temp_segments_dir！
            # 否则 Windows 会锁定当前工作目录句柄，导致下载完成时下载器 SafeDeleteDir 抛出 IOException (being used by another process)
            if self._is_cancelled:
                if self.on_finished:
                    self.on_finished(False, "任务已手动取消", "")
                return
            proc_tmp = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
                cwd=save_dir,
                text=True,
                encoding="utf-8",
                errors="ignore",
                bufsize=1,
                creationflags=creationflags
            )
            with self._proc_lock:
                if self._is_cancelled:
                    self._kill_proc(proc_tmp)
                    if self.on_finished:
                        self.on_finished(False, "任务已手动取消", "")
                    return
                self.process = proc_tmp

            ansi_pattern = re.compile(r'\x1b\[[0-9;]*[a-zA-Z]')
            
            # 头部: 匹配已完成分片数/总分片数与进度百分比
            re_head = re.compile(r"(\d+)\s*/\s*(\d+)\s+([\d\.]+)%", re.I)

            # 实时下载速度: 必须包含明确的速率单位 (/s, ps, bps)，绝不能将纯文件大小误识别为速度
            re_spd = re.compile(r"([-\d\.]+\s*(?:[KMGTPkmgtp]?[iI]?[bB](?:/s|ps)|kbps|mbps|gbps|bps))", re.I)

            # 已下载文件大小: 匹配 1.60GB, 1.95GB, 500MB 等纯大小格式，且不带 /s 或 ps 或 bps
            re_sz = re.compile(r"\b(\d+(?:\.\d+)?\s*(?:[KMGTPkmgtp]?[iI]?B))\b(?!\s*(?:/s|ps|bps))", re.I)

            # 剩余时间: 必须为合法的 HH:MM:SS 或 MM:SS 时间格式
            re_eta = re.compile(r"((?:\d{1,2}:)?\d{1,2}:\d{2}|--:--:--)")

            pct_pattern = re.compile(r"(\d+(?:\.\d+)?)%")
            spd_pattern = re.compile(r"([\d\.]+\s*(?:[KMGTPkmgtp]?[iI]?[bB](?:/s|ps)|kbps|mbps|gbps|bps))", re.I)

            def clean_speed_str(raw):
                if not raw:
                    return ""
                s = raw.lstrip("-").strip()
                # 严密检查: 必须含有 /s, ps 或 bps，否则绝非下载速率！
                if not re.search(r'(?:/s|ps|bps)', s, re.I):
                    return ""
                # 先匹配比特率单位 (kbps/Mbps/Gbps/bps)，再匹配字节率单位，防止 re.I 将 Mbps 误显示为 MB/s
                m3 = re.match(r"^([\d\.]+)\s*(kbps|mbps|gbps|bps)$", s, re.I)
                if m3:
                    val = float(m3.group(1))
                    unit = m3.group(2).lower()
                    if unit == "kbps":
                        b_val = val / 8 * 1024
                    elif unit == "mbps":
                        b_val = val / 8 * 1024 * 1024
                    elif unit == "gbps":
                        b_val = val / 8 * 1024 * 1024 * 1024
                    else:
                        b_val = val / 8
                    return f"{format_size(b_val)}/s"
                m = re.match(r"^([\d\.]+)\s*([KMGkmg]?B)ps$", s, re.I)
                if m:
                    return f"{m.group(1)} {m.group(2).upper()}/s"
                m2 = re.match(r"^([\d\.]+)\s*([KMGkmg]?B)/s$", s, re.I)
                if m2:
                    return f"{m2.group(1)} {m2.group(2).upper()}/s"
                return s

            def parse_speed_to_bps(raw):
                if not raw:
                    return 0
                s = raw.lstrip("-").strip()
                if not re.search(r'(?:/s|ps|bps)', s, re.I):
                    return 0
                # 先匹配比特率单位 (kbps/Mbps/Gbps/bps)，再匹配字节率单位 (KB/s/MB/s/GB/s)，防止 re.I 将 Mbps 误放大 8 倍
                m2 = re.match(r"^([\d\.]+)\s*(kbps|mbps|gbps|bps)$", s, re.I)
                if m2:
                    val = float(m2.group(1))
                    unit = m2.group(2).lower()
                    if unit == "kbps":
                        return int(val / 8 * 1024)
                    elif unit == "mbps":
                        return int(val / 8 * 1024 * 1024)
                    elif unit == "gbps":
                        return int(val / 8 * 1024 * 1024 * 1024)
                    else:
                        return int(val / 8)
                m = re.match(r"^([\d\.]+)\s*([KMGkmg]?)(?:i?[Bb])(?:/s|ps)$", s, re.I)
                if m:
                    val = float(m.group(1))
                    unit = m.group(2).upper()
                    factors = {"": 1, "K": 1024, "M": 1024**2, "G": 1024**3}
                    return int(val * factors.get(unit, 1))
                return 0

            def parse_size_to_bytes(s):
                if not s:
                    return 0
                m = re.match(r"^([\d\.]+)\s*([KMGTkmgt]?i?B)$", s.strip(), re.I)
                if not m:
                    return 0
                val = float(m.group(1))
                unit = m.group(2).upper()
                factors = {
                    "B": 1, "KB": 1024, "MB": 1024**2, "GB": 1024**3, "TB": 1024**4,
                    "KIB": 1024, "MIB": 1024**2, "GIB": 1024**3
                }
                return int(val * factors.get(unit, 1))

            def clean_eta_str(raw):
                if not raw or raw == "--:--:--":
                    return ""
                s = raw.strip()
                if ":" in s:
                    parts = s.split(":")
                    if len(parts) == 2:
                        return f"00:{int(parts[0]):02d}:{int(parts[1]):02d}"
                    elif len(parts) == 3:
                        return f"{int(parts[0]):02d}:{int(parts[1]):02d}:{int(parts[2]):02d}"
                return ""

            buffer = ""
            recent_lines = []
            last_log_time = 0
            last_logged_pct = -1.0
            last_sample_time = time.time()
            last_disk_bytes = 0
            cur_bytes = 0
            total_est_bytes = 0
            cur_parts = 0
            tot_parts = 0
            percent = 0.0
            smooth_bps = 0.0
            peak_bps = 0.0
            cli_start_time = time.time()
            last_refresh_log_time = 0.0
            low_speed_start_time = 0.0
            throttle_break_triggered = False
            speed_str = ""
            eta_str = ""
            proxy_err_count = 0
            last_proxy_err_time = 0.0
            dead_proxy_detected = False
            rate_limit_hits = 0
            cli_explicit_fail = False
            cli_saw_mux_or_done = False

            while True:
                if self._is_cancelled:
                    break
                chunk = self.process.stdout.read(64)
                if not chunk:
                    if buffer.strip() and self.on_log:
                        tail_line = ansi_pattern.sub('', buffer).strip()
                        if tail_line:
                            self.on_log(tail_line)
                            recent_lines.append(tail_line)
                    break
                buffer += chunk

                # 关键: 按 \r 和 \n 分割完整行，未收尾的片段留在 buffer 中，绝不发生中途截断
                last_delim = max(buffer.rfind('\r'), buffer.rfind('\n'))
                if last_delim == -1:
                    if len(buffer) > 4096:
                        lines_to_proc = [buffer]
                        buffer = ""
                    else:
                        continue
                else:
                    complete_block = buffer[:last_delim + 1]
                    buffer = buffer[last_delim + 1:]
                    lines_to_proc = re.split(r'[\r\n]+', complete_block)

                for raw_line in lines_to_proc:
                    line = ansi_pattern.sub('', raw_line).strip()
                    if not line:
                        continue

                    if "429" in line and ("Too Many Requests" in line or "Response status code" in line or "HTTP" in line):
                        rate_limit_hits += 1
                        self._last_had_429 = True
                    if "ERROR: Failed" in line or "分片数量校验不通过" in line or "TaskFailed" in line:
                        cli_explicit_fail = True
                    if any(k in line for k in ("Muxing", "Cleaning files", "二进制合并", "Done")):
                        cli_saw_mux_or_done = True

                    # 实时监测代理是否挂死 (如端口断开、积极拒绝等)
                    if proxy and any(k in line for k in ["积极拒绝", "无法连接", "Connection refused", "proxy connection failed", "Proxy error", "is not reachable"]):
                        now_t = time.time()
                        if now_t - last_proxy_err_time < 12.0:
                            proxy_err_count += 1
                        else:
                            proxy_err_count = 1
                        last_proxy_err_time = now_t

                        if proxy_err_count >= 4:
                            dead_proxy_detected = True
                            if self.on_log:
                                self.on_log(f"[代理故障中断] 检测到代理 ({proxy}) 频繁拒绝连接或离线！立即终止当前重试，自动转移可用节点...")
                            try:
                                self.process.kill()
                            except Exception:
                                pass
                            break

                    # 优先检测是否为分片进度行
                    m_head = re_head.search(line)
                    if m_head:
                        cur_parts = int(m_head.group(1))
                        tot_parts = int(m_head.group(2))
                        percent = float(m_head.group(3))
                        tail = line[m_head.end():]

                        m_sz = re_sz.search(tail)
                        m_spd = re_spd.search(tail)
                        m_eta = re_eta.search(tail)

                        raw_sz = (m_sz.group(1) or "").strip() if m_sz else ""
                        raw_sp = (m_spd.group(1) or "").strip() if m_spd else ""
                        raw_eta = (m_eta.group(1) or "").strip() if m_eta else ""

                        # 1. 解析已下载文件大小 (如 1.60GB)，绝不误判为速度
                        if raw_sz:
                            sz_val = parse_size_to_bytes(raw_sz)
                            if sz_val > 0:
                                cur_bytes = max(cur_bytes, sz_val)

                        # 2. 解析下载器上报的真实瞬时速度 (必须包含明确速率分母 /s, ps, bps)
                        re_bps = parse_speed_to_bps(raw_sp)
                        if re_bps > 0:
                            if smooth_bps <= 0:
                                smooth_bps = float(re_bps)
                            else:
                                smooth_bps = 0.7 * re_bps + 0.3 * smooth_bps

                        # 3. 采样物理分片缓存目录
                        now = time.time()
                        dt = now - last_sample_time
                        if dt >= 0.8:
                            disk_sz = 0
                            try:
                                if os.path.exists(task_tmp_dir):
                                    with os.scandir(task_tmp_dir) as entries:
                                        disk_sz = sum(e.stat().st_size for e in entries if e.is_file())
                            except Exception:
                                pass

                            if disk_sz > 0:
                                cur_bytes = max(cur_bytes, disk_sz)

                            # 关键: 仅在下载器未上报有效瞬时速率时，才使用物理落盘差值计算速率作为兜底，且绝不与 raw_sz 混合计算！
                            if re_bps <= 0 and last_disk_bytes > 0 and disk_sz >= last_disk_bytes and dt > 0:
                                disk_bps = (disk_sz - last_disk_bytes) / dt
                                if disk_bps > 1024:
                                    if smooth_bps <= 0:
                                        smooth_bps = disk_bps
                                    else:
                                        smooth_bps = 0.6 * disk_bps + 0.4 * smooth_bps

                            last_disk_bytes = disk_sz
                            last_sample_time = now

                        # 4. 格式化最终展示的速度并监测峰值跌落加速
                        if smooth_bps > peak_bps:
                            peak_bps = smooth_bps

                        # --- 核心机制：智能打破限速 (Active Throttle Breaking) ---
                        # 仅在确实持续跌入 CDN 极低限速区间 (30~300 KB/s) 且非 HTTP 429 频控时才重建链路，
                        # 避免因正常网速波动 (如 10MB/s -> 2MB/s) 误杀 N_m3u8DL-RE 导致分片重试与任务失败
                        if (not self._is_cancelled and
                            rate_limit_hits == 0 and
                            self._throttle_break_count < 2 and
                            now - cli_start_time >= 20.0 and
                            percent < 97.0 and
                            (tot_parts <= 0 or tot_parts - cur_parts > 6) and
                            (now - self._last_throttle_break_time >= 60.0)):
                            
                            is_in_throttle_zone = (30 * 1024 <= smooth_bps <= 300 * 1024)
                            is_speed_suppressed = (peak_bps > 2.0 * 1024 * 1024 and smooth_bps < peak_bps * 0.15) or (now - cli_start_time >= 30.0 and is_in_throttle_zone)
                            
                            if is_in_throttle_zone and is_speed_suppressed:
                                if low_speed_start_time <= 0:
                                    low_speed_start_time = now
                                elif now - low_speed_start_time >= 15.0:
                                    throttle_break_triggered = True
                                    self._throttle_break_count += 1
                                    self._last_throttle_break_time = now
                                    if self.on_log:
                                        self.on_log(
                                            f"[智能打破限速 #{self._throttle_break_count}] 检测到传输速率持续受限于 {format_size(smooth_bps)}/s (CDN限流区间)！正在自动刷新会话 Token 并重建极速传输链路..."
                                        )
                                    self._kill_proc(self.process)
                                    break
                            else:
                                low_speed_start_time = 0.0
                        else:
                            low_speed_start_time = 0.0

                        # 监测外部是否手动请求了打破限速
                        if self._manual_throttle_break_requested and not self._is_cancelled:
                            self._manual_throttle_break_requested = False
                            throttle_break_triggered = True
                            self._throttle_break_count += 1
                            self._last_throttle_break_time = now
                            if self.on_log:
                                self.on_log(f"[手动打破限速] 用户主动触发刷新凭证与重建极速传输链路...")
                            try:
                                if os.name == 'nt':
                                    subprocess.run(["taskkill", "/F", "/T", "/PID", str(self.process.pid)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
                                else:
                                    self.process.kill()
                            except Exception:
                                pass
                            break

                        if smooth_bps > 1024:
                            speed_str = f"{format_size(smooth_bps)}/s"
                        elif raw_sp:
                            speed_str = clean_speed_str(raw_sp)
                        else:
                            speed_str = "0.00 B/s"

                        # 5. 估算总大小
                        if cur_bytes > 0:
                            if tot_parts > 0 and cur_parts > 0:
                                total_est_bytes = int((cur_bytes / cur_parts) * tot_parts)
                            elif percent > 0:
                                total_est_bytes = int(cur_bytes / (percent / 100.0))

                        # 6. 动态平滑计算剩余时间，避免原生下载器单片波动导致的忽长忽短
                        if smooth_bps > 1024 and total_est_bytes > cur_bytes:
                            rem_bytes = total_est_bytes - cur_bytes
                            rem_sec = int(rem_bytes / smooth_bps)
                            if 0 <= rem_sec < 86400 * 7:
                                eta_str = f"{rem_sec // 3600:02d}:{(rem_sec % 3600) // 60:02d}:{rem_sec % 60:02d}"
                            else:
                                eta_str = clean_eta_str(raw_eta)
                        else:
                            eta_str = clean_eta_str(raw_eta)

                        if self.on_progress:
                            self.on_progress(percent, speed_str, eta_str, cur_bytes, total_est_bytes, cur_parts, tot_parts)

                        # 定时同步进度日志到日志面板（每隔 2.5 秒或进度前进），防止用户误以为卡死
                        if now - last_log_time >= 2.5 or (percent - last_logged_pct >= 5.0 and percent > 0):
                            last_log_time = now
                            last_logged_pct = percent
                            sp_disp = f" | 速度: {speed_str}" if speed_str else ""
                            eta_disp = f" | 剩余: {eta_str}" if eta_str else ""
                            sz_disp = f" | 已下: {format_size(cur_bytes)}" if cur_bytes > 0 else ""
                            p_line = f"[下载中] 已完成分片: {cur_parts}/{tot_parts} ({percent:.1f}%){sz_disp}{sp_disp}{eta_disp}"
                            recent_lines.append(p_line)
                            if len(recent_lines) > 100:
                                recent_lines.pop(0)
                            if self.on_log:
                                self.on_log(p_line)
                    else:
                        # 其它常规输出行（如初始化探测、流选择、转码、提示等）
                        recent_lines.append(line)
                        if len(recent_lines) > 100:
                            recent_lines.pop(0)
                        if self.on_log:
                            self.on_log(line)

                        pct_match = pct_pattern.search(line)
                        spd_match = spd_pattern.search(line)
                        if (pct_match or spd_match) and self.on_progress:
                            pct_val = float(pct_match.group(1)) if pct_match else 0.0
                            spd_val = clean_speed_str(spd_match.group(1)) if spd_match else ""
                            self.on_progress(pct_val, spd_val, "", cur_bytes, total_est_bytes, cur_parts, tot_parts)

            try:
                if self.process and self.process.stdout:
                    self.process.stdout.close()
            except Exception:
                pass
            try:
                ret = self.process.wait(timeout=5)
            except Exception:
                ret = -1
            with self._proc_lock:
                self.process = None

            if self._is_cancelled:
                if self.on_finished:
                    self.on_finished(False, "任务已手动取消", "")
                return

            if dead_proxy_detected and not self._is_cancelled and self._cli_retry_depth < 5:
                self._cli_retry_depth += 1
                actives = detect_local_active_proxies(force_refresh=True)
                new_p = ""
                for act in actives:
                    if act.get("url") and act["url"] != proxy:
                        new_p = act["url"]
                        break
                if not new_p:
                    new_p = "direct"
                if self.on_log:
                    self.on_log(f"[代理自愈重连] 原代理连接失败，已自动无缝切换为新节点: {new_p}，继续断点续传...")
                self.task_data["proxy"] = new_p
                return self._run_cli(cli_path)

            if throttle_break_triggered and not self._is_cancelled and self._cli_retry_depth < 5:
                self._cli_retry_depth += 1
                # 刷新凭证、源站 Cookie 与 Token（若此前使用去广告 filtered.m3u8 则保留路径避免静默回退带广告源）
                refresh_task_credentials(self.task_data, proxy=proxy, on_log=self.on_log)
                if self._filtered_m3u8_path and not os.path.isfile(self._filtered_m3u8_path):
                    self._filtered_m3u8_path = ""
                time.sleep(0.3)
                if self.on_log:
                    self.on_log(f"[链路重建] 凭证刷新完毕，无缝启动全新传输链路继续断点续传（自动跳过已完成分片）...")
                return self._run_cli(cli_path)

            # 检测是否成功生成最终媒体文件（绝不能只看 ret == 0，也绝不能在显式失败时误判成功）
            actual_output = self._find_downloaded_file(save_dir, save_name)
            has_file_on_disk = bool(actual_output and os.path.exists(actual_output) and os.path.getsize(actual_output) > 1024)
            has_valid_output = bool(
                actual_output
                and os.path.exists(actual_output)
                and os.path.getsize(actual_output) > 1024 * 1024
                and os.path.getmtime(actual_output) >= cli_start_time - 2.0
            )
            if not cli_explicit_fail:
                cli_explicit_fail = any(
                    ("ERROR: Failed" in l or "分片数量校验不通过" in l or "TaskFailed" in l)
                    for l in recent_lines
                )

            should_del_tmp = bool(self.task_data.get("del_after_done", config.get("del_tmp_files", True)))

            if not cli_explicit_fail and has_file_on_disk and (ret == 0 or (has_valid_output and cli_saw_mux_or_done)):
                # 智能音频流兜底：检查是否存在未合并的伴生独立音频文件 (如 save_name.m4a / .aac / _audio.m4a 等)
                try:
                    ff_exe = get_ffmpeg_path()
                    if ff_exe and actual_output and os.path.exists(actual_output):
                        base_stem = os.path.splitext(actual_output)[0]
                        audio_cand = None
                        for ext in [".m4a", ".aac", ".mp3", ".eac3", ".wav"]:
                            for p_test in [f"{base_stem}{ext}", f"{base_stem}_audio{ext}", f"{base_stem}.audio{ext}"]:
                                if os.path.exists(p_test) and os.path.getsize(p_test) > 1024:
                                    audio_cand = p_test
                                    break
                            if audio_cand:
                                break
                        
                        if audio_cand and os.path.abspath(audio_cand) != os.path.abspath(actual_output):
                            if self.on_log:
                                self.on_log(f"[音画智能合并] 检测到独立伴生音频文件 ({os.path.basename(audio_cand)})，正在调用 FFmpeg 进行声画合一封装...")
                            merged_tmp = os.path.join(save_dir, f"_merged_{int(time.time())}_{os.path.basename(actual_output)}")
                            merge_cmd = [
                                ff_exe, "-y",
                                "-i", actual_output,
                                "-i", audio_cand,
                                "-map", "0:v:0",
                                "-map", "1:a:0",
                                "-c:v", "copy",
                                "-c:a", "copy",
                                "-movflags", "+faststart",
                                merged_tmp
                            ]
                            m_res = subprocess.run(merge_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=creationflags, timeout=120)
                            if m_res.returncode != 0 or not os.path.exists(merged_tmp) or os.path.getsize(merged_tmp) == 0:
                                # 尝试 aac 转码混流
                                merge_cmd_fb = [
                                    ff_exe, "-y",
                                    "-i", actual_output,
                                    "-i", audio_cand,
                                    "-map", "0:v:0",
                                    "-map", "1:a:0",
                                    "-c:v", "copy",
                                    "-c:a", "aac",
                                    "-b:a", "192k",
                                    "-movflags", "+faststart",
                                    merged_tmp
                                ]
                                m_res = subprocess.run(merge_cmd_fb, stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=creationflags, timeout=180)

                            if m_res.returncode == 0 and os.path.exists(merged_tmp) and os.path.getsize(merged_tmp) > 0:
                                try:
                                    os.replace(merged_tmp, actual_output)
                                    if should_del_tmp:
                                        os.remove(audio_cand)
                                    if self.on_log:
                                        self.on_log(f"[音画智能合并] 伴生音频已完美混流进主视频: {os.path.basename(actual_output)}")
                                except Exception as me:
                                    if self.on_log:
                                        self.on_log(f"[音画智能合并] 替换文件提示: {me}")
                except Exception as e:
                    if self.on_log:
                        self.on_log(f"[音画智能合并提示] {e}")

                # 自动转封装为标准 MP4 (带 faststart 网页秒播)
                if config.get("auto_convert_mp4", True) and not actual_output.lower().endswith(".mp4") and os.path.exists(actual_output):
                    mp4_path = os.path.splitext(actual_output)[0] + ".mp4"
                    if self.on_log:
                        self.on_log("检测到非 MP4 容器，正在自动调用内置 FFmpeg 转封装为标准 MP4...")
                    try:
                        ff_exe = get_ffmpeg_path()
                        if ff_exe:
                            cmd_mux = [ff_exe, "-y", "-i", actual_output, "-c", "copy", "-movflags", "+faststart", mp4_path]
                            subprocess.run(cmd_mux, stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=creationflags, timeout=120)
                            if os.path.exists(mp4_path) and os.path.getsize(mp4_path) > 0:
                                if should_del_tmp:
                                    try:
                                        os.remove(actual_output)
                                    except Exception:
                                        pass
                                actual_output = mp4_path
                    except Exception as e:
                        if self.on_log:
                            self.on_log(f"自动转 MP4 提示: {e}")

                # 时长完整性校验：防止因 #EXT-X-DISCONTINUITY / PTS 跳变 / 合并截断导致输出电影时长缺失很多
                if not self._duration_repair_attempted and actual_output and os.path.exists(actual_output):
                    self._duration_repair_attempted = True
                    m3u8_dur, has_disc, seg_groups = _inspect_tmp_m3u8_and_segments(task_tmp_dir)
                    expected_dur = m3u8_dur if m3u8_dur > 0 else _parse_duration_seconds(self.task_data.get("duration"))
                    out_info = probe_media_info(actual_output)
                    probed_dur = float(out_info.get("duration") or 0.0)
                    if expected_dur >= 60.0 and (probed_dur <= 0.0 or probed_dur < expected_dur * 0.85):
                        if self.on_log:
                            self.on_log(
                                f"[时长校验告警] 合并后时长 ({probed_dur:.1f}s) 显著短于清单时长 ({expected_dur:.1f}s)，正在自动执行断流时间轴修复..."
                            )
                        repaired = False
                        if seg_groups and sum(len(g) for g in seg_groups) >= 2:
                            rep_tmp = os.path.join(save_dir, f"_rep_{int(time.time())}_{save_name}.mp4")
                            ok_rep, rep_msg = merge_segments_to_mp4(
                                seg_groups, rep_tmp,
                                transcode=False, expected_duration=expected_dur,
                                work_dir=task_tmp_dir, on_log=self.on_log
                            )
                            if ok_rep and os.path.exists(rep_tmp):
                                rep_dur = float(probe_media_info(rep_tmp).get("duration") or 0.0)
                                if rep_dur >= expected_dur * 0.85 or (rep_dur > probed_dur * 1.15):
                                    os.replace(rep_tmp, actual_output)
                                    repaired = True
                                    if self.on_log:
                                        self.on_log(f"[时长修复成功] 已恢复完整时长: {rep_dur:.1f}s / 期望 {expected_dur:.1f}s")
                            if not repaired and os.path.exists(rep_tmp):
                                try:
                                    os.remove(rep_tmp)
                                except Exception:
                                    pass
                        if not repaired and not self._is_cancelled:
                            if self.on_log:
                                self.on_log("[时长修复回退] 正在切换星流原生引擎重新拉取并逐段校准时间轴...")
                            self._run_internal_python()
                            return

                # 按任务/网站指定格式进行最终转封装或转码
                t_fmt = (self.task_data.get("target_format") or "").strip().lower()
                if t_fmt and t_fmt not in ("auto", "original", "keep") and actual_output and os.path.exists(actual_output):
                    actual_output = convert_output_to_target_format(
                        actual_output, t_fmt, on_log=self.on_log, del_src=should_del_tmp
                    )

                if ret != 0 and self.on_log:
                    self.on_log(f"[自动容错修复] 下载器进程退出码为 {ret} (清理分片目录时可能遇文件句柄竞争)，但已成功获取完整合并媒体文件: {actual_output}")

                # 仅在用户开启「下载完成后自动清理临时分片目录」时清理单任务临时分片目录
                if should_del_tmp and os.path.exists(task_tmp_dir):
                    try:
                        shutil.rmtree(task_tmp_dir, ignore_errors=True)
                    except Exception:
                        pass

                if self.on_progress:
                    self.on_progress(100.0, "完成", "", 0, 0)
                if self.on_finished:
                    self.on_finished(True, "下载并合并成功", actual_output)
            else:
                if ret == 0 and not has_file_on_disk:
                    err_summary = "下载器退出但未生成有效视频文件（分片校验失败或目标站点限流）"
                else:
                    err_summary = f"下载器退出代码异常: {ret}"
                warn_lines = [
                    l for l in recent_lines
                    if any(k in l for k in ["WARN", "ERROR", "FAIL", "Failed", "403", "404", "401", "412", "429", "Too Many Requests", "校验不通过", "Exception"])
                ]
                if warn_lines:
                    err_summary += f" ({warn_lines[-1]})"

                all_log = " ".join(recent_lines)
                if re.search(r"412|Precondition\s*Failed|sec\.bilibili\.com|验证码|人机验证|风控|challenge|cf-chl", all_log, re.I):
                    try:
                        from .server import record_access_abnormality
                        record_access_abnormality(self.task_data, reason="目标站点触发安全风控/人机验证挑战", verification_url=self.task_data.get("referer") or self.task_data.get("pageUrl") or self.task_data.get("url"))
                    except Exception:
                        pass
                    self.task_data["verification_required"] = True
                    self.task_data["verification_url"] = self.task_data.get("referer") or self.task_data.get("pageUrl") or self.task_data.get("url")
                    if self.on_log:
                        self.on_log("[安全风控告警] 目标站点触发安全风控/人机验证！请在客户端右键点击【去浏览器人机验证】并在浏览器中完成认证")

                # 若因 --append-url-params 覆盖了分片/密钥自带的独立 auth_key 导致 403，先取消该参数并用 CLI 重试一次
                if not self._is_cancelled and is_re and not self._skip_append_params and re.search(r"403|Forbidden|获取KEY失败", all_log, re.I):
                    self._skip_append_params = True
                    if self.on_log:
                        self.on_log("[参数自愈] 检测到分片或密钥请求返回 403 (可能覆盖了分片自带签名参数)，自动保留分片原始参数并重试 CLI 引擎...")
                    self._run_cli(cli_path)
                    return

                # 若因 HTTP 429 (Too Many Requests) 导致分片下载失败，保留已完成分片并降并发降频续传一次
                if not self._is_cancelled and is_re and not self._rate_limit_retried and (rate_limit_hits > 0 or re.search(r"429|Too Many Requests", all_log, re.I)):
                    self._rate_limit_retried = True
                    if self.on_log:
                        self.on_log(f"[防限流自愈] 检测到 CDN 返回 HTTP 429 频率限制，保留已下载分片，等待 3 秒后自动降为 2 线程重试...")
                    time.sleep(3.0)
                    if not self._is_cancelled:
                        self._run_cli(cli_path)
                        return

                # 若直连状态下 CLI 因网络超时/连接中断失败（且非国内直连站点/回环地址），自动探活切换本地在线代理并重试 CLI
                allow_cli_proxy_fb = (
                    not proxy
                    and not getattr(self, "_proxy_fallback_tried", False)
                    and task_p.upper() in ("", "AUTO", "DEFAULT", "GLOBAL")
                    and not should_bypass_proxy(url)
                    and not is_loopback_url(url)
                )
                if not self._is_cancelled and allow_cli_proxy_fb and re.search(
                    r"Timeout|Connection|refused|reset|unreachable|SSL|0\s*B|退出代码异常|未生成有效视频文件",
                    all_log + " " + err_summary,
                    re.I
                ):
                    fb_cand = detect_system_proxy()
                    if not (fb_cand and is_proxy_alive(fb_cand, timeout=0.5)[0]):
                        actives = detect_local_active_proxies(force_refresh=True)
                        fb_cand = actives[0]["url"] if actives else ""
                    if fb_cand and is_proxy_alive(fb_cand, timeout=0.5)[0]:
                        self._proxy_fallback_tried = True
                        self.task_data["proxy"] = fb_cand
                        if self.on_log:
                            self.on_log(f"[代理智能自愈] 直连超时，自动切换在线代理 {fb_cand} 重试 CLI 下载...")
                        return self._run_cli(cli_path)

                # 自适应自愈容错降级：当外部 CLI 因 403 / 429 / TLS 指纹 / 反爬阻断导致失败时，自动启动内置原生流媒体引擎
                if not self._is_cancelled:
                    gap_cli = inspect_segment_folder_gaps(task_tmp_dir)
                    if gap_cli.get("missing_ranges") and self.on_log:
                        self.on_log(f"[CLI分片统计] 暂缺分片区间: {gap_cli['missing_ranges']} (目录 {os.path.basename(task_tmp_dir)})")
                    if self.on_log:
                        self.on_log(f"[自适应故障自愈] CLI 引擎下载未完成 ({err_summary})，自动无缝启动星流原生 Python 流媒体引擎继续拉取...")
                    self._run_internal_python(rate_limited=(rate_limit_hits > 0 or self._rate_limit_retried or bool(re.search(r"429|Too Many Requests", all_log, re.I))))
                    return

                gap_final = inspect_segment_folder_gaps(task_tmp_dir)
                if gap_final.get("missing_ranges"):
                    self.task_data["missing_segments_str"] = gap_final["missing_ranges"]
                    self.task_data["tmp_dir"] = task_tmp_dir
                    if self.on_log:
                        self.on_log(f"[缺失分片区间] 未下载成功分片: {gap_final['missing_ranges']} · 缓存目录: {os.path.basename(task_tmp_dir)}")
                if self.on_finished:
                    self.on_finished(False, err_summary, "")

        except Exception as e:
            if self.on_finished:
                self.on_finished(False, f"下载执行失败: {e}", "")

    def _find_downloaded_file(self, save_dir, save_name):
        """匹配下载生成的视频文件（精确匹配 save_name，避免误匹配同前缀旧文件）"""
        for ext in [".mp4", ".mkv", ".ts", ".flv"]:
            for name_cand in (f"{save_name}{ext}", f"{save_name}.MUX{ext}"):
                candidate = os.path.join(save_dir, name_cand)
                if os.path.exists(candidate) and os.path.getsize(candidate) > 0:
                    return candidate
        return ""

    def _run_internal_python(self, rate_limited=False):
        """内置星流原生 Python M3U8 流媒体引擎 (抗 Cloudflare 与反爬智能兜底)"""
        save_dir = self.task_data.get("save_dir") or config.get("save_dir")
        save_name = self.task_data.get("save_name") or "video"
        save_name = re.sub(r'[\\/*?:"<>|]', '_', save_name).strip()
        os.makedirs(save_dir, exist_ok=True)
        # 避免 Windows MAX_PATH (260 字符) 导致 FFmpeg 输出失败
        max_name_len = max(24, 235 - len(os.path.abspath(save_dir)) - 6)
        if len(save_name) > max_name_len:
            save_name = save_name[:max_name_len].rstrip(" ._")
        url = self.task_data.get("url")

        headers = dict(self.task_data.get("headers", {}))
        if not headers.get("Referer"):
            ref = self.task_data.get("referer") or self.task_data.get("pageUrl")
            if ref:
                headers["Referer"] = ref
            elif "cdnplay.mom" in url:
                headers["Referer"] = "https://huangguo01.net/"

        if headers.get("Referer") and not headers.get("Origin"):
            try:
                ref_parsed = urlparse(headers["Referer"])
                if ref_parsed.scheme and ref_parsed.netloc:
                    headers["Origin"] = f"{ref_parsed.scheme}://{ref_parsed.netloc}"
            except Exception:
                pass

        if "User-Agent" not in headers or not headers["User-Agent"]:
            headers["User-Agent"] = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"

        temp_segments_dir = get_temp_segments_dir()
        task_id = self.task_data.get("id") or str(int(time.time()))
        tmp_dir = resolve_video_segment_folder(
            url=url,
            title=save_name,
            temp_root=temp_segments_dir,
            explicit_folder=(self.task_data.get("target_folder") or "").strip(),
        )
        os.makedirs(tmp_dir, exist_ok=True)
        self.task_data["tmp_dir"] = tmp_dir

        def _is_loopback(u):
            try:
                h = (urlparse(u).hostname or "").lower()
                return h in ("127.0.0.1", "localhost", "::1", "0.0.0.0") or h.startswith("127.")
            except Exception:
                return False

        raw_task_p = (self.task_data.get("proxy") or "").strip()
        allow_proxy_fallback = (
            raw_task_p.upper() in ("", "AUTO", "DEFAULT", "GLOBAL")
            and not _is_loopback(url)
            and not should_bypass_proxy(url)
        )
        if _is_loopback(url) or should_bypass_proxy(url) or raw_task_p.upper() in ("DIRECT", "NONE"):
            proxy = None
            if should_bypass_proxy(url) and raw_task_p.upper() not in ("DIRECT", "NONE") and self.on_log:
                self.on_log("[智能分流] 目标为国内高速 CDN 节点，已自动切换极速直连模式（规避海外代理拦截与 IP 绑定报错）")
        elif raw_task_p.upper() in ("SYSTEM", "__SYSTEM__"):
            sys_p = detect_system_proxy()
            proxy = sys_p if (sys_p and is_proxy_alive(sys_p, timeout=0.5)[0]) else None
        elif raw_task_p.upper() in ("AUTO", "DEFAULT", "GLOBAL", "") or not raw_task_p:
            proxy = config.get_effective_proxy(validate=True) or None
        else:
            proxy = normalize_proxy_url(raw_task_p)

        if proxy and proxy.lower() not in ("none", "direct", "system"):
            is_alive, _ = is_proxy_alive(proxy, timeout=0.5)
            if not is_alive:
                actives = detect_local_active_proxies(force_refresh=True)
                proxy = actives[0]["url"] if actives else None
        else:
            proxy = None

        req_threads = int(self.task_data.get("thread_count") or config.get("max_threads_per_task", 16) or 16)
        session = get_requests_session(proxy, pool_size=max(64, req_threads * 2))
        curl_sem = threading.BoundedSemaphore(4)
        rate_limit_lock = threading.Lock()
        cooldown_until = 0.0
        rate_limit_strikes = 0
        saw_rate_limit = bool(rate_limited)

        def note_rate_limit(retry_after_sec=0.0):
            nonlocal cooldown_until, rate_limit_strikes, saw_rate_limit
            import random
            with rate_limit_lock:
                saw_rate_limit = True
                rate_limit_strikes += 1
                backoff = min(2.0 * (2 ** min(rate_limit_strikes - 1, 3)), 16.0) + random.uniform(0.3, 1.2)
                wait_s = max(float(retry_after_sec or 0.0), backoff)
                cooldown_until = max(cooldown_until, time.time() + wait_s)

        def wait_rate_limit_window():
            while not self._is_cancelled:
                with rate_limit_lock:
                    rem = cooldown_until - time.time()
                if rem <= 0:
                    return
                time.sleep(min(rem, 0.5))

        def _curl_proxy_arg(p_val):
            if not p_val or p_val.lower() in ("none", "direct"):
                return None
            low = p_val.lower()
            if low.startswith("socks5://"):
                return "socks5h://" + p_val[9:]
            return p_val

        def smart_fetch(target_url, timeout=15, byte_range=None):
            """抗 Cloudflare 智能多栈请求器（支持 SOCKS5/HTTP 代理、直连隔离、HTTP 429 退避与 Byte-Range）"""
            import urllib.error
            wait_rate_limit_window()
            if self._is_cancelled:
                return None

            req_hdrs = dict(headers)
            if byte_range is not None:
                req_hdrs["Range"] = f"bytes={byte_range[0]}-{byte_range[1]}"

            def _maybe_slice(data, status_code):
                if byte_range is not None and data and status_code == 200 and len(data) > byte_range[1]:
                    return data[byte_range[0]:byte_range[1] + 1]
                return data

            # 1. 优先采用 requests 连接池 (原生支持 socks5h/http/直连，避免 SOCKS5 下 urllib 崩溃与 TLS 重复握手)
            need_curl_fb = True
            try:
                r = session.get(target_url, headers=req_hdrs, timeout=timeout)
                if r.status_code == 429:
                    ra = 0.0
                    try:
                        ra = float(r.headers.get("Retry-After", 0) or 0)
                    except Exception:
                        ra = 0.0
                    note_rate_limit(ra)
                    return None
                if r.status_code in (200, 206):
                    return _maybe_slice(r.content, r.status_code)
                if r.status_code in (404, 410):
                    need_curl_fb = False
                elif r.status_code == 403 and len(r.content or b"") == 0:
                    need_curl_fb = False
            except Exception:
                pass

            # 2. 回退采用系统内置 curl.exe (受信号量限制最多 4 并发，杜绝瞬间拉起几十个 curl.exe 进程)
            if self._is_cancelled:
                return None
            curl_bin = shutil.which("curl") or "C:\\Windows\\System32\\curl.exe"
            if need_curl_fb and os.path.exists(curl_bin) and curl_sem.acquire(timeout=2.0):
                proc_c = None
                try:
                    if self._is_cancelled:
                        return None
                    cmd_c = [curl_bin, "-s", "-L", "-w", "\n%{http_code}", "--connect-timeout", str(int(timeout)), "-m", str(int(timeout * 2))]
                    c_proxy = _curl_proxy_arg(proxy)
                    if c_proxy:
                        cmd_c.extend(["-x", c_proxy])
                    else:
                        cmd_c.extend(["--noproxy", "*"])
                    for k, v in req_hdrs.items():
                        if v:
                            cmd_c.extend(["-H", f"{k}: {v}"])
                    cmd_c.append(target_url)
                    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
                    with self._proc_lock:
                        if self._is_cancelled:
                            return None
                        proc_c = subprocess.Popen(cmd_c, stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=flags)
                        self._active_curl_procs.add(proc_c)
                    try:
                        out_c, _err_c = proc_c.communicate(timeout=timeout + 5)
                    except subprocess.TimeoutExpired:
                        self._kill_proc(proc_c)
                        out_c = b""
                    if proc_c.returncode == 0 and out_c:
                        parts = out_c.rsplit(b"\n", 1)
                        body_bytes = parts[0] if len(parts) == 2 else out_c
                        code_str = parts[1].strip().decode("ascii", errors="ignore") if len(parts) == 2 else ""
                        if code_str == "429":
                            note_rate_limit()
                            return None
                        if code_str in ("200", "206") and len(body_bytes) > 0:
                            return _maybe_slice(body_bytes, int(code_str))
                except Exception:
                    pass
                finally:
                    if proc_c is not None:
                        with self._proc_lock:
                            self._active_curl_procs.discard(proc_c)
                    curl_sem.release()

            # 3. 兜底采用 urllib.request (仅直连或 HTTP/HTTPS 代理，绝不传 socks5 以防 unknown url type)
            if self._is_cancelled:
                return None
            if not proxy or proxy.lower().startswith(("http://", "https://")):
                try:
                    req = urllib.request.Request(target_url, headers=req_hdrs)
                    if proxy:
                        opener = urllib.request.build_opener(urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
                    else:
                        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
                    with opener.open(req, timeout=timeout) as resp:
                        if resp.status in (200, 206):
                            return _maybe_slice(resp.read(), resp.status)
                except urllib.error.HTTPError as he:
                    if he.code == 429:
                        ra = 0.0
                        try:
                            ra = float(he.headers.get("Retry-After", 0) or 0)
                        except Exception:
                            ra = 0.0
                        note_rate_limit(ra)
                        return None
                except Exception:
                    pass
            return None

        def unwrap_media_bytes(raw_bytes: bytes) -> bytes:
            """自动剥离 PNG-wrapped roUd 容器或 PNG/JPEG/GIF 伪装头部 (恢复真实 M3U8 / TS 流)"""
            if not raw_bytes or len(raw_bytes) < 16:
                return raw_bytes
            if raw_bytes[:8] == b"\x89PNG\r\n\x1a\n":
                import struct
                import zlib
                pos = 8
                while pos + 8 <= len(raw_bytes):
                    ln, ctype = struct.unpack(">II", raw_bytes[pos:pos + 8])
                    x = pos + 8
                    if x + ln > len(raw_bytes):
                        break
                    if ctype == 1919898980:  # 'roUd'
                        flags = raw_bytes[x]
                        payload = raw_bytes[x + 1:x + ln]
                        return zlib.decompress(payload) if (flags & 1) else payload
                    pos = x + ln + 4
                # 若非 roUd 标准块而是简单前部 PNG 伪装头，定位 IEND 后数据或 0x47 TS 同步头
                iend = raw_bytes.find(b"IEND")
                if iend != -1 and iend + 8 < len(raw_bytes):
                    return raw_bytes[iend + 8:]
            # 识别 JPEG / GIF / BMP 伪装头后嵌入的 MPEG-TS 流 (0x47 步长 188 字节同步检验)
            if raw_bytes[:3] == b"\xff\xd8\xff" or raw_bytes[:4] == b"GIF8" or raw_bytes[:2] == b"BM":
                limit = min(len(raw_bytes) - 377, 4096)
                for p in range(2, max(2, limit)):
                    if raw_bytes[p] == 0x47 and raw_bytes[p + 188] == 0x47 and raw_bytes[p + 376] == 0x47:
                        return raw_bytes[p:]
            return raw_bytes

        def is_invalid_error_payload(raw_bytes: bytes) -> bool:
            if not raw_bytes:
                return True
            head = raw_bytes[:256].lstrip().lower()
            return head.startswith((b"<!doctype html", b"<html", b"<head", b"<?xml", b'{"code":', b'{"error":', b'{"msg":'))

        try:
            if self.on_log:
                self.on_log(f"内置流媒体引擎正在解析 M3U8 清单: {url}")
            if self.on_progress:
                self.on_progress(1.0, "解析清单...", "", 0, 0, 0, 0)

            m3u8_bytes = smart_fetch(url, timeout=12)
            if not m3u8_bytes and not proxy and allow_proxy_fallback:
                fb_cand = detect_system_proxy()
                if not (fb_cand and is_proxy_alive(fb_cand, timeout=0.5)[0]):
                    actives = detect_local_active_proxies(force_refresh=True)
                    fb_cand = actives[0]["url"] if actives else ""
                if fb_cand and is_proxy_alive(fb_cand, timeout=0.5)[0]:
                    proxy = fb_cand
                    req_threads = int(self.task_data.get("thread_count") or config.get("max_threads_per_task", 16) or 16)
                    session = get_requests_session(proxy, pool_size=max(64, req_threads * 2))
                    if self.on_log:
                        self.on_log(f"[代理智能自愈] 直连清单超时，自动切换在线代理 {proxy} 重试拉取...")
                    m3u8_bytes = smart_fetch(url, timeout=12)

            if not m3u8_bytes:
                raise Exception("无法拉取 M3U8 播放清单 (防盗链或网络连接超时)")
            m3u8_bytes = unwrap_media_bytes(m3u8_bytes)
            m3u8_text = m3u8_bytes.decode("utf-8", errors="ignore").strip()
            if "#EXTM3U" not in m3u8_text[:512]:
                raise Exception("拉取到的内容并非有效 M3U8 清单 (可能触发站点防盗链/限流拦截)")

            lines = m3u8_text.splitlines()
            base_url = self.task_data.get("baseUrl") or url

            # 若为多码率主清单 Master Playlist，按分辨率与码率自动选取最高画质子流 (支持最多两层嵌套)
            for _depth in range(2):
                if not any(l.strip().startswith("#EXT-X-STREAM-INF") for l in lines):
                    break
                if self.on_log:
                    self.on_log("检测到主播放列表 (Master Playlist)，正在自动选择最高画质子流...")
                best_sub = None
                best_score = -1
                for i, raw_l in enumerate(lines):
                    l = raw_l.strip()
                    if l.startswith("#EXT-X-STREAM-INF"):
                        cand = ""
                        for j in range(i + 1, len(lines)):
                            c_line = lines[j].strip()
                            if c_line and not c_line.startswith("#"):
                                cand = c_line
                                break
                        if cand:
                            rm = re.search(r"RESOLUTION=\s*(\d+)\s*x\s*(\d+)", l, re.I)
                            bm = re.search(r"(?:AVERAGE-)?BANDWIDTH=\s*(\d+)", l, re.I)
                            h_val = int(rm.group(2)) if rm else 0
                            bw_val = int(bm.group(1)) if bm else 0
                            score = h_val * 100000000 + bw_val
                            if score > best_score or best_sub is None:
                                best_score = score
                                best_sub = urljoin(base_url, cand)
                if best_sub:
                    base_url = best_sub
                    sub_bytes = smart_fetch(best_sub, timeout=15)
                    if not sub_bytes:
                        raise Exception(f"无法拉取子播放列表: {best_sub}")
                    sub_bytes = unwrap_media_bytes(sub_bytes)
                    sub_text = sub_bytes.decode("utf-8", errors="ignore").strip()
                    if "#EXTM3U" not in sub_text[:512]:
                        raise Exception("子播放列表内容无效 (可能触发限流或防盗链)")
                    lines = sub_text.splitlines()
                else:
                    break

            def append_base_params(target_u: str) -> str:
                if "?" in base_url and "?" not in target_u:
                    return f"{target_u}?{base_url.split('?', 1)[1]}"
                if "?" in url and "?" not in target_u:
                    return f"{target_u}?{url.split('?', 1)[1]}"
                return target_u

            def parse_attr_val(tag_line: str, attr_name: str) -> str:
                m = re.search(rf'{attr_name}=(?:"([^"]*)"|\'([^\']*)\'|([^,\s]+))', tag_line, re.I)
                if not m:
                    return ""
                return (m.group(1) or m.group(2) or m.group(3) or "").strip()

            def decrypt_aes128(data: bytes, key_bytes: bytes, iv_bytes: bytes) -> bytes:
                if not key_bytes or not data:
                    return data
                # 确保长度为 16 字节整数倍
                rem = len(data) % 16
                enc = data[:len(data) - rem] if rem else data
                if not enc:
                    return data
                try:
                    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
                    decryptor = Cipher(algorithms.AES(key_bytes), modes.CBC(iv_bytes)).decryptor()
                    plain = decryptor.update(enc) + decryptor.finalize()
                except Exception:
                    from Crypto.Cipher import AES
                    plain = AES.new(key_bytes, AES.MODE_CBC, iv_bytes).decrypt(enc)
                if plain:
                    pad = plain[-1]
                    if 1 <= pad <= 16 and plain.endswith(bytes([pad]) * pad):
                        plain = plain[:-pad]
                return plain

            media_sequence = 0
            current_key_cfg = None  # (method, key_url, iv_bytes_or_none)
            key_cache = {}
            init_map_bytes = b""
            ts_entries = []  # (idx, full_ts_url, key_cfg, seg_seq, disc_group, seg_dur, byte_range)
            disc_group = 0
            next_seg_dur = 0.0
            next_byte_range = None
            last_byte_end = 0

            for raw_line in lines:
                line = raw_line.strip()
                if not line:
                    continue
                if line.startswith("#EXT-X-MEDIA-SEQUENCE:"):
                    try:
                        media_sequence = int(line.split(":", 1)[1].strip())
                    except Exception:
                        pass
                    continue
                if line.startswith("#EXT-X-DISCONTINUITY"):
                    if ts_entries:
                        disc_group += 1
                    continue
                if line.startswith("#EXTINF:"):
                    try:
                        next_seg_dur = float(line.split(":", 1)[1].split(",", 1)[0].strip())
                    except Exception:
                        next_seg_dur = 0.0
                    continue
                if line.startswith("#EXT-X-BYTERANGE:"):
                    br_spec = line.split(":", 1)[1].strip()
                    try:
                        if "@" in br_spec:
                            blen_s, boff_s = br_spec.split("@", 1)
                            blen, boff = int(blen_s), int(boff_s)
                        else:
                            blen, boff = int(br_spec), last_byte_end
                        if blen > 0:
                            next_byte_range = (boff, boff + blen - 1)
                            last_byte_end = boff + blen
                    except Exception:
                        next_byte_range = None
                    continue
                if line.startswith("#EXT-X-MAP:"):
                    map_uri = parse_attr_val(line, "URI")
                    if map_uri:
                        full_map_url = append_base_params(urljoin(base_url, map_uri))
                        map_br = None
                        br_attr = parse_attr_val(line, "BYTERANGE")
                        if br_attr and "@" in br_attr:
                            try:
                                mlen, moff = [int(x) for x in br_attr.split("@", 1)]
                                map_br = (moff, moff + mlen - 1)
                            except Exception:
                                pass
                        fetched_map = smart_fetch(full_map_url, timeout=15, byte_range=map_br)
                        if fetched_map:
                            init_map_bytes = unwrap_media_bytes(fetched_map)
                    continue
                if line.startswith("#EXT-X-KEY:"):
                    method = parse_attr_val(line, "METHOD").upper()
                    if method == "NONE" or not method:
                        current_key_cfg = None
                    else:
                        key_uri = parse_attr_val(line, "URI")
                        iv_hex = parse_attr_val(line, "IV")
                        iv_bytes = None
                        if iv_hex:
                            clean_hex = iv_hex.lower().replace("0x", "")
                            try:
                                iv_bytes = bytes.fromhex(clean_hex.zfill(32))[:16]
                            except Exception:
                                iv_bytes = None
                        full_key_url = append_base_params(urljoin(base_url, key_uri)) if key_uri else ""
                        if method == "AES-128" and full_key_url:
                            if full_key_url not in key_cache:
                                k_data = smart_fetch(full_key_url, timeout=15)
                                if not k_data or len(k_data) != 16:
                                    raise Exception(f"无法获取有效的 AES-128 解密密钥 ({full_key_url})")
                                key_cache[full_key_url] = k_data
                            current_key_cfg = (method, full_key_url, iv_bytes)
                        else:
                            current_key_cfg = None
                    continue
                if line.startswith("#"):
                    continue
                full_ts_url = append_base_params(urljoin(base_url, line))
                seg_idx = len(ts_entries)
                ts_entries.append((
                    seg_idx, full_ts_url, current_key_cfg,
                    media_sequence + seg_idx, disc_group, next_seg_dur, next_byte_range
                ))
                next_seg_dur = 0.0
                next_byte_range = None

            if not ts_entries:
                raise Exception("未从 M3U8 中解析到任何分片 TS 地址")

            raw_total_count = len(ts_entries)
            full_ts_entries = list(ts_entries)
            # 保存完整原始子清单供任务详情查看缺失分片与后续补齐
            try:
                raw_save_path = os.path.join(tmp_dir, "raw.m3u8")
                with open(raw_save_path, "w", encoding="utf-8") as rf:
                    rf.write("\n".join(lines))
            except Exception:
                pass

            # 关键修复：先按原始 1-based 分片号截取用户指定区间 (如 1-500, 501-1000)，再执行排除/去广告过滤，
            # 彻底避免先删广告导致编号整体偏移、分片重复/漏下与总时长不一致！
            s_idx = 1
            e_idx = raw_total_count
            raw_seg_start = self.task_data.get("segment_start")
            raw_seg_end = self.task_data.get("segment_end")
            is_manual_range = bool(raw_seg_start or raw_seg_end)
            if is_manual_range:
                s_idx = max(1, int(raw_seg_start or 1))
                e_idx = min(raw_total_count, int(raw_seg_end or raw_total_count))
                if s_idx > e_idx:
                    s_idx, e_idx = e_idx, s_idx
                ts_entries = [e for e in full_ts_entries if s_idx <= (e[0] + 1) <= e_idx]
                if self.on_log:
                    self.on_log(f"[区间分片] 已按原始编号截取分片范围 #{s_idx} ~ #{e_idx} (共 {len(ts_entries)}/{raw_total_count} 片)")

            # 智能去广告 & 用户自定义剔除分片（手动区间下载仅在任务显式开启 auto_filter_ads=True 时才自动去广告）
            manual_excl = {int(x) for x in (self.task_data.get("excluded_segments") or []) if int(x) > 0}
            auto_ads = set()
            run_auto_ad_filter = (
                self.task_data.get("auto_filter_ads") is True
                if is_manual_range
                else is_ad_filter_enabled(self.task_data)
            )
            if run_auto_ad_filter:
                # 基于完整清单计算广告索引，避免仅看区间局部误判
                auto_ads, ad_reasons = detect_m3u8_ad_indices(full_ts_entries)
                in_range_ads = sorted(auto_ads & {(e[0] + 1) for e in ts_entries})
                if in_range_ads and self.on_log:
                    _, ad_rng = format_index_ranges(in_range_ads)
                    self.on_log(f"[智能去广告] 已识别并跳过 {len(in_range_ads)} 个疑似广告片段 ({ad_rng})")
            all_excl = manual_excl | auto_ads
            if all_excl:
                filtered_entries = [e for e in ts_entries if (e[0] + 1) not in all_excl]
                if filtered_entries:
                    ts_entries = filtered_entries
                    if manual_excl and self.on_log:
                        _, m_rng = format_index_ranges(sorted(manual_excl))
                        self.on_log(f"[手动删片] 已按用户选择排除 {len(manual_excl)} 个片段 ({m_rng})")

            total_all = raw_total_count
            expected_dur = sum(e[5] for e in ts_entries)
            total_segments = len(ts_entries)

            # 写入分片目录元信息与 init 头部（支持断片后精准计算缺失区间与浏览器补下合流）
            try:
                if init_map_bytes:
                    with open(os.path.join(tmp_dir, "init_map.bin"), "wb") as imf:
                        imf.write(init_map_bytes)
                meta_file = os.path.join(tmp_dir, "seg_meta.json")
                prev_total = 0
                if os.path.isfile(meta_file):
                    try:
                        with open(meta_file, "r", encoding="utf-8") as pmf:
                            prev_total = int((json.load(pmf) or {}).get("total_segments") or 0)
                    except Exception:
                        pass
                with open(meta_file, "w", encoding="utf-8") as mf:
                    json.dump({
                        "video_key": compute_video_key(url),
                        "total_segments": max(raw_total_count, prev_total) if 'raw_total_count' in locals() else max(total_all, prev_total),
                        "segment_start": s_idx,
                        "segment_end": e_idx,
                        "excluded_segments": sorted(all_excl) if 'all_excl' in locals() else [],
                        "indexing": "0based",
                        "expected_duration": round(expected_dur, 2),
                        "title": save_name,
                        "url": url,
                    }, mf, ensure_ascii=False, indent=2)
            except Exception:
                pass

            if self.on_log:
                enc_note = " (含 AES-128 加密自动解密)" if key_cache else ""
                dur_note = f" | 预计时长 {int(expected_dur)}s" if expected_dur > 0 else ""
                self.on_log(f"解析到 {total_segments} 个媒体分片{enc_note}{dur_note}，开始高并发下载...")

            downloaded_count = 0
            total_bytes_downloaded = 0
            ts_files = []  # (idx, disc_grp, ts_filename)
            downloaded_indices = set()
            lock = threading.Lock()
            py_start_time = time.time()
            last_log_t = 0.0

            def download_one(idx, ts_url, key_cfg, seg_seq, d_grp, b_range):
                nonlocal downloaded_count, total_bytes_downloaded, last_log_t, rate_limit_strikes
                if self._is_cancelled:
                    return
                ts_filename = os.path.join(tmp_dir, f"segment_{idx:05d}.ts")
                if os.path.exists(ts_filename) and os.path.getsize(ts_filename) > 0:
                    with lock:
                        downloaded_count += 1
                        downloaded_indices.add(idx)
                        total_bytes_downloaded += os.path.getsize(ts_filename)
                        ts_files.append((idx, d_grp, ts_filename))
                    return
                max_retries = 6 if (rate_limited or saw_rate_limit) else 4
                for retry in range(max_retries):
                    if self._is_cancelled:
                        return
                    content = smart_fetch(ts_url, timeout=15, byte_range=b_range)
                    if content and len(content) > 0:
                        if is_invalid_error_payload(content):
                            time.sleep(1)
                            continue
                        with rate_limit_lock:
                            if rate_limit_strikes > 0:
                                rate_limit_strikes = max(0, rate_limit_strikes - 1)
                        content = unwrap_media_bytes(content)
                        if key_cfg and key_cfg[0] == "AES-128":
                            key_bytes = key_cache.get(key_cfg[1], b"")
                            iv_bytes = key_cfg[2] if key_cfg[2] is not None else seg_seq.to_bytes(16, "big")
                            content = decrypt_aes128(content, key_bytes, iv_bytes)
                        tmp_seg_p = ts_filename + ".tmp"
                        with open(tmp_seg_p, "wb") as f:
                            f.write(content)
                        os.replace(tmp_seg_p, ts_filename)
                        global_rate_limiter.throttle(len(content), lambda: self._is_cancelled)
                        with lock:
                            downloaded_count += 1
                            downloaded_indices.add(idx)
                            total_bytes_downloaded += len(content)
                            ts_files.append((idx, d_grp, ts_filename))
                            pct = (downloaded_count / total_segments) * 98.0
                            now = time.time()
                            elapsed = max(now - py_start_time, 0.001)
                            spd_bps = total_bytes_downloaded / elapsed
                            spd_str = f"{spd_bps / (1024*1024):.2f} MB/s" if spd_bps > 1024*1024 else f"{spd_bps / 1024:.1f} KB/s"
                            rem_sec = int((total_segments - downloaded_count) / max(downloaded_count / elapsed, 0.001))
                            eta_str = f"{rem_sec // 3600:02d}:{(rem_sec % 3600) // 60:02d}:{rem_sec % 60:02d}"
                            
                            if self.on_progress:
                                self.on_progress(pct, spd_str, eta_str, total_bytes_downloaded, int(total_bytes_downloaded / max(pct / 100.0, 0.01)), downloaded_count, total_segments)

                            if now - last_log_t >= 2.5 and self.on_log:
                                last_log_t = now
                                self.on_log(f"[下载中] 已完成: {downloaded_count}/{total_segments} ({pct:.1f}%) | 速度: {spd_str} | 剩余: {eta_str}")
                        return
                    time.sleep(1)

            from concurrent.futures import ThreadPoolExecutor
            threads = int(self.task_data.get("thread_count") or config.get("max_threads_per_task", 8) or 8)
            if proxy:
                threads = min(max(threads, 2), 16)
            else:
                threads = min(max(threads, 4), 64)
            if rate_limited:
                threads = min(threads, 3)
                if self.on_log:
                    self.on_log(f"[防限流调优] 检测到目标站点存在 429 频率限制，原生引擎将并发降为 {threads} 线程并启用指数退避")
            with ThreadPoolExecutor(max_workers=threads) as executor:
                futures = [
                    executor.submit(download_one, idx, t_url, k_cfg, s_seq, d_grp, b_rng)
                    for idx, t_url, k_cfg, s_seq, d_grp, _sdur, b_rng in ts_entries
                ]
                for fut in futures:
                    fut.result()

            segments_only_mode = bool(self.task_data.get("segments_only")) or (self.task_data.get("auto_merge") is False)
            should_del_tmp = (not segments_only_mode) and bool(self.task_data.get("del_after_done", config.get("del_tmp_files", True)))

            if self._is_cancelled or self._is_paused:
                # 暂停时严格保留已下载分片，以便后续继续断点续传
                if self.on_finished:
                    self.on_finished(False, "任务已暂停" if self._is_paused else "任务已手动取消", "")
                return

            if downloaded_count < total_segments:
                # 严格保留已下载分片，精确汇总缺失 1-based 分片编号区间并在日志提示如何去浏览器补全合流
                missing_1based = sorted((idx + 1) for idx, *_ in ts_entries if idx not in downloaded_indices)
                _, miss_range_str = format_index_ranges(missing_1based)
                self.task_data["missing_segments_str"] = miss_range_str
                self.task_data["missing_segments_count"] = len(missing_1based)
                dir_short = os.path.basename(tmp_dir)
                if self.on_log:
                    self.on_log(f"[缺失分片统计] 共 {len(missing_1based)}/{total_segments} 个分片未下载成功，缺失区间: {miss_range_str}")
                    self.on_log(f"[浏览器补全指引] 已为您保留其余 {downloaded_count} 个已成功分片于目录「{dir_short}」！您可打开浏览器扩展「分片抓取与区间合并」，在「分片目录」下拉选择「{dir_short}」并仅补下 {miss_range_str}，即可自动结合已有分片封装为完整 MP4！")
                raise Exception(f"部分分片下载失败 (成功 {downloaded_count}/{total_segments}，缺失: {miss_range_str}，已保留于 {dir_short})")

            if segments_only_mode:
                dir_short = os.path.basename(tmp_dir)
                if self.on_log:
                    self.on_log(f"[仅下载分片模式] 已下载 {downloaded_count}/{total_segments} 个分片并保留于目录「{dir_short}」（按配置未执行 MP4 合并，可随时在扩展或分片管理中合并）")
                if self.on_progress:
                    self.on_progress(100.0, "分片已就绪", "", total_bytes_downloaded, total_bytes_downloaded, downloaded_count, total_segments)
                if self.on_finished:
                    self.on_finished(True, f"仅分片下载完成 ({downloaded_count}/{total_segments} 片，未合并) · 目录: {dir_short}", tmp_dir)
                return

            merge_scope = (self.task_data.get("merge_scope") or "with_existing").strip()
            merge_expected_dur = expected_dur
            if merge_scope == "with_existing":
                # 与同一视频此前已下载的历史分片合并（扫盘全部分片并按真实编号对齐 discontinuity 分组与期望总时长）
                merged_expected_dur, _, existing_groups = _inspect_tmp_m3u8_and_segments(tmp_dir)
                grouped_paths = existing_groups if existing_groups else []
                if merged_expected_dur > 0:
                    merge_expected_dur = merged_expected_dur
                if self.on_log and grouped_paths:
                    tot_merged_cnt = sum(len(g) for g in grouped_paths)
                    self.on_log(f"[合流模式] 已汇总同视频目录全部 {tot_merged_cnt} 个分片（含历史已有分片 + 本次下载分片，预计时长 {merge_expected_dur:.1f}s）准备合并...")
            else:
                # 仅合并本次下载的分片（同时保留目录内其它历史分片不被误删）
                ts_files.sort(key=lambda x: x[0])
                grouped_paths = []
                cur_grp_id = None
                for _, d_grp, f_path in ts_files:
                    if cur_grp_id != d_grp or not grouped_paths:
                        grouped_paths.append([f_path])
                        cur_grp_id = d_grp
                    else:
                        grouped_paths[-1].append(f_path)

            if not grouped_paths:
                raise Exception("未找到可用于合并的有效分片文件")

            cur_batch_1based = [(idx + 1) for idx, *_ in ts_entries]
            raw_base_or_name = (self.task_data.get("base_title") or save_name or "video").strip()
            resolved_name = resolve_merge_output_name(
                raw_base_or_name,
                merge_scope=merge_scope,
                seg_indices_1based=cur_batch_1based,
                fallback_start=s_idx,
                fallback_end=e_idx,
            )
            out_mp4 = os.path.join(save_dir, f"{resolved_name}.mp4")
            transcode_req = bool(self.task_data.get("transcode_mp4", False))
            if self.on_log:
                mode_lbl = "转码封装" if transcode_req else "无损混流"
                self.on_log(f"分片下载全部完成，正在调用 FFmpeg {mode_lbl}为标准 MP4: {out_mp4}")

            concat_ok, concat_err = merge_segments_to_mp4(
                grouped_paths,
                out_mp4,
                init_map_bytes=init_map_bytes,
                transcode=transcode_req,
                expected_duration=merge_expected_dur,
                work_dir=tmp_dir,
                on_log=self.on_log
            )

            # 若只合并本次部分分片且目录下还有其他历史分片，禁止整目录删除
            has_other_segs = False
            if merge_scope == "current_only":
                cur_set = {os.path.abspath(f) for g in grouped_paths for f in g}
                for dp, _, fns in os.walk(tmp_dir):
                    for fn in fns:
                        if fn.lower().endswith((".ts", ".m4s")):
                            if os.path.abspath(os.path.join(dp, fn)) not in cur_set:
                                has_other_segs = True
                                break
                    if has_other_segs:
                        break
            if should_del_tmp and concat_ok and not has_other_segs:
                shutil.rmtree(tmp_dir, ignore_errors=True)

            if concat_ok and os.path.exists(out_mp4) and os.path.getsize(out_mp4) > 1024:
                t_fmt = (self.task_data.get("target_format") or "").strip().lower()
                if t_fmt and t_fmt not in ("auto", "original", "keep"):
                    out_mp4 = convert_output_to_target_format(
                        out_mp4, t_fmt, on_log=self.on_log, del_src=True
                    )
                if self.on_progress:
                    self.on_progress(100.0, "完成", "", total_bytes_downloaded, total_bytes_downloaded, total_segments, total_segments)
                if self.on_finished:
                    self.on_finished(True, "内置流媒体引擎下载并合并成功", out_mp4)
            else:
                if self.on_finished:
                    self.on_finished(False, f"FFmpeg 合并失败: {concat_err}", "")

        except Exception as e:
            err_str = str(e)
            # 仅在明确出现 412 / 风控验证页特征时标记需人机验证（普通 403/429 可能是过期链或限流，误报会不断弹窗）
            if re.search(r"412|Precondition\s*Failed|sec\.bilibili\.com|验证码|人机验证|风控|cf-chl|captcha", err_str, re.I):
                try:
                    from .server import record_access_abnormality
                    verify_u = self.task_data.get("pageUrl") or self.task_data.get("referer") or self.task_data.get("url")
                    record_access_abnormality(self.task_data, reason=f"目标站点触发安全风控/人机验证: {err_str[:60]}", verification_url=verify_u)
                except Exception:
                    pass
                self.task_data["verification_required"] = True
                self.task_data["verification_url"] = self.task_data.get("pageUrl") or self.task_data.get("referer") or self.task_data.get("url")
                if self.on_log:
                    self.on_log("[安全风控告警] 目标站点触发安全风控/人机验证！请在客户端右键点击【去浏览器人机验证】并在浏览器中完成认证")
            if self.on_finished:
                self.on_finished(False, f"内置流媒体下载器异常: {e}", "")
