#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
GitHub 开源雷达 · 本地服务启动器

用法:
  python serve.py                 前台启动（Ctrl+C 停止）
  python serve.py --detach        后台启动（独立进程，关掉终端也活着），已在跑就不重复启动
  python serve.py --stop          停止后台服务
  python serve.py --status        查看是否在跑
  python serve.py --detach --open 后台启动并打开浏览器

给助手用: 任何时候要拉取/解析/部署，先跑 `python serve.py --detach`（幂等），
再把 http://127.0.0.1:8765/ 给用户。detach 必须用 PowerShell 工具执行，
Bash 工具里起的子进程无法联网（git/curl 都会失败）。
"""
import json
import os
import socket
import subprocess
import sys
import time
import urllib.request

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
SKILL_DIR = os.path.dirname(SCRIPT_DIR)
ASSETS = os.path.join(SKILL_DIR, "assets")
PID_FILE = os.path.join(ASSETS, ".server.pid")
LOG_FILE = os.path.join(ASSETS, "server.log")
SERVER = os.path.join(SCRIPT_DIR, "server.py")
DEFAULT_PORT = 8765


def health(port, timeout=1.5):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=timeout) as r:
            data = json.loads(r.read().decode("utf-8"))
            return data.get("ok") is True and data.get("service") == "github-radar"
    except Exception:
        return False


def port_busy(port):
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


def find_port(preferred=DEFAULT_PORT):
    if not port_busy(preferred) or health(preferred):
        return preferred
    for p in range(preferred + 1, preferred + 20):
        if not port_busy(p):
            return p
    return preferred


def popen_kwargs():
    if os.name == "nt":
        DETACHED_PROCESS = 0x00000008
        CREATE_NEW_PROCESS_GROUP = 0x00000200
        CREATE_NO_WINDOW = 0x08000000
        return {"creationflags": DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW}
    return {"start_new_session": True}


def start_detach(port, base=None, open_browser=True):
    if health(port):
        print(f"本地服务已在运行: http://127.0.0.1:{port}/")
        return 0
    if port_busy(port):
        port = find_port(port)
    cmd = [sys.executable, SERVER, "--port", str(port)]
    if base:
        cmd += ["--base", base]
    if open_browser:
        cmd += ["--open"]
    logf = open(LOG_FILE, "ab")
    env = dict(os.environ)
    if open_browser:
        env.pop("GR_NO_OPEN", None)
    else:
        env["GR_NO_OPEN"] = "1"
    proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=logf, stderr=logf,
                            close_fds=True, env=env, **popen_kwargs())
    for _ in range(40):
        time.sleep(0.35)
        if health(port):
            print(f"本地服务已后台启动 (pid={proc.pid}): http://127.0.0.1:{port}/")
            print(f"日志: {LOG_FILE}")
            return 0
        if proc.poll() is not None:
            break
    print("启动失败，最近日志：")
    try:
        with open(LOG_FILE, "rb") as f:
            tail = f.read()[-800:].decode("utf-8", "replace")
        print(tail)
    except Exception:
        pass
    return 1


def stop(port):
    alive = health(port)
    if not alive:
        print("本地服务未在运行。")
        return 0
    try:
        req = urllib.request.Request(f"http://127.0.0.1:{port}/api/shutdown", data=b"{}",
                                     headers={"Content-Type": "application/json"}, method="POST")
        urllib.request.urlopen(req, timeout=3).read()
    except Exception:
        pass
    for _ in range(20):
        time.sleep(0.2)
        if not health(port):
            print("本地服务已停止。")
            return 0
    print("停止请求已发出，但服务仍在响应；可在任务管理器结束 python 进程。")
    return 1


def status(port):
    if health(port):
        print(f"运行中: http://127.0.0.1:{port}/")
        return 0
    print("未运行。")
    return 1


def main():
    argv = sys.argv[1:]
    port = DEFAULT_PORT
    base = None
    for i, a in enumerate(argv):
        if a == "--port" and i + 1 < len(argv):
            port = int(argv[i + 1])
        elif a == "--base" and i + 1 < len(argv):
            base = argv[i + 1]

    if "--stop" in argv:
        return stop(port)
    if "--status" in argv:
        return status(port)
    if "--detach" in argv:
        return start_detach(port, base, open_browser="--open" in argv)

    cmd = [sys.executable, SERVER, "--port", str(port)]
    if base:
        cmd += ["--base", base]
    os.execv(sys.executable, cmd)


if __name__ == "__main__":
    sys.exit(main())
