"""提供全仓测试共用的仓库路径，并通过 --live 控制真实 API 测试。"""

from pathlib import Path

import pytest


@pytest.fixture(scope="session")
def repo_root():
    return Path(__file__).resolve().parent.parent


def pytest_addoption(parser):
    parser.addoption("--live", action="store_true", help="启用真实 API 测试")


def pytest_collection_modifyitems(config, items):
    """默认跳过带 live 标记的测试。传入 --live 时保留这些用例。"""
    if config.getoption("--live"):
        return
    for item in items:
        if item.get_closest_marker("live"):
            item.add_marker(pytest.mark.skip(reason="真实 API 测试需要 --live"))
