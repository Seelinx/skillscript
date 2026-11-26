"""在独立 Git 仓库验证公共资源同步、暂存边界和实际 pre-commit 提交流程。"""

import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parent.parent
SOURCE = "tools/check_skill_update.py"
TEMPLATE = "tools/skill_update_instructions.md"
ENTRY = "skills/a/SKILL.md"
COPY = "skills/a/scripts/check_skill_update.py"


@pytest.fixture
def repository(tmp_path):
    """建立隔离仓库，避免测试改动当前 checkout 的暂存区或 hooks。"""
    env = {
        **os.environ,
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
        "PRE_COMMIT_HOME": str(tmp_path / "hook-cache"),
        "UV_PROJECT_ENVIRONMENT": sys.prefix,
    }
    for key in ("GIT_INDEX_FILE", "GIT_DIR", "GIT_WORK_TREE", "SKIP"):
        env.pop(key, None)

    def git(*arguments, check=True):
        return subprocess.run(["git", *arguments], cwd=tmp_path, env=env, capture_output=True, check=check)

    def sync(*arguments, check=True):
        return subprocess.run(
            [sys.executable, "tools/sync_skill_assets.py", *arguments],
            cwd=tmp_path,
            env=env,
            capture_output=True,
            check=check,
        )

    git("init", "--quiet")
    git("config", "user.name", "Test")
    git("config", "user.email", "test@example.invalid")
    git("config", "commit.gpgsign", "false")
    (tmp_path / "tools").mkdir()
    for name in ("sync_skill_assets.py", "check_skill_update.py", "skill_update_instructions.md"):
        shutil.copyfile(ROOT / "tools" / name, tmp_path / "tools" / name)
    (tmp_path / ENTRY).parent.mkdir(parents=True)
    (tmp_path / ENTRY).write_text("# 示例\n\n作者维护的说明。\n", encoding="utf-8")
    sync()
    git("add", ".")
    git("commit", "--quiet", "-m", "initial")
    return SimpleNamespace(root=tmp_path, env=env, git=git, sync=sync)


def test_repository_copies_match_canonical_source():
    result = subprocess.run([sys.executable, "tools/sync_skill_assets.py", "--check"], cwd=ROOT, capture_output=True)
    assert result.returncode == 0, result.stdout.decode()
    source_hash = hashlib.sha256((ROOT / SOURCE).read_bytes()).digest()
    for entry in ROOT.glob("skills/*/SKILL.md"):
        assert hashlib.sha256((entry.parent / "scripts/check_skill_update.py").read_bytes()).digest() == source_hash


def test_new_skill_and_hash_repair(repository):
    repo = repository
    future = repo.root / "skills/future-skill/SKILL.md"
    future.parent.mkdir()
    future.write_text("# Future\n", encoding="utf-8")
    (repo.root / COPY).write_text("outdated", encoding="utf-8")
    assert repo.sync("--check", check=False).returncode == 1
    repo.sync()
    source = (repo.root / SOURCE).read_bytes()
    assert (repo.root / COPY).read_bytes() == source
    assert (future.parent / "scripts/check_skill_update.py").read_bytes() == source
    assert "SKILL_UPDATE_AVAILABLE" in future.read_text()
    assert (repo.root / ENTRY).read_text().startswith("# 示例\n\n作者维护的说明。\n")
    assert repo.sync("--check").stdout == b""
    assert repo.sync().stdout == b""


def test_stage_uses_index_source_and_keeps_unrelated_edits(repository):
    repo = repository
    source = repo.root / SOURCE
    source.write_bytes(source.read_bytes() + b"\n# staged\n")
    repo.git("add", SOURCE)
    staged_source = source.read_bytes()
    source.write_bytes(staged_source + b"# unstaged\n")
    (repo.root / "notes.txt").write_text("untracked", encoding="utf-8")
    repo.sync("--stage")
    assert repo.git("show", ":" + COPY).stdout == staged_source
    assert (repo.root / COPY).read_bytes() == staged_source
    assert source.read_bytes().endswith(b"# unstaged\n")
    assert repo.git("diff", "--cached", "--name-only").stdout.splitlines() == [COPY.encode(), SOURCE.encode()]
    assert repo.git("ls-files", "notes.txt").stdout == b""


def test_stage_adds_generated_assets_for_new_skill(repository):
    repo = repository
    entry = repo.root / "skills/new/SKILL.md"
    entry.parent.mkdir()
    entry.write_text("# New Skill\n", encoding="utf-8")
    repo.git("add", str(entry))
    repo.sync("--stage")
    assert repo.git("show", ":skills/new/scripts/check_skill_update.py").stdout == (repo.root / SOURCE).read_bytes()
    assert b"SKILL_UPDATE_AVAILABLE" in repo.git("show", ":skills/new/SKILL.md").stdout
    assert repo.git("diff").stdout == b""


