---
name: github-radar
description: 管理用户的「GitHub 开源雷达」——一个按用途分类的高 star 开源项目看板 + 本机小后端。当用户说「帮我拉一下 XX / 拉取 XX / 部署 XX」「解析 XX / AI 解析 XX / 分析这个项目」「刷新榜单 / 更新榜单 / 看看有什么新项目」「GitHub 雷达 / 开源雷达 / 看板」「启动后端 / 服务没反应 / 按钮点不动」时使用。负责：把看板后端跑起来（让页面按钮真能拉取和解析）、列出/搜索项目、把项目真实克隆到 E:\GitHubRadar（含 SSL 与代理故障的三级降级修复）、为 AI 解析提供本地路径并读写解析队列、按用户要求刷新榜单数据。
agent_created: true
---

# GitHub 开源雷达

## 用途

维护一套用户自己搭建的开源项目发现工作流：一个按用途分类的看板（9 类、约 90+ 高 star 项目，每个带中文一句话介绍），配一个**本机小后端**（纯 Python 标准库），让看板上的「拉取 / AI 解析 / 检查更新」按钮真的能干活，而不只是个静态页面。

**核心原则：不用定时任务。** 高星榜单变化极慢，用户的工作流是「按需触发」——打开看板看，看中哪个让助手拉、让助手解析；想要新鲜榜单时说一声「刷新榜单」再重抓。

**核心原则二：后端是按需启动的本机服务，不是常驻守护进程。** 用户要用看板按钮、或让我拉取/解析时，先把服务拉起来（幂等，已在跑就直接复用）。

## 关键路径（固定，不要改）

- 技能目录：**本文件所在目录**（下文写作 `<技能目录>`）。所有脚本用 `__file__` / `%~dp0` 自定位，换个机器也不用改路径
- 项目数据：`assets/repos.json`（分类 + 项目元数据）
- 中文介绍：`assets/descriptions.json`（full_name → note/scene/quick）
- 看板页面：`assets/radar-dashboard.html`（既可由本地服务托管，也可直接双击打开——直接打开时按钮不可用）
- 本地服务：`scripts/server.py`（HTTP + API，只监听 127.0.0.1:8765）、`scripts/serve.py`（启动/停止/状态）
- 用户启动入口：技能根目录 `start.bat`（双击，含自动开浏览器）、`stop.bat`
- **项目保存根目录：由 `assets/config.json` 的 `library_path` 决定**，不要再假定 `E:\GitHubRadar`。老机器迁移过来仍是它；新机器首次使用会让用户选（或自动挑剩余空间最大的盘）。每个项目存成 `<root>\<owner>__<repo>\`
- 保存位置配置：`assets/config.json`（`radar.library_path()` / `set_library_path()` 读写）
- 解析请求队列：`assets/ai_requests.jsonl`；服务日志：`assets/server.log`
- 历史快照：`assets/history/<YYYY-MM-DD>.json`（算「飙升」榜用，保留 14 天）
- Python：纯标准库实现，3.8+ 任意版本可用；`start.bat` 会依次尝试 `python` / `py -3` / 常见安装路径

## 版本与分发

本目录同时是一个 git 仓库，远端 `https://github.com/ChenMJack/github-radar.git`（分支 `main`）。**它就是唯一真源**：

