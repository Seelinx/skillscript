# skillscript

skillscript 是一个开发和分享 Agent Skills 的项目。每个 Skill 将工作流程和所需的参考资料或执行脚本封装在自己的目录里，可独立安装，并在支持 Agent Skills 的工具中复用。 [Agent Skills 规范](https://agentskills.io/specification)

## 快速开始

每个 Skill 都有独立目录，使用方法和运行要求见该目录内的 `SKILL.md`。 [浏览 Skill 目录](skills/)

准备符合 Skills CLI 要求的 Node.js 和 `npx`。在**要使用 Skill 的项目根目录**运行第一条命令查看可用的 Skill，再将第二条命令中的 `SKILL_NAME` 换成要安装的名称。 [Skills CLI 安装说明](https://github.com/vercel-labs/skills#install-a-skill)

```sh
npx skills add Seelinx/skillscript --list
npx skills add Seelinx/skillscript --skill SKILL_NAME
```

Skills CLI 会根据当前环境检测安装目标或提示选择。也可以用 `--agent AGENT_NAME` 指定目标。安装后，在所选 Agent 中按该工具的 Skill 调用方式描述要完成的任务。 [支持的 Agent](https://github.com/vercel-labs/skills/blob/main/docs/agents.md#supported-agents)

从本地源码安装时，把命令中的 `Seelinx/skillscript` 换成本地仓库的绝对路径。

各 Skill 独立维护版本。按 Git 标签固定版本或更新已安装的 Skill，参阅 [版本与更新指南](docs/skill-releases.md)。

## 本地开发

安装 `uv` 后，在本仓库根目录同步依赖并运行默认的离线测试。

```sh
uv sync --project tools --locked
uv run --project tools --locked pytest -c tools/pyproject.toml test
```

- 了解目录约定、格式化和提交钩子。 [仓库维护规范](AGENTS.md)
- 查找 Skill 的设计说明与维护记录。 [开发文档索引](docs/README.md)
- 查看测试覆盖范围和真实 API 测试的运行方式。 [测试说明](test/README.md)
