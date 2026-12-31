from __future__ import annotations

from contextvars import ContextVar, Token
from typing import Any, Callable

_EMITTER: ContextVar[Callable[[dict[str, Any]], None] | None] = ContextVar(
    "seed_chat_event_emitter",
    default=None,
)
_CURRENT_TOOL: ContextVar[dict[str, Any] | None] = ContextVar(
    "seed_current_tool_context",
    default=None,
)
_CANCEL_CHECKER: ContextVar[Callable[[], bool] | None] = ContextVar(
    "seed_chat_cancel_checker",
    default=None,
)


def set_chat_event_emitter(
    emitter: Callable[[dict[str, Any]], None] | None
) -> Token[Callable[[dict[str, Any]], None] | None]:
    return _EMITTER.set(emitter)


def reset_chat_event_emitter(token: Token[Callable[[dict[str, Any]], None] | None]) -> None:
    _EMITTER.reset(token)


def emit_chat_event(event: dict[str, Any]) -> None:
    emitter = _EMITTER.get()
    if not emitter:
        return
    try:
        emitter(dict(event))
    except Exception:
        return


def set_current_tool_context(ctx: dict[str, Any] | None) -> Token[dict[str, Any] | None]:
    return _CURRENT_TOOL.set(ctx)


def reset_current_tool_context(token: Token[dict[str, Any] | None]) -> None:
    _CURRENT_TOOL.reset(token)


def get_current_tool_context() -> dict[str, Any] | None:
    ctx = _CURRENT_TOOL.get()
    return dict(ctx) if isinstance(ctx, dict) else None


def set_chat_cancel_checker(
    checker: Callable[[], bool] | None
) -> Token[Callable[[], bool] | None]:
    return _CANCEL_CHECKER.set(checker)


def reset_chat_cancel_checker(token: Token[Callable[[], bool] | None]) -> None:
    _CANCEL_CHECKER.reset(token)


def is_chat_cancelled() -> bool:
    checker = _CANCEL_CHECKER.get()
    if checker is None:
        return False
    try:
        return bool(checker())
    except Exception:
        return False
