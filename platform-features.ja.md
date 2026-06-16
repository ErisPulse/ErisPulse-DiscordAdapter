[English](platform-features.en.md) | [简体中文](platform-features.md) | [繁體中文](platform-features.zh-TW.md) | [日本語](platform-features.ja.md) | [Русский](platform-features.ru.md)

# Discord プラットフォーム特性ドキュメント

DiscordAdapter は Discord Gateway（WebSocket）と REST API v10 プロトコル上に構築され、Discord Bot のコア機能を統合し、統一されたイベント処理とメッセージ操作インターフェースを提供します。

---

## ドキュメント情報

- 対応モジュールバージョン: 4.4.3
- メンテナー: ErisPulse
- Discord API バージョン: v10
- 最終更新: 2026-11-10

## 基本情報

- プラットフォーム概要：Discord はサーバー・チャンネル・DM など複数のセッション形式に対応するコミュニティ通信プラットフォームで、完全な Bot 開発 API を提供
- アダプター名：DiscordAdapter
- マルチアカウント対応：複数の Discord ボットを同時設定可能
- 接続方式：Gateway WebSocket（イベント受信）+ REST API（メッセージ送信/インターフェース呼び出し）
- 認証方式：Bot Token（HTTP ヘッダー `Authorization: Bot {token}`、Gateway IDENTIFY payload が token を保持）
- チェーン修飾対応：`.Reply()`、`.At()`、`.AtAll()` などのチェーン修飾メソッドに対応
- OneBot12 互換：OneBot12 形式メッセージの送信に対応

## 設定説明

DiscordAdapter はマルチアカウント設定に対応し、各アカウントは独立した Discord Bot に対応。

```toml
# config.toml

# アカウント 1
[DiscordAdapter.accounts.default]
token = "YOUR_BOT_TOKEN"       # Discord Bot Token（必須）
intents = 33281                 # Gateway Intents（任意、デフォルト 33281）
enabled = true                  # 有効にするか（任意、デフォルト true）

# アカウント 2
[DiscordAdapter.accounts.bot2]
token = "ANOTHER_BOT_TOKEN"
intents = 33281
enabled = true
```

**設定項目説明（アカウントごと）：**

