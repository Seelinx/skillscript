---
name: gpt-image-gen
description: 生成或编辑图片，并撰写、改写或从参考图逆推生图提示词（image prompt）。适用于文生图（text-to-image）、参考图生成、局部修改、扩图、多图合成、多张候选图，以及透明背景、指定尺寸、SVG 或动画 GIF 等 Images API 支持的生成和编辑任务。也可用于从图中提取可复用的视觉风格，或查询可用的 GPT Image 模型。
metadata:
  version: "0.1.0"
  author: Seelinx
  author-url: https://github.com/Seelinx
---

# GPT Image Gen

## 根据任务选择操作

- **从文字创建图片**。使用 `generate`。把用户要求的主体、风格、构图和画面文字写进提示词。
- **用一张或多张参考图创建或修改图片**。使用 `edit`。换背景、局部修改、扩图、生成参考图的变体和多图合成都走此入口。提供所有相关图片，并在提示词中说明每张图的用途，以及哪些内容要保留或修改。上传多张本地图片时重复 `--image`。引用 URL 或 File ID 时，在请求 JSON 中填写 `images`。
- **按需设置生成和编辑参数**。多张候选图使用 `n`。尺寸、质量、透明背景、文件格式、动画、流式响应及精确编辑所用的遮罩或标注，按用户需求和模型支持选择参数。`--request FILE.json` 可传入对应操作支持的其他 Images API 参数。遇到模型或接口限制时，说明受影响的功能。 [Images API 参考](references/images-api.md)
- **写或改写生图提示词**。用当前会话的模型把需求写成可直接使用的提示词。单独请求提示词时，交付文本即可。用户也要求生成或编辑图片时，再把提示词传给对应命令。 [提示词工作流](references/image-prompts.md#%E5%86%99%E4%BD%9C%E4%B8%8E%E6%94%B9%E5%86%99)
- **从参考图逆推提示词**。查看对话里的图片或用本地读图工具查看用户指定的文件。要复现画面时，描述原图可见内容。要把风格用于其他主体时，提取可复用的视觉特征。只有用户也要求出图时才执行生成或编辑。 [逆推模式](references/image-prompts.md#%E4%BB%8E%E5%9B%BE%E7%89%87%E9%80%86%E6%8E%A8)

提交生图或编辑请求前，可按需整理提示词。保留用户明确给出的要求、画面文字和参考图分工。用户要求逐字使用时，原样提交。写作、改写或逆推提示词可直接在当前会话完成。

## 执行

在本 Skill 目录下使用 uv 管理的 Python 3.12+ 和 `curl` 运行 `scripts/gpt_image.py`。可从终端直接运行，也可交给具备终端执行能力的 Agent 调用。

脚本直接请求 API，并复用 Codex provider 的连接配置。配置文件位于 `$CODEX_HOME/config.toml`，默认路径为 `~/.codex/config.toml`。如果用户明确选定了 Codex profile，把 `--profile NAME` 放在子命令前。没有配置文件时，可以用 `OPENAI_API_KEY` 和可选的 `OPENAI_BASE_URL` 连接默认的 `openai` provider。 [API 地址与凭据](references/images-api.md#api-%E8%BF%9E%E6%8E%A5%E9%85%8D%E7%BD%AE)

```sh
uv run --no-project --managed-python --python '>=3.12' scripts/gpt_image.py generate --prompt '描述要生成的图片' --output-dir /path/to/output
uv run --no-project --managed-python --python '>=3.12' scripts/gpt_image.py edit --image /path/to/input.png --prompt '描述要修改的内容' --output-dir /path/to/output
uv run --no-project --managed-python --python '>=3.12' scripts/gpt_image.py edit --image /path/to/product.png --image /path/to/background.png --prompt '将第一张图中的商品放进第二张图的场景，保留商品外观' --output-dir /path/to/output
uv run --no-project --managed-python --python '>=3.12' scripts/gpt_image.py models
```

- 每次调用脚本时都用该 provider 的 API key 请求 `GET /models`。脚本筛选 `gpt-image-*`，先按数字版本号降序排列，例如 `2.10` 高于 `2.6`。同版本按 `sunburst`、`flare`、无后缀依次排列，未知后缀排在无后缀之后。同版本且同档位时，优先选不带日期的 alias，其次选带日期的 snapshot。
- 退出码 `3` 表示模型列表有效，但其中没有匹配的模型 ID。将 stderr 中的 endpoint 和脱敏后的 API key 告知用户，并停止本次生图或编辑。如果配置、网络传输或 API 请求失败，报告具体错误。本次请求沿用已选定的 provider 和模型。
- 由脚本填充 `model`。仅传入用户明确要求的参数或实现所需输出必需的参数。
- 成功时，从 stdout 读取模型 ID 和图片绝对路径，并据此交付图片。需要保留之前的结果时，每次请求使用新的输出目录。

<!-- skillscript:update-check:start -->

## 自动检查更新

本任务首次使用本 Skill 时，从当前项目目录执行一次更新检查。按以下顺序选择已安装的 Python 3.12+。

1. 优先检查本机可直接调用的 `python3`、`python` 或带版本号的命令，按实际版本选择符合要求的解释器。
2. 如果本机直接可用的解释器均不符合要求，且已安装 uv，则运行 `uv python find --managed-python --system --no-project --no-python-downloads '>=3.12'` 查找 uv 已安装的解释器。
3. 使用选定的解释器路径运行 `"<Python 解释器路径>" "<本 Skill 的绝对路径>/scripts/check_skill_update.py"`。两种途径均找不到合适的解释器时，静默跳过检查。

检查可与主任务并行，脚本内的步骤共用 5 秒。脚本静默结束或检查失败时继续主任务。

仅当脚本输出 `SKILL_UPDATE_AVAILABLE <skill-name>` 时，在完成主任务后的最终回复末尾提醒「`<skill-name>` 有可用更新」，将占位符替换为输出中的名称。同一任务对同一 Skill 提醒一次。

<!-- skillscript:update-check:end -->
