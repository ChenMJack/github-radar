#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
GitHub 开源雷达 · 本地服务（纯标准库，无第三方依赖）

用法:
  python server.py                 前台运行，默认 http://127.0.0.1:8765
  python server.py --port 8765 --base E:\\GitHubRadar
  python server.py --open          启动后自动打开浏览器

给看板提供的接口:
  GET  /api/health                 服务存活探测
  GET  /api/config                 默认路径 / git 可用性 / 项目数
  GET  /api/status?path=...        各项目是否已拉到本地
  POST /api/deploy                 {path, repos[]} -> {task_id}   后台浅克隆
  POST /api/check-updates          {path, repos[]} -> {task_id}   后台 git fetch 比对
  GET  /api/task?id=...            任务进度 {total,done,results[],finished}
  POST /api/ai-request             {full_name, path, local_path, note} 记录解析请求
  GET  /api/ai-requests            未处理的解析请求列表
  POST /api/shutdown               关闭服务（仅本机）

说明: 服务只监听 127.0.0.1；所有响应带 CORS 头，方便从 WorkBuddy 预览面板里调用。
"""
import json
import os
import sys
import threading
import time
import uuid
import mimetypes
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs
from concurrent.futures import ThreadPoolExecutor

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
SKILL_DIR = os.path.dirname(SCRIPT_DIR)
ASSETS = os.path.join(SKILL_DIR, "assets")
DASHBOARD = os.path.join(ASSETS, "radar-dashboard.html")
AI_QUEUE = os.path.join(ASSETS, "ai_requests.jsonl")
PID_FILE = os.path.join(ASSETS, ".server.pid")
LOG_FILE = os.path.join(ASSETS, "server.log")

sys.path.insert(0, SCRIPT_DIR)
import radar  # noqa: E402  复用 pull() 的三级降级与 repo_dir()

DEFAULT_PORT = 8765
SERVICE = "github-radar"

STATE = {"base": radar.library_path(), "port": DEFAULT_PORT, "shutdown": False}
TASKS = {}
TASKS_LOCK = threading.Lock()
_CATS, _BY = [], {}
NET_CACHE = {"at": 0.0, "data": None}
NET_LOCK = threading.Lock()


def net_cached(max_age=25):
    """网络自检结果缓存 25 秒，避免连续点击反复探测。"""
    with NET_LOCK:
        if NET_CACHE["data"] and time.time() - NET_CACHE["at"] < max_age:
            return NET_CACHE["data"]
    data = radar.net_check()
    with NET_LOCK:
        NET_CACHE["at"], NET_CACHE["data"] = time.time(), data
    return data


def clone_possible(net):
    """github.com 或 codeload 任一可达就能拉取（API 挂了只影响榜单刷新）。"""
    return any(r["ok"] for r in net["results"] if r["key"] in ("web", "codeload"))


def load_data():
    global _CATS, _BY
    try:
        _CATS, _BY = radar.load()
    except Exception as e:
        print(f"[warn] 读取 repos.json 失败: {e}", flush=True)
        _CATS, _BY = [], {}
    return _CATS, _BY


# ---------- 本地状态检查（不走子进程，秒回） ----------
def looks_cloned(target):
    if not os.path.isdir(target):
        return False
    return os.path.isdir(os.path.join(target, ".git")) or os.path.exists(os.path.join(target, ".radar_zip"))


def status_map(base):
    out = {}
    for name in _BY:
        out[name] = looks_cloned(radar.repo_dir(base, name))
    return out


# ---------- 任务 ----------
def new_task(kind, total):
    tid = uuid.uuid4().hex[:10]
    with TASKS_LOCK:
        TASKS[tid] = {"id": tid, "kind": kind, "total": total, "done": 0,
                      "results": [], "finished": False, "started": time.time()}
    return tid


def task_add(tid, item):
    with TASKS_LOCK:
        t = TASKS.get(tid)
        if not t:
            return
        t["results"].append(item)
        t["done"] = len(t["results"])


def task_finish(tid):
    with TASKS_LOCK:
        t = TASKS.get(tid)
        if t:
            t["finished"] = True
            t["elapsed"] = round(time.time() - t["started"], 1)


def deploy_worker(tid, base, names):
    """分批并发拉取；判定为网络问题就短路，避免没开加速器时用户干等一小时。"""
    net_dead = None
    batch = 3
    for i in range(0, len(names), batch):
        chunk = names[i:i + batch]
        if net_dead:
            for n in chunk:
                task_add(tid, {"name": n, "ok": False, "msg": f"跳过：{net_dead}"})
            continue

        def one(n):
            try:
                ok, msg, _target = radar.pull(base, n, _BY)
            except Exception as e:
                ok, msg = False, f"{type(e).__name__}: {str(e)[:150]}"
            return n, bool(ok), msg

        with ThreadPoolExecutor(max_workers=len(chunk)) as pool:
            results = list(pool.map(one, chunk))
        for n, ok, msg in results:
            task_add(tid, {"name": n, "ok": ok, "msg": msg})
            print(f"  {'OK ' if ok else 'ERR'} {n} — {msg}", flush=True)
            if not ok:
                kind, _hint = radar.explain_error(msg)
                if kind in ("blocked", "proxy", "tls", "dns", "timeout"):
                    net_dead = "网络连不上 GitHub（像是没开加速器）"
    if net_dead:
        with TASKS_LOCK:
            t = TASKS.get(tid)
            if t:
                t["hint"] = (net_dead + "，本次已中止。开好加速器后重新点「开始部署」，"
                             "已拉取成功的会自动跳过。")
    task_finish(tid)


def update_worker(tid, base, names):
    """已拉取项目增量更新：fetch -> 比较 -> 快进合并；有本地改动就如实报错。"""
    for n in names:
        p = radar.repo_dir(base, n)
        if not os.path.isdir(p):
            task_add(tid, {"name": n, "ok": False, "msg": "本地不存在"})
            continue
        if os.path.exists(os.path.join(p, ".radar_zip")):
            task_add(tid, {"name": n, "ok": False, "msg": "zip 方式拉取，无法更新（可删除后重拉）"})
            continue
        code, _o, err = radar.run(["git", "-C", p, "fetch", "--depth=1", "origin"], timeout=180)
        if code != 0:
            task_add(tid, {"name": n, "ok": False, "msg": (err or "fetch 失败")[-120:]})
            continue
        _, head, _ = radar.run(["git", "-C", p, "rev-parse", "HEAD"], timeout=15)
        _, fetched, _ = radar.run(["git", "-C", p, "rev-parse", "FETCH_HEAD"], timeout=15)
        if head.strip() and head.strip() == fetched.strip():
            task_add(tid, {"name": n, "ok": True, "msg": "已是最新"})
            continue
        code2, _o2, err2 = radar.run(["git", "-C", p, "merge", "--ff-only", "FETCH_HEAD"], timeout=120)
        if code2 == 0:
            task_add(tid, {"name": n, "ok": True, "msg": f"已更新到 {fetched.strip()[:7]}"})
        else:
            task_add(tid, {"name": n, "ok": False,
                           "msg": "自动更新失败（本地有改动或已分叉），需手动处理"})
    task_finish(tid)


def check_worker(tid, base, names):
    for n in names:
        p = radar.repo_dir(base, n)
        if not os.path.isdir(p):
            task_add(tid, {"name": n, "has_update": False, "msg": "本地不存在"})
            continue
        if os.path.exists(os.path.join(p, ".radar_zip")):
            task_add(tid, {"name": n, "has_update": False, "msg": "zip 方式拉取，无法比对"})
            continue
        code, _o, err = radar.run(["git", "-C", p, "fetch", "--depth=1", "origin"], timeout=180)
        if code != 0:
            task_add(tid, {"name": n, "has_update": False, "msg": (err or "fetch 失败")[-120:]})
            continue
        _, head, _ = radar.run(["git", "-C", p, "rev-parse", "HEAD"], timeout=15)
        _, fetched, _ = radar.run(["git", "-C", p, "rev-parse", "FETCH_HEAD"], timeout=15)
        has = bool(head and fetched and head.strip() != fetched.strip())
        task_add(tid, {"name": n, "has_update": has, "msg": "有新提交" if has else "已是最新"})
    task_finish(tid)


def local_view(base):
    """已拉取项目 + 占用 + 最后修改时间。"""
    rows, total = [], 0
    try:
        entries = [e for e in os.scandir(base) if e.is_dir()]
    except Exception:
        entries = []
    for e in entries:
        name = e.name.replace("__", "/", 1)
        if name not in _BY:
            continue
        size = radar.repo_size(e.path)
        total += size
        try:
            mtime = time.strftime("%Y-%m-%d", time.localtime(os.path.getmtime(e.path)))
        except Exception:
            mtime = ""
        rows.append({"name": name, "size": size, "mtime": mtime,
                     "zip": os.path.exists(os.path.join(e.path, ".radar_zip"))})
    rows.sort(key=lambda x: x["size"], reverse=True)
    return {"path": base, "total_bytes": total, "count": len(rows), "repos": rows}


def read_ai_requests():
    if not os.path.exists(AI_QUEUE):
        return []
    out = []
    with open(AI_QUEUE, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                try:
                    out.append(json.loads(line))
                except Exception:
                    pass
    return out


# ---------- HTTP ----------
class Handler(BaseHTTPRequestHandler):
    server_version = "GitHubRadar/1.0"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        # 只记录接口调用，静态资源不刷屏
        if "/api/" in (args[0] if args else ""):
            sys.stderr.write("  %s %s\n" % (self.address_string(), fmt % args))
            sys.stderr.flush()

    # --- helpers ---
    def _cors(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Cache-Control", "no-store")

    def _json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self._cors()
        self.end_headers()
        self.wfile.write(body)

    def _file(self, path):
        if not os.path.isfile(path):
            self._json({"error": "not found"}, 404)
            return
        ctype = mimetypes.guess_type(path)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript", "application/json"):
            ctype += "; charset=utf-8"
        with open(path, "rb") as f:
            data = f.read()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self._cors()
        self.end_headers()
        self.wfile.write(data)

    def _body(self):
        try:
            n = int(self.headers.get("Content-Length") or 0)
            if not n:
                return {}
            return json.loads(self.rfile.read(n).decode("utf-8"))
        except Exception:
            return {}

    # --- routes ---
    def do_OPTIONS(self):
        self.send_response(204)
        self._cors()
        self.end_headers()

    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        p = u.path

        if p in ("/", "/index.html"):
            return self._file(DASHBOARD)
        if p.startswith("/assets/"):
            target = os.path.normpath(os.path.join(ASSETS, p[len("/assets/"):]))
            if target.startswith(ASSETS):
                return self._file(target)
            return self._json({"error": "forbidden"}, 403)

        if p == "/api/health":
            return self._json({"ok": True, "service": SERVICE})

        if p == "/api/netcheck":
            fresh = (q.get("fresh") or ["0"])[0] in ("1", "true")
            net = radar.net_check() if fresh else net_cached()
            return self._json(net)

        if p == "/api/config":
            git_ok = radar.run(["git", "--version"], timeout=10)[0] == 0
            view = radar.config_view()
            return self._json({
                "service": SERVICE,
                "git_ok": git_ok,
                "repos": len(_BY),
                "categories": len(_CATS),
                "fetched_at": json.load(open(os.path.join(ASSETS, "repos.json"), encoding="utf-8")).get("fetched_at", ""),
                "default_path": view["library_path"],
                "skill_dir": SKILL_DIR,
                "library": view,
            })

        if p == "/api/status":
            base = (q.get("path") or [radar.library_path()])[0] or radar.library_path()
            return self._json({"path": base, "cloned": status_map(base)})

        if p == "/api/task":
            tid = (q.get("id") or [""])[0]
            with TASKS_LOCK:
                t = TASKS.get(tid)
                if not t:
                    return self._json({"error": "任务不存在或已过期"}, 404)
                return self._json(dict(t))

        if p == "/api/ai-requests":
            reqs = read_ai_requests()
            return self._json({"count": len(reqs), "requests": reqs[-20:]})

        if p == "/api/local":
            base = (q.get("path") or [radar.library_path()])[0] or radar.library_path()
            return self._json(local_view(base))

        if p == "/api/repos":
            return self._json({"categories": _CATS})

        return self._json({"error": "not found"}, 404)

    def do_POST(self):
        p = urlparse(self.path).path
        body = self._body()

        if p == "/api/deploy":
            names = [n for n in (body.get("repos") or []) if n in _BY]
            if not names:
                return self._json({"error": "没有可拉取的项目"}, 400)
            net = net_cached()
            if not clone_possible(net):
                return self._json({"error": "连不上 GitHub，没法拉取", "hint": net["hint"],
                                   "kind": net["kind"], "net": net})
            base = body.get("path") or STATE["base"]
            STATE["base"] = base
            tid = new_task("deploy", len(names))
            print(f"[deploy] {len(names)} 个项目 -> {base}", flush=True)
            threading.Thread(target=deploy_worker, args=(tid, base, names), daemon=True).start()
            return self._json({"task_id": tid, "total": len(names)})

        if p == "/api/check-updates":
            names = [n for n in (body.get("repos") or []) if n in _BY]
            if not names:
                return self._json({"error": "没有可检查的项目"}, 400)
            base = body.get("path") or STATE["base"]
            tid = new_task("check", len(names))
            threading.Thread(target=check_worker, args=(tid, base, names), daemon=True).start()
            return self._json({"task_id": tid, "total": len(names)})

        if p == "/api/config":
            try:
                newp = radar.set_library_path(body.get("library_path") or "")
            except Exception as e:
                return self._json({"error": f"这个路径不能用：{e}"}, 400)
            STATE["base"] = newp
            print(f"[config] 保存位置 -> {newp}", flush=True)
            return self._json({"ok": True, "library": radar.config_view()})

        if p == "/api/pull-update":
            names = [n for n in (body.get("repos") or []) if n in _BY]
            if not names:
                return self._json({"error": "没有可更新的项目"}, 400)
            net = net_cached()
            if not clone_possible(net):
                return self._json({"error": "连不上 GitHub，没法更新", "hint": net["hint"],
                                   "kind": net["kind"], "net": net})
            base = body.get("path") or radar.library_path()
            tid = new_task("update", len(names))
            print(f"[update] {len(names)} 个项目", flush=True)
            threading.Thread(target=update_worker, args=(tid, base, names), daemon=True).start()
            return self._json({"task_id": tid, "total": len(names)})

        if p == "/api/delete":
            names = [n for n in (body.get("repos") or []) if n in _BY]
            if not names:
                return self._json({"error": "没有指定要删除的项目"}, 400)
            base = body.get("path") or radar.library_path()
            results = []
            for n in names:
                ok, msg = radar.safe_remove_repo(base, n)
                results.append({"name": n, "ok": ok, "msg": msg})
                print(f"  {'DEL' if ok else 'ERR'} {n} — {msg}", flush=True)
            return self._json({"ok": True, "results": results})

        if p == "/api/ai-request":
            name = body.get("full_name") or ""
            if not name:
                return self._json({"error": "缺少 full_name"}, 400)
            radar.record_ai(name, body.get("local_path") or radar.repo_dir(STATE["base"], name),
                            body.get("note") or "")
            return self._json({"ok": True, "pending": len(read_ai_requests())})

        if p == "/api/shutdown":
            self._json({"ok": True, "bye": True})
            threading.Thread(target=self.server.shutdown, daemon=True).start()
            return

        return self._json({"error": "not found"}, 404)


def write_pid():
    try:
        with open(PID_FILE, "w", encoding="utf-8") as f:
            f.write(json.dumps({"pid": os.getpid(), "port": STATE["port"]}))
    except Exception:
        pass


def clear_pid():
    try:
        if os.path.exists(PID_FILE):
            os.remove(PID_FILE)
    except Exception:
        pass


def main():
    port = DEFAULT_PORT
    base = None
    do_open = "--open" in sys.argv
    argv = sys.argv[1:]
    for i, a in enumerate(argv):
        if a == "--port" and i + 1 < len(argv):
            port = int(argv[i + 1])
        elif a == "--base" and i + 1 < len(argv):
            base = argv[i + 1]
    if base:
        STATE["base"] = base
    STATE["port"] = port

    load_data()
    try:
        httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    except OSError as e:
        print(f"[x] 端口 {port} 被占用：{e}\n    可能已经有一个实例在运行：http://127.0.0.1:{port}/", flush=True)
        return 2

    httpd.daemon_threads = True
    write_pid()
    url = f"http://127.0.0.1:{port}/"
    print("=" * 56, flush=True)
    print("  GitHub 开源雷达 · 本地服务已启动", flush=True)
    print(f"  看板地址: {url}", flush=True)
    print(f"  保存目录: {STATE['base']}", flush=True)
    print(f"  项目数量: {len(_BY)}   日志: {LOG_FILE}", flush=True)
    print("  关闭服务: 关掉这个窗口，或 Ctrl+C", flush=True)
    print("=" * 56, flush=True)

    if do_open and not os.environ.get("GR_NO_OPEN"):
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()

    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止。", flush=True)
    finally:
        clear_pid()
        httpd.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
