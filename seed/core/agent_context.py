"""Context-local active LLM session id (for tools and logging during a turn).

Uses contextvars (not threading.local) so that asyncio.to_thread()
execution (sync tool handlers) also inherits the active context.
"""
from __future__ import annotations

from contextvars import ContextVar
from typing import Optional

_session_id: ContextVar[Optional[str]] = ContextVar("session_id", default=None)
_episodic_project_scoped: ContextVar[bool] = ContextVar(
    "episodic_project_scoped", default=False
)
_episodic_project_id: ContextVar[str] = ContextVar("episodic_project_id", default="")
_project_workspace_cwd: ContextVar[Optional[str]] = ContextVar(
    "project_workspace_cwd", default=None
)
_instruction_bundle: ContextVar[Optional[str]] = ContextVar(
    "instruction_bundle", default=None
)
_vision_preset_id: ContextVar[str] = ContextVar("vision_preset_id", default="")
_image_gen_preset_id: ContextVar[str] = ContextVar("image_gen_preset_id", default="")
_audio_preset_id: ContextVar[str] = ContextVar("audio_preset_id", default="")
_music_preset_id: ContextVar[str] = ContextVar("music_preset_id", default="")
_video_gen_preset_id: ContextVar[str] = ContextVar("video_gen_preset_id", default="")
_active_agent_id: ContextVar[str] = ContextVar("active_agent_id", default="")
# 发起本次工具调用 / turn 的会话身份 (agent_id, project_id, session_id)。
# 与 _session_id 的区别：带 project_id，且「未分类」归一化为 ""。
_chat_ctx: ContextVar[Optional[tuple[str, str, str]]] = ContextVar("chat_ctx", default=None)
# 跨会话调用链（防环 & 深度限制）：((agent_id, project_id, session_id), ...)
_session_call_chain: ContextVar[tuple[tuple[str, str, str], ...]] = ContextVar(
    "session_call_chain", default=()
)


def set_active_llm_session(session_id: Optional[str]) -> None:
    if session_id:
        _session_id.set(session_id)
    else:
        _session_id.set(None)


def get_active_llm_session() -> Optional[str]:
    return _session_id.get()


def set_active_project_episodic(scoped: bool, project_id: str = "") -> None:
    """
    Web UI chat: scoped=True 时 episodic 注入与 memory_search 按 project_id 隔离。
    project_id 为空表示「无项目」会话，只匹配未带 ## Project 的经验文件。
    CLI/cron：不要调用或 scoped=False，保持原有「不按项目过滤」行为。
    """
    _episodic_project_scoped.set(bool(scoped))
    _episodic_project_id.set((project_id or "").strip() if scoped else "")


def clear_active_project_episodic() -> None:
    _episodic_project_scoped.set(False)
    _episodic_project_id.set("")


def episodic_project_scope_active() -> bool:
    return _episodic_project_scoped.get()


def active_episodic_project_id() -> str:
    """当前 Web 请求下的项目 id（仅当 scope 开启时有效；否则返回空字符串）。"""
    if not _episodic_project_scoped.get():
        return ""
    return _episodic_project_id.get() or ""


def set_active_project_workspace(path: Optional[str]) -> None:
    """Web UI chat: default shell cwd when tools omit ``cwd``."""
    p = (path or "").strip()
    _project_workspace_cwd.set(p if p else None)


def get_active_project_workspace_cwd() -> Optional[str]:
    return _project_workspace_cwd.get()


def clear_active_project_workspace() -> None:
    _project_workspace_cwd.set(None)


def set_active_instruction_bundle(bundle: Optional[str]) -> None:
    b = (bundle or "").strip()
    _instruction_bundle.set(b if b else None)


def get_active_instruction_bundle() -> Optional[str]:
    return _instruction_bundle.get()


def clear_active_instruction_bundle() -> None:
    _instruction_bundle.set(None)


def set_active_vision_preset(preset_id: Optional[str]) -> None:
    _vision_preset_id.set((preset_id or "").strip())


def get_active_vision_preset() -> str:
    return _vision_preset_id.get() or ""


def clear_active_vision_preset() -> None:
    _vision_preset_id.set("")


def set_active_image_gen_preset(preset_id: Optional[str]) -> None:
    _image_gen_preset_id.set((preset_id or "").strip())


def get_active_image_gen_preset() -> str:
    return _image_gen_preset_id.get() or ""


def clear_active_image_gen_preset() -> None:
    _image_gen_preset_id.set("")


def set_active_audio_preset(preset_id: Optional[str]) -> None:
    _audio_preset_id.set((preset_id or "").strip())


def get_active_audio_preset() -> str:
    return _audio_preset_id.get() or ""


def clear_active_audio_preset() -> None:
    _audio_preset_id.set("")


def set_active_music_preset(preset_id: Optional[str]) -> None:
    _music_preset_id.set((preset_id or "").strip())


def get_active_music_preset() -> str:
    return _music_preset_id.get() or ""


def clear_active_music_preset() -> None:
    _music_preset_id.set("")


def set_active_video_gen_preset(preset_id: Optional[str]) -> None:
    _video_gen_preset_id.set((preset_id or "").strip())


def get_active_video_gen_preset() -> str:
    return _video_gen_preset_id.get() or ""


def clear_active_video_gen_preset() -> None:
    _video_gen_preset_id.set("")


def set_active_agent_id(agent_id: Optional[str]) -> None:
    _active_agent_id.set((agent_id or "").strip() or "default")


def get_active_agent_id() -> str:
    return _active_agent_id.get() or "default"


def clear_active_agent_id() -> None:
    _active_agent_id.set("")


def set_active_chat_ctx(
    agent_id: Optional[str],
    project_id: Optional[str],
    session_id: Optional[str],
):
    """设置当前 turn 的会话身份；返回 Token，调用方用 ``reset`` 恢复旧值。

    ``project_id`` 为 ``"__unassigned__"`` / None 时归一化为 ``""``。
    用 Token + reset（而不是 set(None)）是为了嵌套 turn 不互相污染。
    """
    aid = (agent_id or "").strip() or "default"
    pid = (project_id or "").strip()
    if pid == "__unassigned__":
        pid = ""
    sid = (session_id or "").strip()
    if not sid:
        return None
    return _chat_ctx.set((aid, pid, sid))


def get_active_chat_ctx() -> Optional[tuple[str, str, str]]:
    """当前会话身份 (agent_id, project_id, session_id)；无则 None。"""
    return _chat_ctx.get()


def reset_active_chat_ctx(token) -> None:
    if token is not None:
        _chat_ctx.reset(token)


def clear_active_chat_ctx() -> None:
    _chat_ctx.set(None)


def get_session_call_chain() -> tuple[tuple[str, str, str], ...]:
    return _session_call_chain.get()


def set_session_call_chain(chain: tuple[tuple[str, str, str], ...]):
    """设置调用链，返回 ContextVar token（交给 reset_session_call_chain 还原）。"""
    return _session_call_chain.set(chain)


def reset_session_call_chain(token) -> None:
    if token is not None:
        _session_call_chain.reset(token)
