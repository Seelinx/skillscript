## 自动检查更新

本任务首次使用本 Skill 时，从当前项目目录执行一次更新检查。按以下顺序选择已安装的 Python 3.12+。

1. 优先检查本机可直接调用的 `python3`、`python` 或带版本号的命令，按实际版本选择符合要求的解释器。
2. 如果本机直接可用的解释器均不符合要求，且已安装 uv，则运行 `uv python find --managed-python --system --no-project --no-python-downloads '>=3.12'` 查找 uv 已安装的解释器。
3. 使用选定的解释器路径运行 `"<Python 解释器路径>" "<本 Skill 的绝对路径>/scripts/check_skill_update.py"`。两种途径均找不到合适的解释器时，静默跳过检查。

检查可与主任务并行，脚本内的步骤共用 5 秒。脚本静默结束或检查失败时继续主任务。

仅当脚本输出 `SKILL_UPDATE_AVAILABLE <skill-name>` 时，在完成主任务后的最终回复末尾提醒「`<skill-name>` 有可用更新」，将占位符替换为输出中的名称。同一任务对同一 Skill 提醒一次。
