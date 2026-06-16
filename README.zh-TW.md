[English](README.md) | [簡體中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | [日本語](README.ja.md) | [Русский](README.ru.md)

<div align="center">

<img src="https://raw.githubusercontent.com/ErisPulse/ErisPulse/main/.github/assets/ErisPulseLogo.png" width="180" alt="ErisPulse-DiscordAdapter" />

# ErisPulse-DiscordAdapter

**ErisPulse Discord 適配器 — Gateway WebSocket + REST API v10**

<p>
  <a href="https://github.com/ErisPulse/ErisPulse/blob/main/LICENSE"><img src="https://img.shields.io/badge/License-MIT-blue?style=for-the-badge" alt="License"></a>
  <img src="https://raw.githubusercontent.com/ErisPulse/.github/main/assets/badges/adapter.svg" alt="ErisPulse">
</p>

</div>

---


基於 [ErisPulse](https://github.com/ErisPulse/ErisPulse/) 框架的 Discord Bot 適配器，通過 Discord Gateway (WebSocket) 和 REST API v10 實現多帳戶支持、多種訊息類型收發和平台特有事件處理。

## 特性

- **多帳戶支持**：同時運行多個 Discord Bot
- **Gateway WebSocket**：完整實現 HELLO / IDENTIFY / 心跳 / RESUME 流程
- **自動斷線重連**：支持 RESUME 恢復會話，訊息不丟失
- **REST API v10**：完整的 Discord HTTP API 調用
- **Embed 支持**：發送和接收富文字嵌入訊息
- **文件上傳**：支持 multipart/form-data 上傳附件
- **DM 私信**：自動創建 DM 頻道，支持私信收發
- **Thread 支持**：跟蹤和交互 Discord 話題

## 安裝

```bash
epsdk install Discord
```

## 配置

在 `config/config.toml` 中添加：

```toml
[DiscordAdapter.accounts.default]
token = "YOUR_BOT_TOKEN"
intents = 33281
enabled = true

# 多帳戶示例
[DiscordAdapter.accounts.bot2]
token = "ANOTHER_BOT_TOKEN"
intents = 33281
enabled = true
```

### 配置欄位

| 欄位 | 類型 | 必填 | 說明 |
|------|------|------|------|
| `token` | string | 是 | Discord Bot Token |
| `intents` | int | 否 | Gateway Intents 位掩碼（預設 33281） |
| `enabled` | bool | 否 | 是否啟用（預設 true） |

> `bot_id` 運行時從 Gateway READY 事件自動發現，無需配置。

### Intents 說明

Intents 是位掩碼，預設 `33281` = `GUILDS | GUILD_MESSAGES | MESSAGE_CONTENT`：

| Intent | 值 | 說明 |
|-------|------|------|
| GUILDS | `1 << 0` (1) | 伺服器相關事件 |
| GUILD_MEMBERS | `1 << 1` (2) | 成員相關事件（需 Privileged） |
| GUILD_MESSAGES | `1 << 9` (512) | 伺服器訊息事件 |
| MESSAGE_CONTENT | `1 << 15` (32768) | 訊息內容（需 Privileged） |

> **注意**：`MESSAGE_CONTENT` 和 `GUILD_MEMBERS` 是 Privileged Intents，需在 [Discord Developer Portal](https://discord.com/developers/applications) 的 Bot 設置頁開啟。

### 邀請機器人

機器人必須先被邀請加入伺服器才能收發訊息。構造 OAuth2 邀請連結：

```
https://discord.com/api/oauth2/authorize?client_id=你的BOT_ID&permissions=8&scope=bot
```

- `client_id` = 你的 Bot Application ID（READY 後日誌中顯示的 `bot_id`）
- `permissions=8` = 管理員權限（可通過 [Discord Permission Calculator](https://discordapi.com/permissions.html) 自行計算）
- 如需使用斜槓命令，在 `scope` 中添加 `applications.commands`

## 快速開始

```python
from ErisPulse import sdk
from ErisPulse.Core.Event import message

discord = sdk.adapter.get("discord")

@message.on_message()
async def handle_message(event):
    if event.get_platform() != "discord":
        return

    text = event.get_text()
    channel_id = event.get_channel_id()  # Discord 頻道 ID

    if text == "hello":
        # 回覆到收到訊息的頻道
        await event.reply("Hello from Discord!")

async def main():
    await sdk.run(keep_running=True)
```

## 發送訊息

### 文字訊息

```python
# 伺服器頻道訊息
await discord.Send.To("channel", channel_id).Text("Hello World!")

# 私信（自動創建 DM 頻道）
await discord.Send.To("user", user_id).Text("私信內容")
```

### Embed 嵌入訊息

```python
embed = {
    "title": "標題",
    "description": "描述內容",
    "color": 5814783,
    "fields": [
        {"name": "欄位名", "value": "欄位值", "inline": False}
    ],
    "footer": {"text": "頁腳文字"},
}
await discord.Send.To("channel", channel_id).Embed(embed)
```

### 媒體訊息

```python
# 發送圖片（URL）
await discord.Send.To("channel", channel_id).Image("https://example.com/image.png")

# 發送圖片（二進位資料）
with open("image.png", "rb") as f:
    image_data = f.read()
await discord.Send.To("channel", channel_id).Image(image_data, filename="photo.png")

# 發送文件
await discord.Send.To("channel", channel_id).File("https://example.com/doc.pdf")
await discord.Send.To("channel", channel_id).File(file_bytes, filename="report.pdf")
```

### 回覆訊息

```python
# 鏈式修飾回覆
await discord.Send.To("channel", channel_id).Reply(msg_id).Text("回覆內容")

# 便捷方法（一步發送）
await discord.Send.To("channel", channel_id).Reply("回覆內容", msg_id)
```

### 鏈式 @提及

```python
# @單個用戶
await discord.Send.To("channel", channel_id).At("user_id").Text("你好")

# @多個用戶
await discord.Send.To("channel", channel_id).At("user1").At("user2").Text("大家好")

# @全體
await discord.Send.To("channel", channel_id).AtAll().Text("公告")
```

### 訊息操作

```python
# 撤回訊息
await discord.Send.To("channel", channel_id).Recall(msg_id)
```

### OneBot12 格式訊息

```python
ob12_msg = [{"type": "text", "data": {"text": "Hello"}}]
await discord.Send.To("channel", channel_id).Raw_ob12(ob12_msg)
```

### 多帳戶發送

```python
# 通過 bot_id（推薦）
await discord.Send.Using(event.get("self", {}).get("user_id")).To("channel", channel_id).Text("Hello")

# 通過帳戶名
await discord.Send.Using("bot2").To("channel", channel_id).Text("Hello")
```

## Discord 特有方法

事件對象提供以下 Discord 專屬方法（需 `platform == "discord"`）：

```python
@message.on_message()
async def handle(event):
    if event.get_platform() != "discord":
        return

    channel_id = event.get_channel_id()    # Discord 頻道 ID
    guild_id = event.get_guild_id()        # 伺服器 ID（私信為空）
    username = event.get_username()         # 發送者用戶名
    global_name = event.get_global_name()   # 顯示名
    is_dm = event.is_dm()                   # 是否私信
    embeds = event.get_embeds()             # Embed 列表
    attachments = event.get_attachments()   # 附件列表
```

## 事件類型

### 訊息事件

| Discord 事件 | OB12 detail_type | 說明 |
|---------------|-------------------|------|
| MESSAGE_CREATE | `channel` / `private` | 伺服器頻道 / 私信訊息 |
| MESSAGE_UPDATE | `channel` / `private` | 訊息編輯 |
| MESSAGE_DELETE | `group_message_delete` | 訊息刪除 |

### 通知事件

| detail_type | 說明 |
|-------------|------|
| `group_member_increase` | 成員加入伺服器 |
| `group_member_decrease` | 成員離開伺服器 |
| `group_member_update` | 成員訊息更新 |
| `group_role_create` / `group_role_delete` / `group_role_update` | 身份組變更 |
| `channel_create` / `channel_delete` / `channel_update` | 頻道變更 |
| `group_message_reaction_add` / `group_message_reaction_remove` | 表情回應變更 |
| `typing` | 用戶正在輸入 |

### 請求事件

| detail_type | 說明 |
|-------------|------|
| `interaction` | 斜槓命令 / 按鈕交互 |

### 訊息段類型

| 類型 | 說明 |
|------|------|
| `text` | 純文字 |
| `mention` / `mention_all` | @用戶 / @全體 |
| `reply` | 回覆引用 |
| `image` / `file` / `video` / `audio` | 媒體（URL 或二進位） |
| `discord_embed` | Discord Embed（擴展） |

## 會話類型

| 場景 | 接收 detail_type | 發送類型 | 目標 ID |
|------|------------------|----------|---------|
| 伺服器頻道 | `channel` | `channel` | channel_id |
| 私信 | `private` | `user` | user_id |

## 貢獻

歡迎提交 Issue 和 Pull Request。

## License

MIT
