"""检查仓库中各 Skill 的入口文件、YAML frontmatter 和相对文件链接。"""

import re
from pathlib import Path
from urllib.parse import unquote, urlsplit

import pytest
import yaml

SKILLS = Path(__file__).resolve().parent.parent / "skills"
SKILL_DIRS = sorted(path for path in SKILLS.iterdir() if path.is_dir() and not path.name.startswith("."))
NAME = r"[a-z0-9]+(?:-[a-z0-9]+)*"
VERSION = r"(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}"
FRONTMATTER = re.compile(r"\A---[ \t]*\n(.*?)^---[ \t]*$", re.DOTALL | re.MULTILINE)


def test_repository_contains_skill():
    assert SKILL_DIRS, "skills/ 目录至少应有一个 Skill"


@pytest.mark.parametrize("skill_dir", SKILL_DIRS, ids=lambda path: path.name)
def test_skill_frontmatter(skill_dir):
    entry = skill_dir / "SKILL.md"
    assert entry.is_file(), f"{skill_dir.name} 缺少 SKILL.md"
    match = FRONTMATTER.match(entry.read_text(encoding="utf-8"))
    assert match, f"{entry} 缺少 YAML frontmatter"
    fields = yaml.safe_load(match[1])
    assert isinstance(fields, dict)
    name = fields.get("name")
    assert name == skill_dir.name and len(name) <= 64 and re.fullmatch(NAME, name)
    description = fields.get("description")
    assert isinstance(description, str) and description.strip() and len(description) <= 1024
    metadata = fields.get("metadata")
    assert isinstance(metadata, dict)
    assert all(isinstance(key, str) and isinstance(value, str) for key, value in metadata.items())
    assert isinstance(version := metadata.get("version"), str) and re.fullmatch(VERSION, version)


@pytest.mark.parametrize("skill_dir", SKILL_DIRS, ids=lambda path: path.name)
def test_skill_relative_links(skill_dir):
    """检查 Skill 打包后仍需访问的本地文档链接。"""
    documents = [skill_dir / "SKILL.md", *sorted((skill_dir / "references").rglob("*.md"))]
    for document in documents:
        for link in re.findall(r"\]\(([^\s)]+)\)", document.read_text(encoding="utf-8")):
            url = urlsplit(link)
            if url.scheme or url.netloc or not url.path:
                continue
            # 以链接所在文档为基准解码路径，目标必须存在于同一 Skill 的发布目录。
            target = (document.parent / unquote(url.path)).resolve()
            assert target.is_relative_to(skill_dir.resolve()), f"{document.name} 的链接超出 Skill 目录，{link}"
            assert target.exists(), f"{document.name} 的链接无法定位，{link}"
