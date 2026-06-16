[English](platform-features.en.md) | [简体中文](platform-features.md) | [繁體中文](platform-features.zh-TW.md) | [日本語](platform-features.ja.md) | [Русский](platform-features.ru.md)

# Discord Platform Features

DiscordAdapter is built on the Discord Gateway (WebSocket) and REST API v10 protocols, integrating core Discord Bot functionality and providing unified event handling and message operation interfaces.

---

## Document Info

- Module version: 4.4.3
- Maintainer: ErisPulse
- Discord API version: v10
- Last updated: 2026-11-10

## Overview

- Platform: Discord is a community communication platform supporting servers, channels, DMs and other session forms, with a complete Bot development API
- Adapter name: DiscordAdapter
- Multi-account: multiple Discord bots can be configured simultaneously
- Connection: Gateway WebSocket (receive events) + REST API (send messages / call endpoints)
- Authentication: Bot Token (HTTP header `Authorization: Bot {token}`, Gateway IDENTIFY payload carries the token)
- Chain modifiers: supports `.Reply()`, `.At()`, `.AtAll()` and other chained modifier methods
- OneBot12 compatibility: supports sending OneBot12-format messages

## Configuration

DiscordAdapter supports multi-account configuration; each account maps to an independent Discord Bot.

```toml
# config.toml

# Account 1
[DiscordAdapter.accounts.default]
token = "YOUR_BOT_TOKEN"       # Discord Bot Token (required)
intents = 33281                 # Gateway Intents (optional, default 33281)
enabled = true                  # Whether to enable (optional, default true)

# Account 2
[DiscordAdapter.accounts.bot2]
token = "ANOTHER_BOT_TOKEN"
intents = 33281
enabled = true
```

**Configuration fields (per account):**

