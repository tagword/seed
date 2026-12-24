"""LLM projection audit snapshots."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from seed.core.agent_context import (
    clear_active_project_episodic,
    set_active_agent_id,
    set_active_llm_session,
    set_active_project_episodic,
)
from seed.core.projection_audit import (
    append_projection_audit_usage,
    load_projection_audit_snapshot,
    list_projection_audit_index,
    persist_llm_projection_audit,
    projection_audit_enabled,
)


@pytest.fixture
def audit_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("SEED_LLM_PROJECTION_AUDIT", "1")
    monkeypatch.setenv("SEED_LLM_PROJECTION_AUDIT_DIR", str(tmp_path / "audit-root"))
    set_active_agent_id("test-agent")
    set_active_llm_session("test-agent::sess-audit-1")
    set_active_project_episodic(False)
    clear_active_project_episodic()
    return tmp_path


def test_persist_and_load_roundtrip(audit_env: Path) -> None:
    assert projection_audit_enabled()
    msgs = [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": "hello"},
    ]
    path = persist_llm_projection_audit(msgs, kind="chat", round_index=1)
    assert path is not None and path.is_file()

    rows = list_projection_audit_index("sess-audit-1", agent_id="test-agent")
    assert len(rows) == 1
    assert rows[0].get("seq") == 1

    snap = load_projection_audit_snapshot(
        "sess-audit-1", seq=1, agent_id="test-agent"
    )
    assert snap is not None
    assert snap["messages"] == msgs
    assert snap["kind"] == "chat"
    assert snap["round"] == 1

    raw = json.loads(path.read_text(encoding="utf-8"))
    assert raw["body_bytes"] > 0


def test_persist_records_tools_and_usage(audit_env: Path) -> None:
    msgs = [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": "hello"},
    ]
    tools = [
        {
            "type": "function",
            "function": {
                "name": "bash",
                "description": "Run a shell command",
                "parameters": {"type": "object"},
            },
        }
    ]
    path = persist_llm_projection_audit(
        msgs,
        kind="chat",
        round_index=2,
        tools=tools,
        extra={"max_tool_rounds": 16},
    )
    assert path is not None and path.is_file()

    raw = json.loads(path.read_text(encoding="utf-8"))
    assert raw["tools"] == tools
    assert raw["tools_count"] == 1
    assert raw["tools_bytes"] > 0
    assert raw["request_bytes"] == raw["body_bytes"] + raw["tools_bytes"]

    ok = append_projection_audit_usage(
        path,
        {"prompt_tokens": 123, "completion_tokens": 4, "total_tokens": 127},
        meta={"tool_calls": 0, "finish_reason": "stop"},
    )
    assert ok is True

    updated = json.loads(path.read_text(encoding="utf-8"))
    assert updated["usage"]["prompt_tokens"] == 123
    assert updated["post_call_meta"]["finish_reason"] == "stop"

    rows = list_projection_audit_index("sess-audit-1", agent_id="test-agent")
    assert rows[-1]["meta"]["max_tool_rounds"] == 16
    assert rows[-1]["usage"]["prompt_tokens"] == 123
    assert rows[-1]["post_call_meta"]["tool_calls"] == 0


# ---------- retention / prune ----------
def _make_snapshots(audit_dir: Path, n: int) -> None:
    import time as _time

    audit_dir.mkdir(parents=True, exist_ok=True)
    for i in range(1, n + 1):
        p = audit_dir / f"{i:08d}-chat-r{i:03d}.json"
        p.write_text(json.dumps({"seq": i, "messages": []}), encoding="utf-8")
        # stagger mtimes so age-based pruning is deterministic
        _time.sleep(0.001)
    with (audit_dir / "index.jsonl").open("w", encoding="utf-8") as fh:
        for i in range(1, n + 1):
            fh.write(json.dumps({"seq": i, "file": f"{i:08d}-chat-r{i:03d}.json"}) + "\n")


def test_prune_keeps_newest_by_count(tmp_path: Path) -> None:
    from seed.core.projection_audit import prune_projection_audit

    d = tmp_path / "sess"
    _make_snapshots(d, 10)
    stats = prune_projection_audit(d, keep=3, max_days=0)
    assert stats["kept"] == 3
    assert stats["removed"] == 7
    names = sorted(p.name for p in d.glob("*.json"))
    assert names == [
        "00000008-chat-r008.json",
        "00000009-chat-r009.json",
        "00000010-chat-r010.json",
    ]
    idx = [json.loads(l) for l in (d / "index.jsonl").read_text().splitlines() if l.strip()]
    assert [r["seq"] for r in idx] == [8, 9, 10]


def test_prune_dry_run_changes_nothing(tmp_path: Path) -> None:
    from seed.core.projection_audit import prune_projection_audit

    d = tmp_path / "sess"
    _make_snapshots(d, 5)
    stats = prune_projection_audit(d, keep=1, max_days=0, dry_run=True)
    assert stats["removed"] == 4
    assert stats["freed_bytes"] > 0
    assert len(list(d.glob("*.json"))) == 5


def test_prune_by_age(tmp_path: Path) -> None:
    import os as _os
    from seed.core.projection_audit import prune_projection_audit

    d = tmp_path / "sess"
    _make_snapshots(d, 4)
    old = d / "00000001-chat-r001.json"
    old_ts = old.stat().st_mtime - 40 * 86400
    _os.utime(old, (old_ts, old_ts))
    stats = prune_projection_audit(d, keep=0, max_days=30)
    assert stats["removed"] == 1
    assert not old.exists()


def test_prune_unlimited_keeps_all(tmp_path: Path) -> None:
    from seed.core.projection_audit import prune_projection_audit

    d = tmp_path / "sess"
    _make_snapshots(d, 4)
    stats = prune_projection_audit(d, keep=0, max_days=0)
    assert stats["removed"] == 0
    assert len(list(d.glob("*.json"))) == 4


def test_prune_root_walks_sessions(tmp_path: Path) -> None:
    from seed.core.projection_audit import prune_projection_audit_root

    _make_snapshots(tmp_path / "a", 6)
    _make_snapshots(tmp_path / "b", 6)
    stats = prune_projection_audit_root(tmp_path, keep=2, max_days=0)
    assert stats["sessions"] == 2
    assert stats["kept"] == 4
    assert stats["removed"] == 8


def test_keep_and_max_days_env(monkeypatch: pytest.MonkeyPatch) -> None:
    from seed.core.projection_audit import projection_audit_keep, projection_audit_max_days

    monkeypatch.delenv("SEED_LLM_PROJECTION_AUDIT_KEEP", raising=False)
    monkeypatch.delenv("SEED_LLM_PROJECTION_AUDIT_MAX_DAYS", raising=False)
    assert projection_audit_keep() == 60
    assert projection_audit_max_days() == 30
    monkeypatch.setenv("SEED_LLM_PROJECTION_AUDIT_KEEP", "5")
    monkeypatch.setenv("SEED_LLM_PROJECTION_AUDIT_MAX_DAYS", "0")
    assert projection_audit_keep() == 5
    assert projection_audit_max_days() == 0
    monkeypatch.setenv("SEED_LLM_PROJECTION_AUDIT_KEEP", "bogus")
    assert projection_audit_keep() == 60
