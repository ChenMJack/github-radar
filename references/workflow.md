# GitHub 开源雷达 · 详细工作流与故障排查

## 背景

用户在 2026-11-30 搭建了这套「GitHub 开源雷达」，目标是"多了解 GitHub 上好用的东西、与时俱进"。经过多轮迭代，最终确定的形态是：

- **静态 HTML 看板**（主界面）：9 个用途分类、每个分类 top12 高 star 项目、每个项目有中文一句话介绍、点开看详情、能跳转 GitHub、支持批量生成 clone 脚本。双击即开，零依赖。
- **对话里让助手拉/解析**（主操作）：看中说一句"拉一下 rea"，助手把项目真实 clone 到 `E:\GitHubRadar\morluto__rea`；再说"解析 rea"，助手读本地代码给解读。
- **本机小后端**（2026-12-01 补，让页面按钮真能用）：`scripts/server.py`，纯标准库，只监听 127.0.0.1:8765；提供配置/状态/拉取/检查更新/任务进度/解析队列接口。用户双击 `start.bat` 即可，也可以让我在 PowerShell 里后台起。
- **桌面版 py**（可选加速器）：`gui.py` + PowerShell 启动脚本，卡片式 UI，支持批量拉取/状态/更新检测/AI 解析。仅在用户想一次拉很多、或不想开对话时用。
- **不用定时任务**：高星榜单变化极慢，定时拉无意义；按需触发更合理。

## 项目文件演变（理解为什么有这些文件）

原始工作区：`E:/ai/wb/data/2026-11-30-14-59-34/github-radar/`

| 文件 | 作用 |
|---|---|
| `template.html` + `build.py` | 看板模板与数据注入 |
| `fetch_parallel.sh` + `assemble.py` + `make_desc.py` | 抓取/组装/中文介绍生成 |
| `index.html` | 最终静态看板（单文件，内嵌数据） |
| `server.py` | 早期的本地 HTTP 后端（浏览器方案，已弃用） |
| `gui.py` + `启动雷达.bat` / `打开雷达.ps1` | 桌面版（tkinter），现为可选 |

曾尝试浏览器 + 本地后端方案，因用户机器上浏览器访问 localhost 一直转圈（疑似浏览器代理/缓存/沙箱问题）而放弃。

**2026-12-01 重新启用了后端，并解决了"转圈"的根因**：那次的症状其实是页面一直显示"正在连接"、没有任何失败提示，用户无法判断到底卡在哪。现在的做法：
- 页面开机 1 秒内探测三个地址（同源 / `127.0.0.1:8765` / `localhost:8765`），探测不到就**立刻**把顶栏变红并给出「怎么启动」按钮，不再无限转圈；
- 服务端对所有响应加 `Access-Control-Allow-Origin: *`，所以从 WorkBuddy 预览面板（另一个源的 64645）也能调通；
- 仍然建议用户用真实地址 `http://127.0.0.1:8765/` 打开，最稳；
- 若用户浏览器配了系统代理且没排除本地地址，仍可能连不上——让他把 `127.0.0.1` 加进代理例外，或直接用 Edge/Chrome 打开该地址。

## 环境坑完整记录

### 1. git 与代理

- 用户机器的 WorkBuddy Bash 工具环境有 `HTTP_PROXY=http://127.0.0.1:<port>`，git clone 会报 `Proxy CONNECT aborted` / `SSL_ERROR_SYSCALL`。**这是工具沙箱问题，不是用户机器问题**——在 PowerShell 工具里执行同样的 git 命令能成功（实测 clone rea 9931 文件、strix 593 文件）。
- 因此：**所有 git 拉取操作用 PowerShell 工具执行**。若必须 Bash，用 `-c http.sslBackend=openssl` 或 curl zip 兜底。

### 2. schannel 反效果

- 曾建议用户设 `git config --global http.sslBackend schannel` 想修 SSL 错误，结果它本身导致 `schannel: failed to receive handshake`。
- 已撤销。radar.py 的 pull 会检测并自动清除该全局配置。
- 遇到握手失败优先用 `git -c http.sslBackend=openssl clone`。

