# XCPC Board

XCPC Board 是给 ICPC / CCPC 队伍做 VP（虚拟参赛）的本地榜单。它按比赛时间重放历史队伍的逐次提交，并把本队在 QOJ 的提交放进同一张榜单。支持封榜和揭榜、局域网看榜、会话归档和赛后分析。

## 快速开始

在 GitHub 点 **Code → Download ZIP**，把压缩包解压到一个固定目录。主机需要安装 **Python 3.10 或以上**，并能在终端运行 `python --version`（Windows）或 `python3 --version`（Ubuntu）。

### 1. 加载 QOJ 浏览器扩展

1. Edge 打开 `edge://extensions/`，Chrome 或 Chromium 打开 `chrome://extensions/`。
2. 开启 **开发人员模式**，点击 **加载解压缩的扩展**，选择项目里的 [`qoj-bridge`](qoj-bridge/) 文件夹，也就是包含 `manifest.json` 的那一层。
3. 在扩展列表里确认已启用 **XCPC VP QOJ 同步**。同一浏览器初次安装时做一次即可，之后直接启动榜单。

### 2. 启动榜单服务

#### Windows

在文件资源管理器里右键 [`start-silent.ps1`](start-silent.ps1)，选择 **使用 PowerShell 运行**；也可以双击 [`start-silent.cmd`](start-silent.cmd)。服务就绪后启动窗口会结束，榜单继续在后台运行；双击入口启动失败时会保留错误信息。要停止时，右键 [`stop-silent.ps1`](stop-silent.ps1) 并选择 **使用 PowerShell 运行**。

每次新启动优先尝试 `8770`，不可用时自动换端口，显示实际访问地址并至少保留 5 秒。重复启动会复用本目录已有的服务；停止脚本和主机 `submit` 会读取本机启动记录，跟随实际端口。

#### Ubuntu / WSL

在项目目录打开终端，运行 [`start-ubuntu.sh`](start-ubuntu.sh)。保持终端打开，按 `Ctrl+C` 停止服务。

```bash
bash start-ubuntu.sh
```

