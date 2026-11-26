#!/usr/bin/env python3
# /// script
# requires-python = ">=3.12"
# dependencies = [
#     "mdformat>=1.0,<2",
#     "mdformat-footnote>=0.1.3,<1",
#     "mdformat-frontmatter>=2.2,<3",
#     "mdformat-gfm>=1.0,<2",
#     "mdformat-gfm-alerts>=2.1,<3",
# ]
# ///

"""按根目录的 .mdformat.toml 格式化 Markdown。"""

from _formatting import run_formatter


if __name__ == "__main__":
    raise SystemExit(run_formatter(__doc__, ["mdformat"], {".md"}))
