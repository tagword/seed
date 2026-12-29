"""Per-agent tools registry (seed stack — no codeagent dependency)."""

from __future__ import annotations

import json
import logging
import os
from collections.abc import Iterable
from dataclasses import dataclass

from seed.core.paths import agent_home, agent_id_default
from seed_tools import ToolExecutor, ToolRegistry, setup_builtin_tools

logger = logging.getLogger(__name__)


@dataclass
class ToolLayerRule:
    allow: set[str]
    deny: set[str]
    allow_prefixes: tuple[str, ...]
    deny_prefixes: tuple[str, ...]


def _as_set(xs: object) -> set[str]:
    if not isinstance(xs, list):
        return set()
    return {str(x).strip() for x in xs if isinstance(x, str) and str(x).strip()}


def _as_prefixes(xs: object) -> tuple[str, ...]:
    if not isinstance(xs, list):
        return ()
    return tuple(str(x).strip() for x in xs if isinstance(x, str) and str(x).strip())


def _load_tools_json(agent_id: str) -> dict[str, object]:
    p = agent_home(agent_id) / "tools.json"
    if not p.is_file():
        return {}
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}
    return raw if isinstance(raw, dict) else {}


def _layer_rule(raw: dict[str, object], key: str) -> ToolLayerRule:
    d = raw.get(key)
    if not isinstance(d, dict):
        d = {}
    return ToolLayerRule(
        allow=_as_set(d.get("allow")),
        deny=_as_set(d.get("deny")),
        allow_prefixes=_as_prefixes(d.get("allow_prefixes")),
        deny_prefixes=_as_prefixes(d.get("deny_prefixes")),
    )


def _match_prefix(name: str, prefixes: Iterable[str]) -> bool:
    return any(p and name.startswith(p) for p in prefixes)


_INNATE_DENY_PREFIXES: tuple[str, ...] = ("mcp__",)
_INNATE_DENY_NAMES: set[str] = {
    "file_write",
    "file_edit",
    "bash",
    "bash_tool",
    "notebook_edit_tool",
    "seed_cron_apply",
    "codeagent_cron_apply",
    "test_run",
    "mcp_call",
    "apply_patch",
    "symbol_index_refresh",
}

# 写/副作用/越权工具：默认不进 innate，需 acquired.allow 显式授予。
# 单独成表，便于 `_default_innate_allowed` 在「无 tools.json」时区分：
#   - 老表里的 file_write/file_edit/bash… 属于「能力工具」，无 tools.json 时仍给 innate
#     （否则全新 agent / 删掉 tools.json 的 agent 会连 bash 都没有）
#   - 本表属于「危险工具」，无 tools.json 时也不给
_SIDE_EFFECT_DENY_NAMES: set[str] = {
    "workspace_verify",      # 可执行任意 shell command → bash 的绕道
    "refactor",              # 重命名符号会改代码
    "scaffold",              # 生成文件
    "db",                    # execute 可写库
    "seed_cron_reload",      # 改 cron 配置
    "codeagent_cron_reload",
    "dispatch",              # 可派活给其他 agent
    "parallel",
    "call_agent",
    "session_message",       # 跨会话注入
    "session_cancel",
    "hub_send",              # 广播
    "a2a",                   # 外部 agent 调用
    "mcp_skill",
    "image_generate",        # 付费 API
    "video_generate",
    "music_generate",
    "test_gen",
}


def _default_innate_allowed(all_names: set[str], *, configured: bool = True) -> set[str]:
    """Default innate set.

    ``configured`` = 该 agent 有没有 tools.json（有 innate/acquired 规则）。
    没有配置文件的 agent 走「兼容默认」：老表里的能力工具（bash/file_write/…）
    仍进 innate，只有 ``_SIDE_EFFECT_DENY_NAMES`` 默认拒绝。
    """
    deny = _INNATE_DENY_NAMES | _SIDE_EFFECT_DENY_NAMES
    if not configured:
        deny = _SIDE_EFFECT_DENY_NAMES
    out: set[str] = set()
    for n in all_names:
        if n in deny:
            continue
        if _match_prefix(n, _INNATE_DENY_PREFIXES):
            continue
        out.add(n)
    return out