def test_stage_uses_index_template(repository):
    repo = repository
    template = repo.root / TEMPLATE
    staged = template.read_bytes() + b"\nStaged instructions.\n"
    template.write_bytes(staged)
    repo.git("add", TEMPLATE)
    template.write_bytes(staged + b"\nUnstaged instructions.\n")

    repo.sync("--stage")

    head = repo.git("show", ":" + ENTRY).stdout
    assert b"Staged instructions." in head
    assert b"Unstaged instructions." not in head
    assert (repo.root / ENTRY).read_bytes() == head
    assert template.read_bytes().endswith(b"Unstaged instructions.\n")


def test_index_write_failure_restores_generated_files(repository):
    repo = repository
    source = repo.root / SOURCE
    source.write_bytes(source.read_bytes() + b"\n# new\n")
    template = repo.root / TEMPLATE
    template.write_bytes(template.read_bytes() + b"\nNew instructions.\n")
    repo.git("add", SOURCE, TEMPLATE)
    previous = {path: (repo.root / path).read_bytes() for path in (ENTRY, COPY)}
    staged = repo.git("ls-files", "--stage").stdout

    lock = repo.root / ".git/index.lock"
    lock.touch()
    try:
        assert repo.sync("--stage", check=False).returncode == 1
    finally:
        lock.unlink()

    assert {path: (repo.root / path).read_bytes() for path in previous} == previous
    assert repo.git("ls-files", "--stage").stdout == staged


@pytest.mark.parametrize("deleted", [False, True])
def test_stage_refuses_to_overwrite_unstaged_target(repository, deleted):
    repo = repository
    source = repo.root / SOURCE
    source.write_bytes(source.read_bytes() + b"\n# new\n")
    repo.git("add", SOURCE)
    target = repo.root / COPY
    original = target.read_bytes()
    if deleted:
        target.unlink()
    else:
        target.write_bytes(original + b"# local edits\n")
    before = repo.git("diff", "--cached").stdout
    assert repo.sync("--stage", check=False).returncode == 1
    if deleted:
        assert not target.exists()
    else:
        assert target.read_bytes() == original + b"# local edits\n"
    assert repo.git("diff", "--cached").stdout == before


@pytest.mark.parametrize("kind", ["symlink", "broken-markers"])
def test_invalid_target_is_rejected_before_any_writes(repository, kind):
    repo = repository
    original = (repo.root / COPY).read_bytes()
    if kind == "symlink":
        outside = repo.root / "outside.py"
        outside.write_bytes(b"external content")
        (repo.root / COPY).unlink()
        (repo.root / COPY).symlink_to(outside)
    else:
        with (repo.root / ENTRY).open("a") as stream:
            stream.write("\n<!-- skillscript:update-check:start -->\n")
    assert repo.sync(check=False).returncode == 1
    if kind == "symlink":
        assert outside.read_bytes() == b"external content"
    else:
        assert (repo.root / COPY).read_bytes() == original


def test_pre_commit_syncs_and_stages_in_same_commit(repository):
    """真实安装钩子并提交，验证 pre-commit 隐藏和恢复未暂存内容后的结果。"""
    repo = repository
    for name in ("format_markdown.py", "format_python.py", "_formatting.py", "pyproject.toml", "uv.lock", "ruff.toml"):
        shutil.copyfile(ROOT / "tools" / name, repo.root / "tools" / name)
    for name in (".pre-commit-config.yaml", ".mdformat.toml"):
        shutil.copyfile(ROOT / name, repo.root / name)
    repo.git("add", ".")
    subprocess.run(
        [sys.executable, "-m", "pre_commit", "install"], cwd=repo.root, env=repo.env, capture_output=True, check=True
    )
    source = repo.root / SOURCE
    source.write_bytes(source.read_bytes() + b"\n# committed update\n")
    repo.git("add", SOURCE)
    committed_source = source.read_bytes()
    source.write_bytes(committed_source + b"# retained unstaged update\n")
    template = repo.root / TEMPLATE
    template.write_bytes(template.read_bytes() + b"\nCommitted instructions.\n")
    repo.git("add", TEMPLATE)
    # 同一文档有暂存和未暂存部分，正文编辑应在钩子结束后恢复。
    entry = repo.root / ENTRY
    entry.write_text(entry.read_text().replace("作者维护的说明。", "本次提交的说明。"), encoding="utf-8")
    repo.git("add", ENTRY)
    entry.write_text(entry.read_text().replace("# 示例", "# 本地编辑"), encoding="utf-8")
    (repo.root / "private.txt").write_text("local", encoding="utf-8")
    result = repo.git("commit", "-m", "sync update", check=False)
    assert result.returncode == 0, (result.stdout + result.stderr).decode()
    assert repo.git("show", "HEAD:" + COPY).stdout == committed_source
    assert repo.git("show", "HEAD:" + SOURCE).stdout == committed_source
    assert source.read_bytes().endswith(b"# retained unstaged update\n")
    assert entry.read_text().startswith("# 本地编辑\n")
    assert repo.git("show", "HEAD:" + ENTRY).stdout.startswith("# 示例\n".encode())
    assert b"Committed instructions." in repo.git("show", "HEAD:" + ENTRY).stdout
    assert repo.git("diff", "--cached").stdout == b""
    assert repo.git("ls-files", "private.txt").stdout == b""
