# AGENTS.md

## 仓库范围

- 本仓库在 `skills/<skill-name>/` 维护可复用的 Agent Skills。入口为 `SKILL.md`。把特定任务的详细说明放在对应 Skill 的 `references/`，把可重复执行的逻辑放在 `scripts/`。
- 在 `docs/skills/<skill-name>/` 记录能帮助后续维护者理解、修改、验证或接手 Skill 的开发知识。收录和组织方式见 [开发文档索引](docs/README.md)。
- 各 Skill 在自己的文档中说明所需的运行环境、工具和凭据来源。通用安装说明应支持使用者选择目标 Agent。
- 本文件适用于整个仓库。改动子目录前，检查该路径上是否有更具体的 `AGENTS.md` 或 `AGENTS.override.md`，并遵循适用范围内最具体的说明。 [AGENTS.md 开放格式](https://agents.md/)

## 本地开发环境

仓库的 Python 维护工具统一使用 `tools/` 下的 uv 项目。uv 管理 Python 解释器、`tools/.venv` 和工具依赖。最低支持 Python 3.12，`tools/.python-version` 指定日常开发版本。从仓库根目录用 `uv run --project tools --locked` 执行维护命令。依赖变更使用 `uv add --project tools` 或 `uv remove --project tools`，并一起提交 `tools/pyproject.toml` 和 `tools/uv.lock`。本节约定适用于仓库开发和维护，安装后的 Skill 按各自的入口说明选择运行环境。 [uv 项目环境](https://docs.astral.sh/uv/concepts/projects/sync/)

新克隆仓库后，先安装 uv，再在仓库根目录执行以下命令。同步时 uv 会按需安装指定的 Python 版本。

```sh
uv sync --project tools --locked
uv run --project tools --locked python tools/install_pre_commit.py
```

安装脚本先验证配置，再安装本地 Git pre-commit 钩子。安装后仍会运行已有的同名钩子。若 Git 配置了 `core.hooksPath`，pre-commit 会拒绝安装，应先确认该路径由谁管理。 [uv 安装](https://docs.astral.sh/uv/getting-started/installation/) · [pre-commit 文档](https://pre-commit.com/)

## 格式化与提交

Markdown 使用 [`.mdformat.toml`](.mdformat.toml) 配置的 CommonMark 和 GitHub Flavored Markdown 格式，保留段落手动换行、YAML frontmatter 和代码块示例的排版。Python 使用 [`tools/ruff.toml`](tools/ruff.toml) 配置的 Ruff 格式。以下命令默认格式化 Git 已跟踪或未被忽略的 `.md`、`.py` 和 `.pyi` 文件。可在命令末尾指定文件，或加 `--check` 只检查。

```sh
uv run --project tools --locked python tools/format_markdown.py
uv run --project tools --locked python tools/format_python.py
```

提交钩子先同步公共更新检查资源，再检查本次暂存的 Markdown 和 Python 文件。同步器从暂存区读取检查脚本、指令模板和全部 `skills/*/SKILL.md`，核对脚本 SHA-256，并自动修复和暂存副本及托管指令。格式检查失败时，运行对应格式化命令，检查差异并重新暂存后再提交。使用 `uv run --project tools --locked pre-commit run --all-files` 在全仓运行钩子。 [Git pre-commit 钩子](https://git-scm.com/docs/githooks#_pre_commit)

## Skill 公共资源

更新检查脚本在 `tools/check_skill_update.py` 维护，指令模板在 `tools/skill_update_instructions.md` 维护。`tools/sync_skill_assets.py` 自动发现 `skills/*/SKILL.md`，将脚本分发到各 Skill 的 `scripts/check_skill_update.py`，并更新入口文档中 `skillscript:update-check` 标记之间的指令。新建 Skill 后运行同步命令即可获得同一机制。执行细节和兼容性见 [自动检查更新](docs/skill-releases.md#%E8%87%AA%E5%8A%A8%E6%A3%80%E6%9F%A5%E6%9B%B4%E6%96%B0)。

```sh
uv run --project tools --locked python tools/sync_skill_assets.py
uv run --project tools --locked python tools/sync_skill_assets.py --check
```

默认命令同步工作区，`--check` 检查一致性，`--stage` 供提交钩子使用。直接调用 `--stage` 时，如果待同步目标含未暂存修改，同步器会退出并保留原内容。

## 文档语言与语义

- 仓库 Markdown 使用 UTF-8，正文和 Skill 的 `description` 以简体中文为主。统一使用官方英文产品名和技术名词。保留 `SKILL.md`、`AGENTS.md`、YAML 键、Skill ID、模型 ID、API 路径和字段、命令及参数、环境变量、协议事件名等可被查找、解析或执行的字面值。示例中的自然语言可翻译。 [Agent Skills 规范](https://agentskills.io/specification)
- `description` 写清 Skill 的能力和触发条件。中英文请求常用的英文关键词可直接嵌入中文描述。保留现有触发范围和调用方式。占位文档继续标明占位状态。
- 翻译时保留规则的约束强度和作用域。`MUST` 译为「必须」，`MUST NOT` 译为「不得」，`SHOULD` 译为「应」，`MAY` 译为「可以」。逐条核对触发条件、执行顺序、优先级、默认值、例外和停止条件。用明确的「如果……，则……」描述分支，并明确停止的是哪项操作。
- 如果中文表述可能导致不同的执行结果，在同一条规则中保留必要的英文原词或原句作为消歧依据。以原有规则、正式规范或可执行接口为依据，统一两种表述的含义。用可核对的条件、动作和示例表达关键规则。

## Python 脚本入口

仓库中可独立执行的 Python 脚本，包括 `tools/` 维护入口和各 Skill 随包分发的脚本，必须在首行使用 `#!/usr/bin/env python3`，随后添加 PEP 723 `script` 注释块，显式声明 `requires-python` 和 `dependencies`。Python 最低版本为 3.12，按脚本实际使用的语言特性和标准库接口声明版本要求。只有标准库依赖时使用空列表，有第三方依赖时填写对应的 PEP 508 依赖声明。辅助模块和测试模块由调用入口或测试环境管理依赖。 [内联脚本元数据规范](https://packaging.python.org/en/latest/specifications/inline-script-metadata/)

```python
#!/usr/bin/env python3
# /// script
# requires-python = ">=3.12"
# dependencies = []
# ///

"""简述脚本职责。"""
```

用一个空行分隔元数据块和模块 docstring。测试通过 `if __name__ == "__main__":` 或 Python shebang 发现独立入口，检查 shebang、元数据位置、TOML 结构、PEP 440 版本说明符和 PEP 508 依赖语法。shebang 在 Unix 系统直接执行脚本时选择 `PATH` 中的 `python3`，使用 `./script.py` 还需设置可执行权限。

维护脚本的元数据须包含脚本通过子进程调用的 Python 工具，Markdown 格式化入口还须包含仓库使用的 mdformat 插件。依赖范围与 `tools/pyproject.toml` 中的对应声明同步维护。维护者更改脚本时须核对版本要求和依赖声明是否覆盖实际用到的接口。

支持 PEP 723 的运行器可根据元数据选择环境并准备依赖。Python 直接运行脚本时将元数据视为注释。仓库维护通过 `uv run --project tools --locked python tools/<script>.py` 使用项目锁定环境，安装后的 Skill 按各自指令选择实际解释器。更新检查脚本直接调用选定的解释器，并在较低版本的 Python 下静默退出。 [uv 脚本指南](https://docs.astral.sh/uv/guides/scripts/)

## 代码注释与文档字符串

- Python 脚本和测试模块在文件顶部用 docstring 简述职责。测试模块按需说明覆盖范围和特殊启用条件。
- 函数和类的 docstring 说明调用者需要知道的契约，按需交代返回值、异常、副作用和前置条件。 [PEP 257](https://peps.python.org/pep-0257/)
- 代码旁的注释解释实现动机、兼容性约束和不易从代码看出的行为。避免复述语句或断言。行为变更时，检查并同步更新相关注释和 docstring。 [PEP 8](https://peps.python.org/pep-0008/#comments)
- 注释和 docstring 以简体中文为主。命令、参数、字段和协议名保留原文，中文可能产生歧义时补充英文术语。

## 维护与验证

- 修改 Skill 文档后，检查 YAML frontmatter 可解析、`name` 与目录名一致、相对链接有效、命令和示例符合实际接口。可用时，运行 `skill-creator` 提供的 `quick_validate.py <skill-directory>`，并用 `git diff --check` 检查改动。
- 翻译已有文档时，对照原文检查成功、失败和边界条件是否会导向同一动作。改动执行逻辑时，按实际入口验证受影响的路径。
- 修改 Skill 后，从仓库根目录运行 `uv run --project tools --locked pytest -c tools/pyproject.toml test`。真实 API 测试通过 `--live` 显式启用。 [Skill 测试说明](test/README.md)
- 各 Skill 独立维护版本。发版时核对 `SKILL.md` 的 `metadata.version` 和 Git 标签，并用 `npx skills` 在临时项目中试装。 [Skill 版本与更新](docs/skill-releases.md)
