# GitHub 开源雷达 · GitHub Radar

[![license](https://img.shields.io/badge/license-MIT-f4c430)](LICENSE)
[![python](https://img.shields.io/badge/python-3.8%2B-3776ab)](https://www.python.org/)
[![platform](https://img.shields.io/badge/platform-Windows-4493F8)](#)
[![deps](https://img.shields.io/badge/dependencies-zero-brightgreen)](#)

一个跑在自己电脑上的小工具 + 一个 AI 技能包：逛 GitHub 热门项目、一键 clone 到本地、让 AI 读代码给你讲。

![看板首页](docs/screenshot-main.png)

- **6 个榜单**：总榜（9 类用途）、年度热门、本月热门、本周热门、近期活跃、飙升（两次快照的 star 增量）
- **一键拉到本地**：选项目 → 部署到本地 → 存到你自己指定的文件夹
- **检查更新 / 一键更新**：已拉取的项目 `git fetch` + 快进合并
- **收藏、排序、磁盘占用、删除本地项目**
- **AI 解析**：把本地路径交给 WorkBuddy / Claude Code 等 agent，让它读真实代码给结论
- **自己判断网络**：拉取前自检 GitHub 是否可达，连不上会直说「先开加速器」，不会让你干等

> **不知道怎么下手？→ [看《怎么用这个雷达》](docs/使用指南.md)**（什么场景看哪个榜、三档用法、以 rea 为例的完整走查）

> 数据来自 GitHub 公开 API，全部本地运行，不上传任何东西。
> 纯 Python 标准库，零第三方依赖；不需要数据库、不需要 Node、不需要 Docker。

<details>
<summary>点开看「时间维度榜单」长什么样</summary>

![本周热门](docs/screenshot-boards.png)

</details>


---

## 一、我该用哪种方式？

| 你的情况 | 怎么做 | 需要什么 |
|---|---|---|
| 只想用这个工具，不折腾 AI | 下载仓库 → 双击 `start.bat` | Git、Python 3.8+、能连 GitHub 的网络 |
| 用 WorkBuddy | 仓库放到 `%USERPROFILE%\.workbuddy\skills\github-radar\` | 同上 |
| 用 Claude Code | 仓库放到 `%USERPROFILE%\.claude\skills\github-radar\` | 同上 |
| 用 Codex / Cursor / DeepSeek Harness 等 | 把 `SKILL.md` 内容并进 `AGENTS.md` 或该工具的规则文件 | 同上 |

**关键点：工具本身不依赖任何 AI 客户端。** 拉取、更新、删除都是本地 Python 干的，网页只是操作界面；`SKILL.md` 只是写给 AI 看的说明书。所以就算你不装任何 agent，双击 `start.bat` 也能用全部功能。

---

## 二、第一次使用（Windows，从零开始）

### 第 0 步：装两样东西

1. **Git**：https://git-scm.com/download/win ，一路下一步即可。
   装完在「命令提示符」里敲 `git --version`，能显示版本号就对了。
2. **Python 3.8 或更高**：https://www.python.org/downloads/
   安装时**务必勾选** `Add python.exe to PATH`（这一步不勾，后面双击会一闪而过）。
   装完敲 `python --version` 验证。

### 第 1 步：把仓库拿到本地

**方式 A（推荐，以后能一条命令更新）**

```bash
git clone https://github.com/<你的用户名>/github-radar.git
```

**方式 B（不想用命令行）**
在 GitHub 仓库页点绿色的 `Code` → `Download ZIP`，解压得到一个 `github-radar` 文件夹。

### 第 2 步：启动

双击文件夹里的 **`start.bat`**，会出现一个黑色窗口（别关，关了服务就停），浏览器自动打开
`http://127.0.0.1:8765/`。

如果浏览器没自动跳，手动在地址栏输入这个地址。

### 第 3 步：选一个保存位置

第一次打开会弹「第一次使用：选个项目保存位置」，帮你自动挑好了一个空间最大的盘。
建议**别选 C 盘**，改好后点「就用这里」。以后想换位置，工具栏「保存位置」随时能改。

### 第 4 步：能连上 GitHub 才能拉

页面右上角有个「网络」小胶囊，绿色=可达。国内直连 GitHub 基本不通，需要开加速器（梯子 / 学术资源加速）。
**先开加速器，再点它重新检测**，变绿了就能拉。连不上时页面会直接告诉你原因（代理问题 / DNS 污染 / 超时），不会让你瞎等。

---

## 三、装进 AI 客户端

### WorkBuddy

把整个 `github-radar` 文件夹放到：

```
C:\Users\<你的用户名>\.workbuddy\skills\github-radar\
```

（也可以放在某个项目的 `.workbuddy\skills\` 下，只对该项目生效。）

放好后重开一个对话，对它说：

> 用 github-radar 看一下有什么新的 AI 项目

### Claude Code

放到：

```
C:\Users\<你的用户名>\.claude\skills\github-radar\
```

重启 Claude Code，它会自动发现这个技能。之后可以说：

> 用 github-radar 拉一下 morluto/rea，然后解析它

手动验证：在 Claude Code 里问「你有哪些 skill」，能列出 `github-radar` 就成功了。

### Codex / Cursor / DeepSeek Harness 等

这些工具没有统一的 skills 目录，用「规则文件」的方式：

1. 打开 `SKILL.md`，全选复制；
2. 粘贴到项目的 `AGENTS.md`（Cursor 也可以用 `.cursor/rules/*.mdc`）；
3. 把文中出现的 `<技能目录>` 换成你实际克隆到的路径，例如 `D:\tools\github-radar`；
4. 重启该工具。

如果它连规则文件都不支持，也没关系：**双击 `start.bat` 用网页，功能一模一样。**

---

## 四、怎么跟 AI 说话（示例）

在 WorkBuddy / Claude Code 里装好技能后，直接说人话就行：

| 你想干什么 | 这样说 |
|---|---|
| 拉一个项目 | 「帮我拉一下 rea」或「拉取 sindresorhus/awesome」 |
| 让 AI 读代码 | 「解析一下我刚拉的 rea，讲讲架构和怎么用」 |
| 看有什么新项目 | 「刷新一下雷达榜单」 |
| 找某类项目 | 「雷达里有没有做数据库的」 |
| 处理页面排队 | 「处理雷达里的解析请求」 |
| 网络不通 | 「拉取一直失败，是不是被墙了」 |

页面上的「AI 解析」按钮会把指令复制到剪贴板，粘贴进对话也一样。

---

## 五、更新到最新

在仓库目录里：

```bash
git pull
```

然后重启服务（关掉黑窗口，再双击 `start.bat`）。榜单数据也会随仓库一起更新。

---

## 六、常见问题

**双击 start.bat 一闪而过？**
没装 Python，或装的时候没勾 `Add to PATH`。装好 Python 3.8+ 再来。

**浏览器打不开 127.0.0.1:8765？**
可能已经开着一个了（端口被占）。先看是不是有黑窗口还开着；或者直接访问这个地址。

**页面顶部显示「点这里启动服务」？**
服务没起来。双击 `start.bat`，回来点「重试连接」。

**拉取一直失败 / 提示连不上 GitHub？**
开加速器，确认 `github.com`、`api.github.com`、`codeload.github.com` 都走代理，然后点「网络」胶囊重测。

**项目存到哪了？**
工具栏「保存位置」能看到完整路径；「本地项目」能看到每个项目占多少空间，也能删。

**能删项目吗？**
可以，「本地项目」里单个或批量删除。只会删你保存目录下 `所有者__项目名` 这一层目录，不会碰别的文件。

**公司电脑不让装 Git？**
那就用 GitHub 网页的 `Download ZIP` 拿代码，但没法 `git pull` 更新，只能重新下载覆盖（`assets/config.json` 别覆盖，那是你的路径设置）。

---

## 七、目录结构

```
github-radar/
├── SKILL.md                 给 AI 看的说明书（技能入口）
├── start.bat / stop.bat     双击启动 / 停止本地服务（Windows）
├── scripts/
│   ├── server.py            本地服务 + 网页后端（纯标准库）
│   ├── serve.py             启动器（--detach / --stop / --status）
│   ├── radar.py             命令行：list/search/pull/local/net/config/requests
│   ├── refresh.py           刷新榜单数据并重建看板
│   └── package.py           打包成可分享的 zip
├── assets/
│   ├── radar-dashboard.html 看板页面（数据内嵌）
│   ├── repos.json           榜单数据
│   └── descriptions.json    中文简介
└── references/workflow.md   详细工作流与踩坑记录
```

## 八、不会提交的文件

`.gitignore` 已经把本机数据挡在外面，这些**只属于某台电脑**，不应该进仓库：

- `assets/config.json`：你的保存路径
- `assets/history/`、`assets/raw/`、`assets/backup/`：抓取缓存与历史快照
- `assets/server.log`、`assets/ai_requests.jsonl`：运行日志与请求队列
- `dist/`：打包产物

## 许可

[MIT](LICENSE) —— 随便用、随便改、随便分发，保留版权声明即可。

榜单数据来自 GitHub 公开 API，仅作索引与导航之用；被收录的项目归其各自作者所有，遵循各自许可证。请遵守 GitHub 服务条款。
