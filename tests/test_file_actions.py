"""标准文件动作的 10002 信号与平台失败透传回归测试（离线桩）。"""

import asyncio
from types import SimpleNamespace

import pytest

from DiscordAdapter import Core as discord_core
from DiscordAdapter.Core import DiscordAdapter


class _StubResponse:
    def __init__(self, status, payload):
        self.status = status
        self._payload = payload

    async def json(self):
        return self._payload


def _make_adapter():
    a = DiscordAdapter.__new__(DiscordAdapter)
    a._platform = None
    a._accounts_data = {"main": SimpleNamespace(enabled=True, token="test-token")}
    a.logger = SimpleNamespace(
        debug=lambda *args, **kwargs: None,
        info=lambda *args, **kwargs: None,
        warning=lambda *args, **kwargs: None,
        error=lambda *args, **kwargs: None,
    )
    return a


def _forbid_network(*args, **kwargs):
    raise AssertionError("不支持的标准动作不得发起平台请求")


@pytest.mark.parametrize(
    "endpoint, params",
    [
        ("upload_file", {"type": "data", "name": "a.png", "data": b"x"}),
        ("get_file", {"file_id": "f1"}),
        ("upload_file_fragmented", {"stage": "prepare", "name": "a.bin", "total_size": 1}),
        ("upload_file_fragmented_prepare", {"name": "a.bin", "total_size": 1}),
        ("upload_file_fragmented_transfer", {"file_id": "f1", "offset": 0, "data": b"x"}),
        ("upload_file_fragmented_finish", {"file_id": "f1", "sha256": "0"}),
        ("get_file_fragmented", {"stage": "prepare", "file_id": "f1"}),
        ("get_file_fragmented_prepare", {"file_id": "f1"}),
        ("get_file_fragmented_transfer", {"file_id": "f1", "offset": 0, "size": 1}),
    ],
)
def test_unsupported_file_actions_return_10002(monkeypatch, endpoint, params):
    a = _make_adapter()
    monkeypatch.setattr(discord_core.client, "get", _forbid_network)
    monkeypatch.setattr(discord_core.client, "post", _forbid_network)

    resp = asyncio.run(a.call_api(endpoint, **params))

    assert resp["status"] == "failed"
    assert resp["retcode"] == 10002


def test_platform_failure_passthrough(monkeypatch):
    a = _make_adapter()

    async def fake_post(url, **kwargs):
        return _StubResponse(404, {"message": "Unknown Channel", "code": 10003})

    monkeypatch.setattr(discord_core.client, "post", fake_post)

    resp = asyncio.run(
        a.call_api("/channels/1/messages", method="POST", content="hi")
    )

    assert resp["status"] == "failed"
    assert resp["retcode"] == 34100
    assert resp["message"] == "Unknown Channel"
    assert resp["discord_raw"]["code"] == 10003
