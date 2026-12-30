"""
CatCatch Downloader - Embedded HTTP IPC & Mobile WebUI Server
提供本地 RESTful API 服务，与浏览器插件无缝双向互通
支持手机局域网无线连接、扫码推流与远程任务控制
默认监听: 0.0.0.0:18910
"""
import os
import json
import re
import time
import glob
import hashlib
import zipfile
import io
import base64
import uuid
import shutil
import subprocess
import threading
import socketserver
import requests
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs, unquote, urljoin

from .config import config, detect_local_active_proxies, get_temp_segments_dir, detect_system_proxy, ROOT_DIR, APP_VERSION, clean_filename
from .task_manager import task_manager
from .ffmpeg_engine import is_ffmpeg_available, get_ffmpeg_path, merge_segments_to_mp4, probe_media_info
from .cache_cleaner import get_fragment_folders, clean_all_fragment_folders, delete_fragment_folder
from .download_file import format_size

# 浏览器爬取端会话凭证与 Token 刷新共享池 (跟随爬取视频的真实浏览器特征)
BROWSER_COOKIE_POOL = {}
TOKEN_REFRESH_REQUESTS = set()
ABNORMAL_ACCESS_REPORTS = {}
_TOKEN_LOCK = threading.Lock()
_SEG_META_LOCKS = {}
_SEG_META_LOCKS_GUARD = threading.Lock()

def _get_seg_meta_lock(folder_path: str) -> threading.Lock:
    key = os.path.abspath(folder_path or "").lower()
    with _SEG_META_LOCKS_GUARD:
        lk = _SEG_META_LOCKS.get(key)
        if lk is None:
            lk = threading.Lock()
            _SEG_META_LOCKS[key] = lk
        return lk

def _atomic_write_json(path: str, payload: dict):
    tmp_p = f"{path}.tmp.{os.getpid()}.{threading.get_ident()}"
    with open(tmp_p, "w", encoding="utf-8") as wf:
        json.dump(payload, wf, ensure_ascii=False, indent=2)
    os.replace(tmp_p, path)

def request_browser_token_refresh(domain):
    if not domain:
        return
    with _TOKEN_LOCK:
        TOKEN_REFRESH_REQUESTS.add(domain)

def get_cached_browser_credentials(domain):
    if not domain:
        return None
    with _TOKEN_LOCK:
        return BROWSER_COOKIE_POOL.get(domain)

def _is_direct_media_or_api_url(u: str) -> bool:
    if not u:
        return True
    low = str(u).lower().split("?", 1)[0]
    if any(low.endswith(ext) for ext in (".m3u8", ".mpd", ".ts", ".m4s", ".mp4", ".flv", ".webm", ".mp3", ".m4a")):
        return True
    try:
        host = (urlparse(u).hostname or "").lower()
        if host.startswith(("api.", "cdn.", "v1", "v2", "v3", "upos-", "mcdn.")):
            return True
    except Exception:
        pass
    return False


def _root_domain(host: str) -> str:
    h = (host or "").strip().lower().lstrip(".")
    parts = [p for p in h.split(".") if p]
    if len(parts) <= 2:
        return h
    if parts[-2] in ("com", "net", "org", "gov", "edu", "co") and len(parts[-1]) == 2 and len(parts) >= 3:
        return ".".join(parts[-3:])
    return ".".join(parts[-2:])


def record_access_abnormality(task_data, reason="检测到目标站点触发访问异常或人机验证", verification_url=""):
    page_u = task_data.get("pageUrl") or task_data.get("referer") or ""
    raw_u = task_data.get("url") or ""
    ref = page_u if (page_u and not _is_direct_media_or_api_url(page_u)) else (raw_u or page_u)
    dom = ""
    try:
        dom = urlparse(ref).hostname or ""
    except Exception:
        pass
    if not dom:
        try:
            dom = urlparse(raw_u).hostname or ""
        except Exception:
            pass
    # 优先使用可直接在浏览器打开验证的网页地址（避免跳到 m3u8 / api / cdn 直链）
    if not verification_url or _is_direct_media_or_api_url(verification_url):
        if page_u and not _is_direct_media_or_api_url(page_u):
            verification_url = page_u
        elif dom:
            root = _root_domain(dom)
            verification_url = f"https://www.{root}/" if root else f"https://{dom}/"
    report = {
        "task_id": task_data.get("id"),
        "domain": dom,
        "root_domain": _root_domain(dom),
        "title": task_data.get("title") or task_data.get("save_name") or "未命名任务",
        "reason": reason,
        "verification_url": verification_url,
        "time": time.time()
    }
    with _TOKEN_LOCK:
        if dom:
            ABNORMAL_ACCESS_REPORTS[dom] = report
            TOKEN_REFRESH_REQUESTS.add(dom)
        elif task_data.get("id"):
            ABNORMAL_ACCESS_REPORTS[str(task_data.get("id"))] = report
    return report

def clear_access_abnormality(domain_or_task_id=""):
    key = (domain_or_task_id or "").strip().lower()
    root_k = _root_domain(key) if "." in key else ""
    with _TOKEN_LOCK:
        if not key:
            ABNORMAL_ACCESS_REPORTS.clear()
            TOKEN_REFRESH_REQUESTS.clear()
            return
        for k, v in list(ABNORMAL_ACCESS_REPORTS.items()):
            kd = str(k).lower()
            vd = str(v.get("domain") or "").lower()
            vr = str(v.get("root_domain") or _root_domain(vd)).lower()
            vt = str(v.get("task_id") or "").lower()
            if (
                key in (kd, vd, vr, vt)
                or (root_k and (vr == root_k or vd.endswith("." + root_k)))
            ):
                del ABNORMAL_ACCESS_REPORTS[k]
        for td in list(TOKEN_REFRESH_REQUESTS):
            tl = str(td).lower()
            if tl == key or (root_k and (tl == root_k or tl.endswith("." + root_k))):
                TOKEN_REFRESH_REQUESTS.discard(td)

_PREVIEW_SOURCES = {}
_PREVIEW_LOCK = threading.Lock()


def get_active_abnormal_reports():
    with _TOKEN_LOCK:
        return list(ABNORMAL_ACCESS_REPORTS.values())


