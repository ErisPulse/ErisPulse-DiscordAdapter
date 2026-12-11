"""协议健壮性：429 退避序列、HELLO/recv 显式超时、重连指数退避（离线桩，无真实网络）。"""

import asyncio
from types import SimpleNamespace
from typing import ClassVar

import pytest
from ErisPulse.Core.Bases.websocket import WSMessage

from DiscordAdapter import Core as discord_core
from DiscordAdapter.Core import DiscordAdapter


class _NullLogger:
    def debug(self, *args, **kwargs):
        pass

    def info(self, *args, **kwargs):
        pass

    def warning(self, *args, **kwargs):
        pass

    def error(self, *args, **kwargs):
        pass


class _StubResponse:
    def __init__(self, status, payload, headers=None):
        self.status = status
        self._payload = payload
        self.headers = headers or {}

    async def json(self):
        return self._payload


class _FakeWS:
    """离线 websocket 桩：receive 永久挂起，记录关闭状态。"""

    def __init__(self, created=None):
        self.closed = False
        self.close_calls = 0
        self.sent = []
        if created is not None:
            created.append(self)

    async def receive(self):
        await asyncio.Event().wait()

    async def send_text(self, data):
        self.sent.append(data)

    async def close(self):
        self.close_calls += 1
        self.closed = True


class _HarnessAdapter(DiscordAdapter):
    """绕过框架配置加载的测试适配器。"""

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
        self.logger = _NullLogger()

    async def emit_meta(self, *args, **kwargs):
        return None


def _make_adapter():
    return _HarnessAdapter()


@pytest.fixture
def sleeps(monkeypatch):
    recorded = []

    async def fake_sleep(seconds):
        recorded.append(seconds)

    monkeypatch.setattr(discord_core.asyncio, "sleep", fake_sleep)
    return recorded


def test_call_api_retries_on_429_with_retry_after(monkeypatch, sleeps):
    """429 按响应体 retry_after 退避重试，成功后返回 ok。"""
    a = _make_adapter()
    responses = [
        _StubResponse(429, {"retry_after": 0.5}),
        _StubResponse(429, {"retry_after": 0.25}),
        _StubResponse(200, {"id": "m1"}),
    ]
    calls = []

    async def fake_post(url, **kwargs):
        calls.append(url)
        return responses[len(calls) - 1]

    monkeypatch.setattr(discord_core.client, "post", fake_post)

    resp = asyncio.run(a.call_api("/channels/1/messages", method="POST", content="hi"))

    assert resp["status"] == "ok"
    assert len(calls) == 3
    assert sleeps == [0.5, 0.25]


def test_call_api_429_retry_exhaustion(monkeypatch, sleeps):
    """429 重试达上限后返回失败，不再无限重试。"""
    a = _make_adapter()
    calls = []

    async def fake_post(url, **kwargs):
        calls.append(url)
        return _StubResponse(429, {"retry_after": 0.1})

    monkeypatch.setattr(discord_core.client, "post", fake_post)

    resp = asyncio.run(a.call_api("/channels/1/messages", method="POST", content="hi"))

    assert resp["status"] == "failed"
    assert resp["retcode"] == 34100
    assert len(calls) == a.RATE_LIMIT_MAX_RETRIES + 1
    assert len(sleeps) == a.RATE_LIMIT_MAX_RETRIES


def test_call_api_429_header_fallback_and_cap(monkeypatch, sleeps):
    """响应体无 retry_after 时读 Retry-After 头，等待被封顶。"""
    a = _make_adapter()
    responses = [
        _StubResponse(429, {}, headers={"Retry-After": "120"}),
        _StubResponse(429, {}, headers={"Retry-After": "2"}),
        _StubResponse(200, {"id": "m1"}),
    ]
    calls = []

    async def fake_post(url, **kwargs):
        calls.append(url)
        return responses[len(calls) - 1]

    monkeypatch.setattr(discord_core.client, "post", fake_post)

    resp = asyncio.run(a.call_api("/channels/1/messages", method="POST", content="hi"))

    assert resp["status"] == "ok"
    assert sleeps == [a.RATE_LIMIT_MAX_WAIT, 2.0]


