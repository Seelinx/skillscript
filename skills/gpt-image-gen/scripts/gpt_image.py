#!/usr/bin/env python3
# /// script
# requires-python = ">=3.12"
# dependencies = []
# ///

"""使用 Codex 配置查询 GPT Image 模型并调用 Images API。"""

import argparse
import base64
import binascii
import json
import mimetypes
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import tomllib
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit


PREFIX = "gpt-image-"
VERSION = re.compile(r"([0-9]+(?:\.[0-9]+)*)(?:-(.+))?")
SNAPSHOT = re.compile(r"(?:^|-)([0-9]{4}-[0-9]{2}-[0-9]{2})$")
TIERS = {"sunburst": 3, "flare": 2, "": 1}
FORMATS = {"png": "png", "jpeg": "jpg", "webp": "webp", "gif": "gif", "svg": "svg"}


class ImageError(Exception):
    """可向调用者报告的配置、请求或响应错误。"""


class NoImageModel(ImageError):
    """模型列表有效但无匹配项，对应 CLI 退出码 3。"""


def model_rank(model):
    """返回模型的降序排序键，无法解析版本的模型排在末尾。"""
    match = VERSION.fullmatch(model[len(PREFIX) :])
    if not match:
        return (), 0, False, "", model
    version, suffix = match.groups(default="")
    numbers = [int(part) for part in version.split(".")]
    # 忽略版本号末尾的零，使 2.6 和 2.6.0 在比较档位时视为同一版本。
    while len(numbers) > 1 and numbers[-1] == 0:
        numbers.pop()
    snapshot = SNAPSHOT.search(suffix)
    tier = suffix[: snapshot.start()] if snapshot else suffix
    # 未知后缀仍参与排序，在同版本中排在无后缀的标准档位之后。
    # 同版本、同档位优先使用无日期的别名（alias），快照（snapshot）按日期降序排列。
    return tuple(numbers), TIERS.get(tier, 0), snapshot is None, snapshot[1] if snapshot else "", model


def read_config(path):
    """读取 TOML 配置，缺失时返回空配置，格式或读取错误时抛出 ImageError。"""
    try:
        with path.open("rb") as source:
            return tomllib.load(source)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        raise ImageError(f"无法读取 Codex TOML 配置 {path.name}") from None


def codex_connection(profile):
    """返回供 API 请求使用的基础 URL、请求头、编码后的查询参数和 API key。"""
    codex_home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    config = read_config(codex_home / "config.toml")
    profile = profile or config.get("profile")
    if profile:
        profiles = config.get("profiles", {})
        if not re.fullmatch(r"[\w.-]+", profile) or profile in {".", ".."}:
            raise ImageError("Codex profile 名称无效。")
        # 独立 profile 文件优先于内联 [profiles]，选中的配置按顶层键覆盖基础配置。
        profile_path = codex_home / f"{profile}.config.toml"
        if profile_path.is_file():
            config.update(read_config(profile_path))
        elif profile in profiles:
            config.update(profiles[profile])
        else:
            raise ImageError(f"找不到 Codex profile {profile}。")

    name = config.get("model_provider", "openai")
    provider = config.get("model_providers", {}).get(name, {})
    if name == "openai":
        base = config.get("openai_base_url") or os.environ.get("OPENAI_BASE_URL") or "https://api.openai.com/v1"
    else:
        base = provider.get("base_url")
        if not base:
            raise ImageError(f"Codex provider {name} 缺少 base_url。")

    parts = urlsplit(base)
    if parts.scheme not in {"http", "https"} or not parts.hostname or parts.username is not None or parts.fragment:
        raise ImageError("Codex API URL 必须是有效的 HTTP(S) URL。")
    path = parts.path.rstrip("/") or "/v1"
    api_url = urlunsplit((parts.scheme, parts.netloc, path, "", ""))
    # 请求路径拼接完成后再附加查询参数。同名参数以 provider 的 query_params 为准。
    query = dict(parse_qsl(parts.query, keep_blank_values=True))
    query.update(provider.get("query_params", {}))

    env_key = provider.get("env_key")
    key = os.environ.get(env_key) if env_key else provider.get("experimental_bearer_token")
    # 显式指定 env_key 后，该环境变量必须存在且有值，否则立即报错。
    if env_key and not key:
        raise ImageError(f"Codex provider {name} 的环境变量 {env_key} 未设置。")
    if not key and (name == "openai" or provider.get("requires_openai_auth")):
        # 允许使用 OpenAI 凭据的 provider 先读环境变量，再读 Codex 保存的 API key。
        key = os.environ.get("OPENAI_API_KEY")
        if not key:
            try:
                auth = json.loads((codex_home / "auth.json").read_text(encoding="utf-8"))
                key = auth.get("OPENAI_API_KEY") if isinstance(auth, dict) else None
            except FileNotFoundError:
                pass
            except (OSError, ValueError):
                raise ImageError("无法读取 Codex auth.json。") from None
    if not isinstance(key, str) or not key.strip():
        raise ImageError(
            f"Codex provider {name} 没有可用的 API key。请检查 env_key、experimental_bearer_token 或 API key 登录。"
        )
    key = key.strip()

    headers = {name.lower(): value for name, value in provider.get("http_headers", {}).items()}
    for name, variable in provider.get("env_http_headers", {}).items():
        if value := os.environ.get(variable):
            headers[name.lower()] = value
    headers["authorization"] = f"Bearer {key}"
    if any(
        not re.fullmatch(r"[a-z0-9!#$%&'*+.^_|~-]+", name) or re.search(r"[\r\n\x00]", value)
        for name, value in headers.items()
    ):
        raise ImageError("Codex provider 配置包含无效的 HTTP 请求头。")
    return api_url, headers, urlencode(query), key