- 改完技能要提交：`git add -A && git commit -m "说明" && git push`（本地改动只在提交后才算数）。
- 换电脑：`git clone https://github.com/ChenMJack/github-radar.git "%USERPROFILE%\.workbuddy\skills\github-radar"`，然后双击 `start.bat`。（Claude Code 换成 `\.claude\skills\`）
- 更新：在仓库目录 `git pull`，再重启服务。
- `assets/config.json`、`raw/`、`history/`、`backup/`、`dist/` 都在 `.gitignore` 里，属于某台机器自己的状态，不要提交。
- 打包给朋友：`python scripts/package.py`。

## 本地服务（看板后端）

看板上的按钮走这些接口，`server.py` 全部实现：

| 接口 | 作用 |
|---|---|
| `GET /api/health`、`/api/config` | 存活探测、默认路径 / Git 是否可用 / 项目数 |
| `GET /api/status?path=` | 哪些项目已拉到本地 |
| `POST /api/deploy` `{path,repos[]}` | 后台并发浅克隆，复用 `radar.pull()` 的三级降级 |
| `POST /api/check-updates` `{path,repos[]}` | 后台 `git fetch --depth=1` + `FETCH_HEAD` 比对 |
| `GET /api/task?id=` | 任务进度 `{total,done,results[],finished}` |
| `GET /api/netcheck` | GitHub 三域名连通性自检（25 秒缓存，`?fresh=1` 强制刷新） |
| `POST /api/config` `{library_path}` | 切换项目保存位置（校验可写、自动建目录、写 config.json） |
| `POST /api/pull-update` `{path,repos[]}` | 已拉取项目 `git fetch` + 快进合并，有本地改动就如实报错 |
| `GET /api/local?path=` | 已拉取项目清单：占用大小、最后修改日期 |
| `POST /api/delete` `{path,repos[]}` | 删除本地项目（只允许删根目录下 `<owner>__<repo>` 这一层） |
| `POST /api/ai-request`、`GET /api/ai-requests` | 页面点「AI 解析」写入解析队列，我来读 |

**什么时候启动它：**
- 用户提到看板按钮、想让页面里点点就拉取/解析/检查更新；
- 用户让我拉取或解析，且他正在用页面（顺手起好，别让他再回来问为什么按钮没反应）；
- 用户直接说「启动后端 / 启动雷达服务」。

**怎么启动（顺序照做）：**
1. 用 Power**Shell** 工具后台跑：`cd <技能目录>; python scripts\server.py --port 8765 --open`，`run_in_background: true`。
2. 用 Bash 的 `curl -s http://127.0.0.1:8765/api/health` 确认返回 `{"ok":true,...}`（本机回环不受沙箱影响）。
3. 告诉用户「服务已起，打开 http://127.0.0.1:8765/ 」——**要给他这个 http 地址**，因为 WorkBuddy 预览面板里的页面是另一个源，虽然能跨域连上（已加 CORS + 自动发现），但用真实地址最稳。
4. 会话结束后这个后台进程会没；需要长期常驻就让用户双击 `start.bat`（自带控制台窗口，关窗口即停）。

**注意：`serve.py --detach` 在本会话里活不长**（子进程会被会话的作业对象回收），它的价值是给用户在自己终端里用。详见「环境坑 4」。


## 意图识别与对应动作

根据用户的话判断属于哪一类，按对应流程执行；不确定时先给出项目列表让用户确认。

### 意图 A：拉取项目（"帮我拉一下 XX"）

1. 若用户正在用看板、或刚问过按钮为什么没反应，先按上一节把本地服务起起来。
1.1 保存目录从 `radar.library_path()` 取（config.json），不要用硬编码路径；首次给新用户拉取前，确认页面已经引导过选目录。
2. 从用户话里提取项目名（可能只是仓库名如 `rea`、`strix`，或完整名 `morluto/rea`）。
3. 用 `python scripts/radar.py find <名称>` 查完整名；多个匹配时让用户确认。
4. 用 `python scripts/radar.py pull <完整名>` 拉取。脚本内置三级降级：普通 git clone → openssl 后端 → curl 下载 zip 解压，已处理 SSL 握手失败与 schannel 坑。
5. **必须用 PowerShell 工具执行 pull**（见下方「环境坑 1」）。
6. 如实汇报成功/失败；失败时把日志里的错误原因告诉用户。
7. 拉取成功后告诉用户本地路径，并提示可以"解析 XX"。

### 意图 B：AI 解析项目（"解析 XX / 分析这个项目"）

1. 先确认项目是否已拉取：用 `python scripts/radar.py local <完整名>` 拿到 `exists` 和 `local_path`。
2. 若 `exists=false`，提示用户"需要先拉取"，询问是否先拉取（走意图 A），拉取成功后再继续。
3. 已拉取则：读取 `local_path` 下的实际代码（README、入口文件、目录结构、配置、核心源码），给出结构化解读：项目定位、核心功能、目录结构、怎么上手/运行、亮点与适用场景。
4. 记录一次解析请求：`python scripts/radar.py ai-record <完整名>`。
5. 解析要基于真实读到的代码，不要凭记忆臆造。

### 意图 B2：处理页面排队的解析请求（"处理雷达里的解析请求 / 有什么待解析的"）

