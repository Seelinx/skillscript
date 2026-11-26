"""离线验证更新识别、安装作用域、静默失败和五秒总超时。"""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parent.parent
pytestmark = pytest.mark.skipif(os.name == "nt", reason="需要 POSIX 模拟命令")

FAKE_NPX = """
import json
import os
from pathlib import Path
import subprocess
import sys
import time

config = json.loads(Path(os.environ["UPDATE_TEST_CONFIG"]).read_text())
arguments = sys.argv[1:]
with open(os.environ["UPDATE_TEST_LOG"], "a") as stream:
    stream.write(json.dumps({"arguments": arguments, "cwd": os.getcwd()}) + "\\n")
assert arguments[:4] == ["--offline", "--no", "--", "skills"]
if arguments[4] == "list":
    time.sleep(config.get("list_delay", 0))
    default_output = config.get("list_output", json.dumps(config["installations"]))
    print(config.get("project_outputs", {}).get(os.getcwd(), default_output) if "-g" not in arguments else default_output)
    sys.exit(config.get("list_code", 0))
if config.get("hang"):
    subprocess.Popen([sys.executable, "-c", "import pathlib, time\\np=pathlib.Path(" +
                      repr(config["heartbeat"]) + ")\\nwhile True:\\n p.write_text(str(time.time()))\\n time.sleep(0.05)"])
    print("↑ " + config["name"] + " has an update", flush=True)
    time.sleep(30)
print(config.get("check_output", "↑ " + config["name"] + " has an update"))
sys.exit(config.get("check_code", 1))
"""


@pytest.fixture
def installation(tmp_path):
    """模拟已安装并有锁文件记录的 Skill，所有 npx 调用留在本地。"""
    project = tmp_path / "project"
    skill = project / ".agents" / "skills" / "example"
    (skill / "scripts").mkdir(parents=True)
    script = skill / "scripts" / "check_skill_update.py"
    shutil.copyfile(ROOT / "tools/check_skill_update.py", script)
    lock = project / "skills-lock.json"
    lock.write_text(json.dumps({"skills": {"example": {"sourceType": "github"}}}))
    home = tmp_path / "home"
    home.mkdir()
    binary = tmp_path / "bin"
    binary.mkdir()
    npx = binary / "npx"
    npx.write_text(f"#!{sys.executable}\n" + FAKE_NPX)
    npx.chmod(0o755)
    config_path = tmp_path / "config.json"
    log = tmp_path / "calls.jsonl"
    env = {
        **os.environ,
        "HOME": str(home),
        "XDG_STATE_HOME": str(tmp_path / "state"),
        "PATH": str(binary) + os.pathsep + os.environ.get("PATH", ""),
        "UPDATE_TEST_CONFIG": str(config_path),
        "UPDATE_TEST_LOG": str(log),
    }
    config = {"name": "example", "installations": [{"name": "example", "path": str(skill)}]}

    def run(interpreter=sys.executable, **overrides):
        config_path.write_text(json.dumps({**config, **overrides}))
        return subprocess.run(
            [interpreter, str(script)], cwd=project, env=env, capture_output=True, text=True, timeout=8
        )

    return SimpleNamespace(
        project=project, skill=skill, script=script, lock=lock, env=env, config=config, log=log, run=run, home=home
    )


def calls(installation):
    return [json.loads(line) for line in installation.log.read_text().splitlines()]


def test_project_update(installation):
    result = installation.run(check_output="\x1b[32m↑ example has an update\x1b[0m\n")
    assert result.returncode == 0 and result.stderr == ""
    assert result.stdout == "SKILL_UPDATE_AVAILABLE example\n"
    invoked = calls(installation)
    assert invoked[0]["arguments"][4:] == ["list", "--json"]
    assert invoked[1]["arguments"][4:] == ["check", "-p", "example"]
    assert all(call["cwd"] == str(installation.project) for call in invoked)


def test_system_python(installation):
    """已有解释器满足 3.12+ 时执行检查，低版本静默跳过。"""
    interpreter = shutil.which("python3")
    if not interpreter:
        pytest.skip("没有系统 python3")
    version = subprocess.check_output([interpreter, "-c", "import sys; print(sys.version_info.minor)"], text=True)
    result = installation.run(interpreter=interpreter)
    assert result.returncode == 0 and result.stderr == ""
    if int(version.strip()) < 12:
        assert result.stdout == ""
        assert not installation.log.exists()
    else:
        assert result.stdout == "SKILL_UPDATE_AVAILABLE example\n"