MOBILE_HTML = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no">
<title>星流 (StarStream) - 手机无线推流工作台</title>
<style>
* { box-sizing: border-box; margin: 0; padding: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }
body { background: #090a0f; color: #f4f4f5; padding: 16px; min-height: 100vh; }
.header { display: flex; align-items: center; justify-content: space-between; padding-bottom: 16px; border-bottom: 1px solid #27272a; margin-bottom: 20px; }
.brand { display: flex; align-items: center; gap: 10px; }
.logo-icon { width: 34px; height: 34px; background: linear-gradient(135deg, #38bdf8, #818cf8); border-radius: 9px; display: flex; align-items: center; justify-content: center; font-weight: bold; color: #fff; font-size: 18px; box-shadow: 0 2px 8px rgba(56, 189, 248, 0.4); }
.brand-name { font-size: 19px; font-weight: 700; background: linear-gradient(135deg, #38bdf8, #a78bfa); -webkit-background-clip: text; -webkit-text-fill-color: transparent; }
.badge { background: rgba(34, 197, 94, 0.15); color: #4ade80; border: 1px solid rgba(34, 197, 94, 0.3); padding: 5px 12px; border-radius: 20px; font-size: 12px; font-weight: 600; display: flex; align-items: center; gap: 6px; }
.dot { width: 8px; height: 8px; background: #22c55e; border-radius: 50%; box-shadow: 0 0 6px #22c55e; }
.card { background: #18181b; border: 1px solid #27272a; border-radius: 14px; padding: 18px; margin-bottom: 20px; box-shadow: 0 4px 20px rgba(0,0,0,0.3); }
.card-title { font-size: 15px; font-weight: 600; color: #e4e4e7; margin-bottom: 12px; display: flex; align-items: center; gap: 8px; }
.input-group { margin-bottom: 12px; }
.input-label { display: block; font-size: 12px; color: #a1a1aa; margin-bottom: 6px; }
input[type="text"] { width: 100%; background: #090a0f; border: 1px solid #3f3f46; border-radius: 8px; padding: 12px 14px; color: #fff; font-size: 14px; outline: none; transition: border 0.2s; }
input[type="text"]:focus { border-color: #38bdf8; }
.btn { width: 100%; padding: 13px; border: none; border-radius: 8px; font-size: 15px; font-weight: 600; cursor: pointer; transition: transform 0.1s, opacity 0.2s; display: flex; align-items: center; justify-content: center; gap: 8px; }
.btn-primary { background: linear-gradient(135deg, #3875f6, #6366f1); color: #fff; box-shadow: 0 4px 12px rgba(56, 117, 246, 0.3); }
.btn-primary:active { transform: scale(0.98); opacity: 0.9; }
.toast { display: none; padding: 10px 14px; border-radius: 8px; font-size: 13px; margin-top: 10px; text-align: center; }
.toast.success { display: block; background: rgba(34, 197, 94, 0.15); color: #4ade80; border: 1px solid rgba(34, 197, 94, 0.3); }
.toast.error { display: block; background: rgba(239, 68, 68, 0.15); color: #f87171; border: 1px solid rgba(239, 68, 68, 0.3); }
.task-item { background: #121316; border: 1px solid #27272a; border-radius: 10px; padding: 14px; margin-bottom: 10px; }
.task-header { display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 8px; }
.task-title { font-size: 14px; font-weight: 600; color: #f4f4f5; max-width: 75%; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.status-tag { font-size: 11px; padding: 2px 8px; border-radius: 4px; font-weight: 600; }
.st-downloading { background: rgba(56, 117, 246, 0.2); color: #60a5fa; }
.st-completed { background: rgba(34, 197, 94, 0.2); color: #4ade80; }
.st-error { background: rgba(239, 68, 68, 0.2); color: #f87171; }
.st-waiting { background: rgba(245, 158, 11, 0.2); color: #fbbf24; }
.st-paused { background: rgba(161, 161, 170, 0.2); color: #a1a1aa; }
.progress-bar-bg { width: 100%; height: 6px; background: #27272a; border-radius: 3px; overflow: hidden; margin-bottom: 8px; }
.progress-bar-fill { height: 100%; background: linear-gradient(90deg, #38bdf8, #818cf8); border-radius: 3px; transition: width 0.3s; }
.task-meta { display: flex; justify-content: space-between; font-size: 12px; color: #a1a1aa; }
.task-actions { margin-top: 8px; display: flex; justify-content: flex-end; gap: 8px; }
.btn-mini { padding: 4px 10px; font-size: 11px; border-radius: 5px; border: 1px solid #3f3f46; background: #27272a; color: #e4e4e7; cursor: pointer; }
.btn-mini:active { transform: scale(0.96); }
.btn-mini.primary { background: rgba(56, 117, 246, 0.25); border-color: #3875f6; color: #60a5fa; }
.btn-mini.danger { background: rgba(239, 68, 68, 0.15); border-color: rgba(239, 68, 68, 0.4); color: #f87171; }
.empty-tip { text-align: center; color: #71717a; font-size: 13px; padding: 20px 0; }
</style>
</head>
<body>
<div class="header">
  <div class="brand">
    <div class="logo-icon"><svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2"><polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2"/></svg></div>
    <div class="brand-name">星流 StarStream</div>
  </div>
  <div class="badge"><div class="dot"></div>电脑极速互联</div>
</div>

<div class="card">
  <div class="card-title">手机无线推流到电脑下载</div>
  <div class="input-group">
    <label class="input-label">视频地址 (支持 B站、抖音、快手、小红书、M3U8直链):</label>
    <input type="text" id="urlInput" placeholder="长按粘贴视频分享链接或网页地址...">
  </div>
  <div class="input-group">
    <label class="input-label">保存名称 (选填，留空将自动联网解析标题):</label>
    <input type="text" id="nameInput" placeholder="默认自动解析">
  </div>
  <button class="btn btn-primary" id="pushBtn" onclick="pushTask()">立即推送到电脑下载</button>
  <div class="toast" id="toastMsg"></div>
</div>

<div class="card">
  <div class="card-title">电脑实时任务状态 (<span id="taskCount">0</span>)</div>
  <div id="taskList">
    <div class="empty-tip">正在同步电脑端任务...</div>
  </div>
</div>

<script>
async function pushTask() {
  const url = document.getElementById('urlInput').value.trim();
  const name = document.getElementById('nameInput').value.trim();
  const btn = document.getElementById('pushBtn');
  if (!url) {
    showToast('请输入有效的视频链接！', 'error');
    return;
  }
  btn.disabled = true;
  btn.innerText = '正在推送到电脑...';
  try {
    const resp = await fetch('/api/tasks', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ url: url, title: name || 'video' })
    });
    const res = await resp.json();
    if (res.success) {
      showToast('已成功推送到电脑！正在自动开启解析与下载', 'success');
      document.getElementById('urlInput').value = '';
      document.getElementById('nameInput').value = '';
      loadTasks();
    } else {
      showToast(res.error || '推送失败，请检查链接', 'error');
    }
  } catch (e) {
    showToast('连接电脑失败: ' + e, 'error');
  } finally {
    btn.disabled = false;
    btn.innerText = '立即推送到电脑下载';
  }
}

async function taskAction(id, action) {
  try {
    await fetch('/api/tasks/' + id + '/action', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ action: action })
    });
    loadTasks();
  } catch (e) {}
}

function showToast(text, type) {
  const t = document.getElementById('toastMsg');
  t.innerText = text;
  t.className = 'toast ' + type;
  setTimeout(() => { t.className = 'toast'; }, 5000);
}

let pollTimer = null;
let isDocumentVisible = true;

document.addEventListener('visibilitychange', () => {
  isDocumentVisible = !document.hidden;
  if (isDocumentVisible) {
    loadTasks();
  }
});

function scheduleNextPoll(intervalMs) {
  if (pollTimer) clearTimeout(pollTimer);
  pollTimer = setTimeout(loadTasks, intervalMs);
}

async function loadTasks() {
  if (!isDocumentVisible) {
    scheduleNextPoll(3000);
    return;
  }
  try {
    const resp = await fetch('/api/mobile/tasks');
    const res = await resp.json();
    if (res.success) {
      const tasks = res.tasks || [];
      document.getElementById('taskCount').innerText = res.total !== undefined ? res.total : tasks.length;
      renderTasks(tasks);
      const hasActive = tasks.some(t => t.status === 'downloading');
      scheduleNextPoll(hasActive ? 1500 : 4000);
      return;
    }
  } catch (e) {}
  scheduleNextPoll(4000);
}

function renderTasks(tasks) {
  const container = document.getElementById('taskList');
  if (!tasks || tasks.length === 0) {
    container.innerHTML = '<div class="empty-tip">暂无下载任务</div>';
    return;
  }
  let html = '';
  for (const t of tasks.slice(0, 25)) {
    const prog = (t.progress || 0).toFixed(1);
    const speed = t.speed || (t.status === 'downloading' ? '计算中...' : '');
    const stClass = 'st-' + (t.status || 'waiting');
    const stText = { downloading: '下载中', completed: '已完成', error: '失败', paused: '已暂停', waiting: '排队中' }[t.status] || t.status;
    html += `
      <div class="task-item">
        <div class="task-header">
          <div class="task-title" title="${t.title || 'video'}">${t.title || t.save_name || 'video'}</div>
          <span class="status-tag ${stClass}">${stText}</span>
        </div>
        <div class="progress-bar-bg">
          <div class="progress-bar-fill" style="width: ${prog}%"></div>
        </div>
        <div class="task-meta">
          <span>进度: ${prog}%</span>
          <span>${speed ? '速度: ' + speed : ''}</span>
        </div>
        <div class="task-actions">
          ${t.status === 'downloading'
            ? `<button class="btn-mini" onclick="taskAction('${t.id}', 'pause')">暂停</button>`
            : (t.status === 'paused' || t.status === 'error' ? `<button class="btn-mini primary" onclick="taskAction('${t.id}', 'start')">开始</button>` : '')
          }
          <button class="btn-mini danger" onclick="taskAction('${t.id}', 'delete')">删除</button>
        </div>
      </div>
    `;
  }
  container.innerHTML = html;
}

loadTasks();
</script>
</body>
</html>
"""


_STATUS_CACHE = {
    "ffmpeg": (True, "Ready"),
    "proxies": [],
    "proxies_time": 0,
    "effective_proxy": "",
    "effective_proxy_time": 0
}

def _refresh_proxies_bg():
    try:
        _STATUS_CACHE["proxies"] = detect_local_active_proxies()
    except Exception:
        pass
    _STATUS_CACHE["proxies_time"] = time.time()

def _refresh_ffmpeg_bg():
    try:
        _STATUS_CACHE["ffmpeg"] = is_ffmpeg_available()
    except Exception:
        pass

def _get_cached_ffmpeg():
    return _STATUS_CACHE["ffmpeg"]

def _get_cached_proxies():
    now = time.time()
    if not _STATUS_CACHE["proxies"] or now - _STATUS_CACHE["proxies_time"] > 30:
        _STATUS_CACHE["proxies_time"] = now
        threading.Thread(target=_refresh_proxies_bg, daemon=True).start()
    return _STATUS_CACHE["proxies"]

def _get_cached_effective_proxy():
    now = time.time()
    if not _STATUS_CACHE["effective_proxy"] or now - _STATUS_CACHE["effective_proxy_time"] > 20:
        try:
            _STATUS_CACHE["effective_proxy"] = config.get_effective_proxy(validate=False)
        except Exception:
            _STATUS_CACHE["effective_proxy"] = ""
        _STATUS_CACHE["effective_proxy_time"] = now
    return _STATUS_CACHE["effective_proxy"]


class CatCatchHTTPHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        # 屏蔽默认标准输出刷屏，避免干扰控制台
        return

    def _send_cors_headers(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, HEAD, POST, OPTIONS, PUT, DELETE")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization, X-Requested-With, Range")
        self.send_header("Access-Control-Expose-Headers", "Content-Length, Content-Range, Accept-Ranges, Content-Type")

    def _send_json_response(self, code, data):
        self.send_response(code)
        self._send_cors_headers()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.end_headers()
        self.wfile.write(json.dumps(data, ensure_ascii=False).encode("utf-8"))

    def _send_html_response(self, code, html_text):
        self.send_response(code)
        self._send_cors_headers()
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(html_text.encode("utf-8"))

    def do_OPTIONS(self):
        self.send_response(200)
        self._send_cors_headers()
        self.end_headers()

    def do_HEAD(self):
        parsed = urlparse(self.path)
        path = parsed.path
        if path.startswith("/api/preview/stream/"):
            tok = path.split("/api/preview/stream/", 1)[1].split(".")[0].strip("/")
            self._handle_preview_stream(tok, is_audio=False, head_only=True)
            return
        elif path.startswith("/api/preview/audio/"):
            tok = path.split("/api/preview/audio/", 1)[1].split(".")[0].strip("/")
            self._handle_preview_stream(tok, is_audio=True, head_only=True)
            return
        elif path.startswith("/api/preview/transcode/"):
            self.send_response(200)
            self._send_cors_headers()
            self.send_header("Content-Type", "video/mp4")
            self.send_header("Accept-Ranges", "none")
            self.end_headers()
            return
        self.send_response(200)
        self._send_cors_headers()
        self.end_headers()

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        accept = self.headers.get("Accept", "")

        if path in ["/", "/web"]:
            if "application/json" in accept and "text/html" not in accept:
                self._send_status_json()
            else:
                self._send_html_response(200, MOBILE_HTML)
            return

        elif path == "/api/status":
            self._send_status_json()
            return

        elif path == "/api/site-prefs":
            qs_sp = parse_qs(parsed.query)
            q_url = (qs_sp.get("url", [""])[0] or "").strip()
            self._send_json_response(200, {
                "success": True,
                "site_configs": config.get("site_configs") or {},
                "site_config": config.get_site_config(q_url) if q_url else (config.get("site_configs") or {}),
                "preferences": config.get_site_preferences(q_url),
            })
            return

        elif path == "/api/fragments":
            from .download_stream import inspect_segment_folder_gaps, compute_video_key
            qs_f = parse_qs(parsed.query)
            q_url = (qs_f.get("url", [""])[0] or "").strip()
            q_vkey = compute_video_key(q_url) if q_url else ""
            frags = get_fragment_folders()
            total_sz = sum(f.get("size", 0) for f in frags)
            enriched = []
            matched_folder = None
            for f in frags:
                item_f = dict(f)
                item_f["size_formatted"] = format_size(f.get("size", 0))
                item_f["file_count"] = f.get("ts_count", 0)
                gaps = inspect_segment_folder_gaps(f.get("path"))
                item_f["total_segments"] = gaps.get("total_segments", 0)
                item_f["missing_count"] = gaps.get("missing_count", 0)
                item_f["missing_ranges"] = gaps.get("missing_ranges", "")
                item_f["first_missing_range"] = gaps.get("first_missing_range")
                is_match = False
                if q_vkey and f.get("name", "").startswith(f"vid_{q_vkey}"):
                    is_match = True
                elif q_url:
                    meta_p = os.path.join(f.get("path", ""), "seg_meta.json")
                    if os.path.isfile(meta_p):
                        try:
                            with open(meta_p, "r", encoding="utf-8") as mf:
                                m_d = json.load(mf) or {}
                            if (q_vkey and m_d.get("video_key") == q_vkey) or (m_d.get("url") == q_url):
                                is_match = True
                        except Exception:
                            pass
                item_f["is_video_match"] = is_match
                if is_match and matched_folder is None:
                    matched_folder = item_f
                enriched.append(item_f)
            self._send_json_response(200, {
                "success": True,
                "temp_segments_dir": get_temp_segments_dir(),
                "count": len(enriched),
                "folder_count": len(enriched),
                "total_size": total_sz,
                "total_size_formatted": format_size(total_sz),
                "matched_folder": matched_folder,
                "folders": enriched
            })
            return

        elif path == "/api/mobile/tasks":
            # 专为移动端无线扫码推流设计的超轻量级精简接口 (过滤庞大日志文本，解决手机 WiFi 轮询卡顿)
            tasks = task_manager.get_all_tasks()
            lite_tasks = []
            for t in tasks[:30]:
                lite_tasks.append({
                    "id": t.get("id"),
                    "title": t.get("title") or t.get("save_name") or "video",
                    "status": t.get("status", "waiting"),
                    "progress": round(float(t.get("progress") or 0.0), 1),
                    "speed": t.get("speed") or "",
                    "media_type": t.get("media_type") or "m3u8"
                })
            self._send_json_response(200, {
                "success": True,
                "tasks": lite_tasks,
                "total": len(tasks)
            })
            return

        elif path == "/api/tasks":
            tasks = task_manager.get_all_tasks()
            self._send_json_response(200, {
                "success": True,
                "tasks": tasks[:50]
            })
            return

        elif path == "/api/browser/token-requests":
            with _TOKEN_LOCK:
                domains = list(TOKEN_REFRESH_REQUESTS)
            self._send_json_response(200, {"success": True, "domains": domains})
            return

        elif path == "/api/browser/cookies":
            with _TOKEN_LOCK:
                pool_copy = dict(BROWSER_COOKIE_POOL)
            self._send_json_response(200, {"success": True, "cookies": pool_copy})
            return

        elif path == "/api/browser/abnormal-access":
            reports = get_active_abnormal_reports()
            self._send_json_response(200, {"success": True, "reports": reports})
            return

        elif path == "/api/update/android/info":
            self._send_android_update_info()
            return

        elif path == "/api/update/android/latest.apk":
            self._serve_android_latest_apk()
            return

        elif path == "/api/update/pc/info":
            self._send_json_response(200, {
                "success": True,
                "version": APP_VERSION,
                "downloadUrl": "/api/update/pc/latest.zip",
            })
            return

        elif path == "/api/update/pc/latest.zip":
            self._serve_pc_latest_zip()
            return

        elif path.startswith("/api/preview/stream/"):
            tok = path.split("/api/preview/stream/", 1)[1].split(".")[0].strip("/")
            self._handle_preview_stream(tok, is_audio=False, head_only=False)
            return

        elif path.startswith("/api/preview/audio/"):
            tok = path.split("/api/preview/audio/", 1)[1].split(".")[0].strip("/")
            self._handle_preview_stream(tok, is_audio=True, head_only=False)
            return

        elif path.startswith("/api/preview/transcode/"):
            tok = path.split("/api/preview/transcode/", 1)[1].split(".")[0].strip("/")
            self._handle_preview_transcode(tok)
            return

        elif path == "/api/preview/seg":
            qs_p = parse_qs(parsed.query)
            tok = (qs_p.get("t", [""])[0] or "").strip()
            enc_u = (qs_p.get("u", [""])[0] or "").strip()
            self._handle_preview_segment(tok, enc_u)
            return

        self._send_json_response(404, {"error": "Not Found"})

    def _find_latest_android_apk(self):
        """查找本机最新的 StarStream Android APK 并读取版本元信息"""
        ver_name = "3.3.3"
        ver_code = 333
        gradle_path = os.path.join(ROOT_DIR, "android_app", "app", "build.gradle.kts")
        if os.path.isfile(gradle_path):
            try:
                with open(gradle_path, "r", encoding="utf-8", errors="ignore") as f:
                    gtxt = f.read()
                m_code = re.search(r'versionCode\s*=\s*(\d+)', gtxt)
                m_name = re.search(r'versionName\s*=\s*"([^"]+)"', gtxt)
                if m_code:
                    ver_code = int(m_code.group(1))
                if m_name:
                    ver_name = m_name.group(1).strip()
            except Exception:
                pass

        candidates = []
        for pattern in [
            os.path.join(ROOT_DIR, "android_app", "app", "build", "outputs", "apk", "release", "*.apk"),
            os.path.join(ROOT_DIR, "android_app", "app", "build", "outputs", "apk", "debug", "*.apk"),
            os.path.join(ROOT_DIR, "StarStream-Android-*.apk"),
        ]:
            for p in glob.glob(pattern):
                if os.path.isfile(p) and os.path.getsize(p) > 1024 * 1024:
                    candidates.append(p)
        # Prefer newest modified APK (prioritizing Gradle freshly built output if newer)
        candidates.sort(key=lambda p: os.path.getmtime(p), reverse=True)
        apk_path = candidates[0] if candidates else ""
        return apk_path, ver_name, ver_code

    def _send_android_update_info(self):
        apk_path, ver_name, ver_code = self._find_latest_android_apk()
        info = {
            "success": True,
            "versionName": ver_name,
            "versionCode": ver_code,
            "apkAvailable": bool(apk_path),
            "apkName": os.path.basename(apk_path) if apk_path else "",
            "size": os.path.getsize(apk_path) if apk_path else 0,
            "downloadUrl": "/api/update/android/latest.apk",
        }
        self._send_json_response(200, info)

    def _serve_android_latest_apk(self):
        apk_path, _, _ = self._find_latest_android_apk()
        if not apk_path or not os.path.isfile(apk_path):
            self._send_json_response(404, {"success": False, "error": "本地未找到已编译的 Android APK 文件"})
            return
        try:
            fsize = os.path.getsize(apk_path)
            self.send_response(200)
            self._send_cors_headers()
            self.send_header("Content-Type", "application/vnd.android.package-archive")
            self.send_header("Content-Disposition", f'attachment; filename="{os.path.basename(apk_path)}"')
            self.send_header("Content-Length", str(fsize))
            self.end_headers()
            with open(apk_path, "rb") as f:
                while True:
                    chunk = f.read(256 * 1024)
                    if not chunk:
                        break
                    self.wfile.write(chunk)
        except Exception:
            pass

    def _serve_pc_latest_zip(self):
        pre_zip = os.path.join(ROOT_DIR, "StarStream_Update.zip")
        if os.path.isfile(pre_zip) and os.path.getsize(pre_zip) > 1024:
            try:
                self.send_response(200)
                self._send_cors_headers()
                self.send_header("Content-Type", "application/zip")
                self.send_header("Content-Length", str(os.path.getsize(pre_zip)))
                self.end_headers()
                with open(pre_zip, "rb") as f:
                    while True:
                        chunk = f.read(256 * 1024)
                        if not chunk:
                            break
                        self.wfile.write(chunk)
                return
            except Exception:
                return
        # 动态打包核心源码供局域网客户端直接拉取覆盖
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
            for rel in ["run_app.py", "requirements.txt", "StarStream.spec"]:
                fp = os.path.join(ROOT_DIR, rel)
                if os.path.isfile(fp):
                    zf.write(fp, rel)
            for folder in ["catcatch_app", "m3u8-sniffer-extension"]:
                base_dir = os.path.join(ROOT_DIR, folder)
                if not os.path.isdir(base_dir):
                    continue
                for r, dirs, files in os.walk(base_dir):
                    dirs[:] = [d for d in dirs if d != "__pycache__"]
                    for fn in files:
                        if fn.endswith(".pyc"):
                            continue
                        full_p = os.path.join(r, fn)
                        zf.write(full_p, os.path.relpath(full_p, ROOT_DIR))
        payload = buf.getvalue()
        self.send_response(200)
        self._send_cors_headers()
        self.send_header("Content-Type", "application/zip")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def _send_status_json(self):
        ff_ok, ff_msg = _get_cached_ffmpeg()
        tasks = task_manager.get_all_tasks()
        active_count = sum(1 for t in tasks if t.get("status") == "downloading")
        self._send_json_response(200, {
            "status": "ok",
            "app": "StarStream Downloader",
            "version": APP_VERSION,
            "ffmpeg_available": ff_ok,
            "ffmpeg_info": ff_msg,
            "ffmpeg_path": get_ffmpeg_path(),
            "save_dir": config.get("save_dir"),
            "language": config.get("language", "zh_CN"),
            "temp_segments_dir": get_temp_segments_dir(),
            "effective_proxy": _get_cached_effective_proxy(),
            "detected_proxies": _get_cached_proxies(),
            "total_tasks": len(tasks),
            "active_tasks": active_count
        })

    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path

        content_length = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(content_length) if content_length > 0 else b""

        # 二进制分片直传接口（供浏览器扩展流式上传分片到本地同视频统一分片目录）
        if path == "/api/segments/session/upload":
            from .download_stream import resolve_video_segment_folder, compute_video_key
            qs = parse_qs(parsed.query)
            sess_id = re.sub(r"[^a-zA-Z0-9_-]", "_", (qs.get("session_id", [""])[0] or ""))
            raw_tf = (qs.get("target_folder", [""])[0] or "").strip()
            target_folder = os.path.basename(raw_tf) if raw_tf else ""
            if target_folder in (".", "..") or "/" in raw_tf or "\\" in raw_tf:
                target_folder = ""
            video_url = (qs.get("video_url", [""])[0] or "").strip()
            video_title = (qs.get("title", [""])[0] or "").strip()
            try:
                total_pl = int(qs.get("total_segments", ["0"])[0] or 0)
            except (ValueError, TypeError):
                total_pl = 0
            try:
                seg_idx = int(qs.get("index", ["0"])[0] or 0)
            except (ValueError, TypeError):
                seg_idx = 0
            is_init = (qs.get("is_init", ["0"])[0] in ("1", "true", "True"))
            if not sess_id and not target_folder and not video_url:
                self._send_json_response(400, {"success": False, "error": "缺少 session_id / target_folder / video_url"})
                return
            if target_folder or video_url:
                sess_dir = resolve_video_segment_folder(url=video_url, title=video_title, explicit_folder=target_folder)
            else:
                sess_dir = os.path.join(get_temp_segments_dir(), f"ext_seg_{sess_id}")
            os.makedirs(sess_dir, exist_ok=True)
            meta_p = os.path.join(sess_dir, "seg_meta.json")
            # 统一 vid_* 目录默认 0-based (segment_00000.ts 对应 #1)，兼容旧目录
            is_unified_vid_dir = os.path.basename(sess_dir).startswith("vid_")
            use_0based = is_unified_vid_dir
            with _get_seg_meta_lock(sess_dir):
                if os.path.isfile(meta_p):
                    try:
                        with open(meta_p, "r", encoding="utf-8") as mf:
                            use_0based = ((json.load(mf) or {}).get("indexing") == "0based")
                    except Exception:
                        pass
                elif os.path.exists(os.path.join(sess_dir, "segment_00000.ts")):
                    use_0based = True

                if not os.path.isfile(meta_p) and (video_url or total_pl > 0 or is_unified_vid_dir):
                    try:
                        _atomic_write_json(meta_p, {
                            "video_key": compute_video_key(video_url) if video_url else "",
                            "total_segments": total_pl,
                            "indexing": "0based" if use_0based else "1based",
                            "title": video_title,
                            "url": video_url,
                        })
                    except Exception:
                        pass

            if is_init:
                fname = "init_map.bin"
            else:
                file_num = max(0, seg_idx - 1) if use_0based else seg_idx
                fname = f"segment_{file_num:05d}.ts"
            fpath = os.path.join(sess_dir, fname)
            tmp_fpath = f"{fpath}.tmp.{threading.get_ident()}"
            with open(tmp_fpath, "wb") as wf:
                wf.write(body)
            os.replace(tmp_fpath, fpath)
            self._send_json_response(200, {"success": True, "file": fname, "folder": os.path.basename(sess_dir), "size": len(body)})
            return

        data = {}
        if body:
            try:
                data = json.loads(body.decode("utf-8"))
            except Exception:
                pass

        if path == "/api/site-prefs":
            from catcatch_app.core.config import extract_site_domain
            op = (data.get("op") or "").strip().lower()
            if op == "save_rule":
                dom = extract_site_domain(data.get("domain") or data.get("page_url") or "")
                if not dom:
                    self._send_json_response(400, {"success": False, "error": "缺少有效域名"})
                    return
                config.set_site_config(dom, {
                    "download_type": str(data.get("download_type") or "auto"),
                    "target_format": str(data.get("target_format") or "auto"),
                    "proxy": str(data.get("proxy") or ""),
                    "auto_filter_ads": bool(data.get("auto_filter_ads", True)),
                    "token_refresh": data.get("token_refresh"),
                })
            elif op == "delete_rule":
                dom = extract_site_domain(data.get("domain") or "")
                if dom:
                    config.delete_site_config(dom)
            elif op == "delete_pref":
                pid = str(data.get("pref_id") or data.get("id") or "").strip()
                if pid:
                    config.delete_site_preference(pid)
            elif op == "delete_domain":
                dom = extract_site_domain(data.get("domain") or "")
                if dom:
                    config.delete_site_config(dom)
                    for p in list(config.get_site_preferences(dom)):
                        config.delete_site_preference(p.get("id", ""))
            elif op == "save_pref" or "page_url" in data or "domain" in data:
                pu = str(data.get("page_url") or data.get("domain") or "").strip()
                html_txt = str(data.get("html_text") or "").strip()
                if not html_txt and pu.startswith(("http://", "https://")) and not data.get("title_locator"):
                    try:
                        from catcatch_app.core.video_parser import _build_session, _fetch_with_proxy_fallback
                        r_p, _ = _fetch_with_proxy_fallback(_build_session(pu), pu, timeout=5)
                        if r_p is not None and r_p.status_code == 200:
                            html_txt = r_p.text or ""
                    except Exception:
                        pass
                saved = config.record_site_preference(
                    page_url=pu,
                    title=str(data.get("title") or "").strip(),
                    video_url=str(data.get("video_url") or "").strip(),
                    target_format=str(data.get("target_format") or "").strip(),
                    title_locator=str(data.get("title_locator") or "").strip(),
                    video_locator=str(data.get("video_locator") or "").strip(),
                    html_text=html_txt,
                    pref_mode=str(data.get("pref_mode") or "prefer").strip(),
                    auto_filter_ads=data.get("auto_filter_ads"),
                    token_refresh=data.get("token_refresh"),
                    pref_id=str(data.get("pref_id") or data.get("id") or "").strip(),
                    priority=int(data.get("priority") or 0),
                )
                self._send_json_response(200, {
                    "success": True,
                    "saved": saved,
                    "site_configs": config.get("site_configs") or {},
                    "preferences": config.get_site_preferences(),
                })
                return
            self._send_json_response(200, {
                "success": True,
                "site_configs": config.get("site_configs") or {},
                "preferences": config.get_site_preferences(),
            })
            return

        if path == "/api/tasks":
            try:
                # 批量或单任务添加
                if isinstance(data, list):
                    added_ids = []
                    for item in data:
                        t_id = self._process_single_task(item)
                        if t_id:
                            added_ids.append(t_id)
                    self._send_json_response(200, {
                        "success": True,
                        "count": len(added_ids),
                        "task_ids": added_ids,
                        "message": f"成功添加 {len(added_ids)} 个下载任务"
                    })
                else:
                    t_id = self._process_single_task(data)
                    self._send_json_response(200, {
                        "success": True,
                        "task_id": t_id,
                        "message": "任务已加入下载队列"
                    })
            except ValueError as ve:
                self._send_json_response(400, {
                    "success": False,
                    "error": str(ve)
                })
            return

        elif path.startswith("/api/tasks/") and path.endswith("/action"):
            # 控制动作: /api/tasks/<task_id>/action
            parts = path.strip("/").split("/")
            if len(parts) >= 4:
                task_id = parts[2]
                action = data.get("action", "")
                if action == "start":
                    task_manager.start_task(task_id)
                elif action == "pause":
                    task_manager.pause_task(task_id)
                elif action == "delete":
                    task_manager.remove_task(task_id, delete_file=data.get("delete_file", False))
                self._send_json_response(200, {"success": True, "action": action})
                return

        elif path == "/api/language":
            new_lang = data.get("language")
            if new_lang:
                from catcatch_app.core.i18n import set_current_language
                set_current_language(new_lang)
                config.set("language", new_lang)
                self._send_json_response(200, {"success": True, "language": new_lang})
                return

        elif path == "/api/browser/cookies":
            dom = (data.get("domain") or "").strip()
            cookie_val = data.get("cookie") or ""
            browser_name = data.get("browserName") or ""
            user_agent = data.get("userAgent") or ""
            if dom and cookie_val:
                with _TOKEN_LOCK:
                    BROWSER_COOKIE_POOL[dom] = {
                        "cookie": cookie_val,
                        "browserName": browser_name,
                        "userAgent": user_agent,
                        "time": time.time()
                    }
                    if dom in TOKEN_REFRESH_REQUESTS:
                        TOKEN_REFRESH_REQUESTS.remove(dom)
                try:
                    with task_manager._lock:
                        for t in task_manager._tasks:
                            t_ref = t.get("pageUrl") or t.get("referer") or t.get("url") or ""
                            if dom in t_ref:
                                t.setdefault("headers", {})["Cookie"] = cookie_val
                                if user_agent and not t.get("headers", {}).get("User-Agent"):
                                    t["headers"]["User-Agent"] = user_agent
                except Exception:
                    pass
            self._send_json_response(200, {"success": True, "domain": dom})
            return

        elif path == "/api/browser/abnormal-access/report":
            rep = record_access_abnormality(data, reason=data.get("reason", "检测到访问异常"), verification_url=data.get("verification_url", ""))
            self._send_json_response(200, {"success": True, "report": rep})
            return

        elif path == "/api/browser/abnormal-access/resolve":
            dom = (data.get("domain") or "").strip()
            t_id = (data.get("task_id") or "").strip()
            root_d = _root_domain(dom) if dom else ""
            clear_access_abnormality(dom or t_id)
            resumed_count = 0
            # 仅恢复关联任务（按 task_id 或已标记 verification_required 的同站任务），并异步触发重试，立即响应弹窗
            try:
                for t in task_manager.get_all_tasks():
                    t_ref = (t.get("referer") or t.get("pageUrl") or t.get("url") or "").lower()
                    match_id = bool(t_id and t.get("id") == t_id)
                    match_dom = bool(
                        t.get("verification_required")
                        and ((dom and dom.lower() in t_ref) or (root_d and root_d in t_ref))
                    )
                    if match_id or match_dom:
                        t["verification_required"] = False
                        if match_id or t.get("status") in ("error", "paused", "downloading"):
                            resumed_count += 1
                            task_manager.break_task_throttle(t.get("id"))
            except Exception:
                pass
            self._send_json_response(200, {
                "success": True,
                "resumed": resumed_count,
                "message": "已清除访问异常状态并恢复相关下载" if resumed_count else "已清除访问异常提示并同步最新凭证"
            })
            return

        elif path == "/api/series/parse":
            target_url = (data.get("url") or data.get("pageUrl") or "").strip()
            if not target_url:
                self._send_json_response(400, {"success": False, "error": "缺少目标网页 URL"})
                return
            extra_headers = {}
            if data.get("cookie"):
                extra_headers["Cookie"] = data["cookie"]
            if data.get("userAgent"):
                extra_headers["User-Agent"] = data["userAgent"]
            if target_url:
                try:
                    dom = urlparse(target_url).hostname or ""
                    if dom and "Cookie" not in extra_headers:
                        cred = get_cached_browser_credentials(dom)
                        if cred and cred.get("cookie"):
                            extra_headers["Cookie"] = cred["cookie"]
                except Exception:
                    pass
            try:
                from .video_parser import parse_series_collection
                res = parse_series_collection(target_url, proxy=config.get_effective_proxy(), extra_headers=extra_headers)
                self._send_json_response(200, res)
            except Exception as e:
                self._send_json_response(500, {"success": False, "error": str(e)})
            return

        elif path == "/api/series/download":
            episodes = data.get("episodes") or []
            if not episodes:
                self._send_json_response(400, {"success": False, "error": "未提供需要下载的剧集列表"})
                return
            series_title = (data.get("series_title") or data.get("seriesTitle") or "合集系列").strip()
            save_dir = (data.get("save_dir") or data.get("saveDir") or "").strip()
            create_subdir = bool(data.get("create_subdir", data.get("createSubdir", True)))
            add_prefix = bool(data.get("add_index_prefix", data.get("addIndexPrefix", True)))
            extra_headers = dict(data.get("headers") or {})
            if data.get("cookie") and "Cookie" not in extra_headers:
                extra_headers["Cookie"] = data["cookie"]
            if data.get("userAgent") and "User-Agent" not in extra_headers:
                extra_headers["User-Agent"] = data["userAgent"]

            try:
                from .video_parser import submit_series_downloads
                target_dir = submit_series_downloads(
                    episodes=episodes,
                    series_title=series_title,
                    save_dir=save_dir,
                    create_subdir=create_subdir,
                    add_index_prefix=add_prefix,
                    proxy=config.get_effective_proxy(),
                    extra_headers=extra_headers,
                )
                self._send_json_response(200, {
                    "success": True,
                    "count": len(episodes),
                    "target_dir": target_dir,
                    "message": f"已启动同系列批量爬取任务，共 {len(episodes)} 集将陆续进入下载队列"
                })
            except Exception as e:
                self._send_json_response(500, {"success": False, "error": str(e)})
            return

        elif path == "/api/segments/parse":
            self._handle_parse_segments(data)
            return

        elif path == "/api/segments/session/merge":
            self._handle_session_merge(data)
            return

        elif path == "/api/fragments/merge":
            self._handle_fragment_folder_merge(data)
            return

        elif path == "/api/preview/register":
            self._handle_preview_register(data)
            return

        elif path == "/api/danmaku/crawl":
            self._handle_danmaku_crawl(data)
            return

        elif path == "/api/danmaku/merge":
            self._handle_danmaku_merge(data)
            return

        self._send_json_response(404, {"error": "Not Found"})

    def do_DELETE(self):
        parsed = urlparse(self.path)
        path = parsed.path
        if path == "/api/fragments":
            res = clean_all_fragment_folders()
            self._send_json_response(200, {
                "success": True,
                "freed_bytes": res["freed_bytes"],
                "deleted_count": res["deleted_count"],
                "message": f"已清空 {res['deleted_count']} 个残留分片文件夹"
            })
            return
        if path.startswith("/api/fragments/"):
            folder_name = unquote(path[len("/api/fragments/"):]).strip("/")
            if not folder_name or "/" in folder_name or "\\" in folder_name or ".." in folder_name:
                self._send_json_response(400, {"success": False, "error": "非法文件夹名称"})
                return
            folders = get_fragment_folders()
            target = next((f for f in folders if f.get("name") == folder_name), None)
            if not target:
                self._send_json_response(404, {"success": False, "error": "未找到目标分片目录"})
                return
            from .cache_cleaner import _get_protected_task_paths, _is_path_protected
            pids, pdirs = _get_protected_task_paths()
            if _is_path_protected(target["path"], pids, pdirs):
                self._send_json_response(409, {"success": False, "error": "该分片目录正被活跃/暂停任务使用，无法删除"})
                return
            if delete_fragment_folder(target["path"]):
                self._send_json_response(200, {"success": True, "deleted": folder_name})
            else:
                self._send_json_response(404, {"success": False, "error": "未找到目标分片目录"})
            return
        self._send_json_response(404, {"error": "Not Found"})

    def _handle_parse_segments(self, data):
        """服务端解析 M3U8 清单并返回完整变体列表与分片列表（供浏览器扩展跨域兜底）"""
        url = (data.get("url") or "").strip()
        if not url:
            self._send_json_response(400, {"success": False, "error": "缺少 M3U8 URL"})
            return
        headers = dict(data.get("headers") or {})
        if not headers.get("User-Agent"):
            headers["User-Agent"] = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
        proxy = (data.get("proxy") or "").strip()
        proxies = None
        if proxy and proxy.lower() not in ("none", "direct", "auto", "default"):
            proxies = {"http": proxy, "https": proxy}
        elif not proxy or proxy.lower() in ("auto", "default"):
            eff = config.get_effective_proxy(validate=True)
            if eff:
                proxies = {"http": eff, "https": eff}

        sess = requests.Session()
        if proxies:
            sess.proxies = proxies
        else:
            sess.trust_env = False

        try:
            resp = sess.get(url, headers=headers, timeout=15, verify=False)
            if resp.status_code >= 400:
                self._send_json_response(502, {"success": False, "error": f"HTTP {resp.status_code}"})
                return
            text = resp.text.strip()
            if "#EXTM3U" not in text[:512]:
                self._send_json_response(400, {"success": False, "error": "返回内容并非有效 M3U8 清单"})
                return

            base_url = url
            lines = text.splitlines()
            variants = []
            if any(l.strip().startswith("#EXT-X-STREAM-INF") for l in lines):
                for i, raw_l in enumerate(lines):
                    ls = raw_l.strip()
                    if ls.startswith("#EXT-X-STREAM-INF"):
                        cand = ""
                        for j in range(i + 1, len(lines)):
                            cl = lines[j].strip()
                            if cl and not cl.startswith("#"):
                                cand = cl
                                break
                        if cand:
                            rm = re.search(r"RESOLUTION=\s*(\d+x\d+)", ls, re.I)
                            bm = re.search(r"(?:AVERAGE-)?BANDWIDTH=\s*(\d+)", ls, re.I)
                            variants.append({
                                "url": urljoin(base_url, cand),
                                "resolution": rm.group(1) if rm else "",
                                "bandwidth": int(bm.group(1)) if bm else 0
                            })
                variants.sort(key=lambda v: (int(v["resolution"].split("x")[1]) if "x" in v["resolution"] else 0, v["bandwidth"]), reverse=True)
                chosen_var = (data.get("variantUrl") or "").strip() or (variants[0]["url"] if variants else "")
                if chosen_var:
                    r_sub = sess.get(chosen_var, headers=headers, timeout=15, verify=False)
                    if r_sub.status_code < 400 and "#EXTM3U" in r_sub.text[:512]:
                        base_url = chosen_var
                        lines = r_sub.text.splitlines()

            def _parse_attr(tag_line, attr_name):
                m = re.search(rf'{attr_name}=(?:"([^"]*)"|\'([^\']*)\'|([^,\s]+))', tag_line, re.I)
                return (m.group(1) or m.group(2) or m.group(3) or "").strip() if m else ""

            media_seq = 0
            disc_grp = 0
            cur_dur = 0.0
            elapsed = 0.0
            cur_key = None
            map_url = ""
            segments = []
            for raw_l in lines:
                ls = raw_l.strip()
                if not ls:
                    continue
                if ls.startswith("#EXT-X-MEDIA-SEQUENCE:"):
                    try:
                        media_seq = int(ls.split(":", 1)[1].strip())
                    except Exception:
                        pass
                elif ls.startswith("#EXT-X-DISCONTINUITY"):
                    if segments:
                        disc_grp += 1
                elif ls.startswith("#EXTINF:"):
                    try:
                        cur_dur = float(ls.split(":", 1)[1].split(",", 1)[0].strip())
                    except Exception:
                        cur_dur = 0.0
                elif ls.startswith("#EXT-X-MAP:"):
                    mu = _parse_attr(ls, "URI")
                    if mu:
                        map_url = urljoin(base_url, mu)
                elif ls.startswith("#EXT-X-KEY:"):
                    method = _parse_attr(ls, "METHOD").upper()
                    if method == "NONE" or not method:
                        cur_key = None
                    else:
                        ku = _parse_attr(ls, "URI")
                        iv = _parse_attr(ls, "IV")
                        cur_key = {
                            "method": method,
                            "keyUrl": urljoin(base_url, ku) if ku else "",
                            "iv": iv
                        }
                elif not ls.startswith("#"):
                    idx = len(segments) + 1
                    seg_url = urljoin(base_url, ls)
                    segments.append({
                        "index": idx,
                        "seq": media_seq + idx - 1,
                        "url": seg_url,
                        "duration": cur_dur,
                        "startTime": round(elapsed, 2),
                        "endTime": round(elapsed + cur_dur, 2),
                        "discGroup": disc_grp,
                        "key": cur_key
                    })
                    elapsed += cur_dur
                    cur_dur = 0.0

            self._send_json_response(200, {
                "success": True,
                "playlistUrl": base_url,
                "variants": variants,
                "mapUrl": map_url,
                "totalSegments": len(segments),
                "totalDuration": round(elapsed, 2),
                "hasKey": any(s.get("key") for s in segments),
                "segments": segments
            })
        except Exception as e:
            self._send_json_response(500, {"success": False, "error": str(e)})

    def _handle_session_merge(self, data):
        """将浏览器扩展上传到本地同视频目录的分片保存，或按 merge_scope (current_only / with_existing) 合并 MP4"""
        from .download_stream import (
            inspect_segment_folder_gaps,
            resolve_video_segment_folder,
            compute_video_key,
            strip_segment_suffix,
            resolve_merge_output_name,
        )
        raw_tf = (data.get("target_folder") or data.get("targetFolder") or "").strip()
        target_folder = os.path.basename(raw_tf) if raw_tf else ""
        if target_folder in (".", "..") or "/" in raw_tf or "\\" in raw_tf:
            target_folder = ""

        video_url = (data.get("video_url") or data.get("videoUrl") or data.get("url") or "").strip()
        raw_out_name = clean_filename(data.get("output_name") or data.get("outputName") or f"merged_{target_folder or 'video'}")
        raw_base_title = clean_filename(data.get("base_title") or data.get("baseTitle") or raw_out_name)
        if raw_base_title.lower().endswith(".mp4"):
            raw_base_title = raw_base_title[:-4]
        clean_base_title = strip_segment_suffix(raw_base_title)

        sess_id = re.sub(r"[^a-zA-Z0-9_-]", "_", (data.get("session_id") or data.get("sessionId") or ""))
        if target_folder or video_url:
            sess_dir = resolve_video_segment_folder(url=video_url, title=clean_base_title, explicit_folder=target_folder)
        elif sess_id:
            sess_dir = os.path.join(get_temp_segments_dir(), f"ext_seg_{sess_id}")
        else:
            self._send_json_response(400, {"success": False, "error": "缺少 session_id / target_folder / video_url"})
            return

        if not os.path.isdir(sess_dir):
            self._send_json_response(404, {"success": False, "error": "分片会话目录不存在"})
            return

        save_dir = (data.get("save_dir") or data.get("saveDir") or "").strip() or config.get("save_dir")
        os.makedirs(save_dir, exist_ok=True)
        segments_only = bool(data.get("segments_only", data.get("segmentsOnly", False)))
        transcode = bool(data.get("transcode", False))
        merge_scope = (data.get("merge_scope") or data.get("mergeScope") or "with_existing").strip()
        keep_segments = segments_only or bool(data.get("keep_segments", data.get("keepSegments", False)))
        expected_dur = float(data.get("expected_duration") or data.get("expectedDuration") or 0.0)
        total_playlist_count = int(data.get("total_playlist_count") or data.get("totalPlaylistCount") or 0)
        uploaded_indices = [int(x) for x in (data.get("uploaded_indices") or data.get("uploadedIndices") or []) if int(x) > 0]
        disc_map = data.get("disc_groups") or data.get("discGroups") or {}
        out_name = resolve_merge_output_name(
            raw_base_title,
            merge_scope=merge_scope,
            seg_indices_1based=uploaded_indices,
        )
        out_mp4 = os.path.join(save_dir, f"{out_name}.mp4")

        meta_p = os.path.join(sess_dir, "seg_meta.json")
        use_0based = os.path.basename(sess_dir).startswith("vid_") or os.path.exists(os.path.join(sess_dir, "segment_00000.ts"))
        try:
            with _get_seg_meta_lock(sess_dir):
                prev_meta = {}
                if os.path.isfile(meta_p):
                    with open(meta_p, "r", encoding="utf-8") as pmf:
                        prev_meta = json.load(pmf) or {}
                if video_url and not prev_meta.get("url"):
                    prev_meta["url"] = video_url
                if video_url and not prev_meta.get("video_key"):
                    prev_meta["video_key"] = compute_video_key(video_url)
                if total_playlist_count > 0:
                    prev_meta["total_segments"] = max(int(prev_meta.get("total_segments") or 0), total_playlist_count)
                if expected_dur > 0:
                    prev_meta["expected_duration"] = max(float(prev_meta.get("expected_duration") or 0.0), expected_dur)
                if "indexing" not in prev_meta:
                    prev_meta["indexing"] = "0based" if use_0based else "1based"
                else:
                    use_0based = (prev_meta["indexing"] == "0based")
                if isinstance(disc_map, dict) and disc_map:
                    merged_disc = dict(prev_meta.get("disc_groups") or {})
                    for dk, dv in disc_map.items():
                        merged_disc[str(dk)] = dv
                    prev_meta["disc_groups"] = merged_disc
                    disc_map = merged_disc
                elif isinstance(prev_meta.get("disc_groups"), dict):
                    disc_map = prev_meta["disc_groups"]
                _atomic_write_json(meta_p, prev_meta)
        except Exception:
            pass

        if segments_only:
            gaps = inspect_segment_folder_gaps(sess_dir)
            self._send_json_response(200, {
                "success": True,
                "segments_only": True,
                "folder_name": os.path.basename(sess_dir),
                "folder_path": sess_dir,
                "file_count": gaps.get("present_count", 0),
                "total_segments": gaps.get("total_segments", 0),
                "missing_ranges": gaps.get("missing_ranges", ""),
                "message": "分片已保存，未执行 MP4 合并"
            })
            return

        init_bytes = b""
        for init_name in ("init_map.bin", "init.mp4", "init.m4s"):
            init_path = os.path.join(sess_dir, init_name)
            if os.path.isfile(init_path):
                try:
                    with open(init_path, "rb") as rf:
                        init_bytes = rf.read()
                    break
                except Exception:
                    pass

        all_seg_files = []
        for r_dir, _, files in os.walk(sess_dir):
            for fn in files:
                low_fn = fn.lower()
                if (
                    low_fn.endswith((".ts", ".m4s", ".mp4"))
                    and not low_fn.startswith(("_", "combined", "init"))
                ):
                    all_seg_files.append(os.path.join(r_dir, fn))

        def _seg_sort_key(p):
            nums = re.findall(r"\d+", os.path.basename(p))
            return (int(nums[-1]) if nums else 0, os.path.basename(p))

        all_seg_files.sort(key=_seg_sort_key)

        if merge_scope == "current_only" and uploaded_indices:
            wanted_nums = {(i - 1) if use_0based else i for i in uploaded_indices}
            seg_files = []
            for sp in all_seg_files:
                nums = re.findall(r"\d+", os.path.basename(sp))
                if nums and int(nums[-1]) in wanted_nums:
                    seg_files.append(sp)
        else:
            seg_files = all_seg_files

        if not seg_files:
            self._send_json_response(400, {"success": False, "error": "会话目录中未找到有效分片文件"})
            return

        has_other_history = (len(seg_files) < len(all_seg_files))

        # 无论 current_only 还是 with_existing，只要存在 discontinuity 分组信息均按真实分片序号分组，保证 1-500 + 501-1000 时长准确
        groups = []
        if isinstance(disc_map, dict) and disc_map:
            cur_g = None
            for sp in seg_files:
                nums = re.findall(r"\d+", os.path.basename(sp))
                idx_num = int(nums[-1]) if nums else -1
                idx_key = str((idx_num + 1) if use_0based else idx_num)
                grp_val = disc_map.get(idx_key, cur_g if cur_g is not None else 0)
                if cur_g is None or grp_val != cur_g:
                    groups.append([sp])
                    cur_g = grp_val
                else:
                    groups[-1].append(sp)
        else:
            groups = [seg_files]

        ok, msg = merge_segments_to_mp4(
            groups,
            out_mp4,
            init_map_bytes=init_bytes,
            transcode=transcode,
            expected_duration=expected_dur,
            work_dir=sess_dir
        )
        if ok and os.path.isfile(out_mp4):
            if not keep_segments and not has_other_history:
                try:
                    shutil.rmtree(sess_dir, ignore_errors=True)
                except Exception:
                    pass
            info = probe_media_info(out_mp4)
            sz = os.path.getsize(out_mp4)
            self._send_json_response(200, {
                "success": True,
                "output_file": out_mp4,
                "filename": os.path.basename(out_mp4),
                "merged_count": len(seg_files),
                "merge_scope": merge_scope,
                "folder_name": os.path.basename(sess_dir),
                "duration": info.get("duration", 0.0),
                "duration_str": info.get("duration_str", "未知"),
                "resolution": info.get("resolution", "未知"),
                "size": sz,
                "size_formatted": format_size(sz),
                "message": msg
            })
        else:
            self._send_json_response(500, {"success": False, "error": msg})
        return

    def _handle_fragment_folder_merge(self, data):
        """将 Temp_Segments 中已存在的分片目录直接合成/转码为完整 MP4"""
        from .download_stream import _inspect_tmp_m3u8_and_segments
        folder_name = (data.get("folder_name") or data.get("folderName") or "").strip()
        if not folder_name or "/" in folder_name or "\\" in folder_name or ".." in folder_name:
            self._send_json_response(400, {"success": False, "error": "非法目录名"})
            return
        folders = get_fragment_folders()
        target = next((f for f in folders if f.get("name") == folder_name), None)
        if not target or not os.path.isdir(target["path"]):
            self._send_json_response(404, {"success": False, "error": "未找到对应分片目录"})
            return

        folder_path = target["path"]
        out_name = clean_filename(data.get("output_name") or data.get("outputName") or f"merged_{folder_name.lstrip('.')}")
        if out_name.lower().endswith(".mp4"):
            out_name = out_name[:-4]
        save_dir = (data.get("save_dir") or data.get("saveDir") or "").strip() or config.get("save_dir")
        os.makedirs(save_dir, exist_ok=True)
        out_mp4 = os.path.join(save_dir, f"{out_name}.mp4")
        transcode = bool(data.get("transcode", False))
        delete_after = bool(data.get("delete_after", data.get("deleteAfter", False)))

        expected_dur, _, seg_groups = _inspect_tmp_m3u8_and_segments(folder_path)
        if not seg_groups:
            self._send_json_response(400, {"success": False, "error": "该目录下未发现可合并的 .ts/.m4s 分片文件"})
            return

        init_bytes = b""
        for cand_init in ("init.mp4", "init.m4s", "init_map.bin"):
            for r, _, files in os.walk(folder_path):
                if cand_init in files:
                    try:
                        with open(os.path.join(r, cand_init), "rb") as rf:
                            init_bytes = rf.read()
                        break
                    except Exception:
                        pass
            if init_bytes:
                break

        ok, msg = merge_segments_to_mp4(
            seg_groups,
            out_mp4,
            init_map_bytes=init_bytes,
            transcode=transcode,
            expected_duration=expected_dur,
            work_dir=folder_path
        )
        if ok and os.path.isfile(out_mp4):
            if delete_after:
                delete_fragment_folder(folder_path)
            info = probe_media_info(out_mp4)
            sz = os.path.getsize(out_mp4)
            self._send_json_response(200, {
                "success": True,
                "output_file": out_mp4,
                "filename": os.path.basename(out_mp4),
                "duration": info.get("duration", 0.0),
                "duration_str": info.get("duration_str", "未知"),
                "size": sz,
                "size_formatted": format_size(sz),
                "message": msg
            })
        else:
            self._send_json_response(500, {"success": False, "error": msg})

    def _process_single_task(self, item):
        url = (item.get("url") or "").strip()
        if not url:
            return None
        if url.startswith("blob:"):
            raise ValueError("无法下载 blob: 链接（此为浏览器临时内存对象，非网络地址）。请播放视频后在插件列表中选择实际嗅探到的 m3u8 地址！")
        
        # 整理字段以适应 task_manager 并保存真实爬取浏览器特征
        title = item.get("title") or item.get("pageTitle") or item.get("name") or "video"
        media_type = item.get("mediaType") or item.get("type") or ""
        browser_name = item.get("browserName") or item.get("browser") or ""
        user_agent = item.get("userAgent") or ""
        page_url = item.get("pageUrl") or item.get("referer") or ""
        ref_url = item.get("referer") or item.get("pageUrl") or ""
        
        headers = dict(item.get("headers", {}))
        if ref_url and "Referer" not in headers:
            headers["Referer"] = ref_url
        if user_agent and "User-Agent" not in headers:
            headers["User-Agent"] = user_agent
        if "cookie" in item and "Cookie" not in headers and item["cookie"]:
            headers["Cookie"] = item["cookie"]

        # 智能防盗链补齐：针对 B站 视频流（含 MCDN/PCDN 节点）强制对齐防盗链头
        if any(d in url.lower() for d in ["bilivideo.com", "bilivideo.cn", "bilibili.com", "hdslb.com", "mountaintoys.cn", "szbdyd.com", "/upgcxcode/"]):
            if "Referer" not in headers or not headers["Referer"]:
                headers["Referer"] = ref_url or "https://www.bilibili.com/"
            if "Origin" not in headers:
                headers["Origin"] = "https://www.bilibili.com"
        elif headers.get("Referer") and not headers.get("Origin"):
            try:
                ref_u = urlparse(headers["Referer"])
                if ref_u.scheme and ref_u.netloc:
                    headers["Origin"] = f"{ref_u.scheme}://{ref_u.netloc}"
            except Exception:
                pass

        # 尝试从浏览器实时凭证池同步填充最新 Cookie
        try:
            dom = urlparse(ref_url or url).hostname or ""
            if dom:
                cred = get_cached_browser_credentials(dom)
                if cred and cred.get("cookie") and "Cookie" not in headers:
                    headers["Cookie"] = cred["cookie"]
        except Exception:
            pass

        # 智能全网逆向解析: 若为主流短视频平台分享链接，自动在后台提取无水印直链
        if any(d in url.lower() for d in ["douyin.com", "bilibili.com", "b23.tv", "kuaishou.com", "xiaohongshu.com"]):
            try:
                from .video_parser import parse_video_url
                p_res = parse_video_url(url)
                if p_res.get("success"):
                    url = p_res["url"]
                    if p_res.get("title") and (not title or title == "video"):
                        title = p_res["title"]
                    if p_res.get("media_type"):
                        media_type = p_res["media_type"]
                    if p_res.get("headers"):
                        headers.update(p_res["headers"])
            except Exception as e:
                print(f"[Server] 视频解析引擎跳过: {e}")

        # 优先级规则：
        # 1. 保存路径：优先使用插件显式传递的 save_dir/saveDir，若未设置则使用 exe 客户端当前配置 config.get("save_dir")
        custom_save_dir = (item.get("saveDir") or item.get("save_dir") or "").strip()
        save_dir = custom_save_dir if custom_save_dir else config.get("save_dir")

        # 2. 并发线程：优先使用插件显式传递的 threadCount/thread_count，若未设置则使用 exe 客户端配置
        custom_threads = item.get("threadCount") or item.get("thread_count")
        try:
            thread_count = int(custom_threads) if custom_threads else int(config.get("max_threads_per_task", 8))
        except (ValueError, TypeError):
            thread_count = int(config.get("max_threads_per_task", 8))

        # 3. 代理配置：
        # - 如果插件指定了 "direct" 或 "none"，表示强制直连；
        # - 如果插件指定了具体代理 (如 http://127.0.0.1:1080 或 socks5://...)，优先使用该代理并校验；
        # - 如果插件传递了 "system"，优先获取实际 Windows 系统代理；
        # - 如果插件传递了 "auto"、"default" 或未设置，自动使用客户端当前生效的探活代理
        custom_proxy = (item.get("proxy") or "").strip()
        from .config import normalize_proxy_url, detect_system_proxy, is_proxy_alive, should_bypass_proxy
        mode = str(config.get("proxy_mode", "none")).lower()
        try:
            _host = (urlparse(url).hostname or "").lower()
            _is_loopback = _host in ("127.0.0.1", "localhost", "::1", "0.0.0.0") or _host.startswith("127.")
        except Exception:
            _is_loopback = False

        if _is_loopback or should_bypass_proxy(url) or custom_proxy.lower() in ["direct", "none"]:
            final_proxy = "direct"
        elif custom_proxy.lower() in ["auto", "default", "__default__", "", "system", "__system__"]:
            if mode == "manual":
                final_proxy = config.get_effective_proxy(validate=True) or "auto"
            else:
                # 直连极速优先：跟随系统/自动模式下先 1.2s 快测目标直连是否通畅，通畅直接走直连拉满宽带（避免慢速代理把 64 线程锁死在 2-3MB/s），仅直连受阻才走系统/本地代理
                direct_ok = False
                _req_h = {k: v for k, v in headers.items() if v}
                import requests as _rq
                with _rq.Session() as _ds:
                    _ds.trust_env = False
                    try:
                        _pr = _ds.head(url, headers=_req_h, allow_redirects=True, timeout=1.5)
                        if _pr.status_code < 500:
                            direct_ok = True
                    except Exception:
                        try:
                            _gh = dict(_req_h)
                            _gh["Range"] = "bytes=0-0"
                            with _ds.get(url, headers=_gh, stream=True, timeout=1.5) as _gr:
                                if _gr.status_code < 500:
                                    direct_ok = True
                        except Exception:
                            pass
                if direct_ok:
                    final_proxy = "direct"
                else:
                    sys_p = detect_system_proxy()
                    eff_p = config.get_effective_proxy(validate=True) or (sys_p if (sys_p and is_proxy_alive(sys_p, timeout=0.5)[0]) else "")
                    final_proxy = eff_p or "auto"
        else:
            candidate = normalize_proxy_url(custom_proxy)
            if candidate and is_proxy_alive(candidate, timeout=0.5)[0]:
                final_proxy = candidate
            else:
                final_proxy = config.get_effective_proxy(validate=True) or "auto"

        audio_url = (item.get("audioUrl") or item.get("audio_url") or "").strip()
        if not audio_url and 'p_res' in locals() and p_res.get("audio_url"):
            audio_url = p_res.get("audio_url")

        seg_start = item.get("segmentStart") or item.get("segment_start")
        seg_end = item.get("segmentEnd") or item.get("segment_end")
        try:
            seg_start = int(seg_start) if seg_start else None
        except Exception:
            seg_start = None
        try:
            seg_end = int(seg_end) if seg_end else None
        except Exception:
            seg_end = None

        segments_only = bool(item.get("segmentsOnly") or item.get("segments_only"))
        if "autoMerge" in item or "auto_merge" in item:
            if not bool(item.get("autoMerge", item.get("auto_merge"))):
                segments_only = True
        raw_tf = (item.get("targetFolder") or item.get("target_folder") or "").strip()
        target_folder = os.path.basename(raw_tf) if raw_tf else ""
        if target_folder in (".", "..") or "/" in raw_tf or "\\" in raw_tf:
            target_folder = ""
        base_title = clean_filename(item.get("baseTitle") or item.get("base_title") or title)

        task_info = {
            "url": url,
            "audio_url": audio_url,
            "title": title,
            "base_title": base_title,
            "resolution": item.get("resolution", ""),
            "duration": item.get("duration", 0),
            "media_type": media_type or ("bili_dash" if audio_url else "video"),
            "save_dir": save_dir,
            "save_name": item.get("saveName") or item.get("save_name") or title,
            "headers": headers,
            "thread_count": thread_count,
            "proxy": final_proxy,
            "baseUrl": item.get("baseUrl") or item.get("base_url") or "",
            "format": item.get("format", "mp4"),
            "pageUrl": page_url,
            "referer": ref_url,
            "browser_name": browser_name,
            "user_agent": user_agent or headers.get("User-Agent", ""),
            "segment_start": seg_start,
            "segment_end": seg_end,
            "transcode_mp4": bool(item.get("transcodeMp4") or item.get("transcode_mp4")),
            "segments_only": segments_only,
            "auto_merge": not segments_only,
            "merge_scope": (item.get("mergeScope") or item.get("merge_scope") or "with_existing").strip(),
            "target_folder": target_folder,
            "danmaku_merge_mode": str(item.get("danmakuMergeMode") or item.get("danmaku_merge_mode") or "").strip(),
            "danmaku_source": str(item.get("danmakuSource") or item.get("danmaku_source") or page_url or ref_url or url).strip(),
            "danmaku_cid": int(item.get("danmakuCid") or item.get("danmaku_cid") or 0),
            "aweme_id": str(item.get("awemeId") or item.get("aweme_id") or "").strip(),
            "video_url_list": [str(u).strip() for u in (item.get("videoUrlList") or item.get("video_url_list") or []) if isinstance(u, str) and u.strip()][:12],
            "audio_url_list": [str(u).strip() for u in (item.get("audioUrlList") or item.get("audio_url_list") or []) if isinstance(u, str) and u.strip()][:12],
        }
        # 抖音适配字段：视频 ID + 候选直链列表（嗅探到的若是会话签名链，下载阶段据此自动改用普通直链）
        def _dy_list(v):
            if isinstance(v, str):
                v = [v]
            if not isinstance(v, (list, tuple)):
                return []
            return [str(x).strip() for x in v if isinstance(x, str) and x.strip()][:12]
        _pr = p_res if ('p_res' in locals() and isinstance(p_res, dict)) else {}
        task_info["aweme_id"] = str(item.get("awemeId") or item.get("aweme_id") or _pr.get("aweme_id") or "").strip()
        task_info["video_url_list"] = _dy_list(item.get("videoUrlList") or item.get("video_url_list") or _pr.get("url_list"))
        task_info["audio_url_list"] = _dy_list(item.get("audioUrlList") or item.get("audio_url_list") or _pr.get("audio_url_list"))
        if segments_only:
            task_info["del_after_done"] = False
        elif "keepSegments" in item or "keep_segments" in item:
            task_info["del_after_done"] = not bool(item.get("keepSegments") or item.get("keep_segments"))
        elif "delAfterDone" in item or "del_after_done" in item:
            task_info["del_after_done"] = bool(item.get("delAfterDone", item.get("del_after_done")))

        site_cfg = config.get_site_config(page_url or ref_url or url)
        if site_cfg:
            if site_cfg.get("target_format") and site_cfg["target_format"] not in ("auto", "") and not item.get("target_format") and not item.get("targetFormat"):
                task_info["target_format"] = site_cfg["target_format"]
            if "auto_filter_ads" in site_cfg and site_cfg["auto_filter_ads"] is not None and "auto_filter_ads" not in item and "autoFilterAds" not in item:
                task_info["auto_filter_ads"] = bool(site_cfg["auto_filter_ads"])
            if "token_refresh" in site_cfg and site_cfg["token_refresh"] is not None and "token_refresh_enabled" not in item:
                task_info["token_refresh_enabled"] = bool(site_cfg["token_refresh"])

        auto_start = bool(item.get("auto_start")) if "auto_start" in item else bool(config.get("auto_start_tasks", True))
        task_id = task_manager.add_task(task_info, auto_start=auto_start)
        return task_id

    def _handle_danmaku_crawl(self, data):
        """爬取指定视频网址/CID 的弹幕，保存 ASS+XML，或可选直接烧录/封装到已有视频文件"""
        from .danmaku_engine import (
            crawl_danmaku_auto, save_danmaku_xml, convert_danmaku_to_ass, merge_danmaku_with_video
        )
        src = str(data.get("url") or data.get("pageUrl") or data.get("source") or "").strip()
        cid = int(data.get("cid") or 0)
        title = clean_filename(str(data.get("title") or "danmaku").strip() or "danmaku")
        save_dir = str(data.get("saveDir") or data.get("save_dir") or config.get("save_dir")).strip()
        video_path = str(data.get("videoPath") or data.get("video_path") or "").strip()
        merge_mode = str(data.get("mergeMode") or data.get("merge_mode") or "none").strip().lower()
        fmt = str(data.get("format") or "ass").strip().lower()
        if not src and cid <= 0:
            self._send_json_response(400, {"success": False, "error": "缺少视频链接或 CID"})
            return
        try:
            os.makedirs(save_dir, exist_ok=True)
            items, meta = crawl_danmaku_auto(src, cid=cid, headers=dict(data.get("headers") or {}))
            if not items:
                self._send_json_response(404, {"success": False, "error": "未获取到任何弹幕数据"})
                return
            meta_title = clean_filename(str(meta.get("title") or title)) or title
            base_path = os.path.join(save_dir, meta_title)
            xml_path = save_danmaku_xml(items, f"{base_path}.xml")
            ass_path = convert_danmaku_to_ass(items, f"{base_path}.ass")
            merged_path = ""
            if video_path and os.path.isfile(video_path) and merge_mode in ("burn", "soft"):
                merged_path = merge_danmaku_with_video(
                    video_path, ass_path, mode=merge_mode,
                    ffmpeg_path=config.get("ffmpeg_path") or None
                )
            self._send_json_response(200, {
                "success": True,
                "count": len(items),
                "title": meta_title,
                "cid": meta.get("cid", 0),
                "xml_path": xml_path,
                "ass_path": ass_path,
                "merged_path": merged_path,
                "preferred_file": xml_path if fmt == "xml" else ass_path,
                "message": f"成功爬取 {len(items)} 条弹幕"
            })
        except Exception as e:
            self._send_json_response(500, {"success": False, "error": str(e)})

    def _handle_danmaku_merge(self, data):
        """将现有弹幕文件 (.ass/.xml/.json) 与本地视频合并 (硬压 MP4 或 无损封装 MKV)"""
        from .danmaku_engine import merge_danmaku_with_video
        video_path = str(data.get("videoPath") or data.get("video_path") or "").strip()
        danmaku_path = str(data.get("danmakuPath") or data.get("danmaku_path") or "").strip()
        output_path = str(data.get("outputPath") or data.get("output_path") or "").strip() or None
        mode = str(data.get("mode") or data.get("mergeMode") or "burn").strip().lower()
        if not video_path or not os.path.isfile(video_path):
            self._send_json_response(400, {"success": False, "error": "视频文件不存在"})
            return
        if not danmaku_path or not os.path.isfile(danmaku_path):
            self._send_json_response(400, {"success": False, "error": "弹幕文件不存在"})
            return
        try:
            out = merge_danmaku_with_video(
                video_path, danmaku_path, output_path=output_path,
                mode=mode if mode in ("burn", "soft") else "burn",
                ffmpeg_path=config.get("ffmpeg_path") or None
            )
            self._send_json_response(200, {"success": True, "output_path": out, "message": f"弹幕合并完成: {os.path.basename(out)}"})
        except Exception as e:
            self._send_json_response(500, {"success": False, "error": str(e)})

    def _build_preview_requests_session(self, target_url, hdrs):
        from .config import should_bypass_proxy, get_temp_segments_dir  # noqa: F401
        sess = requests.Session()
        try:
            _h = (urlparse(str(target_url or "")).hostname or "").lower()
            _is_loopback = _h in ("127.0.0.1", "localhost", "::1", "0.0.0.0") or _h.startswith("127.")
        except Exception:
            _is_loopback = False
        if _is_loopback or should_bypass_proxy(target_url):
            sess.trust_env = False
        else:
            eff_p = _get_cached_effective_proxy()
            if eff_p and eff_p not in ("direct", "none", "auto"):
                sess.proxies = {"http": eff_p, "https": eff_p}
        clean_h = {k: str(v) for k, v in (hdrs or {}).items() if v}
        if clean_h:
            sess.headers.update(clean_h)
        return sess

    def _handle_preview_register(self, data):
        url = str(data.get("url") or "").strip()
        if not url:
            self._send_json_response(400, {"success": False, "error": "缺少预览地址"})
            return
        preview_list = [str(u).strip() for u in (data.get("previewUrlList") or []) if str(u or "").strip()]
        video_list = [str(u).strip() for u in ((data.get("videoUrlList") or []) + (data.get("backupUrls") or [])) if str(u or "").strip()]
        audio_url = str(data.get("audioUrl") or "").strip()
        audio_list = [str(u).strip() for u in (data.get("audioUrlList") or []) if str(u or "").strip()]

        def _is_pcdn(u):
            low = u.lower()
            return ("mcdn" in low or "mountaintoys.cn" in low or "szbdyd.com" in low or re.search(r":\d{4,5}/", low) is not None)

        all_v = []
        for cand in preview_list + [url] + video_list:
            if cand and cand not in all_v:
                all_v.append(cand)
        all_v.sort(key=lambda u: (0 if u in preview_list else 1, 1 if _is_pcdn(u) else 0))

        all_a = []
        for cand in ([audio_url] if audio_url else []) + audio_list:
            if cand and cand not in all_a:
                all_a.append(cand)
        all_a.sort(key=lambda u: 1 if _is_pcdn(u) else 0)

        hdrs = dict(data.get("headers") or {})
        ref = str(data.get("referer") or data.get("pageUrl") or hdrs.get("Referer") or "").strip()
        ua = str(data.get("userAgent") or hdrs.get("User-Agent") or "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36").strip()
        ck = str(data.get("cookie") or hdrs.get("Cookie") or "").strip()
        low_u = (all_v[0] if all_v else url).lower()
        is_dy_cdn = any(k in low_u for k in ("douyinvod", "bytevcloudvod", "bytevod", "bytecdn", "zjcdn", "amemv", "iesdouyin"))
        if not ref:
            if any(k in low_u for k in ("bilivideo", "mountaintoys", "szbdyd", "hdslb", "/upgcxcode/")):
                ref = "https://www.bilibili.com/"
            elif is_dy_cdn:
                ref = "https://www.douyin.com/"
            elif any(k in low_u for k in ("kwaicdn", "kwimgs", "kwai.net", "kuaishou")):
                ref = "https://www.kuaishou.com/"
            elif "googlevideo.com" in low_u:
                ref = "https://www.youtube.com/"
        if ref:
            hdrs["Referer"] = ref
            if not is_dy_cdn:
                try:
                    rp = urlparse(ref)
                    if rp.scheme and rp.netloc:
                        hdrs["Origin"] = f"{rp.scheme}://{rp.netloc}"
                except Exception:
                    pass
            else:
                hdrs.pop("Origin", None)
        if ua:
            hdrs["User-Agent"] = ua
        if ck and not is_dy_cdn:
            hdrs["Cookie"] = ck
        elif is_dy_cdn:
            hdrs.pop("Cookie", None)

        aweme_id = str(data.get("awemeId") or data.get("aweme_id") or "").strip()
        page_url = str(data.get("pageUrl") or "").strip()
        tok = uuid.uuid4().hex[:12]
        m_type = str(data.get("mediaType") or "").lower()
        is_hls = m_type == "m3u8" or ".m3u8" in (all_v[0] if all_v else url).lower().split("?")[0]
        with _PREVIEW_LOCK:
            if len(_PREVIEW_SOURCES) > 80:
                oldest = sorted(_PREVIEW_SOURCES.items(), key=lambda kv: kv[1].get("ts", 0))[:20]
                for ok_k, _ in oldest:
                    _PREVIEW_SOURCES.pop(ok_k, None)
            _PREVIEW_SOURCES[tok] = {
                "token": tok,
                "videos": all_v,
                "audios": all_a,
                "headers": hdrs,
                "aweme_id": aweme_id,
                "page_url": page_url,
                "media_type": m_type,
                "is_hls": is_hls,
                "ts": time.time(),
            }
        host_hdr = self.headers.get("Host") or f"127.0.0.1:{int(config.get('server_port', 18910))}"
        ext = "m3u8" if is_hls else ("m4a" if m_type == "audio" else "mp4")
        play_url = f"http://{host_hdr}/api/preview/stream/{tok}.{ext}"
        audio_play_url = f"http://{host_hdr}/api/preview/audio/{tok}.m4a" if all_a else ""
        transcode_url = f"http://{host_hdr}/api/preview/transcode/{tok}.mp4"
        self._send_json_response(200, {
            "success": True,
            "token": tok,
            "playUrl": play_url,
            "audioPlayUrl": audio_play_url,
            "transcodeUrl": transcode_url,
        })

    def _handle_preview_stream(self, token, is_audio=False, head_only=False):
        with _PREVIEW_LOCK:
            src = _PREVIEW_SOURCES.get(token)
        if not src:
            self.send_error(404, "Preview token not found")
            return
        cands = src["audios"] if is_audio else src["videos"]
        if not cands:
            self.send_error(404, "No stream candidate")
            return
        hdrs = dict(src.get("headers") or {})
        if not is_audio and src.get("is_hls"):
            host_hdr = self.headers.get("Host") or f"127.0.0.1:{int(config.get('server_port', 18910))}"
            for cu in cands:
                try:
                    sess = self._build_preview_requests_session(cu, hdrs)
                    r = sess.get(cu, timeout=8)
                    if r.status_code != 200:
                        continue
                    txt = r.text or ""
                    cur_url = r.url or cu
                    if "#EXT-X-STREAM-INF" in txt:
                        best_sub = ""
                        best_bw = -1
                        lines = txt.splitlines()
                        for i, ln in enumerate(lines):
                            s = ln.strip()
                            if s.startswith("#EXT-X-STREAM-INF") and i + 1 < len(lines):
                                nxt = lines[i + 1].strip()
                                if nxt and not nxt.startswith("#"):
                                    bm = re.search(r"BANDWIDTH=(\d+)", s)
                                    bw = int(bm.group(1)) if bm else 0
                                    if bw >= best_bw:
                                        best_bw = bw
                                        best_sub = urljoin(cur_url, nxt)
                        if best_sub:
                            rs = sess.get(best_sub, timeout=8)
                            if rs.status_code == 200 and "#EXTM3U" in (rs.text or ""):
                                txt = rs.text
                                cur_url = rs.url or best_sub
                    out_lines = []
                    for ln in txt.splitlines():
                        s = ln.strip()
                        if not s:
                            continue
                        if s.startswith("#EXT-X-KEY") or s.startswith("#EXT-X-MAP"):
                            um = re.search(r'URI="([^"]+)"', s)
                            if um:
                                abs_u = urljoin(cur_url, um.group(1))
                                enc = base64.urlsafe_b64encode(abs_u.encode("utf-8")).decode("ascii").rstrip("=")
                                s = s.replace(um.group(0), f'URI="http://{host_hdr}/api/preview/seg?t={token}&u={enc}"')
                            out_lines.append(s)
                        elif s.startswith("#"):
                            out_lines.append(s)
                        else:
                            abs_u = urljoin(cur_url, s)
                            enc = base64.urlsafe_b64encode(abs_u.encode("utf-8")).decode("ascii").rstrip("=")
                            out_lines.append(f"http://{host_hdr}/api/preview/seg?t={token}&u={enc}")
                    payload = ("\n".join(out_lines) + "\n").encode("utf-8")
                    self.send_response(200)
                    self._send_cors_headers()
                    self.send_header("Content-Type", "application/vnd.apple.mpegurl; charset=utf-8")
                    self.send_header("Content-Length", str(len(payload)))
                    self.end_headers()
                    if not head_only:
                        self.wfile.write(payload)
                    return
                except Exception:
                    continue
            self.send_error(502, "Failed to proxy HLS playlist")
            return

        rng = self.headers.get("Range")
        req_hdrs = dict(hdrs)
        if rng:
            req_hdrs["Range"] = rng
        for cu in cands:
            try:
                sess = self._build_preview_requests_session(cu, req_hdrs)
                if head_only:
                    r = sess.head(cu, allow_redirects=True, timeout=8)
                else:
                    r = sess.get(cu, stream=True, allow_redirects=True, timeout=12)
                if r.status_code not in (200, 206):
                    r.close()
                    continue
                ct = (r.headers.get("Content-Type") or "").split(";")[0].strip().lower()
                if not ct or "octet-stream" in ct or "binary" in ct:
                    ct = "audio/mp4" if (is_audio or src.get("media_type") == "audio") else "video/mp4"
                self.send_response(r.status_code)
                self._send_cors_headers()
                self.send_header("Content-Type", ct)
                self.send_header("Accept-Ranges", r.headers.get("Accept-Ranges") or "bytes")
                if r.headers.get("Content-Length"):
                    self.send_header("Content-Length", r.headers["Content-Length"])
                if r.headers.get("Content-Range"):
                    self.send_header("Content-Range", r.headers["Content-Range"])
                self.end_headers()
                if not head_only:
                    try:
                        for chunk in r.iter_content(chunk_size=65536):
                            if chunk:
                                self.wfile.write(chunk)
                    except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                        pass
                r.close()
                return
            except Exception:
                continue
        self.send_error(502, "Preview upstream failed")

    def _handle_preview_transcode(self, token):
        """使用本机 FFmpeg 将 HEVC/ByteVC1/AV1 或分轨媒体实时转码为浏览器兼容 H.264/AAC 分片 MP4 供弹窗预览"""
        with _PREVIEW_LOCK:
            src = _PREVIEW_SOURCES.get(token)
        if not src:
            self.send_error(404, "Preview token not found")
            return
        ffmpeg_bin = ""
        try:
            from .danmaku_engine import _resolve_ffmpeg, _ffmpeg_has_encoder
            ffmpeg_bin = _resolve_ffmpeg(get_ffmpeg_path() or None)
            has_x264 = _ffmpeg_has_encoder(ffmpeg_bin, "libx264")
        except Exception:
            ffmpeg_bin = get_ffmpeg_path()
            has_x264 = False
        if not ffmpeg_bin or not os.path.isfile(ffmpeg_bin):
            self.send_error(500, "FFmpeg not available for preview transcode")
            return

        from .config import should_bypass_proxy
        v_cands = list(src.get("videos") or [])
        a_cands = list(src.get("audios") or [])
        hdrs = dict(src.get("headers") or {})
        aweme_id = str(src.get("aweme_id") or "").strip()

        def _try_run_ffmpeg(v_url, a_url=None):
            if not v_url:
                return False
            cmd = [ffmpeg_bin, "-hide_banner", "-loglevel", "error", "-nostdin"]
            ua_val = str(hdrs.get("User-Agent") or "").strip()
            ref_val = str(hdrs.get("Referer") or "").strip()
            ck_val = str(hdrs.get("Cookie") or "").strip()
            hdr_lines = []
            if ref_val:
                hdr_lines.append(f"Referer: {ref_val}")
            if ck_val:
                hdr_lines.append(f"Cookie: {ck_val}")
            hdr_blob = ("\r\n".join(hdr_lines) + "\r\n") if hdr_lines else ""

            use_proxy = ""
            if not should_bypass_proxy(v_url):
                ep = _get_cached_effective_proxy()
                if ep and ep not in ("direct", "none", "auto"):
                    use_proxy = ep

            for inp in ([v_url, a_url] if (a_url and a_url != v_url) else [v_url]):
                if use_proxy and inp.lower().startswith("http"):
                    cmd.extend(["-http_proxy", use_proxy])
                if ua_val and inp.lower().startswith("http"):
                    cmd.extend(["-user_agent", ua_val])
                if hdr_blob and inp.lower().startswith("http"):
                    cmd.extend(["-headers", hdr_blob])
                cmd.extend(["-i", inp])

            if a_url and a_url != v_url:
                cmd.extend(["-map", "0:v:0", "-map", "1:a:0?"])
            else:
                cmd.extend(["-map", "0:v:0", "-map", "0:a:0?"])

            if has_x264:
                cmd.extend([
                    "-c:v", "libx264", "-preset", "ultrafast", "-tune", "zerolatency",
                    "-pix_fmt", "yuv420p", "-vf", "scale='min(1280,iw)':-2",
                    "-c:a", "aac", "-b:a", "128k", "-ac", "2",
                    "-movflags", "frag_keyframe+empty_moov+default_base_moof",
                    "-f", "mp4", "pipe:1",
                ])
            else:
                cmd.extend([
                    "-c:v", "copy", "-c:a", "copy",
                    "-movflags", "frag_keyframe+empty_moov+default_base_moof",
                    "-f", "mp4", "pipe:1",
                ])

            kwargs = {}
            if os.name == "nt" and hasattr(subprocess, "CREATE_NO_WINDOW"):
                kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW

            proc = None
            try:
                proc = subprocess.Popen(
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    stdin=subprocess.DEVNULL,
                    bufsize=65536,
                    **kwargs,
                )
                first_chunk = proc.stdout.read(16384)
                if not first_chunk:
                    try:
                        proc.kill()
                    except Exception:
                        pass
                    return False

                self.send_response(200)
                self._send_cors_headers()
                self.send_header("Content-Type", "video/mp4")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(first_chunk)
                while True:
                    chunk = proc.stdout.read(65536)
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                return True
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                return True
            except Exception:
                return False
            finally:
                if proc is not None:
                    try:
                        if proc.poll() is None:
                            proc.kill()
                            proc.wait(timeout=2)
                    except Exception:
                        pass
                    try:
                        if proc.stdout:
                            proc.stdout.close()
                    except Exception:
                        pass

        # 先尝试已捕获候选链接（FFmpeg 直接兼容解码 HEVC/ByteVC1/AV1）
        a_primary = a_cands[0] if a_cands else None
        for v_u in v_cands:
            if _try_run_ffmpeg(v_u, a_primary):
                return

        # 抖音直链若均签名受限且具备 aweme_id，按作品 ID 解析无签名直链再转码推流
        if aweme_id:
            try:
                from .video_parser import resolve_douyin_by_aweme_id
                dy_res = resolve_douyin_by_aweme_id(aweme_id, proxy=_get_cached_effective_proxy() or "")
                if dy_res and dy_res.get("success"):
                    extra_v = list(dy_res.get("video_urls") or [])
                    extra_a = (list(dy_res.get("audio_urls") or [])[:1] or [None])[0]
                    for ev in extra_v:
                        if _try_run_ffmpeg(ev, extra_a):
                            return
            except Exception:
                pass

        try:
            self.send_error(502, "Preview transcode failed")
        except Exception:
            pass

    def _handle_preview_segment(self, token, enc_u):
        with _PREVIEW_LOCK:
            src = _PREVIEW_SOURCES.get(token)
        if not src or not enc_u:
            self.send_error(404, "Segment not found")
            return
        try:
            pad = "=" * ((4 - len(enc_u) % 4) % 4)
            target_u = base64.urlsafe_b64decode(enc_u + pad).decode("utf-8")
        except Exception:
            self.send_error(400, "Invalid URL")
            return
        hdrs = dict(src.get("headers") or {})
        rng = self.headers.get("Range")
        if rng:
            hdrs["Range"] = rng
        try:
            sess = self._build_preview_requests_session(target_u, hdrs)
            r = sess.get(target_u, timeout=12)
            raw = r.content or b""
            # 剥离常见图床伪装头 (PNG/GIF/JPG -> MPEG-TS)
            if raw[:4] == b"\x89PNG":
                idx = raw.find(b"IEND")
                if idx != -1 and idx + 8 < len(raw):
                    raw = raw[idx + 8:]
            elif raw[:3] in (b"\xff\xd8\xff", b"GIF"):
                lim = min(len(raw) - 377, 4096)
                for p in range(2, max(2, lim)):
                    if raw[p] == 0x47 and raw[p + 188] == 0x47 and raw[p + 376] == 0x47:
                        raw = raw[p:]
                        break
            ct = (r.headers.get("Content-Type") or "video/mp2t").split(";")[0].strip().lower()
            if "image/" in ct or "octet-stream" in ct:
                ct = "video/mp2t"
            self.send_response(r.status_code if r.status_code in (200, 206) else 200)
            self._send_cors_headers()
            self.send_header("Content-Type", ct)
            self.send_header("Content-Length", str(len(raw)))
            if r.headers.get("Content-Range"):
                self.send_header("Content-Range", r.headers["Content-Range"])
            self.end_headers()
            self.wfile.write(raw)
        except Exception as e:
            self.send_error(502, str(e))


class ThreadedHTTPServer(socketserver.ThreadingMixIn, HTTPServer):
    """多线程并发 HTTP 服务，彻底根除单线程阻塞导致局域网手机/插件通信卡死问题"""
    allow_reuse_address = True
    daemon_threads = True


class LocalServer:
    def __init__(self):
        self.server = None
        self._thread = None
        self.is_running = False

    def start(self):
        # 默认监听 0.0.0.0，使手机在同一 WiFi 局域网下可直接扫码推流访问
        host = config.get("server_host", "0.0.0.0")
        port = int(config.get("server_port", 18910))

        try:
            self.server = ThreadedHTTPServer((host, port), CatCatchHTTPHandler)
            self.server.timeout = 0.5
            self.is_running = True
            self._thread = threading.Thread(target=self.server.serve_forever, daemon=True)
            self._thread.start()
            threading.Thread(target=lambda: (_get_cached_ffmpeg(), _get_cached_proxies(), _get_cached_effective_proxy()), daemon=True).start()
            return True
        except Exception as e:
            # 兜底回退尝试 127.0.0.1
            try:
                self.server = ThreadedHTTPServer(("127.0.0.1", port), CatCatchHTTPHandler)
                self.server.timeout = 0.5
                self.is_running = True
                self._thread = threading.Thread(target=self.server.serve_forever, daemon=True)
                self._thread.start()
                threading.Thread(target=lambda: (_get_cached_ffmpeg(), _get_cached_proxies(), _get_cached_effective_proxy()), daemon=True).start()
                return True
            except Exception:
                self.is_running = False
                return False

    def stop(self):
        if self.server:
            try:
                self.server.shutdown()
                self.server.server_close()
            except Exception:
                pass
            self.server = None
            self.is_running = False


local_server = LocalServer()