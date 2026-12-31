"""安全压缩单元：单 user 轮内也能切分（tool_call/tool 结果成组不拆）+ 用户指令 pin + 预算分层。"""
from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from seed.core import agent_runtime
from seed.core.agent_runtime import (
    _compact_tier_and_budget,
    _split_compact_units,
    build_api_projection_messages,
    maybe_compact_context_messages,
)


@pytest.fixture
def seed_home(tmp_path, monkeypatch):
    monkeypatch.setenv("SEED_PROJECT_ROOT", str(tmp_path))
    monkeypatch.setenv("SEED_CONTEXT_COMPACT", "1")
    monkeypatch.setenv("SEED_CONTEXT_COMPACT_MIN_TOKENS", "250")
    monkeypatch.setenv("SEED_CONTEXT_COMPACT_KEEP_USER_ROUNDS", "2")
    monkeypatch.delenv("SEED_CONTEXT_COMPACT_SUMMARIZER_BASEURL", raising=False)
    monkeypatch.delenv("SEED_CONTEXT_COMPACT_SUMMARIZER_MODEL", raising=False)
    return tmp_path


def _llm(summary: str = "compressed summary") -> MagicMock:
    llm = MagicMock()
    llm.generate.return_value = (summary, {})
    llm.model = "test-model"
    llm.api_key = "test"
    llm.auth_scheme = "Bearer"
    return llm


def _single_user_many_tool_rounds(n: int = 12, payload: int = 2000) -> list[dict]:
    msgs = [{"role": "system", "content": "sys"}]
    msgs.append({"role": "user", "content": "TASK-IG-0: keep this instruction verbatim"})
    for i in range(n):
        cid = f"call_{i}"
        msgs.append({
            "role": "assistant",
            "content": "",
            "tool_calls": [{
                "id": cid,
                "type": "function",
                "function": {"name": "bash", "arguments": "{}"},
            }],
        })
        msgs.append({"role": "tool", "tool_call_id": cid, "name": "bash", "content": "x" * payload})
    return msgs


def test_single_user_round_is_compactable_by_budget(seed_home):
    full = _single_user_many_tool_rounds(n=12, payload=6000)
    api = build_api_projection_messages(full)

    result = maybe_compact_context_messages(api, _llm("sum-X"), api_prompt_tokens=5000)

    assert result is not None, "单 user 轮的长工具循环必须能触发压缩"
    assert result["cut_reason"] == "budget"
    assert result["compact_tier"] == "normal"
    assert "sum-X" in api[0]["content"] or "sum-X" in str(api[0].get("content"))
    # 用户指令原文被 pin 进 compact block（不被摘要掉）
    assert "TASK-IG-0: keep this instruction verbatim" in api[0]["content"]
    # 至少切掉了开头的一部分消息
    assert result["dropped_count"] > 0


def test_cut_never_splits_tool_call_group(seed_home):
    full = _single_user_many_tool_rounds(n=12, payload=6000)
    api = build_api_projection_messages(full)

    maybe_compact_context_messages(api, _llm("sum-Y"), api_prompt_tokens=5000)

    # 投影结果里：除 system 外，第一条不能是 tool（无主 tool 结果）
    assert api[0]["role"] == "system"
    assert api[1]["role"] != "tool"
    # 每个 tool 结果都能找到所属 assistant(tool_calls)
    seen_call_ids = set()
    for m in api[1:]:
        for tc in (m.get("tool_calls") or []):
            seen_call_ids.add(tc["id"])
        if m.get("role") == "tool":
            assert m.get("tool_call_id") in seen_call_ids


def test_split_compact_units_groups_tool_results():
    body = [
        {"role": "user", "content": "u"},
        {"role": "assistant", "content": "", "tool_calls": [{"id": "c1"}]},
        {"role": "tool", "tool_call_id": "c1", "content": "r"},
        {"role": "assistant", "content": "final"},
        {"role": "user", "content": "u2"},
    ]
    starts = _split_compact_units(body)
    assert starts == [0, 1, 3, 4]


def test_tier_budget_thresholds(monkeypatch):
    monkeypatch.setenv("SEED_LLM_CONTEXT_SIZE", "1000")
    assert _compact_tier_and_budget(500) == ("normal", 20000)
    assert _compact_tier_and_budget(860)[0] == "force"
    assert _compact_tier_and_budget(960) == ("emergency", 2000)


def test_emergency_tier_uses_smaller_budget_in_compaction(seed_home, monkeypatch):
    monkeypatch.setenv("SEED_LLM_CONTEXT_SIZE", "6000")  # 5000/6000 = 83% → normal; 5200 → force
    full = _single_user_many_tool_rounds(n=12, payload=6000)
    api = build_api_projection_messages(full)
    result = maybe_compact_context_messages(api, _llm("sum-Z"), api_prompt_tokens=5200)
    assert result is not None
    assert result["compact_tier"] == "force"
    assert result["recent_token_budget"] == 8000
