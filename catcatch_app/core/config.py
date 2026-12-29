"""
CatCatch Downloader - Configuration & Multi-Proxy Manager
支持无代理、跟随系统代理、以及多节点自定义代理池切换
"""
import os
import json
import sys
import time
import uuid
import re
import urllib.request
from urllib.parse import urlparse

APP_VERSION = "v3.5.0"

if getattr(sys, 'frozen', False):
    ROOT_DIR = os.path.dirname(os.path.abspath(sys.executable))
    _MEI = getattr(sys, '_MEIPASS', '')
    if _MEI and os.path.exists(os.path.join(_MEI, "catcatch_app", "resources")):
        APP_DIR = os.path.join(_MEI, "catcatch_app")
    else:
        APP_DIR = os.path.join(ROOT_DIR, "catcatch_app")
    CONFIG_FILE = os.path.join(ROOT_DIR, "config.json")
    TASKS_FILE = os.path.join(ROOT_DIR, "tasks.json")
else:
    SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
    APP_DIR = os.path.dirname(SCRIPT_DIR)
    ROOT_DIR = os.path.dirname(APP_DIR)
    if os.path.exists(os.path.join(ROOT_DIR, "config.json")):
        CONFIG_FILE = os.path.join(ROOT_DIR, "config.json")
        TASKS_FILE = os.path.join(ROOT_DIR, "tasks.json")
    else:
        CONFIG_FILE = os.path.join(APP_DIR, "config.json")
        TASKS_FILE = os.path.join(APP_DIR, "tasks.json")

DEFAULT_PROXIES = [
    {"id": "clash", "name": "Clash / Clash Verge (7890)", "url": "http://127.0.0.1:7890"},
    {"id": "v2ray", "name": "v2rayN / Xray SOCKS5 (10808)", "url": "socks5://127.0.0.1:10808"},
    {"id": "v2ray_http", "name": "v2rayN HTTP (10809)", "url": "http://127.0.0.1:10809"}
]

DEFAULT_CONFIG = {
    # 路径配置 (默认均由运行时动态探测，不硬编码任何盘符路径)
    "save_dir": os.path.join(ROOT_DIR, "Downloads"),
    "temp_segments_dir": os.path.join(ROOT_DIR, "Temp_Segments"),  # 专用临时分片切片存放目录
    "ffmpeg_path": "",
    "re_cli_path": "",
    "v3_cli_path": "",
    "extension_dir": "",            # 浏览器扩展目录 (动态自适应或用户自定义)
    
    # 网络与服务配置
    "server_host": "127.0.0.1",
    "server_port": 18910,
    
    # 代理体系: "none" (直连/不使用代理), "system" (跟随系统代理), "manual" (手动选择代理)
    "proxy_mode": "none",
    "active_proxy_id": "clash",
    "proxies": DEFAULT_PROXIES,
    
    # 下载与格式核心设置
    "max_concurrent_tasks": 3,
    "max_threads_per_task": 8,
    "speed_limit_kbps": 0,          # 全局下载限速 (KB/s)，0 表示不限速
    "del_tmp_files": True,
    "auto_merge": True,
    "auto_convert_mp4": True,       # 自动转封装为标准 MP4 格式
    "attach_metadata": True,        # 下载的文件名自动标注 分辨率 与 时长 规格
    "stream_engine": "RE",          # "RE" or "V3" or "INTERNAL"
    "auto_enhance_video": False,    # 下载完成后自动高清增强 (默认关闭，可手动开启)
    "enhance_mode": "fast",         # "fast" (极速清晰增强) or "ai" (Real-ESRGAN 本地免费超分)
    "enhance_scale": 2,             # 2 or 4
    "realesrgan_path": "",
    
    # 界面设置
    "theme": "editorial",
    "table_column_widths": {},
    "table_hscroll_pos": 0,
    "custom_background_image": "",
    "background_opacity": 0.45,
    "close_to_tray": True,
    "notify_on_complete": True,
    "notify_on_error": True,
    "auto_start_tasks": True,
    "auto_check_update": True,
    "update_source_url": "",
    "auto_token_refresh": True,
    "auto_filter_m3u8_ads": True,
    "has_seen_spotlight_guide": False,
    "star_prompt_period_weeks": 1,
    "star_prompt_last_shown": 0,
    "star_prompt_last_version": "",
    "site_configs": {},
    "site_preferences": [],
}


# N_m3u8DL-RE 官方开源发布地址与镜像
NM3U8DL_RE_DOWNLOAD_URL = "https://github.com/nilaoda/N_m3u8DL-RE/releases"
NM3U8DL_RE_LATEST_RELEASE = "https://github.com/nilaoda/N_m3u8DL-RE/releases/latest"
NM3U8DL_RE_MIRROR_URL = "https://ghproxy.net/https://github.com/nilaoda/N_m3u8DL-RE/releases"


def find_executable(name, search_dirs=None):
    """
    全盘与常用目录智能探测可执行文件 (如 ffmpeg.exe)
    支持大小写不敏感匹配以及多候选路径遍历 (优先识别 PyInstaller 内置打包的核心)
    """
    if search_dirs is None:
        search_dirs = [
            ROOT_DIR,
            APP_DIR,
            os.getcwd(),
            os.path.join(ROOT_DIR, "bin"),
            os.path.join(ROOT_DIR, "tools"),
            os.path.join(ROOT_DIR, "ffmpeg"),
            os.path.dirname(ROOT_DIR),
            os.path.join(os.path.expanduser("~"), "Downloads"),
            os.path.join(os.path.expanduser("~"), "Desktop"),
        ]
        _MEI = getattr(sys, '_MEIPASS', '')
        if _MEI:
            search_dirs.insert(0, _MEI)
            search_dirs.insert(1, os.path.join(_MEI, "bin"))

        for p in os.environ.get("PATH", "").split(os.pathsep):
            if p and p not in search_dirs:
                search_dirs.append(p)
    
    target_lower = name.lower()
    for d in search_dirs:
        if not d:
            continue
        if isinstance(d, list):
            candidates_dirs = d
        else:
            candidates_dirs = [d]

        for sub_d in candidates_dirs:
            if not sub_d or not os.path.isdir(sub_d):
                continue
            try:
                # 1. 尝试直接精确匹配
                cand = os.path.join(sub_d, name)
                if os.path.isfile(cand):
                    return os.path.abspath(cand)
                # 2. 尝试不区分大小写遍历
                for fn in os.listdir(sub_d):
                    if fn.lower() == target_lower:
                        cand_found = os.path.join(sub_d, fn)
                        if os.path.isfile(cand_found):
                            return os.path.abspath(cand_found)
            except Exception:
                continue
    return ""


