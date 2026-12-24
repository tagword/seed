"""Persist exact LLM request message lists (api_msgs) for later replay/audit.

Retention: snapshots are pruned to the newest ``SEED_LLM_PROJECTION_AUDIT_KEEP``
per session (default 60, 0 = unlimited) and to ``SEED_LLM_PROJECTION_AUDIT_MAX_DAYS``
days old (default 30, 0 = unlimited). Pruning runs opportunistically after each
persist (at most once per ``_PRUNE_EVERY`` writes per session dir) and can be
triggered explicitly via :func:`prune_projection_audit`.
"""

from __future__ import annotations

import json
import logging
import re
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from seed.core import env_access as _ea

logger = logging.getLogger(__name__)

_SAFE_RE = re.compile(r"[^a-zA-Z0-9._-]+")
_SEQ_LOCK = threading.Lock()
_SEQ_BY_DIR: Dict[str, int] = {}

_LLM_PROJECTION_AUDIT: Tuple[str, ...] = ("SEED_LLM_PROJECTION_AUDIT",)
_LLM_PROJECTION_AUDIT_DIR: Tuple[str, ...] = ("SEED_LLM_PROJECTION_AUDIT_DIR",)
_LLM_PROJECTION_AUDIT_KEEP: Tuple[str, ...] = ("SEED_LLM_PROJECTION_AUDIT_KEEP",)
_LLM_PROJECTION_AUDIT_MAX_DAYS: Tuple[str, ...] = ("SEED_LLM_PROJECTION_AUDIT_MAX_DAYS",)

DEFAULT_KEEP = 60
DEFAULT_MAX_DAYS = 30
_PRUNE_EVERY = 20
_PRUNE_COUNTER: Dict[str, int] = {}


def projection_audit_enabled() -> bool:
    return _ea.env_truthy(*_LLM_PROJECTION_AUDIT, default="0")


def _safe_slug(session_id: str) -> str:
    s = _SAFE_RE.sub("_", (session_id or "").strip()).strip("._-") or "session"
    return s[:128]


def _parse_active_session() -> Tuple[str, str]:
    from seed.core.agent_context import get_active_agent_id, get_active_llm_session

    raw = (get_active_llm_session() or "").strip()
    aid = (get_active_agent_id() or "").strip() or "default"
    sid = raw
    if "::" in raw:
        left, _, right = raw.partition("::")
        if left.strip():
            aid = left.strip()
        sid = right.strip() or raw
    return aid, sid or "unknown"


def _audit_root(
    agent_id: str,
    session_id: str,
    project_id: Optional[str] = None,
) -> Path:
    custom = _ea.pick_nonempty(*_LLM_PROJECTION_AUDIT_DIR)
    if custom:
        base = Path(custom).expanduser().resolve()
    else:
        from seed.core.llm_sess import agent_sessions_dir, agent_project_data_subdir

        aid = (agent_id or "").strip() or "default"
        pid = (project_id or "").strip()
        if pid:
            base = agent_project_data_subdir(aid, pid, "sessions")
        else:
            base = agent_sessions_dir(aid)
    slug = _safe_slug(session_id)
    return (base / "_audit" / slug).resolve()


def _next_seq(audit_dir: Path) -> int:
    key = str(audit_dir)
    with _SEQ_LOCK:
        if key not in _SEQ_BY_DIR:
            seq_file = audit_dir / "_seq"
            try:
                if seq_file.is_file():
                    _SEQ_BY_DIR[key] = max(0, int(seq_file.read_text(encoding="utf-8").strip()))
                else:
                    _SEQ_BY_DIR[key] = 0
            except (OSError, ValueError):
                _SEQ_BY_DIR[key] = 0
        _SEQ_BY_DIR[key] += 1
        n = _SEQ_BY_DIR[key]
    seq_file = audit_dir / "_seq"
    try:
        audit_dir.mkdir(parents=True, exist_ok=True)
        seq_file.write_text(str(n) + "\n", encoding="utf-8")
    except OSError:
        pass
    return n


