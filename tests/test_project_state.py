"""seed.core.project_state：项目级会话状态路径 + 只读拼装。"""
from pathlib import Path

import seed.core.project_state as ps


def _setup(tmp_path, monkeypatch):
    monkeypatch.setattr("seed.core.paths.agent_home", lambda agent_id: tmp_path / agent_id)


def _write_shard(root: Path, sid: str, text: str, updated_at: str, note: str = ""):
    (root / "sessions").mkdir(parents=True, exist_ok=True)
    (root / "sessions" / f"{sid}.md").write_text(text, encoding="utf-8")
    import json

    (root / "sessions" / f"{sid}.json").write_text(
        json.dumps({"session_id": sid, "updated_at": updated_at, "chars": len(text), "note": note}),
        encoding="utf-8",
    )


def test_state_root_is_project_scoped(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    a = ps.state_root("default", "p1")
    b = ps.state_root("default", "p2")
    u = ps.state_root("default", "")
    assert a != b and a.parent.name == "p1"
    assert u.name == "state" and u.parent.name == ps.UNASSIGNED_DIR


def test_compose_empty_project_returns_empty(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    assert ps.compose_state_text("default", "p1", "s1") == ""


def test_compose_includes_own_shard_and_other_summaries(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    root = ps.state_root("default", "p1")
    _write_shard(root, "s1", "我的进度", "2026-01-01T00:00:00+00:00", "own note")
    _write_shard(root, "s2", "别人的进度", "2026-01-02T00:00:00+00:00", "peer note")

    text = ps.compose_state_text("default", "p1", "s1")
    assert "本会话状态" in text and "我的进度" in text
    assert "s2" in text and "peer note" in text
    assert "别人的进度" not in text  # 其它会话只给摘要，不给全文


def test_compose_respects_max_chars(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    root = ps.state_root("default", "p1")
    _write_shard(root, "s1", "x" * 5000, "2026-01-01T00:00:00+00:00")
    text = ps.compose_state_text("default", "p1", "s1", max_chars=200)
    assert len(text) <= 220 and "已截断" in text


def test_compose_isolated_between_projects(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    _write_shard(ps.state_root("default", "p1"), "s1", "p1 状态", "2026-01-01T00:00:00+00:00")
    assert ps.compose_state_text("default", "p2", "s1") == ""