- `token`：Discord Bot Token（必須）、[Discord Developer Portal](https://discord.com/developers/applications) から取得
- `intents`：Gateway Intents ビットマスク（任意、デフォルト `33281`）、ボットが購読するイベントタイプを決定
- `bot_id`：ボットのユーザー ID（任意、実行時に READY イベントから自動取得、手動入力不要）
- `enabled`：このアカウントを有効にするか（任意、デフォルト `true`）

### Gateway Intents

Intents はビットマスクを使用し、各 Intent 値のビット OR（`|`）で計算：

| Intent | ビット | 値 | 説明 | Privileged |
|-------|------|------|------|------|
| GUILDS | `1 << 0` | 1 | サーバー作成/削除/更新、チャンネル・ロール変更 | いいえ |
| GUILD_MEMBERS | `1 << 1` | 2 | メンバー参加/退出/更新 | はい |
| GUILD_MESSAGES | `1 << 9` | 512 | サーバーメッセージ送受信 | いいえ |
| MESSAGE_CONTENT | `1 << 15` | 32768 | メッセージ内容（この Intent がないと content は空） | はい |

デフォルト値 `33281` = `GUILDS(1) | GUILD_MESSAGES(512) | MESSAGE_CONTENT(32768)`。

> **注意**：Privileged Intents は Discord Developer Portal → Bot → Privileged Gateway Intents で有効化が必要。ボットが 100 を超えるサーバーに参加している場合は Discord 審査も必要。

**API 環境：**
- Discord REST API ベースアドレス：`https://discord.com/api/v10`
- Gateway WebSocket アドレス：`GET /gateway/bot` で動的取得、通常 `wss://gateway.discord.gg/?v=10&encoding=json`

## 標準化アラインメント（4.4.3）

### イベント変更

1. **イベント id 一意性**：MESSAGE_UPDATE / MESSAGE_DELETE、REACTION_ADD / REMOVE（REMOVE_ALL / REMOVE_EMOJI 含む）などの派生イベントの `id` を `"イベント名:元id"`（例 `MESSAGE_UPDATE:123456`）に変更、CREATE イベントと id 衝突してフレームワークに重複排除されなくなった
2. **イベント `self.account_id` 注入**：全イベントが生成元アカウント名を保持；マルチアカウント下で `event.reply()` は自動的にそのアカウントで送信
3. **INTERACTION_CREATE イベント修正**：以前 `type="request"`（detail_type `interaction`）と誤標記、現在 `type="notice"`、`detail_type="discord_interaction"`；インタラクションデータは `discord_interaction` フィールドに保持

### Api シグネチャアラインメント

| アクション | シグネチャ | 説明 |
|------|------|------|
| get_channel_info | `(guild_id, channel_id)` | 新シグネチャは guild_id が第一引数；位置引数 1 つのみなら旧シグネチャ互換（channel_id とみなす） |
| get_channel_list | `(guild_id, joined_only=False)` | joined_only キーワード引数を追加 |
| get_guild_info / get_guild_list | - | data は `guild_id` / `guild_name` を使用（旧 `group_id` / `group_name` フィールドは既存呼び出し元破壊回避のため保留） |

### エラーコード規範

エラーコードは SDK 標準化済み（旧 `34000` は不使用）：

| retcode | 説明 |
|---------|------|
| 0 | 成功 |
| 33001 | ネットワークエラー（接続失敗、タイムアウトなど） |
| 34100 | プラットフォーム拒否（元レスポンスは `discord_raw` フィールドに保持） |
| 10002 | 非対応アクション（`get_guild_member_list` / `set_guild_name` / `get_channel_member_info` / `get_channel_member_list` / `leave_channel` は明示的に返す、Discord REST に対応セマンティクスなし；`upload_file` / `get_file` / 分割転送アクションも同様） |
| 10003 | パラメータエラー（メッセージ登録表に対応コンテキストがなく撤回不能など） |

### 標準ファイルアクション

`upload_file` / `get_file` / `upload_file_fragmented` / `get_file_fragmented`（prepare/transfer/finish 段階メソッド含む）は `call_api` 経由呼び出し時 `retcode=10002` を返す：Discord REST に独立したファイルリソース登記・分割転送エンドポイントはなく、ファイル送信はメッセージセグメント添付（multipart）が担当；フレームワークは 10002 受信時 `sdk.file` ローカルバックエンドにフォールバック。

## v5 パラダイム更新（4.2.0）

本アダプターは v5 パラダイムアラインメントを完了（段階的アップグレード、API 互換）：

- **BaseConverter 継承**：コンバーター共通フィールドはフレームワークの `build_base_event` が構築
- **Api DSL**：標準 Api アクションマッピング（下記参照）
- **標準 keyboard セグメント**：Discord components（action row + buttons）に変換；.Keyboard(rows) 修飾子は汎用構造を受け付ける
- **インタラクションコールバック標準フィールド**：INTERACTION_CREATE イベントは interaction_id / button_data を含む
- **spawn_background タスク帰属**：接続タスクは runtime.spawn_background を使用
- **フレームワーク軟依存**：実行時に ErisPulse>=2.7.1 を検出して通知；起動時にバージョンをログ出力

### 標準 Api アクション

```python
from ErisPulse import sdk
discord = sdk.adapter.get("discord")

result = await discord.Api.get_self_info()                # GET /users/@me
result = await discord.Api.get_user_info(user_id)         # GET /users/{id}
result = await discord.Api.get_guild_info(guild_id)       # GET /guilds/{id}（data は guild_id / guild_name を使用）
result = await discord.Api.get_guild_list()               # GET /users/@me/guilds
result = await discord.Api.get_channel_info(guild_id, channel_id)  # GET /channels/{id}（新シグネチャ、guild_id が第一引数）
result = await discord.Api.get_channel_list(guild_id)     # GET /guilds/{id}/channels
result = await discord.Api.get_guild_member_info(gid, uid)
await discord.Api.delete_message(message_id)              # 登録表が channel_id を自動補完
await discord.Api.leave_guild(guild_id)
result = await discord.Api.Using("main").get_self_info()
```

### ボタン（keyboard / components）

```python
rows = [[{"label": "クリック", "type": "callback", "data": "btn:1"},
         {"label": "公式",  "type": "link",     "data": "https://example.com"}]]
await discord.Send.To("channel", channel_id).Keyboard(rows).Text("選択してください")
# 自動で components に変換: callback → custom_id / link → url
```

---
## 対応メッセージ送信タイプ

すべての送信メソッドはチェーン構文で実装、例：
```python
from ErisPulse.Core import adapter
discord = adapter.get("discord")

await discord.Send.To("group", channel_id).Text("Hello World!")
```

対応送信タイプ：
- `.Text(text: str)`：プレーンテキストメッセージ送信。
- `.Embed(embed: dict | list)`：Embed 埋め込みメッセージ送信、単一または複数対応。
- `.MergeForward(nodes, title="チャット履歴まとめ")`：まとめ転送メッセージ送信（Embed：タイトル + 各メッセージ 1 field、≤25 fields、value ≤1024）。
- `.Image(file: bytes | str, filename: str = "image.png")`：画像送信、バイナリデータまたは URL 対応。
- `.File(file: bytes | str, filename: str = None)`：ファイル送信、バイナリデータまたは URL 対応。
- `.Reply(content: str, message_id: str)`：指定メッセージに返信（便利ターミナルメソッド）。
- `.Raw_ob12(message: List[Dict], **kwargs)`：OneBot12 形式メッセージ送信。
- `.Raw_json(json_str: str)`：任意の Discord API リクエスト JSON を送信。

### チェーン修飾メソッド（組み合わせ可能）

チェーン修飾メソッドは `self` を返し、チェーン呼び出しに対応し、最終送信メソッドの前に呼ぶ必要がある：

- `.Reply(message_id: str)`：指定メッセージに返信（引用）、`message_reference` を設定。
- `.At(user_id: str)`：指定ユーザーを @、`<@user_id>` に変換、複数回呼び出し可。
- `.AtAll()`：@全員、`@everyone` に変換。

### チェーン呼び出し例

```python
# 基本送信
await discord.Send.To("group", channel_id).Text("こんにちは")

# メッセージに返信
await discord.Send.To("group", channel_id).Reply(msg_id).Text("返信メッセージ")

# 便利返信（ワンステップ）
await discord.Send.To("group", channel_id).Reply("返信内容", msg_id)

# @ユーザー
await discord.Send.To("group", channel_id).At("user_id").Text("こんにちは")

# @複数ユーザー
await discord.Send.To("group", channel_id).At("user1").At("user2").Text("複数ユーザー@")

# @全員
await discord.Send.To("group", channel_id).AtAll().Text("公告")

# 組み合わせ使用
await discord.Send.To("group", channel_id).Reply(msg_id).At("user_id").Text("複合メッセージ")

# Embed 埋め込みメッセージ
embed = {
    "title": "通知",
    "description": "これは埋め込みメッセージです",
    "color": 5814783,
    "fields": [{"name": "フィールド", "value": "値", "inline": True}],
}
await discord.Send.To("group", channel_id).Embed(embed)

# 画像送信
await discord.Send.To("group", channel_id).Image("https://example.com/image.png")
```

### DM 送信

DM 送信時、アダプターは自動で DM チャンネルを作成：

```python
# DM 送信
await discord.Send.To("user", user_id).Text("DM内容")
await discord.Send.To("user", user_id).Embed(embed)
```

### メッセージ操作

```python
# メッセージ撤回
await discord.Send.To("group", channel_id).Recall(msg_id)

# OneBot12 形式
ob12_msg = [
    {"type": "text", "data": {"text": "Hello "}},
    {"type": "mention", "data": {"user_id": "user_id"}},
]
await discord.Send.To("group", channel_id).Raw_ob12(ob12_msg)
```

## 送信メソッドの戻り値

すべての送信メソッドは Task オブジェクトを返し、直接 await で送信結果を取得可能。戻り値は ErisPulse アダプター標準化戻り値規範に準拠：

```python
{
    "status": "ok",           // 実行状態: "ok" または "failed"
    "retcode": 0,             // 戻りコード（0 は成功）
    "data": {...},            // Discord API 生レスポンス
    "message_id": "xxx",      // メッセージ ID（メッセージ送信時）
    "message": "",            // エラー情報
    "discord_raw": {...}      // 生レスポンスデータ
}
```

### エラーコード説明

| retcode | 説明 |
|---------|------|
| 0 | 成功 |
| 33001 | ネットワークエラー（接続失敗、タイムアウトなど） |
| 34100 | プラットフォーム拒否（権限不足、パラメータエラーなど、元レスポンスは `discord_raw` に保持） |
| 10002 | 非対応アクション（「標準化アラインメント（4.4.3）」のエラーコード規範参照） |
| 10003 | パラメータエラー（撤回時に対応メッセージコンテキストがないなど） |

## プラットフォーム固有イベントタイプ

本プラットフォーム特性使用前に `platform == "discord"` 検出が必要。

### 主な相違点

1. **サーバー/チャンネルシステム**：Discord はサーバー（Guild）とチャンネル（Channel）の 2 層構造を使用、チャンネルがメッセージの基本送信ターゲット
2. **Gateway イベント**：全イベントは WebSocket Gateway 経由で受信、Opcode + Dispatch 機構を使用
3. **Intents 購読**：ビットマスクでイベントタイプを購読、`MESSAGE_CONTENT` は Privileged 権限が必要
4. **メッセージセグメントタイプ**：テキスト・画像・ファイル・動画・音声・Embed・Sticker などのセグメントに対応
5. **Mention 形式**：Discord はユーザーメンションに `<@user_id>` 形式を使用

### 拡張フィールド

すべての固有フィールドは `discord_` 接頭辞で識別：
- `discord_raw`：生 Discord イベントデータ
- `discord_raw_type`：元イベントタイプ名（例 `MESSAGE_CREATE`）
- `discord_guild_id`：サーバー ID
- `discord_channel_id`：チャンネル ID
- `discord_interaction`：インタラクションイベントデータ（INTERACTION_CREATE）

### detail_type マッピング

| Discord シナリオ | detail_type | 説明 |
|---|---|---|
| チャンネルメッセージ | `channel` | ErisPulse 拡張タイプ |
| DM | `private` | OneBot12 標準タイプ |

### イベントタイプマッピング

| Discord イベント | OneBot12 type | detail_type | 説明 |
|---|---|---|---|
| MESSAGE_CREATE | message | channel/private | メッセージ作成 |
| MESSAGE_UPDATE | message | channel/private | メッセージ編集（id は `MESSAGE_UPDATE:元id`） |
| MESSAGE_DELETE | notice | group_message_delete / private_message_delete | メッセージ削除（id は `MESSAGE_DELETE:元id`） |
| MESSAGE_REACTION_ADD | notice | group_message_reaction_add | リアクション追加（id は `MESSAGE_REACTION_ADD:元id`） |
| MESSAGE_REACTION_REMOVE | notice | group_message_reaction_remove | リアクション削除（id は `MESSAGE_REACTION_REMOVE:元id`） |
| GUILD_MEMBER_ADD | notice | group_member_increase | メンバー参加 |
| GUILD_MEMBER_REMOVE | notice | group_member_decrease | メンバー退出 |
| GUILD_MEMBER_UPDATE | notice | group_member_update | メンバー情報更新 |
| GUILD_ROLE_CREATE | notice | group_role_create | ロール作成 |
| GUILD_ROLE_DELETE | notice | group_role_delete | ロール削除 |
| CHANNEL_CREATE | notice | channel_create | チャンネル作成 |
| CHANNEL_DELETE | notice | channel_delete | チャンネル削除 |
| INTERACTION_CREATE | notice | discord_interaction | インタラクション（ボタン、コマンドなど） |

> 4.4.3 以降、MESSAGE_UPDATE / MESSAGE_DELETE、REACTION_ADD / REMOVE などの非作成類イベントの
> `id` はすべて `"イベント名:元id"` に変更、MESSAGE_CREATE イベント id との衝突によるフレームワーク重複排除を回避。

### 特殊フィールド例

```python
# チャンネルテキストメッセージ
{
  "type": "message",
  "detail_type": "channel",
  "user_id": "送信者ID",
  "user_nickname": "ユーザー名",
  "group_id": "チャンネルID",
  "message_id": "message_id",
  "self": {
    "platform": "discord",
    "user_id": "BotID",
    "account_id": "default"
  },
  "discord_raw": {...},
  "discord_raw_type": "MESSAGE_CREATE",
  "discord_guild_id": "サーバーID",
  "discord_channel_id": "チャンネルID",
  "message": [
    {"type": "text", "data": {"text": "Hello"}}
  ],
  "alt_message": "Hello"
}

# DM メッセージ
{
  "type": "message",
  "detail_type": "private",
  "user_id": "送信者ID",
  "user_nickname": "ユーザー名",
  "message_id": "message_id",
  "discord_raw": {...},
  "discord_raw_type": "MESSAGE_CREATE",
  "discord_channel_id": "DMチャンネルID",
  "message": [
    {"type": "text", "data": {"text": "DM内容"}}
  ],
  "alt_message": "DM内容"
}

# Embed 付きメッセージ
{
  "type": "message",
  "detail_type": "channel",
  "message": [
    {"type": "discord_embed", "data": {"embed": {...}}}
  ],
  "alt_message": "[埋め込みメッセージ]"
}

# 添付付きメッセージ
{
  "type": "message",
  "detail_type": "channel",
  "message": [
    {"type": "text", "data": {"text": "この画像を見て"}},
    {"type": "image", "data": {"file": "画像URL", "url": "画像URL", "file_name": "image.png"}}
  ],
  "alt_message": "この画像を見て[画像]"
}
```

### メッセージセグメントタイプ

Discord メッセージ内容は `content`、`attachments`、`embeds` フィールドに基づき対応するセグメントに自動変換：

| ソース | 変換タイプ | 説明 |
|---|---|---|
| content テキスト | `text` | プレーンテキスト内容 |
| content `<@id>` | `mention` | ユーザーメンション |
| content `<@&id>` | `discord_role_mention` | ロールメンション |
| content `<#id>` | `discord_channel_mention` | チャンネルメンション |
| attachments (image/*) | `image` | 画像添付 |
| attachments (video/*) | `video` | 動画添付 |
| attachments (audio/*) | `audio` | 音声添付 |
| attachments (その他) | `file` | ファイル添付 |
| embeds | `discord_embed` | 埋め込みメッセージ |
| sticker_items | `discord_sticker` | ステッカー |

### discord_embed セグメント

```json
{
  "type": "discord_embed",
  "data": {
    "embed": {
      "title": "タイトル",
      "description": "説明",
      "color": 12345,
      "fields": [...],
      "image": {"url": "..."},
      "thumbnail": {"url": "..."},
      "footer": {"text": "..."}
    }
  }
}
```

## Gateway 接続

### 接続フロー

1. `GET /gateway/bot` を呼び WebSocket ゲートウェイ URL を取得
2. `wss://gateway.discord.gg/?v=10&encoding=json` に接続
3. opcode 10 HELLO 受信：`heartbeat_interval` を含む
4. opcode 2 IDENTIFY 送信：token、intents、properties を保持
5. ハートビートループ開始：`heartbeat_interval` に従い opcode 1 Heartbeat を定期送信
6. opcode 0 Dispatch 受信：イベント分配（`t`=イベント名, `s`=シーケンス番号, `d`=データ）
7. opcode 11 Heartbeat ACK 受信：ハートビート確認

### Opcode 説明

| Opcode | 名称 | 方向 | 説明 |
|--------|------|------|------|
| 0 | Dispatch | 受信 | イベント分配（`t`、`s`、`d` フィールド含む） |
| 1 | Heartbeat | 送信/受信 | ハートビート（最後 seq を保持） |
| 2 | Identify | 送信 | 認証
| 6 | Resume | 送信 | セッション復旧
| 7 | Reconnect | 受信 | サーバーが再接続を要求 |
| 9 | Invalid Session | 受信 | 無効セッション |
| 10 | Hello | 受信 | 接続ハンドシェイク（heartbeat_interval 含む） |
| 11 | Heartbeat ACK | 受信 | ハートビート確認 |

### 切断再接続と RESUME

- 接続切断後、アダプターは自動で再接続を試行
- 以前に `session_id` があれば RESUME（opcode 6）でセッション復旧を優先試行
- RESUME は `token`、`session_id`、最後 `seq` を保持、復旧後に漏れたイベントを補発
- opcode 7（Reconnect）受信時、セッション状態を保持して再接続
- opcode 9（Invalid Session）かつ `d=false` 時、セッションをクリアして再 IDENTIFY

### ハートビート機構

- HELLO 受信後、`heartbeat_interval * random()` ミリ秒待って初回ハートビート送信
- 以降 `heartbeat_interval` ミリ秒ごとにハートビート送信
- ハートビートは最後 `seq` 値を保持（opcode 1、`d: seq`）
- ハートビート送信後 `heartbeat_interval` 内に ACK（opcode 11）が届かない場合、接続異常とみなし再接続

## 使用例

### チャンネルメッセージ処理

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

### DM 処理

```python
@message.on_message()
async def handle_private_msg(event):
    if event.get("platform") != "discord":
        return
    if not event.is_dm():
        return

    text = event.get_text()
    user_id = event.get("user_id")

    await discord.Send.To("user", user_id).Text(f"あなたの発言: {text}")
```

### Embed メッセージ送信

```python
embed = {
    "title": "サーバー公告",
    "description": "ErisPulse Discord アダプターへようこそ",
    "color": 3447003,
    "fields": [
        {"name": "バージョン", "value": "4.4.3", "inline": True},
        {"name": "フレームワーク", "value": "ErisPulse", "inline": True},
    ],
    "footer": {"text": "Powered by ErisPulse"},
    "timestamp": "2025-01-01T00:00:00.000Z",
}
await discord.Send.To("group", channel_id).Embed(embed)
```

### Discord 固有メソッド使用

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
            f"{len(embeds)} 個の Embed を受信"
        )
```

### インタラクションイベント処理

4.4.3 以降 INTERACTION_CREATE は `notice` / `discord_interaction` で分配：

```python
from ErisPulse.Core.Event import notice

@notice.on_notice()
async def handle_interaction(event):
    if event.get("platform") != "discord":
        return
    if event.get("detail_type") != "discord_interaction":
        return

    interaction = event.get_interaction_data()  # event["discord_interaction"] と等価
    if interaction.get("type") == 3:  # MESSAGE_COMPONENT
        await event.reply("ボタンがクリックされました！")
```