def test_oversized_output_is_silent(installation):
    result = installation.run(check_output="↑ example has an update\n" + "x" * (1024 * 1024))
    assert result.returncode == 0 and result.stdout == result.stderr == ""


@pytest.mark.parametrize(
    "options",
    [
        {"check_code": 0},
        {"check_output": "✎ example has local changes"},
        {"check_output": "↑ other has an update"},
        {"check_code": 2},
        {"list_output": "invalid JSON"},
        {"list_code": 1},
        {"installations": []},
        {"installations": [{"name": "example", "path": "/missing/skill"}]},
    ],
)
def test_failures_and_non_updates_are_silent(installation, options):
    result = installation.run(**options)
    assert result.returncode == 0 and result.stdout == result.stderr == ""


def test_global_update_and_scope_collision(installation, tmp_path):
    """同名项目记录不能使全局安装检查错误的来源。"""
    global_lock = Path(installation.env["XDG_STATE_HOME"]) / "skills/.skill-lock.json"
    global_lock.parent.mkdir(parents=True)
    global_lock.write_text(installation.lock.read_text())
    other_skill = tmp_path / "another-installation"
    other_skill.mkdir()
    # 项目记录仍然存在，但 list 报告的实际安装位置不同。
    result = installation.run(
        project_outputs={str(installation.project): json.dumps([{"name": "example", "path": str(other_skill)}])}
    )
    assert result.stdout == "SKILL_UPDATE_AVAILABLE example\n" and result.stderr == ""
    invoked = calls(installation)
    assert invoked[-2]["arguments"][4:] == ["list", "--json", "-g"]
    assert invoked[-1]["arguments"][4:] == ["check", "-g", "example"]
    assert invoked[-1]["cwd"] == str(installation.home)


@pytest.mark.parametrize("inner_output", ["invalid JSON", '[{"name":"example","path":"/missing/skill"}]'])
def test_nested_lock_does_not_hide_outer_installation(installation, inner_output):
    inner = installation.skill.parent
    shutil.copyfile(installation.lock, inner / installation.lock.name)

    result = installation.run(project_outputs={str(inner): inner_output})

    assert result.stdout == "SKILL_UPDATE_AVAILABLE example\n" and result.stderr == ""
    invoked = calls(installation)
    assert [call["cwd"] for call in invoked] == [str(inner), str(installation.project), str(installation.project)]
    assert invoked[-1]["arguments"][4:] == ["check", "-p", "example"]


def test_symlink_installation(installation, tmp_path):
    alias = tmp_path / "alias"
    alias.symlink_to(installation.skill, target_is_directory=True)
    result = installation.run(installations=[{"name": "example", "path": str(alias)}])
    assert result.stdout == "SKILL_UPDATE_AVAILABLE example\n"


@pytest.mark.parametrize("source_type", ["local", "node_modules", None, []])
def test_untracked_or_local_source_is_silent(installation, source_type):
    installation.lock.write_text(json.dumps({"skills": {"example": {"sourceType": source_type}}}))
    result = installation.run()
    assert result.returncode == 0 and result.stdout == result.stderr == ""
    assert not installation.log.exists()


def test_missing_npx_is_silent(installation, tmp_path):
    installation.env["PATH"] = str(tmp_path / "empty")
    result = installation.run()
    assert result.returncode == 0 and result.stdout == result.stderr == ""


def test_total_deadline_discards_partial_output_and_kills_descendants(installation, tmp_path):
    heartbeat = tmp_path / "heartbeat"
    started = time.monotonic()
    result = installation.run(list_delay=2, hang=True, heartbeat=str(heartbeat))
    elapsed = time.monotonic() - started
    assert result.returncode == 0 and result.stdout == result.stderr == ""
    assert 4.7 <= elapsed < 6.5, elapsed
    assert heartbeat.exists(), "子进程应在检查阶段启动"
    last = heartbeat.read_text()
    time.sleep(0.25)
    assert heartbeat.read_text() == last, "超时后子进程应已停止"