def curl_option(name, value):
    return f"{name} = {json.dumps(value, ensure_ascii=False)}"


def api_error(body, key):
    """提取 provider 的错误码和消息，替换其中的 API key 并截断。"""
    try:
        response = json.loads(body)
    except ValueError:
        return ""
    error = response.get("error") if isinstance(response, dict) else None
    if not isinstance(error, dict):
        return ""
    details = [error[name] for name in ("code", "message") if isinstance(error.get(name), str)]
    return " ".join(" ".join(details).replace(key, "***").split())[:500]


def api_call(connection, route, payload=None, files=()):
    """发送 API 请求，返回成功响应的原始字节。

    没有 payload 时发送 GET，有文件时使用 multipart，其余请求发送 JSON。
    传输失败或收到非 2xx 响应时抛出 ImageError。
    """
    api_url, headers, query, key = connection
    url = f"{api_url}/{route}" + (f"?{query}" if query else "")
    streaming = payload is not None and payload.get("stream") is True
    accept = "text/event-stream" if streaming else "application/json"
    options = [curl_option("url", url), curl_option("header", f"Accept: {accept}")]
    options.extend(
        curl_option("header", f"{name}: {value}")
        for name, value in headers.items()
        if name not in {"accept", "content-type", "content-length"}
    )
    timeout = "30" if payload is None else "360"
    # 将 -q 放在首位以跳过用户 .curlrc。含凭据的配置经 stdin 传入，避免暴露在进程参数中。
    command = [
        "curl",
        "-q",
        "--config",
        "-",
        "--globoff",
        "--silent",
        "--show-error",
        "--connect-timeout",
        "15",
        "--max-time",
        timeout,
        "--write-out",
        "\n%{http_code}",
    ]
    with tempfile.TemporaryDirectory(prefix="gpt-image-request-") as folder:
        if files:
            for name, value in payload.items():
                if value is None:
                    continue
                if not re.fullmatch(r"[a-zA-Z0-9_]+", name) or isinstance(value, (dict, list)):
                    raise ImageError(f"Multipart 字段 {name} 需要标量值，结构化参数请使用 JSON 请求。")
                text = value if isinstance(value, str) else json.dumps(value)
                # form-string 按原样发送字段值，避免把以 @ 或 < 开头的文本解释成文件。
                options.append(curl_option("form-string", f"{name}={text}"))
            for name, path in files:
                media_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
                # 先转义 multipart 文件路径，再由 curl_option 转义 curl 配置值。
                quoted_path = str(path.resolve()).replace("\\", "\\\\").replace('"', '\\"')
                options.append(curl_option("form", f'{name}=@"{quoted_path}";type={media_type}'))
        elif payload is not None:
            request = Path(folder) / "request.json"
            request.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            options.append(curl_option("header", "Content-Type: application/json"))
            command.extend(["--data-binary", f"@{request}"])

        try:
            result = subprocess.run(
                command, input=("\n".join(options) + "\n").encode(), capture_output=True, check=False
            )
        except FileNotFoundError:
            raise ImageError("找不到 curl。") from None
    # --write-out 将状态码写在最后一行，按最后一个换行拆分以保留完整响应体。
    body, _, status = result.stdout.rpartition(b"\n")
    # 即使收到 HTTP 200，传输失败仍可能导致响应体不完整。
    if result.returncode:
        raise ImageError(f"{api_url.replace(key, '***')}/{route} 请求失败（curl {result.returncode}）。")
    if not re.fullmatch(rb"2[0-9]{2}", status):
        detail = api_error(body, key)
        message = f"{api_url.replace(key, '***')}/{route} 返回 HTTP {status.decode('ascii', errors='replace')}"
        raise ImageError(f"{message}。{detail}")
    return body


