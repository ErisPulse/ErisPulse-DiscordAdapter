[English](README.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | [日本語](README.ja.md) | [Русский](README.ru.md)

<div align="center">

<img src="https://raw.githubusercontent.com/ErisPulse/ErisPulse/main/.github/assets/ErisPulseLogo.png" width="180" alt="ErisPulse-DiscordAdapter" />

# ErisPulse-DiscordAdapter

**ErisPulse adapter for Discord — Gateway WebSocket + REST API v10**

<p>
  <a href="https://github.com/ErisPulse/ErisPulse/blob/main/LICENSE"><img src="https://img.shields.io/badge/License-MIT-blue?style=for-the-badge" alt="License"></a>
  <img src="https://raw.githubusercontent.com/ErisPulse/.github/main/assets/badges/adapter.svg" alt="ErisPulse">
</p>

</div>

---

A Discord Bot adapter for the [ErisPulse](https://github.com/ErisPulse/ErisPulse/) framework, implementing multi-account support, diverse message types, and platform-specific event handling via Discord Gateway (WebSocket) and REST API v10.

## Features

- **Multi-Account**: Run multiple Discord Bots simultaneously
- **Gateway WebSocket**: Full HELLO / IDENTIFY / Heartbeat / RESUME flow
- **Auto-Reconnect**: RESUME session recovery, no message loss
- **REST API v10**: Complete Discord HTTP API access
- **Embed Support**: Send and receive rich embed messages
- **File Upload**: multipart/form-data attachment uploads
- **DM**: Auto-create DM channels for private messaging
- **Thread Support**: Track and interact with Discord threads

## Installation

```bash
epsdk install Discord
```

## Configuration

Add to `config/config.toml`:

```toml
[DiscordAdapter.accounts.default]
token = "YOUR_BOT_TOKEN"
intents = 33281
enabled = true

# Multi-account example
[DiscordAdapter.accounts.bot2]
token = "ANOTHER_BOT_TOKEN"
intents = 33281
enabled = true
```

### Configuration Fields

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `token` | string | Yes | Discord Bot Token |
| `intents` | int | No | Gateway Intents bitmask (default 33281) |
| `enabled` | bool | No | Enable this account (default true) |

> `bot_id` is discovered automatically at runtime from the Gateway READY event — no need to configure it.

### Intents

Intents is a bitmask, default `33281` = `GUILDS | GUILD_MESSAGES | MESSAGE_CONTENT`:

| Intent | Value | Description |
|--------|-------|-------------|
| GUILDS | `1 << 0` (1) | Guild-related events |
| GUILD_MEMBERS | `1 << 1` (2) | Member events (requires Privileged) |
| GUILD_MESSAGES | `1 << 9` (512) | Guild message events |
| MESSAGE_CONTENT | `1 << 15` (32768) | Message content (requires Privileged) |

> **Note**: `MESSAGE_CONTENT` and `GUILD_MEMBERS` are Privileged Intents. Enable them in the [Discord Developer Portal](https://discord.com/developers/applications) → Bot → Privileged Gateway Intents.

### Inviting the Bot

The bot must be invited to a server before it can send/receive messages. Construct an OAuth2 URL:

```
https://discord.com/api/oauth2/authorize?client_id=YOUR_BOT_ID&permissions=8&scope=bot
```

- `client_id` = your Bot's Application ID (the `bot_id` shown in logs after READY)
- `permissions=8` = Administrator (adjust as needed via [Discord Permission Calculator](https://discordapi.com/permissions.html))
- Add `applications.commands` to `scope` if using slash commands

## Quick Start

```python
from ErisPulse import sdk
from ErisPulse.Core.Event import message

discord = sdk.adapter.get("discord")

@message.on_message()
async def handle_message(event):
    if event.get_platform() != "discord":
        return

    text = event.get_text()
    channel_id = event.get_channel_id()  # Discord channel ID

    if text == "hello":
        # Reply to the channel where the message was received
        await event.reply("Hello from Discord!")

async def main():
    await sdk.run(keep_running=True)
```

## Sending Messages

### Text

```python
# Guild channel message
await discord.Send.To("channel", channel_id).Text("Hello World!")

# Private message (auto-creates DM channel)
await discord.Send.To("user", user_id).Text("DM content")
```

### Embed

```python
embed = {
    "title": "Title",
    "description": "Description",
    "color": 5814783,
    "fields": [
        {"name": "Field", "value": "Value", "inline": False}
    ],
    "footer": {"text": "Footer text"},
}
await discord.Send.To("channel", channel_id).Embed(embed)
```

### Media

```python
# Image (URL)
await discord.Send.To("channel", channel_id).Image("https://example.com/image.png")

# Image (binary)
with open("image.png", "rb") as f:
    image_data = f.read()
await discord.Send.To("channel", channel_id).Image(image_data, filename="photo.png")

# File
await discord.Send.To("channel", channel_id).File("https://example.com/doc.pdf")
await discord.Send.To("channel", channel_id).File(file_bytes, filename="report.pdf")
```

### Reply

```python
# Chain modifier
await discord.Send.To("channel", channel_id).Reply(msg_id).Text("Reply content")

# One-shot
await discord.Send.To("channel", channel_id).Reply("Reply content", msg_id)
```

### Mentions

```python
# @single user
await discord.Send.To("channel", channel_id).At("user_id").Text("Hello")

# @multiple users
await discord.Send.To("channel", channel_id).At("user1").At("user2").Text("Hi everyone")

# @everyone
await discord.Send.To("channel", channel_id).AtAll().Text("Announcement")
```

### Message Operations

```python
# Delete (recall) a message
await discord.Send.To("channel", channel_id).Recall(msg_id)
```

### OneBot12 Format

```python
ob12_msg = [{"type": "text", "data": {"text": "Hello"}}]
await discord.Send.To("channel", channel_id).Raw_ob12(ob12_msg)
```

### Multi-Account

```python
# By bot_id (recommended)
await discord.Send.Using(event.get("self", {}).get("user_id")).To("channel", channel_id).Text("Hello")

# By account name
await discord.Send.Using("bot2").To("channel", channel_id).Text("Hello")
```

## Discord-Specific Event Methods

The event object provides Discord-specific methods (requires `platform == "discord"`):

```python
@message.on_message()
async def handle(event):
    if event.get_platform() != "discord":
        return

    channel_id = event.get_channel_id()    # Discord channel ID
    guild_id = event.get_guild_id()        # Guild ID (empty for DMs)
    username = event.get_username()         # Sender username
    global_name = event.get_global_name()   # Display name
    is_dm = event.is_dm()                   # Is a DM?
    embeds = event.get_embeds()             # Embed list
    attachments = event.get_attachments()   # Attachment list
```

## Event Types

### Message Events

| Discord Event | OB12 detail_type | Description |
|---------------|-------------------|-------------|
| MESSAGE_CREATE | `channel` / `private` | Guild channel / DM message |
| MESSAGE_UPDATE | `channel` / `private` | Message edited |
| MESSAGE_DELETE | `group_message_delete` | Message deleted |

### Notice Events

| detail_type | Description |
|-------------|-------------|
| `group_member_increase` | Member joined guild |
| `group_member_decrease` | Member left guild |
| `group_member_update` | Member info updated |
| `group_role_create` / `group_role_delete` / `group_role_update` | Role changes |
| `channel_create` / `channel_delete` / `channel_update` | Channel changes |
| `group_message_reaction_add` / `group_message_reaction_remove` | Reaction changes |
| `typing` | User typing |

### Request Events

| detail_type | Description |
|-------------|-------------|
| `interaction` | Slash command / button interaction |

### Message Segment Types

| Type | Description |
|------|-------------|
| `text` | Plain text |
| `mention` / `mention_all` | @user / @everyone |
| `reply` | Reply reference |
| `image` / `file` / `video` / `audio` | Media (URL or bytes) |
| `discord_embed` | Discord Embed (extension) |

## Session Types

| Scenario | Receive detail_type | Send type | Target ID |
|----------|---------------------|-----------|-----------|
| Guild channel | `channel` | `channel` | channel_id |
| DM | `private` | `user` | user_id |

## Contributing

Issues and Pull Requests are welcome.

## License

MIT
