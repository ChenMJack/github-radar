#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
刷新 GitHub 雷达榜单数据。

用法:
  python refresh.py             联网抓取（用 curl，Bash 工具里可用）后重建看板
  python refresh.py --assemble  不联网，只从 assets/raw/*.json 汇总（推荐，见 SKILL.md 坑 3.1）

产出:
  assets/repos.json            分类总榜 + boards（年度/本月/本周/近期活跃/飙升）
  assets/history/<date>.json   每次刷新的 star 快照，用于算「飙升」增量
  assets/radar-dashboard.html  把上述数据注入看板
"""
import json
import os
import subprocess
import time
import urllib.parse
from datetime import datetime, timedelta, timezone

SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASSETS = os.path.join(SKILL_DIR, "assets")
RAW = os.path.join(ASSETS, "raw")
HIST = os.path.join(ASSETS, "history")
REPOS_JSON = os.path.join(ASSETS, "repos.json")
DESC_JSON = os.path.join(ASSETS, "descriptions.json")
DASH = os.path.join(ASSETS, "radar-dashboard.html")
API = "https://api.github.com/search/repositories"

CATS = [
    {"id":"ai","name":"AI 与智能体","icon":"AI","color":"#7F77DD","desc":"大模型、Agent、MCP、RAG、AI 编程与生成式工具",
     "queries":["topic:ai stars:>20000","topic:ai-agent stars:>3000"]},
    {"id":"devtools","name":"编程效率","icon":"DEV","color":"#378ADD","desc":"编辑器、终端、CLI、Git 工具、构建与调试",
     "queries":["topic:developer-tools stars:>5000","topic:terminal stars:>5000"]},
    {"id":"frontend","name":"前端与界面","icon":"UI","color":"#D4537E","desc":"UI 组件库、CSS 框架、图标、动效与设计系统",
     "queries":["topic:ui-components stars:>5000","topic:design-system stars:>4000"]},
    {"id":"backend","name":"后端与数据","icon":"DATA","color":"#1D9E75","desc":"数据库、API、缓存、消息队列与数据处理",
     "queries":["topic:database stars:>5000","topic:data-visualization stars:>4000"]},
    {"id":"devops","name":"部署与运维","icon":"OPS","color":"#BA7517","desc":"Docker、K8s、CI/CD、监控与自托管方案",
     "queries":["topic:devops stars:>5000","topic:self-hosted stars:>4000"]},
    {"id":"security","name":"安全与隐私","icon":"SEC","color":"#A32D2D","desc":"密码管理、加密、网络安全与隐私保护工具",
     "queries":["topic:security stars:>5000","topic:password-manager stars:>2000"]},
    {"id":"knowledge","name":"知识与效率","icon":"LIFE","color":"#0F6E56","desc":"笔记、知识库、RSS、自动化与下载工具",
     "queries":["topic:productivity stars:>5000","topic:note-taking stars:>3000"]},
    {"id":"creative","name":"创意与多媒体","icon":"MAKE","color":"#993556","desc":"绘图、视频、音频、3D 与创意生成工具",
     "queries":["topic:image-generation stars:>4000","topic:3d stars:>4000"]},
    {"id":"learning","name":"学习资源","icon":"LEARN","color":"#534AB7","desc":"Awesome 列表、教程、面试题库与电子书",
     "queries":["topic:awesome-list stars:>10000","topic:tutorial stars:>5000"]},
]
PER_CAT = 12

# 时间维度榜单：每个只发一条全局查询（按 star 排），不按 9 类拆分
TIME_BOARDS = [
    {"id":"year","name":"年度热门","sub":"近 365 天新建、star 最高","color":"#534AB7",
     "field":"created","days":365,"min_stars":800,"per":24},
    {"id":"month","name":"本月热门","sub":"近 30 天新建、star 最高","color":"#D4537E",
     "field":"created","days":30,"min_stars":200,"per":24},
    {"id":"week","name":"本周热门","sub":"近 7 天新建（新项目 star 天然少）","color":"#1D9E75",
     "field":"created","days":7,"min_stars":50,"per":24},
    {"id":"active","name":"近期活跃","sub":"近 7 天有推送的高星项目","color":"#BA7517",
     "field":"pushed","days":7,"min_stars":20000,"per":20},
]
RISING_PER = 24
HISTORY_KEEP_DAYS = 14


def parse_items(items):
    return [{
        "full_name": it["full_name"], "html_url": it["html_url"], "clone_url": it["clone_url"],
        "description": it.get("description") or "", "stars": it["stargazers_count"],
        "forks": it["forks_count"], "language": it.get("language") or "—",
        "topics": (it.get("topics") or [])[:6], "created_at": it["created_at"][:10],
        "pushed_at": it["pushed_at"][:10],
        "license": (it.get("license") or {}).get("spdx_id") if it.get("license") else None,
        "open_issues": it.get("open_issues_count", 0),
    } for it in items]


def curl_fetch(query, per_page=15):
    params = urllib.parse.urlencode({"q": query, "sort": "stars", "order": "desc", "per_page": per_page})
    url = f"{API}?{params}"
    for attempt in range(3):
        try:
            p = subprocess.run(["curl", "-s", "--max-time", "30", url],
                               capture_output=True, text=True, timeout=40)
            data = json.loads(p.stdout)
            if "items" not in data:
                raise ValueError(data.get("message", "no items"))
            return parse_items(data["items"])
        except Exception as e:
            print(f"    重试 {attempt+1}: {str(e)[:60]}", flush=True)
            time.sleep(8)
    return []


def drop_suspect(items):
    """剔除疑似刷星仓库：star 上千但 fork 极少（正常热门项目 fork/star 约 3%~20%）。
    2026-12-01 实测：本周榜里 12 个 windows-* 仓库 star 1700~2150、fork 0~2、
    同一分钟创建，描述模板化，属于典型刷星农场；全库 162 个项目验证零误伤。"""
    keep, dropped = [], []
    for r in items:
        st, fk = r.get("stars", 0), r.get("forks", 0)
        if st >= 500 and fk <= max(2, st * 0.005):
            dropped.append(r["full_name"])
        else:
            keep.append(r)
    return keep, dropped


def time_query(board):
    day = (datetime.now(timezone.utc) - timedelta(days=board["days"])).strftime("%Y-%m-%d")
    return f"{board.get('field','created')}:>={day} stars:>{board['min_stars']}"


def load_raw():
    """从 assets/raw/ 读取已抓取的响应（由 Bash 侧 curl 抓取）。"""
    out, missing = {}, []
    for cat in CATS:
        for i, _q in enumerate(cat["queries"]):
            path = os.path.join(RAW, f"{cat['id']}_{i}.json")
            if not os.path.exists(path):
                missing.append(f"{cat['id']}_{i}")
                continue
            try:
                with open(path, encoding="utf-8") as f:
                    out[("cat", cat["id"], i)] = parse_items(json.load(f)["items"])
            except Exception as e:
                missing.append(f"{cat['id']}_{i}({str(e)[:20]})")
    for b in TIME_BOARDS:
        path = os.path.join(RAW, f"tb_{b['id']}.json")
        if not os.path.exists(path):
            missing.append(f"tb_{b['id']}")
            continue
        try:
            with open(path, encoding="utf-8") as f:
                out[("board", b["id"], 0)] = parse_items(json.load(f)["items"])
        except Exception as e:
            missing.append(f"tb_{b['id']}({str(e)[:20]})")
    if missing:
        print(f"  !! 缺失/损坏的原始数据: {', '.join(missing)}", flush=True)
    return out


# ---------------- 历史快照与飙升榜 ----------------
def snapshot_path(day):
    return os.path.join(HIST, f"{day}.json")


def build_snapshot(pool):
    return {"at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
            "repos": {name: r for name, r in pool.items()}}


def save_snapshot(snap):
    os.makedirs(HIST, exist_ok=True)
    day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    with open(snapshot_path(day), "w", encoding="utf-8") as f:
        json.dump(snap, f, ensure_ascii=False, separators=(",", ":"))
    files = sorted(f for f in os.listdir(HIST) if f.endswith(".json"))
    for old in files[:-HISTORY_KEEP_DAYS]:
        try:
            os.remove(os.path.join(HIST, old))
        except Exception:
            pass
    return snapshot_path(day)


def previous_snapshot():
    """取最近一次「不是今天」的快照，这样当天重复刷新也能算出增量。"""
    if not os.path.isdir(HIST):
        return None, None
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    files = [f for f in sorted(os.listdir(HIST)) if f.endswith(".json") and f[:-5] != today]
    if not files:
        return None, None
    prev = files[-1]
    try:
        with open(os.path.join(HIST, prev), encoding="utf-8") as f:
            return prev[:-5], json.load(f)
    except Exception:
        return None, None


def build_rising(pool, prev_day, prev):
    if not prev:
        return [], "首次运行还没有历史快照，等下次刷新（或明天）就能算出真实涨幅。"
    prev_repos = prev.get("repos", {})
    rows = []
    for name, r in pool.items():
        before = prev_repos.get(name)
        if not before:
            continue
        delta = r["stars"] - before.get("stars", 0)
        if delta > 0:
            rows.append({**r, "delta": delta, "prev_stars": before.get("stars", 0)})
    rows.sort(key=lambda x: x["delta"], reverse=True)
    note = f"对比上次快照（{prev_day}）的 star 增量；只统计两次都在榜上的项目。"
    return rows[:RISING_PER], note


def main():
    os.makedirs(RAW, exist_ok=True)
    assemble_only = "--assemble" in os.sys.argv
    raw = {}
    if assemble_only:
        print("从 assets/raw/ 汇总（不联网）...", flush=True)
        raw = load_raw()
    else:
        print("抓取 GitHub 榜单（9 类 × 2 + 4 个时间榜）...", flush=True)

    result = {"fetched_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
              "categories": [], "boards": []}
    pool = {}

    for cat in CATS:
        print(f"  [{cat['name']}]", flush=True)
        cat_pool = {}
        for i, q in enumerate(cat["queries"]):
            items = raw.get(("cat", cat["id"], i), []) if assemble_only else curl_fetch(q)
            if not assemble_only:
                time.sleep(6.5)
            for it in items:
                cat_pool[it["full_name"]] = it
                pool[it["full_name"]] = it
        ranked = sorted(cat_pool.values(), key=lambda x: x["stars"], reverse=True)[:PER_CAT]
        if not ranked and assemble_only:
            print("    !! 该分类无数据，保留旧数据以免写空", flush=True)
            try:
                old = json.load(open(REPOS_JSON, encoding="utf-8"))
                oldc = next((c for c in old["categories"] if c["id"] == cat["id"]), None)
                if oldc:
                    result["categories"].append(oldc)
                    for r in oldc["repos"]:
                        pool.setdefault(r["full_name"], r)
                    continue
            except Exception:
                pass
        result["categories"].append({**{k: cat[k] for k in ("id", "name", "icon", "color", "desc")},
                                     "repos": ranked})
        print(f"    -> {len(ranked)} 个", flush=True)

    # 时间维度榜单
    flat_boards = []
    for b in TIME_BOARDS:
        items = raw.get(("board", b["id"], 0), []) if assemble_only else curl_fetch(time_query(b), b["per"])
        if not assemble_only:
            time.sleep(6.5)
        items = sorted(items, key=lambda x: x["stars"], reverse=True)
        items, suspects = drop_suspect(items)
        if suspects:
            print(f"    !! 剔除 {len(suspects)} 个疑似刷星仓库: {', '.join(suspects[:4])}", flush=True)
        items = items[:b["per"]]
        if not items and assemble_only:
            print(f"    !! {b['name']} 无新数据，沿用上一次结果", flush=True)
            try:
                old = json.load(open(REPOS_JSON, encoding="utf-8"))
                ob = next((x for x in old.get("boards", []) if x["id"] == b["id"]), None)
                if ob:
                    items = ob.get("repos", [])
                    flat_boards.append(ob)
                    for it in items:
                        pool.setdefault(it["full_name"], it)
                    continue
            except Exception:
                pass
        for it in items:
            pool.setdefault(it["full_name"], it)
        print(f"  [{b['name']}] {time_query(b)} -> {len(items)} 个", flush=True)
        note = f"已剔除 {len(suspects)} 个疑似刷星仓库（fork/star 比异常）" if suspects else ""
        flat_boards.append({"id": b["id"], "name": b["name"], "sub": b["sub"], "color": b["color"],
                            "kind": "flat", "query": time_query(b), "note": note, "repos": items})

    # 历史快照 + 飙升
    prev_day, prev = previous_snapshot() if assemble_only else previous_snapshot()
    rising, rising_note = build_rising(pool, prev_day, prev)
    print(f"  [飙升] 对比 {prev_day or '无历史'} -> {len(rising)} 个", flush=True)
    flat_boards.append({"id": "rising", "name": "飙升", "sub": "两次快照之间的 star 增量",
                        "color": "#A32D2D", "kind": "flat", "note": rising_note, "repos": rising})

    result["boards"] = [
        {"id": "all", "name": "总榜", "sub": "9 个用途分类 · 全时段 star 最高",
         "color": "#378ADD", "kind": "categories", "categories": result["categories"]},
        *flat_boards,
    ]
    result["history_note"] = f"最近快照 {prev_day}" if prev_day else "暂无历史快照"

    with open(REPOS_JSON, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    print(f"数据已写入 {REPOS_JSON}", flush=True)

    # 写本次快照（用于下次算飙升）
    save_snapshot(build_snapshot(pool))

    descs = {}
    if os.path.exists(DESC_JSON):
        with open(DESC_JSON, encoding="utf-8") as f:
            descs = json.load(f)
    all_names = {r["full_name"] for b in result["boards"]
                 for r in (b.get("repos") or [])}
    for c in result["categories"]:
        for r in c["repos"]:
            all_names.add(r["full_name"])
    missing = [n for n in all_names if n not in descs]
    print(f"缺中文介绍的项目: {len(missing)} 个" + (" -> " + ", ".join(sorted(missing)[:6]) if missing else ""), flush=True)

    # 重建看板：把新数据 + 现有介绍注入 HTML 模板
    if os.path.exists(DASH):
        with open(DASH, encoding="utf-8") as f:
            html = f.read()
        for b in result["boards"]:
            for c in (b.get("categories") or []):
                for r in c["repos"]:
                    ex = descs.get(r["full_name"], {})
                    r["note"], r["scene"], r["quick"] = ex.get("note", ""), ex.get("scene", ""), ex.get("quick", "")
            for r in (b.get("repos") or []):
                ex = descs.get(r["full_name"], {})
                r["note"], r["scene"], r["quick"] = ex.get("note", ""), ex.get("scene", ""), ex.get("quick", "")
        import re
        payload = json.dumps(result, ensure_ascii=False, separators=(",", ":"))
        new_html = re.sub(r"const DATA = \{.*?\};\n", lambda m: "const DATA = " + payload + ";\n",
                          html, count=1, flags=re.S)
        with open(DASH, "w", encoding="utf-8") as f:
            f.write(new_html)
        print(f"看板已更新: {DASH} ({len(payload)//1024} KB 数据)", flush=True)


if __name__ == "__main__":
    main()
