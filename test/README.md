# Skill 测试

在仓库根目录运行。测试依赖由 `tools/pyproject.toml` 和 `tools/uv.lock` 管理，Skill 专属用例放在 `test/skills/<skill-name>/`。

```sh
uv run --project tools --locked pytest -c tools/pyproject.toml test
```

默认运行全仓元数据检查和离线回归。Skill 元数据检查会发现 `skills/` 下的各个 Skill，核对入口、名称、描述、版本和相对文件链接。只运行某个 Skill 的测试时，将命令末尾的 `test` 换成 `test/skills/<skill-name>`。

`test_python_scripts.py` 通过 `__main__` 入口或 Python shebang 自动发现 Git 跟踪及未忽略的独立脚本。测试检查首行 shebang、唯一的 PEP 723 元数据块及其位置、TOML 结构、PEP 440 版本说明符和 PEP 508 依赖语法，并核对维护脚本声明的依赖范围与 `tools/pyproject.toml` 一致。维护者核对版本和依赖是否覆盖脚本实际用到的接口。

公共更新机制的回归位于 `test_skill_updates.py` 和 `test_sync_skill_assets.py`。前者使用 Python 脚本模拟 npx，验证更新识别、作用域和 5 秒总超时后的子进程清理，需要 POSIX 环境。后者在临时 Git 仓库验证脚本及指令分发、暂存边界和真实 pre-commit 提交，并检查当前仓库的副本一致性。

## 真实 API 测试

`--live` 启用带 `live` 标记的用例。可以加 `-m live` 只运行这些用例。服务、凭据和运行方式见对应 Skill 的开发文档。 [开发文档索引](../docs/README.md)

[Agent Skills 评估指南](https://agentskills.io/skill-creation/evaluating-skills) · [pytest 临时目录](https://docs.pytest.org/en/stable/how-to/tmp_path.html)
