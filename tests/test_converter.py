from DiscordAdapter.Converter import DiscordConverter

_INTERACTION_RAW = {
    "id": "it_1",
    "application_id": "app_1",
    "channel_id": "ch_1",
    "guild_id": "g_1",
    "user": {"id": "u1", "username": "tester", "global_name": "Tester"},
    "data": {"custom_id": "btn_ok", "component_type": 2},
}


def test_interaction_create_maps_to_notice():
    event = DiscordConverter().convert(dict(_INTERACTION_RAW), "INTERACTION_CREATE")
    assert event is not None
    assert event["type"] == "notice"
    assert event["detail_type"] == "discord_interaction"


def test_interaction_fields_preserved():
    event = DiscordConverter().convert(dict(_INTERACTION_RAW), "INTERACTION_CREATE")
    assert event["user_id"] == "u1"
    assert event["user_nickname"] == "Tester"
    assert event["interaction_id"] == "it_1"
    assert event["button_data"] == "btn_ok"
    assert event["discord_guild_id"] == "g_1"
    assert event["discord_interaction"] == _INTERACTION_RAW
    # 斜杠命令交互非审批请求，不携带 request_id
    assert "request_id" not in event


def test_message_create_unchanged():
    raw = {
        "id": "m1",
        "channel_id": "ch_1",
        "author": {"id": "u9", "username": "a"},
        "content": "hi",
        "timestamp": "2024-01-01T00:00:00+00:00",
    }
    event = DiscordConverter().convert(raw, "MESSAGE_CREATE")
    assert event["type"] == "message"
    assert event["detail_type"] == "private"
    assert event["message_id"] == "m1"


def test_no_event_mapped_to_request_type():
    converter = DiscordConverter()
    samples = {
        "MESSAGE_CREATE": {"id": "m1", "channel_id": "c"},
        "MESSAGE_DELETE": {"id": "m1", "channel_id": "c"},
        "GUILD_MEMBER_ADD": {"user": {"id": "u1"}},
        "TYPING_START": {"user_id": "u1", "channel_id": "c"},
        "INTERACTION_CREATE": dict(_INTERACTION_RAW),
        "READY": {"user": {"id": "b1"}},
        "SOME_UNKNOWN_EVENT": {},
    }
    for name, raw in samples.items():
        event = converter.convert(raw, name)
        assert event is not None, name
        assert event["type"] != "request", name


def test_update_delete_reaction_event_ids_differ_from_create():
    """同一消息的 update/delete/reaction 事件 id 必须不同于 create，否则框架去重会吞事件"""
    converter = DiscordConverter()

    create = converter.convert({"id": "m1", "channel_id": "c", "content": "hi"}, "MESSAGE_CREATE")
    update = converter.convert({"id": "m1", "channel_id": "c", "content": "hey"}, "MESSAGE_UPDATE")
    delete = converter.convert({"id": "m1", "channel_id": "c"}, "MESSAGE_DELETE")
    react = converter.convert({"message_id": "m1", "channel_id": "c", "user_id": "u1"}, "MESSAGE_REACTION_ADD")

    assert create["id"] == "m1"
    assert update["id"] != create["id"]
    assert delete["id"] != create["id"]
    assert delete["id"] != update["id"]
    assert react["id"] != create["id"]
    assert react["id"] != update["id"]
    assert react["id"] != delete["id"]
