"""项目级会话状态（跨会话共享、按会话分片）的路径与读取助手。

写入侧在 ``seed_tools.state_tools``（工具 ``state_write`` / ``state_read`` /
``state_list``），布局：

    <agent_home>/projects-data/<project_id>/state/sessions/<session_id>.md      会话分片
    <agent_home>/projects-data/<project_id>/state/sessions/<session_id>.json    元数据
    <agent_home>/projects-data/<project_id>/state/index.md                      索引

作用域 = **项目**：同项目内的会话共读这份状态，不同项目互相隔离
（未分类 → ``__unassigned__``）。这里只提供路径 + 只读拼装，
给「compact 后注入 system prompt」这类宿主侧读取用，避免两边各写一份路径公式。
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

UNASSIGNED_DIR = "__unassigned__"
DEFAULT_MAX_CHARS = 4000


def state_root(agent_id: str, project_id: str = "") -> Path:
    """项目级状态目录：agents/<id>/projects-data/<pid>/state。"""
    from seed.core.paths import agent_home

    pid = str(project_id or "").strip() or UNASSIGNED_DIR
    return agent_home(agent_id) / "projects-data" / pid / "state"


def shard_path(root: Path, session_id: str) -> Path:
    return root / "sessions" / f"{session_id}.md"


def read_shard(root: Path, session_id: str) -> str:
    """读某个会话的分片正文；不存在返回空串。"""
    p = shard_path(root, session_id)
    try:
        return p.read_text(encoding="utf-8").strip() if p.is_file() else ""
    except OSError:
        return ""


def list_shards(root: Path) -> list[dict[str, Any]]:
    """列出项目下所有分片元信息（updated_at 倒序）。"""
    out: list[dict[str, Any]] = []
    sdir = root / "sessions"
    if not sdir.is_dir():
        return out
    for mp in sdir.glob("*.json"):
        try:
            meta = json.loads(mp.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(meta, dict):
            continue
        out.append(
            {
                "session_id": mp.stem,
                "updated_at": str(meta.get("updated_at") or ""),
                "chars": int(meta.get("chars") or 0),
                "note": str(meta.get("note") or ""),
            }
        )
    out.sort(key=lambda r: r["updated_at"], reverse=True)
    return out


def compose_state_text(
    agent_id: str,
    project_id: str = "",
    session_id: str = "",
    *,
    max_chars: int = DEFAULT_MAX_CHARS,
) -> str:
    """拼出要注入 prompt 的项目状态文本：本会话分片 + 同项目其它会话摘要。

    本项目没有任何状态时返回空串（调用方决定是否给提示）。
    """
    root = state_root(agent_id, project_id)
    shards = list_shards(root)
    own_text = read_shard(root, session_id) if session_id else ""

    parts: list[str] = []
    if own_text:
        parts.append("### 本会话状态\n" + own_text)
    others = [s for s in shards if s["session_id"] != session_id]
    if others:
        lines = ["### 同项目其它会话状态（用 state_read(session_id) 读全文）"]
        for s in others[:20]:
            note = (s["note"] or "").replace("\n", " ")[:80]
            lines.append(f"- {s['session_id']} | {s['updated_at']} | {note or '(无备注)'}")
        parts.append("\n".join(lines))

    text = "\n\n".join(parts).strip()
    if len(text) > max_chars:
        text = text[: max(0, max_chars - 20)].rstrip() + "\n…(已截断)"
    return text
