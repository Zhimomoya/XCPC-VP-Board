"""Linux launchers: prefer 8770, reuse live services and record the actual port."""
import argparse
import contextlib
import json
import os
from pathlib import Path
import signal
import stat
import subprocess
import sys
import tempfile
import time
import urllib.request

from server_runtime import available_port, launch_record, LINUX_RECORD_NAME

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
SCRIPT_NAMES = ("start-ubuntu.sh", "start-silent.sh", "stop-silent.sh", "install-submit.sh", "submit",
                "verify-ubuntu-runtime.sh")


def repair_script_permissions(root=ROOT, report=False):
    """Repair known entry points after ZIP/Windows copies without changing data."""
    changed, blocked = [], []
    for name in SCRIPT_NAMES:
        path = root / name
        if not path.exists():
            continue
        try:
            # Do not chmod a symlink target outside the selected checkout.
            if path.is_symlink() or not path.is_file():
                raise OSError("不是普通脚本文件")
            mode = stat.S_IMODE(path.stat().st_mode)
            if not mode & stat.S_IXUSR:
                path.chmod(mode | stat.S_IXUSR)
                changed.append(name)
            if not os.access(path, os.X_OK):
                raise OSError("文件系统仍不允许直接执行")
        except OSError as error:
            blocked.append(f"{name}: {error}")
    if report:
        print("已修复脚本执行权限：" + ", ".join(changed) if changed else "脚本执行权限检查完成。")
    if blocked:
        print("部分脚本无法设置执行权限：" + "；".join(blocked), file=sys.stderr)
        print("仍可使用 python3 ubuntu_launcher.py start --background 启动，或用 stop 停止；无需 sudo。", file=sys.stderr)
    return not blocked


def identity(port):
    try:
        with OPENER.open(f"http://127.0.0.1:{port}/api/host-info?identity=1", timeout=.5) as response:
            value = json.load(response)
        return value if isinstance(value, dict) else None
    except (OSError, ValueError):
        return None


def owns_process(pid, port):
    if type(pid) is not int or pid <= 0:
        return False
    try:
        process = Path(f"/proc/{pid}")
        if process.joinpath("cwd").resolve(strict=True) != ROOT:
            return False
        arguments = os.fsdecode(process.joinpath("cmdline").read_bytes()).split("\0")
        if not any(argument == "server.py" or argument == str(ROOT / "server.py") for argument in arguments):
            return False
        actual_port = 8770
        for index, argument in enumerate(arguments):
            if argument == "--port":
                actual_port = int(arguments[index + 1])
            elif argument.startswith("--port="):
                actual_port = int(argument.split("=", 1)[1])
        return actual_port == port
    except (OSError, ValueError, IndexError):
        return False


def project_path(value):
    value = Path(value)
    return value if value.is_absolute() else ROOT / value


def pid_file(port):
    return project_path(os.environ.get("XCPC_PID_FILE", DATA / f"server-ubuntu-{port}.pid"))


def save_record(port, pid):
    DATA.mkdir(parents=True, exist_ok=True)
    value = {"project_root": str(ROOT), "port": port, "process_id": pid,
             "url": f"http://127.0.0.1:{port}"}
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=DATA,
                                     prefix=".server-ubuntu-", delete=False) as output:
        temporary = Path(output.name)
        json.dump(value, output, ensure_ascii=False)
    try:
        temporary.replace(DATA / LINUX_RECORD_NAME)
    finally:
        temporary.unlink(missing_ok=True)
    target = pid_file(port)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(f"{pid}\n", encoding="ascii")


def live_server(port):
    value = identity(port)
    if value and value.get("project_root") == str(ROOT) and owns_process(value.get("process_id"), port):
        return value["process_id"]
    return None


