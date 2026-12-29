"""agent_tools 分层规则：innate.deny 必须真正生效，acquired 只放显式 allow。"""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pytest

from seed.integrations import agent_tools as at


@pytest.fixture()
def fake_home(tmp_path: Path):
    """把 agent_home 指到临时目录，写入 tools.json。"""

    def _make(agent_id: str, data: dict) -> Path:
        d = tmp_path / agent_id
        d.mkdir(parents=True, exist_ok=True)
        (d / "tools.json").write_text(json.dumps(data), encoding="utf-8")
        return d

    with patch.object(at, "agent_home", lambda aid: tmp_path / aid):
        yield _make


def test_innate_deny_removes_tool_even_if_not_acquired(fake_home):
    fake_home("a", {"innate": {"deny": ["file_write"]}})
    at.reset_agent_tools_cache()
    reg, _ = at.get_tools_for_agent("a")
    names = {t.name for t in reg.list_all()}
    assert "file_write" not in names


def test_acquired_allow_adds_back(fake_home):
    fake_home("b", {"innate": {"deny": ["file_write"]}, "acquired": {"allow": ["bash"]}})
    at.reset_agent_tools_cache()
    reg, _ = at.get_tools_for_agent("b")
    names = {t.name for t in reg.list_all()}
    assert "bash" in names
    assert "file_write" not in names


def test_acquired_deny_wins(fake_home):
    fake_home("c", {"innate": {"deny": ["bash"]}, "acquired": {"allow": ["bash"], "deny": ["bash"]}})
    at.reset_agent_tools_cache()
    reg, _ = at.get_tools_for_agent("c")
    names = {t.name for t in reg.list_all()}
    assert "bash" not in names


def test_acquired_prefix_allow(fake_home):
    fake_home("d", {"innate": {"deny": ["file_write"]}, "acquired": {"allow_prefixes": ["browser_"]}})
    at.reset_agent_tools_cache()
    reg, _ = at.get_tools_for_agent("d")
    names = {t.name for t in reg.list_all()}
    assert "browser_screenshot" in names
    assert "file_write" not in names


def test_no_tools_json_keeps_capability_tools(fake_home):
    """全新 agent（无 tools.json）必须仍有 bash/file_write 等能力工具。"""
    at.reset_agent_tools_cache()
    reg, _ = at.get_tools_for_agent("fresh")
    names = {t.name for t in reg.list_all()}
    assert "bash" in names
    assert "file_write" in names
    assert "file_edit" in names
    # 写/副作用工具仍默认拒绝
    assert "db" not in names
    assert "image_generate" not in names


def test_no_tools_json_side_effect_tools_denied(fake_home):
    at.reset_agent_tools_cache()
    reg, _ = at.get_tools_for_agent("fresh2")
    names = {t.name for t in reg.list_all()}
    for n in ("dispatch", "parallel", "hub_send", "a2a", "session_message"):
        assert n not in names, n


def test_tools_json_without_innate_still_gets_bash(fake_home):
    """tools.json 只有 acquired.allow（老 UI 保存的形态）时，bash 仍应可用。"""
    fake_home("old", {"acquired": {"allow": ["file_read"]}})
    at.reset_agent_tools_cache()
    reg, _ = at.get_tools_for_agent("old")
    names = {t.name for t in reg.list_all()}
    assert "bash" in names
