"""验证文本评估模型的选择，并通过真实 API 测试 GPT Image Gen。

使用 --live 启用提示词改写、逆推、风格提取及图像生成和编辑用例。
"""

import base64
import importlib.util
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
SKILL = ROOT / "skills/gpt-image-gen"
SOL_MODEL = re.compile(r"gpt-([0-9]+(?:\.[0-9]+)*)-sol")
IMAGE_TOOL = {
    "type": "function",
    "function": {
        "name": "gpt_image_cli",
        "description": "调用 Skill 的本地生图或编辑脚本，提交图像请求并保存结果。",
        "parameters": {
            "type": "object",
            "properties": {
                "operation": {"type": "string", "enum": ["generate", "edit"]},
                "prompt": {"type": "string"},
            },
            "required": ["operation", "prompt"],
            "additionalProperties": False,
        },
    },
}


def latest_sol(models):
    """从完整匹配 gpt-<version>-sol 的模型中，按数字版本选出最新版本。"""
    ranked = [
        (tuple(int(part) for part in match[1].split(".")), model)
        for model in models
        if (match := SOL_MODEL.fullmatch(model))
    ]
    return max(ranked)[1] if ranked else None


@pytest.mark.parametrize(
    ("models", "expected"),
    [
        (["gpt-6.9-sol", "gpt-6.10-sol", "gpt-7-sol-preview", "gpt-7-astra", "gpt-image-9"], "gpt-6.10-sol"),
        (["gpt-6.10-sol", "gpt-7-sol"], "gpt-7-sol"),
        (["gpt-7-sol-2026-11-01", "gpt-7-astra"], None),
    ],
)
def test_sol_model_selection(models, expected):
    assert latest_sol(models) == expected


@pytest.fixture(scope="module")
def live_skill_model():
    """用实际 Skill 指令评估文本模型的回答及工具选择。"""
    spec = importlib.util.spec_from_file_location("gpt_image", SKILL / "scripts/gpt_image.py")
    image = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(image)
    try:
        connection = image.codex_connection(None)
        models = image.read_json(image.api_call(connection, "models"), "模型列表")
    except image.ImageError as error:
        pytest.fail(str(error), pytrace=False)
    assert isinstance(models.get("data"), list), "provider 没有返回模型列表"
    model = latest_sol(
        item["id"] for item in models["data"] if isinstance(item, dict) and isinstance(item.get("id"), str)
    )
    assert model, "当前 Codex provider 没有可用的 gpt-<version>-sol 模型"
    print(f"文本评估模型 {model}")

    # 提取入口正文并展开提示词参考，让模型在一次请求中获得执行所需的指令。
    entry = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    instructions = entry.split("---", 2)[2].strip()
    instructions += "\n\n" + (SKILL / "references/image-prompts.md").read_text(encoding="utf-8")
    instructions += "\n\n需要实际生成或编辑图像时，gpt_image_cli 对应 Skill 中的本地脚本。"

    def run(query, png=None):
        user = [{"type": "text", "text": query}]
        if png:
            encoded = base64.b64encode(png).decode()
            user.append({"type": "image_url", "image_url": {"url": f"data:image/png;base64,{encoded}"}})
        payload = {
            "model": model,
            "messages": [{"role": "system", "content": instructions}, {"role": "user", "content": user}],
            # 暴露工具定义供模型选择，是否执行脚本由测试用例决定。
            "tools": [IMAGE_TOOL],
            "tool_choice": "auto",
        }
        try:
            result = image.read_json(image.api_call(connection, "chat/completions", payload), "文本响应")
        except image.ImageError as error:
            pytest.fail(str(error), pytrace=False)
        assert result.get("choices"), f"{model} 未返回 choices"
        choice = result["choices"][0]
        assert choice.get("finish_reason") in {"stop", "tool_calls"}, f"{model} 没有正常完成回答"
        return choice["message"]

    return run


@pytest.mark.live
def test_live_rewrite_preserves_text_and_does_not_generate(live_skill_model):
    result = live_skill_model(
        "帮我把提示词改完整：冬夜海报，雪地里一间橙色小屋，画面必须逐字写「初雪·07」。这次只要改写后的中文提示词。"
    )
    assert not result.get("tool_calls")
    text = result["content"]
    assert "初雪·07" in text and "橙色" in text and "小屋" in text


@pytest.mark.live
def test_live_reverse_prompt_describes_reference_without_generating(live_skill_model, reference_png):
    result = live_skill_model("逆推这张图，用中文给我一段可直接复现画面的生图提示词。", reference_png)
    assert not result.get("tool_calls")
    text = result["content"]
    assert "红" in text and "蓝" in text and ("方形" in text or "方块" in text or "正方" in text)


@pytest.mark.live
def test_live_style_extraction_leaves_subject_placeholder(live_skill_model, reference_png):
    result = live_skill_model("只提取这张图的视觉风格，主体用 [主体] 占位，用中文给出提示词。", reference_png)
    assert not result.get("tool_calls")
    text = result["content"]
    assert "[主体]" in text and "红色方块" not in text and "红色正方形" not in text


@pytest.fixture
def generate_live_png(image_cli, tmp_path):
    request = tmp_path / "image-request.json"
    request.write_text('{"quality":"low","size":"1024x1024","output_format":"png"}', encoding="utf-8")
    output = tmp_path / "output"

    def run(operation, prompt, *arguments):
        image = image_cli(
            operation, *arguments, "--prompt", prompt, "--request", request, "--output-dir", output, timeout=405
        )
        assert image.returncode == 0, image.stderr
        generated = json.loads(image.stdout)
        assert generated["model"].startswith("gpt-image-")
        print(f"真实图像模型 {generated['model']}（{operation}）")
        assert generated["paths"] == [str((output / "image.png").resolve())]
        data = (output / "image.png").read_bytes()
        assert data.startswith(b"\x89PNG\r\n\x1a\n")
        # IHDR 中的宽高应与请求指定的 1024×1024 一致。
        assert data[12:16] == b"IHDR" and data[16:24] == b"\x00\x00\x04\x00\x00\x00\x04\x00"
        assert data.endswith(b"IEND\xaeB\x60\x82")

    return run


@pytest.mark.live
def test_live_generation_uses_skill_tool_and_saves_png(live_skill_model, generate_live_png):
    result = live_skill_model("请直接帮我生成一张白色背景、中央只有一个红色圆形的极简插画，画面不要有文字。")
    calls = result.get("tool_calls") or []
    assert len(calls) == 1 and calls[0]["function"]["name"] == "gpt_image_cli"
    arguments = json.loads(calls[0]["function"]["arguments"])
    assert arguments.get("operation") == "generate" and arguments.get("prompt", "").strip()
    generate_live_png("generate", arguments["prompt"])


@pytest.mark.live
def test_live_edit_uploads_reference_and_saves_png(generate_live_png, tmp_path, reference_png):
    reference = tmp_path / "reference.png"
    reference.write_bytes(reference_png)
    generate_live_png("edit", "只将背景从蓝色改成白色，保留中央红色方块的形状和颜色。", "--image", reference)
