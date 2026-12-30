"""
CatCatch Downloader - Multi-Threaded Range Chunk Downloader (IDM Style)
用于 MP4 / FLV / WebM / MP3 / 文件等标准 HTTP(S) 直链的多线程分块并发高速下载
"""
import os
import re
import ssl
import time
import shutil
import threading
from urllib.parse import urlparse, unquote
from concurrent.futures import ThreadPoolExecutor
import subprocess
import requests
from urllib3.util.ssl_ import create_urllib3_context

from .config import config, is_proxy_alive, detect_local_active_proxies, detect_system_proxy, normalize_proxy_url, should_bypass_proxy, get_temp_segments_dir
from .ffmpeg_engine import get_ffmpeg_path


def format_size(bytes_val):
    if bytes_val <= 0:
        return "未知"
    for unit in ["B", "KB", "MB", "GB", "TB"]:
        if bytes_val < 1024:
            return f"{bytes_val:.2f} {unit}"
        bytes_val /= 1024
    return f"{bytes_val:.2f} PB"


class _GlobalRateLimiter:
    """线程安全的全局下载限速令牌桶（读取 config.speed_limit_kbps，0=不限速），避免下载抢占其他软件带宽。"""

    def __init__(self):
        self._lock = threading.Lock()
        self._tokens = 0.0
        self._last = time.monotonic()

    def throttle(self, nbytes: int, cancel_check=None):
        if nbytes <= 0:
            return
        try:
            kbps = int(config.get("speed_limit_kbps", 0) or 0)
        except Exception:
            kbps = 0
        if kbps <= 0:
            return
        rate = kbps * 1024.0
        burst = max(rate * 0.5, 256 * 1024.0)
        remaining = float(nbytes)
        while remaining > 0:
            if cancel_check and cancel_check():
                return
            take = min(remaining, burst)
            with self._lock:
                now = time.monotonic()
                elapsed = max(0.0, now - self._last)
                self._last = now
                self._tokens = min(burst, self._tokens + elapsed * rate)
                if self._tokens >= take:
                    self._tokens -= take
                    remaining -= take
                    continue
                need = take - self._tokens
                wait_s = min(need / rate, 0.5)
            time.sleep(max(0.01, wait_s))


global_rate_limiter = _GlobalRateLimiter()


def _normalize_requests_proxy(proxy):
    if not proxy:
        return None
    p = normalize_proxy_url(proxy)
    low = p.lower()
    if low.startswith("socks5://"):
        p = "socks5h://" + p[9:]
    elif low.startswith("socks4://"):
        p = "socks4a://" + p[9:]
    return p


class _TolerantSSLAdapter(requests.adapters.HTTPAdapter):
    """兼容非标准 TLS close_notify 断流站点（解决 Python 3.13 / OpenSSL 3.x 下 SSLEOFError）。"""
    def init_poolmanager(self, *args, **kwargs):
        ctx = create_urllib3_context()
        if hasattr(ssl, "OP_IGNORE_UNEXPECTED_EOF"):
            ctx.options |= ssl.OP_IGNORE_UNEXPECTED_EOF
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        kwargs["ssl_context"] = ctx
        return super().init_poolmanager(*args, **kwargs)

    def proxy_manager_for(self, proxy, **kwargs):
        ctx = create_urllib3_context()
        if hasattr(ssl, "OP_IGNORE_UNEXPECTED_EOF"):
            ctx.options |= ssl.OP_IGNORE_UNEXPECTED_EOF
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        kwargs["ssl_context"] = ctx
        return super().proxy_manager_for(proxy, **kwargs)


def get_requests_session(proxy=None, pool_size=128):
    s = requests.Session()
    p_norm = _normalize_requests_proxy(proxy)
    if p_norm:
        s.proxies = {"http": p_norm, "https": p_norm}
    else:
        s.trust_env = False
    psz = max(64, int(pool_size or 128))
    adapter = _TolerantSSLAdapter(pool_connections=psz, pool_maxsize=psz)
    s.mount("http://", adapter)
    s.mount("https://", adapter)
    return s


def convert_output_to_target_format(file_path, target_format="", on_log=None, del_src=None):
    """按任务或网站偏好将下载文件转换为指定目标格式（如 mp4/mkv/mov/ts/mp3/m4a）。"""
    if not file_path or not os.path.exists(file_path):
        return file_path
    fmt = (target_format or "").strip().lower().lstrip(".")
    if not fmt or fmt in ("auto", "original", "keep"):
        return check_auto_convert_mp4(file_path, on_log=on_log)
    cur_ext = os.path.splitext(file_path)[1].lower().lstrip(".")
    # 图片/动图/文档/压缩包/字体等非视频资源直接保留原样，避免 FFmpeg 误转码损坏动图或文件
    if cur_ext in {
        "jpg", "jpeg", "jfif", "png", "apng", "webp", "gif", "bmp", "avif", "heic", "heif", "jxl", "svg", "ico", "tif", "tiff",
        "pdf", "zip", "rar", "7z", "tar", "gz", "bz2", "xz", "iso", "apk", "exe", "msi", "dmg", "deb", "rpm", "pkg",
        "doc", "docx", "xls", "xlsx", "ppt", "pptx", "txt", "md", "csv", "json", "xml", "yaml", "yml", "toml", "sql", "log",
        "epub", "srt", "ass", "vtt", "lrc", "ttf", "otf", "woff", "woff2", "psd", "ai", "sketch", "fig", "glb", "gltf", "obj", "stl",
    }:
        return file_path
    if cur_ext == fmt:
        return file_path
    ff_exe = get_ffmpeg_path()
    if not ff_exe:
        return file_path
    out_path = os.path.splitext(file_path)[0] + f".{fmt}"
    if on_log:
        on_log(f"[格式转换] 正在调用内置 FFmpeg 将 {cur_ext.upper()} 转为 {fmt.upper()}...")
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    try:
        if fmt in ("mp3", "m4a", "aac", "flac", "wav"):
            cmd = [ff_exe, "-y", "-i", file_path, "-vn"]
            if fmt == "mp3":
                cmd.extend(["-c:a", "libmp3lame", "-b:a", "192k"])
            elif fmt in ("m4a", "aac"):
                cmd.extend(["-c:a", "aac", "-b:a", "192k"])
            elif fmt == "flac":
                cmd.extend(["-c:a", "flac"])
            cmd.append(out_path)
        elif fmt in ("mp4", "mkv", "mov", "ts", "flv"):
            cmd = [ff_exe, "-y", "-i", file_path, "-c", "copy"]
            if fmt == "mp4":
                cmd.extend(["-movflags", "+faststart"])
            cmd.append(out_path)
            res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=flags, timeout=180)
            if res.returncode != 0 or not os.path.exists(out_path) or os.path.getsize(out_path) == 0:
                cmd = [ff_exe, "-y", "-i", file_path, "-c:v", "libx264", "-preset", "fast", "-c:a", "aac", out_path]
                res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=flags, timeout=300)
        else:
            cmd = [ff_exe, "-y", "-i", file_path, out_path]
            res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=flags, timeout=300)

        if fmt in ("mp3", "m4a", "aac", "flac", "wav"):
            res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=flags, timeout=240)

        if res.returncode == 0 and os.path.exists(out_path) and os.path.getsize(out_path) > 0:
            should_del = config.get("del_tmp_files", True) if del_src is None else bool(del_src)
            if should_del:
                try:
                    os.remove(file_path)
                except Exception:
                    pass
            if on_log:
                on_log(f"[格式转换] 转换完成: {os.path.basename(out_path)}")
            return out_path
    except Exception as e:
        if on_log:
            on_log(f"[格式转换提示] {e}")
    return file_path


def check_auto_convert_mp4(file_path, on_log=None):
    if not config.get("auto_convert_mp4", True) or not file_path or not os.path.exists(file_path):
        return file_path
    ext = os.path.splitext(file_path)[1].lower()
    if ext in [".ts", ".flv", ".webm", ".mkv", ".mov", ".avi"]:
        mp4_path = os.path.splitext(file_path)[0] + ".mp4"
        ff_exe = get_ffmpeg_path()
        if ff_exe:
            if on_log:
                on_log(f"检测到 {ext} 容器，正在自动调用内置 FFmpeg 转封装为标准 MP4 (支持极速秒播)...")
            try:
                cmd = [ff_exe, "-y", "-i", file_path, "-c", "copy", "-movflags", "+faststart", mp4_path]
                flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
                res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=flags, timeout=120)
                if res.returncode == 0 and os.path.exists(mp4_path) and os.path.getsize(mp4_path) > 0:
                    if config.get("del_tmp_files", True):
                        try:
                            os.remove(file_path)
                        except Exception:
                            pass
                    if on_log:
                        on_log(f"自动转封装成功: {os.path.basename(mp4_path)}")
                    return mp4_path
            except Exception as e:
                if on_log:
                    on_log(f"自动转 MP4 提示: {e}")
    return file_path


