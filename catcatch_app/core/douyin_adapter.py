"""
抖音 PC 端独立适配（嗅探下载与链接解析共用）

抖音网页下发的视频直链分两类：
  1. 普通直链：如 https://v26-web.douyinvod.com/<id>/.../?a=6383&... 或
     https://www.douyin.com/aweme/v1/play/?video_id=...，不绑定浏览器会话，下载器带 UA 即可下载。
  2. 会话签名链：如 https://v11-web-prime.douyinvod.com/.../?...&is_ssr=1&tk=webid&signature=...，
     只对生成它的浏览器会话有效，下载器请求一律被 CDN 以 HTTP 403（空响应体）拒绝，这并不是人机验证。

浏览器扩展交给客户端的若恰是第 2 类，下载必然失败。本模块与安卓端保持同一思路：
识别分级 -> 逐条轻量探测，选第一条真正可下载的直链 -> 全部被拒时按视频 ID 经分享页重新解析。
"""
import re
from urllib.parse import urlparse

__all__ = [
    "DouyinSourceError",
    "is_douyin_media_url",
    "is_douyin_page_url",
    "douyin_url_tier",
    "is_signed_douyin_link",
    "rank_douyin_urls",
    "extract_aweme_id",
    "probe_media_url",
    "select_douyin_source",
]

# 会话签名链的标志参数（signature / tk=webid / is_ssr=1）
_SIGNED_PARAM_RE = re.compile(r"(?:^|&)(?:signature|tk|is_ssr)=", re.I)
_AWEME_ID_RES = (
    re.compile(r"/(?:video|note)/(\d{10,24})"),
    re.compile(r"[?&](?:modal_id|item_id|aweme_id|awemeId)=(\d{10,24})"),
)
_SITE_HOST_RE = re.compile(r"(?:^|\.)(?:douyin|iesdouyin)\.com$", re.I)
_VOD_HOST_RE = re.compile(r"(?:(?:^|\.)(?:douyinvod\.com|bytevcloudvod\.com|bytevod\.com|bytecdn\.cn|zjcdn\.com|amemv\.com|snssdk\.com)|(?:^|[.-])dy\.ixigua\.com)$", re.I)
_PLAY_PATH_RE = re.compile(r"/aweme/v\d+/play/?$", re.I)

# 单个来源最多逐条探测的候选数量（每条仅一个 1 字节的 Range 请求）
_MAX_PROBES_PER_SOURCE = 6


class DouyinSourceError(Exception):
    """所有候选直链均被 CDN 拒绝，且无法通过视频 ID 重新解析出可用直链"""


def _split(url):
    try:
        p = urlparse(str(url or ""))
        return (p.hostname or "").lower(), p.path or "", (p.query or "")
    except Exception:
        return "", "", ""


def is_douyin_media_url(url):
    """是否为抖音视频/音频 CDN 直链或 aweme 播放接口地址"""
    host, path, _q = _split(url)
    if not host:
        return False
    if _VOD_HOST_RE.search(host):
        return True
    return bool(_SITE_HOST_RE.search(host)) and bool(_PLAY_PATH_RE.search(path))


def is_douyin_page_url(url):
    """是否为抖音网页地址（视频页 / 推荐页 / 分享页）"""
    host, path, _q = _split(url)
    if not host or not _SITE_HOST_RE.search(host):
        return False
    return not _PLAY_PATH_RE.search(path)


def douyin_url_tier(url):
    """
    直链可下载性分级，数值越小越优先：
      0 = CDN 普通直链（下载器可直接下载）
      1 = aweme/v1/play 播放接口（需跟随一次重定向）或未知 CDN
      2 = 会话签名链（仅浏览器会话有效，下载器会被拒绝）
      9 = 非法地址
    """
    host, path, query = _split(url)
    if not host:
        return 9
    if _SIGNED_PARAM_RE.search(query) or "-prime." in host:
        return 2
    if _PLAY_PATH_RE.search(path):
        return 1
    if _VOD_HOST_RE.search(host):
        return 0
    return 1


def is_signed_douyin_link(url):
    return douyin_url_tier(url) == 2


def rank_douyin_urls(urls, limit=0):
    """去重并按可下载性分级稳定排序（同级保持原有画质顺序）"""
    out = []
    seen = set()
    for u in urls or []:
        if not u or not isinstance(u, str):
            continue
        u = u.strip()
        if not u.startswith(("http://", "https://")) or u in seen:
            continue
        seen.add(u)
        out.append(u)
    out.sort(key=douyin_url_tier)
    return out[:limit] if limit > 0 else out


def extract_aweme_id(*urls):
    """从视频页 / 推荐页 / 播放接口地址中提取抖音视频 ID (aweme_id)"""
    for u in urls:
        text = str(u or "")
        if not text:
            continue
        for rx in _AWEME_ID_RES:
            m = rx.search(text)
            if m:
                return m.group(1)
    return ""