- `token`: Discord Bot Token (required), obtained from the [Discord Developer Portal](https://discord.com/developers/applications)
- `intents`: Gateway Intents bitmask (optional, default `33281`), determines the event types the bot subscribes to
- `bot_id`: the bot's user ID (optional, auto-obtained from the READY event at runtime, no manual entry needed)
- `enabled`: whether to enable this account (optional, default `true`)

### Gateway Intents

Intents use a bitmask, computed by bitwise-OR (`|`) of the individual Intent values:

| Intent | Bit | Value | Description | Privileged |
|-------|------|------|------|------|
| GUILDS | `1 << 0` | 1 | Guild create/delete/update, channel and role changes | No |
| GUILD_MEMBERS | `1 << 1` | 2 | Member join/leave/update | Yes |
| GUILD_MESSAGES | `1 << 9` | 512 | Guild message send/receive | No |
| MESSAGE_CONTENT | `1 << 15` | 32768 | Message content (content is empty without this Intent) | Yes |

Default `33281` = `GUILDS(1) | GUILD_MESSAGES(512) | MESSAGE_CONTENT(32768)`.

> **Note**: Privileged Intents must be enabled in Discord Developer Portal → Bot → Privileged Gateway Intents. If the bot is in more than 100 servers, Discord verification is also required.

**API environment:**
- Discord REST API base address: `https://discord.com/api/v10`
- Gateway WebSocket address: fetched dynamically via `GET /gateway/bot`, usually `wss://gateway.discord.gg/?v=10&encoding=json`

## Standardization alignment (4.4.3)

### Event changes

1. **Event id uniqueness**: derived events such as MESSAGE_UPDATE / MESSAGE_DELETE, REACTION_ADD / REMOVE (including REMOVE_ALL / REMOVE_EMOJI) use `id` = `"EVENT_NAME:original_id"` (e.g. `MESSAGE_UPDATE:123456`), no longer colliding with CREATE event ids and being deduplicated by the framework
2. **Event `self.account_id` injection**: all events carry the account name that produced them; in multi-account mode `event.reply()` automatically sends via that account
3. **INTERACTION_CREATE event correction**: previously mislabeled `type="request"` (detail_type `interaction`), now `type="notice"`, `detail_type="discord_interaction"`; interaction data is kept in the `discord_interaction` field

### Api signature alignment

| Action | Signature | Description |
|------|------|------|
| get_channel_info | `(guild_id, channel_id)` | New signature with guild_id first; a single positional argument is compatible with the old signature (treated as channel_id) |
| get_channel_list | `(guild_id, joined_only=False)` | Added joined_only keyword argument |
| get_guild_info / get_guild_list | - | data uses `guild_id` / `guild_name` (legacy `group_id` / `group_name` fields retained to avoid breaking existing callers) |

### Error code specification

Error codes are standardized per the SDK (the former `34000` is no longer used):

| retcode | Description |
|---------|------|
| 0 | Success |
| 33001 | Network error (connection failure, timeout, etc.) |
| 34100 | Platform rejection (original response kept in the `discord_raw` field) |
| 10002 | Unsupported action (`get_guild_member_list` / `set_guild_name` / `get_channel_member_info` / `get_channel_member_list` / `leave_channel` return explicitly, Discord REST has no corresponding semantics; likewise `upload_file` / `get_file` / fragmented transfer actions) |
| 10003 | Parameter error (e.g. no corresponding context in the message registry, so recall is impossible) |

### Standard file actions

`upload_file` / `get_file` / `upload_file_fragmented` / `get_file_fragmented` (including prepare/transfer/finish stage methods) return `retcode=10002` when called via `call_api`: Discord REST has no standalone file-resource registration or fragmented transfer endpoints; file sending is handled by message-segment attachments (multipart); the framework falls back to the `sdk.file` local backend on 10002.

## v5 paradigm updates (4.2.0)

This adapter has completed v5 paradigm alignment (incremental upgrade, API compatible):

- **BaseConverter inheritance**: common converter fields are built by the framework's `build_base_event`
- **Api DSL**: standard Api action mapping (see below)
- **Standard keyboard segment**: converted to Discord components (action row + buttons); the .Keyboard(rows) modifier accepts the generic structure
- **Interaction callback standard fields**: INTERACTION_CREATE events include interaction_id / button_data
- **spawn_background task ownership**: the connection task now uses runtime.spawn_background
- **Soft framework dependency**: runtime detects ErisPulse>=2.7.1 and prompts; version logged at startup

### Standard Api actions

```python
from ErisPulse import sdk
discord = sdk.adapter.get("discord")

result = await discord.Api.get_self_info()                # GET /users/@me
result = await discord.Api.get_user_info(user_id)         # GET /users/{id}
result = await discord.Api.get_guild_info(guild_id)       # GET /guilds/{id} (data uses guild_id / guild_name)
result = await discord.Api.get_guild_list()               # GET /users/@me/guilds
result = await discord.Api.get_channel_info(guild_id, channel_id)  # GET /channels/{id} (new signature, guild_id first)
result = await discord.Api.get_channel_list(guild_id)     # GET /guilds/{id}/channels
result = await discord.Api.get_guild_member_info(gid, uid)
await discord.Api.delete_message(message_id)              # registry auto-completes channel_id
await discord.Api.leave_guild(guild_id)
result = await discord.Api.Using("main").get_self_info()
```

### Buttons (keyboard / components)

```python
rows = [[{"label": "Click", "type": "callback", "data": "btn:1"},
         {"label": "Website",  "type": "link",     "data": "https://example.com"}]]
await discord.Send.To("channel", channel_id).Keyboard(rows).Text("Please choose")
# Auto-converted to components: callback → custom_id / link → url
```

---
## Supported message sending types

All sending methods use chained syntax, for example:
```python
from ErisPulse.Core import adapter
discord = adapter.get("discord")

await discord.Send.To("group", channel_id).Text("Hello World!")
```

Supported sending types include:
- `.Text(text: str)`: send a plain-text message.
- `.Embed(embed: dict | list)`: send Embed messages, single or multiple.
- `.MergeForward(nodes, title="Merged chat history")`: send a merge-forward message (Embed: title + one field per message, ≤25 fields, value ≤1024).
- `.Image(file: bytes | str, filename: str = "image.png")`: send an image, binary data or URL.
- `.File(file: bytes | str, filename: str = None)`: send a file, binary data or URL.
- `.Reply(content: str, message_id: str)`: reply to a given message (convenience terminal method).
- `.Raw_ob12(message: List[Dict], **kwargs)`: send an OneBot12-format message.
- `.Raw_json(json_str: str)`: send arbitrary Discord API request JSON.

### Chain modifier methods (composable)

Chain modifier methods return `self`, support chaining, and must be called before the final sending method:

- `.Reply(message_id: str)`: reply to (quote) a given message, setting `message_reference`.
- `.At(user_id: str)`: @ a given user, converted to `<@user_id>`, can be called multiple times.
- `.AtAll()`: @ everyone, converted to `@everyone`.

### Chained call examples

```python
# Basic send
await discord.Send.To("group", channel_id).Text("Hello")

# Reply to a message
await discord.Send.To("group", channel_id).Reply(msg_id).Text("Reply message")

# Convenience reply (one step)
await discord.Send.To("group", channel_id).Reply("Reply content", msg_id)

# @user
await discord.Send.To("group", channel_id).At("user_id").Text("Hello")

# @multiple users
await discord.Send.To("group", channel_id).At("user1").At("user2").Text("Multi-user @")

# @everyone
await discord.Send.To("group", channel_id).AtAll().Text("Announcement")

# Combined usage
await discord.Send.To("group", channel_id).Reply(msg_id).At("user_id").Text("Composite message")

# Embed message
embed = {
    "title": "Notice",
    "description": "This is an embed message",
    "color": 5814783,
    "fields": [{"name": "Field", "value": "Value", "inline": True}],
}
await discord.Send.To("group", channel_id).Embed(embed)

# Send an image
await discord.Send.To("group", channel_id).Image("https://example.com/image.png")
```

### DM sending

When sending a DM, the adapter automatically creates a DM channel:

```python
# Send a DM
await discord.Send.To("user", user_id).Text("DM content")
await discord.Send.To("user", user_id).Embed(embed)
```

### Message operations

```python
# Recall a message
await discord.Send.To("group", channel_id).Recall(msg_id)

# OneBot12 format
ob12_msg = [
    {"type": "text", "data": {"text": "Hello "}},
    {"type": "mention", "data": {"user_id": "user_id"}},
]
await discord.Send.To("group", channel_id).Raw_ob12(ob12_msg)
```

## Sending method return values

All sending methods return a Task object that can be awaited directly for the send result. Results follow the ErisPulse adapter standardized return specification:

```python
{
    "status": "ok",           // execution status: "ok" or "failed"
    "retcode": 0,             // return code (0 means success)
    "data": {...},            // Discord API raw response
    "message_id": "xxx",      // message ID (when sending a message)
    "message": "",            // error message
    "discord_raw": {...}      // raw response data
}
```

### Error code description

| retcode | Description |
|---------|------|
| 0 | Success |
| 33001 | Network error (connection failure, timeout, etc.) |
| 34100 | Platform rejection (insufficient permissions, parameter errors, etc.; original response kept in `discord_raw`) |
| 10002 | Unsupported action (see the error code specification in Standardization alignment (4.4.3)) |
| 10003 | Parameter error (e.g. no corresponding message context when recalling) |

## Platform-specific event types

Check `platform == "discord"` before using these platform features.

### Key differences

1. **Guild/channel system**: Discord uses a two-level structure of Guild and Channel; channels are the basic send target for messages
2. **Gateway events**: all events are received via the WebSocket Gateway, using the Opcode + Dispatch mechanism
3. **Intents subscription**: event types are subscribed via a bitmask; `MESSAGE_CONTENT` requires Privileged permission
4. **Segment types**: supports text, image, file, video, audio, Embed, Sticker and other segments
5. **Mention format**: Discord uses the `<@user_id>` format for user mentions

### Extension fields

All specific fields are marked with the `discord_` prefix:
- `discord_raw`: raw Discord event data
- `discord_raw_type`: original event type name (e.g. `MESSAGE_CREATE`)
- `discord_guild_id`: guild ID
- `discord_channel_id`: channel ID
- `discord_interaction`: interaction event data (INTERACTION_CREATE)

### detail_type mapping

| Discord scenario | detail_type | Description |
|---|---|---|
| Channel message | `channel` | ErisPulse extension type |
| DM | `private` | OneBot12 standard type |

### Event type mapping

| Discord event | OneBot12 type | detail_type | Description |
|---|---|---|---|
| MESSAGE_CREATE | message | channel/private | Message created |
| MESSAGE_UPDATE | message | channel/private | Message edited (id is `MESSAGE_UPDATE:original_id`) |
| MESSAGE_DELETE | notice | group_message_delete / private_message_delete | Message deleted (id is `MESSAGE_DELETE:original_id`) |
| MESSAGE_REACTION_ADD | notice | group_message_reaction_add | Reaction added (id is `MESSAGE_REACTION_ADD:original_id`) |
| MESSAGE_REACTION_REMOVE | notice | group_message_reaction_remove | Reaction removed (id is `MESSAGE_REACTION_REMOVE:original_id`) |
| GUILD_MEMBER_ADD | notice | group_member_increase | Member joined |
| GUILD_MEMBER_REMOVE | notice | group_member_decrease | Member left |
| GUILD_MEMBER_UPDATE | notice | group_member_update | Member info updated |
| GUILD_ROLE_CREATE | notice | group_role_create | Role created |
| GUILD_ROLE_DELETE | notice | group_role_delete | Role deleted |
| CHANNEL_CREATE | notice | channel_create | Channel created |
| CHANNEL_DELETE | notice | channel_delete | Channel deleted |
| INTERACTION_CREATE | notice | discord_interaction | Interaction (buttons, commands, etc.) |

> Since 4.4.3, non-creation events such as MESSAGE_UPDATE / MESSAGE_DELETE, REACTION_ADD / REMOVE
> use `id` = `"EVENT_NAME:original_id"` to avoid colliding with MESSAGE_CREATE event ids and being deduplicated by the framework.

### Special field examples

```python
# Channel text message
{
  "type": "message",
  "detail_type": "channel",
  "user_id": "sender_id",
  "user_nickname": "username",
  "group_id": "channel_id",
  "message_id": "message_id",
  "self": {
    "platform": "discord",
    "user_id": "BotID",
    "account_id": "default"
  },
  "discord_raw": {...},
  "discord_raw_type": "MESSAGE_CREATE",
  "discord_guild_id": "guild_id",
  "discord_channel_id": "channel_id",
  "message": [
    {"type": "text", "data": {"text": "Hello"}}
  ],
  "alt_message": "Hello"
}

# DM message
{
  "type": "message",
  "detail_type": "private",
  "user_id": "sender_id",
  "user_nickname": "username",
  "message_id": "message_id",
  "discord_raw": {...},
  "discord_raw_type": "MESSAGE_CREATE",
  "discord_channel_id": "dm_channel_id",
  "message": [
    {"type": "text", "data": {"text": "DM content"}}
  ],
  "alt_message": "DM content"
}

# Message with Embed
{
  "type": "message",
  "detail_type": "channel",
  "message": [
    {"type": "discord_embed", "data": {"embed": {...}}}
  ],
  "alt_message": "[Embed message]"
}

# Message with attachment
{
  "type": "message",
  "detail_type": "channel",
  "message": [
    {"type": "text", "data": {"text": "Look at this image"}},
    {"type": "image", "data": {"file": "image_url", "url": "image_url", "file_name": "image.png"}}
  ],
  "alt_message": "Look at this image[image]"
}
```

### Message segment types

Discord message content is auto-converted to the corresponding segments based on the `content`, `attachments` and `embeds` fields:

| Source | Converted type | Description |
|---|---|---|
| content text | `text` | Plain-text content |
| content `<@id>` | `mention` | User mention |
| content `<@&id>` | `discord_role_mention` | Role mention |
| content `<#id>` | `discord_channel_mention` | Channel mention |
| attachments (image/*) | `image` | Image attachment |
| attachments (video/*) | `video` | Video attachment |
| attachments (audio/*) | `audio` | Audio attachment |
| attachments (other) | `file` | File attachment |
| embeds | `discord_embed` | Embed message |
| sticker_items | `discord_sticker` | Sticker |

### discord_embed segment

```json
{
  "type": "discord_embed",
  "data": {
    "embed": {
      "title": "Title",
      "description": "Description",
      "color": 12345,
      "fields": [...],
      "image": {"url": "..."},
      "thumbnail": {"url": "..."},
      "footer": {"text": "..."}
    }
  }
}
```

## Gateway connection

### Connection flow

1. Call `GET /gateway/bot` to obtain the WebSocket gateway URL
2. Connect to `wss://gateway.discord.gg/?v=10&encoding=json`
3. Receive opcode 10 HELLO: contains `heartbeat_interval`
4. Send opcode 2 IDENTIFY: carries token, intents, properties
5. Start the heartbeat loop: send opcode 1 Heartbeat periodically per `heartbeat_interval`
6. Receive opcode 0 Dispatch: event dispatch (`t`=event name, `s`=sequence, `d`=data)
7. Receive opcode 11 Heartbeat ACK: heartbeat acknowledgment

### Opcode description

| Opcode | Name | Direction | Description |
|--------|------|------|------|
| 0 | Dispatch | Receive | Event dispatch (with `t`, `s`, `d` fields) |
| 1 | Heartbeat | Send/Receive | Heartbeat (carries the last seq) |
| 2 | Identify | Send | Authentication |
| 6 | Resume | Send | Resume session |
| 7 | Reconnect | Receive | Server requests reconnect |
| 9 | Invalid Session | Receive | Invalid session |
| 10 | Hello | Receive | Connection handshake (with heartbeat_interval) |
| 11 | Heartbeat ACK | Receive | Heartbeat acknowledgment |

### Reconnection and RESUME

- After the connection drops, the adapter retries automatically
- If a `session_id` exists, RESUME (opcode 6) is tried first to restore the session
- RESUME carries `token`, `session_id` and the last `seq`; missed events are replayed after recovery
- On opcode 7 (Reconnect), keep the session state and reconnect
- On opcode 9 (Invalid Session) with `d=false`, clear the session and re-IDENTIFY

### Heartbeat mechanism

- After HELLO, wait `heartbeat_interval * random()` ms before the first heartbeat
- Thereafter send a heartbeat every `heartbeat_interval` ms
- The heartbeat carries the last `seq` value (opcode 1, `d: seq`)
- If no ACK (opcode 11) arrives within `heartbeat_interval` after sending a heartbeat, the connection is considered abnormal and reconnects

## Usage examples

### Handling channel messages

```python
from ErisPulse.Core.Event import message
from ErisPulse import sdk

discord = sdk.adapter.get("discord")

@message.on_message()
async def handle_group_msg(event):
    if event.get("platform") != "discord":
        return

    text = event.get_text()
    channel_id = event.get("group_id")

    if text == "hello":
        await discord.Send.To("group", channel_id).Text("Hello!")
```

### Handling DMs

```python
@message.on_message()
async def handle_private_msg(event):
    if event.get("platform") != "discord":
        return
    if not event.is_dm():
        return

    text = event.get_text()
    user_id = event.get("user_id")

    await discord.Send.To("user", user_id).Text(f"You said: {text}")
```

### Sending Embed messages

```python
embed = {
    "title": "Server announcement",
    "description": "Welcome to the ErisPulse Discord adapter",
    "color": 3447003,
    "fields": [
        {"name": "Version", "value": "4.4.3", "inline": True},
        {"name": "Framework", "value": "ErisPulse", "inline": True},
    ],
    "footer": {"text": "Powered by ErisPulse"},
    "timestamp": "2025-01-01T00:00:00.000Z",
}
await discord.Send.To("group", channel_id).Embed(embed)
```

### Using Discord-specific methods

```python
@message.on_message()
async def handle(event):
    if event.get("platform") != "discord":
        return

    channel_id = event.get_channel_id()
    guild_id = event.get_guild_id()
    is_dm = event.is_dm()
    embeds = event.get_embeds()
    attachments = event.get_attachments()

    if embeds:
        await discord.Send.To("group", channel_id).Text(
            f"Received {len(embeds)} Embed(s)"
        )
```

### Handling interaction events

Since 4.4.3 INTERACTION_CREATE is dispatched as `notice` / `discord_interaction`:

```python
from ErisPulse.Core.Event import notice

@notice.on_notice()
async def handle_interaction(event):
    if event.get("platform") != "discord":
        return
    if event.get("detail_type") != "discord_interaction":
        return

    interaction = event.get_interaction_data()  # equivalent to event["discord_interaction"]
    if interaction.get("type") == 3:  # MESSAGE_COMPONENT
        await event.reply("Button clicked!")
```
