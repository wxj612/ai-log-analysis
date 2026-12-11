from __future__ import annotations

from typing import Any

from pydantic import BaseModel


def apply_patch(instance: Any, payload: BaseModel, *, extra: dict[str, Any] | None = None) -> None:
    for field_name, value in payload.model_dump(exclude_unset=True).items():
        if value is not None:
            setattr(instance, field_name, value)
    for field_name, value in (extra or {}).items():
        if value is not None:
            setattr(instance, field_name, value)


def dumps(value: Any) -> str:
    import json

    return json.dumps(value, ensure_ascii=False, default=str)


def loads(raw: str, fallback: Any) -> Any:
    import json

    if not raw:
        return fallback
    try:
        return json.loads(raw)
    except (TypeError, ValueError):
        return fallback
