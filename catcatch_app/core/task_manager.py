"""
CatCatch Downloader - Task Manager
中央任务队列管理、并发控制、调度与持久化
"""
import os
import re
import json
import time
import uuid
import shutil
import threading
from PyQt5.QtCore import QObject, pyqtSignal

from .config import (
    config, APP_DIR, TASKS_FILE, build_save_name,
    clean_filename, format_resolution, format_duration, get_temp_segments_dir
)
from .download_stream import StreamDownloadTask
from .download_file import FileDownloadTask, format_size
from .ffmpeg_engine import probe_media_info
from .logger import record_download_error, diagnose_error

TASKS_DB_FILE = TASKS_FILE


def _is_valid_completed_file(path):
    """校验文件是否真实落盘且非 HTML 错误拦截页"""
    if not path or not os.path.isfile(path):
        return False
    try:
        sz = os.path.getsize(path)
        if sz < 64:
            return False
        with open(path, "rb") as f:
            head = f.read(256).lstrip().lower()
        if head.startswith((b"<!doctype html", b"<html", b"<?xml", b'{"code":', b'{"error":')):
            return False
        return True
    except Exception:
        return False


def _find_completed_output_on_disk(task):
    """根据任务信息在磁盘上核查是否已有完整落盘文件"""
    out_p = (task.get("output_file") or "").strip()
    if _is_valid_completed_file(out_p):
        return out_p

    save_dir = (task.get("save_dir") or config.get("save_dir") or "").strip()
    if not save_dir or not os.path.isdir(save_dir):
        return ""

    cand_names = []
    sn = clean_filename(task.get("save_name") or "").strip()
    tl = clean_filename(task.get("title") or "").strip()
    if sn:
        cand_names.append(sn)
    if tl and tl not in cand_names:
        cand_names.append(tl)

    exts = [
        ".mp4", ".mkv", ".ts", ".flv", ".mov", ".webm", ".avi",
        ".mp3", ".m4a", ".aac", ".flac", ".wav", ".ogg", ".opus",
        ".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp", ".avif", ".heic", ".svg",
        ".pdf", ".zip", ".rar", ".7z", ".apk", ".txt", ".json", ".csv", ".doc", ".docx", ".xls", ".xlsx",
    ]
    for base in cand_names:
        b_no_ext = os.path.splitext(base)[0] if os.path.splitext(base)[1].lower() in exts else base
        for ext in exts:
            for candidate in (
                os.path.join(save_dir, f"{b_no_ext}{ext}"),
                os.path.join(save_dir, f"{b_no_ext}_HD{ext}"),
                os.path.join(save_dir, f"{b_no_ext}.MUX{ext}"),
            ):
                if _is_valid_completed_file(candidate):
                    return candidate
        # 若 save_name 自带扩展名（非媒体列表或恰好命中）
        direct_p = os.path.join(save_dir, base)
        if _is_valid_completed_file(direct_p):
            return direct_p
    return ""


def _cleanup_task_temp_dirs(task_id, save_dir="", save_name=""):
    """清理单任务遗留的临时分片/缓存目录"""
    removed = 0
    tmp_root = get_temp_segments_dir()
    if task_id and os.path.isdir(tmp_root):
        for prefix in (f".tmp_{task_id}", f".tmp_py_{task_id}", f"dual_{task_id}", f"tmp_{task_id}", f"file_{task_id}"):
            p = os.path.join(tmp_root, prefix)
            if os.path.exists(p):
                try:
                    shutil.rmtree(p, ignore_errors=True)
                    removed += 1
                except Exception:
                    pass
    if save_dir and os.path.isdir(save_dir) and save_name:
        safe = clean_filename(save_name).strip()
        if safe:
            b_no_ext = os.path.splitext(safe)[0]
            try:
                for fn in os.listdir(save_dir):
                    if fn.startswith(b_no_ext) and (fn.endswith(".tmp") or ".part" in fn):
                        fp = os.path.join(save_dir, fn)
                        if os.path.isfile(fp):
                            os.remove(fp)
                            removed += 1
            except Exception:
                pass
    return removed


