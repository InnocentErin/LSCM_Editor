"""Shared format helpers and strict text decoding."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any


class FormatError(ValueError):
    """A user-correctable source format error."""


def read_text(path: str | Path) -> str:
    raw = Path(path).read_bytes()
    if raw.startswith((b"\xef\xbb\xbf", b"\xff\xfe", b"\xfe\xff")):
        try:
            return raw.decode("utf-8-sig" if raw.startswith(b"\xef\xbb\xbf") else "utf-16")
        except UnicodeDecodeError as exc:
            raise FormatError(f"文件 BOM 与正文编码不一致：{exc}") from exc
    for encoding in ("utf-8", "gb18030"):
        try:
            return raw.decode(encoding, errors="strict")
        except UnicodeDecodeError:
            pass
    raise FormatError("无法识别文本编码，请另存为 UTF-8 或 GB18030")


def load_json(path: str | Path) -> dict[str, Any]:
    try:
        value = json.loads(read_text(path))
    except json.JSONDecodeError as exc:
        raise FormatError(f"JSON 第 {exc.lineno} 行第 {exc.colno} 列：{exc.msg}") from exc
    if not isinstance(value, dict):
        raise FormatError("JSON 根节点必须是对象")
    return value
