#!/usr/bin/env python3
# /// script
# requires-python = ">=3.12"
# dependencies = []
# ///

"""同步各 Skill 的更新检查脚本和指令，支持检查及提交前的暂存区同步。"""

import argparse
import hashlib
import os
from pathlib import Path
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent.parent
SOURCE = "tools/check_skill_update.py"
TEMPLATE = "tools/skill_update_instructions.md"
SCRIPT_NAME = "scripts/check_skill_update.py"
START = "<!-- skillscript:update-check:start -->"
END = "<!-- skillscript:update-check:end -->"


def update_instructions(content: bytes, instructions: str) -> bytes:
    """替换托管的检查指令，标记缺失时追加，标记损坏时拒绝修改。"""
    text = content.decode("utf-8")
    if START not in text and END not in text:
        return (text.rstrip() + "\n\n" + instructions + "\n").encode("utf-8")
    if text.count(START) != 1 or text.count(END) != 1 or text.index(START) > text.index(END):
        raise ValueError("更新检查指令的托管标记不完整或重复")
    return re.sub(f"{re.escape(START)}.*?{re.escape(END)}", lambda _: instructions, text, flags=re.DOTALL).encode(
        "utf-8"
    )


def git(*arguments: str, input: bytes | None = None) -> bytes:
    """使用当前仓库及 Git 提供的暂存区，兼容 worktree 和备用 index。"""
    return subprocess.run(["git", *arguments], cwd=ROOT, input=input, capture_output=True, check=True).stdout


def index_files() -> dict[str, tuple[str, str]]:
    """返回暂存文件的模式与对象 ID，遇到未解决的冲突时退出同步。"""
    entries = {}
    for entry in git("ls-files", "--stage", "-z").split(b"\0"):
        if not entry:
            continue
        metadata, name = entry.split(b"\t", 1)
        mode, oid, stage = metadata.decode("ascii").split()
        if stage != "0":
            raise ValueError("请先解决暂存区中的合并冲突")
        entries[os.fsdecode(name)] = mode, oid
    return entries


def ordinary_path(path: Path) -> None:
    """确保同步不会经由符号链接写入 Skill 目录以外的位置。"""
    for part in (path, *path.parents):
        if part == ROOT:
            break
        if part.is_symlink():
            raise ValueError(f"同步路径包含符号链接，{path.relative_to(ROOT)}")
    if path.exists() and not path.is_file():
        raise ValueError(f"同步目标需要是普通文件，{path.relative_to(ROOT)}")


def replace_file(path: Path, content: bytes, mode: int) -> None:
    """同目录原子替换文件，避免产生部分写入的脚本或指令。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(content)
        os.chmod(temporary, mode)
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def synchronize(check: bool, stage: bool) -> int:
    """同步所有 Skill。stage 模式从暂存区读取资源、模板和 Skill 清单。"""
    indexed = index_files() if stage else {}

    def read(path: str) -> bytes:
        if stage:
            mode, oid = indexed[path]
            if mode not in {"100644", "100755"}:
                raise ValueError(f"暂存区需要普通文件，{path}")
            return git("cat-file", "blob", oid)
        ordinary_path(ROOT / path)
        return (ROOT / path).read_bytes()

    source = read(SOURCE)
    source_hash = hashlib.sha256(source).digest()
    template = read(TEMPLATE).decode("utf-8").strip()
    if not template or START in template or END in template:
        raise ValueError(f"更新检查指令模板须包含正文，托管标记由同步器添加，{TEMPLATE}")
    instructions = f"{START}\n\n{template}\n\n{END}"
    entries = sorted(
        name
        for name in (
            indexed if stage else (path.relative_to(ROOT).as_posix() for path in ROOT.glob("skills/*/SKILL.md"))
        )
        if re.fullmatch(r"skills/[^/.][^/]*/SKILL\.md", name)
    )
    changes = []
    for entry in entries:
        script = (Path(entry).parent / SCRIPT_NAME).as_posix()
        for name, desired in ((script, source), (entry, update_instructions(read(entry), instructions))):
            current = read(name) if (name in indexed if stage else (ROOT / name).exists()) else None
            expected_hash = source_hash if name == script else hashlib.sha256(desired).digest()
            if current is None or hashlib.sha256(current).digest() != expected_hash:
                changes.append((name, desired))

    if check:
        for name, _ in changes:
            print(f"需要同步 {name}")
        return int(bool(changes))

    # 在写入前完成所有检查，直接调用 --stage 时也保留未暂存的编辑。
    originals = {}
    for name, desired in changes:
        path = ROOT / name
        ordinary_path(path)
        original = path.read_bytes() if path.exists() else None
        mode = path.stat().st_mode & 0o777 if path.exists() else 0o644
        if stage and (original is not None or name in indexed):
            expected = read(name) if name in indexed else desired
            if original != expected:
                raise ValueError(f"同步目标含未暂存修改，请先保存或暂存，{name}")
        originals[name] = original, mode

    index_updates = []
    if stage:
        for name, desired in changes:
            oid = git("hash-object", "-w", "--stdin", input=desired).strip()
            mode = indexed.get(name, ("100644", ""))[0]
            index_updates.append(mode.encode() + b" " + oid + b"\t" + os.fsencode(name) + b"\0")

    written = []
    try:
        for name, desired in changes:
            replace_file(ROOT / name, desired, originals[name][1])
            written.append(name)
        if index_updates:
            git("update-index", "-z", "--index-info", input=b"".join(index_updates))
    except (OSError, subprocess.CalledProcessError):
        for name in reversed(written):
            original, mode = originals[name]
            if original is None:
                (ROOT / name).unlink(missing_ok=True)
            else:
                replace_file(ROOT / name, original, mode)
        raise

    for name, _ in changes:
        print(f"已同步{'并暂存' if stage else ''} {name}")
    return 0


def main() -> int:
    """解析同步模式并将可预期的失败报告为命令行错误。"""
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--check", action="store_true", help="仅检查 SHA-256 和托管指令是否一致")
    modes.add_argument("--stage", action="store_true", help="从暂存区读取并同步，将生成内容一并暂存")
    args = parser.parse_args()
    try:
        return synchronize(args.check, args.stage)
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"Skill 公共文件同步失败，{error}\n")


if __name__ == "__main__":
    raise SystemExit(main())