@contextlib.contextmanager
def launch_lock():
    import fcntl
    DATA.mkdir(parents=True, exist_ok=True)
    with (DATA / "server-ubuntu.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def port_notice(port, preferred, background):
    if port == preferred:
        return
    print(f"已改用端口 {port}（优先端口 {preferred}）。", flush=True)
    print(f"访问地址：http://127.0.0.1:{port}/", flush=True)
    print("5 秒后启动脚本退出，服务继续在后台运行。" if background else "5 秒后继续运行；前台模式请保持终端打开。", flush=True)
    time.sleep(5)


def start(args):
    preferred = args.port if args.port is not None else 8770
    child = None
    ready = False
    published = False
    port = preferred
    try:
        # Serialize starts so two launchers cannot create separate data writers.
        with launch_lock():
            candidates = [preferred]
            previous = launch_record(ROOT, "linux") if args.port is None else None
            if previous and previous["port"] != preferred:
                candidates.append(previous["port"])
            # Upgrade from the older shell launcher, which only wrote PID files.
            if args.port is None:
                for path in DATA.glob("server-ubuntu-*.pid"):
                    try:
                        candidate = int(path.stem.removeprefix("server-ubuntu-"))
                        pid = int(path.read_text(encoding="ascii").strip())
                    except (OSError, ValueError):
                        continue
                    if 1 <= candidate <= 65535 and candidate not in candidates and owns_process(pid, candidate):
                        candidates.append(candidate)
            for candidate in candidates:
                pid = live_server(candidate)
                if pid:
                    save_record(candidate, pid)
                    print(f"榜单服务已经在运行：http://127.0.0.1:{candidate}/（PID {pid}）", flush=True)
                    port_notice(candidate, preferred, True)
                    return 0
            port = available_port(preferred, args.auto_port or args.port is None)
            log_dir = project_path(args.log_dir) if args.log_dir else DATA / "logs"
            log_file = project_path(os.environ.get("XCPC_LOG_FILE", log_dir / f"server-ubuntu-{port}.log"))
            write_log = args.background or args.log_dir is not None or "XCPC_LOG_FILE" in os.environ
            if write_log:
                log_file.parent.mkdir(parents=True, exist_ok=True)
            command = [sys.executable, "-u", str(ROOT / "server.py"), "--lan", "--port", str(port)]
            if args.debug:
                command.append("--debug")
            destination = log_file.open("a", encoding="utf-8", buffering=1) if write_log else contextlib.nullcontext(None)
            with destination as output:
                child = subprocess.Popen(command, cwd=ROOT, stdin=subprocess.DEVNULL if args.background else None,
                                         stdout=output, stderr=subprocess.STDOUT if write_log else None,
                                         start_new_session=args.background)
            deadline = time.monotonic() + 20
            while time.monotonic() < deadline and child.poll() is None:
                value = identity(port)
                if value and value.get("project_root") == str(ROOT) and value.get("process_id") == child.pid:
                    ready = True
                    break
                time.sleep(.1)
            if not ready:
                details = ""
                if write_log and log_file.exists():
                    with log_file.open("rb") as source:
                        source.seek(max(0, log_file.stat().st_size - 4000))
                        details = source.read().decode("utf-8", errors="replace")
                raise RuntimeError(f"榜单服务启动失败。日志：{log_file}\n{details}")
            save_record(port, child.pid)
            published = True
        print(f"榜单服务已启动：http://127.0.0.1:{port}/（PID {child.pid}）", flush=True)
        if write_log:
            print(f"日志：{log_file}", flush=True)
        port_notice(port, preferred, args.background)
        return 0 if args.background else child.wait()
    finally:
        if child is not None and (not published or not args.background):
            if child.poll() is None:
                child.terminate()
                try:
                    child.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait()
            target = pid_file(port)
            if target.exists() and target.read_text(encoding="ascii").strip() == str(child.pid):
                target.unlink()


def stop(args):
    with launch_lock():
        record = launch_record(ROOT, "linux")
        explicit = args.port if args.port is not None else args.stop_port
        port = explicit if explicit is not None else record["port"] if record else 8770
        target = pid_file(port)
        try:
            pid = int(target.read_text(encoding="ascii").strip())
        except (OSError, ValueError):
            pid = record["process_id"] if record and record["port"] == port else None
        if not owns_process(pid, port):
            pid = live_server(port)
        if pid and owns_process(pid, port):
            os.kill(pid, signal.SIGTERM)
            deadline = time.monotonic() + 5
            while owns_process(pid, port) and time.monotonic() < deadline:
                time.sleep(.1)
            if owns_process(pid, port):
                raise RuntimeError(f"PID {pid} 尚未退出，请检查后再启动。")
            print(f"端口 {port} 的榜单服务已停止。", flush=True)
        else:
            print(f"端口 {port} 没有本项目运行中的榜单服务。", flush=True)
        target.unlink(missing_ok=True)
        return 0


def port_number(value):
    number = int(value)
    if not 1 <= number <= 65535:
        raise argparse.ArgumentTypeError("端口必须为 1 至 65535。")
    return number


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    launch = commands.add_parser("start")
    launch.add_argument("--port", type=port_number)
    launch.add_argument("--auto-port", action="store_true", help="指定端口不可用时也允许自动更换")
    launch.add_argument("--background", action="store_true")
    launch.add_argument("--debug", action="store_true")
    launch.add_argument("--lan", action="store_true", help="启动脚本始终开放局域网")
    launch.add_argument("--log-dir", type=Path)
    shutdown = commands.add_parser("stop")
    shutdown.add_argument("stop_port", nargs="?", type=port_number)
    shutdown.add_argument("--port", type=port_number)
    commands.add_parser("fix-permissions", help="修复本项目已知脚本的执行权限，不启动服务")
    args = parser.parse_args()
    if not sys.platform.startswith("linux"):
        parser.error("此启动器仅适用于 Linux / WSL；Windows 请使用 start-silent.ps1。")
    try:
        if args.action == "fix-permissions":
            return 0 if repair_script_permissions(report=True) else 1
        if args.action == "start":
            repair_script_permissions()
        return start(args) if args.action == "start" else stop(args)
    except KeyboardInterrupt:
        return 130
    except (OSError, ValueError, RuntimeError) as error:
        print(str(error), file=sys.stderr, flush=True)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
