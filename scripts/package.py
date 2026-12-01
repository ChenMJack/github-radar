#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
把「GitHub 开源雷达」打包成可以直接发给别人的 zip。

用法:
  python scripts/package.py            生成 dist/github-radar-skill-<日期>.zip
  python scripts/package.py --out D:\\x.zip

原则: 只带运行必需的文件；本机数据（保存路径配置、历史快照、抓取缓存、日志、解析队列）一律不带，
      否则对方打开会指向你电脑上的目录。
"""
import os
import sys
import zipfile
import io
from datetime import datetime

SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIST = os.path.join(SKILL_DIR, "dist")

# 整目录带走的
INCLUDE_DIRS = ["scripts", "references", "assets"]
# 单文件带走的
INCLUDE_FILES = ["SKILL.md", "README.md", "LICENSE", "start.bat", "stop.bat"]
# assets 下只留这三个（数据 + 介绍 + 看板）
ASSET_KEEP = {"repos.json", "descriptions.json", "radar-dashboard.html"}
# 任何层级都跳过
SKIP_DIRS = {"__pycache__", ".git", "dist", "history", "raw", "backup"}
SKIP_FILES = {"config.json", "server.log", ".server.pid", "ai_requests.jsonl", "package.py"}

READ_ME = """GitHub 开源雷达 · 使用说明
====================================

这是什么
--------
一个看 GitHub 热门开源项目的本地小工具：
· 6 个榜单：总榜（9 类用途）、年度 / 本月 / 本周热门、近期活跃、飙升
· 每个项目一句中文简介，能一键 git clone 到你自己的文件夹
· 能检查更新、一键更新、看磁盘占用、删除本地项目

【最快的用法：不用装任何东西，只用一个网页】
--------------------------------------------
1. 电脑上要有 Python 3.8 以上（Windows 装 Python 时记得勾 "Add python.exe to PATH"）
2. 双击 start.bat
3. 浏览器会自动打开 http://127.0.0.1:8765/
4. 第一次会让你选一个文件夹存项目（建议非 C 盘、空间大的盘），点「就用这里」即可
5. 关掉那个黑窗口 = 停止服务；下次再双击 start.bat 就行

页面顶部绿点表示「本地服务已连接」。要是红了，点它按提示操作。

【连不上 GitHub / 拉取一直失败】
--------------------------------
国内直连 github.com 基本不通，需要开加速器（梯子 / 学术资源加速）。
开了之后再点页面上的「网络」胶囊重新检测，绿了就能拉。
页面在拉取前会自动检测，不通会直接告诉你原因，不会让你干等。

【想让 AI 助手帮你操作（可选）】
--------------------------------
这个文件夹同时是一个「技能包」：SKILL.md 是给 AI 的说明书，scripts/*.py 是它能调用的命令。

· WorkBuddy：把整个 github-radar 文件夹放到
    C:\\Users\\<你的用户名>\\.workbuddy\\skills\\github-radar\\
  （项目级放 <项目>\\.workbuddy\\skills\\github-radar\\）
  重开对话后对它说「用 github-radar 拉一下 xxx」即可。

· Claude Code：放到
    C:\\Users\\<你的用户名>\\.claude\\skills\\github-radar\\
  （或项目里 .claude\\skills\\github-radar\\），重启 Claude Code 后它会自动发现。

· 其它客户端（Codex / Cursor / Cline 等）：
  如果它的规则文件是 AGENTS.md 或 .cursor/rules，直接把 SKILL.md 的内容贴进去，
  并把里面的 `<技能目录>` 换成实际路径即可。
  它不支持技能也没关系 —— 双击 start.bat 用网页，功能一模一样。

【为什么不用 agent 也能用】
--------------------------
拉取、更新、删除这些活都在本地 Python 里完成，网页只是操作界面。
AI 助手只是「帮你说一句话」的加速器，不装它也完全不影响使用。

【常见问题】
------------
· 双击 start.bat 一闪而过：没装 Python，或装的时候没勾 PATH。装一个 Python 3.8+ 再来。
· 端口 8765 被占用：说明已经开着一个了，直接用浏览器访问 http://127.0.0.1:8765/
· 想换项目保存位置：页面工具栏「保存位置」随时能改，已拉下来的文件不会动。
· 项目太占空间：工具栏「本地项目」能看到每个项目多大，可单个或批量删除。
· 杀毒软件报 Python 联网：是 git clone 在拉 GitHub，属正常行为。

【卸载】
------
删掉这个文件夹就干净了；已拉取的项目在你当初选的那个目录里，自己决定留不留。
"""


def collect():
    """返回 [(绝对路径, zip 内相对路径)]。"""
    items = []
    for f in INCLUDE_FILES:
        p = os.path.join(SKILL_DIR, f)
        if os.path.exists(p):
            items.append((p, f))
    for d in INCLUDE_DIRS:
        root = os.path.join(SKILL_DIR, d)
        if not os.path.isdir(root):
            continue
        for dp, dns, fns in os.walk(root):
            dns[:] = [x for x in dns if x not in SKIP_DIRS]
            for fn in fns:
                if fn in SKIP_FILES or fn.endswith(".pyc"):
                    continue
                full = os.path.join(dp, fn)
                rel = os.path.relpath(full, SKILL_DIR).replace("\\", "/")
                if d.startswith("assets") and rel.count("/") == 1 and fn not in ASSET_KEEP:
                    continue
                items.append((full, rel))
    return items


def verify(items):
    must = {"SKILL.md", "scripts/server.py", "scripts/radar.py", "scripts/refresh.py",
            "assets/repos.json", "assets/radar-dashboard.html"}
    got = {rel for _p, rel in items}
    missing = must - got
    if missing:
        raise SystemExit("打包缺文件：" + ", ".join(sorted(missing)))
    if any(rel.endswith("config.json") for _p, rel in items):
        raise SystemExit("不该把 config.json 打进包里（含本机路径）")
    return got


def main():
    out = None
    argv = sys.argv[1:]
    for i, a in enumerate(argv):
        if a == "--out" and i + 1 < len(argv):
            out = argv[i + 1]
    os.makedirs(DIST, exist_ok=True)
    out = out or os.path.join(DIST, f"github-radar-skill-{datetime.now():%Y%m%d}.zip")

    items = collect()
    got = verify(items)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for full, rel in items:
            z.write(full, "github-radar/" + rel)
        z.writestr("github-radar/使用说明.txt", "\ufeff" + READ_ME)

    size = os.path.getsize(out)
    print(f"已生成: {out}")
    print(f"大小: {size/1024:.0f} KB，{len(items)+1} 个文件")
    print("包含:")
    for rel in sorted(got):
        print("  ", rel)
    print("已排除: config.json（保存路径）、history/（快照）、raw/（抓取缓存）、backup/、server.log、ai_requests.jsonl")
    print(f"\n发给对方后，让他解压得到一个 github-radar 文件夹，双击其中的 start.bat 即可。")


if __name__ == "__main__":
    main()