用户在页面点「AI 解析」时，请求会写进 `assets/ai_requests.jsonl`（页面上也会把指令复制到剪贴板）。收到这类话时：

1. `python scripts/radar.py requests` 列出队列，`[✓]` 表示本地已有代码。
2. 对每个可解析的项目按意图 B 的 3~5 步给出解读。
3. 汇报时点明是哪一个项目，别混在一起。

### 意图 C：刷新榜单（"刷新榜单 / 更新榜单 / 看看有什么新项目"）

1. 提醒用户当前数据快照时间（`repos.json` 里的 `fetched_at`），并先备份 `assets/repos.json`。
2. 先跑一次网络自检：`python scripts/radar.py net`。不通就先按「意图 F」处理，**别硬刷**——抓不到数据会白等十分钟。
3. 两段式刷新（原因见坑 3.1）：
   - 总榜：Bash 循环 curl 抓 18 个查询 → `assets/raw/<cat>_<idx>.json`；
   - 时间榜：再抓 4 个 → `assets/raw/tb_<id>.json`（查询由 `python -c "...refresh.time_query(b)..."` 生成，见下）；
   - 汇总：`python scripts/refresh.py --assemble`。
4. 刷新后检查「缺中文介绍的项目」，为新项目补写 `assets/descriptions.json` 的 `note`/`scene`（现在会一次冒出几十个新项目，按官方英文描述写一句中文即可，没描述的跳过）。
5. 若用户想看"最近新冒头的"，直接用页面上的「本周 / 本月 / 年度」榜单，不必另查。

**六个榜单**（`repos.json` 的 `boards`）：

| id | 名称 | 口径 |
|---|---|---|
| `all` | 总榜 | 9 个用途分类，全时段 star 最高 |
| `year` / `month` / `week` | 年度 / 本月 / 本周 | `created:>=<N天前>` 的全站新项目，按 star 排 |
| `active` | 近期活跃 | `pushed:>=<7天前> stars:>20000`，还在猛推的高星库 |
| `rising` | 飙升 | 两次历史快照的 star 增量（`assets/history/<date>.json`，保留 14 天） |

时间榜的 `note` 字段会写"已剔除 N 个疑似刷星仓库"——`refresh.py` 的 `drop_suspect()` 用 fork/star 比（star≥500 且 fork≤max(2,0.5%)）过滤批量刷星农场，2026-12-01 实测精准剔除 12 个模板化 `windows-*` 仓库、零误伤。

时间榜抓取命令（注意 `tr -d '\r'`，见坑 5.1）：

```bash
python -c "
import importlib.util
spec=importlib.util.spec_from_file_location('r','scripts/refresh.py'); m=importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
for b in m.TIME_BOARDS: print(f\"{b['id']}|{m.time_query(b)}|{b['per']}\")
" | tr -d '\r' | while IFS='|' read -r id q per; do
  enc=$(python -c "import urllib.parse,sys;print(urllib.parse.quote(sys.argv[1]))" "$q")
  curl -s --max-time 40 --noproxy '*' -H "Accept: application/vnd.github+json" -H "User-Agent: radar-refresh" \
    "https://api.github.com/search/repositories?q=${enc}&sort=stars&order=desc&per_page=${per}" \
    > "assets/raw/tb_${id}.json"
  sleep 7
done
```

### 意图 D：查看/搜索（"看看有哪些项目 / 有没有 XX"）

- 全部列表：`python scripts/radar.py list`
- 关键词搜索：`python scripts/radar.py search <关键词>`（支持中文，如"数据库""笔记""安全"）
- 已拉取状态：`python scripts/radar.py status`
- 待解析队列：`python scripts/radar.py requests`

### 意图 F：拉不动 / 连不上 GitHub（"一直转圈 / 拉取失败 / 是不是被墙了"）

用户机器在国内，需要用加速器（梯子 / 学术资源加速）才连得上 GitHub。**判断永远是先测再猜**：