def find_nm3u8dl(prefer="RE"):
    """
    智能自动探测电脑上的 N_m3u8DL-RE 或 N_m3u8DL-CLI 执行程序。
    支持在 PyInstaller 打包环境、项目根目录、子目录、用户下载目录及 PATH 中动态搜寻。
    返回: (exe_path, engine_type) 如 ("E:/.../N_m3u8DL-RE.exe", "RE")；未找到返回 ("", "")
    """
    search_dirs = [
        ROOT_DIR,
        APP_DIR,
        os.getcwd(),
        os.path.join(ROOT_DIR, "bin"),
        os.path.join(ROOT_DIR, "tools"),
        os.path.join(ROOT_DIR, "engine"),
        os.path.join(ROOT_DIR, "engines"),
        os.path.join(ROOT_DIR, "cli"),
        os.path.dirname(ROOT_DIR),
        os.path.join(os.path.expanduser("~"), "Downloads"),
        os.path.join(os.path.expanduser("~"), "Desktop"),
    ]
    _MEI = getattr(sys, '_MEIPASS', '')
    if _MEI:
        search_dirs.insert(0, _MEI)
        search_dirs.insert(1, os.path.join(_MEI, "bin"))
        search_dirs.insert(2, os.path.join(_MEI, "engine"))

    for p in os.environ.get("PATH", "").split(os.pathsep):
        if p and p not in search_dirs:
            search_dirs.append(p)

    re_candidates = []
    v3_candidates = []

    for d in search_dirs:
        if not d or not os.path.isdir(d):
            continue
        try:
            for f in os.listdir(d):
                fl = f.lower()
                if not fl.endswith(".exe"):
                    continue
                full_p = os.path.abspath(os.path.join(d, f))
                if not os.path.isfile(full_p):
                    continue
                if "n_m3u8dl-re" in fl or "n-m3u8dl-re" in fl or ("m3u8dl" in fl and "re" in fl):
                    if full_p not in re_candidates:
                        re_candidates.append(full_p)
                elif "n_m3u8dl-cli" in fl or "m3u8dl" in fl:
                    if full_p not in v3_candidates:
                        v3_candidates.append(full_p)
        except Exception:
            continue

    if prefer == "RE":
        if re_candidates:
            return re_candidates[0], "RE"
        if v3_candidates:
            return v3_candidates[0], "V3"
    else:
        if v3_candidates:
            return v3_candidates[0], "V3"
        if re_candidates:
            return re_candidates[0], "RE"

    return "", ""


def get_nm3u8dl_status():
    """获取当前 N_m3u8DL 下载核心的就绪状态与官方更新/下载地址"""
    re_path = config.get("re_cli_path", "")
    v3_path = config.get("v3_cli_path", "")
    
    re_exists = bool(re_path and os.path.exists(re_path))
    v3_exists = bool(v3_path and os.path.exists(v3_path))
    
    # 若缓存记录失效，实时动态重扫
    if not re_exists:
        found_re, _ = find_nm3u8dl(prefer="RE")
        if found_re:
            config.set("re_cli_path", found_re)
            re_path = found_re
            re_exists = True

    if not v3_exists:
        found_v3, _ = find_nm3u8dl(prefer="V3")
        if found_v3:
            config.set("v3_cli_path", found_v3)
            v3_path = found_v3
            v3_exists = True

    found = re_exists or v3_exists
    active_path = re_path if re_exists else (v3_path if v3_exists else "")
    engine = "RE" if re_exists else ("V3" if v3_exists else "")

    return {
        "found": found,
        "re_path": re_path if re_exists else "",
        "v3_path": v3_path if v3_exists else "",
        "active_path": active_path,
        "engine": engine,
        "download_url": NM3U8DL_RE_DOWNLOAD_URL,
        "latest_url": NM3U8DL_RE_LATEST_RELEASE,
        "mirror_url": NM3U8DL_RE_MIRROR_URL
    }


def get_temp_segments_dir():
    """获取并确保临时分片存放目录存在"""
    d = config.get("temp_segments_dir") or os.path.join(ROOT_DIR, "Temp_Segments")
    try:
        os.makedirs(d, exist_ok=True)
    except Exception:
        pass
    return d


def is_proxy_alive(proxy_url, timeout=0.5):
    """
    极速检测代理服务端口是否连通探活
    返回: (is_alive, reason)
    """
    if not proxy_url or proxy_url.lower() in ["none", "direct"]:
        return True, "直连"
    if proxy_url.lower() in ["system", "__system__"]:
        sys_p = detect_system_proxy()
        if sys_p:
            return is_proxy_alive(sys_p, timeout)
        return True, "跟随系统"
    try:
        import urllib.parse, socket
        norm_url = normalize_proxy_url(proxy_url)
        parsed = urllib.parse.urlsplit(norm_url)
        host = parsed.hostname or "127.0.0.1"
        port = parsed.port or (1080 if "socks" in (parsed.scheme or "") else 80)
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(timeout)
        try:
            sock.connect((host, port))
            sock.close()
            return True, "端口通畅"
        except Exception as e:
            sock.close()
            return False, str(e)
    except Exception as e:
        return False, str(e)


_ACTIVE_PROXIES_CACHE = None
_ACTIVE_PROXIES_CACHE_TIME = 0.0

