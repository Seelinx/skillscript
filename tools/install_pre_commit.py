#!/usr/bin/env python3
# /// script
# requires-python = ">=3.12"
# dependencies = ["pre-commit>=4.4,<5"]
# ///

"""在本地 Git checkout 安装仓库的 pre-commit hook。"""

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    """验证钩子配置并安装，返回 pre-commit 的退出码。"""
    argparse.ArgumentParser(description=__doc__).parse_args()
    command = [sys.executable, "-m", "pre_commit"]
    result = subprocess.run([*command, "validate-config"], cwd=ROOT)
    if result.returncode:
        return result.returncode
    # pre-commit 默认保留并继续运行已安装的同名钩子。
    return subprocess.run([*command, "install", "--install-hooks"], cwd=ROOT).returncode


if __name__ == "__main__":
    raise SystemExit(main())