通过 Windows 或 ZIP 复制后缺少执行权限时，仍可使用上述 `bash` 命令。首次启动会修复本项目已知入口的当前用户执行权限；也可单独运行 `python3 ubuntu_launcher.py fix-permissions`。直接执行和换行问题见 [脚本权限说明](UBUNTU.md#脚本执行权限与复制后的修复)。

Ubuntu 启动脚本也会优先尝试 8770，不可用时自动换端口，并显示实际地址至少 5 秒。重复启动会复用本项目已有服务。实际端口保存在 `data/server-ubuntu.json`，与 Windows 的记录独立；`bash stop-silent.sh` 和主机 `submit` 会自动读取。

### 3. 打开榜单并连接扩展

用刚才安装扩展的浏览器打开启动器显示的本机地址（默认 [http://127.0.0.1:8770/](http://127.0.0.1:8770/)），并在同一浏览器登录 QOJ。扩展会自动记住已连接主机页面的实际端口；需要手动连接时，在扩展弹窗填写同一地址，点击 **保存并连接**。QOJ 用户名会自动识别，识别失败时再手动填写。做 VP 时保持主机的榜单页打开。

## 开一场 VP

1. 在榜单准备页的「历史比赛」选择并下载与 QOJ 对应的比赛，填写 QOJ 比赛链接，设置队名和赛制。
2. 在 QOJ 完成 **Start → Finish**，然后在榜单点 **连接当前 QOJ VP**。也可以先在榜单点 **等待 QOJ 开始**，识别到倒计时后会自动进入榜单。手动模式按北京时间填写 QOJ 实际开赛时间。
3. 比赛结束后，主机公布最终榜单，再到 **Analysis** 看本队排名轨迹和逐题数据。归档当前比赛后即可准备下一场。

第一次使用也可以先熟悉导入流程。在「历史比赛」展开 **导入比赛数据**，选择 [示例 JSON](examples/contest-replay.json)，点击 **检查数据 → 导入并选择**。示例是一道题的虚构历史记录。

扩展沿用浏览器当前的 QOJ 登录会话。遇到 QOJ 登录失效或需要交互的安全验证时，请在同一浏览器完成操作。Submit 和源码查看的细节见 [提交与源码查看](SUBMIT.md)。

旧版比赛支持布尔、数字和字符串形式的身份标记，以及数据源声明的自定义分组。奖牌按各组独立计算，重叠组的队伍保留各组名次；筛选组别时显示对应奖牌。在线旧数据的编号冲突、同时间提交排序和封榜单位也会按来源适配。升级后重启服务并刷新页面即可，无需重新下载比赛或重新开赛，详见 [比赛数据导入](IMPORT.md)。

## 网页 Submit

点击顶栏 **Submit** 或 Home 表头的题号，选择或拖入一个源码文件，核对题目、QOJ 账号和实际编译器后点击 **Submit**，也可按 **Ctrl+Enter**。支持 UTF-8 单源码文件，不超过 256 KiB；同时拖入多个文件会拒绝并清空旧选择。

登记后回到 Home，收到回执就显示 QOJ 编号，判题结果随后更新。顶栏数字表示仍在发送的数量，可以继续准备下一份代码。表单和回执在扩展中解析，减少重复读取；发送前仍核对当前账号和保存的源码。回执未确认时先到 Home / QOJ 核对。详细行为见 [提交与源码查看](SUBMIT.md)。

## 页面地址与刷新

各页面可直接打开，导航支持刷新、浏览器前进和后退：

| 地址 | 内容 |
| --- | --- |
| `/settings` | 主机比赛设置；主机打开根地址时默认进入此页。 |
| `/home` | 本队成绩与提交。 |
| `/board` | 实时榜单。 |
| `/analysis` | 已公布的赛后分析。 |
| `/waiting` | 等待主机启动比赛或预定开赛。 |

队友打开根地址后，有当前比赛且开放 Home 时进入 Home，否则进入榜单或等待页。访问范围遵守主机共享设置；历史会话链接附带会话 ID，仅主机可查看。

## 主机命令行提交

在准备页的「榜单设置」中勾选 **开启主机命令行 Submit**，此项默认关闭，每场单独设置。ICPC 和 CCPC 模式均可使用。主机仍需保持服务、浏览器扩展和本地榜单页运行。

首次使用时，在项目目录运行安装入口：

```powershell
# Windows
.\install-submit.cmd
```

```bash
# Ubuntu / Linux
sh ./install-submit.sh
```

安装后重新打开终端，在源码目录运行 `submit A.cpp`，核对题目、编译器和 QOJ 账号后确认提交。`submit --help` 只显示帮助，可用来检查安装。也可不安装，直接在项目目录运行 `python submit.py A.cpp`（Ubuntu 使用 `python3`）。

**移动或重命名项目文件夹后，在新位置重新运行安装入口。** Windows 与 Linux 分别安装。参数、卸载和回执未确认时的处理见 [提交与源码查看](SUBMIT.md#主机命令行-submit)。

## 给队友看榜

上述启动脚本默认开启局域网访问。队友连接同一个受信任的局域网，用浏览器打开主机准备页 **队友访问** 里显示的地址。Ubuntu 的终端也会打印该地址。只看榜的队友无需安装扩展或下载项目。

主机更换网络后，准备页会重新检测局域网地址。请把「队友访问」中更新后的链接发给队友。主机同时连接 Wi-Fi、网线或 VPN 时，选与队友处于同一网络的地址。

榜单切到后台或冻结时，网页会暂停读取、重绘和未完成计算。回到前台后，先同步主机时间、当前比赛、权限和本队提交，再显示最新状态；重新加载也会按当前页面地址恢复。

大榜单仅渲染可见行附近的内容，历史数据整理、计分和赛后分析使用浏览器后台计算线程，Home 只接收本队结果。后台计算不可用时，计分和情景处理回退到分批执行。历史比赛使用压缩传输，同一页内切换导航会复用已加载的数据。

主机在准备页的 **队友访问** 中决定是否开放更多功能。三个开关默认关闭。

| 开关 | 队友可使用的功能 |
| --- | --- |
| 开放 Home | 查看本队成绩、提交记录，以及当前比赛的提交源码。 |
| 开放 Analysis | 最终榜单公布后查看赛后分析。 |
| 允许提交代码 | 通过主机扩展，以主机登录的 QOJ 账号提交代码。同时开放 Home。 |

如果队友希望把自己在 QOJ 网页上的提交汇入同一场 VP，可在自己的浏览器安装扩展，登录自己的 QOJ 账号，填写主机的局域网地址，并保持 QOJ 页面打开。

## 数据和升级

下载和导入的比赛、VP 会话、历史记录及提交源码存放在本地 `data/`，运行时按需创建。要升级或换电脑时，先停止服务，备份 `data/`，再把它复制到新的项目目录。升级后重启服务、重新加载浏览器扩展，并刷新榜单和 QOJ 页面。

比赛目录与下载使用 XCPCIO 官方数据域名；不可用时会尝试备用 GitHub 数据仓库，整场数据从同一来源下载。下载失败会显示原因，可以重试或导入自己的比赛文件。

Windows 静默启动和 Ubuntu 启动脚本默认自动避开不可用的端口。Windows 显式指定 `-Port 8870` 时，该端口不可用会报错；再加 `-AutoPort` 可允许换端口。Ubuntu 使用 `--port 8870` 固定端口，加 `--auto-port` 可允许更换。直接运行 `python server.py` 仍默认使用 `8770`。队友使用准备页显示的最新共享地址。

Windows 的实际端口和进程信息保存在本机 `data/server-windows.json`，Linux 使用 `data/server-ubuntu.json`。复制项目到其他目录后不会使用旧目录的记录。命令行的 `--server`、环境变量 `XCPC_BOARD_URL` 优先于对应系统的启动记录。后台启动、自定义端口和 WSL 网络设置见 [启动方式与 Ubuntu / WSL 手册](UBUNTU.md)。

- [比赛数据导入](IMPORT.md)介绍 XCPCIO、RankLand / SRK、CCPC 外榜和 DOMjudge Event Feed。
- [提交与源码查看](SUBMIT.md)介绍命令行安装与提交、语言、局域网转发和 QOJ 同步恢复。
- [榜单规则与训练情景](RULES.md)介绍计分、封榜、奖牌和历史行为模拟。

## 项目结构

| 路径 | 用途 |
| --- | --- |
| `server.py`、`server_runtime.py`、`ubuntu_launcher.py`、`contest_formats.py`、`stable_clock.py` | 本地服务、启停与端口发现、比赛数据适配和校时 |
| `static/` | 榜单页面 |
| `qoj-bridge/` | Chrome、Edge 和 Chromium 的 QOJ 扩展 |
| `submit.py`、`install-submit.py` 与对应启动入口 | 主机命令行提交及可选命令安装 |
| `examples/` | 用于练习导入的虚构比赛 |
| `tests/` | 可在项目根目录使用 Node.js 或 Python 运行的验证脚本 |

例如，运行 `node tests/verify-scoring.cjs` 检查计分规则，运行 `node tests/verify-vp-start.cjs` 检查 VP 起点识别。新增的 Python 检查分别为 `python tests/verify-download-sources.py`、`python tests/verify-cli-submit.py` 和 `python tests/verify-submit-install.py`；Ubuntu 使用 `python3`。安装检查仅操作临时用户目录，提交检查使用模拟接口。日常使用榜单只需 Python 和浏览器。

`node tests/verify-qoj-background.cjs` 检查扩展跟随主机端口；`python tests/verify-server-runtime.py` 检查端口选择和启动记录。Windows 还可运行 `python tests/verify-windows-silent.py`，在临时项目中检查两种 PowerShell 的启停；Linux 使用 `python3 tests/verify-ubuntu-launcher.py` 检查并发启动、备用端口及前台退出。Submit 的回执显示、后台解析和发送检查位于 `tests/verify-submit-display.cjs`、`tests/verify-qoj-background-parser.cjs`、`tests/verify-qoj-submit-performance.cjs` 和 `tests/verify-submit-priority.py`，均使用模拟数据。

旧格式身份、名次和奖牌检查可运行 `node tests/verify-team-groups.cjs` 及 `python tests/verify-contest-import.py`。Ubuntu 权限专项检查为 `python3 tests/verify-ubuntu-permissions.py`，仅操作临时副本。