def detect_local_active_proxies(force_refresh=False):
    """
    超高速并发扫描常见本地代理客户端监听端口 (sing-box 1080, Clash 7890/7891, v2rayN 10808/10809, SOCKS5 3080 等)
    使用并发线程池 + 6秒内存缓存，彻底消除主界面右键与按钮卡顿 (0ms 响应)
    """
    global _ACTIVE_PROXIES_CACHE, _ACTIVE_PROXIES_CACHE_TIME
    now = time.time()
    if not force_refresh and _ACTIVE_PROXIES_CACHE is not None and (now - _ACTIVE_PROXIES_CACHE_TIME < 6.0):
        return list(_ACTIVE_PROXIES_CACHE)

    candidates = [
        ("singbox_1080", "sing-box / SOCKS5 (1080)", "http://127.0.0.1:1080", "127.0.0.1", 1080),
        ("clash_7890", "Clash / Verge (7890)", "http://127.0.0.1:7890", "127.0.0.1", 7890),
        ("clash_7891", "Clash Mixed (7891)", "http://127.0.0.1:7891", "127.0.0.1", 7891),
        ("v2ray_10808", "v2rayN SOCKS5 (10808)", "socks5://127.0.0.1:10808", "127.0.0.1", 10808),
        ("v2ray_10809", "v2rayN HTTP (10809)", "http://127.0.0.1:10809", "127.0.0.1", 10809),
        ("socks_3080", "Local SOCKS5 (3080)", "socks5://127.0.0.1:3080", "127.0.0.1", 3080),
    ]
    import socket
    from concurrent.futures import ThreadPoolExecutor

    def check_cand(item):
        pid, name, url, host, port = item
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.settimeout(0.2)
            s.connect((host, port))
            s.close()
            return {"id": pid, "name": f"{name} (在线)", "url": url, "port": port}
        except Exception:
            return None

    sys_cand = detect_system_proxy()
    if sys_cand:
        try:
            sp = normalize_proxy_url(sys_cand)
            u_sp = urlparse(sp)
            if u_sp.hostname in ("127.0.0.1", "localhost") and u_sp.port:
                if not any(c[4] == u_sp.port for c in candidates):
                    candidates.insert(0, ("sys_local", f"系统代理 ({u_sp.port})", sp, "127.0.0.1", int(u_sp.port)))
        except Exception:
            pass

    active = []
    with ThreadPoolExecutor(max_workers=len(candidates)) as pool:
        results = pool.map(check_cand, candidates)
        for r in results:
            if r:
                active.append(r)

    _ACTIVE_PROXIES_CACHE = active
    _ACTIVE_PROXIES_CACHE_TIME = now
    return active


def normalize_proxy_url(url: str) -> str:
    """标准化代理 URL，纠正常见拼写错误，若无协议前缀则补全 http://"""
    url = (url or "").strip()
    if not url:
        return ""
    # 纠正常见拼写如 sock5:// -> socks5://
    low = url.lower()
    if low.startswith("sock5://"):
        url = "socks5://" + url[8:]
    elif low.startswith("sock4://"):
        url = "socks4://" + url[8:]
    elif low.startswith("socks://"):
        url = "socks5://" + url[8:]
    elif "://" not in url:
        url = f"http://{url}"
    return url


def detect_system_proxy():
    """获取 Windows 当前系统代理"""
    try:
        proxies = urllib.request.getproxies()
        if "http" in proxies:
            return normalize_proxy_url(proxies["http"])
        if "https" in proxies:
            return normalize_proxy_url(proxies["https"])
        if "all" in proxies:
            return normalize_proxy_url(proxies["all"])
    except Exception:
        pass
    return ""


def clean_filename(name):
    """过滤 Windows 文件名非法字符"""
    if not name:
        return "video"
    return re.sub(r'[\\/*?:"<>|]', '_', str(name)).strip()


def format_resolution(res):
    """格式化分辨率标识 (如 1280x720 -> 720P, 1920x1080 -> 1080P)"""
    if not res:
        return ""
    r = str(res).lower()
    if "1080" in r:
        return "1080P"
    elif "720" in r:
        return "720P"
    elif "2160" in r or "4k" in r:
        return "4K"
    elif "480" in r:
        return "480P"
    elif "360" in r:
        return "360P"
    return str(res).upper()


def format_duration(dur):
    """格式化时长标识 (如 5120 秒 -> 01h25m20s)"""
    if not dur:
        return ""
    try:
        sec = int(float(dur))
        if sec <= 0:
            return ""
        h = sec // 3600
        m = (sec % 3600) // 60
        s = sec % 60
        if h > 0:
            return f"{h:02d}h{m:02d}m{s:02d}s"
        return f"{m:02d}m{s:02d}s"
    except Exception:
        return str(dur)


def build_save_name(title, resolution="", duration=""):
    """根据视频名称、分辨率、时长智能生成规整的保存文件名"""
    base_title = clean_filename(title)
    if not config.get("attach_metadata", True):
        return base_title

    parts = [base_title]
    res_tag = format_resolution(resolution)
    dur_tag = format_duration(duration)

    if res_tag and f"[{res_tag}]" not in base_title:
        parts.append(f"[{res_tag}]")
    if dur_tag and f"[{dur_tag}]" not in base_title:
        parts.append(f"[{dur_tag}]")

    return " ".join(parts)