### 3. Python 环境

- （历史记录，桌面版 gui.py 已不随技能分发）当年 WorkBuddy 内置 Python 没有 tkinter。现在整套是纯标准库 + 网页，任意 Python 3.8+ 都行。
- 命令行 radar.py/refresh.py 用哪个 Python 都行，但建议统一用系统 Python 以避免差异。

### 4. bat 文件格式

- Windows 批处理必须 CRLF 换行 + GBK 编码（或纯 ASCII）。用 Write 工具直接写的 UTF-8/LF 的 bat 会双击一闪而过。
- 生成方式：`open(path,'w',encoding='gbk',newline='\r\n')`。

### 5. Windows 桌面启动

- 用户机器上 cmd 有问题，改用 PowerShell：`启动雷达.bat` 是包装器（CRLF+GBK），内部用 `powershell -NoProfile -ExecutionPolicy Bypass -File 打开雷达.ps1` 绕过执行策略。
- ps1 用 UTF-8 BOM 编码。

## 本地服务（后端）排障

| 现象 | 原因 / 处理 |
|---|---|
| 页面顶栏红字「本地服务没启动」 | 服务没起。让我用 PowerShell 后台跑 `server.py`，或双击 `start.bat` |
| 页面一直"正在连接"（旧版症状） | 新版已改为 1 秒内失败并给按钮；若仍出现，检查浏览器代理是否把 127.0.0.1 也代理了 |
| 端口 8765 被占 | `python scripts/serve.py --status` 看是不是旧实例；是就 `/api/shutdown` 关掉，或换端口起（换端口页面发现不到，要告诉用户新地址） |
| 拉取任务全红、报 `Proxy CONNECT aborted` | 服务是从 Bash 工具起的（子进程网络坏）。停掉，改用 PowerShell 起 |
| 拉取报 `schannel: failed to receive handshake` | git 的 schannel 后端问题，`radar.pull` 会自动改走 openssl/zip 兜底；也可 `git config --global --unset http.sslBackend` |
| 服务重启后按钮失效 | 页面缓存了 API 地址；刷新页面即可（`API` 每次加载重新探测） |

启动方式对比（2026-12-01 实测）：

| 方式 | 能常驻 | 网络正常 | 备注 |
|---|---|---|---|
| PowerShell 工具 `run_in_background` 跑 `server.py` | 会话内 | ✅ | 我用这个 |
| 用户双击 `start.bat` | ✅ 直到关窗口 | ✅ | 长期用这个 |
| `serve.py --detach` | ❌ 秒被回收 | ✅ | 只适合用户在自己终端用 |
| `Start-Process` / WMI / `schtasks` | — | — | 被安全策略拦，别再试 |


## 榜单维度（2026-12-01 增加）

| board | 口径 | 说明 |
|---|---|---|
| `all` | 9 类，全时段 star | 原有分类榜 |
| `year` / `month` / `week` | `created:>=<N 天前>` | 全站新项目，按 star 排；周榜 star 门槛 50，star 少是正常的 |
| `active` | `pushed:>=<7 天前> stars:>20000` | 还在持续维护的高星库 |
| `rising` | 两次 `assets/history/<date>.json` 的 star 差 | 首次运行没有历史，需要至少两次刷新 |

**刷星污染**：本周榜曾出现 12 个 `windows-*` 仓库（star 1700~2150、fork 0~2、同一分钟创建、描述模板化）。`refresh.py:drop_suspect()` 用 fork/star 比过滤（star≥500 且 fork≤max(2,0.5%)），全库 162 个验证零误伤。若以后出现更隐蔽的刷星，优先扩这个启发式，而不是手工拉黑名单。

**页面表现**：总榜仍是分类卡片；其它榜是扁平列表，切榜存 `localStorage.gr_board`；飙升榜的卡片会显示 `+N` 增量。

## 网络诊断（有墙场景）

