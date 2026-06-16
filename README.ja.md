[English](README.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | [日本語](README.ja.md) | [Русский](README.ru.md)

<div align="center">

<img src="https://raw.githubusercontent.com/ErisPulse/ErisPulse/main/.github/assets/ErisPulseLogo.png" width="180" alt="ErisPulse-DiscordAdapter" />

# ErisPulse-DiscordAdapter

**ErisPulse Discord アダプター — Gateway WebSocket + REST API v10**

<p>
  <a href="https://github.com/ErisPulse/ErisPulse/blob/main/LICENSE"><img src="https://img.shields.io/badge/License-MIT-blue?style=for-the-badge" alt="License"></a>
  <img src="https://raw.githubusercontent.com/ErisPulse/.github/main/assets/badges/adapter.svg" alt="ErisPulse">
</p>

</div>

---

[ErisPulse](https://github.com/ErisPulse/ErisPulse/) フレームワーク用 Discord Bot アダプター。Discord Gateway（WebSocket）と REST API v10 経由でマルチアカウント対応・多様なメッセージタイプ・プラットフォーム固有イベント処理を実装します。

## 特徴

- **マルチアカウント**：複数の Discord Bot を同時実行
- **Gateway WebSocket**：HELLO / IDENTIFY / Heartbeat / RESUME の完全フロー
- **自動再接続**：RESUME でセッション復旧、メッセージ損失なし
- **REST API v10**：Discord HTTP API への完全アクセス
- **Embed 対応**：リッチ embed メッセージの送受信
- **ファイルアップロード**：multipart/form-data 添付アップロード
- **DM**：プライベートメッセージ用に DM チャンネルを自動作成
- **スレッド対応**：Discord スレッドの追跡と操作

## インストール

```bash
epsdk install Discord
```

## 設定

`config/config.toml` に追加：

```toml
[DiscordAdapter.accounts.default]
token = "YOUR_BOT_TOKEN"
intents = 33281
enabled = true

# マルチアカウント例
[DiscordAdapter.accounts.bot2]
token = "ANOTHER_BOT_TOKEN"
intents = 33281
enabled = true
```

### 設定フィールド

| フィールド | 型 | 必須 | 説明 |
|-------|------|----------|-------------|
| `token` | string | はい | Discord Bot Token |
| `intents` | int | いいえ | Gateway Intents ビットマスク（デフォルト 33281） |
| `enabled` | bool | いいえ | このアカウントを有効化（デフォルト true） |

> `bot_id` は実行時に Gateway READY イベントから自動発見されます——設定不要。

### Intents

Intents はビットマスクで、デフォルト `33281` = `GUILDS | GUILD_MESSAGES | MESSAGE_CONTENT`：

| Intent | 値 | 説明 |
|--------|-------|-------------|
| GUILDS | `1 << 0` (1) | ギルド関連イベント |
| GUILD_MEMBERS | `1 << 1` (2) | メンバーイベント（Privileged 必要） |
| GUILD_MESSAGES | `1 << 9` (512) | ギルドメッセージイベント |
| MESSAGE_CONTENT | `1 << 15` (32768) | メッセージ内容（Privileged 必要） |

> **注意**：`MESSAGE_CONTENT` と `GUILD_MEMBERS` は Privileged Intents です。[Discord Developer Portal](https://discord.com/developers/applications) → Bot → Privileged Gateway Intents で有効化してください。

### ボットの招待

ボットはメッセージ送受信の前にサーバーへ招待する必要があります。OAuth2 URL を構築：

```
https://discord.com/api/oauth2/authorize?client_id=YOUR_BOT_ID&permissions=8&scope=bot
```

- `client_id` = ボットの Application ID（READY 後にログへ表示される `bot_id`）
- `permissions=8` = Administrator（[Discord Permission Calculator](https://discordapi.com/permissions.html) で必要に応じ調整）
- スラッシュコマンド使用時は `scope` に `applications.commands` を追加

## クイックスタート

```python
from ErisPulse import sdk
from ErisPulse.Core.Event import message

discord = sdk.adapter.get("discord")

@message.on_message()
async def handle_message(event):
    if event.get_platform() != "discord":
        return

    text = event.get_text()
    channel_id = event.get_channel_id()  # Discord チャンネル ID

    if text == "hello":
        # メッセージを受信したチャンネルに返信
        await event.reply("Discord からこんにちは！")

async def main():
    await sdk.run(keep_running=True)
```

## メッセージ送信

### テキスト

```python
# ギルドチャンネルメッセージ
await discord.Send.To("channel", channel_id).Text("Hello World!")

# プライベートメッセージ（DM チャンネル自動作成）
await discord.Send.To("user", user_id).Text("DM 内容")
```

### Embed

```python
embed = {
    "title": "タイトル",
    "description": "説明",
    "color": 5814783,
    "fields": [
        {"name": "フィールド", "value": "値", "inline": False}
    ],
    "footer": {"text": "フッターテキスト"},
}
await discord.Send.To("channel", channel_id).Embed(embed)
```

### メディア

```python
# 画像（URL）
await discord.Send.To("channel", channel_id).Image("https://example.com/image.png")

# 画像（バイナリ）
with open("image.png", "rb") as f:
    image_data = f.read()
await discord.Send.To("channel", channel_id).Image(image_data, filename="photo.png")

# ファイル
await discord.Send.To("channel", channel_id).File("https://example.com/doc.pdf")
await discord.Send.To("channel", channel_id).File(file_bytes, filename="report.pdf")
```

### 返信

```python
# チェーン修飾
await discord.Send.To("channel", channel_id).Reply(msg_id).Text("返信内容")

# 一括
await discord.Send.To("channel", channel_id).Reply("返信内容", msg_id)
```

### メンション

```python
# @単一ユーザー
await discord.Send.To("channel", channel_id).At("user_id").Text("Hello")

# @複数ユーザー
await discord.Send.To("channel", channel_id).At("user1").At("user2").Text("皆さんこんにちは")

# @全員
await discord.Send.To("channel", channel_id).AtAll().Text("公告")
```

### メッセージ操作

```python
# メッセージ削除（撤回）
await discord.Send.To("channel", channel_id).Recall(msg_id)
```

### OneBot12 形式

```python
ob12_msg = [{"type": "text", "data": {"text": "Hello"}}]
await discord.Send.To("channel", channel_id).Raw_ob12(ob12_msg)
```

### マルチアカウント

```python
# bot_id 指定（推奨）
await discord.Send.Using(event.get("self", {}).get("user_id")).To("channel", channel_id).Text("Hello")

# アカウント名指定
await discord.Send.Using("bot2").To("channel", channel_id).Text("Hello")
```

## Discord 固有イベントメソッド

イベントオブジェクトは Discord 固有メソッドを提供（`platform == "discord"` が必要）：

```python
@message.on_message()
async def handle(event):
    if event.get_platform() != "discord":
        return

    channel_id = event.get_channel_id()    # Discord チャンネル ID
    guild_id = event.get_guild_id()        # ギルド ID（DM では空）
    username = event.get_username()         # 送信者ユーザー名
    global_name = event.get_global_name()   # 表示名
    is_dm = event.is_dm()                   # DM か？
    embeds = event.get_embeds()             # Embed リスト
    attachments = event.get_attachments()   # 添付リスト
```

## イベントタイプ

### メッセージイベント

| Discord イベント | OB12 detail_type | 説明 |
|---------------|-------------------|-------------|
| MESSAGE_CREATE | `channel` / `private` | ギルドチャンネル / DM メッセージ |
| MESSAGE_UPDATE | `channel` / `private` | メッセージ編集 |
| MESSAGE_DELETE | `group_message_delete` | メッセージ削除 |

### 通知イベント

| detail_type | 説明 |
|-------------|-------------|
| `group_member_increase` | メンバーがギルドに参加 |
| `group_member_decrease` | メンバーがギルドから退出 |
| `group_member_update` | メンバー情報更新 |
| `group_role_create` / `group_role_delete` / `group_role_update` | ロール変更 |
| `channel_create` / `channel_delete` / `channel_update` | チャンネル変更 |
| `group_message_reaction_add` / `group_message_reaction_remove` | リアクション変更 |
| `typing` | ユーザー入力中 |

### リクエストイベント

| detail_type | 説明 |
|-------------|-------------|
| `interaction` | スラッシュコマンド / ボタンインタラクション |

### メッセージセグメントタイプ

| タイプ | 説明 |
|------|-------------|
| `text` | プレーンテキスト |
| `mention` / `mention_all` | @ユーザー / @全員 |
| `reply` | 返信参照 |
| `image` / `file` / `video` / `audio` | メディア（URL または bytes） |
| `discord_embed` | Discord Embed（拡張） |

## セッションタイプ

| シナリオ | 受信 detail_type | 送信タイプ | ターゲット ID |
|----------|---------------------|-----------|-----------|
| ギルドチャンネル | `channel` | `channel` | channel_id |
| DM | `private` | `user` | user_id |

## コントリビューション

Issue と Pull Request を歓迎します。

## ライセンス

MIT
