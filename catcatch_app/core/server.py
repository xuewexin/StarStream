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
import threading
import socketserver
import requests
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

from .config import config, detect_local_active_proxies, get_temp_segments_dir, detect_system_proxy, ROOT_DIR, APP_VERSION
from .task_manager import task_manager
from .ffmpeg_engine import is_ffmpeg_available, get_ffmpeg_path
from .cache_cleaner import get_fragment_folders, clean_all_fragment_folders

# 浏览器爬取端会话凭证与 Token 刷新共享池 (跟随爬取视频的真实浏览器特征)
BROWSER_COOKIE_POOL = {}
TOKEN_REFRESH_REQUESTS = set()
ABNORMAL_ACCESS_REPORTS = {}
_TOKEN_LOCK = threading.Lock()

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

def record_access_abnormality(task_data, reason="检测到目标站点触发访问异常或人机验证", verification_url=""):
    ref = task_data.get("referer") or task_data.get("pageUrl") or task_data.get("url") or ""
    dom = ""
    try:
        dom = urlparse(ref).hostname or ""
    except Exception:
        pass
    if not dom:
        try:
            dom = urlparse(task_data.get("url", "")).hostname or ""
        except Exception:
            pass
    if not verification_url:
        verification_url = task_data.get("referer") or task_data.get("pageUrl") or task_data.get("url") or ""
    report = {
        "task_id": task_data.get("id"),
        "domain": dom,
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
    with _TOKEN_LOCK:
        if not domain_or_task_id:
            ABNORMAL_ACCESS_REPORTS.clear()
            return
        if domain_or_task_id in ABNORMAL_ACCESS_REPORTS:
            del ABNORMAL_ACCESS_REPORTS[domain_or_task_id]
        else:
            for k, v in list(ABNORMAL_ACCESS_REPORTS.items()):
                if v.get("task_id") == domain_or_task_id or v.get("domain") == domain_or_task_id:
                    del ABNORMAL_ACCESS_REPORTS[k]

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
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS, PUT, DELETE")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization, X-Requested-With")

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

        elif path == "/api/fragments":
            frags = get_fragment_folders()
            self._send_json_response(200, {
                "success": True,
                "temp_segments_dir": get_temp_segments_dir(),
                "count": len(frags),
                "folders": frags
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

        self._send_json_response(404, {"error": "Not Found"})

    def _find_latest_android_apk(self):
        """查找本机最新的 StarStream Android APK 并读取版本元信息"""
        ver_name = "3.3.2"
        ver_code = 332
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
        data = {}
        if body:
            try:
                data = json.loads(body.decode("utf-8"))
            except Exception:
                pass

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
            # 控制动作
            parts = path.strip("/").split("/")
            if len(parts) >= 3:
                task_id = parts[1]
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
                    for t in task_manager.get_all_tasks():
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
            dom = data.get("domain", "")
            t_id = data.get("task_id", "")
            clear_access_abnormality(dom or t_id)
            # 自动通知 task_manager 尝试恢复任务
            try:
                for t in task_manager.get_all_tasks():
                    if t.get("id") == t_id or (dom and dom in (t.get("referer") or t.get("pageUrl") or t.get("url") or "")):
                        t["verification_required"] = False
                        task_manager.break_task_throttle(t.get("id"))
            except Exception:
                pass
            self._send_json_response(200, {"success": True, "message": "已清除访问异常状态并恢复下载"})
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
        self._send_json_response(404, {"error": "Not Found"})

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

        # 智能防盗链补齐：针对 B站 视频流强制对齐防盗链头
        if any(d in url.lower() for d in ["bilivideo.com", "bilibili.com", "hdslb.com"]):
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
            thread_count = int(custom_threads) if custom_threads else int(config.get("max_threads_per_task", 16))
        except (ValueError, TypeError):
            thread_count = int(config.get("max_threads_per_task", 16))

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
        elif custom_proxy.lower() in ["auto", "default", "__default__", ""]:
            # 关键修复：客户端配置为直连时绝不能再回退到系统代理，否则失效的系统代理会让全部下载 502
            final_proxy = config.get_effective_proxy(validate=True) or ""
            if not final_proxy and mode == "system":
                sys_p = detect_system_proxy()
                final_proxy = sys_p if (sys_p and is_proxy_alive(sys_p, timeout=0.5)[0]) else ""
            final_proxy = final_proxy or "direct"
        elif custom_proxy.lower() in ["system", "__system__"]:
            sys_p = detect_system_proxy()
            final_proxy = sys_p if (sys_p and is_proxy_alive(sys_p, timeout=0.5)[0]) else "direct"
        else:
            candidate = normalize_proxy_url(custom_proxy)
            if candidate and is_proxy_alive(candidate, timeout=0.5)[0]:
                final_proxy = candidate
            else:
                # 插件传来的代理已失效（浏览器代理/历史代理），退回客户端生效代理，再不行直连
                final_proxy = config.get_effective_proxy(validate=True) or "direct"

        audio_url = (item.get("audioUrl") or item.get("audio_url") or "").strip()
        if not audio_url and 'p_res' in locals() and p_res.get("audio_url"):
            audio_url = p_res.get("audio_url")

        task_info = {
            "url": url,
            "audio_url": audio_url,
            "title": title,
            "resolution": item.get("resolution", ""),
            "duration": item.get("duration", 0),
            "media_type": media_type or ("bili_dash" if audio_url else "video"),
            "save_dir": save_dir,
            "save_name": title,
            "headers": headers,
            "thread_count": thread_count,
            "proxy": final_proxy,
            "baseUrl": item.get("baseUrl") or item.get("base_url") or "",
            "format": item.get("format", "mp4"),
            "pageUrl": page_url,
            "referer": ref_url,
            "browser_name": browser_name,
            "user_agent": user_agent or headers.get("User-Agent", "")
        }

        task_id = task_manager.add_task(task_info, auto_start=True)
        return task_id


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