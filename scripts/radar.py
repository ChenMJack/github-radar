#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
GitHub 开源雷达 · 命令行工具
用法:
  python radar.py list                 列出所有项目（按分类）
  python radar.py search <关键词>       搜索项目
  python radar.py find <名称片段>       按项目名精确查找，输出 full_name
  python radar.py status               显示已拉取状态
  python radar.py pull <full_name>...  拉取项目（三级降级），如 python radar.py pull morluto/rea
  python radar.py local <full_name>    输出本地路径（供 AI 解析时读取）
"""
import json
import os
import sys
import subprocess

SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPOS_JSON = os.path.join(SKILL_DIR, "assets", "repos.json")
DESC_JSON = os.path.join(SKILL_DIR, "assets", "descriptions.json")
AI_QUEUE = os.path.join(SKILL_DIR, "assets", "ai_requests.jsonl")
CONFIG_JSON = os.path.join(SKILL_DIR, "assets", "config.json")
LEGACY_BASE = r"E:\GitHubRadar"          # 老版本硬编码路径，仅用于首次迁移
CLONE_TIMEOUT = 180   # 单次 clone 上限，没网时不必每个项目干等 5 分钟


# ---------------- 保存位置（可配置，给朋友用不必手填） ----------------
def pick_default_library():
    """挑一个合适的位置：优先非 C 盘、剩余空间最大的盘；没有就放用户目录。"""
    import shutil
    import string
    best = None
    for letter in string.ascii_uppercase[3:]:      # D: 之后
        root = f"{letter}:\\"
        if not os.path.exists(root):
            continue
        try:
            free = shutil.disk_usage(root).free
        except Exception:
            continue
        if free > (2 << 30) and (best is None or free > best[1]):
            best = (root, free)
    if best:
        return os.path.join(best[0], "GitHubRadar")
    return os.path.join(os.path.expanduser("~"), "GitHubRadar")


def load_config():
    if os.path.exists(CONFIG_JSON):
        try:
            with open(CONFIG_JSON, encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}
    return {}


def save_config(**kw):
    cfg = load_config()
    cfg.update({k: v for k, v in kw.items() if v is not None})
    os.makedirs(os.path.dirname(CONFIG_JSON), exist_ok=True)
    with open(CONFIG_JSON, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    return cfg


def library_path():
    """项目保存根目录：config.json → 老的 E:\\GitHubRadar（有内容就沿用）→ 自动挑一个。"""
    cfg = load_config()
    p = (cfg.get("library_path") or "").strip()
    if p:
        return os.path.normpath(p)
    if os.path.isdir(LEGACY_BASE):
        try:
            if any(os.scandir(LEGACY_BASE)):
                save_config(library_path=LEGACY_BASE, migrated_from="legacy")
                return LEGACY_BASE
        except Exception:
            pass
    return pick_default_library()


def set_library_path(path, create=True):
    """切换保存目录：校验可写、必要时创建，写进 config.json。"""
    path = os.path.normpath(os.path.abspath(os.path.expanduser((path or "").strip())))
    if not path or path in (os.sep, "C:\\"):
        raise ValueError("这个路径不能用作项目目录")
    if create:
        os.makedirs(path, exist_ok=True)
    probe = os.path.join(path, ".radar_write_test")
    with open(probe, "w", encoding="utf-8") as f:
        f.write("ok")
    os.remove(probe)
    save_config(library_path=path)
    return path


def disk_info(path=None):
    import shutil
    path = path or library_path()
    root = os.path.splitdrive(os.path.abspath(path))[0] + os.sep if os.name == "nt" else "/"
    if not os.path.exists(root):
        root = os.path.abspath(os.sep)
    try:
        u = shutil.disk_usage(root)
        return {"root": root, "total_gb": round(u.total / (1 << 30), 1),
                "free_gb": round(u.free / (1 << 30), 1),
                "used_pct": round(u.used / u.total * 100, 1)}
    except Exception:
        return {"root": root, "total_gb": 0, "free_gb": 0, "used_pct": 0}


def config_view():
    p = library_path()
    return {"library_path": p, "configured": bool(load_config().get("library_path")),
            "exists": os.path.isdir(p), "suggested": pick_default_library(),
            "disk": disk_info(p),
            "cloned": sum(1 for _ in os.scandir(p)) if os.path.isdir(p) else 0}


def repo_size(path, cap_entries=200000):
    """目录占用（字节）。大仓库会走很多文件，超过上限就返回已统计值。"""
    total = 0
    n = 0
    for root, dirs, files in os.walk(path):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(root, f))
            except Exception:
                pass
            n += 1
            if n > cap_entries:
                return total
    return total


def safe_remove_repo(base, full_name):
    """只允许删除 <base>/<owner>__<repo> 这一层的目录，别的一概拒绝。"""
    import shutil
    if "/" not in full_name:
        return False, "非法项目名"
    target = os.path.normpath(os.path.join(os.path.abspath(base), full_name.replace("/", "__")))
    parent = os.path.dirname(target)
    if parent != os.path.normpath(os.path.abspath(base)):
        return False, "拒绝删除：目标不在项目根目录下"
    if os.path.basename(target) != full_name.replace("/", "__"):
        return False, "拒绝删除：目录名不匹配"
    if not os.path.isdir(target):
        return False, "目录不存在"
    try:
        shutil.rmtree(target)
        return True, "已删除"
    except Exception as e:
        return False, f"删除失败：{e}"


def load():
    with open(REPOS_JSON, encoding="utf-8") as f:
        data = json.load(f)
    descs = {}
    if os.path.exists(DESC_JSON):
        with open(DESC_JSON, encoding="utf-8") as f:
            descs = json.load(f)
    by = {}

    def add(r, cat_name):
        ex = descs.get(r["full_name"], {})
        by[r["full_name"]] = {**r, **ex, "cat": cat_name}

    for c in data.get("categories", []):
        for r in c.get("repos", []):
            add(r, c["name"])
    # 时间维度榜单里的项目也要能拉取/解析
    for b in data.get("boards", []):
        for c in (b.get("categories") or []):
            for r in c.get("repos", []):
                add(r, c["name"])
        for r in (b.get("repos") or []):
            add(r, b["name"])
    return data.get("categories", []), by


def run(cmd, timeout=120):
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                           encoding="utf-8", errors="replace",
                           creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
        return p.returncode, (p.stdout or "").strip(), (p.stderr or "").strip()
    except subprocess.TimeoutExpired:
        return -1, "", "超时"
    except FileNotFoundError:
        return -1, "", "未找到命令"


def repo_dir(base, full_name):
    owner, name = full_name.split("/", 1)
    return os.path.join(base, f"{owner}__{name}")


def clean(target):
    import shutil
    if os.path.isdir(target):
        try:
            shutil.rmtree(target)
        except Exception:
            pass


def fix_git_ssl():
    code, out, _ = run(["git", "config", "--global", "--get", "http.sslBackend"], timeout=10)
    if code == 0 and "schannel" in out.lower():
        run(["git", "config", "--global", "--unset", "http.sslBackend"], timeout=10)
        return True
    return False


def has_code(target):
    """目录里是否有实际代码文件（排除 .git）。"""
    for root, dirs, files in os.walk(target):
        if ".git" in dirs:
            dirs.remove(".git")
        if files:
            return True
    return False


def is_valid_repo(target):
    """验证项目是否已落地：有 git 有效提交，或有 zip 标记且目录下有代码。"""
    if not os.path.isdir(target):
        return False
    code, out, _ = run(["git", "-C", target, "rev-parse", "HEAD"], timeout=15)
    if code == 0 and out.strip():
        return True
    if os.path.exists(os.path.join(target, ".radar_zip")):
        return has_code(target)
    return False


def pull(base, full_name, by):
    target = repo_dir(base, full_name)
    if is_valid_repo(target):
        return True, "已存在，跳过", target
    if os.path.isdir(target):
        clean(target)  # 清掉之前失败留下的坏目录
    info = by.get(full_name, {})
    clone_url = info.get("clone_url") or f"https://github.com/{full_name}.git"
    os.makedirs(os.path.dirname(target), exist_ok=True)

    code, out, err = run(["git", "clone", "--depth=1", clone_url, target], timeout=CLONE_TIMEOUT)
    if code == 0 and is_valid_repo(target):
        return True, "完成（git clone）", target
    raw = (err or out)[-200:] or "克隆后校验未通过"
    clean(target)

    code2, out2, err2 = run(["git", "-c", "http.sslBackend=openssl", "clone", "--depth=1",
                             clone_url, target], timeout=CLONE_TIMEOUT)
    if code2 == 0 and is_valid_repo(target):
        return True, "完成（openssl 后端）", target
    raw = (err2 or out2)[-200:] or "openssl 克隆后校验未通过"
    clean(target)

    try:
        import tempfile, zipfile
        tmpzip = os.path.join(tempfile.gettempdir(), "gr_" + full_name.replace("/", "_") + ".zip")
        owner, repo = full_name.split("/", 1)
        ok, branch = False, "main"
        for br in ("main", "master"):
            zurl = f"https://github.com/{owner}/{repo}/archive/refs/heads/{br}.zip"
            zc, _, _ = run(["curl", "-sL", "--max-time", "180", "-o", tmpzip, zurl], timeout=200)
            if zc == 0 and os.path.exists(tmpzip) and os.path.getsize(tmpzip) > 1000:
                ok, branch = True, br
                break
        if ok:
            with zipfile.ZipFile(tmpzip) as zf:
                zf.extractall(os.path.dirname(target))
            extracted = os.path.join(os.path.dirname(target), f"{repo}-{branch}")
            if os.path.isdir(extracted):
                clean(target)
                os.rename(extracted, target)
            os.remove(tmpzip)
            has_files = False
            for root, dirs, files in os.walk(target):
                if files:
                    has_files = True
                    break
            if has_files:
                with open(os.path.join(target, ".radar_zip"), "w") as f:
                    f.write("source: zip download\n")
                return True, "完成（curl 下载 zip，无 git 历史，不能 pull 更新）", target
            raw = "zip 解压后无文件"
    except Exception as e:
        raw += f" | zip兜底失败: {str(e)[:80]}"
    clean(target)
    kind, hint = explain_error(raw)
    detail = f"{kind}" if kind != "unknown" else "失败"
    msg = f"克隆失败（{detail}）：{raw or '无输出'}" + (f" —— {hint}" if hint else "")
    return False, msg, target


def record_ai(full_name, local_path, note):
    with open(AI_QUEUE, "a", encoding="utf-8") as f:
        f.write(json.dumps({"full_name": full_name, "local_path": local_path, "note": note},
                           ensure_ascii=False) + "\n")


def read_ai():
    if not os.path.exists(AI_QUEUE):
        return []
    out = []
    with open(AI_QUEUE, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                out.append(json.loads(line))
            except Exception:
                pass
    return out


# ---------------- 网络自检与失败诊断 ----------------
NET_TARGETS = [
    ("api", "https://api.github.com/rate_limit", "GitHub API"),
    ("web", "https://github.com", "GitHub 网页"),
    ("codeload", "https://codeload.github.com", "仓库下载"),
]

HINT_BLOCKED = ("连不上 GitHub，大概率是被墙了（或加速器没开/没生效）。"
                "请先打开加速器、梯子或学术资源加速，再点重试。")
HINT_PROXY = "本机代理配置挡住了请求（Proxy CONNECT aborted）。请检查加速器的系统代理设置，或先在加速器里把 GitHub 加进规则。"
HINT_TLS = "TLS 握手被中断（schannel/SSL 报错）。常见于加速器只代理了部分域名，或公司网络做了证书拦截。换个加速节点再试。"
HINT_DNS = "域名解析失败或被污染（DNS 错误）。把 DNS 换成 223.5.5.5 / 8.8.8.8，或开启加速器的 DNS 接管后再试。"
HINT_TIMEOUT = "请求超时，GitHub 完全没回应。通常是没开加速器，或节点不可用。"
HINT_RATE = "GitHub API 触发限流（未认证每小时 60 次）。等一会儿再刷新榜单；拉取项目本身不受此限制。"


def explain_error(raw):
    """把 git/curl/urllib 的原始错误翻译成人话 + 建议，返回 (kind, hint)。"""
    low = (raw or "").lower()
    if "proxy connect aborted" in low or "proxy" in low and "abort" in low:
        return "proxy", HINT_PROXY
    if "schannel" in low or "tls" in low or "ssl" in low:
        return "tls", HINT_TLS
    if "could not resolve" in low or "getaddrinfo" in low or "name or service not known" in low:
        return "dns", HINT_DNS
    if "timed out" in low or "timeout" in low:
        return "timeout", HINT_TIMEOUT
    if "403" in low and ("rate" in low or "limit" in low):
        return "rate", HINT_RATE
    if "connection reset" in low or "empty reply" in low or "connection refused" in low:
        return "blocked", HINT_BLOCKED
    return "unknown", ""


def net_check(timeout=8):
    """快速探测 GitHub 是否可用。返回 {ok, elapsed_ms, results[], hint, kind}。"""
    import time
    import urllib.request
    results = []
    t0 = time.time()
    for key, url, label in NET_TARGETS:
        t = time.time()
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "github-radar-netcheck"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                code = r.status
            results.append({"key": key, "label": label, "ok": 200 <= code < 400,
                            "ms": int((time.time() - t) * 1000), "error": ""})
        except Exception as e:
            msg = f"{type(e).__name__}: {e}"
            results.append({"key": key, "label": label, "ok": False,
                            "ms": int((time.time() - t) * 1000), "error": msg[:160]})
    ok = all(r["ok"] for r in results)
    kind, hint = ("ok", "")
    if not ok:
        first_err = next((r["error"] for r in results if not r["ok"]), "")
        kind, hint = explain_error(first_err)
        if kind == "unknown":
            kind, hint = "blocked", HINT_BLOCKED
        if not all(r["ok"] for r in results):
            hint += " （部分域名不通也会导致拉取失败，建议先在加速器里确认 github.com / api.github.com / codeload.github.com 都走代理）"
    return {"ok": ok, "elapsed_ms": int((time.time() - t0) * 1000),
            "results": results, "kind": kind, "hint": hint}


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return
    cmd = sys.argv[1]
    cats, by = load()
    base = library_path()

    if cmd == "list":
        for c in cats:
            print(f"\n=== {c['name']} ===")
            for r in c["repos"]:
                mark = "✓" if is_valid_repo(repo_dir(base, r["full_name"])) else " "
                print(f"  [{mark}] {r['full_name']}  ★{r['stars']}  {r.get('note','')[:40]}")

    elif cmd == "search":
        kw = " ".join(sys.argv[2:]).lower()
        for n, r in by.items():
            hay = (n + " " + r.get("note", "") + " " + r.get("desc", "") + " " + r["cat"]).lower()
            if kw in hay:
                print(f"{n}  ★{r['stars']}  [{r['cat']}]  {r.get('note','')}")

    elif cmd == "find":
        frag = " ".join(sys.argv[2:]).lower()
        hits = [n for n in by if frag in n.lower()]
        for n in hits:
            print(n)
        if not hits:
            print("(无匹配)")

    elif cmd == "status":
        for n in by:
            p = repo_dir(base, n)
            if is_valid_repo(p):
                tag = " (zip)" if os.path.exists(os.path.join(p, ".radar_zip")) else ""
                print(f"✓ {n} -> {p}{tag}")

    elif cmd == "config":
        if len(sys.argv) > 2:
            newp = set_library_path(sys.argv[2])
            print(f"保存位置已改为: {newp}")
            print(json.dumps(config_view(), ensure_ascii=False, indent=2))
        else:
            print(json.dumps(config_view(), ensure_ascii=False, indent=2))

    elif cmd == "net":
        nc = net_check()
        print(json.dumps(nc, ensure_ascii=False, indent=2))
        if nc["ok"]:
            print(f"[✓] GitHub 可达（{nc['elapsed_ms']}ms）")
        else:
            print(f"[x] {nc['hint']}")
        return

    elif cmd == "pull":
        names = sys.argv[2:]
        if not names:
            print("用法: python radar.py pull <full_name>...  例如 python radar.py pull morluto/rea")
            return
        nc = net_check()
        reachable = {r["key"]: r["ok"] for r in nc["results"]}
        if not (reachable.get("web") or reachable.get("codeload")):
            print(json.dumps(nc, ensure_ascii=False, indent=2))
            print(f"[x] 已中止：{nc['hint']}")
            print("    网络通了再执行：python scripts/radar.py pull <项目>")
            return
        if not nc["ok"]:
            print(f"[!] 部分域名不通（{', '.join(k for k, v in reachable.items() if not v)}），仍尝试拉取")
        fixed = fix_git_ssl()
        if fixed:
            print("[修复] 已清除全局 schannel 配置（它会导致握手失败）")
        for n in names:
            exact = n if n in by else None
            if not exact:
                hits = [x for x in by if x.lower().endswith("/" + n.lower()) or n.lower() in x.lower()]
                if len(hits) == 1:
                    exact = hits[0]
                elif len(hits) > 1:
                    print(f"? {n} 匹配多个: {', '.join(hits[:5])} —— 请用完整名称")
                    continue
            if not exact:
                print(f"? 未找到项目: {n}（可先 python radar.py find {n}）")
                continue
            ok, msg, target = pull(base, exact, by)
            print(f"{'✓' if ok else '✗'} {exact} — {msg}" + (f" -> {target}" if ok else ""))

    elif cmd == "local":
        n = sys.argv[2] if len(sys.argv) > 2 else ""
        if not n or n not in by:
            hits = [x for x in by if n.lower() in x.lower()]
            if len(hits) == 1:
                n = hits[0]
            else:
                print("请给出明确的项目名，例如 morluto/rea")
                return
        p = repo_dir(base, n)
        print(json.dumps({"full_name": n, "local_path": p,
                          "exists": is_valid_repo(p),
                          "source": "zip" if os.path.exists(os.path.join(p, ".radar_zip")) else "git",
                          "html_url": by[n]["html_url"], "note": by[n].get("note", "")},
                         ensure_ascii=False))

    elif cmd == "ai-record":
        n = sys.argv[2] if len(sys.argv) > 2 else ""
        if n in by:
            record_ai(n, repo_dir(base, n), by[n].get("note", ""))
            print(f"已记录 AI 解析请求: {n}")
        else:
            print("未找到项目")

    elif cmd == "requests":
        reqs = read_ai()
        if not reqs:
            print("(解析队列为空)")
        for r in reqs[-20:]:
            exists = "✓" if is_valid_repo(r.get("local_path", "")) else "✗"
            print(f"[{exists}] {r.get('full_name','?')}  ->  {r.get('local_path','')}")

    elif cmd == "serve":
        # 快捷方式：交给 serve.py
        os.execv(sys.executable, [sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), "serve.py")] + sys.argv[2:])

    else:
        print("未知命令:", cmd)
        print(__doc__)


if __name__ == "__main__":
    main()