def _apply_rule(base: set[str], *, rule: ToolLayerRule, all_names: set[str]) -> set[str]:
    out = set(base)
    if rule.allow_prefixes:
        out |= {n for n in all_names if _match_prefix(n, rule.allow_prefixes)}
    if rule.allow:
        out |= {n for n in rule.allow if n in all_names}
    if rule.deny_prefixes:
        out -= {n for n in out if _match_prefix(n, rule.deny_prefixes)}
    if rule.deny:
        out -= {n for n in rule.deny}
    return out


_CACHE: dict[str, tuple[ToolRegistry, ToolExecutor]] = {}


def _env_truthy(name: str, default: str = "0") -> bool:
    return os.environ.get(name, default).strip().lower() in ("1", "true", "yes", "on")


def get_tools_for_agent(agent_id: str) -> tuple[ToolRegistry, ToolExecutor]:
    """
    Build or return cached (registry, executor) for an agent.

    Env:
      SEED_AGENT_TOOLS_NO_CACHE / CODEAGENT_AGENT_TOOLS_NO_CACHE
      SEED_AGENT_TOOLS_MODE=all / CODEAGENT_AGENT_TOOLS_MODE=all
    """
    aid = (agent_id or "").strip() or agent_id_default()
    no_cache = _env_truthy("SEED_AGENT_TOOLS_NO_CACHE") or _env_truthy("CODEAGENT_AGENT_TOOLS_NO_CACHE")
    if not no_cache:
        hit = _CACHE.get(aid)
        if hit is not None:
            return hit

    reg, ex = setup_builtin_tools()
    try:
        from seed.integrations.mcp_registry import register_mcp_tools_into_registry

        register_mcp_tools_into_registry(reg)
    except Exception:
        logger.debug("MCP tool registration skipped", exc_info=True)

    all_names = {t.name for t in reg.list_all()}
    mode = (
        os.environ.get("SEED_AGENT_TOOLS_MODE", "").strip().lower()
        or os.environ.get("CODEAGENT_AGENT_TOOLS_MODE", "").strip().lower()
    )
    if mode == "all":
        out = (reg, ex)
        _CACHE[aid] = out
        return out

    raw = _load_tools_json(aid)
    # 「配置过」= tools.json 里显式写了 innate 层（allow/deny 任一非空）。
    # 老 UI 保存的形态只有 acquired.allow（没有 innate 键），这种不能算配置过，
    # 否则 innate 默认集被换成「只给非危险工具」，bash/file_write 全没了。
    _inn = raw.get("innate") if isinstance(raw, dict) else None
    configured = bool(
        isinstance(_inn, dict) and (_inn.get("allow") or _inn.get("deny"))
    )
    innate_rule = _layer_rule(raw, "innate")
    acquired_rule = _layer_rule(raw, "acquired")
    innate = _apply_rule(
        _default_innate_allowed(all_names, configured=configured),
        rule=innate_rule,
        all_names=all_names,
    )
    # acquired 层只放「显式 allow / allow_prefixes」的工具：默认 innate 集合之外的
    # 工具（含被 innate.deny 踢掉的）不会自动回到 acquired，否则 innate.deny 形同虚设。
    acquired_base = {
        n for n in all_names
        if n not in innate
        and (n in acquired_rule.allow or _match_prefix(n, acquired_rule.allow_prefixes))
    }
    acquired = _apply_rule(acquired_base, rule=acquired_rule, all_names=all_names)
    allowed = set(innate) | set(acquired)
    for t in list(reg.list_all()):
        if t.name not in allowed:
            reg.unregister(t.name)

    out = (reg, ToolExecutor(reg))
    _CACHE[aid] = out
    return out


def reset_agent_tools_cache() -> None:
    _CACHE.clear()