def probe_media_url(session, url, headers=None, timeout=8.0):
    """用一个 1 字节的 Range 请求轻量探测直链是否真的可下载（不读取正文）"""
    info = {
        "url": url,
        "final_url": "",
        "ok": False,
        "status": 0,
        "size": 0,
        "accept_ranges": False,
        "content_type": "",
        "content_disposition": "",
        "is_html": False,
        "error": "",
    }
    probe_headers = {k: v for k, v in (headers or {}).items() if v}
    probe_headers["Range"] = "bytes=0-0"
    try:
        with session.get(url, headers=probe_headers, stream=True, timeout=timeout, allow_redirects=True) as r:
            info["status"] = int(r.status_code)
            info["final_url"] = r.url or url
            ct = (r.headers.get("Content-Type") or "").strip()
            info["content_type"] = ct
            info["content_disposition"] = (r.headers.get("Content-Disposition") or "").strip()
            info["is_html"] = "text/html" in ct.lower()
            m = re.search(r"/(\d+)\s*$", r.headers.get("Content-Range") or "")
            if m:
                info["size"] = int(m.group(1))
            if info["size"] <= 0:
                cl = (r.headers.get("Content-Length") or "").strip()
                if cl.isdigit() and r.status_code == 200:
                    info["size"] = int(cl)
            info["accept_ranges"] = (r.status_code == 206) or ("bytes" in (r.headers.get("Accept-Ranges") or "").lower())
            # 可下载判定：状态 200/206、非 HTML、且确有内容长度。
            # 抖音播放接口对失效的 video_id 会返回 200 + Content-Length: 0 的空响应，不能当作可下载。
            if r.status_code not in (200, 206):
                info["error"] = f"HTTP {r.status_code}"
            elif info["is_html"]:
                info["error"] = f"HTTP {r.status_code} 返回了网页而非媒体"
            elif info["size"] <= 0:
                info["error"] = f"HTTP {r.status_code} 空响应"
            else:
                info["ok"] = True
    except Exception as e:
        info["error"] = f"{type(e).__name__}: {e}"
    return info


def _probe_first_available(session, candidates, headers, on_log, what):
    """逐条探测候选直链，返回 (第一条可下载的探测信息或 None, 最后一次被 CDN 拒绝的 HTTP 状态码)"""
    last_status = 0
    for i, cand in enumerate(candidates):
        info = probe_media_url(session, cand, headers)
        if info["ok"]:
            if i > 0:
                on_log(f"[抖音适配] 已切换为可下载的{what}直链（第 {i + 1} 条候选）")
            return info, 0
        if info["status"] >= 400:
            last_status = info["status"]
        if i < len(candidates) - 1:
            reason = info["error"] or (f"HTTP {info['status']}" if info["status"] else "连接失败")
            on_log(f"[抖音适配] {what}候选直链 {i + 1}/{len(candidates)} 不可用（{reason}），尝试下一条…")
    return None, last_status


def _as_url_list(value, limit=12):
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, (list, tuple)):
        return []
    return [str(u).strip() for u in value if isinstance(u, str) and u.strip()][:limit]