class TaskManager(QObject):
    task_added = pyqtSignal(dict)
    task_updated = pyqtSignal(str, dict)
    task_status_changed = pyqtSignal(str, str)
    task_completed = pyqtSignal(str, str)
    task_failed = pyqtSignal(str, str)
    task_removed = pyqtSignal(str)
    global_speed_updated = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self._tasks = []
        self._active_workers = {}  # task_id -> task_instance
        self._active_enhancers = {}  # task_id -> VideoEnhanceTask
        self._lock = threading.RLock()
        self._patrol_lock = threading.Lock()
        self._save_timer = None
        self._patrol_running = False
        self.load_tasks()
        self._start_patrol_thread()

    def load_tasks(self):
        if os.path.exists(TASKS_DB_FILE):
            try:
                with open(TASKS_DB_FILE, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    for item in data:
                        # 恢复时先核查是否已实际完整落盘（解决 100% 重启或异常关闭后长期卡等待中/已暂停）
                        prog = float(item.get("progress") or 0.0)
                        st = item.get("status")
                        if st == "completed" and item.get("speed") == "画质增强中":
                            item["speed"] = "完成"
                        if st in ["downloading", "waiting", "paused"] and prog >= 98.0:
                            found_out = _find_completed_output_on_disk(item)
                            if found_out:
                                item["status"] = "completed"
                                item["progress"] = 100.0
                                item["speed"] = "完成"
                                item["eta"] = "--"
                                item["output_file"] = found_out
                                try:
                                    sz = os.path.getsize(found_out)
                                    if sz > 0:
                                        item["total_bytes"] = sz
                                        item["downloaded_bytes"] = sz
                                except Exception:
                                    pass
                                if item.get("del_after_done", config.get("del_tmp_files", True)):
                                    _cleanup_task_temp_dirs(item.get("id", ""), item.get("save_dir", ""), item.get("save_name", ""))
                                self._tasks.append(item)
                                continue

                        # 恢复时，将未完成的历史下载中状态调整为已暂停
                        if st in ["downloading", "waiting"]:
                            item["status"] = "paused"
                            item["speed"] = ""
                            item["eta"] = ""
                        self._tasks.append(item)
            except Exception as e:
                print(f"[TaskManager] 加载历史任务失败: {e}")

    def _start_patrol_thread(self):
        """后台定时巡检线程：自动修复卡在 100%/等待中 的队列卡死、清理僵尸线程、清理已完成分片缓存并唤醒等待任务"""
        def _loop():
            time.sleep(2.5)
            while True:
                try:
                    self.run_patrol(force_cleanup=True)
                except Exception as e:
                    print(f"[TaskManager Patrol] 巡检异常: {e}")
                time.sleep(5.0)

        t = threading.Thread(target=_loop, daemon=True)
        t.start()

    def run_patrol(self, force_cleanup=True):
        """
        队列巡检与状态自愈系统：
        1. 回收已意外退出（非正常收尾）的僵尸 worker，释放并发槽位；
        2. 核查进度 >= 98% 或本地已有完整文件却卡在 waiting/downloading 的任务并自动转正为 completed；
        3. 自动清理已完成任务的临时分片目录及超龄孤儿缓存；
        4. 若存在空闲槽位，仅自动拉起处于 waiting 状态的任务（绝不对已完成/出错/进行中任务二次重下）。
        """
        if not self._patrol_lock.acquire(blocking=False):
            return {"fixed": 0, "cleaned": 0, "kicked": 0}
        self._patrol_running = True
        fixed_count = 0
        cleaned_count = 0
        kicked_count = 0
        status_events = []
        try:
            changed = False
            now_ts = time.time()
            dead_workers = []
            with self._lock:
                for tid, w in list(self._active_workers.items()):
                    if getattr(w, "_finishing", False):
                        continue
                    started_at = float(getattr(w, "_started_at", now_ts) or now_ts)
                    if now_ts - started_at < 6.0:
                        continue
                    th = getattr(w, "_thread", None)
                    if th is None or (hasattr(th, "is_alive") and not th.is_alive()):
                        self._active_workers.pop(tid, None)
                        dead_workers.append((tid, self.get_task(tid)))

            for tid, t_obj in dead_workers:
                if t_obj and t_obj.get("status") in ("downloading", "waiting"):
                    found_out = _find_completed_output_on_disk(t_obj)
                    if found_out:
                        self._promote_task_completed(t_obj, found_out)
                        fixed_count += 1
                        changed = True
                    else:
                        with self._lock:
                            if tid not in self._active_workers and t_obj.get("status") == "downloading":
                                t_obj["status"] = "error"
                                t_obj["speed"] = "异常中断"
                                t_obj["eta"] = "--"
                                if not t_obj.get("error_msg"):
                                    t_obj["error_msg"] = "后台下载线程意外退出，请手动重试"
                                status_events.append((tid, "error"))
                                changed = True

            # 巡检所有未活跃却处于 waiting / downloading 状态的任务（原子防竞态复核）
            with self._lock:
                snapshot = [
                    (t["id"], t, t.get("status"))
                    for t in self._tasks
                ]

            allow_cleanup = bool(force_cleanup and config.get("del_tmp_files", True))
            for tid, task, st in snapshot:
                if st == "completed":
                    if allow_cleanup and task.get("del_after_done", True):
                        cleaned_count += _cleanup_task_temp_dirs(tid, task.get("save_dir", ""), task.get("save_name", ""))
                    continue

                with self._lock:
                    if tid in self._active_workers:
                        continue
                    st = task.get("status")
                    prog = float(task.get("progress") or 0.0)
                    tot_b = int(task.get("total_bytes") or 0)
                    dl_b = int(task.get("downloaded_bytes") or 0)
                    out_p_cur = (task.get("output_file") or "").strip()

                looks_finished = (
                    prog >= 98.0
                    or (tot_b > 8192 and dl_b >= tot_b * 0.99)
                    or bool(out_p_cur)
                )
                if st in ("waiting", "downloading") and looks_finished:
                    found_out = _find_completed_output_on_disk(task)
                    if found_out:
                        promoted = False
                        with self._lock:
                            if tid not in self._active_workers and task.get("status") in ("waiting", "downloading"):
                                promoted = True
                        if promoted:
                            self._promote_task_completed(task, found_out)
                            fixed_count += 1
                            if allow_cleanup and task.get("del_after_done", True):
                                cleaned_count += _cleanup_task_temp_dirs(tid, task.get("save_dir", ""), task.get("save_name", ""))
                            changed = True
                        continue

                # 孤立的 downloading 状态仅归位为 paused（避免静默把已失败/瞬态任务重回 waiting 二次下载）
                if st == "downloading":
                    with self._lock:
                        if tid not in self._active_workers and task.get("status") == "downloading":
                            task["status"] = "paused"
                            task["speed"] = "已中断"
                            task["eta"] = ""
                            status_events.append((tid, "paused"))
                            kicked_count += 1
                            changed = True

            # 清理已完成或已不存在任务的孤儿临时分片目录 (仅在用户开启自动清理时执行)
            if allow_cleanup:
                tmp_root = get_temp_segments_dir()
                if os.path.isdir(tmp_root):
                    now_ts = time.time()
                    try:
                        for entry in os.listdir(tmp_root):
                            epath = os.path.join(tmp_root, entry)
                            if not os.path.isdir(epath):
                                continue
                            tid_match = None
                            for pfx in (".tmp_py_", ".tmp_", "dual_", "tmp_"):
                                if entry.startswith(pfx):
                                    tid_match = entry[len(pfx):]
                                    break
                            if tid_match:
                                owner = self.get_task(tid_match)
                                if (owner is None and now_ts - os.path.getmtime(epath) > 45) or (
                                    owner and owner.get("status") == "completed" and owner.get("del_after_done", True)
                                ):
                                    shutil.rmtree(epath, ignore_errors=True)
                                    cleaned_count += 1
                    except Exception:
                        pass

            for ev_tid, ev_st in status_events:
                self.task_status_changed.emit(ev_tid, ev_st)

            if changed:
                self.save_tasks()
            self._schedule_next()
        finally:
            self._patrol_running = False
            self._patrol_lock.release()
        return {"fixed": fixed_count, "cleaned": cleaned_count, "kicked": kicked_count}

    def _promote_task_completed(self, task, output_path):
        """将已完整落盘的卡死任务安全转正为 completed 并补齐属性"""
        tid = task["id"]
        file_sz = 0
        media_info = {}
        if output_path and os.path.exists(output_path):
            try:
                file_sz = os.path.getsize(output_path)
                if not task.get("resolution") or not task.get("duration"):
                    media_info = probe_media_info(output_path)
            except Exception:
                pass
        with self._lock:
            task["status"] = "completed"
            task["progress"] = 100.0
            task["speed"] = "完成"
            task["eta"] = "--"
            task["output_file"] = output_path
            task["error_msg"] = ""
            task["error_reason"] = ""
            task["error_hint"] = ""
            if file_sz > 0:
                task["total_bytes"] = file_sz
                task["downloaded_bytes"] = file_sz
            if not task.get("resolution") and media_info.get("resolution", "未知") != "未知":
                task["resolution"] = format_resolution(media_info.get("resolution"))
            if not task.get("duration") and media_info.get("duration_str", "未知") != "未知":
                task["duration"] = media_info.get("duration_str")
        if task.get("del_after_done", config.get("del_tmp_files", True)):
            _cleanup_task_temp_dirs(tid, task.get("save_dir", ""), task.get("save_name", ""))
        self.task_status_changed.emit(tid, "completed")
        self.task_updated.emit(tid, task)

    def save_tasks(self, immediate=False):
        """保存任务列表，默认防抖延迟写入，避免连续操作阻塞界面主线程"""
        if immediate:
            self._do_save_tasks()
            return
        if self._save_timer and self._save_timer.is_alive():
            return
        self._save_timer = threading.Timer(0.3, self._do_save_tasks)
        self._save_timer.daemon = True
        self._save_timer.start()

    def _do_save_tasks(self):
        try:
            with self._lock:
                saved_list = []
                for t in self._tasks[:200]:
                    copy_t = dict(t)
                    if copy_t.get("status") == "error":
                        if "logs" in copy_t and isinstance(copy_t["logs"], list):
                            copy_t["logs"] = copy_t["logs"][-60:]
                    else:
                        copy_t.pop("logs", None)
                    saved_list.append(copy_t)

            with open(TASKS_DB_FILE, "w", encoding="utf-8") as f:
                json.dump(saved_list, f, indent=2, ensure_ascii=False)
        except Exception as e:
            print(f"[TaskManager] 保存历史任务失败: {e}")

    def add_task(self, task_info, auto_start=True):
        """
        添加新任务
        task_info: {
            url, title, media_type ('m3u8'|'mp4'|'audio'|'file'),
            save_dir, save_name, headers, format, proxy, thread_count
        }
        """
        task_id = str(uuid.uuid4())[:8]
        now = time.strftime("%Y-%m-%d %H:%M:%S")

        media_type = task_info.get("media_type") or self._detect_media_type(task_info.get("url", ""))

        url = task_info.get("url", "").strip()
        audio_url = (task_info.get("audio_url") or task_info.get("audioUrl") or "").strip()
        is_blob = url.startswith("blob:")

        seg_start = task_info.get("segment_start")
        seg_end = task_info.get("segment_end")

        # 防重复入队：若相同链接（含音轨与分片区间）正在等待或下载中，直接复用已有任务，避免连击或超时重试下载两份
        if url and not is_blob:
            with self._lock:
                for existing in self._tasks:
                    if (
                        existing.get("url") == url
                        and (existing.get("audio_url") or "") == audio_url
                        and existing.get("segment_start") == seg_start
                        and existing.get("segment_end") == seg_end
                        and existing.get("status") in ("waiting", "downloading")
                    ):
                        return existing["id"]

        raw_title = task_info.get("title") or f"video_{task_id}"
        res_raw = task_info.get("resolution", "")
        dur_raw = task_info.get("duration", 0)
        res_formatted = format_resolution(res_raw)
        dur_formatted = format_duration(dur_raw)

        save_name = task_info.get("save_name")
        if not save_name:
            save_name = build_save_name(raw_title, res_formatted, dur_formatted)
        save_name = clean_filename(save_name)
        if len(save_name) > 100:
            save_name = save_name[:100].strip()
        if not save_name:
            save_name = "video"

        audio_url = (task_info.get("audio_url") or task_info.get("audioUrl") or "").strip()
        if audio_url and media_type not in ["m3u8", "bili_dash", "dual_dash"]:
            media_type = "dual_dash"

        site_ref = task_info.get("pageUrl") or task_info.get("referer") or url
        site_cfg = config.get_site_config(site_ref) if site_ref else {}
        eff_target_fmt = (task_info.get("target_format") or site_cfg.get("target_format") or "").strip().lower()
        eff_proxy = (task_info.get("proxy") or site_cfg.get("proxy") or "").strip()
        eff_tok = task_info.get("token_refresh_enabled")
        if eff_tok is None and "token_refresh" in site_cfg and site_cfg.get("token_refresh") is not None:
            eff_tok = bool(site_cfg.get("token_refresh"))
        eff_auto_ads = task_info.get("auto_filter_ads")
        if eff_auto_ads is None and "auto_filter_ads" in site_cfg and site_cfg.get("auto_filter_ads") is not None:
            eff_auto_ads = bool(site_cfg.get("auto_filter_ads"))
        elif eff_auto_ads is not None:
            eff_auto_ads = bool(eff_auto_ads)

        blob_err = "blob: 为浏览器临时内存对象，非网络地址。请播放视频后在插件列表中选择实际嗅探到的 m3u8 地址！"
        task = {
            "id": task_id,
            "url": url,
            "audio_url": audio_url,
            "cover_url": (task_info.get("cover_url") or task_info.get("coverUrl") or task_info.get("cover") or "").strip(),
            "live_photo_profile": (task_info.get("live_photo_profile") or task_info.get("livePhotoProfile") or "").strip().lower(),
            "title": raw_title,
            "base_title": (task_info.get("base_title") or "").strip(),
            "resolution": res_formatted,
            "duration": dur_formatted,
            "media_type": media_type,
            "save_dir": task_info.get("save_dir") or config.get("save_dir"),
            "save_name": save_name,
            "headers": task_info.get("headers", {}),
            "format": task_info.get("format", "mp4"),
            "target_format": eff_target_fmt,
            "proxy": eff_proxy,
            "thread_count": task_info.get("thread_count", config.get("max_threads_per_task", 16)),
            "baseUrl": task_info.get("baseUrl") or task_info.get("base_url") or "",
            "pageUrl": task_info.get("pageUrl") or task_info.get("referer") or "",
            "referer": task_info.get("referer") or task_info.get("pageUrl") or "",
            "browser_name": task_info.get("browser_name") or "",
            "user_agent": task_info.get("user_agent") or "",
            "verification_required": task_info.get("verification_required", False),
            "verification_url": task_info.get("verification_url", ""),
            "segment_start": seg_start,
            "segment_end": seg_end,
            "excluded_segments": sorted({int(x) for x in (task_info.get("excluded_segments") or []) if int(x) > 0}),
            "keep_all_segments": bool(task_info.get("keep_all_segments", False)),
            "auto_filter_ads": eff_auto_ads,
            "token_refresh_enabled": eff_tok,
            "force_internal_engine": bool(task_info.get("force_internal_engine", False)),
            "transcode_mp4": bool(task_info.get("transcode_mp4", False)),
            "segments_only": bool(task_info.get("segments_only", False)),
            "auto_merge": bool(task_info.get("auto_merge", True)),
            "merge_scope": (task_info.get("merge_scope") or "with_existing").strip(),
            "target_folder": (task_info.get("target_folder") or "").strip(),
            # 抖音适配：视频 ID 与候选直链（嗅探到会话签名链时，下载阶段据此自动改用普通直链）
            "aweme_id": str(task_info.get("aweme_id") or task_info.get("awemeId") or "").strip(),
            "video_url_list": [str(u).strip() for u in (task_info.get("video_url_list") or []) if isinstance(u, str) and u.strip()][:12],
            "audio_url_list": [str(u).strip() for u in (task_info.get("audio_url_list") or []) if isinstance(u, str) and u.strip()][:12],
            "status": "error" if is_blob else ("waiting" if auto_start else "paused"),
            "progress": 0.0,
            "speed": "失败" if is_blob else "",
            "eta": "--" if is_blob else "",
            "downloaded_bytes": 0,
            "total_bytes": 0,
            "output_file": "",
            "error_msg": blob_err if is_blob else "",
            "error_reason": "无效地址 (blob: 临时内存流)" if is_blob else "",
            "error_hint": "blob: 是浏览器前端在内存中生成的临时流对象，并非实际网络资源地址。请在播放视频后选择嗅探到的 .m3u8 清单或 .mp4 直链下载。" if is_blob else "",
            "created_at": now,
            "logs": [f"[{now}] 任务初始化", f"[{now}] 检测到 blob: 内存流地址，已标记错误"] if is_blob else []
        }
        if "del_after_done" in task_info and task_info["del_after_done"] is not None:
            task["del_after_done"] = bool(task_info["del_after_done"])

        if is_blob:
            diag_title, diag_hint, log_p = record_download_error(task, blob_err, task["logs"])
            task["log_file"] = log_p

        with self._lock:
            self._tasks.insert(0, task)

        self.save_tasks()
        self.task_added.emit(task)

        if auto_start and not is_blob:
            self._schedule_next()

        return task_id

    def _detect_media_type(self, url):
        url_lower = url.lower().split("?")[0]
        if ".m3u8" in url_lower or ".mpd" in url_lower:
            return "m3u8"
        elif any(url_lower.endswith(ext) for ext in [".mp4", ".flv", ".webm", ".mkv", ".ts", ".avi", ".mov"]):
            return "video"
        elif any(url_lower.endswith(ext) for ext in [".mp3", ".m4a", ".aac", ".wav", ".ogg", ".flac"]):
            return "audio"
        return "file"

    def get_task(self, task_id):
        with self._lock:
            for t in self._tasks:
                if t["id"] == task_id:
                    return t
        return None

    def get_all_tasks(self):
        with self._lock:
            return list(self._tasks)

    def start_task(self, task_id):
        with self._lock:
            task = self.get_task(task_id)
            if not task:
                return
            if task.get("status") in ["downloading", "waiting"] or task_id in self._active_workers:
                return
            task["status"] = "waiting"
            task["error_msg"] = ""
            task["speed"] = ""
            task["eta"] = ""
        self.task_status_changed.emit(task_id, "waiting")
        self._schedule_next()

    def update_task_proxy(self, task_id, new_proxy, restart_if_active=False):
        """为指定任务动态切换代理配置，支持自动重新下载"""
        with self._lock:
            task = self.get_task(task_id)
            if not task:
                return False
            task["proxy"] = new_proxy.strip()
            st = task.get("status")
        self.save_tasks()
        self.task_updated.emit(task_id, task)

        if restart_if_active or st in ["error", "paused", "waiting"]:
            if st == "downloading":
                self.pause_task(task_id)
            self.start_task(task_id)
        return True

    def break_task_throttle(self, task_id):
        """主动打破限速：刷新凭证与Token，并重置传输链路以打破 CDN 限速（非阻塞，避免卡住 UI/HTTP 线程）"""
        with self._lock:
            task = self.get_task(task_id)
            if not task:
                return False
            worker = self._active_workers.get(task_id)
            st = task.get("status")

        if worker and hasattr(worker, "trigger_throttle_break"):
            worker.trigger_throttle_break()
            return True
        if st == "completed":
            return False

        def _bg_refresh_and_start():
            try:
                from .download_stream import refresh_task_credentials, is_token_refresh_enabled
                if is_token_refresh_enabled(task):
                    refresh_task_credentials(task, proxy=task.get("proxy"))
            except Exception:
                pass
            self.save_tasks()
            self.start_task(task_id)

        threading.Thread(target=_bg_refresh_and_start, daemon=True).start()
        return True

    def cancel_enhancer(self, task_id, join_timeout=3.0):
        """取消并等待指定任务正在执行的后台画质增强线程退出"""
        with self._lock:
            enh = self._active_enhancers.pop(task_id, None)
        if enh is not None:
            try:
                enh.cancel()
            except Exception:
                pass
            if enh.is_alive() and enh is not threading.current_thread():
                try:
                    enh.join(timeout=join_timeout)
                except Exception:
                    pass

    def rename_task(self, task_id, new_title):
        """重命名任务并同步修改已落盘文件名称"""
        clean_title = (new_title or "").strip()
        if not clean_title:
            return False
        self.cancel_enhancer(task_id)
        safe_base = clean_filename(clean_title)
        with self._lock:
            task = self.get_task(task_id)
            if not task:
                return False
            task["title"] = clean_title
            task["save_name"] = safe_base
            out_p = (task.get("output_file") or "").strip()
            if out_p and os.path.isfile(out_p):
                ext = os.path.splitext(out_p)[1] or ".mp4"
                new_path = os.path.join(os.path.dirname(out_p), f"{safe_base}{ext}")
                if os.path.abspath(new_path) != os.path.abspath(out_p) and not os.path.exists(new_path):
                    import gc
                    gc.collect()
                    for _ in range(4):
                        try:
                            os.rename(out_p, new_path)
                            task["output_file"] = new_path
                            break
                        except Exception:
                            time.sleep(0.15)
        self.save_tasks()
        self.task_updated.emit(task_id, task)
        return True

    def complete_task_missing_segments(self, task_id):
        """补齐任务缺失/未下载分片并按既有分片一并合成为目标格式"""
        with self._lock:
            task = self.get_task(task_id)
            if not task:
                return False
            need_pause = (task.get("status") == "downloading")
        if need_pause:
            self.pause_task(task_id)
        with self._lock:
            task = self.get_task(task_id)
            if not task:
                return False
            task["force_internal_engine"] = True
            task["segments_only"] = False
            task["auto_merge"] = True
            task["merge_scope"] = "with_existing"
            task["error_msg"] = ""
            task["status"] = "waiting"
            task["speed"] = "补齐分片中..."
        self.save_tasks()
        self.task_status_changed.emit(task_id, "waiting")
        self._schedule_next()
        return True

    def pause_task(self, task_id):
        worker = None
        emit_paused = False
        with self._lock:
            task = self.get_task(task_id)
            if not task:
                return
            worker = self._active_workers.pop(task_id, None)
            if task.get("status") in ("downloading", "waiting") or worker is not None:
                task["status"] = "paused"
                task["speed"] = ""
                task["eta"] = ""
                emit_paused = True

        if worker:
            try:
                if hasattr(worker, "pause"):
                    worker.pause()
                else:
                    worker.cancel()
            except Exception:
                pass

        if emit_paused:
            self.task_status_changed.emit(task_id, "paused")
        self.save_tasks()
        self._schedule_next()

    def stop_all(self):
        """安全停止全部活跃下载子进程与画质增强线程（退出应用时同步终止，避免残留孤儿进程）"""
        with self._lock:
            workers = list(self._active_workers.values())
            self._active_workers.clear()
            enh_ids = list(self._active_enhancers.keys())
        for w in workers:
            try:
                w.cancel(sync=True)
            except TypeError:
                try:
                    w.cancel()
                except Exception:
                    pass
            except Exception:
                pass
        for eid in enh_ids:
            try:
                self.cancel_enhancer(eid, join_timeout=1.5)
            except Exception:
                pass
        self.save_tasks(immediate=True)

    def update_task(self, task_id, updates):
        task = self.get_task(task_id)
        if not task or not isinstance(updates, dict):
            return False
        with self._lock:
            task.update(updates)
        self.save_tasks()
        self.task_updated.emit(task_id, task)
        return True

    def batch_update_tasks(self, task_ids, updates, restart_active=False):
        """批量更新选定任务的线程数/代理/目录等参数，可选自动重启队列中的受影响任务"""
        if not task_ids or not isinstance(updates, dict):
            return 0
        count = 0
        to_restart = []
        to_emit = []
        with self._lock:
            for tid in task_ids:
                task = self.get_task(tid)
                if not task:
                    continue
                for k, v in updates.items():
                    if v is not None:
                        task[k] = v
                count += 1
                to_emit.append((tid, dict(task)))
                if restart_active and task.get("status") in ("downloading", "waiting", "error", "paused"):
                    to_restart.append(tid)
        for tid, snap in to_emit:
            self.task_updated.emit(tid, snap)
        self.save_tasks()
        if restart_active:
            for tid in to_restart:
                t_obj = self.get_task(tid)
                if t_obj and t_obj.get("status") == "downloading":
                    self.pause_task(tid)
                self.start_task(tid)
        return count

    def remove_task(self, task_id, delete_file=False):
        with self._lock:
            active_w = self._active_workers.get(task_id)
        self.cancel_enhancer(task_id)
        self.pause_task(task_id)
        if active_w is not None:
            w_thread = getattr(active_w, "_thread", None)
            if w_thread is not None and w_thread.is_alive() and w_thread is not threading.current_thread():
                try:
                    w_thread.join(timeout=2.5)
                except Exception:
                    pass
        target_file = ""
        save_dir = ""
        save_name = ""
        with self._lock:
            for i, t in enumerate(self._tasks):
                if t["id"] == task_id:
                    target_file = t.get("output_file") or _find_completed_output_on_disk(t)
                    save_dir = t.get("save_dir", "")
                    save_name = t.get("save_name", "")
                    self._tasks.pop(i)
                    break

        _cleanup_task_temp_dirs(task_id, save_dir, save_name)
        if delete_file and target_file and os.path.exists(target_file):
            for _ in range(6):
                try:
                    if os.path.exists(target_file):
                        os.remove(target_file)
                    break
                except Exception:
                    time.sleep(0.15)

        self.save_tasks()
        self.task_removed.emit(task_id)
        self._schedule_next()

    def _schedule_next(self):
        max_concurrent = int(config.get("max_concurrent_tasks", 3))
        to_start = []  # [(task_id, worker), ...]
        to_promote = []  # [(task, found_out), ...]

        with self._lock:
            active_count = len(self._active_workers)
            if active_count < max_concurrent:
                for t in self._tasks:
                    tid = t["id"]
                    if t["status"] == "waiting" and tid not in self._active_workers:
                        prog = float(t.get("progress") or 0.0)
                        if prog >= 98.0 or (t.get("output_file") and os.path.exists(t.get("output_file", ""))):
                            found_out = _find_completed_output_on_disk(t)
                            if found_out:
                                t["status"] = "completed"
                                to_promote.append((t, found_out))
                                continue

                        # 关键：在锁内原子占用并发槽位与下载状态，防止巡检或并发调度重复拉起同一任务
                        old_w = self._active_workers.pop(tid, None)
                        if old_w:
                            try:
                                old_w.cancel()
                            except Exception:
                                pass
                        t["status"] = "downloading"
                        worker = self._create_worker(t)
                        worker._started_at = time.time()
                        worker._finishing = False
                        self._active_workers[tid] = worker
                        to_start.append((tid, worker))
                        active_count += 1
                        if active_count >= max_concurrent:
                            break

        for t, found_out in to_promote:
            self._promote_task_completed(t, found_out)
        if to_promote:
            self.save_tasks()

        for tid, worker in to_start:
            self.task_status_changed.emit(tid, "downloading")
            worker.start()

    def _create_worker(self, task):
        task_id = task["id"]
        worker_holder = [None]
        last_emit_ts = [0.0]

        def on_prog(percent, speed_str, eta_str, cur_dl=0, tot_dl=0, cur_parts=0, tot_parts=0):
            snapshot = None
            now_m = time.monotonic()
            with self._lock:
                cur_w = worker_holder[0]
                if cur_w is None or self._active_workers.get(task_id) is not cur_w:
                    return
                if task.get("status") in ("completed", "paused", "error"):
                    return
                task["progress"] = round(percent, 1)
                task["speed"] = speed_str
                task["eta"] = eta_str
                task["downloaded_bytes"] = cur_dl
                task["total_bytes"] = tot_dl
                task["cur_parts"] = cur_parts
                task["tot_parts"] = tot_parts
                # 节流 UI 信号至最多 ~6Hz/任务（100% 或 0% 立即刷新），避免高频跨线程信号淹没 Qt 主线程导致“未响应”
                if percent >= 100.0 or percent <= 0.0 or (now_m - last_emit_ts[0]) >= 0.16:
                    last_emit_ts[0] = now_m
                    snapshot = dict(task)
            if snapshot is not None:
                self.task_updated.emit(task_id, snapshot)

        def on_log(line):
            with self._lock:
                cur_w = worker_holder[0]
                if cur_w is not None and self._active_workers.get(task_id) is not cur_w:
                    return
                if "logs" not in task:
                    task["logs"] = []
                task["logs"].append(line)
                if len(task["logs"]) > 200:
                    task["logs"].pop(0)

        def on_fin(success, message, output_path):
            cur_w = worker_holder[0]
            with self._lock:
                if cur_w is None or self._active_workers.get(task_id) is not cur_w:
                    # 已被新 worker 替换或被手动暂停/删除，忽略过期回调，绝不污染新任务状态
                    return
                cur_w._finishing = True

            need_schedule = True
            final_status = task.get("status", "paused")
            try:
                if success:
                    is_seg_only_dir = bool(output_path and os.path.isdir(output_path))
                    if is_seg_only_dir:
                        with self._lock:
                            if self._active_workers.get(task_id) is not cur_w:
                                need_schedule = False
                                return
                            task["status"] = "completed"
                            task["progress"] = 100.0
                            task["speed"] = "分片已就绪"
                            task["eta"] = "--"
                            task["output_file"] = output_path
                            task["error_msg"] = ""
                            task["error_reason"] = ""
                            task["error_hint"] = ""
                            self._active_workers.pop(task_id, None)
                            final_status = "completed"
                        self.task_completed.emit(task_id, output_path)
                        return

                    if not output_path or not os.path.exists(output_path) or os.path.getsize(output_path) <= 0:
                        found_fallback = _find_completed_output_on_disk(task)
                        if found_fallback and os.path.exists(found_fallback) and os.path.getsize(found_fallback) > 0:
                            output_path = found_fallback
                        else:
                            success = False
                            message = message if (message and message != "下载并合并成功") else "下载结束但未生成有效视频文件（可能因站点限流 429、分片缺失或合并失败）"

                if success:
                    file_sz = 0
                    media_info = {}
                    if output_path and os.path.exists(output_path):
                        try:
                            file_sz = os.path.getsize(output_path)
                            media_info = probe_media_info(output_path)
                        except Exception as e:
                            print(f"[TaskManager] 探测媒体属性异常: {e}")

                    with self._lock:
                        if self._active_workers.get(task_id) is not cur_w:
                            need_schedule = False
                            return
                        task["status"] = "completed"
                        task["progress"] = 100.0
                        task["speed"] = "完成"
                        task["eta"] = "--"
                        task["output_file"] = output_path
                        task["error_msg"] = ""
                        task["error_reason"] = ""
                        task["error_hint"] = ""
                        if file_sz > 0:
                            task["total_bytes"] = file_sz
                            task["downloaded_bytes"] = file_sz
                        if not task.get("resolution") and media_info.get("resolution", "未知") != "未知":
                            task["resolution"] = format_resolution(media_info.get("resolution"))
                        if not task.get("duration") and media_info.get("duration_str", "未知") != "未知":
                            task["duration"] = media_info.get("duration_str")
                        self._active_workers.pop(task_id, None)
                        final_status = "completed"

                    if task.get("del_after_done", config.get("del_tmp_files", True)):
                        _cleanup_task_temp_dirs(task_id, task.get("save_dir", ""), task.get("save_name", ""))

                    # 可选后处理：弹幕爬取与合并 (save_only / burn / soft)
                    dm_mode = str(task.get("danmaku_merge_mode") or "").strip().lower()
                    if dm_mode in ("save_only", "burn", "soft") and output_path and os.path.exists(output_path):
                        try:
                            from .danmaku_engine import (
                                crawl_danmaku_auto, save_danmaku_xml, convert_danmaku_to_ass,
                                merge_danmaku_with_video, _probe_video_resolution, _resolve_ffmpeg
                            )
                            dm_src = str(task.get("danmaku_source") or task.get("pageUrl") or task.get("referer") or task.get("url") or "").strip()
                            dm_cid = int(task.get("danmaku_cid") or 0)
                            base_no_ext, ext = os.path.splitext(output_path)
                            items, _meta = crawl_danmaku_auto(dm_src, cid=dm_cid, headers=task.get("headers") or {})
                            if items:
                                xml_out = f"{base_no_ext}.xml"
                                ass_out = f"{base_no_ext}.ass"
                                save_danmaku_xml(items, xml_out)
                                try:
                                    w, h = _probe_video_resolution(output_path, _resolve_ffmpeg(config.get("ffmpeg_path") or None))
                                except Exception:
                                    w, h = 1920, 1080
                                convert_danmaku_to_ass(items, ass_out, width=w, height=h)
                                with self._lock:
                                    task["danmaku_file"] = ass_out
                                if dm_mode in ("burn", "soft") and ext.lower() in (".mp4", ".mkv", ".mov", ".flv", ".ts"):
                                    dm_out = f"{base_no_ext}_danmaku.mkv" if dm_mode == "soft" else f"{base_no_ext}_danmaku.mp4"
                                    with self._lock:
                                        task["speed"] = "弹幕合并中"
                                    self.task_updated.emit(task_id, dict(task))
                                    merged = merge_danmaku_with_video(
                                        output_path, ass_out, dm_out, mode=dm_mode,
                                        ffmpeg_path=config.get("ffmpeg_path") or None,
                                    )
                                    if merged and os.path.exists(merged) and os.path.getsize(merged) > 4096:
                                        with self._lock:
                                            task["output_file"] = merged
                                            task["total_bytes"] = os.path.getsize(merged)
                                            task["downloaded_bytes"] = os.path.getsize(merged)
                                            task["speed"] = "完成"
                                        output_path = merged
                                        self.save_tasks()
                        except Exception as dm_ex:
                            print(f"[TaskManager] 弹幕爬取/合并跳过: {dm_ex}")

                    # 可选后处理：若用户手动开启了"下载完成后自动高清画质增强" (默认关闭)
                    if (
                        config.get("auto_enhance_video", False)
                        and output_path
                        and os.path.exists(output_path)
                        and os.path.splitext(output_path)[1].lower() in (".mp4", ".mkv", ".mov", ".flv")
                    ):
                        try:
                            from .video_enhancer import enhance_video_fast, enhance_video_ai, find_realesrgan_path
                            base_no_ext, ext = os.path.splitext(output_path)
                            hd_out = f"{base_no_ext}_HD.mp4"
                            mode = config.get("enhance_mode", "fast")
                            scale = int(config.get("enhance_scale", 2) or 2)
                            with self._lock:
                                task["speed"] = "画质增强中"
                            self.task_updated.emit(task_id, dict(task))

                            def _on_enh_done(enh_ok, _enh_msg):
                                try:
                                    with self._lock:
                                        self._active_enhancers.pop(task_id, None)
                                        task_alive = self.get_task(task_id) is not None
                                    if not task_alive:
                                        if os.path.exists(hd_out):
                                            try:
                                                os.remove(hd_out)
                                            except Exception:
                                                pass
                                        return
                                    if enh_ok and os.path.exists(hd_out) and os.path.getsize(hd_out) > 4096:
                                        mi = {}
                                        orig_mi = {}
                                        try:
                                            sz_hd = os.path.getsize(hd_out)
                                            mi = probe_media_info(hd_out)
                                            orig_mi = probe_media_info(output_path) if os.path.exists(output_path) else {}
                                        except Exception:
                                            sz_hd = 0
                                        hd_dur = float(mi.get("duration") or 0)
                                        orig_dur = float(orig_mi.get("duration") or 0)
                                        if orig_dur > 10.0 and (hd_dur <= 0 or hd_dur < orig_dur * 0.9):
                                            try:
                                                os.remove(hd_out)
                                            except Exception:
                                                pass
                                        else:
                                            with self._lock:
                                                task["output_file"] = hd_out
                                                if sz_hd > 0:
                                                    task["total_bytes"] = sz_hd
                                                    task["downloaded_bytes"] = sz_hd
                                                if mi.get("resolution") and mi.get("resolution") != "未知":
                                                    task["resolution"] = format_resolution(mi.get("resolution"))
                                            # 增强成功后清理未增强原文件，避免 Downloads 目录同时保留两份视频
                                            try:
                                                if output_path and os.path.exists(output_path) and os.path.abspath(hd_out) != os.path.abspath(output_path):
                                                    os.remove(output_path)
                                            except Exception:
                                                pass
                                except Exception as ex_done:
                                    print(f"[TaskManager] 画质增强收尾异常: {ex_done}")
                                finally:
                                    with self._lock:
                                        self._active_enhancers.pop(task_id, None)
                                        if self.get_task(task_id) is not None:
                                            task["speed"] = "完成"
                                    self.save_tasks()
                                    if self.get_task(task_id) is not None:
                                        self.task_completed.emit(task_id, task.get("output_file", output_path))

                            with self._lock:
                                if mode == "ai" and find_realesrgan_path():
                                    enh_task = enhance_video_ai(output_path, hd_out, scale=scale, on_finished=_on_enh_done)
                                else:
                                    enh_task = enhance_video_fast(output_path, hd_out, scale=scale, on_finished=_on_enh_done)
                                self._active_enhancers[task_id] = enh_task
                            return
                        except Exception as enh_ex:
                            print(f"[TaskManager] 自动画质增强跳过: {enh_ex}")

                    self.task_completed.emit(task_id, output_path)
                else:
                    found_disk = _find_completed_output_on_disk(task)
                    if found_disk and float(task.get("progress") or 0.0) >= 98.0:
                        with self._lock:
                            if self._active_workers.get(task_id) is not cur_w:
                                need_schedule = False
                                return
                            self._active_workers.pop(task_id, None)
                        self._promote_task_completed(task, found_disk)
                        final_status = "completed"
                        self.task_completed.emit(task_id, found_disk)
                    elif "手动取消" in message or task.get("status") == "paused":
                        with self._lock:
                            if self._active_workers.get(task_id) is not cur_w:
                                need_schedule = False
                                return
                            task["status"] = "paused"
                            task["speed"] = "已暂停"
                            task["eta"] = "--"
                            task["error_msg"] = message
                            self._active_workers.pop(task_id, None)
                            final_status = "paused"
                    else:
                        diag_title, diag_hint, log_p = record_download_error(task, message, task.get("logs", []))
                        with self._lock:
                            if self._active_workers.get(task_id) is not cur_w:
                                need_schedule = False
                                return
                            task["status"] = "error"
                            task["speed"] = "失败"
                            task["eta"] = "--"
                            task["error_msg"] = message
                            task["error_reason"] = diag_title
                            task["error_hint"] = diag_hint
                            task["log_file"] = log_p
                            self._active_workers.pop(task_id, None)
                            final_status = "error"
                        self.task_failed.emit(task_id, message)
            except Exception as fin_ex:
                print(f"[TaskManager] on_fin 回调异常 ({task_id}): {fin_ex}")
            finally:
                with self._lock:
                    if cur_w is not None and self._active_workers.get(task_id) is cur_w:
                        self._active_workers.pop(task_id, None)
                        if task.get("status") == "downloading":
                            task["status"] = "error"
                        final_status = task.get("status", "paused")
                if need_schedule:
                    self.task_status_changed.emit(task_id, final_status)
                    self.save_tasks()
                    self._schedule_next()

        audio_target = (task.get("audio_url") or task.get("audioUrl") or "").strip()
        if audio_target or task.get("media_type") in ("bili_dash", "dual_dash"):
            worker = FileDownloadTask(task, on_progress=on_prog, on_log=on_log, on_finished=on_fin)
        elif task.get("media_type") == "m3u8":
            worker = StreamDownloadTask(task, on_progress=on_prog, on_log=on_log, on_finished=on_fin)
        else:
            worker = FileDownloadTask(task, on_progress=on_prog, on_log=on_log, on_finished=on_fin)

        worker_holder[0] = worker
        return worker


# 单例任务管理器
task_manager = TaskManager()
