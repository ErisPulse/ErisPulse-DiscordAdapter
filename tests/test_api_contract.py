"""Discord 用户信息的 OneBot12 字段与账户绑定契约。"""

import asyncio
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import AsyncMock, call

import pytest

from DiscordAdapter.Core import DiscordAdapter


def test_get_user_info_returns_standard_fields():
    call_api = AsyncMock(return_value={
        "status": "ok",
        "retcode": 0,
        "data": {
            "id": 123,
            "username": "alice",
            "global_name": "Alice Display",
            "bot": True,
        },
        "message": "",
    })
    api = DiscordAdapter.Api(SimpleNamespace(call_api=call_api))

    result = asyncio.run(api.get_user_info("123"))

    assert result == {
        "status": "ok",
        "retcode": 0,
        "data": {
            "user_id": "123",
            "user_name": "alice",
            "user_displayname": "Alice Display",
            "user_remark": "",
            "bot": True,
        },
        "message": "",
    }
    call_api.assert_awaited_once_with("/users/123", _account_id=None)


@pytest.mark.parametrize("user, expected_name", [
    ({}, ""),
    (None, ""),
    ({"username": "alice"}, "alice"),
    ({"username": "alice", "global_name": None}, "alice"),
])
def test_get_user_info_defaults_missing_fields(user, expected_name):
    call_api = AsyncMock(return_value={"status": "ok", "data": user})
    api = DiscordAdapter.Api(SimpleNamespace(call_api=call_api))

    result = asyncio.run(api.get_user_info("456"))

    assert result["data"] == {
        "user_id": "456",
        "user_name": expected_name,
        "user_displayname": expected_name,
        "user_remark": "",
        "bot": False,
    }


def test_get_user_info_preserves_error_response():
    response = {
        "status": "failed",
        "retcode": 10003,
        "data": {"code": 10013, "message": "Unknown User"},
        "message": "Unknown User",
    }
    original = deepcopy(response)
    call_api = AsyncMock(return_value=response)
    api = DiscordAdapter.Api(SimpleNamespace(call_api=call_api))

    result = asyncio.run(api.Using("secondary-bot").get_user_info("missing"))

    assert result is response
    assert result == original
    call_api.assert_awaited_once_with("/users/missing", _account_id="secondary-bot")


@pytest.mark.parametrize("account_id", ["secondary-bot", 789])
def test_get_user_info_passes_using_account_without_changing_default(account_id):
    call_api = AsyncMock(return_value={"status": "ok", "data": {}})
    api = DiscordAdapter.Api(SimpleNamespace(call_api=call_api))

    asyncio.run(api.Using(account_id).get_user_info("123"))
    asyncio.run(api.get_user_info("123"))

    assert call_api.await_args_list == [
        call("/users/123", _account_id=str(account_id)),
        call("/users/123", _account_id=None),
    ]