def test_call_api_uses_default_timeout(monkeypatch):
    """REST 请求携带 default_timeout 作为请求超时。"""
    a = _make_adapter()
    captured = {}

    async def fake_get(url, **kwargs):
        captured.update(kwargs)
        return _StubResponse(200, {"id": "u1"})

    monkeypatch.setattr(discord_core.client, "get", fake_get)

    resp = asyncio.run(a.call_api("/users/@me"))

    assert resp["status"] == "ok"
    assert captured.get("timeout") == a.default_timeout


@pytest.mark.asyncio
async def test_wait_hello_timeout_raises(monkeypatch):
    """HELLO 等待显式超时：挂起连接在 HELLO_WAIT_TIMEOUT 后抛 ConnectionError。"""
    a = _make_adapter()
    monkeypatch.setattr(_HarnessAdapter, "HELLO_WAIT_TIMEOUT", 0.01)
    ws = _FakeWS()

    with pytest.raises(ConnectionError):
        await asyncio.wait_for(a._wait_hello("main", ws), timeout=1)


@pytest.mark.asyncio
async def test_wait_hello_returns_interval():
    """HELLO 正常到达时返回心跳间隔秒数。"""
    a = _make_adapter()

    class _HelloWS(_FakeWS):
        async def receive(self):
            return WSMessage(
                WSMessage.TEXT, '{"op": 10, "d": {"heartbeat_interval": 41250}}'
            )

    interval = await a._wait_hello("main", _HelloWS())
    assert interval == pytest.approx(41.25)


@pytest.mark.asyncio
async def test_listen_recv_idle_timeout(monkeypatch):
    """接收空闲超时判定半开：_listen 返回而非永久挂起。"""
    a = _make_adapter()
    monkeypatch.setattr(_HarnessAdapter, "RECV_IDLE_TIMEOUT", 0.01)
    ws = _FakeWS()
    a._runtime_state["main"] = {"ws": ws, "bot_id": "b1"}

    await asyncio.wait_for(a._listen("main"), timeout=1)


def test_reconnect_delay_is_capped_with_jitter(monkeypatch):
    """退避时长随次数单调不减、封顶并叠加有界抖动，达阈值返回冷却时长。"""
    a = _make_adapter()
    monkeypatch.setattr(discord_core.random, "uniform", lambda low, high: high)

    delays = [a._reconnect_delay(attempt) for attempt in range(1, 8)]

    base = a.default_retry_interval
    assert delays[0] == pytest.approx(base * (1 + a.RECONNECT_JITTER_RATIO))
    assert delays[-1] == pytest.approx(
        a.RECONNECT_MAX_DELAY * (1 + a.RECONNECT_JITTER_RATIO)
    )
    assert delays == sorted(delays)
    assert a._reconnect_delay(a.RECONNECT_COOLDOWN_AFTER) == a.RECONNECT_COOLDOWN_DELAY


@pytest.mark.asyncio
async def test_connect_account_backoff_and_close(monkeypatch):
    """HELLO 连续超时按指数退避重连，每段旧连接显式关闭。"""
    a = _make_adapter()
    monkeypatch.setattr(_HarnessAdapter, "HELLO_WAIT_TIMEOUT", 0.01)
    a._runtime_state["main"] = {
        "ws": None,
        "session_id": None,
        "seq": None,
        "heartbeat_task": None,
        "bot_id": "",
        "heartbeat_ack": True,
    }
    created = []
    delays = []

    async def fake_call_api(endpoint, **kwargs):
        return {"status": "ok", "data": {"url": "wss://stub.invalid"}}

    async def fake_ws_connect(url):
        return _FakeWS(created)

    async def fake_sleep(seconds):
        pass

    def fake_delay(attempt):
        delays.append(attempt)
        if len(delays) >= 3:
            a._running = False
        return 0.0

    a.call_api = fake_call_api
    monkeypatch.setattr(discord_core.client, "ws_connect", fake_ws_connect)
    monkeypatch.setattr(discord_core.asyncio, "sleep", fake_sleep)
    a._reconnect_delay = fake_delay

    await asyncio.wait_for(a._connect_account("main"), timeout=2)

    assert delays == [1, 2, 3]
    assert len(created) == 4
    assert all(ws.closed for ws in created)