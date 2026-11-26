"""通过本机 HTTP 模拟服务验证 GPT Image Gen CLI。

覆盖模型筛选与排序、生成与编辑请求、SSE 完成事件及输出文件处理。
"""

import base64
import json
import os
from dataclasses import dataclass
from email import policy
from email.parser import BytesParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from urllib.parse import urlsplit

import pytest

TEST_KEY = "test-skillscript-local-key-1234"
SELECTED_MODEL = "gpt-image-2.10-sunburst"


@dataclass
class Request:
    method: str
    path: str
    headers: dict
    body: bytes


@pytest.fixture
def provider(tmp_path):
    """在本机回环地址模拟 API，记录 CLI 的实际请求并按用例返回预设响应。"""
    requests = []
    responses = {
        "/v1/models": (
            200,
            "application/json",
            json.dumps({"data": [{"id": SELECTED_MODEL}]}).encode(),
        ),
    }

    class Handler(BaseHTTPRequestHandler):
        def respond(self):
            path = urlsplit(self.path).path
            body = self.rfile.read(int(self.headers.get("Content-Length", "0")))
            requests.append(Request(self.command, self.path, {k.lower(): v for k, v in self.headers.items()}, body))
            status, content_type, response = responses.get(path, (404, "application/json", b"{}"))
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(response)))
            self.end_headers()
            self.wfile.write(response)

        do_GET = do_POST = respond

        def log_message(self, *_):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        endpoint = f"http://127.0.0.1:{server.server_port}/v1"
        codex_home = tmp_path / "codex"
        codex_home.mkdir()
        (codex_home / "config.toml").write_text(
            f'''model_provider = "test"

[model_providers.test]
base_url = "{endpoint}?tenant=fixture"
env_key = "SKILLSCRIPT_TEST_KEY"

[model_providers.test.http_headers]
X-Skill-Test = "loopback"
''',
            encoding="utf-8",
        )
        # 使用临时 CODEX_HOME 和测试密钥隔离本机凭据，并为回环请求设置代理例外。
        env = {key: value for key, value in os.environ.items() if not key.startswith("OPENAI_")}
        env.update(
            CODEX_HOME=str(codex_home), SKILLSCRIPT_TEST_KEY=TEST_KEY, NO_PROXY="127.0.0.1", no_proxy="127.0.0.1"
        )
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        thread.start()
        try:
            yield env, endpoint, requests, responses
        finally:
            server.shutdown()
            thread.join()


def json_response(data, status=200):
    return status, "application/json", json.dumps(data).encode()


@pytest.mark.parametrize(
    ("candidates", "expected"),
    [
        (
            ["gpt-image-2.6", "gpt-image-2.5-sunburst", "gpt-image-2.6-flare", "gpt-image-2.6-sunburst"],
            ["gpt-image-2.6-sunburst", "gpt-image-2.6-flare", "gpt-image-2.6", "gpt-image-2.5-sunburst"],
        ),
        (
            ["gpt-6.2-sol", "gpt-image-", "gpt-image-2.9-sunburst", "gpt-image-2.10", "gpt-image-2.10"],
            ["gpt-image-2.10", "gpt-image-2.9-sunburst"],
        ),
        (
            [
                "gpt-image-2.6-flare-2026-02-01",
                "gpt-image-2.6-flare",
                "gpt-image-2.6-flare-2026-03-01",
                "gpt-image-2.6-unknown",
                "gpt-image-2.6",
            ],
            [
                "gpt-image-2.6-flare",
                "gpt-image-2.6-flare-2026-03-01",
                "gpt-image-2.6-flare-2026-02-01",
                "gpt-image-2.6",
                "gpt-image-2.6-unknown",
            ],
        ),
    ],
    ids=["version-and-tier", "numeric-version-and-filter", "alias-snapshot-and-unknown"],
)
def test_models_are_ranked(image_cli, provider, candidates, expected):
    env, _, requests, responses = provider
    responses["/v1/models"] = json_response({"data": [{"id": model} for model in candidates]})
    result = image_cli("models", env=env)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == {"model": expected[0], "models": expected}
    assert [(request.method, request.path) for request in requests] == [("GET", "/v1/models?tenant=fixture")]
    assert requests[0].headers["authorization"] == f"Bearer {TEST_KEY}"
    assert requests[0].headers["x-skill-test"] == "loopback"


