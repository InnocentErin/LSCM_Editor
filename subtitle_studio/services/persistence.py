"""Explicit-save JSON persistence using an atomic same-directory replacement."""
from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile

from ..formats.chart import chart_to_dict, items_to_chart
from ..formats.storyboard import items_to_storyboard, storyboard_to_dict
from ..models.chart import ChartDocument
from ..models.storyboard import StoryboardDocument
from .session import DocumentSession
from .validation import ValidationException, validate_items


def document_for_save(session: DocumentSession):
    issues = validate_items(session.items, session.kind)
    if issues:
        raise ValidationException(issues)
    if session.kind == "chart":
        template = session.document if isinstance(session.document, ChartDocument) else None
        return chart_to_dict(items_to_chart(session.items, template))
    if session.kind == "storyboard":
        template = session.document if isinstance(session.document, StoryboardDocument) else None
        return storyboard_to_dict(items_to_storyboard(session.items, template))
    raise ValueError("LRC/SRT 是输入格式，请先转换为谱面或故事板")


def save_session(session: DocumentSession, path: str | Path) -> Path:
    path = Path(path)
    raw = document_for_save(session)
    payload = json.dumps(raw, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    temporary_name = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", newline="\n", dir=path.parent,
            prefix=path.stem + ".", suffix=".tmp", delete=False,
        ) as temporary:
            temporary.write(payload)
            temporary_name = temporary.name
        os.replace(temporary_name, path)
    finally:
        if temporary_name and os.path.exists(temporary_name):
            os.unlink(temporary_name)
    session.mark_saved(path)
    return path
