#!/usr/bin/env python3
# /// script
# requires-python = ">=3.12"
# dependencies = ["ruff>=0.15,<1"]
# ///

"""按 tools/ruff.toml 格式化 Python 源码和类型存根。"""

from _formatting import run_formatter


if __name__ == "__main__":
    raise SystemExit(
        run_formatter(
            __doc__,
            ["ruff", "format", "--config", "tools/ruff.toml", "--cache-dir", "tools/.ruff_cache"],
            {".py", ".pyi"},
        )
    )