def read_json(data, label):
    try:
        document = json.loads(data)
    except ValueError:
        raise ImageError(f"{label} 包含无效 JSON。") from None
    if not isinstance(document, dict):
        raise ImageError(f"{label} 应为一个 JSON 对象。")
    return document


def discover_models(connection):
    """验证模型列表并返回按优先级排列的 GPT Image 模型 ID。"""
    document = read_json(api_call(connection, "models"), "模型列表")
    items = document.get("data")
    if not isinstance(items, list) or any(
        not isinstance(item, dict) or not isinstance(item.get("id"), str) for item in items
    ):
        raise ImageError("模型列表缺少有效的 data[].id。")
    ids = {item["id"] for item in items if item["id"].startswith(PREFIX) and len(item["id"]) > len(PREFIX)}
    if not ids:
        api_url, _, _, key = connection
        masked_key = f"***{key[-4:]}" if len(key) > 8 else "***"
        raise NoImageModel(
            f"API URL {api_url.replace(key, '***')} 使用 API key {masked_key} 未找到 gpt-image-* 生图模型，已停止生图。"
        )
    return sorted(ids, key=model_rank, reverse=True)


def read_images(body, payload, key):
    """从 JSON 或 SSE 响应中提取完整图片条目，流式错误抛出 ImageError。"""
    # 部分 provider 在 stream=true 时也会返回普通 JSON，按响应体识别该情况。
    if not body.lstrip().startswith(b"{") and payload.get("stream") is True:
        # 合并每个 SSE 事件中的 data 行，仅收集 completed 事件。
        data = []
        normalized = body.replace(b"\r\n", b"\n").replace(b"\r", b"\n")
        for frame in normalized.split(b"\n\n"):
            content = b"\n".join(line[5:].lstrip(b" ") for line in frame.split(b"\n") if line.startswith(b"data:"))
            if not content or content == b"[DONE]":
                continue
            event = read_json(content, "图像流事件")
            if event.get("type") == "error" or "error" in event:
                detail = api_error(content, key)
                raise ImageError(f"图像流返回错误。{detail}")
            if event.get("type") in {"image_generation.completed", "image_edit.completed"}:
                data.append(event)
        return data

    response = read_json(body, "生图响应")
    if not isinstance(response.get("data"), list):
        raise ImageError("生图响应缺少有效的 data。")
    return [
        {"output_format": response.get("output_format"), **item} if isinstance(item, dict) else {}
        for item in response["data"]
    ]


