#!/usr/bin/env python3
# /// script
# requires-python = ">=3.12"
# dependencies = []
# ///

"""使用 Python 3.12+ 静默检查当前 Skill 的上游更新，共用五秒限额。"""

import sys

# 直接调用 Python 时，解释器不会读取 PEP 723 的版本声明。
if sys.version_info < (3, 12):
    raise SystemExit(0)

import json
import os
from pathlib import Path
import re
import signal
import subprocess
import threading
import time

TIMEOUT_SECONDS = 5
MAX_OUTPUT_BYTES = 1024 * 1024
ANSI_ESCAPE = re.compile(r"\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|(?:\x1b\[|\x9b)[0-?]*[ -/]*[@-~]|\x1b[@-_]")


def stop_process_tree(process: subprocess.Popen | None) -> None:
    """发出进程树终止请求，超时清理阶段保持非阻塞。"""
    if process is None:
        return
    try:
        if os.name == "nt":
            subprocess.Popen(
                ["taskkill.exe", "/PID", str(process.pid), "/T", "/F"],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
        else:
            # npx、Skills CLI 和 Git 使用同一独立进程组。
            os.killpg(process.pid, signal.SIGKILL)
    except OSError:
        pass


def lock_entry(path: Path, name: str) -> dict | None:
    """读取指定安装的追踪记录，缺失或无效时返回 None。"""
    try:
        entry = json.loads(path.read_text(encoding="utf-8")).get("skills", {}).get(name)
        return entry if isinstance(entry, dict) else None
    except (OSError, ValueError, AttributeError):
        return None


def installation_candidates(skill_dir: Path, name: str) -> list[tuple[Path, str]]:
    """从安装目录的祖先和全局锁文件查找可检查的项目级、全局来源。"""
    candidates = []
    for directory in skill_dir.parents:
        entry = lock_entry(directory / "skills-lock.json", name)
        source = entry.get("sourceType") if entry else None
        if isinstance(source, str) and source and source not in {"local", "node_modules"}:
            candidates.append((directory, "-p"))
    state_home = os.environ.get("XDG_STATE_HOME")
    global_lock = (
        Path(state_home) / "skills/.skill-lock.json" if state_home else Path.home() / ".agents/.skill-lock.json"
    )
    entry = lock_entry(global_lock, name)
    source = entry.get("sourceType") if entry else None
    if isinstance(source, str) and source and source != "local":
        candidates.append((Path.home(), "-g"))
    return candidates


def matches_installation(output: str, name: str, loaded_path: Path) -> bool:
    """核对 CLI 返回的同名安装及解析符号链接后的实际路径。"""
    try:
        entries = json.loads(output)
        if not isinstance(entries, list):
            return False
        matches = [entry for entry in entries if isinstance(entry, dict) and entry.get("name") == name]
        if len(matches) != 1 or not isinstance(path := matches[0].get("path"), str) or not path:
            return False
        return Path(path).is_absolute() and Path(path).resolve(strict=True) == loaded_path
    except (OSError, ValueError, RuntimeError):
        return False


class UpdateCheck:
    """保存检查期限和当前子进程，供主线程在总超时后统一终止。"""

    def __init__(self) -> None:
        self.deadline = time.monotonic() + TIMEOUT_SECONDS
        self.process = None
        self.available = None

    def skills(self, arguments: list[str], cwd: Path) -> tuple[int, str] | None:
        """调用缓存中的 Skills CLI，限制输出大小并沿用总截止时间。"""
        if time.monotonic() >= self.deadline:
            return None
        command = ["npx", "--offline", "--no", "--", "skills", *arguments]
        if os.name == "nt":
            command = ["cmd.exe", "/d", "/c", *command]
        process = subprocess.Popen(
            command,
            cwd=cwd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            start_new_session=os.name != "nt",
            env={**os.environ, "DISABLE_TELEMETRY": "1", "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never"},
        )
        self.process = process
        try:
            if time.monotonic() >= self.deadline:
                return None
            output = process.stdout.read(MAX_OUTPUT_BYTES + 1)
            if len(output) > MAX_OUTPUT_BYTES:
                return None
            code = process.wait(timeout=max(0, self.deadline - time.monotonic()))
            return code, ANSI_ESCAPE.sub("", output.decode("utf-8", errors="replace"))
        finally:
            if os.name != "nt" or process.poll() is None:
                stop_process_tree(process)
            process.stdout.close()
            self.process = None

    def check(self) -> str | None:
        """只为当前加载的那份 Skill 安装返回确认有更新的名称。"""
        skill_dir = Path(__file__).absolute().parent.parent
        name = skill_dir.name
        if not re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,254}", name):
            return None
        loaded_path = skill_dir.resolve(strict=True)
        for cwd, scope in installation_candidates(skill_dir, name):
            listing = self.skills(["list", "--json", *([scope] if scope == "-g" else [])], cwd)
            if listing is None or listing[0] != 0 or not matches_installation(listing[1], name, loaded_path):
                continue
            result = self.skills(["check", scope, name], cwd)
            if result is not None and result[0] == 1:
                if any(line.strip() == f"↑ {name} has an update" for line in result[1].splitlines()):
                    return name
            return None
        return None

    def run(self) -> None:
        """在可放弃的后台线程执行检查，任何检查异常均静默结束。"""
        try:
            self.available = self.check()
        except Exception:
            # 检查是任务的附加行为，错误不会进入任务输出。
            self.available = None


def main() -> int:
    """在总时限内最多输出一条更新标记，其余情况静默退出。"""
    check = UpdateCheck()
    worker = threading.Thread(target=check.run, daemon=True)
    worker.start()
    worker.join(timeout=max(0, check.deadline - time.monotonic()))
    if worker.is_alive():
        stop_process_tree(check.process)
        # 阻塞的文件读取或管道也受总期限约束，退出时跳过线程和缓冲区清理。
        os._exit(0)
    if check.available and time.monotonic() < check.deadline:
        print(f"SKILL_UPDATE_AVAILABLE {check.available}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
