"""检查全仓独立 Python 脚本的 shebang 和 PEP 723 元数据。"""

import ast
import os
from pathlib import Path
import re
import subprocess
import tomllib

from packaging.requirements import Requirement
from packaging.specifiers import SpecifierSet
import pytest

ROOT = Path(__file__).resolve().parent.parent
SHEBANG = "#!/usr/bin/env python3\n"
SCRIPT_METADATA = re.compile(r"^# /// script\n(?P<content>(?:#(?: .*)?\n)*?)# ///$", re.MULTILINE)
TOOLS_DEPENDENCIES = {
    Requirement(value)
    for value in tomllib.loads((ROOT / "tools/pyproject.toml").read_text(encoding="utf-8"))["dependency-groups"]["dev"]
}


def standalone_scripts():
    """从 Git 跟踪及未忽略文件中发现有 main 入口或 Python shebang 的脚本。"""
    listing = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z", "--", "*.py"],
        cwd=ROOT,
        capture_output=True,
        check=True,
    ).stdout
    paths = {ROOT / os.fsdecode(name) for name in listing.split(b"\0") if name}
    for path in sorted(paths):
        if not path.is_file() or path.is_symlink():
            continue
        source = path.read_text(encoding="utf-8")
        module = ast.parse(source, filename=str(path))
        has_main_guard = any(
            isinstance(node, ast.If) and ast.unparse(node.test) in {"__name__ == '__main__'", "'__main__' == __name__"}
            for node in module.body
        )
        has_python_shebang = source.startswith("#!") and "python" in source.splitlines()[0].lower()
        if has_main_guard or has_python_shebang:
            yield path


@pytest.mark.parametrize("script", list(standalone_scripts()), ids=lambda path: str(path.relative_to(ROOT)))
def test_python_script_metadata(script):
    """检查入口声明及其语法，核对维护工具声明的依赖范围。"""
    source = script.read_text(encoding="utf-8")
    assert source.startswith(SHEBANG), f"{script} 须使用统一的 Python shebang"
    blocks = list(SCRIPT_METADATA.finditer(source))
    assert len(blocks) == 1, f"{script} 必须包含一个 PEP 723 script 元数据块"
    block = blocks[0]
    assert block.start() == len(SHEBANG), f"{script} 的元数据须紧跟 shebang"
    assert source[block.end() :].startswith("\n\n"), f"{script} 须用空行分隔内联元数据和正文"
    content = "".join(line[2:] if line.startswith("# ") else line[1:] for line in block["content"].splitlines(True))
    metadata = tomllib.loads(content)
    requires_python = metadata.get("requires-python")
    assert isinstance(requires_python, str) and requires_python.strip(), f"{script} 缺少 requires-python 声明"
    SpecifierSet(requires_python)
    dependencies = metadata.get("dependencies")
    assert isinstance(dependencies, list), f"{script} 须显式声明 dependencies，只有标准库时使用空列表"
    assert all(isinstance(dependency, str) for dependency in dependencies)
    requirements = {Requirement(dependency) for dependency in dependencies}
    if script.is_relative_to(ROOT / "tools"):
        assert requirements <= TOOLS_DEPENDENCIES, f"{script} 的依赖范围须与 tools/pyproject.toml 一致"
