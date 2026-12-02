# 启动方式与 Ubuntu / WSL

## 原生 Ubuntu

安装 Python 3.10 或以上。进入解压后的项目目录，运行 `python3 server.py`，然后访问 [http://127.0.0.1:8770/](http://127.0.0.1:8770/)。

需要让队友访问时，运行 `bash start-ubuntu.sh`。启动脚本优先尝试 8770，端口不可用时自动更换，显示实际访问地址至少 5 秒后继续前台运行。主机打开终端显示的本机地址，队友使用打印的局域网地址或“队友访问”链接。首次启动显示 `Contest data: 0 downloaded` 时，可以从准备页下载历史比赛或导入本地文件。

直接使用 `python3 server.py --lan` 时默认固定为 8770，端口不可用需自行指定 `--port`。防火墙规则应放行实际使用的端口。

若启用了 UFW，在可信网络上按需放行使用的 TCP 端口。例如默认端口可运行 `sudo ufw allow 8770/tcp`。如果队友仍连不上，确认两台设备可以在同一网络中互访，校园网和公共 Wi-Fi 可能隔离设备。

## 脚本执行权限与复制后的修复

Git 检出会保留 Linux 入口脚本的执行标记。通过 Windows、ZIP 或 U 盘复制时，权限可能丢失；此时可以一直使用 `bash start-ubuntu.sh`、`bash start-silent.sh` 和 `bash stop-silent.sh`，不要求脚本本身可执行。首次启动会给本项目已知入口补齐当前用户的执行权限，不需要 sudo。

也可只修复权限，不启动服务：

```bash
python3 ubuntu_launcher.py fix-permissions
./start-silent.sh
```

如果直接执行出现 `Permission denied`，或复制后出现 `bad interpreter` / `^M`，可使用 Python 入口：

```bash
python3 ubuntu_launcher.py start --background
python3 ubuntu_launcher.py stop
```

前台启动用 `python3 ubuntu_launcher.py start`。只读文件、不可修改权限或禁止执行的分区会显示原因；Python 入口仍需要脚本读取和目录访问权限。修复仅限已知入口，不修改比赛数据，也不会扩大其他用户的权限或更改符号链接的目标。

## WSL 2

在 Windows PowerShell 运行 `wsl --list --verbose`，确认 Ubuntu 使用 WSL 2。在 Ubuntu 终端进入项目目录，再运行 `python3 server.py`。Windows 磁盘挂载在 `/mnt/` 下，例如 `D:\Projects\XCPC-Board` 对应 `/mnt/d/Projects/XCPC-Board`。

榜单服务在 WSL 中运行时，浏览器和扩展可以装在 Windows。打开 [http://127.0.0.1:8770/](http://127.0.0.1:8770/)，在扩展管理页加载项目里的 `qoj-bridge/` 文件夹。若项目位于 WSL 文件系统，先把扩展目录复制到 Windows 可访问的位置，并在更新时同步该目录。

需要局域网共享时，WSL 默认 NAT 下打印的内部地址可能只供本机访问。如果队友连不上，可直接在 Windows 运行 `python server.py --lan`，或在支持镜像网络的 Windows 11 / WSL 环境中配置镜像网络和防火墙。

## 后台运行

启动脚本默认开启局域网访问。前台启动时可用 `Ctrl+C` 停止，后台服务用对应的停止脚本。

**Ubuntu**

```bash
bash start-silent.sh
bash stop-silent.sh
```

前台和后台入口默认自动选择可用端口；后台入口确认服务就绪后退出，服务继续独立运行。实际端口及 PID 保存在本机 `data/server-ubuntu.json`，`bash stop-silent.sh` 和主机 `submit` 会自动读取。重复启动及旧版 PID 记录升级会复用本项目服务，避免多个进程同时写数据；停止后再启动仍优先尝试 8770。

自定义端口用 `bash start-silent.sh --port 8870` 和 `bash stop-silent.sh 8870`，显式端口不可用会报错；添加 `--auto-port` 可允许更换。前台入口支持同样的端口参数。日志位于 `data/logs/server-ubuntu-实际端口.log`。Windows 和 Linux 使用独立记录，复制目录不会据旧记录停止其他项目的进程。

**Windows**

```powershell
powershell -ExecutionPolicy Bypass -File .\start-silent.ps1
powershell -ExecutionPolicy Bypass -File .\stop-silent.ps1
```

也可双击 `start-silent.cmd`，启动失败时保留错误信息。默认优先尝试 8770，端口被占用或被 Windows 保留时自动选择其他端口，并显示实际地址至少 5 秒。重复启动会复用同一项目已有服务。

停止脚本和主机 `submit` 会从本机 `data/server-windows.json` 读取实际端口；日志位于 `data/logs/server-windows-实际端口.log`，错误日志使用 `.error.log` 后缀。项目目录改变后不会沿用旧目录的启动记录。

两个脚本都可以加 `-Port 8870`；此时端口不可用会报错，启动时再加 `-AutoPort` 可允许自动切换。更新后重启服务，重新加载浏览器扩展，再打开启动器显示的地址，扩展会记住新端口。

## 比赛时钟

服务启动时尝试网络校时，比赛开始后通过单调时钟推进。手动开赛时间按北京时间解释。断网重启后如果页面显示使用本机时钟，手动开赛前请先校准主机时间。

切换系统或升级前先停止服务，然后备份 `data/`。Windows 和 WSL 共用同一份 `data/` 时，每次只启动一个服务。比赛数据迁移方式见 [导入手册](IMPORT.md)。