class Config:
    def __init__(self):
        self._config = dict(DEFAULT_CONFIG)
        self.load()
        self._auto_detect_tools()

    def _auto_detect_tools(self):
        # 1. FFmpeg 自动探测
        if not self._config.get("ffmpeg_path") or not os.path.exists(self._config.get("ffmpeg_path")):
            self._config["ffmpeg_path"] = find_executable("ffmpeg.exe")
        
        # 2. N_m3u8DL-RE 动态寻找
        if not self._config.get("re_cli_path") or not os.path.exists(self._config.get("re_cli_path")):
            found_re, _ = find_nm3u8dl(prefer="RE")
            if found_re:
                self._config["re_cli_path"] = found_re
            
        # 3. N_m3u8DL-CLI v3 动态寻找
        if not self._config.get("v3_cli_path") or not os.path.exists(self._config.get("v3_cli_path")):
            found_v3, _ = find_nm3u8dl(prefer="V3")
            if found_v3:
                self._config["v3_cli_path"] = found_v3

        # 4. 下载目录校验与自动初始化
        save_dir = self._config.get("save_dir")
        if not save_dir or not os.path.exists(os.path.abspath(save_dir)):
            self._config["save_dir"] = os.path.join(ROOT_DIR, "Downloads")
        try:
            os.makedirs(self._config["save_dir"], exist_ok=True)
        except Exception:
            pass

    def rescan_tools(self):
        """强制重新全盘探测 FFmpeg 与 N_m3u8DL 引擎并更新配置"""
        self._config["ffmpeg_path"] = find_executable("ffmpeg.exe")
        found_re, _ = find_nm3u8dl(prefer="RE")
        self._config["re_cli_path"] = found_re
        found_v3, _ = find_nm3u8dl(prefer="V3")
        self._config["v3_cli_path"] = found_v3
        self.save()
        return get_nm3u8dl_status()

    def load(self):
        if os.path.exists(CONFIG_FILE):
            try:
                with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                    saved = json.load(f)
                    # 关键防御：校验保存的绝对路径。如果因移动文件夹、换电脑或临时解压目录导致路径失效，
                    # 立即丢弃无效配置，由动态探测算法按当前环境自动重新搜寻，坚决避免使用硬编码死路径。
                    for path_key in ["ffmpeg_path", "re_cli_path", "v3_cli_path", "extension_dir"]:
                        if path_key in saved and saved[path_key]:
                            val = str(saved[path_key])
                            if "_MEI" in val or "AppData\\Local\\Temp" in val or not os.path.exists(val):
                                del saved[path_key]
                    if "save_dir" in saved and saved["save_dir"]:
                        if not os.path.exists(saved["save_dir"]):
                            saved["save_dir"] = os.path.join(ROOT_DIR, "Downloads")
                    self._config.update(saved)
            except Exception as e:
                print(f"[Config] 加载配置文件失败: {e}")

    def save(self):
        try:
            os.makedirs(os.path.dirname(CONFIG_FILE), exist_ok=True)
            dump_data = dict(self._config)
            # 任何 PyInstaller 打包环境产生的临时解压路径 (_MEI) 绝不写入持久化配置文件
            for path_key in ["ffmpeg_path", "re_cli_path", "v3_cli_path"]:
                val = str(dump_data.get(path_key, ""))
                if "_MEI" in val or "AppData\\Local\\Temp" in val:
                    dump_data[path_key] = ""
            with open(CONFIG_FILE, "w", encoding="utf-8") as f:
                json.dump(dump_data, f, indent=2, ensure_ascii=False)
        except Exception as e:
            print(f"[Config] 保存配置文件失败: {e}")

    def get(self, key, default=None):
        return self._config.get(key, default)

    def set(self, key, value):
        self._config[key] = value
        self.save()

    def update(self, d):
        self._config.update(d)
        self.save()

    @property
    def all(self):
        return dict(self._config)

    # 代理控制辅助方法
    def get_effective_proxy(self, validate=True):
        """解析并返回当前生效的有效代理 URL，自动探活并优雅降级，返回空字符串表示直连"""
        mode = self._config.get("proxy_mode", "none")
        if mode == "none":
            return ""
        elif mode == "system":
            sys_p = detect_system_proxy()
            if sys_p and validate:
                alive, _ = is_proxy_alive(sys_p, timeout=0.4)
                if alive:
                    return sys_p
            return sys_p
        elif mode == "manual":
            active_id = self._config.get("active_proxy_id")
            selected_url = ""
            proxies = self._config.get("proxies", [])
            for p in proxies:
                if p.get("id") == active_id:
                    selected_url = normalize_proxy_url(p.get("url", ""))
                    break
            
            if selected_url:
                if not validate:
                    return selected_url
                is_alive, _ = is_proxy_alive(selected_url, timeout=0.25)
                if is_alive:
                    return selected_url
                # 优先快速探活本机活跃在线端口 (Clash 7890 等)
                actives = detect_local_active_proxies()
                if actives:
                    return actives[0]["url"]
                # 若配置的代理端口离线，在用户配置的其它代理列表中寻找活着的节点
                for p in proxies:
                    cand_url = normalize_proxy_url(p.get("url", ""))
                    if cand_url and cand_url != selected_url:
                        alive, _ = is_proxy_alive(cand_url, timeout=0.2)
                        if alive:
                            return cand_url
                # 尝试系统代理
                sys_p = detect_system_proxy()
                if sys_p and is_proxy_alive(sys_p, timeout=0.2)[0]:
                    return sys_p
                return selected_url
        return ""

    def get_proxies_list(self):
        return self._config.get("proxies", [])

    def add_proxy(self, name, url):
        pid = str(uuid.uuid4())[:6]
        proxies = self._config.get("proxies", [])
        proxies.append({"id": pid, "name": name, "url": normalize_proxy_url(url)})
        self._config["proxies"] = proxies
        self.save()
        return pid

    def update_proxy(self, pid, name, url):
        proxies = self._config.get("proxies", [])
        for p in proxies:
            if p.get("id") == pid:
                p["name"] = name
                p["url"] = normalize_proxy_url(url)
                break
        self._config["proxies"] = proxies
        self.save()

    def delete_proxy(self, pid):
        proxies = [p for p in self._config.get("proxies", []) if p.get("id") != pid]
        self._config["proxies"] = proxies
        if self._config.get("active_proxy_id") == pid and proxies:
            self._config["active_proxy_id"] = proxies[0]["id"]
        self.save()

    def get_site_config(self, url_or_domain: str) -> dict:
        dom = extract_site_domain(url_or_domain)
        if not dom:
            return {}
        cfgs = self._config.get("site_configs") or {}
        if dom in cfgs:
            return dict(cfgs[dom])
        parts = dom.split(".")
        if len(parts) >= 2:
            root_dom = ".".join(parts[-2:])
            if root_dom in cfgs:
                return dict(cfgs[root_dom])
        return {}

    def set_site_config(self, url_or_domain: str, cfg: dict):
        dom = extract_site_domain(url_or_domain)
        if not dom:
            return
        cfgs = dict(self._config.get("site_configs") or {})
        cfgs[dom] = dict(cfg)
        self._config["site_configs"] = cfgs
        self.save()

    def delete_site_config(self, url_or_domain: str):
        dom = extract_site_domain(url_or_domain)
        cfgs = dict(self._config.get("site_configs") or {})
        if dom in cfgs:
            del cfgs[dom]
            self._config["site_configs"] = cfgs
            self.save()

    def get_site_preferences(self, url_or_domain: str = "") -> list:
        prefs = list(self._config.get("site_preferences") or [])
        if url_or_domain:
            dom = extract_site_domain(url_or_domain)
            if dom:
                parts = dom.split(".")
                root_dom = ".".join(parts[-2:]) if len(parts) >= 2 else dom
                prefs = [
                    p for p in prefs
                    if (p.get("domain") or "").lower() in (dom, root_dom)
                    or dom.endswith("." + (p.get("domain") or "").lower())
                ]
        prefs.sort(key=lambda p: (int(p.get("priority") or 0), int(p.get("updated_at") or 0)), reverse=True)
        return prefs

    def record_site_preference(
        self,
        page_url: str,
        title: str,
        video_url: str = "",
        media_type: str = "",
        target_format: str = "",
        title_locator: str = "",
        video_locator: str = "",
        html_text: str = "",
        pref_mode: str = "prefer",
        auto_filter_ads=None,
        token_refresh=None,
        pref_id: str = "",
        priority: int = 0,
    ):
        dom = extract_site_domain(page_url)
        if not dom:
            return None
        clean_title = (title or "").strip()
        clean_video = (video_url or "").strip()
        t_loc = (title_locator or "").strip()
        v_loc = (video_locator or "").strip()
        if html_text and (not t_loc or not v_loc):
            inf_t, inf_v = infer_page_locators_from_html(html_text, clean_title, clean_video)
            if not t_loc:
                t_loc = inf_t
            if not v_loc:
                v_loc = inf_v
        loc_sig = extract_video_location_sig(clean_video)
        prefs = list(self._config.get("site_preferences") or [])
        norm_page = _normalize_page_key(page_url)
        mode_val = "exclude" if str(pref_mode).strip().lower() == "exclude" else "prefer"
        try:
            prio_val = int(priority or 0)
        except Exception:
            prio_val = 0
        entry = {
            "id": (pref_id or "").strip() or str(uuid.uuid4())[:8],
            "domain": dom,
            "page_url": (page_url or "").strip(),
            "page_key": norm_page,
            "title": clean_title,
            "video_url": clean_video,
            "video_host": loc_sig.get("host", ""),
            "video_path_prefix": loc_sig.get("path_prefix", ""),
            "video_ext": loc_sig.get("ext", ""),
            "title_locator": t_loc,
            "video_locator": v_loc,
            "pref_mode": mode_val,
            "priority": prio_val,
            "auto_filter_ads": auto_filter_ads if isinstance(auto_filter_ads, bool) else None,
            "token_refresh": token_refresh if isinstance(token_refresh, bool) else None,
            "media_type": (media_type or "").strip(),
            "target_format": (target_format or "").strip().lower(),
            "updated_at": int(time.time()),
        }
        replaced = False
        for i, old in enumerate(prefs):
            if pref_id and old.get("id") == pref_id:
                if not entry["title_locator"] and not title_locator:
                    entry["title_locator"] = old.get("title_locator", "")
                if not entry["video_locator"] and not video_locator:
                    entry["video_locator"] = old.get("video_locator", "")
                prefs[i] = entry
                replaced = True
                break
        if not replaced and not pref_id:
            for i, old in enumerate(prefs):
                old_mode = old.get("pref_mode") or "prefer"
                if old_mode != mode_val:
                    continue
                if norm_page and old.get("page_key") == norm_page:
                    entry["id"] = old.get("id") or entry["id"]
                    if not entry["title_locator"]:
                        entry["title_locator"] = old.get("title_locator", "")
                    if not entry["video_locator"]:
                        entry["video_locator"] = old.get("video_locator", "")
                    prefs[i] = entry
                    replaced = True
                    break
                if clean_title and old.get("domain") == dom and old.get("title") == clean_title:
                    entry["id"] = old.get("id") or entry["id"]
                    prefs[i] = entry
                    replaced = True
                    break
        if not replaced:
            prefs.insert(0, entry)
        prefs.sort(key=lambda p: (int(p.get("priority") or 0), int(p.get("updated_at") or 0)), reverse=True)
        self._config["site_preferences"] = prefs[:200]
        self.save()
        return entry

    def delete_site_preference(self, pref_id: str):
        prefs = [p for p in (self._config.get("site_preferences") or []) if p.get("id") != pref_id]
        self._config["site_preferences"] = prefs
        self.save()


