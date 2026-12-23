"""Regression tests: orphan tool at compact boundary + duplicate tail merge.

Context: a chat session failed with DeepSeek HTTP 400
"Messages with role 'tool' must be a response to a preceding message with
'tool_calls'" after a mid-loop compact whose boundary message was a ``tool``
result.  The same mid-loop compact also duplicated an already-persisted tail
block (same tool_call ids twice), which masked the orphan from the old
global-membership orphan check.
"""
from __future__ import annotations

import copy

from seed.core.agent_runtime import (
    _clean_orphaned_tool_calls,
    _clean_orphaned_tool_results,
    build_api_projection_messages,
    merge_llm_tail_into_full,
    persist_compact_summary,
    trim_already_persisted_tail,
)


def _assistant_call(call_id: str, content: str = "") -> dict:
    return {
        "role": "assistant",
        "content": content,
        "tool_calls": [
            {
                "id": call_id,
                "type": "function",
                "function": {"name": "bash", "arguments": "{}"},
            }
        ],
    }


def _tool_result(call_id: str, content: str = "ok") -> dict:
    return {"role": "tool", "tool_call_id": call_id, "name": "bash", "content": content}


def test_projection_drops_leading_orphan_tool_at_compact_boundary() -> None:
    full = [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": "go"},
        _assistant_call("call_A"),
        {**_tool_result("call_A"), "_compact_summary": "summary text"},
        {"role": "assistant", "content": "done"},
        {"role": "user", "content": "next"},
    ]
    api = build_api_projection_messages(full)
    assert [m["role"] for m in api] == ["system", "assistant", "user"]
    assert api[1]["content"] == "done"


def test_projection_keeps_boundary_tool_when_owner_assistant_included() -> None:
    full = [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": "go"},
        {**_assistant_call("call_B"), "_compact_summary": "summary text"},
        _tool_result("call_B"),
        {"role": "assistant", "content": "done"},
    ]
    api = build_api_projection_messages(full)
    assert [m["role"] for m in api] == ["system", "assistant", "tool", "assistant"]


def test_orphan_tool_result_removed_even_if_id_reused_later() -> None:
    """Global id membership used to let an orphan slip through when the same
    tool_call id appeared in a later (duplicated) assistant message."""
    msgs = [
        {"role": "system", "content": "sys"},
        _tool_result("call_X"),          # orphan: no assistant right above
        {"role": "user", "content": "hi"},
        _assistant_call("call_X"),
        _tool_result("call_X"),
    ]
    _clean_orphaned_tool_results(msgs)
    assert [m["role"] for m in msgs] == ["system", "user", "assistant", "tool"]


def test_valid_tool_block_untouched() -> None:
    msgs = [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": "go"},
        _assistant_call("call_1"),
        _tool_result("call_1"),
        {"role": "assistant", "content": "done"},
    ]
    before = copy.deepcopy(msgs)
    _clean_orphaned_tool_calls(msgs)
    _clean_orphaned_tool_results(msgs)
    assert msgs == before


def test_orphan_tool_calls_only_count_contiguous_block() -> None:
    msgs = [
        _assistant_call("call_Q", content=""),
        {"role": "user", "content": "interrupt"},
        _assistant_call("call_Q"),
        _tool_result("call_Q"),
    ]
    _clean_orphaned_tool_calls(msgs)
    # first assistant's call has no contiguous response → removed (empty content)
    assert all(m.get("role") != "assistant" or m.get("tool_calls") for m in msgs)
    assert [m["role"] for m in msgs] == ["user", "assistant", "tool"]


def test_persist_compact_summary_walks_back_off_tool_boundary() -> None:
    full = [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": "go"},
        _assistant_call("call_Z"),
        _tool_result("call_Z"),
        {"role": "user", "content": "next"},
    ]
    ok = persist_compact_summary(
        full,
        {"boundary_source_idx": 3, "compact_summary": "sum"},
    )
    assert ok
    assert "_compact_summary" not in full[3]
    assert full[2]["_compact_summary"] == "sum"


def test_merge_tail_dedupes_after_mid_loop_compact() -> None:
    full = [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": "go"},
        _assistant_call("call_1"),
        _tool_result("call_1"),
    ]
    # mid-loop compact rebuilt the projection as [sys] + recent (last user onwards)
    # and the loop appended a new round on top of already-persisted messages.
    api = [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": "go"},
        _assistant_call("call_1"),
        _tool_result("call_1"),
        _assistant_call("call_2"),
        _tool_result("call_2"),
    ]
    tail = merge_llm_tail_into_full(full, api, n_before_llm=99)
    roles = [m["role"] for m in full]
    assert roles == ["system", "user", "assistant", "tool", "assistant", "tool"]
    ids = [tc["id"] for m in full for tc in (m.get("tool_calls") or [])]
    assert ids == ["call_1", "call_2"]
    assert [m["tool_call_id"] for m in tail[:0]] == []


def test_trim_already_persisted_tail_ignores_streaming_placeholder() -> None:
    persisted = [
        {"role": "user", "content": "go"},
        {"role": "assistant", "content": "partial", "_streaming": True},
    ]
    candidates = [{"role": "assistant", "content": "partial"}]
    assert trim_already_persisted_tail(persisted, candidates) == candidates
