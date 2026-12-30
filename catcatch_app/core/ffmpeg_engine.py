"""
CatCatch Downloader - FFmpeg Engine
封装完整的 FFmpeg 多媒体处理能力（格式转换、无损合并、音视频混流、提取音频、无损剪辑、视频修复、媒体探测）
"""
import os
import re
import subprocess
import threading
import sys
import time
from .config import config, ROOT_DIR


def get_ffmpeg_path():
    """获取有效的 ffmpeg 可执行文件路径 (多层动态搜寻与防失效保护)"""
    # 1. 优先检查配置中用户指定的有效绝对路径 (排除易失的 _MEI 临时目录)
    path = config.get("ffmpeg_path", "")
    if path and ("_MEI" not in path) and os.path.isfile(path):
        return os.path.abspath(path)

    # 2. 检查程序所在根目录 (ROOT_DIR, 即 exe 同级目录)
    local_ff = os.path.join(ROOT_DIR, "ffmpeg.exe")
    if os.path.isfile(local_ff):
        return os.path.abspath(local_ff)

    # 3. 检查 PyInstaller 打包内置环境 (_MEIPASS)
    _MEI = getattr(sys, '_MEIPASS', '')
    if _MEI:
        mei_ff = os.path.join(_MEI, "ffmpeg.exe")
        if os.path.isfile(mei_ff):
            return os.path.abspath(mei_ff)

    # 4. 全盘与系统 PATH 搜寻
    from .config import find_executable
    found = find_executable("ffmpeg.exe")
    if found:
        # 只有非临时目录才持久化保存
        if "_MEI" not in found and "AppData\\Local\\Temp" not in found:
            config.set("ffmpeg_path", found)
        return found
    return ""


_FFMPEG_STATUS_CACHE = {"time": 0, "ok": False, "msg": ""}