def extract_site_domain(url_or_domain: str) -> str:
    s = (url_or_domain or "").strip()
    if not s:
        return ""
    if "://" not in s and "/" not in s:
        return s.lower().split(":")[0]
    try:
        from urllib.parse import urlparse
        u = urlparse(s if "://" in s else f"https://{s}")
        h = (u.hostname or "").lower()
        if h.startswith("www.") and len(h) > 4:
            h = h[4:]
        return h
    except Exception:
        return ""


def _normalize_page_key(url: str) -> str:
    s = (url or "").strip()
    if not s:
        return ""
    try:
        from urllib.parse import urlparse, parse_qs
        u = urlparse(s)
        qs = parse_qs(u.query)
        drop_keys = {
            "t", "ts", "timestamp", "_", "rand", "nonce", "c", "spm", "from",
            "ref", "share", "st", "e", "token", "sign", "sig", "expires",
            "expire", "exp", "auth", "auth_key", "key", "fbclid", "gclid",
        }
        kept_parts = []
        for k in sorted(qs.keys()):
            kl = k.lower()
            if kl in drop_keys or kl.startswith("utm_"):
                continue
            vals = [v for v in qs[k] if v]
            if vals:
                kept_parts.append(f"{k}={vals[0]}")
        kept = "&".join(kept_parts)
        path = (u.path or "").rstrip("/")
        host = (u.hostname or "").lower()
        if host.startswith("www."):
            host = host[4:]
        return f"{host}{path}?{kept}" if kept else f"{host}{path}"
    except Exception:
        return s.split("#")[0]


