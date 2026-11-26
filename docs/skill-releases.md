# Skill 版本与更新

每个 Skill 在 `SKILL.md` 中用 `metadata.version` 声明发布版本，Git 标签使用 `<skill-name>-v<version>`。例如，`gpt-image-gen-v0.1.0` 对应 `gpt-image-gen` 的 `"0.1.0"`。每个标签指向一个发布提交。按标签安装时，安装的是该提交中的 `skills/<skill-name>/`。用户可按标签复现安装，同一提交也可以承载多个 Skill 各自的发布。 [Agent Skills 规范](https://agentskills.io/specification#metadata-field)

## 发布

1. 按实际改动为该 Skill 选择版本。兼容修复递增 PATCH，兼容新增能力递增 MINOR，版本达到 `1.0.0` 后，破坏已承诺兼容性的改动递增 MAJOR。仓库维护工具的改动单独提交即可。 [SemVer](https://semver.org/lang/zh-CN/)

2. 修改 `metadata.version`，使用字符串形式。验证该 Skill 并提交发版内容。为包含该版本的提交创建附注标签，例如 `git tag -a gpt-image-gen-v0.1.0 -m 'gpt-image-gen 0.1.0' HEAD`。

3. 从仓库根目录运行以下命令，将本地标签中的 Skill 试装到临时项目的共享 `.agents/skills/` 目录。核对 `$preview/project/.agents/skills/gpt-image-gen/SKILL.md` 中的 `metadata.version` 与标签版本一致。 [Vercel Skills CLI 安装文档](https://github.com/vercel-labs/skills/blob/main/docs/commands.md#skills-add) · [安装目标与目录](https://github.com/vercel-labs/skills/blob/main/docs/agents.md#supported-agents)

   ```sh
   preview="$(mktemp -d)" &&
     git clone --no-checkout . "$preview/source" &&
     git -C "$preview/source" checkout --detach refs/tags/gpt-image-gen-v0.1.0 &&
     mkdir "$preview/project" &&
     (
       cd "$preview/project" &&
         npx skills add "$preview/source" --skill gpt-image-gen --agent universal --copy --yes
     )
   ```

4. 试装通过后单独推送对应标签，例如 `git push origin refs/tags/gpt-image-gen-v0.1.0`。发布后的标签保持固定，修正通过新标签发布。 [Git 标签文档](https://git-scm.com/docs/git-tag)

## 安装和更新

### 从默认分支安装

在目标项目的根目录运行。安装其他 Skill 时，替换 `--skill` 后的名称。可用 `--agent AGENT_NAME` 指定目标 Agent，加 `--global` 可全局安装。

```sh
npx skills add 'Seelinx/skillscript' --skill gpt-image-gen
```

该命令从 GitHub 默认分支的 `skills/` 安装指定 Skill，包括已推送但尚未发版的改动。 [Vercel Skills CLI 安装文档](https://github.com/vercel-labs/skills/blob/main/docs/commands.md#skills-add)

### 安装指定发布版本

发布标签推送后，在仓库名后加 `#<skill-name>-v<version>` 安装指定版本。例如，安装 `gpt-image-gen` 的 `0.1.0` 版本。

```sh
npx skills add 'Seelinx/skillscript#gpt-image-gen-v0.1.0' --skill gpt-image-gen
```

### 更新已安装的 Skill

对从 GitHub 默认分支安装的项目级 Skill，在原项目根目录检查更新，再更新指定 Skill。检查或更新全局安装时，将命令中的 `-p` 换成 `-g`。 [Vercel Skills CLI 更新文档](https://github.com/vercel-labs/skills/blob/main/docs/commands.md#skills-update)

```sh
npx skills check -p gpt-image-gen
npx skills update -p gpt-image-gen
```

按标签安装时，用带目标标签的 `npx skills add` 命令切换版本。从本地克隆安装时，先在克隆目录更新代码或切换到所需的提交，再从原项目重新执行本地路径安装命令。重新安装前，先保存已安装文件里的本地改动。

### 自动检查更新

每个 Skill 随包携带独立的 `scripts/check_skill_update.py`，`SKILL.md` 要求 Agent 在任务首次使用该 Skill 时执行一次。检查可与主任务并行，成功结果保留到任务完成。Agent 仅在收到 `SKILL_UPDATE_AVAILABLE <skill-name>` 时，在最终回复末尾提醒「`<skill-name>` 有可用更新」。同一任务对同一 Skill 提醒一次。

脚本使用 Python 3.12+ 的标准库。Agent 优先检查本机可直接调用的 Python，按实际版本选择满足要求的解释器。如果这些解释器均不满足要求，再通过 `uv python find --managed-python --system --no-project --no-python-downloads '>=3.12'` 查找 uv 已安装的解释器。选择完成后，从当前项目目录用解释器路径直接执行 `"<Python 解释器路径>" "<skill-directory>/scripts/check_skill_update.py"`。两种途径均不可用时静默跳过本次检查。

uv 查找命令限定已安装的 uv-managed Python，`--system` 将查找范围限定为虚拟环境之外的解释器，`--no-project` 使查找独立于当前项目，`--no-python-downloads` 将 Python 来源限定为本地安装。此处的 uv 用于补充查找解释器。仓库开发和维护使用 `tools/` 中的 uv 项目，安装后的 Skill 依据自身指令选择运行环境。 [uv Python 查找文档](https://docs.astral.sh/uv/reference/cli/#uv-python-find)

检查脚本从 Skill 安装路径向上查找项目锁文件，再查找全局锁文件。对可能匹配的安装，先运行 `skills list --json` 核对同名条目的实际路径，再按匹配的作用域运行 `skills check -p <skill-name>` 或 `skills check -g <skill-name>`。所有检查步骤共用 5 秒，超时后脚本请求终止检查进程树，并以退出码 `0` 静默结束。计时从检查初始化开始，解释器查找、Python 启动和操作系统调度各有耗时。缺少环境、安装记录、有效输出或上游访问失败时静默结束。

外部工具 npx 需要 Node.js 环境。两次 CLI 调用均使用 `npx --offline --no -- skills ...`，从已安装包或 npm 缓存运行 Skills CLI。上游检查仍可联网。CLI 缓存缺失时，本次检查静默跳过。手工执行一次 `npx skills --version` 可准备缓存。

当前输出识别已按 Skills CLI `1.9.1` 验证，只有检查退出码为 `1` 且出现当前名称的 `↑ <skill-name> has an update` 行时才返回更新标记。CLI 的退出码 `1` 也覆盖本地修改和检查失败，因此脚本同时核对输出内容。上游检查沿用安装记录中的来源和 ref，对应 Skill 内容哈希有变化时可提醒。按固定标签安装时，检查针对该标签。本地路径来源会静默跳过。 [Skills CLI 命令文档](https://github.com/vercel-labs/skills/blob/main/docs/commands.md#skills-check) · [内容哈希说明](https://github.com/vercel-labs/skills#lock-file-content-hash)

POSIX 系统向独立进程组发送终止信号，覆盖该组内的 npx、Skills CLI 和 Git 进程。Windows 异步请求 `taskkill /T /F` 终止进程树，清理结果由操作系统决定。当前超时和子进程清理已在 macOS 上验证。

已用真实 Skills CLI `1.9.1` 在临时项目中从 `file://` Git 来源安装 Skill，验证上游内容保持一致时静默结束，上游提交改变 Skill 内容后返回更新标记。模拟用例另行覆盖作用域识别、静默失败和超时清理。 [公共机制测试](../test/README.md)

#### 维护和分发

在 `tools/check_skill_update.py` 维护脚本，在 `tools/skill_update_instructions.md` 维护共用指令。修改后运行 `uv run --project tools --locked python tools/sync_skill_assets.py`。同步器自动发现所有 `skills/*/SKILL.md`，核对脚本 SHA-256，更新每个 Skill 的独立副本和入口文档中的托管指令。新增 Skill 同样适用。`--check` 可只检查一致性，适用于测试和持续集成。

pre-commit 中的 `sync-skill-assets` 是第一个钩子，每次提交均运行。它从暂存区读取源脚本、指令模板和 Skill 清单，自动修复副本、更新托管指令并将生成内容暂存，随后执行格式检查。pre-commit 负责临时收起并恢复已跟踪文件的未暂存改动。直接执行同步器的 `--stage` 时，若同步需要覆盖目标中的未暂存改动，同步会提前报错。标记以外的 Skill 正文由作者维护。
