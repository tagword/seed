"""seed 侧：session_bus 注入点 + chat_ctx / call_chain ContextVar 语义。"""
from __future__ import annotations

import pytest


def test_session_bus_register_get_clear():
    from seed.integrations import session_bus as sb

    sb.register_session_bus(None)
    assert sb.get_session_bus() is None

    class _Bus:
        pass

    bus = _Bus()
    sb.register_session_bus(bus)
    try:
        assert sb.get_session_bus() is bus
    finally:
        sb.register_session_bus(None)
    assert sb.get_session_bus() is None


def test_chat_ctx_nested_reset():
    from seed.core.agent_context import (
        get_active_chat_ctx,
        reset_active_chat_ctx,
        set_active_chat_ctx,
    )

    assert get_active_chat_ctx() is None
    t1 = set_active_chat_ctx("default", "__unassigned__", "s1")
    assert get_active_chat_ctx() == ("default", "", "s1")
    t2 = set_active_chat_ctx("default", "proj-a", "s2")
    assert get_active_chat_ctx() == ("default", "proj-a", "s2")
    reset_active_chat_ctx(t2)
    assert get_active_chat_ctx() == ("default", "", "s1")
    reset_active_chat_ctx(t1)
    assert get_active_chat_ctx() is None
    # 空 session_id 不建立上下文（CLI / 非会话路径）
    assert set_active_chat_ctx("default", "proj-a", "") is None
    assert get_active_chat_ctx() is None


def test_call_chain_set_returns_resettable_token():
    from seed.core.agent_context import (
        get_session_call_chain,
        reset_session_call_chain,
        set_session_call_chain,
    )

    assert get_session_call_chain() == ()
    tok = set_session_call_chain((("default", "proj-a", "s1"),))
    assert tok is not None
    assert get_session_call_chain() == (("default", "proj-a", "s1"),)
    reset_session_call_chain(tok)
    assert get_session_call_chain() == ()


@pytest.mark.asyncio
async def test_chat_ctx_is_task_local():
    import asyncio

    from seed.core.agent_context import get_active_chat_ctx, set_active_chat_ctx

    tok = set_active_chat_ctx("default", "", "outer")
    try:
        seen = await asyncio.create_task(asyncio.sleep(0, result=get_active_chat_ctx()))
        assert seen == ("default", "", "outer")  # task 继承父上下文
        # 子任务内部改写不外泄
        set_active_chat_ctx("default", "proj-a", "inner")
        assert get_active_chat_ctx() == ("default", "proj-a", "inner")
    finally:
        from seed.core.agent_context import reset_active_chat_ctx

        reset_active_chat_ctx(tok)