def save_images(items, output_dir, requested_format):
    """解码并保存整批图片，写入失败时尝试删除本次创建的文件。"""
    if not items:
        raise ImageError("接口没有返回完整图片。")
    # 在创建输出目录前，检查每张图的 base64 和输出格式。
    images = []
    for number, item in enumerate(items, 1):
        encoded = item.get("b64_json")
        if not isinstance(encoded, str) or not encoded:
            raise ImageError("接口返回的图片缺少 b64_json。")
        try:
            raw = base64.b64decode(encoded, validate=True)
        except (ValueError, binascii.Error):
            raise ImageError("接口返回了无效的图像 base64。") from None
        image_format = item.get("output_format") or requested_format or "png"
        if image_format not in FORMATS:
            raise ImageError("接口返回了无法识别的图像格式。")
        stem = "image" if number == 1 else f"image-{number}"
        images.append((output_dir / f"{stem}.{FORMATS[image_format]}", raw))

    output_dir.mkdir(parents=True, exist_ok=True)
    written = []
    try:
        for path, raw in images:
            # 以独占创建模式打开文件，避免同名输出覆盖已有图片。
            with path.open("xb") as output:
                written.append(path)
                output.write(raw)
    except OSError:
        for path in written:
            path.unlink(missing_ok=True)
        raise
    return written


def request_data(args):
    """返回请求字段及有序的本地上传列表。

    --prompt 优先于请求文件的 prompt。编辑请求须在本地上传和 JSON 引用中选一种。
    """
    payload = read_json(args.request.read_bytes(), "请求文件") if args.request else {}
    if args.prompt is not None:
        payload["prompt"] = args.prompt
    if not isinstance(payload.get("prompt"), str) or not payload["prompt"].strip():
        raise ImageError("请用 --prompt 或 JSON 的 prompt 字段提供提示词。")
    if "model" in payload:
        raise ImageError("model 由模型列表自动选择，请从请求 JSON 移除此字段。")
    if args.operation == "generate":
        return payload, []

    if args.image:
        if any(name in payload for name in ("images", "image", "mask", "markup")):
            raise ImageError(
                "本地上传用 --image、--mask 或 --markup，JSON 引用用 images、mask 或 markup。请选择一种方式。"
            )
        # 保留 --image 的顺序，使提示词中的图一、图二对应正确的输入。
        files = [("image[]", path) for path in args.image]
        files.extend((name, path) for name in ("mask", "markup") if (path := getattr(args, name)))
        if any(not path.is_file() for _, path in files):
            raise ImageError("找不到要上传的图像文件。")
        return payload, files
    if args.mask or args.markup or not payload.get("images"):
        raise ImageError("编辑需要 --image 本地图片，或 JSON 中的 images 引用。")
    return payload, []


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", help="Codex configuration profile name")
    commands = parser.add_subparsers(dest="operation", required=True)
    commands.add_parser("models", help="List ranked GPT Image models")
    for operation in ("generate", "edit"):
        command = commands.add_parser(operation, help=f"{operation.capitalize()} images")
        command.add_argument("--prompt", help="Image prompt")
        command.add_argument("--request", type=Path, help="JSON file with Images API parameters")
        command.add_argument("--output-dir", type=Path, required=True)
        if operation == "edit":
            command.add_argument("--image", type=Path, action="append", help="Local image, repeat for multiple inputs")
            annotations = command.add_mutually_exclusive_group()
            annotations.add_argument("--mask", type=Path)
            annotations.add_argument("--markup", type=Path)
    args = parser.parse_args()

    try:
        connection = codex_connection(args.profile)
        models = discover_models(connection)
        model = models[0]
        if args.operation == "models":
            result = {"model": model, "models": models}
        else:
            payload, files = request_data(args)
            payload["model"] = model
            route = "images/generations" if args.operation == "generate" else "images/edits"
            body = api_call(connection, route, payload, files)
            items = read_images(body, payload, connection[-1])
            paths = save_images(items, args.output_dir, payload.get("output_format"))
            result = {"model": model, "paths": [str(path.resolve()) for path in paths]}
        print(json.dumps(result, ensure_ascii=False))
        return 0
    except NoImageModel as error:
        print(error, file=sys.stderr)
        return 3
    except (ImageError, OSError) as error:
        print(error, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