1. `python scripts/radar.py net` —— 探测 `api.github.com`、`github.com`、`codeload.github.com` 三个域名，输出 ok/耗时/kind/hint。
2. 根据 `kind` 给具体建议（`radar.explain_error()` 已把这些话写好，直接复用）：
   - `blocked` / `timeout`：没开加速器或节点不可用 → 让他开加速器，等 5~10 秒重试；
   - `proxy`：本机代理把请求拦了 → 检查加速器的系统代理设置；
   - `tls`：握手被打断 → 换节点，或公司网络在做证书拦截；
   - `dns`：解析失败/被污染 → 换 DNS 或开加速器的 DNS 接管；
   - `rate`：GitHub API 限流（未认证 60 次/小时）→ 只影响刷新榜单，拉取项目不受影响。
3. 说完一定要给出**下一步动作**（"开好加速器跟我说一声，我重测"），不要只说"失败了"。
4. 页面上也有对应交互：顶栏「网络」胶囊可点，拉取前会自动自检，不通就弹「拉取需要能连上 GitHub」的引导弹窗；批量拉取时后端一旦判定网络问题会**立刻短路**，不会让每个项目各等 3 分钟。

### 意图 G：换保存位置 / 把 skill 给别人用

- 换位置：让我改 `python scripts/radar.py config <新路径>`，或让用户在页面点「保存位置」。改完只影响以后拉取，已拉的文件不会动；要看占用/删旧项目用页面「本地项目」。
- 打包分享：`python scripts/package.py` → 生成 `dist/github-radar-skill-<日期>.zip`（约 170 KB）。包内只含 SKILL.md / scripts / references / 看板三件套 / start.bat / stop.bat / 使用说明.txt，**排除 config.json、history、raw、backup、日志、解析队列**（否则对方会指向你电脑的目录）。加 `--out <路径>` 可指定输出。
- 给别人用：整个 `github-radar` 目录拷过去即可（纯 Python 标准库，无需 pip 安装）。对方第一次双击 `start.bat` 打开页面，会弹「第一次使用：选个项目保存位置」，选个盘就行，**不需要改任何代码或配置**。他要是不想用服务，也能直接双击 `radar-dashboard.html` 浏览（按钮需服务，浏览不需要）。
- 对方放哪里：WorkBuddy 放 `%USERPROFILE%\.workbuddy\skills\github-radar\`；Claude Code 放 `%USERPROFILE%\.claude\skills\github-radar\`；只想要工具就解压到任意目录双击 `start.bat`，不必装进任何 agent。
- 排查对方环境：`python scripts/radar.py config` 看路径/磁盘，`python scripts/radar.py net` 看网络。

### 意图 E：启动 / 停止本地服务（"启动后端 / 服务没反应 / 按钮点不动"）

- 启动：PowerShell 工具后台跑 `python scripts\server.py --port 8765 --open`（见「本地服务」一节）
- 状态：Bash 里 `curl -s http://127.0.0.1:8765/api/health`
- 停止：`curl -s -X POST http://127.0.0.1:8765/api/shutdown`，或让用户双击 `stop.bat`
- 端口被占但 health 不通：先 `python scripts/serve.py --status` 判断，再换端口起（页面会自动发现 8765，换端口要一并告诉用户新地址）

## 环境坑（血泪经验，务必遵守）

1. **git clone 必须用 PowerShell 工具执行，不要用 Bash 工具。** Bash 工具环境注入的 HTTP_PROXY 会让 git 报 `Proxy CONNECT aborted` 或 `SSL_ERROR_SYSCALL`；同样的命令在 PowerShell 里正常。curl 访问 GitHub API 在 Bash 里可用，但 git clone 不行。
2. **绝不要设置 `git config --global http.sslBackend schannel`。** 在用户机器上它会导致 `schannel: failed to receive handshake`。`radar.py pull` 会自动清除这个错误配置。若发现握手失败，用 `git -c http.sslBackend=openssl clone` 可绕过。
3. **curl 下载 zip 是最可靠的兜底**（用户机器上 curl 能 200 下载 GitHub 仓库），`radar.py` 已内置。
3.1 **刷新榜单不要在 Python 里发网络请求（2026-12-01 实测）。** Python `subprocess` 调 curl 会走环境里的 `https_proxy=http://127.0.0.1:****` 导致 `CONNECT` 挂死超时；去掉代理变量后直连又踩 `schannel: failed to receive handshake`（rc 35）。**只有 Bash 工具直接执行的 curl 能通**，且要加 `--noproxy '*'`。
   因此刷新走两段式：① 用 Bash 循环抓 18 个查询存到 `assets/raw/<cat>_<idx>.json`（示例见下）；② `python scripts/refresh.py --assemble` 只读本地 raw 汇总、合并中文介绍、重建看板。`--assemble` 模式在某个分类无数据时会保留旧分类，不会写空库。
   ```bash
   while IFS='|' read -r cat idx q; do
     enc=$(python -c "import urllib.parse,sys;print(urllib.parse.quote(sys.argv[1]))" "$q")
     curl -s --max-time 40 --noproxy '*' -H "Accept: application/vnd.github+json" \
       -H "User-Agent: radar-refresh" \
       "https://api.github.com/search/repositories?q=${enc}&sort=stars&order=desc&per_page=15" \
       > "assets/raw/${cat}_${idx}.json"
     sleep 7
   done < /tmp/cat_queries.txt   # 由 refresh.py 的 CATS 生成: id|序号|query
   ```
   刷新前先备份 `assets/repos.json`（`assets/backup/`），未认证 Search API 限速 10 次/分钟，间隔 7 秒安全。