def extract_video_location_sig(video_url: str) -> dict:
    s = (video_url or "").strip()
    if not s or not s.startswith("http"):
        return {"host": "", "path_prefix": "", "ext": ""}
    try:
        from urllib.parse import urlparse
        u = urlparse(s)
        host = (u.hostname or "").lower()
        segs = [p for p in (u.path or "").split("/") if p]
        prefix = "/" + "/".join(segs[:2]) if len(segs) >= 2 else ("/" + segs[0] if segs else "")
        ext = os.path.splitext(u.path.lower())[1].lstrip(".")
        return {"host": host, "path_prefix": prefix, "ext": ext}
    except Exception:
        return {"host": "", "path_prefix": "", "ext": ""}


def infer_page_locators_from_html(html_text: str, target_title: str = "", target_video_url: str = "") -> tuple:
    """根据用户填写的正确片名和视频地址，自动分析它们在网页 HTML 中的位置规则 (选择器/JSON键/标签)。"""
    import html as html_lib
    t_loc = ""
    v_loc = ""
    if not html_text:
        return t_loc, v_loc
    clean_t = (target_title or "").strip().strip("《》\"' ")
    if clean_t and len(clean_t) >= 2:
        t_esc = re.escape(clean_t[:40])
        unesc_t = html_lib.unescape(html_text)
        generic_cls = {"active", "clearfix", "wrap", "wrapper", "container", "content", "main", "box", "row", "col", "item", "inner", "header", "footer"}

        def _self_verify(cand_rule: str) -> bool:
            if not cand_rule:
                return False
            extracted, _ = extract_by_locator_from_html(html_text, cand_rule, "")
            return any(
                ex and (clean_t == ex or (clean_t in ex and len(ex) <= len(clean_t) + 12))
                for ex in extracted
            )

        ranked_cands = []
        # 1. 元素自身带 id / class 的标题标签（优先 h1-h6 与最紧凑文本节点，避免外层 #app/#wrapper 误中）
        for m in re.finditer(rf'<(h[1-6]|span|p|li|div)\b[^>]*?\bid=["\']([a-zA-Z0-9_-]+)["\'][^>]*>(.*?)</\1>', unesc_t, re.I | re.S):
            tag_l = m.group(1).lower()
            inner_txt = re.sub(r'<[^>]+>', ' ', m.group(3))
            inner_txt = re.sub(r'\s+', ' ', inner_txt).strip()
            if clean_t in inner_txt and len(inner_txt) <= max(len(clean_t) + 40, 120):
                pri = (0 if tag_l.startswith("h") else (1 if tag_l != "div" else 2), len(inner_txt))
                ranked_cands.append((pri, f"#{m.group(2)}"))
        for m in re.finditer(rf'<(h[1-6]|span|p|li|div)\b[^>]*?\bclass=["\']([^"\']+)["\'][^>]*>(.*?)</\1>', unesc_t, re.I | re.S):
            tag_l = m.group(1).lower()
            inner_txt = re.sub(r'<[^>]+>', ' ', m.group(3))
            inner_txt = re.sub(r'\s+', ' ', inner_txt).strip()
            if clean_t in inner_txt and len(inner_txt) <= max(len(clean_t) + 40, 120):
                cls_tokens = [c for c in m.group(2).split() if c.lower() not in generic_cls and len(c) >= 2]
                if cls_tokens:
                    best_c = next((c for c in cls_tokens if "title" in c.lower() or "name" in c.lower()), cls_tokens[0])
                    pri = (0 if tag_l.startswith("h") else (1 if tag_l != "div" else 2), len(inner_txt))
                    ranked_cands.append((pri, f"{tag_l}.{best_c}"))
        # 2. 父级 id / class -> 子标题标签（容许子标签内嵌套 <a>/<span>）
        for m in re.finditer(rf'id=["\']([a-zA-Z0-9_-]+)["\'][^>]*>(?:(?!</(?:div|section)>).){{0,600}}?<(h[1-6]|li|span|p)[^>]*>(.*?)</\2>', unesc_t, re.I | re.S):
            inner_txt = re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', m.group(3))).strip()
            if clean_t in inner_txt and len(inner_txt) <= max(len(clean_t) + 40, 120):
                ranked_cands.append(((3, len(inner_txt)), f"id:{m.group(1)}>{m.group(2).lower()}"))
        for m in re.finditer(rf'class=["\']([^"\']+)["\'][^>]*>\s*<(li|h[1-6]|span|a|p)[^>]*>(.*?)</\2>', unesc_t, re.I | re.S):
            inner_txt = re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', m.group(3))).strip()
            if clean_t in inner_txt and len(inner_txt) <= max(len(clean_t) + 40, 120):
                cls_tokens = [c for c in m.group(1).split() if c.lower() not in generic_cls and len(c) >= 2]
                if cls_tokens:
                    best_c = next((c for c in cls_tokens if "title" in c.lower() or "name" in c.lower()), cls_tokens[0])
                    ranked_cands.append(((4, len(inner_txt)), f"class:{best_c}>{m.group(2).lower()}"))
        # 3. JSON / Meta / Heading 标签
        for pat, rule_fn in (
            (rf'"(vod_name|video_title|title|name)"\s*:\s*"[^"]*{t_esc}', lambda m: f"json:{m.group(1)}"),
            (rf'<meta[^>]+(?:property|name)=["\']([^"\']+)["\'][^>]+content=["\'][^"\']*{t_esc}', lambda m: f"meta:{m.group(1)}"),
            (rf'<(h[1-6])[^>]*>(?:(?!</\1>).)*?{t_esc}.*?</\1>', lambda m: f"tag:{m.group(1).lower()}"),
        ):
            m = re.search(pat, unesc_t, re.I | re.S)
            if m:
                ranked_cands.append(((5, len(clean_t)), rule_fn(m)))

        ranked_cands.sort(key=lambda x: x[0])
        for _, cand in ranked_cands:
            if _self_verify(cand):
                t_loc = cand
                break

    clean_v = (target_video_url or "").strip()
    if clean_v:
        v_base = clean_v.split("?")[0]
        v_tok = v_base.rstrip("/").split("/")[-1]
        v_search = v_tok if len(v_tok) >= 5 else v_base
        v_esc = re.escape(v_search)
        if re.search(rf'player_aaaa\s*=\s*\{{[^}}]*{v_esc}', html_text, re.I | re.S):
            v_loc = "script:player_aaaa"
        elif "strencode2" in html_text and (".mp4" in clean_v.lower() or "91porn" in clean_v.lower() or "labtcb" in clean_v.lower()):
            v_loc = "script:strencode2"
        else:
            mj = re.search(rf'"(url|video_url|videoUrl|file|play_url|src)"\s*:\s*"[^"]*{v_esc}', html_text, re.I)
            if mj:
                v_loc = f"json:{mj.group(1)}"
            elif re.search(rf'<(?:video|source)[^>]+(?:src|data-src)=["\'][^"\']*{v_esc}', html_text, re.I):
                v_loc = "tag:video_source"
            else:
                sig = extract_video_location_sig(clean_v)
                if sig.get("path_prefix"):
                    v_loc = f"path:{sig['path_prefix']}"
    return t_loc, v_loc


