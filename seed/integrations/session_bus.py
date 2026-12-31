"""会话间消息总线（宿主注入点）。

``seed`` 是独立内核包，不反向依赖宿主（codeagent）。会话级调用需要
宿主的 chat 管道（running 状态、WS 广播、取消、持久化），所以沿用
``cron_sched.register_cron_job_handler`` 的模式：宿主启动时注入实现。

工具侧（``seed_tools/session_tools.py``）只认这里的 ``get_session_bus()``，
不关心实现是谁。
"""
from __future__ import annotations

import logging
from typing import Any, Protocol

logger = logging.getLogger(__name__)

# 宿主注入的 bus 实例；None = 未注册（CLI / 测试环境）
_bus: SessionBus | None = None


class SessionBus(Protocol):
    """会话级调用总线协议（所有方法返回 JSON 可序列化的 dict）。"""

    def list_sessions(
        self,
        *,
        caller: tuple[str, str, str],
        project_id: str = "",
        query: str = "",
        limit: int = 30,
        include_archived: bool = False,
    ) -> dict[str, Any]:
        """列出会话（只读）。返回 ``{"sessions": [...], "total": n}``。

        已归档会话默认不返回；``include_archived=True`` 时一并返回。
        """
        ...

    def archive_session(
        self,
        *,
        caller: tuple[str, str, str],
        session_id: str,
        project_id: str = "",
        archived: bool = True,
    ) -> dict[str, Any]:
        """归档 / 取消归档会话。返回 ``{"status": "ok", "archived": bool, "found": bool}``。"""
        ...

    def create_project(
        self,
        *,
        caller: tuple[str, str, str],
        name: str,
        path: str = "",
    ) -> dict[str, Any]:
        """新建项目（归属 caller 的 agent）。返回 ``{"status": "ok", "project": {...}}``。"""
        ...

    def create_session(
        self,
        *,
        caller: tuple[str, str, str],
        project_id: str = "",
        title: str = "",
    ) -> dict[str, Any]:
        """新建一个空会话并注册到项目。返回 ``{"status": "ok", "session_id": ..., "project_id": ...}``。"""
        ...

    async def call(
        self,
        *,
        caller: tuple[str, str, str],
        project_id: str,
        session_id: str,
        message: str,
        wait_seconds: int = 60,
        max_tool_rounds: int = 12,
        on_timeout: str = "keep",
        busy_policy: str = "reject",
        idempotency_key: str = "",
        result_contract: str = "default",
    ) -> dict[str, Any]:
        """向目标会话发消息并取回结构化结果。

        ``idempotency_key``：同 key 同目标不重复执行（重放/续等已存在的调用）。
        ``result_contract``：``default`` = 注入四字段 JSON 结果契约并解析回 ``structured``。
        """
        ...

    async def status(
        self,
        *,
        caller: tuple[str, str, str],
        call_id: str = "",
        project_id: str = "",
        session_id: str = "",
        wait_seconds: int = 0,
    ) -> dict[str, Any]:
        """查询某次调用 / 某会话此刻状态（可续等）。"""
        ...

    async def cancel(
        self,
        *,
        caller: tuple[str, str, str],
        call_id: str,
        reason: str = "",
    ) -> dict[str, Any]:
        """取消自己会话发起的调用。"""
        ...


def register_session_bus(bus: SessionBus | None) -> None:
    """注册宿主实现；传 ``None`` 取消注册（工具将返回不可用提示）。"""
    global _bus
    _bus = bus
    if bus is not None:
        logger.debug("session bus registered: %s", type(bus).__name__)


def get_session_bus() -> SessionBus | None:
    return _bus


def session_bus_available() -> bool:
    return _bus is not None