def is_ffmpeg_available(force_refresh=False):
    """检测 ffmpeg 是否可用 (带 60s 内存缓存，避免频繁创建子进程导致按键卡顿)"""
    global _FFMPEG_STATUS_CACHE
    now = time.time()
    if not force_refresh and (now - _FFMPEG_STATUS_CACHE["time"] < 60) and _FFMPEG_STATUS_CACHE["ok"]:
        return _FFMPEG_STATUS_CACHE["ok"], _FFMPEG_STATUS_CACHE["msg"]

    path = get_ffmpeg_path()
    if not path:
        _FFMPEG_STATUS_CACHE = {"time": now, "ok": False, "msg": "未找到 ffmpeg.exe"}
        return False, "未找到 ffmpeg.exe"

    creationflags = 0
    if os.name == "nt":
        creationflags = subprocess.CREATE_NO_WINDOW

    try:
        proc = subprocess.run(
            [path, "-version"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=3,
            creationflags=creationflags
        )
        stdout_str = proc.stdout.decode("utf-8", errors="replace") if proc.stdout else ""
        stderr_str = proc.stderr.decode("utf-8", errors="replace") if proc.stderr else ""
        out_text = stdout_str or stderr_str

        if proc.returncode == 0 or "ffmpeg version" in out_text.lower():
            first_line = out_text.splitlines()[0] if out_text else "FFmpeg 已就绪"
            _FFMPEG_STATUS_CACHE = {"time": now, "ok": True, "msg": first_line}
            return True, first_line
    except Exception as e:
        _FFMPEG_STATUS_CACHE = {"time": now, "ok": False, "msg": str(e)}
        return False, str(e)

    _FFMPEG_STATUS_CACHE = {"time": now, "ok": False, "msg": "FFmpeg 启动异常"}
    return False, "FFmpeg 启动异常"


def probe_media_info(file_path):
    """
    使用 ffmpeg -i 解析视频文件的元数据信息
    返回字典: {duration: float, resolution: str, vcodec: str, acodec: str, bitrate: str, fps: str}
    """
    ffmpeg_exe = get_ffmpeg_path()
    info = {
        "duration": 0.0,
        "duration_str": "未知",
        "resolution": "未知",
        "vcodec": "未知",
        "acodec": "未知",
        "bitrate": "未知",
        "fps": "未知",
        "raw": ""
    }
    if not ffmpeg_exe or not os.path.exists(file_path):
        return info

    try:
        creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        proc = subprocess.run(
            [ffmpeg_exe, "-hide_banner", "-i", file_path],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="ignore",
            creationflags=creationflags,
            timeout=10
        )
        output = proc.stderr
        info["raw"] = output

        # 解析时长 Duration: 00:15:32.45, start: 0.000000, bitrate: 2450 kb/s
        dur_match = re.search(r"Duration:\s*(\d{2}):(\d{2}):(\d{2}(?:\.\d+)?)", output)
        if dur_match:
            h, m, s = float(dur_match.group(1)), float(dur_match.group(2)), float(dur_match.group(3))
            total_sec = h * 3600 + m * 60 + s
            info["duration"] = total_sec
            info["duration_str"] = f"{int(h):02d}:{int(m):02d}:{int(s):02d}"

        # 解析比特率 bitrate: 2450 kb/s
        br_match = re.search(r"bitrate:\s*(\d+\s*kb/s)", output)
        if br_match:
            info["bitrate"] = br_match.group(1)

        # 解析视频流 Stream #0:0: Video: h264 (High), yuv420p, 1920x1080 [SAR 1:1 DAR 16:9], 25 fps
        v_match = re.search(r"Stream.*Video:\s*([a-zA-Z0-9_\(\)]+).*, (\d{3,5}x\d{3,5})", output)
        if v_match:
            info["vcodec"] = v_match.group(1)
            info["resolution"] = v_match.group(2)
        else:
            # 兼容其他流描述
            res_match = re.search(r"(\d{3,5}x\d{3,5})", output)
            if res_match:
                info["resolution"] = res_match.group(1)

        # 解析帧率
        fps_match = re.search(r"(\d+(?:\.\d+)?)\s*fps", output)
        if fps_match:
            info["fps"] = fps_match.group(1)

        # 解析音频流 Stream #0:1: Audio: aac (LC), 44100 Hz, stereo, fltp, 128 kb/s
        a_match = re.search(r"Stream.*Audio:\s*([a-zA-Z0-9_\(\)]+)", output)
        if a_match:
            info["acodec"] = a_match.group(1)

    except Exception as e:
        info["raw"] = f"解析异常: {e}"

    return info


class FFmpegTask:
    """运行中的 FFmpeg 异步任务控制类"""
    def __init__(self, cmd, total_duration=0.0, on_progress=None, on_log=None, on_finished=None):
        self.cmd = cmd
        self.total_duration = total_duration
        self.on_progress = on_progress  # cb(percent, speed, out_time_str)
        self.on_log = on_log            # cb(line)
        self.on_finished = on_finished  # cb(success, message)
        self.process = None
        self._is_cancelled = False
        self._thread = None

    def start(self):
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def cancel(self):
        self._is_cancelled = True
        proc = getattr(self, "process", None)
        if proc:
            def _kill():
                try:
                    proc.terminate()
                    try:
                        proc.wait(timeout=3)
                    except Exception:
                        proc.kill()
                        proc.wait(timeout=2)
                except Exception:
                    pass
            threading.Thread(target=_kill, daemon=True).start()

    def _run(self):
        ffmpeg_exe = get_ffmpeg_path()
        if not ffmpeg_exe:
            if self.on_finished:
                self.on_finished(False, "未找到 FFmpeg 可执行文件")
            return

        full_cmd = [ffmpeg_exe] + self.cmd
        if self.on_log:
            self.on_log("执行命令: " + " ".join(f'"{c}"' if " " in c else c for c in full_cmd))

        # Windows 下创建子进程时不弹出黑窗口
        creationflags = 0
        if os.name == "nt":
            creationflags = subprocess.CREATE_NO_WINDOW

        try:
            self.process = subprocess.Popen(
                full_cmd,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="ignore",
                bufsize=1,
                creationflags=creationflags
            )

            time_pattern = re.compile(r"time=(\d{2}):(\d{2}):(\d{2}(?:\.\d+)?)")
            speed_pattern = re.compile(r"speed=\s*([\d\.]+x)")

            for line in iter(self.process.stdout.readline, ""):
                if self._is_cancelled:
                    break
                line = line.strip()
                if not line:
                    continue
                if self.on_log:
                    self.on_log(line)

                # 解析进度
                t_match = time_pattern.search(line)
                if t_match and self.total_duration > 0:
                    h, m, s = float(t_match.group(1)), float(t_match.group(2)), float(t_match.group(3))
                    cur_sec = h * 3600 + m * 60 + s
                    percent = min(100.0, (cur_sec / self.total_duration) * 100.0)
                    
                    sp_match = speed_pattern.search(line)
                    speed_str = sp_match.group(1) if sp_match else ""
                    time_str = f"{int(h):02d}:{int(m):02d}:{int(s):02d}"

                    if self.on_progress:
                        self.on_progress(percent, speed_str, time_str)

            self.process.stdout.close()
            ret = self.process.wait()

            if self._is_cancelled:
                if self.on_finished:
                    self.on_finished(False, "任务已手动取消")
            elif ret == 0:
                if self.on_progress:
                    self.on_progress(100.0, "完成", "")
                if self.on_finished:
                    self.on_finished(True, "处理完成")
            else:
                if self.on_finished:
                    self.on_finished(False, f"FFmpeg 退出代码: {ret}")

        except Exception as e:
            if self.on_finished:
                self.on_finished(False, f"运行错误: {e}")


def transcode(input_file, output_file, vcodec="copy", acodec="copy", crf=23, preset="fast", on_progress=None, on_log=None, on_finished=None):
    """万能音视频转码"""
    info = probe_media_info(input_file)
    total_dur = info.get("duration", 0.0)

    cmd = ["-y", "-i", input_file]
    if vcodec == "copy":
        cmd.extend(["-c:v", "copy"])
    else:
        cmd.extend(["-c:v", vcodec, "-crf", str(crf), "-preset", preset])

    if acodec == "copy":
        cmd.extend(["-c:a", "copy"])
    else:
        cmd.extend(["-c:a", acodec])

    cmd.extend(["-movflags", "+faststart", output_file])

    task = FFmpegTask(cmd, total_duration=total_dur, on_progress=on_progress, on_log=on_log, on_finished=on_finished)
    task.start()
    return task


def extract_audio(input_file, output_file, format_name="mp3", bitrate="192k", on_progress=None, on_log=None, on_finished=None):
    """极速提取音频"""
    info = probe_media_info(input_file)
    total_dur = info.get("duration", 0.0)

    cmd = ["-y", "-i", input_file, "-vn"]
    if format_name.lower() == "mp3":
        cmd.extend(["-c:a", "libmp3lame", "-b:a", bitrate])
    elif format_name.lower() == "m4a" or format_name.lower() == "aac":
        cmd.extend(["-c:a", "aac", "-b:a", bitrate])
    elif format_name.lower() == "wav":
        cmd.extend(["-c:a", "pcm_s16le"])
    elif format_name.lower() == "flac":
        cmd.extend(["-c:a", "flac"])
    else:
        cmd.extend(["-c:a", "copy"])

    cmd.append(output_file)

    task = FFmpegTask(cmd, total_duration=total_dur, on_progress=on_progress, on_log=on_log, on_finished=on_finished)
    task.start()
    return task


def mux_video_audio(video_file, audio_file, output_file, on_progress=None, on_log=None, on_finished=None):
    """无损音视频混流合成 (视频 + 音频 合并为单文件)"""
    info = probe_media_info(video_file)
    total_dur = info.get("duration", 0.0)

    cmd = [
        "-y",
        "-i", video_file,
        "-i", audio_file,
        "-c:v", "copy",
        "-c:a", "copy",
        "-movflags", "+faststart",
        output_file
    ]

    task = FFmpegTask(cmd, total_duration=total_dur, on_progress=on_progress, on_log=on_log, on_finished=on_finished)
    task.start()
    return task


def trim_media(input_file, output_file, start_str, end_or_duration_str, is_duration=False, copy_codec=True, on_progress=None, on_log=None, on_finished=None):
    """无损精准剪辑"""
    cmd = ["-y", "-ss", start_str, "-i", input_file]
    if is_duration:
        cmd.extend(["-t", end_or_duration_str])
    else:
        cmd.extend(["-to", end_or_duration_str])

    if copy_codec:
        cmd.extend(["-c", "copy", "-avoid_negative_ts", "make_zero"])
    else:
        cmd.extend(["-c:v", "libx264", "-c:a", "aac", "-crf", "22"])

    cmd.append(output_file)

    task = FFmpegTask(cmd, total_duration=0.0, on_progress=on_progress, on_log=on_log, on_finished=on_finished)
    task.start()
    return task


def repair_media(input_file, output_file, on_progress=None, on_log=None, on_finished=None):
    """修复损坏或未闭合 moov 头的 MP4 / TS 文件"""
    info = probe_media_info(input_file)
    total_dur = info.get("duration", 0.0)

    cmd = [
        "-y",
        "-err_detect", "ignore_err",
        "-i", input_file,
        "-c", "copy",
        "-movflags", "+faststart",
        output_file
    ]

    task = FFmpegTask(cmd, total_duration=total_dur, on_progress=on_progress, on_log=on_log, on_finished=on_finished)
    task.start()
    return task


def concat_ts_list(file_list_txt, output_file, on_progress=None, on_log=None, on_finished=None):
    """通过 concat 分离器无损合并 ts 分片清单"""
    cmd = [
        "-y",
        "-fflags", "+genpts",
        "-f", "concat",
        "-safe", "0",
        "-i", file_list_txt,
        "-c", "copy",
        "-avoid_negative_ts", "make_zero",
        "-movflags", "+faststart",
        output_file
    ]
    task = FFmpegTask(cmd, total_duration=0.0, on_progress=on_progress, on_log=on_log, on_finished=on_finished)
    task.start()
    return task


_FFMPEG_CAPS_CACHE = {}


def _get_ffmpeg_caps(ff_exe):
    """探测当前 FFmpeg 是否包含 libx264/aac 编码器与滤镜（兼容 N_m3u8DL 精简封装版 FFmpeg）"""
    if ff_exe in _FFMPEG_CAPS_CACHE:
        return _FFMPEG_CAPS_CACHE[ff_exe]
    caps = {"libx264": False, "aac": False, "aresample": False, "scale": False}
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    try:
        r_enc = subprocess.run([ff_exe, "-hide_banner", "-encoders"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, creationflags=flags, timeout=5)
        enc_txt = r_enc.stdout.decode("utf-8", errors="ignore")
        caps["libx264"] = ("libx264" in enc_txt)
        caps["aac"] = bool(re.search(r"\baac\b", enc_txt))
    except Exception:
        pass
    try:
        r_flt = subprocess.run([ff_exe, "-hide_banner", "-filters"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, creationflags=flags, timeout=5)
        flt_txt = r_flt.stdout.decode("utf-8", errors="ignore")
        caps["aresample"] = ("aresample" in flt_txt)
        caps["scale"] = bool(re.search(r"\bscale\b", flt_txt))
    except Exception:
        pass
    _FFMPEG_CAPS_CACHE[ff_exe] = caps
    return caps


def _run_ffmpeg_sync(ff_exe, args, timeout=600):
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    return subprocess.run(
        [ff_exe] + args,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        creationflags=flags,
        timeout=timeout
    )


def _is_duration_ok(file_path, expected_duration):
    if not file_path or not os.path.exists(file_path) or os.path.getsize(file_path) <= 1024:
        return False, 0.0
    info = probe_media_info(file_path)
    dur = float(info.get("duration") or 0.0)
    if expected_duration and expected_duration >= 30.0:
        if dur <= 0.0 or dur < expected_duration * 0.85:
            return False, dur
    return True, dur


def _merge_single_ts_group(ff_exe, seg_paths, out_mp4, work_dir, transcode=False, crf=22, expected_duration=0.0, on_log=None):
    """将一组连续的 TS 分片合并封装 (或转码) 为标准 MP4"""
    import shutil
    last_err = ""
    total_segs = len(seg_paths)
    dyn_timeout = max(300, total_segs * 2)

    if not transcode:
        list_txt = os.path.join(work_dir, f"_concat_{int(time.time()*1000)}.txt")
        with open(list_txt, "w", encoding="utf-8") as f:
            for p in seg_paths:
                safe_p = os.path.abspath(p).replace(os.sep, "/").replace("'", "'\\''")
                f.write(f"file '{safe_p}'\n")
        try:
            for extra in (["-bsf:a", "aac_adtstoasc"], []):
                res = _run_ffmpeg_sync(
                    ff_exe,
                    ["-y", "-fflags", "+genpts", "-f", "concat", "-safe", "0", "-i", list_txt,
                     "-c", "copy", *extra, "-avoid_negative_ts", "make_zero", "-start_at_zero", "-movflags", "+faststart", out_mp4],
                    timeout=dyn_timeout
                )
                if res.returncode == 0:
                    ok, dur = _is_duration_ok(out_mp4, expected_duration)
                    # 若合并后时长因首尾音视频 PTS 偏移比预期清单多出 0.8~3.0 秒，按精确预期时长无损裁齐
                    if ok and expected_duration and expected_duration >= 10.0 and (expected_duration + 0.85 < dur < expected_duration + 3.5):
                        trim_tmp = out_mp4 + ".trim.mp4"
                        tr_res = _run_ffmpeg_sync(
                            ff_exe,
                            ["-y", "-i", out_mp4, "-t", f"{expected_duration:.3f}", "-c", "copy", "-movflags", "+faststart", trim_tmp],
                            timeout=dyn_timeout
                        )
                        if tr_res.returncode == 0 and os.path.exists(trim_tmp) and os.path.getsize(trim_tmp) > 1024:
                            os.replace(trim_tmp, out_mp4)
                        elif os.path.exists(trim_tmp):
                            try:
                                os.remove(trim_tmp)
                            except Exception:
                                pass
                    if ok:
                        return True, ""
                    if expected_duration >= 30.0 and dur > 0:
                        last_err = f"时长偏短 ({dur:.1f}s/{expected_duration:.1f}s)"
                        if on_log:
                            on_log(f"[混流校验] concat 输出时长偏短 ({dur:.1f}s vs {expected_duration:.1f}s)，尝试时间轴重建...")
                else:
                    lines = res.stderr.decode("utf-8", errors="ignore").strip().splitlines()
                    if lines:
                        last_err = lines[-1]
        finally:
            try:
                os.remove(list_txt)
            except Exception:
                pass

    caps = _get_ffmpeg_caps(ff_exe)
    can_transcode = bool(caps.get("libx264") and caps.get("aac"))

    # 二进制拼接为单 TS 并使用 genpts + 容错封装 / 或转码
    combined_ts = os.path.join(work_dir, f"_combined_{int(time.time()*1000)}.ts")
    try:
        with open(combined_ts, "wb") as out_f:
            for p in seg_paths:
                if os.path.exists(p):
                    with open(p, "rb") as sf:
                        shutil.copyfileobj(sf, out_f)

        if not transcode or not can_transcode:
            for extra in (["-bsf:a", "aac_adtstoasc"], []):
                res = _run_ffmpeg_sync(
                    ff_exe,
                    ["-y", "-fflags", "+genpts", "-err_detect", "ignore_err", "-i", combined_ts,
                     "-c", "copy", *extra, "-avoid_negative_ts", "make_zero", "-movflags", "+faststart", out_mp4],
                    timeout=dyn_timeout
                )
                if res.returncode == 0:
                    ok, dur = _is_duration_ok(out_mp4, expected_duration)
                    if ok:
                        return True, ""
                    if expected_duration >= 30.0 and dur > 0:
                        last_err = f"时长偏短 ({dur:.1f}s/{expected_duration:.1f}s)"
                else:
                    lines = res.stderr.decode("utf-8", errors="ignore").strip().splitlines()
                    if lines:
                        last_err = lines[-1]

        # 转码兼容 MP4 (仅在 FFmpeg 具备 libx264/aac 编码器时执行)
        if can_transcode:
            if on_log:
                on_log("[FFmpeg 转码] 正在将分片合成转码为高兼容标准 H.264/AAC MP4...")
            af_args = ["-af", "aresample=async=1"] if caps.get("aresample") else []
            tc_res = _run_ffmpeg_sync(
                ff_exe,
                ["-y", "-fflags", "+genpts+igndts", "-err_detect", "ignore_err", "-i", combined_ts,
                 "-c:v", "libx264", "-preset", "veryfast", "-crf", str(crf), "-pix_fmt", "yuv420p",
                 "-c:a", "aac", "-b:a", "192k", *af_args,
                 "-movflags", "+faststart", out_mp4],
                timeout=max(1200, dyn_timeout * 3)
            )
            if tc_res.returncode == 0 and os.path.exists(out_mp4) and os.path.getsize(out_mp4) > 1024:
                return True, ""
            lines = tc_res.stderr.decode("utf-8", errors="ignore").strip().splitlines()
            if lines:
                last_err = lines[-1]
    finally:
        try:
            if os.path.exists(combined_ts):
                os.remove(combined_ts)
        except Exception:
            pass

    return False, last_err or "FFmpeg 合并失败"


def merge_segments_to_mp4(
    segment_groups,
    output_file,
    init_map_bytes=b"",
    transcode=False,
    expected_duration=0.0,
    crf=22,
    work_dir=None,
    on_log=None
):
    """
    通用分片合成/转码 MP4 引擎：
    - 支持多段 #EXT-X-DISCONTINUITY 分组逐段校准时间戳后拼接，彻底解决长电影断流/时长缺失问题
    - 支持 fMP4 (#EXT-X-MAP) 初始化头拼装
    - 支持无损极速封装与 H.264/AAC 标准转码
    返回: (success: bool, message: str)
    """
    import shutil
    ff_exe = get_ffmpeg_path()
    if not ff_exe:
        return False, "未找到 FFmpeg 可执行文件"

    if not segment_groups:
        return False, "没有可合并的分片文件"
    if isinstance(segment_groups[0], (str, bytes, os.PathLike)):
        groups = [list(segment_groups)]
    else:
        groups = [list(g) for g in segment_groups if g]
    if not groups:
        return False, "分片列表为空"

    os.makedirs(os.path.dirname(os.path.abspath(output_file)), exist_ok=True)
    if not work_dir:
        work_dir = os.path.dirname(os.path.abspath(groups[0][0]))
    os.makedirs(work_dir, exist_ok=True)

    # 1. fMP4 (#EXT-X-MAP) 模式
    caps = _get_ffmpeg_caps(ff_exe)
    can_transcode = bool(caps.get("libx264") and caps.get("aac"))
    if init_map_bytes:
        all_segs = [p for g in groups for p in g]
        combined_mp4 = os.path.join(work_dir, f"_fmp4_{int(time.time()*1000)}.mp4")
        try:
            with open(combined_mp4, "wb") as out_f:
                out_f.write(init_map_bytes)
                for p in all_segs:
                    if os.path.exists(p):
                        with open(p, "rb") as sf:
                            shutil.copyfileobj(sf, out_f)
            if not transcode or not can_transcode:
                r = _run_ffmpeg_sync(
                    ff_exe,
                    ["-y", "-fflags", "+genpts", "-i", combined_mp4, "-c", "copy", "-movflags", "+faststart", output_file],
                    timeout=max(300, len(all_segs) * 2)
                )
                if r.returncode == 0 and _is_duration_ok(output_file, expected_duration)[0]:
                    return True, "合并完成"
            if can_transcode:
                r_tc = _run_ffmpeg_sync(
                    ff_exe,
                    ["-y", "-fflags", "+genpts", "-i", combined_mp4,
                     "-c:v", "libx264", "-preset", "veryfast", "-crf", str(crf), "-pix_fmt", "yuv420p",
                     "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", output_file],
                    timeout=max(1200, len(all_segs) * 4)
                )
                if r_tc.returncode == 0 and os.path.exists(output_file) and os.path.getsize(output_file) > 1024:
                    return True, "转码合并完成"
            if os.path.exists(combined_mp4) and os.path.getsize(combined_mp4) > 1024:
                shutil.copy2(combined_mp4, output_file)
                return True, "合并完成"
            return False, "fMP4 合成失败"
        finally:
            try:
                if os.path.exists(combined_mp4):
                    os.remove(combined_mp4)
            except Exception:
                pass

    # 2. 单组 TS / 媒体分片直接合成
    if len(groups) == 1:
        ok, err = _merge_single_ts_group(
            ff_exe, groups[0], output_file, work_dir,
            transcode=transcode, crf=crf, expected_duration=expected_duration, on_log=on_log
        )
        msg_ok = "转码合并完成" if (transcode and can_transcode) else "时间轴校准无损封装 MP4 完成"
        return ok, (msg_ok if ok else err)

    # 3. 多组 #EXT-X-DISCONTINUITY：先逐组独立封装并校验音视频参数一致性，再无缝拼接
    if on_log:
        on_log(f"[不连续流修复] 检测到 {len(groups)} 段不连续时间轴 (#EXT-X-DISCONTINUITY)，正在逐段校准时间戳后拼接...")
    part_files = []
    part_infos = []
    try:
        for gi, g_paths in enumerate(groups):
            p_out = os.path.join(work_dir, f"_disc_part_{gi:03d}.mp4")
            ok_g, err_g = _merge_single_ts_group(
                ff_exe, g_paths, p_out, work_dir,
                transcode=False, crf=crf, expected_duration=0.0, on_log=None
            )
            if ok_g and os.path.exists(p_out) and os.path.getsize(p_out) > 1024:
                part_files.append(p_out)
                part_infos.append(probe_media_info(p_out))

        if not part_files:
            return False, "不连续分片组均未能有效封装"
        if len(part_files) == 1:
            shutil.move(part_files[0], output_file)
            return True, "合并完成"

        # 选出时长最长的正片参数作为基准，检查其余分段是否分辨率/编码不一致（常见片头插播广告）
        main_idx = max(range(len(part_infos)), key=lambda i: float(part_infos[i].get("duration") or 0.0))
        main_res = part_infos[main_idx].get("resolution", "未知")
        main_vc = part_infos[main_idx].get("vcodec", "未知")
        main_ac = part_infos[main_idx].get("acodec", "未知")

        params_uniform = all(
            (inf.get("resolution") == main_res or main_res == "未知" or inf.get("resolution") == "未知")
            and (inf.get("vcodec") == main_vc or main_vc == "未知" or inf.get("vcodec") == "未知")
            and (inf.get("acodec") == main_ac or main_ac == "未知" or inf.get("acodec") == "未知")
            for inf in part_infos
        )

        if (params_uniform and not transcode) or not can_transcode:
            p_list_txt = os.path.join(work_dir, "_parts_concat.txt")
            with open(p_list_txt, "w", encoding="utf-8") as f:
                for pf in part_files:
                    safe_p = os.path.abspath(pf).replace(os.sep, "/").replace("'", "'\\''")
                    f.write(f"file '{safe_p}'\n")
            res = _run_ffmpeg_sync(
                ff_exe,
                ["-y", "-f", "concat", "-safe", "0", "-i", p_list_txt, "-c", "copy", "-movflags", "+faststart", output_file],
                timeout=max(300, sum(len(g) for g in groups) * 2)
            )
            try:
                os.remove(p_list_txt)
            except Exception:
                pass
            if res.returncode == 0 and _is_duration_ok(output_file, expected_duration)[0]:
                return True, "分段时间戳对齐合并完成"
            if not can_transcode and os.path.exists(output_file) and os.path.getsize(output_file) > 1024:
                return True, "分段时间戳对齐合并完成"

        # 参数不一致或需要转码：统一各分段分辨率与编码规格后无损 concat
        if not can_transcode:
            return False, "多段不连续视频编码不一致，当前精简版 FFmpeg 不支持重编码对齐"
        target_res = main_res if ("x" in str(main_res) and caps.get("scale")) else ""
        norm_parts = []
        for idx_p, pf in enumerate(part_files):
            np_out = os.path.join(work_dir, f"_norm_part_{idx_p:03d}.mp4")
            vf_args = []
            if target_res and part_infos[idx_p].get("resolution") != target_res:
                tw, th = target_res.split("x", 1)
                vf_args = ["-vf", f"scale={tw}:{th}:force_original_aspect_ratio=decrease,pad={tw}:{th}:(ow-iw)/2:(oh-ih)/2,setsar=1"]
            tc_args = [
                "-y", "-i", pf,
                *vf_args,
                "-c:v", "libx264", "-preset", "veryfast", "-crf", str(crf), "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
                np_out
            ]
            r_np = _run_ffmpeg_sync(ff_exe, tc_args, timeout=1200)
            if r_np.returncode == 0 and os.path.exists(np_out) and os.path.getsize(np_out) > 1024:
                norm_parts.append(np_out)

        if norm_parts:
            p_list_txt = os.path.join(work_dir, "_norm_concat.txt")
            with open(p_list_txt, "w", encoding="utf-8") as f:
                for pf in norm_parts:
                    safe_p = os.path.abspath(pf).replace(os.sep, "/").replace("'", "'\\''")
                    f.write(f"file '{safe_p}'\n")
            res = _run_ffmpeg_sync(
                ff_exe,
                ["-y", "-f", "concat", "-safe", "0", "-i", p_list_txt, "-c", "copy", "-movflags", "+faststart", output_file],
                timeout=600
            )
            try:
                os.remove(p_list_txt)
            except Exception:
                pass
            for npf in norm_parts:
                try:
                    os.remove(npf)
                except Exception:
                    pass
            if res.returncode == 0 and os.path.exists(output_file) and os.path.getsize(output_file) > 1024:
                return True, "统一转码合并完成"
        return False, "多段不连续视频合并失败"
    finally:
        for pf in part_files:
            try:
                if os.path.exists(pf):
                    os.remove(pf)
            except Exception:
                pass