def extract_by_locator_from_html(html_text: str, title_locator: str = "", video_locator: str = "") -> tuple:
    """根据已记录的页面位置规则，从当前网页 HTML 对应位置优先提取片名与视频地址。"""
    import html as html_lib
    titles = []
    streams = []
    if not html_text:
        return titles, streams
    unesc_html = html_lib.unescape(html_text)
    noise_re = re.compile(r"^(?:首页|登录|注册|播放器|无标题|untitled|index|default|video|loading|请稍候)$", re.I)

    def _clean_txt(s: str) -> str:
        s = html_lib.unescape(s or "")
        s = re.sub(r"<[^>]+>", " ", s)
        s = re.sub(r"\s+", " ", s).strip()
        s = re.sub(r"^(?:正在播放|当前播放|在线播放|高清观看|免费观看)\s*[:：]?\s*", "", s, flags=re.I).strip()
        return s

    def _match_title(tl_rule: str, src_html: str) -> str:
        m = None
        if tl_rule.startswith("id:") and ">" in tl_rule:
            cid, ctag = tl_rule[3:].split(">", 1)
            m = re.search(rf'id=["\']{re.escape(cid)}["\'][^>]*>.*?<{re.escape(ctag)}[^>]*>(.*?)</{re.escape(ctag)}>', src_html, re.I | re.S)
        elif tl_rule.startswith("class:") and ">" in tl_rule:
            ccls, ctag = tl_rule[6:].split(">", 1)
            m = re.search(rf'class=["\'][^"\']*\b{re.escape(ccls)}\b[^"\']*["\'][^>]*>.*?<{re.escape(ctag)}[^>]*>(.*?)</{re.escape(ctag)}>', src_html, re.I | re.S)
        elif tl_rule.startswith("json:"):
            jk = tl_rule[5:]
            m = re.search(rf'"{re.escape(jk)}"\s*:\s*"([^"\\]{{2,120}})"', src_html, re.I)
        elif tl_rule.startswith("meta:"):
            mk = tl_rule[5:]
            m = re.search(rf'<meta[^>]+(?:property|name)=["\']{re.escape(mk)}["\'][^>]+content=["\']([^"\']+)["\']', src_html, re.I)
            if not m:
                m = re.search(rf'<meta[^>]+content=["\']([^"\']+)["\'][^>]+(?:property|name)=["\']{re.escape(mk)}["\']', src_html, re.I)
        elif tl_rule.startswith("tag:"):
            tk = tl_rule[4:].strip()
            m = re.search(rf'<{re.escape(tk)}\b[^>]*>(.*?)</{re.escape(tk)}>', src_html, re.I | re.S)
        elif re.match(r'^(h[1-6]|title)$', tl_rule, re.I):
            m = re.search(rf'<{re.escape(tl_rule)}\b[^>]*>(.*?)</{re.escape(tl_rule)}>', src_html, re.I | re.S)
        elif re.match(r'^([a-z][a-z0-9]*)\.([a-zA-Z0-9_-]+)$', tl_rule):
            tname, ccls = tl_rule.split(".", 1)
            m = re.search(rf'<{re.escape(tname)}\b[^>]*?\bclass=["\'][^"\']*\b{re.escape(ccls)}\b[^"\']*["\'][^>]*>(.*?)</{re.escape(tname)}>', src_html, re.I | re.S)
        elif tl_rule.startswith(".") and " " in tl_rule:
            ccls, ctag = tl_rule[1:].split(None, 1)
            ctag = ctag.lstrip("> ").split()[0]
            m = re.search(rf'class=["\'][^"\']*\b{re.escape(ccls)}\b[^"\']*["\'][^>]*>.*?<{re.escape(ctag)}\b[^>]*>(.*?)</{re.escape(ctag)}>', src_html, re.I | re.S)
        elif tl_rule.startswith("#") and " " in tl_rule:
            cid, ctag = tl_rule[1:].split(None, 1)
            ctag = ctag.lstrip("> ").split()[0]
            m = re.search(rf'id=["\']{re.escape(cid)}["\'][^>]*>.*?<{re.escape(ctag)}\b[^>]*>(.*?)</{re.escape(ctag)}>', src_html, re.I | re.S)
        elif tl_rule.startswith("."):
            ccls = tl_rule.lstrip(".").split()[0]
            m = re.search(rf'<([a-z][a-z0-9]*)\b[^>]*?\bclass=["\'][^"\']*\b{re.escape(ccls)}\b[^"\']*["\'][^>]*>(.*?)</\1>', src_html, re.I | re.S)
            if m:
                return _clean_txt(m.group(2))
        elif tl_rule.startswith("#"):
            cid = tl_rule.lstrip("#").split()[0]
            m = re.search(rf'<([a-z][a-z0-9]*)\b[^>]*?\bid=["\']{re.escape(cid)}["\'][^>]*>(.*?)</\1>', src_html, re.I | re.S)
            if m:
                return _clean_txt(m.group(2))
        if m:
            return _clean_txt(m.group(1))
        return ""

    tl = (title_locator or "").strip()
    if tl:
        txt = _match_title(tl, html_text) or _match_title(tl, unesc_html)
        if txt and len(txt) >= 2 and not noise_re.match(txt):
            titles.append(txt)

    vl = (video_locator or "").strip()
    if vl:
        unesc = html_text.replace("\\/", "/").replace("\\u002F", "/").replace("\\u002f", "/").replace("\\u0026", "&")
        if vl.startswith("json:"):
            jk = vl[5:]
            for jm in re.finditer(rf'"{re.escape(jk)}"\s*:\s*"(https?://[^"]+)"', unesc, re.I):
                streams.append(jm.group(1))
        elif vl == "tag:video_source":
            for vm in re.finditer(r'<(?:video|source)[^>]+(?:src|data-src)=["\'](https?://[^"\']+)["\']', unesc, re.I):
                streams.append(vm.group(1))
        elif vl.startswith("path:"):
            pp = vl[5:]
            for pm in re.finditer(rf'["\'](https?://[^"\'<>\s]*{re.escape(pp)}[^"\'<>\s]+)["\']', unesc, re.I):
                streams.append(pm.group(1))
    return titles, streams


