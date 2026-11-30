"""Định nghĩa Action và Context dùng chung cho mọi module."""

from dataclasses import dataclass
from random import Random
from typing import Any, Callable


@dataclass(slots=True)
class Context:
    """Ngữ cảnh truyền vào mỗi action trong một session."""

    api: Any
    user: dict[str, Any]
    rand: Random


@dataclass(frozen=True, slots=True)
class Action:
    """Đơn vị hành động giả lập gắn với tên trong WEIGHTS."""

    name: str
    fn: Callable[[Context], None]
