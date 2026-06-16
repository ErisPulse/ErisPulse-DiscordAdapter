[English](README.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | [日本語](README.ja.md) | [Русский](README.ru.md)

<div align="center">

<img src="https://raw.githubusercontent.com/ErisPulse/ErisPulse/main/.github/assets/ErisPulseLogo.png" width="180" alt="ErisPulse-DiscordAdapter" />

# ErisPulse-DiscordAdapter

**Адаптер ErisPulse для Discord — Gateway WebSocket + REST API v10**

<p>
  <a href="https://github.com/ErisPulse/ErisPulse/blob/main/LICENSE"><img src="https://img.shields.io/badge/License-MIT-blue?style=for-the-badge" alt="License"></a>
  <img src="https://raw.githubusercontent.com/ErisPulse/.github/main/assets/badges/adapter.svg" alt="ErisPulse">
</p>

</div>

---

Адаптер Discord Bot для фреймворка [ErisPulse](https://github.com/ErisPulse/ErisPulse/), реализует поддержку нескольких аккаунтов, различные типы сообщений и специфичную для платформы обработку событий через Discord Gateway (WebSocket) и REST API v10.

## Возможности

- **Несколько аккаунтов**: одновременная работа нескольких Discord-ботов
- **Gateway WebSocket**: полный цикл HELLO / IDENTIFY / Heartbeat / RESUME
- **Автопереподключение**: восстановление сессии через RESUME, без потери сообщений
- **REST API v10**: полный доступ к HTTP API Discord
- **Поддержка Embed**: отправка и получение rich embed сообщений
- **Загрузка файлов**: загрузка вложений multipart/form-data
- **DM**: автосоздание DM-каналов для личных сообщений
- **Поддержка тредов**: отслеживание и взаимодействие с тредами Discord

## Установка

```bash
epsdk install Discord
```

## Настройка

Добавьте в `config/config.toml`:

```toml
[DiscordAdapter.accounts.default]
token = "YOUR_BOT_TOKEN"
intents = 33281
enabled = true

# Пример нескольких аккаунтов
[DiscordAdapter.accounts.bot2]
token = "ANOTHER_BOT_TOKEN"
intents = 33281
enabled = true
```

### Поля конфигурации

| Поле | Тип | Обязательно | Описание |
|-------|------|----------|-------------|
| `token` | string | Да | Token бота Discord |
| `intents` | int | Нет | Битовая маска Gateway Intents (по умолчанию 33281) |
| `enabled` | bool | Нет | Включить этот аккаунт (по умолчанию true) |

> `bot_id` автоматически обнаруживается во время выполнения из события Gateway READY — настраивать не нужно.

### Intents

Intents — битовая маска, по умолчанию `33281` = `GUILDS | GUILD_MESSAGES | MESSAGE_CONTENT`:

| Intent | Значение | Описание |
|--------|-------|-------------|
| GUILDS | `1 << 0` (1) | События гильдии |
| GUILD_MEMBERS | `1 << 1` (2) | События участников (требует Privileged) |
| GUILD_MESSAGES | `1 << 9` (512) | События сообщений гильдии |
| MESSAGE_CONTENT | `1 << 15` (32768) | Содержимое сообщений (требует Privileged) |

> **Примечание**: `MESSAGE_CONTENT` и `GUILD_MEMBERS` — Privileged Intents. Включите их в [Discord Developer Portal](https://discord.com/developers/applications) → Bot → Privileged Gateway Intents.

### Приглашение бота

Бота нужно пригласить на сервер, прежде чем он сможет отправлять/получать сообщения. Составьте OAuth2 URL:

```
https://discord.com/api/oauth2/authorize?client_id=YOUR_BOT_ID&permissions=8&scope=bot
```

- `client_id` = Application ID вашего бота (`bot_id`, отображаемый в логах после READY)
- `permissions=8` = Administrator (настройте по необходимости через [Discord Permission Calculator](https://discordapi.com/permissions.html))
- Добавьте `applications.commands` в `scope` при использовании слэш-команд

## Быстрый старт

```python
from ErisPulse import sdk
from ErisPulse.Core.Event import message

discord = sdk.adapter.get("discord")

@message.on_message()
async def handle_message(event):
    if event.get_platform() != "discord":
        return

    text = event.get_text()
    channel_id = event.get_channel_id()  # ID канала Discord

    if text == "hello":
        # Ответ в канал, где получено сообщение
        await event.reply("Привет из Discord!")

async def main():
    await sdk.run(keep_running=True)
```

## Отправка сообщений

### Текст

```python
# Сообщение канала гильдии
await discord.Send.To("channel", channel_id).Text("Hello World!")

# Личное сообщение (автосоздание DM-канала)
await discord.Send.To("user", user_id).Text("Содержимое DM")
```

### Embed

```python
embed = {
    "title": "Заголовок",
    "description": "Описание",
    "color": 5814783,
    "fields": [
        {"name": "Поле", "value": "Значение", "inline": False}
    ],
    "footer": {"text": "Текст футера"},
}
await discord.Send.To("channel", channel_id).Embed(embed)
```

### Медиа

```python
# Изображение (URL)
await discord.Send.To("channel", channel_id).Image("https://example.com/image.png")

# Изображение (бинарные данные)
with open("image.png", "rb") as f:
    image_data = f.read()
await discord.Send.To("channel", channel_id).Image(image_data, filename="photo.png")

# Файл
await discord.Send.To("channel", channel_id).File("https://example.com/doc.pdf")
await discord.Send.To("channel", channel_id).File(file_bytes, filename="report.pdf")
```

### Ответ

```python
# Цепочечный модификатор
await discord.Send.To("channel", channel_id).Reply(msg_id).Text("Текст ответа")

# Одним вызовом
await discord.Send.To("channel", channel_id).Reply("Текст ответа", msg_id)
```

### Упоминания

```python
# @ одного пользователя
await discord.Send.To("channel", channel_id).At("user_id").Text("Hello")

# @ нескольких пользователей
await discord.Send.To("channel", channel_id).At("user1").At("user2").Text("Всем привет")

# @ всех
await discord.Send.To("channel", channel_id).AtAll().Text("Объявление")
```

### Операции с сообщениями

```python
# Удалить (отозвать) сообщение
await discord.Send.To("channel", channel_id).Recall(msg_id)
```

### Формат OneBot12

```python
ob12_msg = [{"type": "text", "data": {"text": "Hello"}}]
await discord.Send.To("channel", channel_id).Raw_ob12(ob12_msg)
```

### Несколько аккаунтов

```python
# По bot_id (рекомендуется)
await discord.Send.Using(event.get("self", {}).get("user_id")).To("channel", channel_id).Text("Hello")

# По имени аккаунта
await discord.Send.Using("bot2").To("channel", channel_id).Text("Hello")
```

## Специфичные для Discord методы событий

Объект события предоставляет специфичные для Discord методы (требуется `platform == "discord"`):

```python
@message.on_message()
async def handle(event):
    if event.get_platform() != "discord":
        return

    channel_id = event.get_channel_id()    # ID канала Discord
    guild_id = event.get_guild_id()        # ID гильдии (пусто для DM)
    username = event.get_username()         # Имя отправителя
    global_name = event.get_global_name()   # Отображаемое имя
    is_dm = event.is_dm()                   # Это DM?
    embeds = event.get_embeds()             # Список Embed
    attachments = event.get_attachments()   # Список вложений
```

## Типы событий

### События сообщений

| Событие Discord | OB12 detail_type | Описание |
|---------------|-------------------|-------------|
| MESSAGE_CREATE | `channel` / `private` | Сообщение канала гильдии / DM |
| MESSAGE_UPDATE | `channel` / `private` | Сообщение отредактировано |
| MESSAGE_DELETE | `group_message_delete` | Сообщение удалено |

### События уведомлений

| detail_type | Описание |
|-------------|-------------|
| `group_member_increase` | Участник вошёл в гильдию |
| `group_member_decrease` | Участник покинул гильдию |
| `group_member_update` | Информация об участнике обновлена |
| `group_role_create` / `group_role_delete` / `group_role_update` | Изменения ролей |
| `channel_create` / `channel_delete` / `channel_update` | Изменения каналов |
| `group_message_reaction_add` / `group_message_reaction_remove` | Изменения реакций |
| `typing` | Пользователь печатает |

### События запросов

| detail_type | Описание |
|-------------|-------------|
| `interaction` | Слэш-команда / взаимодействие с кнопкой |

### Типы сегментов сообщения

| Тип | Описание |
|------|-------------|
| `text` | Обычный текст |
| `mention` / `mention_all` | @пользователь / @все |
| `reply` | Ссылка на ответ |
| `image` / `file` / `video` / `audio` | Медиа (URL или bytes) |
| `discord_embed` | Discord Embed (расширение) |

## Типы сессий

| Сценарий | detail_type получения | Тип отправки | ID цели |
|----------|---------------------|-----------|-----------|
| Канал гильдии | `channel` | `channel` | channel_id |
| DM | `private` | `user` | user_id |

## Участие

Issues и Pull Requests приветствуются.

## Лицензия

MIT