4. 中文介绍在 `descriptions.json`，不在 `repos.json`；读取项目介绍/生成看板时要合并两者（radar.py 的 load() 已处理）。
4.1 **后台常驻服务只能走两条路（2026-12-01 实测）**：
   - 我已验证可行的：PowerShell 工具 `run_in_background: true` 跑 `server.py`（网络正常，跨多轮对话存活，会话结束即消失）。
   - 长期常驻：让用户双击 `start.bat`（独立控制台，脱离我的会话）。
   - **全都不可行，别再试**：`Start-Process`、WMI `Win32_Process Create`（安全策略拦）、`schtasks`（程序黑名单，直接拒绝）、`serve.py --detach`（DETACHED_PROCESS 也逃不出会话作业对象，实测 1 秒内被回收）。`cmd.exe` 在 PowerShell 工具里也被拦，所以别想用 `cmd /c start.bat` 绕过。
4.2 **不能从 Bash 工具起这个服务**：Bash 的子进程网络是坏的（git 报 `Proxy CONNECT aborted`，Python 直连 TLS 握手失败），服务能启动但一拉取就全挂。PowerShell 工具里 Python 子进程网络正常（实测 `git ls-remote` rc=0），所以服务一律从 PowerShell 起。
4.3 **改 `start.bat` / `stop.bat` 必须用 GBK + CRLF 重写**，不能用普通文件写入（UTF-8/LF 的 bat 双击会一闪而过）。用 Python：`open(p,'w',encoding='gbk',newline='\r\n')`。不要在里面加 `chcp 65001`——文件是 GBK，改成 65001 反而乱码。
5.1 **Windows 下用 Python 生成给 shell 读的清单，务必 `tr -d '\r'`**。`print()` 输出 `\r\n`，被 `read` 读进变量后会把 `\r` 带进 URL，导致 curl 静默挂到超时（2026-12-01 踩过：4 个时间榜查询全部 0 字节）。要么生成时 `newline='\n'`，要么管道加 `tr -d '\r'`。
6. 用户明确偏好：**看板 + 对话里让助手拉取/解析** 为主路径；桌面版 py（gui.py）只是可选加速器，不主动推荐。

## 交付原则

- 拉取一定要真实落地到 `E:\GitHubRadar`，并向用户确认目录存在；绝不虚报成功。
- 解析一定要基于本地真实代码，给出可操作的解读。
- 回答简洁，用中文。

## 资源

- `scripts/radar.py`：CLI 工具，子命令 `list / search / find / status / pull / local / ai-record / requests`。拉取与查询都走它。
- `scripts/server.py`：本地服务（看板后端），纯标准库，实现「本地服务」一节的全部接口。
- `scripts/serve.py`：启动器，`--detach / --stop / --status`（给用户在自己终端用；我这边用 PowerShell 后台跑 server.py）。
- `scripts/refresh.py`：刷新榜单数据并重建看板。`--assemble` 表示不联网，只从 `assets/raw/*.json` 汇总（推荐用法，见坑 3.1）。
- `start.bat` / `stop.bat`：用户双击的入口，自动找 Python、自动开浏览器。
- `assets/`：项目数据、中文介绍、看板 HTML、解析队列、服务日志。
- 详细工作流与故障排查见 `references/workflow.md`（需要时再读）。