def select_douyin_source(task_data, session, headers, url, audio_url="", on_log=None):
    """
    为一个抖音下载任务选出真正可下载的视频直链（及独立音轨直链）。
    返回: {
        "video_url", "audio_url",           # 最终用于下载的直链（已跟随重定向；audio_url 为空表示无可用音轨）
        "video_probe", "audio_probe",       # 1 字节 Range 探测信息（audio_probe 可能为 None）
        "video_headers", "audio_headers",   # 探测成功时所用的请求头，下载时应原样沿用
        "switched", "aweme_id",
    }
    全部候选被拒且无法重新解析时抛出 DouyinSourceError。
    """
    log = (lambda m: on_log(m)) if callable(on_log) else (lambda m: None)
    headers = dict(headers or {})
    if is_douyin_media_url(url) and is_signed_douyin_link(url):
        log("[抖音适配] 嗅探到的是浏览器会话签名直链（仅对该浏览器会话有效，下载器请求会被 CDN 拒绝），正在改用普通直链…")
    elif is_douyin_media_url(url):
        log("[抖音适配] 正在校验视频直链是否可下载…")

    aweme_id = str(task_data.get("aweme_id") or task_data.get("awemeId") or "").strip()
    if not aweme_id:
        aweme_id = extract_aweme_id(
            task_data.get("pageUrl") or "", task_data.get("referer") or "", url, audio_url
        )

    video_cands = rank_douyin_urls([url] + _as_url_list(task_data.get("video_url_list")))
    audio_cands = rank_douyin_urls([audio_url] + _as_url_list(task_data.get("audio_url_list")))

    # 1. 优先探测任务自带直链与扩展随任务传来的候选链接（普通直链排前，签名链排最后）
    chosen, last_status = _probe_first_available(session, video_cands[:_MAX_PROBES_PER_SOURCE], headers, log, "视频")
    chosen_headers = dict(headers)

    # 2. 全部被拒：按视频 ID 经分享页重新解析出新的普通直链（与安卓端同一兜底思路）
    fresh = None
    fresh_hdrs = fresh_headers()
    if chosen is None:
        fresh = _resolve_fresh(aweme_id, log)
        if fresh:
            re_cands = rank_douyin_urls(fresh.get("video_urls"))[:_MAX_PROBES_PER_SOURCE]
            chosen, st = _probe_first_available(session, re_cands, fresh_hdrs, log, "重新解析的视频")
            if chosen is not None:
                chosen_headers = dict(fresh_hdrs)
            last_status = st or last_status

    # 3. 独立音轨同理（抖音部分清晰度为音画分离，音轨同样可能是会话签名链）
    need_audio = bool(audio_cands)
    audio_chosen = None
    audio_headers = dict(headers)
    if chosen is not None and need_audio:
        audio_chosen, _a_status = _probe_first_available(session, audio_cands[:_MAX_PROBES_PER_SOURCE], headers, log, "音频")
        if audio_chosen is None:
            fresh = fresh or _resolve_fresh(aweme_id, log)
            if fresh:
                re_audio = rank_douyin_urls(fresh.get("audio_urls"))[:_MAX_PROBES_PER_SOURCE]
                audio_chosen, _ = _probe_first_available(session, re_audio, fresh_hdrs, log, "重新解析的音频")
                if audio_chosen is not None:
                    audio_headers = dict(fresh_hdrs)

    if chosen is None:
        if not last_status:
            detail = "候选链接均无法下载（网络错误、超时或空响应），按视频 ID 重新解析也未成功" if aweme_id else "候选链接均无法下载（网络错误、超时或空响应），且未能取得视频 ID 进行重新解析"
        elif not aweme_id:
            detail = f"CDN 以 HTTP {last_status} 拒绝了全部候选链接，且未能取得视频 ID 进行重新解析"
        else:
            detail = f"CDN 以 HTTP {last_status} 拒绝了全部候选链接，按视频 ID 重新解析也未获得可用直链"
        raise DouyinSourceError(f"抖音直链均不可下载：{detail}。请在浏览器中重新播放该视频后再试")

    video_url = chosen["final_url"] or chosen["url"]
    if chosen["size"]:
        size_mb = chosen["size"] / 1048576
        log(f"[抖音适配] 已锁定可下载的视频直链（{size_mb:.2f} MB{'，支持多线程分块' if chosen['accept_ranges'] else '，单流下载'}）")
    else:
        log("[抖音适配] 已锁定可下载的视频直链")
    if need_audio and audio_chosen is None:
        log("[抖音适配] 独立音轨直链均不可用，将仅下载视频轨（若视频轨自带声音则保留原声）")

    new_audio_url = ((audio_chosen["final_url"] or audio_chosen["url"]) if audio_chosen is not None else "")
    return {
        "video_url": video_url,
        "audio_url": new_audio_url,
        "video_probe": chosen,
        "audio_probe": audio_chosen,
        "video_headers": chosen_headers,
        "audio_headers": audio_headers,
        "switched": video_url != (url or ""),
        "aweme_id": aweme_id,
    }


def fresh_headers():
    """分享页解析出的普通直链不绑定会话，使用移动端 UA 即可"""
    ua = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1"
    return {"User-Agent": ua, "Referer": "https://www.douyin.com/"}


def _resolve_fresh(aweme_id, log):
    """按视频 ID 经分享页重新解析普通直链，失败返回 None"""
    if not aweme_id:
        return None
    log(f"[抖音适配] 嗅探到的直链均被 CDN 拒绝，正在按视频 ID 重新解析普通直链（aweme_id={aweme_id}）…")
    try:
        from .video_parser import resolve_douyin_by_aweme_id
        res = resolve_douyin_by_aweme_id(aweme_id)
    except Exception as e:
        log(f"[抖音适配] 按视频 ID 重新解析失败: {type(e).__name__}: {e}")
        return None
    if not res or not res.get("success") or not res.get("video_urls"):
        log(f"[抖音适配] 按视频 ID 重新解析未得到可用直链{((': ' + str(res.get('error'))) if res and res.get('error') else '')}")
        return None
    log(f"[抖音适配] 重新解析成功，获得 {len(res['video_urls'])} 条视频直链、{len(res['audio_urls'])} 条音轨直链")
    return res
