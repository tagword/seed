"""proj_todos：未分类（空 project_id）归到 __unassigned__ 桶。"""
from __future__ import annotations

from seed.core import proj_todos


def test_empty_project_id_goes_to_unassigned_bucket(tmp_path, monkeypatch):
    from seed.core import paths

    monkeypatch.setattr(paths, "agent_home", lambda aid, base=None: tmp_path / "agents" / (aid or "default"))
    monkeypatch.setattr(proj_todos, "agent_project_data_subdir", lambda aid, pid, sub: paths.agent_project_data_subdir(aid, pid, sub))

    p = proj_todos._store_path("default", "")
    assert "__unassigned__" in p.parts
    assert p == proj_todos._store_path("default", "__unassigned__")


def test_create_and_list_in_unassigned_bucket(tmp_path, monkeypatch):
    from seed.core import paths

    monkeypatch.setattr(paths, "agent_home", lambda aid, base=None: tmp_path / "agents" / (aid or "default"))
    monkeypatch.setattr(proj_todos, "agent_project_data_subdir", lambda aid, pid, sub: paths.agent_project_data_subdir(aid, pid, sub))

    item = proj_todos.create_todo("default", "", content="未分类待办", session_id="s1")
    rows = proj_todos.list_todos("default", "")
    assert [r["id"] for r in rows] == [item["id"]]
    assert rows[0]["content"] == "未分类待办"
    assert (tmp_path / "agents" / "default" / "projects-data" / "__unassigned__" / "todos" / "store.json").is_file()
    # 不会写到 projects-data/ 根下
    assert not (tmp_path / "agents" / "default" / "projects-data" / "todos").exists()
