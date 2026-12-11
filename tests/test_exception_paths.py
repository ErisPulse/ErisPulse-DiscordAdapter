"""异常路径：监听断线/空闲超时/坏 JSON 帧/坏时间戳的留痕与软降级（离线桩）。"""

import asyncio
import logging
import time
from types import SimpleNamespace
from typing import ClassVar

import pytest
from ErisPulse.Core.Bases.websocket import WSMessage

from DiscordAdapter.Core import DiscordAdapter
from DiscordAdapter.Converter import DiscordConverter


class _HarnessAdapter(DiscordAdapter):
    """绕过框架配置加载的测试适配器，日志走标准 logging 供 caplog 捕获。"""

    accounts: ClassVar[dict] = {
        "main": SimpleNamespace(enabled=True, token="test-token", intents=33281)
    }

    def __init__(self):
        self._platform = None
        self._accounts_data = dict(self.accounts)
        self._runtime_state = {}
        self._converters = {}
        self._connect_tasks = {}
        self._dm_channels = {}
        self._message_targets = {}
        self._running = True
        self.default_timeout = 30
        self.default_retry_interval = 5
        self.logger = logging.getLogger("discord.test")

    async def emit_meta(self, *args, **kwargs):
        return None


@pytest.mark.asyncio
async def test_listen_disconnect_logs_error(caplog):
    """断线：监听中连接异常记 error 留痕，不向外抛出。"""
    a = _HarnessAdapter()

    class _BrokenWS:
        closed = False

        async def receive(self):
            raise ConnectionResetError("stub peer reset")

    a._runtime_state["main"] = {"ws": _BrokenWS(), "bot_id": "b1"}
    with caplog.at_level(logging.DEBUG):
        await a._listen("main")

    assert any(r.levelno == logging.ERROR for r in caplog.records)
    assert any("监听异常" in r.message or "listen" in r.message.lower() for r in caplog.records)


@pytest.mark.asyncio
async def test_listen_idle_timeout_warns_and_returns(caplog):
    """超时：接收空闲超时记 warning 判定半开，监听正常返回。"""
    a = _HarnessAdapter()
    a.RECV_IDLE_TIMEOUT = 0.01

    class _HangWS:
        closed = False

        async def receive(self):
            await asyncio.sleep(3600)

    a._runtime_state["main"] = {"ws": _HangWS(), "bot_id": "b1"}
    with caplog.at_level(logging.DEBUG):
        await asyncio.wait_for(a._listen("main"), timeout=2)

    assert any(r.levelno == logging.WARNING and "半开" in r.message for r in caplog.records)
    assert not any(r.levelno >= logging.ERROR for r in caplog.records)


@pytest.mark.asyncio
async def test_bad_json_frame_logs_error_without_crash(caplog):
    """坏响应：非 JSON 帧记 error 后返回；缺 op 字段的 JSON 走未知 op 分支。"""
    a = _HarnessAdapter()
    a._runtime_state["main"] = {"ws": None, "bot_id": "b1"}
    with caplog.at_level(logging.DEBUG):
        await a._handle_gateway_message("main", "not-json{{{")
        await a._handle_gateway_message("main", "{}")

    assert any(r.levelno == logging.ERROR and "JSON" in r.message for r in caplog.records)
    assert any("op" in r.message for r in caplog.records)


def test_converter_bad_timestamp_falls_back_to_now(caplog):
    """坏响应：无法解析的时间戳回落当前时间并 debug 留痕。"""
    conv = DiscordConverter()
    before = int(time.time())
    with caplog.at_level(logging.DEBUG):
        ts = conv._extract_time({"timestamp": "not-a-timestamp"})
    assert before <= ts <= int(time.time())
    assert any("时间戳解析失败" in r.message for r in caplog.records)


@pytest.mark.asyncio
async def test_close_state_ws_failure_logs_debug(caplog):
    """清理路径：关闭失败 debug 留痕，状态引用置空。"""

    class _BrokenWS:
        closed = False

        async def close(self):
            raise OSError("stub close broken")

    state = {"ws": _BrokenWS()}
    with caplog.at_level(logging.DEBUG):
        await DiscordAdapter._close_state_ws(state)

    assert state["ws"] is None
    assert any("关闭账户 WebSocket 失败" in r.message for r in caplog.records)