def is_excluded_by_site_preferences(site_url: str, stream_url: str, title: str = "") -> bool:
    """判断候选项是否命中当前站点的「排除偏好」(屏蔽广告流或特定标题/资源路径)。"""
    prefs = config.get_site_preferences(site_url)
    if not prefs:
        return False
    low_stream = (stream_url or "").lower()
    clean_stream = low_stream.split("?")[0]
    sig = extract_video_location_sig(stream_url)
    low_title = (title or "").strip().lower()
    for p in prefs:
        if (p.get("pref_mode") or "prefer") != "exclude":
            continue
        pv = (p.get("video_url") or "").strip().lower()
        if pv:
            pv_base = pv.split("?")[0]
            if clean_stream == pv_base or (len(pv_base) >= 12 and pv_base in low_stream):
                return True
        vloc = (p.get("video_locator") or "").strip()
        if vloc.startswith("path:") and vloc[5:].lower() in low_stream:
            return True
        if p.get("video_host") and sig["host"] == p["video_host"]:
            if not p.get("video_path_prefix") or sig["path_prefix"].startswith(p["video_path_prefix"]):
                return True
        elif p.get("video_path_prefix") and len(p["video_path_prefix"]) >= 4 and p["video_path_prefix"].lower() in low_stream:
            return True
        pt = (p.get("title") or "").strip().lower()
        if pt and len(pt) >= 2 and low_title and pt in low_title:
            return True
    return False


def score_stream_with_site_preferences(site_url: str, stream_url: str, title: str = "") -> int:
    """根据已记录的网站下载偏好为候选流打分；排除偏好命中的项直接给极低负分。"""
    if is_excluded_by_site_preferences(site_url, stream_url, title):
        return -10000
    prefs = [p for p in config.get_site_preferences(site_url) if (p.get("pref_mode") or "prefer") != "exclude"]
    if not prefs:
        return 0
    page_key = _normalize_page_key(site_url)
    sig = extract_video_location_sig(stream_url)
    best_score = 0
    for idx, p in enumerate(prefs):
        recency_bonus = max(0, 20 - idx)
        prio_bonus = min(500, max(0, int(p.get("priority") or 0)) * 5)
        sc = 0
        if page_key and p.get("page_key") == page_key:
            sc += 100
        if p.get("video_url") and stream_url and stream_url.split("?")[0] == p["video_url"].split("?")[0]:
            sc += 200
        elif sig["host"] and p.get("video_host"):
            p_host = p["video_host"]
            p_stem = re.sub(r"\d+", "", p_host.split(".")[0])
            s_stem = re.sub(r"\d+", "", sig["host"].split(".")[0])
            if sig["host"] == p_host:
                sc += 60
            elif p_stem and p_stem == s_stem:
                sc += 45
        if sig["path_prefix"] and p.get("video_path_prefix"):
            p_pre = p["video_path_prefix"].split("/")[1] if "/" in p["video_path_prefix"].lstrip("/") else p["video_path_prefix"]
            if sig["path_prefix"].startswith(p["video_path_prefix"]) or (p_pre and f"/{p_pre}/" in (stream_url or "")):
                sc += 50
        if title and p.get("title") and (title.strip() == p["title"].strip() or p["title"].strip() in title):
            sc += 40
        if sc > 0:
            best_score = max(best_score, sc + recency_bonus + prio_bonus)
    return best_score


config = Config()
get_effective_proxy = config.get_effective_proxy
get_config = lambda: config._config
load_config = config.load

DOMESTIC_BYPASS_PATTERNS = [
    "bilivideo.com", "bilivideo.cn", "bilibili.com", "hdslb.com", "b23.tv",
    "mountaintoys.cn", "szbdyd.com", "/upgcxcode/", "mcdn.bilivideo",
    "douyinvod.com", "douyin.com", "snssdk.com", "iesdouyin.com", "bytegoofy.com", "bytedance.com",
    "kwaicdn.com", "kwai.net", "kuaishou.com",
    "xhscdn.com", "xiaohongshu.com",
    "weibo.com", "weibocdn.com",
    "qq.com", "gtimg.com", "qpic.cn",
    "iqiyi.com", "qiyi.com", "iqiypic.com",
    "youku.com", "ykimg.com",
    "mgtv.com", "hunantv.com",
    "sohu.com", "acfun.cn"
]


def should_bypass_proxy(url):
    """
    智能识别国内高速 CDN 节点与流媒体直链
    由于此类平台大多强制校验客户端真实 IP (如 oi= IP 散列)，
    若通过海外代理或异地代理抓取易触发 403 Forbidden 或连接超时，
    因此一律自动切换为极速直连模式以确保 100% 下载成功率。
    """
    if not url:
        return False
    u = str(url).lower()
    return any(p in u for p in DOMESTIC_BYPASS_PATTERNS)