@pytest.mark.parametrize(
    ("models_response", "exit_code", "error"),
    [
        (json_response({"data": [{"id": "gpt-6.2-sol"}]}), 3, "使用 API key ***1234"),
        (json_response({"data": [{"name": "unexpected"}]}), 1, "data[].id"),
        (json_response({"error": {"message": f"Denied {TEST_KEY}"}}, 401), 1, "Denied ***"),
    ],
    ids=["no-image-model", "invalid-model-list", "provider-http-error"],
)
def test_model_failure_stops_generation(image_cli, provider, tmp_path, models_response, exit_code, error):
    env, endpoint, requests, responses = provider
    responses["/v1/models"] = models_response
    output = tmp_path / "output"
    result = image_cli("generate", "--prompt", "红色方块", "--output-dir", output, env=env)
    assert result.returncode == exit_code, result.stderr
    assert error in result.stderr and TEST_KEY not in result.stderr and not result.stdout
    if exit_code == 3:
        assert endpoint in result.stderr
    assert [(request.method, urlsplit(request.path).path) for request in requests] == [("GET", "/v1/models")]
    assert not output.exists()


def test_generation_sends_json_and_saves_two_images(image_cli, provider, tmp_path, reference_png):
    env, _, requests, responses = provider
    encoded = base64.b64encode(reference_png).decode()
    responses["/v1/images/generations"] = json_response(
        {"output_format": "png", "data": [{"b64_json": encoded}, {"b64_json": encoded}]}
    )
    prompt = "红色方块，保留文字「初雪·07」。"
    request_file = tmp_path / "request.json"
    request_file.write_text(json.dumps({"prompt": "被命令行参数替换", "n": 2, "quality": "low"}), encoding="utf-8")
    result = image_cli(
        "generate", "--request", request_file, "--prompt", prompt, "--output-dir", tmp_path / "output", env=env
    )
    assert result.returncode == 0, result.stderr
    assert [(request.method, urlsplit(request.path).path) for request in requests] == [
        ("GET", "/v1/models"),
        ("POST", "/v1/images/generations"),
    ]
    assert requests[1].headers["content-type"] == "application/json"
    assert json.loads(requests[1].body) == {"model": SELECTED_MODEL, "prompt": prompt, "n": 2, "quality": "low"}
    result_data = json.loads(result.stdout)
    assert result_data["model"] == SELECTED_MODEL
    paths = [Path(path) for path in result_data["paths"]]
    assert paths == [tmp_path / "output/image.png", tmp_path / "output/image-2.png"]
    assert all(path.read_bytes() == reference_png for path in paths)


def test_edit_uploads_references_in_order_and_saves_only_final_event(image_cli, provider, tmp_path, reference_png):
    env, _, requests, responses = provider
    body = (
        "event: image_edit.partial_image\r\ndata: "
        + json.dumps({"type": "image_edit.partial_image", "b64_json": base64.b64encode(b"partial").decode()})
        + "\r\n\r\nevent: image_edit.completed\r\ndata: "
        + json.dumps({"type": "image_edit.completed", "b64_json": base64.b64encode(reference_png).decode()})
        + "\r\n\r\ndata: [DONE]\r\n\r\n"
    )
    responses["/v1/images/edits"] = 200, "text/event-stream", body.encode()
    foreground = tmp_path / "foreground.png"
    background = tmp_path / "background.png"
    mask = tmp_path / "mask.png"
    for path in (foreground, background, mask):
        path.write_bytes(reference_png)
    request_file = tmp_path / "edit.json"
    request_file.write_text('{"stream":true}', encoding="utf-8")
    result = image_cli(
        "edit",
        "--image",
        foreground,
        "--image",
        background,
        "--mask",
        mask,
        "--request",
        request_file,
        "--prompt",
        "保留图一主体，使用图二背景。",
        "--output-dir",
        tmp_path / "output",
        env=env,
    )
    assert result.returncode == 0, result.stderr
    assert [(request.method, urlsplit(request.path).path) for request in requests] == [
        ("GET", "/v1/models"),
        ("POST", "/v1/images/edits"),
    ]
    request = requests[1]
    assert request.headers["accept"] == "text/event-stream"
    content_type = request.headers["content-type"]
    assert content_type.startswith("multipart/form-data;")
    # 补上 MIME Content-Type，让解析器按 boundary 拆分表单并保留各部分的顺序。
    parts = BytesParser(policy=policy.default).parsebytes(
        f"Content-Type: {content_type}\r\n\r\n".encode() + request.body
    )
    uploads = [
        (part.get_param("name", header="content-disposition"), part.get_filename()) for part in parts.iter_parts()
    ]
    assert [(name, file) for name, file in uploads if file] == [
        ("image[]", "foreground.png"),
        ("image[]", "background.png"),
        ("mask", "mask.png"),
    ]
    fields = {
        part.get_param("name", header="content-disposition"): part.get_payload(decode=True).decode()
        for part in parts.iter_parts()
        if not part.get_filename()
    }
    assert fields == {"model": SELECTED_MODEL, "prompt": "保留图一主体，使用图二背景。", "stream": "true"}
    assert all(part.get_payload(decode=True) == reference_png for part in parts.iter_parts() if part.get_filename())
    output = tmp_path / "output/image.png"
    assert json.loads(result.stdout)["paths"] == [str(output)]
    assert list(output.parent.iterdir()) == [output] and output.read_bytes() == reference_png


