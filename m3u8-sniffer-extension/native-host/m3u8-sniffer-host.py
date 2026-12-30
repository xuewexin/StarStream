#!/usr/bin/env python3
"""
CatCatch & M3U8 Sniffer Native Messaging Host
Chrome Native Messaging 协议: stdin/stdout JSON, 4-byte length prefix
支持与本地灵猫桌面客户端 (127.0.0.1:18910) 联动，支持唤醒及独立下载
"""
import sys
import os
import json
import struct
import subprocess
import re
import urllib.request
import urllib.error
import platform

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_DIR = os.path.dirname(os.path.dirname(SCRIPT_DIR))

LOCAL_API_URL = "http://127.0.0.1:18910/api/tasks"

DEFAULT_CONFIG = {
    'exe_re': os.path.join(PROJECT_DIR, 'N_m3u8DL-RE.exe'),
    'exe_v3': os.path.join(PROJECT_DIR, 'N_m3u8DL-CLI_v3.0.2.exe'),
    'ffmpeg': os.path.join(PROJECT_DIR, 'ffmpeg.exe'),
    'save_dir': os.path.join(PROJECT_DIR, 'Downloads'),
    'proxy': '',
    'thread_count': 16,
    'del_after_done': True,
}


def _resolve_port(task_data):
    port = 18910
    if isinstance(task_data, dict):
        for k in ('serverPort', 'clientPort', 'port'):
            v = task_data.get(k)
            if v is not None:
                try:
                    pi = int(v)
                    if 1 <= pi <= 65535:
                        port = pi
                        break
                except (ValueError, TypeError):
                    pass
    return port


def read_message():
    raw_len = b''
    while len(raw_len) < 4:
        chunk = sys.stdin.buffer.read(4 - len(raw_len))
        if not chunk:
            return None
        raw_len += chunk
    msg_len = struct.unpack('@I', raw_len)[0]
    if msg_len == 0:
        return None
    msg_data = bytearray()
    while len(msg_data) < msg_len:
        chunk = sys.stdin.buffer.read(msg_len - len(msg_data))
        if not chunk:
            return None
        msg_data.extend(chunk)
    return json.loads(msg_data.decode('utf-8'))


def send_message(msg):
    data = json.dumps(msg, ensure_ascii=False).encode('utf-8')
    sys.stdout.buffer.write(struct.pack('@I', len(data)))
    sys.stdout.buffer.write(data)
    sys.stdout.buffer.flush()


def forward_to_desktop_server(task_data):
    """尝试将任务直接转发给本地桌面应用程序 (绕过系统代理直接连接 127.0.0.1 / localhost)"""
    port = _resolve_port(task_data)
    req_data = json.dumps(task_data).encode('utf-8')
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for api_url in (f"http://127.0.0.1:{port}/api/tasks", f"http://localhost:{port}/api/tasks"):
        try:
            req = urllib.request.Request(
                api_url,
                data=req_data,
                headers={'Content-Type': 'application/json'},
                method='POST'
            )
            with opener.open(req, timeout=6.0) as resp:
                if resp.status == 200:
                    try:
                        return True, json.loads(resp.read().decode('utf-8'))
                    except Exception:
                        return True, {'success': True}
                return True, {'success': False, 'error': f'HTTP {resp.status}'}
        except urllib.error.HTTPError as he:
            return True, {'success': False, 'error': f'HTTP {he.code}'}
        except TimeoutError:
            # 读超时说明桌面端可能已收到请求，禁止重试 localhost 或拉起重复 CLI 进程
            return True, {'success': False, 'error': '客户端响应超时，任务可能已在队列中'}
        except urllib.error.URLError as ue:
            if isinstance(getattr(ue, 'reason', None), TimeoutError):
                return True, {'success': False, 'error': '客户端响应超时，任务可能已在队列中'}
            continue
        except Exception:
            continue
    return False, None