def _json_safe_copy(messages: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    try:
        return json.loads(json.dumps(messages, ensure_ascii=False, default=str))
    except (TypeError, ValueError):
        out: List[Dict[str, Any]] = []
        for m in messages:
            if isinstance(m, dict):
                out.append({k: v for k, v in m.items()})
        return out


def _json_body_bytes(value: Any) -> int:
    return len(json.dumps(value, ensure_ascii=False, default=str).encode("utf-8"))


def persist_llm_projection_audit(
    messages: List[Dict[str, Any]],
    *,
    kind: str = "chat",
    round_index: int = 0,
    tools: Optional[List[Dict[str, Any]]] = None,
    agent_id: Optional[str] = None,
    session_id: Optional[str] = None,
    project_id: Optional[str] = None,
    extra: Optional[Dict[str, Any]] = None,
) -> Optional[Path]:
    """
    Write a snapshot of the exact ``messages`` list sent to the LLM (or summarizer).

    Layout::
      <sessions>/_audit/<session_slug>/000042-chat-r001.json
      <sessions>/_audit/<session_slug>/index.jsonl   # one line per snapshot

    Enable with ``SEED_LLM_PROJECTION_AUDIT=1`` (``CODEAGENT_LLM_PROJECTION_AUDIT`` via bridge).
    Override root with ``SEED_LLM_PROJECTION_AUDIT_DIR`` (otherwise next to session JSON).
    """
    if not projection_audit_enabled():
        return None
    if not messages:
        return None

    aid, sid = _parse_active_session()
    if agent_id:
        aid = (agent_id or "").strip() or aid
    if session_id:
        sid = (session_id or "").strip() or sid

    pid = (project_id or "").strip()
    if not pid:
        from seed.core.agent_context import active_episodic_project_id

        pid = active_episodic_project_id()

    audit_dir = _audit_root(aid, sid, pid or None)
    try:
        audit_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        logger.debug("projection audit mkdir failed: %s", exc)
        return None

    seq = _next_seq(audit_dir)
    k = re.sub(r"[^a-z0-9_]+", "_", (kind or "chat").strip().lower()) or "chat"
    fname = f"{seq:08d}-{k}-r{int(round_index):03d}.json"
    out_path = audit_dir / fname

    payload_messages = _json_safe_copy(messages)
    body_bytes = _json_body_bytes(payload_messages)
    payload_tools = _json_safe_copy(tools or []) if tools else []
    tools_bytes = _json_body_bytes(payload_tools) if payload_tools else 0
    record: Dict[str, Any] = {
        "version": 1,
        "ts": datetime.now(timezone.utc).isoformat(),
        "seq": seq,
        "kind": k,
        "round": int(round_index),
        "agent_id": aid,
        "session_id": sid,
        "project_id": pid or None,
        "message_count": len(payload_messages),
        "body_bytes": body_bytes,
        "tools_count": len(payload_tools),
        "tools_bytes": tools_bytes,
        "request_bytes": body_bytes + tools_bytes,
        "messages": payload_messages,
    }
    if payload_tools:
        record["tools"] = payload_tools
    if extra:
        record["meta"] = dict(extra)

    try:
        tmp = out_path.with_suffix(".json.tmp")
        tmp.write_text(
            json.dumps(record, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        tmp.replace(out_path)
        index_line = {
            "seq": seq,
            "file": fname,
            "ts": record["ts"],
            "kind": k,
            "round": int(round_index),
            "body_bytes": body_bytes,
            "tools_count": len(payload_tools),
            "tools_bytes": tools_bytes,
            "request_bytes": body_bytes + tools_bytes,
            "message_count": len(payload_messages),
        }
        if extra:
            index_line["meta"] = _json_safe_copy(extra)
        with (audit_dir / "index.jsonl").open("a", encoding="utf-8") as idx:
            idx.write(json.dumps(index_line, ensure_ascii=False) + "\n")
    except OSError as exc:
        logger.warning("projection audit write failed: %s", exc)
        return None
    _maybe_prune(audit_dir)
    return out_path


def append_projection_audit_usage(
    audit_path: Optional[Path],
    usage: Optional[Dict[str, Any]],
    *,
    meta: Optional[Dict[str, Any]] = None,
) -> bool:
    """Attach post-call usage metadata to an audit snapshot."""
    if not audit_path or not usage:
        return False
    path = Path(audit_path)
    if not path.is_file():
        return False
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(record, dict):
            return False
        record["usage"] = dict(usage)
        if meta:
            existing = record.get("post_call_meta")
            merged = dict(existing) if isinstance(existing, dict) else {}
            merged.update(meta)
            record["post_call_meta"] = merged
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(
            json.dumps(record, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        tmp.replace(path)

        idx_path = path.parent / "index.jsonl"
        if idx_path.is_file():
            lines: List[str] = []
            for line in idx_path.read_text(encoding="utf-8").splitlines():
                raw = line.strip()
                if not raw:
                    continue
                try:
                    item = json.loads(raw)
                except json.JSONDecodeError:
                    lines.append(line)
                    continue
                if isinstance(item, dict) and item.get("file") == path.name:
                    item["usage"] = dict(usage)
                    if meta:
                        item["post_call_meta"] = dict(meta)
                lines.append(json.dumps(item, ensure_ascii=False))
            idx_path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
    except (OSError, json.JSONDecodeError) as exc:
        logger.warning("projection audit usage append failed: %s", exc)
        return False
    return True


def projection_audit_keep() -> int:
    """Max snapshots kept per session (``SEED_LLM_PROJECTION_AUDIT_KEEP``).

    0 = unlimited. Negative / unparsable values fall back to the default.
    """
    n = _ea.pick_int(DEFAULT_KEEP, *_LLM_PROJECTION_AUDIT_KEEP)
    return n if n >= 0 else DEFAULT_KEEP


def projection_audit_max_days() -> int:
    """Max age in days for snapshots (``SEED_LLM_PROJECTION_AUDIT_MAX_DAYS``).

    0 = unlimited. Negative / unparsable values fall back to the default.
    """
    n = _ea.pick_int(DEFAULT_MAX_DAYS, *_LLM_PROJECTION_AUDIT_MAX_DAYS)
    return n if n >= 0 else DEFAULT_MAX_DAYS


def prune_projection_audit(
    audit_dir: Path,
    *,
    keep: Optional[int] = None,
    max_days: Optional[int] = None,
    dry_run: bool = False,
) -> Dict[str, Any]:
    """Prune old snapshots in one session audit dir.

    Keeps the newest ``keep`` snapshots (by seq) and drops any snapshot older
    than ``max_days``. ``index.jsonl`` is rewritten to match the surviving
    files; ``_seq`` is never lowered (seq must stay monotonic).
    """
    audit_dir = Path(audit_dir)
    k = projection_audit_keep() if keep is None else int(keep)
    d = projection_audit_max_days() if max_days is None else int(max_days)
    stats: Dict[str, Any] = {"kept": 0, "removed": 0, "freed_bytes": 0}
    if not audit_dir.is_dir():
        return stats

    files = sorted(audit_dir.glob("[0-9]*-*.json"))
    if not files:
        return stats

    cutoff_ts = None
    if d > 0:
        cutoff_ts = datetime.now(timezone.utc).timestamp() - d * 86400

    doomed: List[Path] = []
    # 1) age-based
    if cutoff_ts is not None:
        for f in files:
            try:
                if f.stat().st_mtime < cutoff_ts:
                    doomed.append(f)
            except OSError:
                continue
    # 2) count-based (newest `k` survive, by seq prefix)
    if k > 0 and len(files) > k:
        by_seq = sorted(files, key=lambda p: p.name)
        doomed.extend(by_seq[: len(by_seq) - k])

    doomed_set = {p.name for p in doomed}
    stats["kept"] = len(files) - len(doomed_set)
    stats["removed"] = len(doomed_set)

    if dry_run:
        for f in doomed:
            try:
                stats["freed_bytes"] += f.stat().st_size
            except OSError:
                pass
        return stats

    for f in doomed:
        try:
            stats["freed_bytes"] += f.stat().st_size
            f.unlink()
        except OSError:
            stats["removed"] -= 1

    # rewrite index.jsonl without the removed entries
    idx_path = audit_dir / "index.jsonl"
    if idx_path.is_file() and doomed_set:
        try:
            kept_lines: List[str] = []
            for line in idx_path.read_text(encoding="utf-8").splitlines():
                raw = line.strip()
                if not raw:
                    continue
                try:
                    item = json.loads(raw)
                except json.JSONDecodeError:
                    continue
                if isinstance(item, dict) and item.get("file") in doomed_set:
                    continue
                kept_lines.append(json.dumps(item, ensure_ascii=False))
            tmp = idx_path.with_suffix(".jsonl.tmp")
            tmp.write_text(
                "\n".join(kept_lines) + ("\n" if kept_lines else ""),
                encoding="utf-8",
            )
            tmp.replace(idx_path)
        except OSError as exc:
            logger.warning("projection audit index rewrite failed: %s", exc)
    return stats


def prune_projection_audit_root(
    root: Path,
    *,
    keep: Optional[int] = None,
    max_days: Optional[int] = None,
    dry_run: bool = False,
) -> Dict[str, Any]:
    """Prune every ``<root>/<session>/`` audit dir under one audit root."""
    root = Path(root)
    total: Dict[str, Any] = {"sessions": 0, "kept": 0, "removed": 0, "freed_bytes": 0}
    if not root.is_dir():
        return total
    for sub in sorted(root.iterdir()):
        if not sub.is_dir() or sub.name.startswith("_"):
            continue
        st = prune_projection_audit(sub, keep=keep, max_days=max_days, dry_run=dry_run)
        total["sessions"] += 1
        total["kept"] += st["kept"]
        total["removed"] += st["removed"]
        total["freed_bytes"] += st["freed_bytes"]
    return total


def prune_projection_audit_all(
    *,
    keep: Optional[int] = None,
    max_days: Optional[int] = None,
    dry_run: bool = False,
) -> Dict[str, Any]:
    """Prune every session audit dir under the default agent sessions root.

    Covers both ``<agent>/sessions/_audit`` and every
    ``<agent>/projects-data/<pid>/sessions/_audit``.
    """
    from seed.core.llm_sess import agent_sessions_dir

    roots: List[Path] = []
    try:
        base = agent_sessions_dir(None)
    except Exception:  # noqa: BLE001
        return {"sessions": 0, "kept": 0, "removed": 0, "freed_bytes": 0}
    roots.append(base / "_audit")
    # project-scoped session dirs: <base>/../projects-data/<pid>/sessions/_audit
    try:
        pdata = base.parent / "projects-data"
        if pdata.is_dir():
            for pid_dir in sorted(pdata.iterdir()):
                cand = pid_dir / "sessions" / "_audit"
                if cand.is_dir():
                    roots.append(cand)
    except OSError:
        pass
    total: Dict[str, Any] = {"sessions": 0, "kept": 0, "removed": 0, "freed_bytes": 0}
    for root in roots:
        st = prune_projection_audit_root(root, keep=keep, max_days=max_days, dry_run=dry_run)
        for k in ("sessions", "kept", "removed", "freed_bytes"):
            total[k] += st[k]
    return total


def _maybe_prune(audit_dir: Path) -> None:
    """Opportunistic prune after a persist (throttled per dir)."""
    key = str(audit_dir)
    n = _PRUNE_COUNTER.get(key, 0) + 1
    if n < _PRUNE_EVERY:
        _PRUNE_COUNTER[key] = n
        return
    _PRUNE_COUNTER[key] = 0
    try:
        prune_projection_audit(audit_dir)
    except Exception:  # noqa: BLE001 - pruning must never break a chat turn
        logger.debug("projection audit prune failed", exc_info=True)


def list_projection_audit_index(
    session_id: str,
    *,
    agent_id: Optional[str] = None,
    project_id: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Read ``index.jsonl`` entries for a session (newest last)."""
    aid = (agent_id or "").strip() or "default"
    audit_dir = _audit_root(aid, session_id, project_id)
    idx_path = audit_dir / "index.jsonl"
    if not idx_path.is_file():
        return []
    rows: List[Dict[str, Any]] = []
    try:
        for line in idx_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            raw = json.loads(line)
            if isinstance(raw, dict):
                rows.append(raw)
    except (OSError, json.JSONDecodeError):
        return []
    return rows


def load_projection_audit_snapshot(
    session_id: str,
    *,
    seq: Optional[int] = None,
    path: Optional[Path] = None,
    agent_id: Optional[str] = None,
    project_id: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Load one audit JSON by ``seq`` or explicit ``path``."""
    if path is not None:
        p = Path(path)
    else:
        if seq is None:
            return None
        aid = (agent_id or "").strip() or "default"
        audit_dir = _audit_root(aid, session_id, project_id)
        matches = sorted(audit_dir.glob(f"{int(seq):08d}-*.json"))
        if not matches:
            return None
        p = matches[0]
    if not p.is_file():
        return None
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return raw if isinstance(raw, dict) else None
