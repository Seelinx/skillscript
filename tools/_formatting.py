"""在仓库根目录运行格式工具，默认选取 Git 管理范围内的文件。"""

import argparse
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def run_formatter(description: str, command: list[str], extensions: set[str]) -> int:
    """解析格式化参数并用当前 Python 环境运行工具，返回其退出码。"""
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--check", action="store_true", help="只检查格式，发现差异时返回非零退出码")
    parser.add_argument("paths", nargs="*", type=Path, help="相对于当前目录的文件路径，省略时处理整个仓库")
    args = parser.parse_args()

    if args.paths:
        # 显式路径相对于调用者的当前目录解析，格式工具统一在仓库根目录运行。
        paths = [path.absolute() for path in args.paths]
        for path in paths:
            if not path.resolve().is_relative_to(ROOT) or not path.is_file() or path.is_symlink():
                parser.error(f"请选择仓库内的普通文件：{path}")
            if path.suffix.lower() not in extensions:
                parser.error(f"不支持此文件类型：{path}")
    else:
        # 包含已跟踪和未被忽略的未跟踪文件。NUL 分隔允许文件名包含换行。
        listing = subprocess.run(
            ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"],
            cwd=ROOT,
            capture_output=True,
            check=True,
        )
        candidates = {ROOT / os.fsdecode(name) for name in listing.stdout.split(b"\0") if name}
        paths = [
            path
            for path in sorted(candidates)
            if path.suffix.lower() in extensions and path.is_file() and not path.is_symlink()
        ]

    if not paths:
        return 0
    check = ["--check"] if args.check else []
    return subprocess.run([sys.executable, "-m", *command, *check, "--", *paths], cwd=ROOT).returncode