def test_existing_image_survives_failed_save(image_cli, provider, tmp_path, reference_png):
    env, _, _, responses = provider
    encoded = base64.b64encode(reference_png).decode()
    responses["/v1/images/generations"] = json_response({"data": [{"b64_json": encoded}, {"b64_json": encoded}]})
    output = tmp_path / "output"
    output.mkdir()
    # 在第二张图制造文件名冲突，验证第一张图会被清理，原有文件仍保留。
    existing = output / "image-2.png"
    existing.write_bytes(b"existing")
    result = image_cli("generate", "--prompt", "红色方块", "--output-dir", output, env=env)
    assert result.returncode == 1 and not result.stdout
    assert list(output.iterdir()) == [existing] and existing.read_bytes() == b"existing"


def test_edit_sends_json_references(image_cli, provider, tmp_path, reference_png):
    env, _, requests, responses = provider
    responses["/v1/images/edits"] = json_response({"data": [{"b64_json": base64.b64encode(reference_png).decode()}]})
    payload = {
        "prompt": "保留第一张图的主体，使用第二张图的背景。",
        "images": [{"image_url": "https://example.invalid/source.png"}, {"file_id": "file-background"}],
        "output_format": "png",
    }
    request_file = tmp_path / "edit.json"
    request_file.write_text(json.dumps(payload), encoding="utf-8")
    result = image_cli("edit", "--request", request_file, "--output-dir", tmp_path / "output", env=env)
    assert result.returncode == 0, result.stderr
    assert len(requests) == 2 and urlsplit(requests[1].path).path == "/v1/images/edits"
    assert requests[1].headers["content-type"] == "application/json"
    assert json.loads(requests[1].body) == {**payload, "model": SELECTED_MODEL}
    path = Path(json.loads(result.stdout)["paths"][0])
    assert path.read_bytes() == reference_png


@pytest.mark.parametrize(
    ("response", "error"),
    [
        (json_response({"data": [{"b64_json": "not/base64!!!"}]}), "无效的图像 base64"),
        (
            (200, "text/event-stream", b'data: {"type":"image_generation.partial_image","b64_json":"YQ=="}\n\n'),
            "接口没有返回完整图片",
        ),
    ],
    ids=["invalid-image-bytes", "sse-without-completed-event"],
)
def test_invalid_or_incomplete_response_creates_no_output(image_cli, provider, tmp_path, response, error):
    env, _, _, responses = provider
    responses["/v1/images/generations"] = response
    request_file = tmp_path / "request.json"
    request_file.write_text('{"stream":true}', encoding="utf-8")
    output = tmp_path / "output"
    result = image_cli("generate", "--request", request_file, "--prompt", "红色方块", "--output-dir", output, env=env)
    assert result.returncode == 1 and error in result.stderr and not result.stdout
    assert not output.exists()
