# OpenAI Images API

## API 连接配置

脚本通过 `curl` 直接请求模型与图像 API，复用 Codex provider 的 API 地址、凭据、查询参数和请求头。自定义 provider 使用其 `base_url`。默认 `openai` provider 依次使用 `openai_base_url`、`OPENAI_BASE_URL` 和 `https://api.openai.com/v1`。如果 base URL 仅包含 origin（协议、主机及可选端口），补上 `/v1`。如果已配置路径，则沿用该路径。 [Codex 配置参考](https://developers.openai.com/codex/config-reference)

配置 `env_key` 时，相应环境变量必须有值。未配置 `env_key` 时，脚本先读取 `experimental_bearer_token`。默认 `openai` provider 和启用 `requires_openai_auth` 的 provider 还可依次从环境变量或 Codex `auth.json` 读取 `OPENAI_API_KEY`。脚本通过 stdin 将凭据传给 `curl`，并用同一套认证查询模型和请求图片。此流程要求使用 API key。仅有 ChatGPT OAuth token 或仅存于操作系统钥匙串（OS keychain）的凭据时，脚本无法取得所需的 API key。

## API 路径与输入

| HTTP 方法与路径            | 请求                                                                                                              |
| -------------------------- | ----------------------------------------------------------------------------------------------------------------- |
| `GET /models`              | 响应中的 `data[].id` 为模型 ID。CLI 选择符合条件且排序最高的 ID。                                                 |
| `POST /images/generations` | JSON 请求包含 `model` 和 `prompt`。在 JSON 中提供 `prompt`，或使用 `--prompt`。                                   |
| `POST /images/edits`       | JSON 请求包含 `images` 和 `prompt`。multipart 请求包含 `image[]` 文件和 `prompt`。两种请求均由 CLI 填入 `model`。 |

需要生成参考图的变体时，走 `/images/edits` 并说明变化方向。旧版 `/images/variations` 已停用。 [Images API 参考](https://developers.openai.com/api/reference/resources/images?translationFallback=zh-Hans)

用 `--request FILE.json` 传入 JSON。提示词最多 32,000 个字符。以 JSON 请求编辑时，`images` 包含 1–16 项。每项必须且只能包含 `image_url`（图片 URL 或 base64 data URL）和 `file_id` 中的一个字段。可选的 `mask` 和 `markup` 也使用相同的引用结构。以 multipart 请求编辑时，用 `--image` 指定本地文件，多张图片可重复该参数。需要本地遮罩或标注时，另选 `--mask` 或 `--markup`。其他标量 API 字段仍可通过 `--request` 传入。 [列出模型](https://developers.openai.com/api/reference/resources/models/methods/list) · [生成图片](https://developers.openai.com/api/reference/resources/images/methods/generate) · [编辑图片](https://developers.openai.com/api/reference/resources/images/methods/edit)

## 请求参数

| 字段                               | 取值与模型限制                                                                                                                                                                                                                                                                    |
| ---------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `n`                                | 生成 1–10 张图片，默认 1 张。SVG 要求 `n=1`。                                                                                                                                                                                                                                     |
| `size`                             | `auto`、`1024x1024`、`1536x1024` 或 `1024x1536`。支持自定义尺寸的较新模型接受 `WIDTHxHEIGHT`，具体像素数和边长上限取决于模型。GPT Image 2.5/2.6 Sunburst 和 Flare 的静态位图要求宽、高均为 16 的倍数，宽高比范围为 1:3 到 3:1，每边最多 3840 像素，总像素数为 655,360–8,294,400。 |
| `quality`                          | `auto`、`low`、`medium` 或 `high`。GPT Image 2.5/2.6 Sunburst 和 Flare 也支持 `xhigh` 和 `max`。                                                                                                                                                                                  |
| `complexity`                       | 支持此参数的模型可选 `low`、`medium` 或 `high`。该参数控制图像规划，与 `quality` 独立。GPT Image 2.6 默认为 `high`。                                                                                                                                                              |
| `background`                       | 模型支持时，可选 `auto`、`opaque` 或 `transparent`。透明背景使用 `png` 或 `webp`。                                                                                                                                                                                                |
| `output_format`                    | 默认 `png`，也可选 `jpeg` 或 `webp`。使用 `gif` 或 `svg` 需要模型支持和相应权限。                                                                                                                                                                                                 |
| `output_compression`               | JPEG 或 WebP 的压缩参数，取 0–100 的整数。                                                                                                                                                                                                                                        |
| `frame_count`、`frame_duration_ms` | 仅用于 GIF。帧数为 2–16，默认 9。帧延时单位为毫秒，默认 200。尺寸和帧数须符合模型限制。官方指南列出的帧延时范围为 20–2000 ms，按最接近的 10 ms 取整。                                                                                                                             |
| `svg`                              | 生成 SVG 时，如果已启用 author model selection，则设置 `svg.model`，也可传入 `svg.reasoning.effort`。SVG author model 与顶层 `model` 选定的 GPT Image 模型分别设置。                                                                                                              |
| `stream`、`partial_images`         | `stream` 为 `true` 时使用 SSE，可请求 0–3 张预览图片。CLI 读取响应并保存完成后的图片。                                                                                                                                                                                            |
| `input_fidelity`                   | 仅用于编辑。GPT Image 1.5 支持 `low` 和 `high`。GPT Image 1 Mini 支持 `low`。使用 GPT Image 2 时省略该字段，其他模型先查对应文档。                                                                                                                                                |
| `mask`                             | 仅用于编辑。用 alpha mask 标出第一张图片中需要编辑的区域。遮罩尺寸须与输入图片一致，格式和大小遵循所选模型的限制。                                                                                                                                                                |
| `markup`                           | 仅用于编辑。使用与第一张输入图片对齐的透明 PNG 标注层。适用于支持此功能的 GPT Image 2.5/2.6 模型。`markup` 与 `mask` 二选一。                                                                                                                                                     |
| `moderation`                       | `auto`（默认）或 `low`。                                                                                                                                                                                                                                                          |
| `safety_identifier`                | 可选的稳定标识符，最多 128 个字符。发送前对最终用户标识符做哈希处理。已弃用的 `user` 作为 fallback。                                                                                                                                                                              |

生成 SVG 时使用 `/images/generations`，省略 `stream`、`partial_images` 和 `output_compression`。使用 GIF 时，省略流式、预览、遮罩和压缩参数。请把风格要求写在 `prompt` 中。GPT Image 返回 base64，省略旧版 `response_format` 和 `style` 字段。参数和格式的可用性取决于所选模型和 provider。 [OpenAI 生图指南](https://developers.openai.com/api/docs/guides/image-generation) · [GPT Image 2.6 Sunburst](https://developers.openai.com/api/docs/models/gpt-image-2.6-sunburst)

## 响应与示例

对每个 `data[].b64_json` 进行 base64 解码，并使用与 `output_format` 对应的文件扩展名。SSE 生成事件为 `image_generation.partial_image` 和 `image_generation.completed`，编辑事件为 `image_edit.partial_image` 和 `image_edit.completed`。`completed` 事件包含最终的 `b64_json`。API 还可返回 `usage` 和 `svg_usage`。CLI 保存最终图片并输出文件路径。 [生成响应结构](https://developers.openai.com/api/reference/resources/images/methods/generate) · [编辑响应结构](https://developers.openai.com/api/reference/resources/images/methods/edit)

用于 `generate --request FILE.json` 的 JSON 示例

```json
{
  "prompt": "一幅水彩插画，画面中花店店员和骑自行车的快递员一起捧着一束花。",
  "size": "1024x1536",
  "quality": "medium",
  "output_format": "webp",
  "output_compression": 85
}
```

用于 `edit --request FILE.json` 的 JSON 示例

```json
{
  "prompt": "把蓝色花瓶替换成黄色陶瓷碗。",
  "images": [{"file_id": "file-image-id"}],
  "mask": {"file_id": "file-mask-id"},
  "output_format": "png"
}
```