- `python scripts/radar.py net` 探测三域名；`radar.explain_error()` 把 git/curl/urllib 的原始错误翻译成中文原因 + 建议。
- 后端 `/api/netcheck` 缓存 25 秒；`POST /api/deploy` 先自检，`web`/`codeload` 都不通就直接拒绝并返回 hint；批量拉取按 3 个一批，任一批失败且属网络类（blocked/proxy/tls/dns/timeout）就短路，剩余标记「跳过」。
- 单次 clone 超时从 300 秒降到 180 秒（`radar.CLONE_TIMEOUT`），没网时不会每个项目干等 5 分钟。


## 保存位置可配置（2026-12-01）

- 配置写在 `assets/config.json`：`{"library_path": "...", "migrated_from": "legacy"}`。
- 取值优先级：`config.json` → 老的 `E://GitHubRadar`（有内容就自动迁移写入配置）→ 自动挑「非 C 盘、剩余空间最大」的盘拼 `GitHubRadar`。
- 页面首次连上服务时，如果 `configured=false` 会弹「第一次使用：选个项目保存位置」，带盘符快捷键、剩余空间提示；`E:` 只剩 25 GB 这类情况会给黄色警告建议换盘。
- 换位置不影响已拉取的文件；占用/删除走「本地项目」弹窗（`/api/local`、`/api/delete`）。
- 删除守卫：名称必须是 `<owner>/<repo>` 且在 `_BY` 里，目标必须是 `<root>` 下一层目录；`/` 先被替换成 `__`，所以 `../` 这类穿越会自然失效（实测 `../../../Windows` 只会得到「目录不存在」）。

## 页面功能（2026-12-01 第二批）

| 功能 | 位置 | 说明 |
|---|---|---|
| 一键更新 | 工具栏 | `git fetch --depth=1` + `merge --ff-only`，本地有改动会报「需手动处理」 |
| 检查更新 → 直接更新 | 「检查更新」弹窗 | 查完若发现待更新，弹窗底部直接给「更新这 N 个」 |
| 排序 | 副工具栏 | 星标最多 / 最近推送 / 名称 / 已拉取优先，存 `localStorage.gr_sort` |
| 收藏 | 卡片名前的 ☆ | 存 `localStorage.gr_favs`，跨榜单通用，「只看收藏」可过滤 |
| 本地项目 | 工具栏 | 列出占用与日期，支持单个删除 / 批量删除 / 清空 |
| 保存位置 | 工具栏 | 随时改根目录，见上一节 |

本地状态都在 localStorage：`gr_board`（当前榜单）、`gr_sort`、`gr_favs`、`gr_onlyFav`。

## 数据说明

- `assets/repos.json`：`categories`（9 类 × top12）+ `boards`（6 个榜单，时间榜是扁平 repos 数组）。全库去重后约 150 个仓库。字段：full_name、html_url、clone_url、description、stars、forks、language、topics、created_at、pushed_at 等。
- `assets/descriptions.json`：以 full_name 为键，含 note（一句话中文介绍）、scene（适合谁用）、quick（快速开始命令）。刷新榜单后新项目可能缺介绍，需补写。
- `assets/radar-dashboard.html`：单文件静态看板，数据以 `const DATA = {...};` 内嵌。refresh.py 重建时替换这一段。

## 中文介绍风格示例

- supabase/supabase："基于 Postgres 的开源后端平台，数据库、认证、存储一体化。" / 适合"想快速搭后端、又想掌握自己数据的全栈开发者。"
- openclaw/openclaw："能真正动手干活的 AI 助手，跨操作系统、跨平台运行。"
- 保持"一句话说清干什么 + 适合谁用"的两段式，口语化、有判断力，不要机械翻译英文 description。

## 用户偏好

- 中文回复，简洁直接。
- 不接受虚报成功：拉取必须确认真实落地，失败要说清原因。
- 解析要基于真实代码，不要臆造。
- 喜欢"分类 + 介绍 + 详情 + 链接"的信息组织方式。