def _looks_like_challenge(r):
    """
    判断 401/403/412 响应是否为真正的验证码/风控页面。
    验证页一定带有内容（HTML/JSON）；而 CDN 直接拒绝某条链接时响应体为空（如抖音签名链的 403），
    后者不是人机验证，去浏览器里也找不到任何可验证的东西。
    """
    try:
        ct = (r.headers.get("Content-Type") or "").lower()
        if "text/html" in ct or "json" in ct or "text/plain" in ct:
            return True
        clen = (r.headers.get("Content-Length") or "").strip()
        if clen.isdigit():
            return int(clen) > 0
        head = r.raw.read(256) if getattr(r, "raw", None) is not None else b""
        return bool(head) and (b"<" in head or b"{" in head)
    except Exception:
        return True


class FileDownloadTask:
    def __init__(self, task_data, on_progress=None, on_log=None, on_finished=None):
        self.task_data = task_data
        self.on_progress = on_progress  # cb(percent, speed_str, eta_str, downloaded_bytes, total_bytes)
        self.on_log = on_log            # cb(line)
        self.on_finished = on_finished  # cb(success, message, output_file)
        self._last_reject_status = 0    # 最近一次被服务器拒绝的状态码（401/403/412）
        
        self._is_cancelled = False
        self._is_paused = False
        self._thread = None
        self.output_file = ""
        self.proxy = None
        self.session = None
        self._active_proc = None
        self._throttle_break_requested = False
        self._refresh_lock = threading.Lock()
        self._session_lock = threading.Lock()
        self._last_refresh_ts = 0.0

    def trigger_throttle_break(self):
        """外部主动触发打破限速与刷新凭证"""
        self._throttle_break_requested = True
        if self.on_log:
            self.on_log("[打破限速] 已触发凭证刷新与 CDN 链路重置...")
        try:
            from .download_stream import refresh_task_credentials
            with self._refresh_lock:
                refresh_task_credentials(self.task_data, proxy=self.proxy, on_log=self.on_log)
            old_sess = None
            new_sess = get_requests_session(self.proxy)
            with self._session_lock:
                old_sess = self.session
                self.session = new_sess
            if old_sess is not None:
                try:
                    old_sess.close()
                except Exception:
                    pass
        except Exception:
            pass

    def start(self):
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def cancel(self, sync=False):
        """取消任务：默认非阻塞后台终止 FFmpeg 子进程，避免卡住 Qt 主界面"""
        self._is_cancelled = True
        proc = getattr(self, "_active_proc", None)
        if proc is not None:
            def _bg_kill():
                try:
                    if os.name == "nt":
                        subprocess.run(
                            ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                            stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL,
                            creationflags=subprocess.CREATE_NO_WINDOW,
                            timeout=4,
                        )
                    else:
                        proc.kill()
                except Exception:
                    pass
            if sync:
                _bg_kill()
            else:
                threading.Thread(target=_bg_kill, daemon=True).start()

    def pause(self):
        self._is_paused = True
        self.cancel(sync=False)

    def _run_cancellable_subprocess(self, cmd, timeout=180):
        flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        proc = subprocess.Popen(
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            creationflags=flags,
        )
        self._active_proc = proc
        try:
            deadline = time.time() + timeout
            while proc.poll() is None:
                if self._is_cancelled or self._is_paused:
                    try:
                        proc.kill()
                    except Exception:
                        pass
                    proc.wait(timeout=3)
                    return -1, b"", b"cancelled"
                if time.time() > deadline:
                    try:
                        proc.kill()
                    except Exception:
                        pass
                    proc.wait(timeout=3)
                    return -1, b"", b"timeout"
                time.sleep(0.15)
            out_b, err_b = proc.communicate(timeout=3)
            return proc.returncode, out_b, err_b
        finally:
            if self._active_proc is proc:
                self._active_proc = None

    def _handle_rejected_response(self, r, label="", mark_abnormal=False):
        """
        统一处理 401/403/412 响应：
        - 响应是验证码/风控页面：刷新凭证，并按需提示到浏览器完成人机验证；
        - 响应体为空（CDN 直接拒绝该链接，如抖音会话签名链）：如实记录状态码，不再误报人机验证。
        - 多线程并发触发时串行化并节流（5s 内仅刷新一次），防止并发踩踏 headers。
        """
        status = int(r.status_code)
        self._last_reject_status = status
        challenge = _looks_like_challenge(r)
        if self.on_log:
            if challenge:
                self.on_log(f"{label}遇到 HTTP {status} 访问被拦截，正在跟随浏览器自动刷新 Token/Cookie...")
            else:
                self.on_log(f"{label}遇到 HTTP {status}：目标 CDN 拒绝了该链接（链接鉴权失效或已过期），正在刷新凭证重试...")
        with self._refresh_lock:
            now_r = time.time()
            if now_r - self._last_refresh_ts >= 5.0:
                self._last_refresh_ts = now_r
                try:
                    from .download_stream import refresh_task_credentials
                    refresh_task_credentials(self.task_data, proxy=self.proxy, on_log=self.on_log)
                except Exception:
                    pass
        if challenge and mark_abnormal:
            try:
                from .server import record_access_abnormality
                verify_url = self.task_data.get("referer") or self.task_data.get("pageUrl") or self.task_data.get("url")
                record_access_abnormality(self.task_data, reason=f"目标站点返回 HTTP {status} 访问异常或触发人机验证", verification_url=verify_url)
                self.task_data["verification_required"] = True
                self.task_data["verification_url"] = verify_url
                if self.on_log:
                    self.on_log("[安全风控告警] 目标站点触发安全风控/人机验证，请在客户端右键点击【去浏览器人机验证】并在浏览器中完成认证")
            except Exception:
                pass
        return challenge

    def _reject_failure_message(self, prefix="下载失败"):
        status = self._last_reject_status
        if status:
            return f"{prefix}: 目标服务器拒绝了该链接 (HTTP {status})"
        return f"{prefix}: 未能与目标服务器建立数据连接"

    def _work_dir(self):
        """
        直链下载过程中的分块文件 / 临时文件统一存放在分片缓存目录（与 m3u8 分片同一位置），
        下载目录里只出现最终成品；任务完成、失败或取消时整个目录一并清理。
        """
        task_key = re.sub(r"[^0-9A-Za-z_\-]", "_", str(self.task_data.get("id") or int(time.time() * 1000)))
        d = os.path.join(get_temp_segments_dir(), f"file_{task_key}")
        os.makedirs(d, exist_ok=True)
        return d

    @staticmethod
    def _cleanup_work_dir(d):
        if d and os.path.isdir(d):
            shutil.rmtree(d, ignore_errors=True)

    @staticmethod
    def _remove_files(paths):
        for p in paths or []:
            try:
                if p and os.path.exists(p):
                    os.remove(p)
            except Exception:
                pass

    def _run(self):
        try:
            self._do_run()
        except Exception as e:
            if self.on_log:
                self.on_log(f"下载任务异常终止: {e}")
            if self.on_finished:
                self.on_finished(False, f"下载异常: {e}", "")
        finally:
            if self.session is not None:
                try:
                    self.session.close()
                except Exception:
                    pass
                self.session = None

    def _do_run(self):
        url = self.task_data.get("url")
        save_dir = self.task_data.get("save_dir") or config.get("save_dir")
        save_name = self.task_data.get("save_name") or ""
        headers = self.task_data.get("headers", {})

        # 动态对齐爬取浏览器（Edge / Chrome）的真实 User-Agent 与 Client Hints
        browser_name = self.task_data.get("browser_name") or ""
        user_agent = self.task_data.get("user_agent") or headers.get("User-Agent") or ""
        if not user_agent:
            if browser_name == "Edge":
                user_agent = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36 Edg/131.0.0.0"
            else:
                user_agent = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"

        is_edge = "Edg/" in user_agent or browser_name == "Edge"
        ch_ua = '"Microsoft Edge";v="131", "Chromium";v="131", "Not_A Brand";v="24"' if is_edge else '"Google Chrome";v="131", "Chromium";v="131", "Not_A Brand";v="24"'

        req_headers = {
            "User-Agent": user_agent,
            "Accept": "*/*",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
            "sec-ch-ua": ch_ua,
            "sec-ch-ua-mobile": "?0",
            "sec-ch-ua-platform": '"Windows"'
        }
        req_headers.update({k: v for k, v in headers.items() if v})

        # 防盗链修补与短视频平台 Referer 智能补全
        if not req_headers.get("Referer"):
            ref = self.task_data.get("referer") or self.task_data.get("pageUrl")
            if ref:
                req_headers["Referer"] = ref
            elif any(d in url for d in ["douyinvod.com", "douyin.com", "snssdk.com", "iesdouyin.com"]):
                req_headers["Referer"] = "https://www.douyin.com/"
            elif self._is_bili_url(url):
                req_headers["Referer"] = "https://www.bilibili.com/"
            elif any(d in url for d in ["kwaicdn.com", "kwai.net"]):
                req_headers["Referer"] = "https://www.kuaishou.com/"
            elif any(d in url for d in ["xhscdn.com"]):
                req_headers["Referer"] = "https://www.xiaohongshu.com/"
            elif "cdnplay.mom" in url:
                req_headers["Referer"] = "https://huangguo01.net/"

        if req_headers.get("Referer") and not req_headers.get("Origin"):
            try:
                ref_u = urlparse(req_headers["Referer"])
                if ref_u.scheme and ref_u.netloc:
                    req_headers["Origin"] = f"{ref_u.scheme}://{ref_u.netloc}"
            except Exception:
                pass

        os.makedirs(save_dir, exist_ok=True)

        if self.on_log:
            self.on_log(f"正在探测远程资源信息: {url}")

        from .config import detect_system_proxy, normalize_proxy_url
        task_p = (self.task_data.get("proxy") or "").strip()
        proxy = None
        if task_p.upper() in ["DIRECT", "NONE"]:
            proxy = None
        elif task_p.upper() in ["SYSTEM", "__SYSTEM__"]:
            sys_p = detect_system_proxy()
            proxy = sys_p if sys_p else None
        elif task_p.upper() in ["AUTO", "DEFAULT", "GLOBAL", ""] or not task_p:
            proxy = config.get_effective_proxy(validate=True) or detect_system_proxy() or None
        else:
            proxy = normalize_proxy_url(task_p)

        if proxy and proxy.lower() not in ["none", "direct", "system"]:
            if should_bypass_proxy(url):
                if self.on_log:
                    self.on_log("[智能分流] 目标为国内高速 CDN 节点，已自动切换极速直连模式（规避海外代理拦截与 IP 绑定报错）")
                proxy = None
            else:
                is_alive, check_msg = is_proxy_alive(proxy, timeout=0.5)
                if not is_alive:
                    if self.on_log:
                        self.on_log(f"[代理探活警告] 配置的代理 ({proxy}) 无法连通 ({check_msg})，正在自动搜寻可用代理...")
                    actives = detect_local_active_proxies()
                    if actives:
                        proxy = actives[0]["url"]
                        if self.on_log:
                            self.on_log(f"[代理智能切换] 自动切换为活跃在线代理: {proxy} ({actives[0]['name']})")
                    else:
                        sys_p = detect_system_proxy()
                        if sys_p and is_proxy_alive(sys_p, timeout=0.5)[0]:
                            proxy = sys_p
                            if self.on_log:
                                self.on_log(f"[代理智能切换] 自动切换为系统代理: {proxy}")
                        else:
                            if self.on_log:
                                self.on_log("[代理降级提示] 未发现其它活跃代理，尝试直连下载...")
                            proxy = None
        else:
            proxy = None
        req_threads = int(self.task_data.get("thread_count", config.get("max_threads_per_task", 16)) or 16)
        self.proxy = proxy
        self.session = get_requests_session(proxy, pool_size=max(64, req_threads * 2))

        # 尝试跟随爬取浏览器同步最新凭证与 Cookie（B站双流优先使用稳定 CDN 节点，避免同步整页阻塞）
        audio_url_pre = (self.task_data.get("audio_url") or self.task_data.get("audioUrl") or "").strip()
        if not (audio_url_pre and (self._is_bili_url(url) or self._is_bili_url(audio_url_pre))):
            try:
                from .download_stream import refresh_task_credentials
                refresh_task_credentials(self.task_data, proxy=self.proxy, on_log=self.on_log)
                url = self.task_data.get("url") or url
                req_headers.update({k: v for k, v in self.task_data.get("headers", {}).items() if v})
            except Exception:
                pass

        # 检查是否为 DASH / 音画分离双流任务 (B站 / 抖音 / 通用音画合并)
        audio_url = (self.task_data.get("audio_url") or self.task_data.get("audioUrl") or "").strip()

        # 抖音独立适配：浏览器推荐流偶尔会把"会话签名链"交给客户端，该类链接对下载器一律 HTTP 403（并非人机验证）。
        # 这里逐条轻量探测候选直链并锁定真正可下载的一条；全部被拒时按视频 ID 经分享页重新解析（与安卓端同一思路）。
        dy_probe = None
        audio_headers = None
        try:
            from .douyin_adapter import is_douyin_media_url
            is_dy = is_douyin_media_url(url) or is_douyin_media_url(audio_url)
        except Exception:
            is_dy = False
        if is_dy:
            from .douyin_adapter import DouyinSourceError, select_douyin_source
            try:
                sel = select_douyin_source(self.task_data, self.session, req_headers, url, audio_url=audio_url, on_log=self.on_log)
            except DouyinSourceError as e:
                if self.on_log:
                    self.on_log(f"[下载失败] {e}")
                if self.on_finished:
                    self.on_finished(False, str(e), "")
                return
            url = sel["video_url"]
            audio_url = sel["audio_url"]
            dy_probe = sel["video_probe"]
            req_headers = dict(sel["video_headers"])
            audio_headers = dict(sel["audio_headers"]) if audio_url else None
            self.task_data["url"] = url
            self.task_data["aweme_id"] = sel["aweme_id"]
            if sel["switched"]:
                # 已换用重新解析出的普通直链：下载与重试均沿用探测通过的那组请求头
                self.task_data["headers"] = dict(req_headers)
            if audio_url:
                self.task_data["audio_url"] = audio_url

        if self.task_data.get("media_type") == "live_photo":
            self._download_live_photo(
                url,
                audio_url,
                (self.task_data.get("cover_url") or self.task_data.get("coverUrl") or "").strip(),
                req_headers,
                save_dir,
                save_name,
                audio_headers=audio_headers,
            )
            return

        if audio_url or self.task_data.get("media_type") in ("bili_dash", "dual_dash"):
            if audio_url:
                self._download_dual_stream(url, audio_url, req_headers, save_dir, save_name, audio_headers=audio_headers)
                return
            elif self.on_log:
                self.on_log("[音画提示] 检测到单轨流，正在按视频标准格式下载...")

        allow_proxy_fallback = (
            (not task_p or task_p.upper() in ["AUTO", "DEFAULT", "GLOBAL"])
            and not should_bypass_proxy(url)
            and urlparse(url).hostname not in ("127.0.0.1", "localhost", "::1")
        )
        # 1. 探测资源头部信息 (直连超时时自动切换本机在线代理兜底)
        content_length = 0
        accept_ranges = False
        final_filename = save_name
        head_resp = None
        probe_ct = ""
        probe_succeeded = False

        def _probe_head_and_range():
            nonlocal content_length, accept_ranges, final_filename, head_resp, probe_ct
            ok_any = False
            try:
                head_resp = self.session.head(url, headers=req_headers, allow_redirects=True, timeout=10)
                if head_resp.status_code < 400:
                    ok_any = True
                    content_length = int(head_resp.headers.get("Content-Length", 0))
                    accept_ranges = "bytes" in head_resp.headers.get("Accept-Ranges", "").lower()
                    probe_ct = head_resp.headers.get("Content-Type", "") or probe_ct
                    cd = head_resp.headers.get("Content-Disposition", "")
                    if not final_filename and cd:
                        cd_match = re.search(r'filename\*?=(?:UTF-8\'\')?["\']?([^"\';\r\n]+)', cd)
                        if cd_match:
                            final_filename = unquote(cd_match.group(1))
            except Exception:
                pass

            if content_length <= 0 or not probe_ct:
                try:
                    probe_headers = dict(req_headers)
                    probe_headers["Range"] = "bytes=0-0"
                    with self.session.get(url, headers=probe_headers, stream=True, timeout=8) as pr:
                        if pr.status_code in (200, 206):
                            ok_any = True
                            accept_ranges = (pr.status_code == 206)
                            probe_ct = pr.headers.get("Content-Type", "") or probe_ct
                            if not final_filename and pr.headers.get("Content-Disposition"):
                                cd_m = re.search(r'filename\*?=(?:UTF-8\'\')?["\']?([^"\';\r\n]+)', pr.headers.get("Content-Disposition", ""))
                                if cd_m:
                                    final_filename = unquote(cd_m.group(1))
                            cr = pr.headers.get("Content-Range", "")
                            if "/" in cr:
                                tot_s = cr.split("/")[-1].strip()
                                if tot_s.isdigit():
                                    content_length = int(tot_s)
                            if content_length <= 0:
                                cl = pr.headers.get("Content-Length", "")
                                if cl.isdigit() and pr.status_code == 200:
                                    content_length = int(cl)
                except Exception:
                    pass
            return ok_any

        if dy_probe is not None:
            # 抖音适配阶段已用 1 字节 Range 请求完成探测，直接复用结果（避免再对签名链做无意义的 HEAD 探测）
            content_length = int(dy_probe.get("size") or 0)
            accept_ranges = bool(dy_probe.get("accept_ranges"))
            probe_ct = dy_probe.get("content_type") or ""
            cd_probe = dy_probe.get("content_disposition") or ""
            if not final_filename and cd_probe:
                cd_match = re.search(r'filename\*?=(?:UTF-8\'\')?["\']?([^"\';\r\n]+)', cd_probe)
                if cd_match:
                    final_filename = unquote(cd_match.group(1))
            probe_succeeded = content_length > 0
            if not probe_succeeded:
                probe_succeeded = _probe_head_and_range()
        else:
            probe_succeeded = _probe_head_and_range()
        if not probe_succeeded and not self.proxy and allow_proxy_fallback:
            fb_cand = detect_system_proxy()
            if not (fb_cand and is_proxy_alive(fb_cand, timeout=0.5)[0]):
                actives = detect_local_active_proxies(force_refresh=True)
                fb_cand = actives[0]["url"] if actives else ""
            if fb_cand and is_proxy_alive(fb_cand, timeout=0.5)[0]:
                if self.on_log:
                    self.on_log(f"[代理智能自愈] 直连目标超时/受阻，自动切换本机活跃代理: {fb_cand}")
                self.proxy = fb_cand
                self.session = get_requests_session(fb_cand)
                _probe_head_and_range()

        # 若未指定文件名，从 URL 解析
        if not final_filename:
            parsed = urlparse(url)
            path_file = os.path.basename(parsed.path)
            if path_file and "." in path_file:
                final_filename = unquote(path_file)
            else:
                ext = self.task_data.get("format", "mp4")
                final_filename = f"resource_{int(time.time())}.{ext}"

        final_filename = re.sub(r'[\\/*?:"<>|]', '_', final_filename).strip()

        # 确保媒体/图片/文档等直链文件具备准确的标准扩展名（不误强制覆盖为 .mp4）
        base_name, existing_ext = os.path.splitext(final_filename)
        valid_exts = {
            ".mp4", ".flv", ".webm", ".mkv", ".ts", ".mov", ".m4a", ".mp3", ".aac", ".avi",
            ".wav", ".flac", ".ogg", ".opus", ".wma", ".m4v", ".3gp",
            ".jpg", ".jpeg", ".jfif", ".png", ".apng", ".webp", ".gif", ".bmp", ".avif", ".heic", ".heif", ".jxl", ".svg", ".ico", ".tif", ".tiff",
            ".pdf", ".zip", ".rar", ".7z", ".tar", ".gz", ".bz2", ".xz", ".iso", ".apk", ".exe", ".msi", ".dmg", ".deb", ".rpm", ".pkg",
            ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".txt", ".md", ".csv", ".json", ".xml", ".yaml", ".yml", ".toml", ".sql", ".log",
            ".epub", ".srt", ".ass", ".vtt", ".lrc", ".ttf", ".otf", ".woff", ".woff2",
            ".psd", ".ai", ".sketch", ".fig", ".glb", ".gltf", ".obj", ".stl",
        }
        if existing_ext.lower() not in valid_exts:
            from .video_parser import CONTENT_TYPE_EXT_MAP, _infer_url_extension
            ct_val = (probe_ct or (head_resp.headers.get("Content-Type", "") if head_resp is not None and getattr(head_resp, "headers", None) else "")).lower()
            detected_ext = _infer_url_extension(url, content_type=ct_val)
            if not detected_ext or detected_ext not in valid_exts:
                clean_ct = ct_val.split(";")[0].strip()
                detected_ext = CONTENT_TYPE_EXT_MAP.get(clean_ct, "")
            if not detected_ext:
                m_type = str(self.task_data.get("media_type", "")).lower()
                raw_fmt = str(self.task_data.get("format", "")).strip().lower()
                if raw_fmt and raw_fmt not in ("auto", "default"):
                    cand_fmt = f".{raw_fmt}" if not raw_fmt.startswith(".") else raw_fmt
                    if cand_fmt in valid_exts:
                        detected_ext = cand_fmt
                if not detected_ext:
                    if m_type == "image":
                        detected_ext = ".jpg"
                    elif m_type == "audio":
                        detected_ext = ".m4a"
                    elif m_type == "file":
                        detected_ext = ".bin"
                    else:
                        detected_ext = ".mp4"

            final_filename = f"{final_filename}{detected_ext}"

        self.output_file = os.path.join(save_dir, final_filename)

        if self.on_log:
            self.on_log(f"目标文件: {self.output_file}")
            self.on_log(f"文件大小: {format_size(content_length)} | 支持分块加速: {'是' if accept_ranges else '否'}")

        # 2. 选择下载策略：多线程分块 vs 单流直下（尊重用户线程数配置，代理下适当收敛防拥塞）
        thread_num = int(self.task_data.get("thread_count", config.get("max_threads_per_task", 16)) or 16)
        if self.proxy and thread_num > 16:
            if self.on_log:
                self.on_log(f"[并发调优] 代理链路下将分块并发收敛至 16 线程（原 {thread_num}），避免代理拥塞")
            thread_num = 16
        elif thread_num > 32:
            thread_num = 32
        if accept_ranges and content_length > 2 * 1024 * 1024 and thread_num > 1:
            self._download_multithread(url, req_headers, content_length, thread_num)
        else:
            self._download_single(url, req_headers, content_length)

    def _download_multithread(self, url, headers, total_size, num_threads):
        """多线程分块下载 (IDM 核心加速，支持单块断点重试与故障隔离)"""
        part_size = total_size // num_threads
        part_ranges = []
        for i in range(num_threads):
            start = i * part_size
            end = total_size - 1 if i == num_threads - 1 else (start + part_size - 1)
            part_ranges.append((start, end))

        # 分块文件写入分片缓存目录（不占用下载目录），合并完成后连同目录一起清理
        work_dir = self._work_dir()
        part_files = [os.path.join(work_dir, f"part{i}") for i in range(num_threads)]
        downloaded_bytes = [0] * num_threads
        chunk_errors = []
        lock = threading.Lock()

        last_time = time.time()
        last_downloaded = 0
        cur_total_acc = sum(downloaded_bytes)
        peak_speed = 0.0

        def download_chunk(idx, start_byte, end_byte):
            # cur_total_acc 为外层累计字节数，必须声明 nonlocal，否则 += 会把它当成局部变量而触发 UnboundLocalError
            nonlocal last_time, last_downloaded, peak_speed, cur_total_acc
            part_path = part_files[idx]
            cur_start = start_byte

            # 校验断点已存在分片
            if os.path.exists(part_path):
                existing_bytes = os.path.getsize(part_path)
                if 0 < existing_bytes <= (end_byte - start_byte + 1):
                    cur_start = start_byte + existing_bytes
                    with lock:
                        downloaded_bytes[idx] = existing_bytes
                        cur_total_acc += existing_bytes

            if cur_start > end_byte:
                return

            max_retries = 5
            mode = "ab" if cur_start > start_byte else "wb"

            for attempt in range(max_retries):
                if self._is_cancelled or self._is_paused:
                    return
                try:
                    with self._refresh_lock:
                        chunk_headers = dict(headers)
                    chunk_headers["Range"] = f"bytes={cur_start}-{end_byte}"
                    with self._session_lock:
                        cur_sess = self.session
                    with cur_sess.get(url, headers=chunk_headers, stream=True, timeout=(10, 25)) as r:
                        if r.status_code == 429:
                            ra = 0.0
                            try:
                                ra = float(r.headers.get("Retry-After", 0) or 0)
                            except Exception:
                                ra = 0.0
                            time.sleep(min(max(ra, 1.5 + attempt * 1.2), 10.0))
                            continue
                        if r.status_code in (401, 403, 412):
                            self._handle_rejected_response(r, label=f"[分块 {idx}] ", mark_abnormal=attempt >= max_retries - 2)
                            with self._refresh_lock:
                                headers.update(self.task_data.get("headers", {}))
                                chunk_headers.update(headers)
                            time.sleep(1.0)
                            continue
                        if r.status_code == 200 and cur_start > start_byte:
                            # 服务器忽略 Range 返回了完整 200 响应：绝不能以 ab 追加，避免分块数据错位损坏
                            raise IOError("服务器不支持断点 Range 续传 (返回 HTTP 200)")
                        if r.status_code not in (200, 206):
                            r.raise_for_status()
                        with open(part_path, mode) as f:
                            for chunk in r.iter_content(chunk_size=256 * 1024):
                                if self._is_cancelled or self._is_paused:
                                    return
                                if chunk:
                                    global_rate_limiter.throttle(len(chunk), lambda: self._is_cancelled or self._is_paused)
                                    f.write(chunk)
                                    clen = len(chunk)
                                    cur_start += clen
                                    with lock:
                                        downloaded_bytes[idx] += clen
                                        cur_total_acc += clen
                                        now = time.time()
                                        if now - last_time >= 0.25:
                                            speed = (cur_total_acc - last_downloaded) / (now - last_time)
                                            last_time = now
                                            last_downloaded = cur_total_acc

                                            if speed > peak_speed:
                                                peak_speed = speed

                                            pct = (cur_total_acc / total_size) * 100.0 if total_size > 0 else 0
                                            spd_str = f"{format_size(speed)}/s"
                                            eta_sec = int((total_size - cur_total_acc) / speed) if speed > 0 else 0
                                            eta_str = f"{eta_sec // 60:02d}:{eta_sec % 60:02d}"

                                            if self.on_progress:
                                                self.on_progress(pct, spd_str, eta_str, cur_total_acc, total_size)

                    if cur_start > end_byte:
                        return
                except Exception as e:
                    mode = "ab"
                    if attempt < max_retries - 1 and not (self._is_cancelled or self._is_paused):
                        time.sleep(1.0 + attempt * 0.8 + (idx % 5) * 0.15)
                    else:
                        with lock:
                            chunk_errors.append(str(e))
                        if self.on_log:
                            self.on_log(f"分块 {idx} 下载异常: {e}")

        with ThreadPoolExecutor(max_workers=num_threads) as executor:
            for idx, (s, e) in enumerate(part_ranges):
                executor.submit(download_chunk, idx, s, e)

        if self._is_cancelled or self._is_paused:
            if not self._is_paused:
                self._cleanup_work_dir(work_dir)
            if self.on_finished:
                self.on_finished(False, "任务已暂停" if self._is_paused else "任务已取消", "")
            return

        # 检查是否全部下载完成
        total_dl = sum(downloaded_bytes)
        if total_dl < total_size:
            err_detail = f"分块下载未完成: 已接收 {format_size(total_dl)} / 期望 {format_size(total_size)}"
            if chunk_errors:
                err_detail += f" (原因: {chunk_errors[-1]})"
            self._cleanup_work_dir(work_dir)
            if self.on_log:
                self.on_log("[清理] 未完成的分块文件已从分片缓存目录清除")
            if self.on_finished:
                self.on_finished(False, err_detail, "")
            return

        # 合并各分块文件
        if self.on_log:
            self.on_log("所有分块接收完毕，正在合并生成目标文件...")
        try:
            with open(self.output_file, "wb") as out_f:
                for p in part_files:
                    if os.path.exists(p):
                        with open(p, "rb") as in_f:
                            while True:
                                buf = in_f.read(1024 * 1024)
                                if not buf:
                                    break
                                out_f.write(buf)
        finally:
            self._cleanup_work_dir(work_dir)

        final_out = convert_output_to_target_format(
            self.output_file,
            self.task_data.get("target_format", ""),
            on_log=self.on_log,
            del_src=self.task_data.get("del_after_done")
        )
        if self.on_progress:
            self.on_progress(100.0, "完成", "", total_size, total_size)
        if self.on_finished:
            self.on_finished(True, "下载完成", final_out)

    def _download_single(self, url, headers, total_size):
        """单流极速下载 (支持断点重试与流保活)"""
        last_time = time.time()
        start_time = time.time()
        last_dl = 0
        cur_dl = 0
        peak_speed = 0.0

        # 临时文件写入分片缓存目录（不占用下载目录），下载完成后才移入下载目录成为成品
        work_dir = self._work_dir()
        tmp_out = os.path.join(work_dir, "data.tmp")
        max_retries = 3
        stream_ok = False  # 是否至少有一次成功建立数据流并写入临时文件

        for attempt in range(max_retries):
            if self._is_cancelled or self._is_paused:
                break
            try:
                cur_headers = dict(headers)
                mode = "wb"
                if os.path.exists(tmp_out) and os.path.getsize(tmp_out) > 0:
                    cur_dl = os.path.getsize(tmp_out)
                    cur_headers["Range"] = f"bytes={cur_dl}-"
                    mode = "ab"

                with self.session.get(url, headers=cur_headers, stream=True, timeout=(10, 25)) as r:
                    if r.status_code == 429:
                        ra = 0.0
                        try:
                            ra = float(r.headers.get("Retry-After", 0) or 0)
                        except Exception:
                            ra = 0.0
                        time.sleep(min(max(ra, 1.5 + attempt * 1.2), 10.0))
                        continue
                    if r.status_code in (401, 403, 412):
                        self._handle_rejected_response(r, mark_abnormal=attempt >= max_retries - 2)
                        with self._refresh_lock:
                            headers.update(self.task_data.get("headers", {}))
                            cur_headers.update(headers)
                        time.sleep(1.0)
                        continue
                    if r.status_code == 200 and mode == "ab":
                        # 服务器忽略 Range 返回完整文件，重新覆写避免内容翻倍损坏
                        mode = "wb"
                        cur_dl = 0
                        last_dl = 0
                    elif r.status_code not in (200, 206):
                        r.raise_for_status()
                    if total_size <= 0:
                        cl = r.headers.get("Content-Length")
                        if cl and cl.isdigit():
                            total_size = int(cl) + (cur_dl if mode == "ab" else 0)

                    with open(tmp_out, mode) as f:
                        for chunk in r.iter_content(chunk_size=256 * 1024):
                            if self._is_cancelled or self._is_paused:
                                break
                            if chunk:
                                global_rate_limiter.throttle(len(chunk), lambda: self._is_cancelled or self._is_paused)
                                f.write(chunk)
                                cur_dl += len(chunk)
                                now = time.time()
                                if now - last_time >= 0.3:
                                    speed = (cur_dl - last_dl) / (now - last_time)
                                    last_time = now
                                    last_dl = cur_dl

                                    if speed > peak_speed:
                                        peak_speed = speed

                                    pct = (cur_dl / total_size) * 100.0 if total_size > 0 else 0
                                    spd_str = f"{format_size(speed)}/s"
                                    eta_sec = int((total_size - cur_dl) / speed) if (speed > 0 and total_size > 0) else 0
                                    eta_str = f"{eta_sec // 60:02d}:{eta_sec % 60:02d}"

                                    if self.on_progress:
                                        self.on_progress(pct, spd_str, eta_str, cur_dl, total_size)
                stream_ok = True
                break
            except Exception as e:
                if attempt < max_retries - 1 and not (self._is_cancelled or self._is_paused):
                    if self.on_log:
                        self.on_log(f"网络连接中断，第 {attempt + 1} 次尝试自动断点续传: {e}")
                    time.sleep(1.5)
                else:
                    self._cleanup_work_dir(work_dir)
                    if self.on_finished:
                        self.on_finished(False, f"下载失败: {e}", "")
                    return

        if self._is_cancelled or self._is_paused:
            if not self._is_paused:
                self._cleanup_work_dir(work_dir)
            if self.on_finished:
                self.on_finished(False, "任务已暂停" if self._is_paused else "任务已取消", "")
            return

        # 重试耗尽仍未拿到任何数据（典型如链接被 CDN 以 403 拒绝）：如实报告状态码，绝不对不存在的临时文件重命名
        if not stream_ok or not os.path.exists(tmp_out) or os.path.getsize(tmp_out) == 0:
            empty_file = stream_ok and os.path.exists(tmp_out)
            self._cleanup_work_dir(work_dir)
            if self.on_log:
                self.on_log("[下载失败] 未从目标服务器接收到任何视频数据")
            if self.on_finished:
                self.on_finished(False, "下载失败: 目标服务器返回了空文件" if empty_file else self._reject_failure_message(), "")
            return

        if os.path.exists(self.output_file):
            try:
                os.remove(self.output_file)
            except Exception:
                pass
        try:
            os.rename(tmp_out, self.output_file)
        except OSError:
            # 分片缓存目录与下载目录不在同一磁盘时无法直接重命名，改为跨盘移动
            shutil.move(tmp_out, self.output_file)
        self._cleanup_work_dir(work_dir)

        final_out = convert_output_to_target_format(
            self.output_file,
            self.task_data.get("target_format", ""),
            on_log=self.on_log,
            del_src=self.task_data.get("del_after_done")
        )
        if self.on_progress:
            self.on_progress(100.0, "完成", "", cur_dl, cur_dl)
        if self.on_finished:
            self.on_finished(True, "下载完成", final_out)

    @staticmethod
    def _is_bili_url(u):
        if not u:
            return False
        low = str(u).lower()
        return any(d in low for d in [
            "bilivideo.com", "bilivideo.cn", "bilibili.com", "hdslb.com",
            "mountaintoys.cn", "szbdyd.com", "/upgcxcode/", "gen=playurlv3"
        ])

    @staticmethod
    def _rank_bili_track_urls(urls):
        uniq = []
        for u in urls:
            s = (u or "").strip()
            if s and s not in uniq:
                uniq.append(s)
        def _tier(u_s):
            low = u_s.lower()
            is_pcdn = ("mcdn" in low or "mountaintoys.cn" in low or "szbdyd.com" in low or re.search(r":\d{4,5}/", low) is not None)
            is_upos = ("upos-" in low or "bilivideo.com" in low) and not is_pcdn
            return (0 if is_upos else (2 if is_pcdn else 1))
        uniq.sort(key=_tier)
        return uniq

    def _download_live_photo(self, video_url, audio_url, cover_url, req_headers, save_dir, save_name, audio_headers=None):
        """下载动态实况图：按目标手机系统封装为对应原生动态实况图（不额外生成散落的纯视频文件）"""
        from .motion_photo import (
            normalize_live_photo_profile,
            format_live_photo_filename,
            extract_cover_frame_from_video,
            mux_motion_photo_file,
        )
        from .danmaku_engine import _resolve_ffmpeg

        profile = normalize_live_photo_profile(
            self.task_data.get("live_photo_profile") or self.task_data.get("livePhotoProfile") or "google"
        )
        clean_name = re.sub(r'[\\/*?:"<>|]', '_', (save_name or "")).strip()
        if not clean_name:
            clean_name = f"live_photo_{int(time.time())}"
        base_name = re.sub(r'\.(?:jpg|jpeg|webp|png|mp4|mov|gif|livp)$', '', clean_name, flags=re.I)
        out_filename = format_live_photo_filename(base_name, profile=profile)
        final_live = os.path.join(save_dir, out_filename)
        dur_ms = int(float(self.task_data.get("duration") or 0) * 1000) or 3000

        task_id = self.task_data.get("id") or str(int(time.time() * 1000))
        temp_dir = os.path.join(get_temp_segments_dir(), f"live_{task_id}")
        os.makedirs(temp_dir, exist_ok=True)
        tmp_video = os.path.join(temp_dir, "motion_raw.mp4")
        tmp_audio = os.path.join(temp_dir, "motion_audio.m4s")
        tmp_mp4 = os.path.join(temp_dir, "motion.mp4")
        tmp_cover = os.path.join(temp_dir, "cover.img")
        tmp_frame_jpg = os.path.join(temp_dir, "cover_frame.jpg")

        if self.on_log:
            self.on_log(f"[动态实况图] 正在提取实况流并按 [{profile}] 格式封装: {out_filename}")

        try:
            ok_v = self._download_track(video_url, req_headers, tmp_video, 0, 55, track_name="实况动态视频")
            if self._is_cancelled or self._is_paused:
                return
            if not ok_v or not os.path.isfile(tmp_video) or os.path.getsize(tmp_video) < 256:
                if self.on_finished:
                    self.on_finished(False, "实况动态视频下载失败", "")
                return

            ff_res = _resolve_ffmpeg(get_ffmpeg_path() or None) or get_ffmpeg_path()
            if audio_url:
                ok_a = self._download_track(audio_url, audio_headers or req_headers, tmp_audio, 55, 72, track_name="实况音轨")
                if ok_a and os.path.isfile(tmp_audio) and os.path.getsize(tmp_audio) > 256 and ff_res:
                    rc, _, _ = self._run_cancellable_subprocess(
                        [ff_res, "-y", "-i", tmp_video, "-i", tmp_audio, "-map", "0:v:0", "-map", "1:a:0", "-c", "copy", "-movflags", "+faststart", tmp_mp4],
                        timeout=60,
                    )
                    if rc != 0 or not os.path.isfile(tmp_mp4) or os.path.getsize(tmp_mp4) < 256:
                        shutil.copy2(tmp_video, tmp_mp4)
                else:
                    shutil.copy2(tmp_video, tmp_mp4)
            else:
                shutil.copy2(tmp_video, tmp_mp4)

            cover_ready = ""
            if profile != "gif":
                if cover_url:
                    ok_c = self._download_track(cover_url, req_headers, tmp_cover, 72, 90, track_name="实况封面原图")
                    if self._is_cancelled or self._is_paused:
                        return
                    if ok_c and os.path.isfile(tmp_cover) and os.path.getsize(tmp_cover) > 128:
                        cover_ready = tmp_cover
                # 若封面下载失败，直接从视频首帧提取封面，确保绝不退化为纯视频文件
                if not cover_ready and extract_cover_frame_from_video(tmp_mp4, tmp_frame_jpg, ffmpeg_path=ff_res):
                    cover_ready = tmp_frame_jpg

            if mux_motion_photo_file(cover_ready, tmp_mp4, final_live, ffmpeg_path=ff_res, profile=profile, duration_ms=dur_ms):
                final_out = final_live
                msg = f"动态实况图封装完成 ({profile})"
                if self.on_log:
                    self.on_log(f"[动态实况图] 已封装为 [{profile}] 动态实况图: {os.path.basename(final_live)}")
            else:
                fallback_mp4 = os.path.join(save_dir, f"{base_name}.mp4")
                shutil.copy2(tmp_mp4, fallback_mp4)
                final_out = fallback_mp4
                msg = "实况图封装失败，已回退保存 MP4"

            self.output_file = final_out
            fsize = os.path.getsize(final_out) if os.path.isfile(final_out) else 0
            if self.on_progress:
                self.on_progress(100.0, "完成", "", fsize, fsize)
            if self.on_finished:
                self.on_finished(True, msg, final_out)
        except Exception as e:
            if self.on_finished:
                self.on_finished(False, f"动态实况图封装异常: {e}", "")
        finally:
            try:
                shutil.rmtree(temp_dir, ignore_errors=True)
            except Exception:
                pass

    def _download_dual_stream(self, video_url, audio_url, req_headers, save_dir, save_name, audio_headers=None):
        """音画分离双流下载与 FFmpeg 极速无损合并封装 (针对 B站 等 DASH 音视频分离平台；支持候选节点与重解析容灾)"""
        clean_name = re.sub(r'[\\/*?:"<>|]', '_', save_name).strip()
        if not clean_name:
            clean_name = f"video_{int(time.time())}"
        if clean_name.lower().endswith(".mp4"):
            clean_name = clean_name[:-4]

        final_mp4 = os.path.join(save_dir, f"{clean_name}.mp4")
        self.output_file = final_mp4

        task_id = self.task_data.get("id") or str(int(time.time() * 1000))
        temp_dir = os.path.join(get_temp_segments_dir(), f"dual_{task_id}")
        os.makedirs(temp_dir, exist_ok=True)
        tmp_video = os.path.join(temp_dir, "video.m4s")
        tmp_audio = os.path.join(temp_dir, "audio.m4s")

        if self.on_log:
            self.on_log(f"[音画合一] 开始多轨双流并发任务: {clean_name}")
            self.on_log(f"[音画合一] 视频轨: {video_url[:80]}...")
            self.on_log(f"[音画合一] 音频轨: {audio_url[:80]}...")

        # 针对 B站 等平台的防盗链和跨域标头校验（涵盖 MCDN/PCDN 域名）
        is_bili_task = self._is_bili_url(video_url) or self._is_bili_url(audio_url) or self._is_bili_url(self.task_data.get("pageUrl"))
        if is_bili_task:
            ref = self.task_data.get("referer") or self.task_data.get("pageUrl") or "https://www.bilibili.com/"
            req_headers["Referer"] = ref if ref.startswith("http") else "https://www.bilibili.com/"
            req_headers["Origin"] = "https://www.bilibili.com"
            if self.proxy and (should_bypass_proxy(video_url) or should_bypass_proxy(audio_url)):
                self.proxy = None
                try:
                    self.session.close()
                except Exception:
                    pass
                self.session = get_requests_session(None)

        v_cands = [video_url] + list(self.task_data.get("video_url_list") or [])
        a_cands = [audio_url] + list(self.task_data.get("audio_url_list") or [])
        if is_bili_task:
            v_cands = self._rank_bili_track_urls(v_cands)
            a_cands = self._rank_bili_track_urls(a_cands)
        else:
            v_cands = list(dict.fromkeys([u.strip() for u in v_cands if u and u.strip()]))
            a_cands = list(dict.fromkeys([u.strip() for u in a_cands if u and u.strip()]))

        def _try_bili_reparse():
            page_u = (self.task_data.get("pageUrl") or self.task_data.get("referer") or "").strip()
            if not is_bili_task or not page_u.startswith("http") or "bilibili.com" not in page_u.lower():
                return None
            try:
                from .video_parser import parse_video_url
                if self.on_log:
                    self.on_log("[B站自愈] 当前 MCDN/PCDN 节点不可用，正在从 B站页面自动重新解析高稳 UPOS CDN 镜像地址...")
                pr = parse_video_url(page_u, proxy=None)
                if pr and pr.get("success") and pr.get("url"):
                    return pr
            except Exception as ex_rp:
                if self.on_log:
                    self.on_log(f"[B站自愈] 重解析失败: {ex_rp}")
            return None

        # 1. 下载视频轨 (0% -> 65%)
        if self.on_log:
            self.on_log("[音画合一] 正在高速下载 1080P/高清独立视频轨...")

        ok_v = False
        for idx_c, v_cand in enumerate(v_cands):
            if self._is_cancelled or self._is_paused:
                return
            if idx_c > 0 and self.on_log:
                self.on_log(f"[音画合一] 切换备用视频轨节点 ({idx_c + 1}/{len(v_cands)})...")
            if self._download_track(v_cand, req_headers, tmp_video, 0.0, 65.0, "视频轨"):
                ok_v = True
                break
        if not ok_v and not (self._is_cancelled or self._is_paused):
            refreshed = _try_bili_reparse()
            if refreshed:
                for rv in (refreshed.get("video_url_list") or [refreshed.get("url")]):
                    if rv and self._download_track(rv, req_headers, tmp_video, 0.0, 65.0, "视频轨"):
                        ok_v = True
                        break
                if refreshed.get("audio_url") and ok_v:
                    for ra in reversed(refreshed.get("audio_url_list") or [refreshed.get("audio_url")]):
                        if ra and ra not in a_cands:
                            a_cands.insert(0, ra)

        if not ok_v or self._is_cancelled or self._is_paused:
            if not (self._is_cancelled or self._is_paused) and self.on_finished:
                self.on_finished(False, "视频轨下载失败", "")
            return

        # 2. 下载音频轨 (65% -> 85%)
        if self.on_log:
            self.on_log("[音画合一] 正在下载高品质独立音频轨...")

        ok_a = False
        a_hdrs = audio_headers or req_headers
        for idx_c, a_cand in enumerate(a_cands):
            if self._is_cancelled or self._is_paused:
                return
            if idx_c > 0 and self.on_log:
                self.on_log(f"[音画合一] 切换备用音频轨节点 ({idx_c + 1}/{len(a_cands)})...")
            if self._download_track(a_cand, a_hdrs, tmp_audio, 65.0, 85.0, "音频轨"):
                ok_a = True
                break
        if not ok_a and not (self._is_cancelled or self._is_paused):
            refreshed = _try_bili_reparse()
            if refreshed:
                for ra in (refreshed.get("audio_url_list") or ([refreshed.get("audio_url")] if refreshed.get("audio_url") else [])):
                    if ra and self._download_track(ra, a_hdrs, tmp_audio, 65.0, 85.0, "音频轨"):
                        ok_a = True
                        break

        if not ok_a or self._is_cancelled or self._is_paused:
            if not (self._is_cancelled or self._is_paused) and self.on_finished:
                self.on_finished(False, "音频轨下载失败", "")
            return

        # 3. FFmpeg 无损混流封装 (85% -> 100%)
        ff_exe = get_ffmpeg_path()
        if not ff_exe or not os.path.exists(ff_exe):
            if self.on_finished:
                self.on_finished(False, "未找到 FFmpeg 组件，无法合并音视频", "")
            return

        v_size = os.path.getsize(tmp_video) if os.path.exists(tmp_video) else 0
        a_size = os.path.getsize(tmp_audio) if os.path.exists(tmp_audio) else 0
        if v_size == 0 or a_size == 0:
            err = f"音视频分轨文件不完整: 视频轨大小 {format_size(v_size)}, 音频轨大小 {format_size(a_size)}"
            if self.on_log:
                self.on_log(f"[音画合一报错] {err}")
            if self.on_finished:
                self.on_finished(False, err, "")
            return

        if self.on_log:
            self.on_log(f"[音画合一] 音视频双轨已全部就绪: 视频轨 ({format_size(v_size)}) + 音频轨 ({format_size(a_size)})，正在调用内置 FFmpeg 进行极速混流封装...")
        if self.on_progress:
            self.on_progress(90.0, "混流封装中", "00:02", 0, 0)

        flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0

        # 抖音/通用 dual_dash 智能校验：若独立音频轨异常（不含有效音频流），则保留视频轨原声以避免误抹音
        has_valid_audio_track = True
        try:
            ffprobe_exe = os.path.join(os.path.dirname(ff_exe), "ffprobe.exe" if os.name == "nt" else "ffprobe")
            if os.path.exists(ffprobe_exe):
                pr_a = subprocess.run(
                    [ffprobe_exe, "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=codec_type", "-of", "csv=p=0", tmp_audio],
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=flags, timeout=15
                )
                if not pr_a.stdout.decode("utf-8", errors="ignore").strip():
                    pr_v = subprocess.run(
                        [ffprobe_exe, "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=codec_type", "-of", "csv=p=0", tmp_video],
                        stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=flags, timeout=15
                    )
                    if pr_v.stdout.decode("utf-8", errors="ignore").strip():
                        has_valid_audio_track = False
                        if self.on_log:
                            self.on_log("[音画合一] 检测到视频轨已自带完整音轨，保留原音轨封装")
        except Exception:
            pass

        # 显式流映射（-map 0:v:0 -map 1:a:0 彻底避免静音轨或默认选轨错误丢弃真实音频）
        cmd = (
            [
                ff_exe, "-y",
                "-i", tmp_video,
                "-i", tmp_audio,
                "-map", "0:v:0",
                "-map", "1:a:0",
                "-c:v", "copy",
                "-c:a", "copy",
                "-movflags", "+faststart",
                final_mp4
            ]
            if has_valid_audio_track
            else [
                ff_exe, "-y",
                "-i", tmp_video,
                "-c", "copy",
                "-movflags", "+faststart",
                final_mp4
            ]
        )
        try:
            rc, _out_b, err_b = self._run_cancellable_subprocess(cmd, timeout=120)
            # 若无损 copy 混流受阻（例如部分音轨编码非 AAC，无法以 copy 形式装入 MP4），自动降级为 AAC 极速转码混流
            if rc != 0 or not os.path.exists(final_mp4) or os.path.getsize(final_mp4) == 0:
                if self._is_cancelled or self._is_paused:
                    return
                if self.on_log:
                    self.on_log("[音画合一] 无损直接混流受限，正在自动降级转码为 AAC 高清音轨混流...")
                fallback_cmd = [
                    ff_exe, "-y",
                    "-i", tmp_video,
                    "-i", tmp_audio,
                    "-map", "0:v:0",
                    "-map", "1:a:0",
                    "-c:v", "copy",
                    "-c:a", "aac",
                    "-b:a", "192k",
                    "-movflags", "+faststart",
                    final_mp4
                ]
                rc, _out_b, err_b = self._run_cancellable_subprocess(fallback_cmd, timeout=180)

            if rc == 0 and os.path.exists(final_mp4) and os.path.getsize(final_mp4) > 0:
                if self.task_data.get("del_after_done", config.get("del_tmp_files", True)):
                    try:
                        import shutil
                        shutil.rmtree(temp_dir, ignore_errors=True)
                    except Exception:
                        pass

                final_size = os.path.getsize(final_mp4)
                if self.on_log:
                    self.on_log(f"[音画合一] 恭喜！音视频无损合并完成: {os.path.basename(final_mp4)} ({format_size(final_size)})")
                if self.on_progress:
                    self.on_progress(100.0, "完成", "", final_size, final_size)
                if self.on_finished:
                    self.on_finished(True, "下载完成", final_mp4)
            else:
                if self._is_cancelled or self._is_paused:
                    try:
                        if os.path.exists(final_mp4):
                            os.remove(final_mp4)
                    except Exception:
                        pass
                    return
                err_text = (err_b or b"").decode("utf-8", errors="ignore")[:300]
                if self.on_finished:
                    self.on_finished(False, f"FFmpeg 封装失败: {err_text}", "")
        except Exception as e:
            if self.on_finished:
                self.on_finished(False, f"调用 FFmpeg 异常: {e}", "")

    def _download_track(self, track_url, headers, out_path, prog_start, prog_end, track_name=""):
        """下载单个音视频轨道，支持多线程分块与单流重试"""
        if self._is_cancelled or self._is_paused:
            return False

        content_length = 0
        accept_ranges = False
        try:
            head_resp = self.session.head(track_url, headers=headers, allow_redirects=True, timeout=10)
            if head_resp.status_code < 400:
                content_length = int(head_resp.headers.get("Content-Length", 0))
                accept_ranges = "bytes" in head_resp.headers.get("Accept-Ranges", "").lower()
        except Exception:
            pass

        if content_length <= 0:
            try:
                probe_h = dict(headers)
                probe_h["Range"] = "bytes=0-0"
                with self.session.get(track_url, headers=probe_h, stream=True, timeout=8) as pr:
                    if pr.status_code in (200, 206):
                        accept_ranges = (pr.status_code == 206)
                        cr = pr.headers.get("Content-Range", "")
                        if "/" in cr:
                            tot_s = cr.split("/")[-1].strip()
                            if tot_s.isdigit():
                                content_length = int(tot_s)
                        if content_length <= 0:
                            cl = pr.headers.get("Content-Length", "")
                            if cl.isdigit() and pr.status_code == 200:
                                content_length = int(cl)
            except Exception:
                pass

        thread_num = int(self.task_data.get("thread_count", config.get("max_threads_per_task", 8)))
        if accept_ranges and content_length > 2 * 1024 * 1024 and thread_num > 1:
            if self._download_chunked_track(track_url, headers, out_path, content_length, thread_num, prog_start, prog_end, track_name):
                return True
            if self._is_cancelled or self._is_paused:
                return False
            if self.on_log:
                self.on_log(f"[{track_name or '轨道'}] 多分块下载未完成，自动切换为单流稳定续传...")
        return self._download_single_stream_track(track_url, headers, out_path, content_length, prog_start, prog_end, track_name)

    def _download_chunked_track(self, url, headers, out_path, total_size, num_threads, prog_start, prog_end, track_name):
        """多线程分块下载音视频单轨"""
        part_size = total_size // num_threads
        part_ranges = []
        for i in range(num_threads):
            start = i * part_size
            end = total_size - 1 if i == num_threads - 1 else (start + part_size - 1)
            part_ranges.append((start, end))

        part_files = [f"{out_path}.part{i}" for i in range(num_threads)]
        downloaded_bytes = [0] * num_threads
        chunk_errors = []
        lock = threading.Lock()
        last_time = time.time()
        last_downloaded = 0

        def download_chunk(idx, start_byte, end_byte):
            nonlocal last_time, last_downloaded
            part_path = part_files[idx]
            cur_start = start_byte

            if os.path.exists(part_path):
                existing_bytes = os.path.getsize(part_path)
                if 0 < existing_bytes <= (end_byte - start_byte + 1):
                    cur_start = start_byte + existing_bytes
                    with lock:
                        downloaded_bytes[idx] = existing_bytes

            if cur_start > end_byte:
                return

            max_retries = 5
            mode = "ab" if cur_start > start_byte else "wb"
            for attempt in range(max_retries):
                if self._is_cancelled or self._is_paused:
                    return
                try:
                    with self._refresh_lock:
                        chunk_headers = dict(headers)
                    chunk_headers["Range"] = f"bytes={cur_start}-{end_byte}"
                    with self._session_lock:
                        cur_sess = self.session
                    with cur_sess.get(url, headers=chunk_headers, stream=True, timeout=(10, 25)) as r:
                        if r.status_code == 429:
                            ra = 0.0
                            try:
                                ra = float(r.headers.get("Retry-After", 0) or 0)
                            except Exception:
                                ra = 0.0
                            time.sleep(min(max(ra, 1.5 + attempt * 1.2), 10.0))
                            continue
                        if r.status_code in (401, 403, 412):
                            self._handle_rejected_response(r, label=f"[分块 {idx}] ", mark_abnormal=attempt >= max_retries - 2)
                            with self._refresh_lock:
                                headers.update(self.task_data.get("headers", {}))
                                chunk_headers.update(headers)
                            time.sleep(1.0)
                            continue
                        if r.status_code == 200 and cur_start > start_byte:
                            raise IOError("服务器不支持断点 Range 续传 (返回 HTTP 200)")
                        if r.status_code not in (200, 206):
                            r.raise_for_status()
                        with open(part_path, mode) as f:
                            for chunk in r.iter_content(chunk_size=256 * 1024):
                                if self._is_cancelled or self._is_paused:
                                    return
                                if chunk:
                                    global_rate_limiter.throttle(len(chunk), lambda: self._is_cancelled or self._is_paused)
                                    f.write(chunk)
                                    cur_start += len(chunk)
                                    with lock:
                                        downloaded_bytes[idx] += len(chunk)
                                        cur_total = sum(downloaded_bytes)
                                        now = time.time()
                                        if now - last_time >= 0.25:
                                            speed = (cur_total - last_downloaded) / (now - last_time)
                                            last_time = now
                                            last_downloaded = cur_total
                                            ratio = cur_total / total_size if total_size > 0 else 0
                                            mapped_pct = prog_start + ratio * (prog_end - prog_start)
                                            spd_str = f"{format_size(speed)}/s"
                                            eta_sec = int((total_size - cur_total) / speed) if speed > 0 else 0
                                            eta_str = f"{eta_sec // 60:02d}:{eta_sec % 60:02d}"
                                            if self.on_progress:
                                                self.on_progress(mapped_pct, spd_str, eta_str, cur_total, total_size)
                    if cur_start > end_byte:
                        return
                except Exception as e:
                    mode = "ab"
                    if attempt < max_retries - 1 and not (self._is_cancelled or self._is_paused):
                        time.sleep(1.0 + attempt * 0.8 + (idx % 5) * 0.15)
                    else:
                        with lock:
                            chunk_errors.append(str(e))

        with ThreadPoolExecutor(max_workers=num_threads) as executor:
            for idx, (s, e) in enumerate(part_ranges):
                executor.submit(download_chunk, idx, s, e)

        if self._is_cancelled and not self._is_paused:
            for p in part_files:
                if os.path.exists(p):
                    try: os.remove(p)
                    except Exception: pass
            return False
        if self._is_paused:
            return False

        if sum(downloaded_bytes) < total_size:
            for p in part_files:
                if os.path.exists(p):
                    try: os.remove(p)
                    except Exception: pass
            if chunk_errors and self.on_log:
                self.on_log(f"[{track_name or '轨道'}分块告警] 部分分块失败 ({chunk_errors[-1]})")
            return False

        with open(out_path, "wb") as out_f:
            for p in part_files:
                if os.path.exists(p):
                    with open(p, "rb") as in_f:
                        while True:
                            buf = in_f.read(1024 * 1024)
                            if not buf: break
                            out_f.write(buf)
                    try: os.remove(p)
                    except Exception: pass
        return os.path.exists(out_path) and os.path.getsize(out_path) > 0

    def _download_single_stream_track(self, url, headers, out_path, total_size, prog_start, prog_end, track_name):
        """单流平滑下载音视频单轨"""
        tmp_out = f"{out_path}.tmp"
        last_time = time.time()
        last_dl = 0
        cur_dl = 0
        max_retries = 3
        stream_ok = False  # 是否至少有一次成功建立数据流并写入临时文件

        for attempt in range(max_retries):
            if self._is_cancelled or self._is_paused:
                break
            try:
                cur_headers = dict(headers)
                mode = "wb"
                if os.path.exists(tmp_out) and os.path.getsize(tmp_out) > 0:
                    cur_dl = os.path.getsize(tmp_out)
                    cur_headers["Range"] = f"bytes={cur_dl}-"
                    mode = "ab"

                with self.session.get(url, headers=cur_headers, stream=True, timeout=(10, 25)) as r:
                    if r.status_code == 429:
                        ra = 0.0
                        try:
                            ra = float(r.headers.get("Retry-After", 0) or 0)
                        except Exception:
                            ra = 0.0
                        time.sleep(min(max(ra, 1.5 + attempt * 1.2), 10.0))
                        continue
                    if r.status_code in (401, 403, 412):
                        self._handle_rejected_response(r, mark_abnormal=attempt >= max_retries - 2)
                        with self._refresh_lock:
                            headers.update(self.task_data.get("headers", {}))
                            cur_headers.update(headers)
                        time.sleep(1.0)
                        continue
                    if r.status_code == 200 and mode == "ab":
                        # 服务器忽略 Range 返回完整文件，重新覆写避免内容翻倍损坏
                        mode = "wb"
                        cur_dl = 0
                        last_dl = 0
                    elif r.status_code not in (200, 206):
                        r.raise_for_status()
                    if total_size <= 0:
                        cl = r.headers.get("Content-Length")
                        if cl and cl.isdigit():
                            total_size = int(cl) + (cur_dl if mode == "ab" else 0)

                    with open(tmp_out, mode) as f:
                        for chunk in r.iter_content(chunk_size=256 * 1024):
                            if self._is_cancelled or self._is_paused:
                                break
                            if chunk:
                                global_rate_limiter.throttle(len(chunk), lambda: self._is_cancelled or self._is_paused)
                                f.write(chunk)
                                cur_dl += len(chunk)
                                now = time.time()
                                if now - last_time >= 0.25:
                                    speed = (cur_dl - last_dl) / (now - last_time)
                                    last_time = now
                                    last_dl = cur_dl
                                    ratio = cur_dl / total_size if total_size > 0 else 0
                                    mapped_pct = prog_start + ratio * (prog_end - prog_start)
                                    spd_str = f"{format_size(speed)}/s"
                                    eta_sec = int((total_size - cur_dl) / speed) if (speed > 0 and total_size > 0) else 0
                                    eta_str = f"{eta_sec // 60:02d}:{eta_sec % 60:02d}"
                                    if self.on_progress:
                                        self.on_progress(mapped_pct, spd_str, eta_str, cur_dl, total_size)
                stream_ok = True
                break
            except Exception as e:
                if attempt < max_retries - 1 and not (self._is_cancelled or self._is_paused):
                    time.sleep(1.0)
                else:
                    if os.path.exists(tmp_out):
                        try: os.remove(tmp_out)
                        except Exception: pass
                    return False

        if self._is_cancelled and not self._is_paused:
            if os.path.exists(tmp_out):
                try: os.remove(tmp_out)
                except Exception: pass
            return False
        if self._is_paused:
            return False

        # 重试耗尽仍未拿到任何数据：如实报告原因，绝不对不存在的临时文件重命名
        if not stream_ok or not os.path.exists(tmp_out) or os.path.getsize(tmp_out) == 0:
            if self.on_log:
                self.on_log(f"[{track_name or '轨道'}下载失败] {self._reject_failure_message('未从目标服务器接收到数据')}")
            if os.path.exists(tmp_out):
                try: os.remove(tmp_out)
                except Exception: pass
            return False

        if os.path.exists(out_path):
            try: os.remove(out_path)
            except Exception: pass
        os.rename(tmp_out, out_path)
        return os.path.exists(out_path) and os.path.getsize(out_path) > 0
