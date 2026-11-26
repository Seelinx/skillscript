# GPT Image Gen 开发说明

## 当前设计

生成、编辑和模型查询由 Python 脚本处理。脚本复用 Codex provider 的 API 连接配置，通过 `curl` 查询模型并调用 Images API。脚本可由具备终端执行能力的 Agent 调用，也可从终端直接运行。写提示词、改写和图片逆推由当前会话完成。只有任务要求生成或编辑图片时，才进入出图流程。 [Skill 入口](../../../skills/gpt-image-gen/SKILL.md) · [请求参数与限制](../../../skills/gpt-image-gen/references/images-api.md) · [脚本](../../../skills/gpt-image-gen/scripts/gpt_image.py)

## 技术取舍

| 决定                                        | 理由与代价                                                                                                                                                                                                                                                   |
| ------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| 用 Python 标准库和 `curl` 直接请求 REST API | 目前只需要发现模型、生成和编辑，现有实现可以覆盖代理配置、multipart 上传和 SSE 最终结果。独立安装的 Skill 可以用 uv 管理的 Python 和 `curl` 运行，代价是项目自行维护传输、错误和响应解析。官方 Python SDK 能统一这些工作，但会引入依赖，也需要明确重试行为。 |
| 在当前会话处理提示词与读图                  | 用户只要提示词时可直接返回文本。用户要求出图时，再提交整理好的提示词。逆推借鉴 Qebb Canvas 的复现画面和提取风格两种用法。当前方案依赖会话的读图能力，所得提示词是根据可见内容推导的。                                                                        |

[OpenAI Python SDK](https://github.com/openai/openai-python) · [提示词和逆推规则](../../../skills/gpt-image-gen/references/image-prompts.md)

## 维护时重点检查的行为

| 改动位置           | 检查重点                                                                                                                                                                |
| ------------------ | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 模型发现           | 用模拟模型列表比较 `2.10` 和 `2.6`，再验证同版本下后缀的优先级。列表有效且无匹配模型时，应以退出码 `3` 停止，并且没有生成或编辑请求。把这条路径与 HTTP 请求失败区分开。 |
| 编辑输入和结果     | 多张本地图片按传入顺序上传，使提示词中的「第几张图」指向正确。检查普通 JSON 和 SSE 响应的最终图片能保存，已有输出文件得到保留。                                         |
| Skill 触发与提示词 | 分别检查普通生图、单独改写和参考图逆推。提示词任务应能交付可用文本。使用用户指定的画面文字时，检查字词、标点和语言是否保留。                                            |

## 运行测试

在仓库根目录运行。离线用例通过 CLI 和 `curl` 请求回环 HTTP 服务，使用临时 `CODEX_HOME`、测试 API key 和临时输出目录。用例覆盖模型排序与筛选、错误脱敏与停止条件、JSON 生成和编辑、多图与遮罩上传、SSE 最终图片、无效响应和写入冲突。 [仓库测试说明](../../../test/README.md)

```sh
uv run --project tools --locked pytest -c tools/pyproject.toml test/skills/gpt-image-gen
```

真实用例需要显式启用，使用当前进程的 `CODEX_HOME`（默认 `~/.codex`）及脚本的 provider、profile 和 API key 读取流程。需要 `curl`，以及支持模型列表、图片生成和编辑、Chat Completions 图像输入和工具调用的 API。请求使用合成样例。文本评估使用从模型列表中选出的最高数字版本 `gpt-<version>-sol`。缺少必要配置或凭据、权限不足、模型缺失或 API 请求失败，都会使相关测试失败。 [API 连接配置](../../../skills/gpt-image-gen/references/images-api.md#api-%E8%BF%9E%E6%8E%A5%E9%85%8D%E7%BD%AE)

```sh
uv run --project tools --locked pytest -c tools/pyproject.toml test/skills/gpt-image-gen --live -m live -s
```

- **提示词流程。** 将实际 Skill 指令、提示词参考和图像工具定义交给文本模型。验证改写保留画面文字，逆推识别参考图的主体和背景，风格提取使用主体占位，并核对这三种请求都未触发生图工具。如需评估某个 Agent 能否自动发现和选择该 Skill，可在该 Agent 中用代表性请求另测。 [提示词和逆推规则](../../../skills/gpt-image-gen/references/image-prompts.md)
- **生图和编辑。** 明确要求生图时，检查文本模型选择了生图工具，再将它给出的提示词传给真实 CLI。另跑一次本地图像上传编辑。两条路径都检查 PNG 格式、尺寸和保存路径。产物保存在 pytest 的临时目录，画面质量可查看实际输出。

## 待评估

- **更广的提示词质量评估。** 用不同题材和输入难度的样例对比新旧 Skill，观察复杂构图约束、可读文字和参考图分工是否保留。
- **流式预览。** 当前脚本读取 SSE，保存完成后的图片。若有在等待期间展示预览的需求，再评估预览文件如何交付、失败后如何清理。

## 参考资料

- 判断何时使用 Images API 或 Responses API。 [OpenAI 图像生成指南](https://developers.openai.com/zh-Hans/api/docs/guides/image-generation)
- 查阅画面文字、参考图分工和局部编辑的提示词示例。 [OpenAI 图像提示词指南](https://developers.openai.com/zh-Hans/api/docs/guides/image-prompting)
- 核对请求字段、响应结构和旧端点状态。 [Images API Reference](https://developers.openai.com/api/reference/resources/images?translationFallback=zh-Hans)
