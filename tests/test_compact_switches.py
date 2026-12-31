"""压缩效果调试开关 + 数值参数（默认=当前行为；0/改值 = A/B 对比）。"""
from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from seed.core.agent_runtime import (
    _compact_pinned_user_text,
    _compact_tier_and_budget,
    build_api_projection_messages,
    effective_keep_user_rounds,
    maybe_compact_context_messages,
)


@pytest.fixture
def seed_home(tmp_path, monkeypatch):
    monkeypatch.setenv("SEED_PROJECT_ROOT", str(tmp_path))
    for k in (
        "SEED_CONTEXT_COMPACT_SAFE_UNITS",
        "SEED_CONTEXT_COMPACT_PIN_USER_TEXT",
        "SEED_CONTEXT_COMPACT_TIERED_BUDGET",
        "SEED_CONTEXT_COMPACT_PIN_MAX_CHARS",
        "SEED_CONTEXT_COMPACT_FORCE_RATIO",
        "SEED_CONTEXT_COMPACT_EMERGENCY_RATIO",
        "SEED_CONTEXT_COMPACT_ADAPTIVE_TRIGGER_FACTOR",
        "SEED_CONTEXT_COMPACT_ADAPTIVE_TOOL_RATIO",
        "SEED_LLM_CONTEXT_SIZE",
    ):
        monkeypatch.delenv(k, raising=False)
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


def _single_user_many_tool_rounds(n: int = 12, payload: int = 6000) -> list[dict]:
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


# ── SAFE_UNITS 开关 ──

def test_safe_units_default_cuts_single_user_round(seed_home):
    api = build_api_projection_messages(_single_user_many_tool_rounds())
    result = maybe_compact_context_messages(api, _llm("sum-A"), api_prompt_tokens=5000)
    assert result is not None
    assert result["cut_reason"] == "budget"


def test_safe_units_off_restores_user_round_only_cut(seed_home, monkeypatch):
    monkeypatch.setenv("SEED_CONTEXT_COMPACT_SAFE_UNITS", "0")
    api = build_api_projection_messages(_single_user_many_tool_rounds())
    result = maybe_compact_context_messages(api, _llm("sum-A"), api_prompt_tokens=5000)
    # 旧行为：切点只能落在 user 消息上 → 单个 user 轮内部切不开 → 不压缩
    assert result is None


# ── PIN_USER_TEXT 开关 + PIN_MAX_CHARS ──

def test_pin_user_text_default_keeps_instruction(seed_home):
    api = build_api_projection_messages(_single_user_many_tool_rounds())
    result = maybe_compact_context_messages(api, _llm("sum-B"), api_prompt_tokens=5000)
    assert result is not None
    assert result["pinned_user_chars"] > 0
    assert "TASK-IG-0" in api[0]["content"]


def test_pin_user_text_off_drops_pinned_instruction(seed_home, monkeypatch):
    monkeypatch.setenv("SEED_CONTEXT_COMPACT_PIN_USER_TEXT", "0")
    api = build_api_projection_messages(_single_user_many_tool_rounds())
    result = maybe_compact_context_messages(api, _llm("sum-B"), api_prompt_tokens=5000)
    assert result is not None
    assert result["pinned_user_chars"] == 0
    assert "TASK-IG-0" not in api[0]["content"]
    assert "当前任务原始指令" not in api[0]["content"]


def test_pin_max_chars_env_truncates(monkeypatch):
    old = [{"role": "user", "content": "x" * 500}]
    monkeypatch.setenv("SEED_CONTEXT_COMPACT_PIN_MAX_CHARS", "200")
    text = _compact_pinned_user_text(old)
    assert len(text) < 300
    assert "已截断" in text
    monkeypatch.delenv("SEED_CONTEXT_COMPACT_PIN_MAX_CHARS", raising=False)
    assert _compact_pinned_user_text(old) == "x" * 500


# ── TIERED_BUDGET 开关 + FORCE/EMERGENCY 比例 ──

def test_tiered_budget_off_uses_single_normal_budget(monkeypatch):
    monkeypatch.setenv("SEED_LLM_CONTEXT_SIZE", "1000")
    monkeypatch.setenv("SEED_CONTEXT_COMPACT_TIERED_BUDGET", "0")
    assert _compact_tier_and_budget(960) == ("normal", 20000)
    monkeypatch.setenv("SEED_CONTEXT_COMPACT_RECENT_TOKEN_BUDGET", "12345")
    assert _compact_tier_and_budget(960) == ("normal", 12345)


def test_tier_ratios_env(monkeypatch):
    monkeypatch.setenv("SEED_LLM_CONTEXT_SIZE", "1000")
    monkeypatch.delenv("SEED_CONTEXT_COMPACT_TIERED_BUDGET", raising=False)
    monkeypatch.setenv("SEED_CONTEXT_COMPACT_FORCE_RATIO", "0.6")
    monkeypatch.setenv("SEED_CONTEXT_COMPACT_EMERGENCY_RATIO", "0.7")
    assert _compact_tier_and_budget(500)[0] == "normal"
    assert _compact_tier_and_budget(650)[0] == "force"
    assert _compact_tier_and_budget(750)[0] == "emergency"


# ── 自适应保留阈值 ──

def test_adaptive_keep_thresholds_env(monkeypatch):
    monkeypatch.setenv("SEED_CONTEXT_COMPACT_ADAPTIVE_KEEP", "1")
    monkeypatch.setenv("SEED_CONTEXT_COMPACT_MIN_TOKENS", "1000")
    # 默认阈值 1.5x / 0.75
    keep, reason = effective_keep_user_rounds(
        5, trigger_tokens=1400, min_tokens=1000, recent_tool_char_ratio=0.5
    )
    assert keep == 5 and reason == ""
    keep, reason = effective_keep_user_rounds(
        5, trigger_tokens=1600, min_tokens=1000, recent_tool_char_ratio=0.5
    )
    assert keep == 4 and "trigger>=1.5x_min" in reason
    # 阈值参数化
    monkeypatch.setenv("SEED_CONTEXT_COMPACT_ADAPTIVE_TRIGGER_FACTOR", "3.0")
    monkeypatch.setenv("SEED_CONTEXT_COMPACT_ADAPTIVE_TOOL_RATIO", "0.2")
    keep, reason = effective_keep_user_rounds(
        5, trigger_tokens=1600, min_tokens=1000, recent_tool_char_ratio=0.3
    )
    assert keep == 4 and reason == "tool_ratio>=0.2"