def launch_fallback_cli(data):
    """当桌面应用未在后台时，直接启动 N_m3u8DL 下载"""
    version = data.get('version', 'RE')
    exe = DEFAULT_CONFIG['exe_v3'] if version == 'V3' else DEFAULT_CONFIG['exe_re']

    if not os.path.exists(exe):
        return False, f"未找到可执行文件: {exe}"

    url = str(data.get('url') or '').strip()
    if not (url.startswith('http://') or url.startswith('https://')):
        return False, f"非法的视频链接协议: {url[:60]}"
    save_dir = data.get('saveDir') or DEFAULT_CONFIG['save_dir']
    raw_name = str(data.get('saveName') or 'video')
    save_name = re.sub(r'[\\/*?:"<>|\r\n]+', '_', raw_name).strip(' .') or 'video'
    os.makedirs(save_dir, exist_ok=True)

    if version == 'RE':
        cmd = [exe, url, '--save-dir', save_dir, '--save-name', save_name]
        if os.path.exists(DEFAULT_CONFIG['ffmpeg']):
            cmd.extend(['--ffmpeg-binary-path', DEFAULT_CONFIG['ffmpeg']])
        thread_count = str(data.get('threadCount') or DEFAULT_CONFIG['thread_count'])
        cmd.extend(['--thread-count', thread_count, '--auto-select'])
        if data.get('delAfterDone', True):
            cmd.append('--del-after-done')
        proxy = str(data.get('proxy') or '').strip()
        if proxy and proxy.lower() not in ('auto', 'direct', 'system'):
            cmd.extend(['--custom-proxy', proxy])
    else:
        cmd = [exe, url, '--workDir', save_dir, '--saveName', save_name]
        if data.get('delAfterDone', True):
            cmd.append('--enableDelAfterDone')

    headers = data.get('headers') or {}
    if isinstance(headers, dict):
        for k, v in headers.items():
            if v:
                cmd.extend(['-H', f'{k}: {v}'])

    proc = subprocess.Popen(
        cmd,
        cwd=PROJECT_DIR,
        creationflags=subprocess.CREATE_NEW_CONSOLE if platform.system() == 'Windows' else 0
    )
    return True, f"已在独立控制台启动下载 (PID: {proc.pid})"


def main():
    while True:
        msg = read_message()
        if msg is None:
            break

        try:
            # 兼容批量数组格式 ([{url:...}, ...])、{ action: 'download', data: {...} } 或单个 task 对象
            if isinstance(msg, list):
                results = []
                for entry in msg:
                    if not isinstance(entry, dict) or not entry.get('url'):
                        continue
                    forwarded, resp = forward_to_desktop_server(entry)
                    if forwarded:
                        is_ok = bool(resp.get('success', True)) if isinstance(resp, dict) else True
                        results.append({'success': is_ok, 'client_response': resp})
                    else:
                        ok, message = launch_fallback_cli(entry)
                        results.append({'success': ok, 'message': message})
                send_message({'success': any(r.get('success') for r in results), 'results': results})
                continue

            task_data = msg.get('data') if isinstance(msg, dict) and 'data' in msg else msg
            if not isinstance(task_data, dict) or not task_data.get('url'):
                send_message({'success': False, 'message': 'Missing url field'})
                continue

            # 1. 优先发送给本地灵猫桌面客户端
            forwarded, resp = forward_to_desktop_server(task_data)
            if forwarded:
                is_ok = bool(resp.get('success', True)) if isinstance(resp, dict) else True
                err_msg = (resp.get('error') if isinstance(resp, dict) else None) or '桌面端处理失败'
                send_message({
                    'success': is_ok,
                    'message': '任务已成功推送到灵猫桌面客户端' if is_ok else err_msg,
                    'client_response': resp
                })
                continue

            # 2. 客户端未运行，回退到直接启动 CLI 下载
            ok, message = launch_fallback_cli(task_data)
            send_message({'success': ok, 'message': message})

        except Exception as e:
            send_message({'success': False, 'message': str(e)})


if __name__ == '__main__':
    main()
