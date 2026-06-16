[English](platform-features.en.md) | [简体中文](platform-features.md) | [繁體中文](platform-features.zh-TW.md) | [日本語](platform-features.ja.md) | [Русский](platform-features.ru.md)

# Возможности платформы Discord

DiscordAdapter построен на протоколах Discord Gateway (WebSocket) и REST API v10, объединяет основные функции Discord Bot и предоставляет единые интерфейсы обработки событий и операций с сообщениями.

---

## Информация о документе

- Версия модуля: 4.4.3
- Сопровождающий: ErisPulse
- Версия Discord API: v10
- Обновлено: 2026-11-10

## Общие сведения

- Платформа: Discord — платформа общения сообществ, поддерживающая серверы, каналы, ЛС и другие формы сессий, с полным API разработки ботов
- Имя адаптера: DiscordAdapter
- Несколько аккаунтов: можно одновременно настроить несколько ботов Discord
- Подключение: Gateway WebSocket (получение событий) + REST API (отправка сообщений / вызов эндпоинтов)
- Аутентификация: Bot Token (HTTP-заголовок `Authorization: Bot {token}`, payload Gateway IDENTIFY несёт token)
- Цепочечные модификаторы: поддерживает `.Reply()`, `.At()`, `.AtAll()` и другие цепочечные методы
- Совместимость с OneBot12: поддержка отправки сообщений формата OneBot12

## Конфигурация

DiscordAdapter поддерживает мультиаккаунтную конфигурацию; каждый аккаунт соответствует отдельному Discord Bot.

```toml
# config.toml

# Аккаунт 1
[DiscordAdapter.accounts.default]
token = "YOUR_BOT_TOKEN"       # Discord Bot Token (обязательно)
intents = 33281                 # Gateway Intents (необязательно, по умолчанию 33281)
enabled = true                  # Включён ли (необязательно, по умолчанию true)

# Аккаунт 2
[DiscordAdapter.accounts.bot2]
token = "ANOTHER_BOT_TOKEN"
intents = 33281
enabled = true
```

**Поля конфигурации (на аккаунт):**

- `token`: Discord Bot Token (обязательно), получается из [Discord Developer Portal](https://discord.com/developers/applications)
- `intents`: битовая маска Gateway Intents (необязательно, по умолчанию `33281`), определяет типы событий, на которые подписан бот
- `bot_id`: ID пользователя бота (необязательно, автоматически из события READY во время выполнения, вручную заполнять не нужно)
- `enabled`: включён ли этот аккаунт (необязательно, по умолчанию `true`)

### Gateway Intents

Intents используют битовую маску, вычисляемую побитовым ИЛИ (`|`) значений отдельных Intent:

| Intent | Бит | Значение | Описание | Privileged |
|-------|------|------|------|------|
| GUILDS | `1 << 0` | 1 | Создание/удаление/обновление сервера, изменения каналов и ролей | Нет |
| GUILD_MEMBERS | `1 << 1` | 2 | Вход/выход/обновление участников | Да |
| GUILD_MESSAGES | `1 << 9` | 512 | Отправка/получение сообщений сервера | Нет |
| MESSAGE_CONTENT | `1 << 15` | 32768 | Содержимое сообщений (без этого Intent content пуст) | Да |

По умолчанию `33281` = `GUILDS(1) | GUILD_MESSAGES(512) | MESSAGE_CONTENT(32768)`.

> **Примечание**: Privileged Intents нужно включить в Discord Developer Portal → Bot → Privileged Gateway Intents. Если бот более чем в 100 серверах, также требуется верификация Discord.

**Окружение API:**
- Базовый адрес Discord REST API: `https://discord.com/api/v10`
- Адрес Gateway WebSocket: динамически через `GET /gateway/bot`, обычно `wss://gateway.discord.gg/?v=10&encoding=json`

## Выравнивание по стандарту (4.4.3)

### Изменения событий

1. **Уникальность id событий**: производные события вроде MESSAGE_UPDATE / MESSAGE_DELETE, REACTION_ADD / REMOVE (включая REMOVE_ALL / REMOVE_EMOJI) используют `id` = `"ИМЯ_СОБЫТИЯ:исходный_id"` (например `MESSAGE_UPDATE:123456`), больше не сталкиваясь с id событий CREATE и не дедуплицируясь фреймворком
2. **Внедрение `self.account_id` в события**: все события несут имя породившего их аккаунта; в мультиаккаунтном режиме `event.reply()` автоматически отправляет через этот аккаунт
3. **Исправление события INTERACTION_CREATE**: ранее ошибочно `type="request"` (detail_type `interaction`), теперь `type="notice"`, `detail_type="discord_interaction"`; данные взаимодействия сохраняются в поле `discord_interaction`

### Выравнивание сигнатур Api

| Действие | Сигнатура | Описание |
|------|------|------|
| get_channel_info | `(guild_id, channel_id)` | Новая сигнатура с guild_id первым; один позиционный аргумент совместим со старой сигнатурой (считается channel_id) |
| get_channel_list | `(guild_id, joined_only=False)` | Добавлен именованный аргумент joined_only |
| get_guild_info / get_guild_list | - | data использует `guild_id` / `guild_name` (старые поля `group_id` / `group_name` сохранены, чтобы не ломать существующих вызывающих) |

### Спецификация кодов ошибок

Коды ошибок стандартизованы по SDK (прежний `34000` больше не используется):

| retcode | Описание |
|---------|------|
| 0 | Успех |
| 33001 | Сетевая ошибка (сбой соединения, таймаут и т.п.) |
| 34100 | Отказ платформы (исходный ответ сохраняется в поле `discord_raw`) |
| 10002 | Неподдерживаемое действие (`get_guild_member_list` / `set_guild_name` / `get_channel_member_info` / `get_channel_member_list` / `leave_channel` возвращают явно, в Discord REST нет соответствующей семантики; также `upload_file` / `get_file` / действия фрагментированной передачи) |
| 10003 | Ошибка параметра (например, нет соответствующего контекста в реестре сообщений, отзыв невозможен) |

### Стандартные файловые действия

`upload_file` / `get_file` / `upload_file_fragmented` / `get_file_fragmented` (включая поэтапные методы prepare/transfer/finish) возвращают `retcode=10002` при вызове через `call_api`: в Discord REST нет отдельных эндпоинтов регистрации файловых ресурсов и фрагментированной передачи; отправка файлов выполняется вложениями сегментов сообщения (multipart); фреймворк при 10002 откатывается к локальному бэкенду `sdk.file`.

## Обновления парадигмы v5 (4.2.0)

Адаптер завершил выравнивание по парадигме v5 (инкрементальное обновление, совместимость API):

- **Наследование BaseConverter**: общие поля конвертера строятся фреймворковым `build_base_event`
- **Api DSL**: сопоставление стандартных Api-действий (см. ниже)
- **Стандартный сегмент keyboard**: преобразуется в Discord components (action row + buttons); модификатор .Keyboard(rows) принимает общую структуру
- **Стандартные поля callback взаимодействия**: события INTERACTION_CREATE содержат interaction_id / button_data
- **Принадлежность задач spawn_background**: задача подключения теперь использует runtime.spawn_background
- **Мягкая зависимость от фреймворка**: runtime проверяет ErisPulse>=2.7.1 и подсказывает; версия логируется при запуске

### Стандартные Api-действия

```python
from ErisPulse import sdk
discord = sdk.adapter.get("discord")

result = await discord.Api.get_self_info()                # GET /users/@me
result = await discord.Api.get_user_info(user_id)         # GET /users/{id}
result = await discord.Api.get_guild_info(guild_id)       # GET /guilds/{id} (data использует guild_id / guild_name)
result = await discord.Api.get_guild_list()               # GET /users/@me/guilds
result = await discord.Api.get_channel_info(guild_id, channel_id)  # GET /channels/{id} (новая сигнатура, guild_id первый)
result = await discord.Api.get_channel_list(guild_id)     # GET /guilds/{id}/channels
result = await discord.Api.get_guild_member_info(gid, uid)
await discord.Api.delete_message(message_id)              # реестр автоматически дополняет channel_id
await discord.Api.leave_guild(guild_id)
result = await discord.Api.Using("main").get_self_info()
```

### Кнопки (keyboard / components)

```python
rows = [[{"label": "Нажать", "type": "callback", "data": "btn:1"},
         {"label": "Сайт",  "type": "link",     "data": "https://example.com"}]]
await discord.Send.To("channel", channel_id).Keyboard(rows).Text("Выберите")
# Автоматически преобразуется в components: callback → custom_id / link → url
```

---
## Поддерживаемые типы отправки сообщений

Все методы отправки используют цепочечный синтаксис, например:
```python
from ErisPulse.Core import adapter
discord = adapter.get("discord")

await discord.Send.To("group", channel_id).Text("Hello World!")
```

Поддерживаемые типы отправки:
- `.Text(text: str)`: отправить текстовое сообщение.
- `.Embed(embed: dict | list)`: отправить Embed-сообщения, одно или несколько.
- `.MergeForward(nodes, title="Объединённая история чата")`: отправить сообщение сводной пересылки (Embed: заголовок + по одному field на сообщение, ≤25 fields, value ≤1024).
- `.Image(file: bytes | str, filename: str = "image.png")`: отправить изображение, бинарные данные или URL.
- `.File(file: bytes | str, filename: str = None)`: отправить файл, бинарные данные или URL.
- `.Reply(content: str, message_id: str)`: ответ на указанное сообщение (удобный терминальный метод).
- `.Raw_ob12(message: List[Dict], **kwargs)`: отправить сообщение формата OneBot12.
- `.Raw_json(json_str: str)`: отправить произвольный JSON запроса Discord API.

### Цепочечные методы-модификаторы (комбинируются)

Цепочечные методы-модификаторы возвращают `self`, поддерживают цепочки и должны вызываться до финального метода отправки:

- `.Reply(message_id: str)`: ответ (цитирование) на указанное сообщение, устанавливает `message_reference`.
- `.At(user_id: str)`: @ указанного пользователя, преобразуется в `<@user_id>`, можно многократно.
- `.AtAll()`: @ всех, преобразуется в `@everyone`.

### Примеры цепочечных вызовов

```python
# Базовая отправка
await discord.Send.To("group", channel_id).Text("Привет")

# Ответ на сообщение
await discord.Send.To("group", channel_id).Reply(msg_id).Text("Сообщение-ответ")

# Удобный ответ (в один шаг)
await discord.Send.To("group", channel_id).Reply("Текст ответа", msg_id)

# @пользователь
await discord.Send.To("group", channel_id).At("user_id").Text("Привет")

# @ нескольких пользователей
await discord.Send.To("group", channel_id).At("user1").At("user2").Text("@ нескольких")

# @ всех
await discord.Send.To("group", channel_id).AtAll().Text("Объявление")

# Комбинированное использование
await discord.Send.To("group", channel_id).Reply(msg_id).At("user_id").Text("Составное сообщение")

# Embed-сообщение
embed = {
    "title": "Уведомление",
    "description": "Это embed-сообщение",
    "color": 5814783,
    "fields": [{"name": "Поле", "value": "Значение", "inline": True}],
}
await discord.Send.To("group", channel_id).Embed(embed)

# Отправка изображения
await discord.Send.To("group", channel_id).Image("https://example.com/image.png")
```

### Отправка ЛС

При отправке ЛС адаптер автоматически создаёт DM-канал:

```python
# Отправить ЛС
await discord.Send.To("user", user_id).Text("Содержимое ЛС")
await discord.Send.To("user", user_id).Embed(embed)
```

### Операции с сообщениями

```python
# Отозвать сообщение
await discord.Send.To("group", channel_id).Recall(msg_id)

# Формат OneBot12
ob12_msg = [
    {"type": "text", "data": {"text": "Hello "}},
    {"type": "mention", "data": {"user_id": "user_id"}},
]
await discord.Send.To("group", channel_id).Raw_ob12(ob12_msg)
```

## Возвращаемые значения методов отправки

Все методы отправки возвращают объект Task, который можно напрямую await для получения результата. Результаты следуют стандартизованной спецификации возврата адаптеров ErisPulse:

```python
{
    "status": "ok",           // статус выполнения: "ok" или "failed"
    "retcode": 0,             // код возврата (0 — успех)
    "data": {...},            // сырой ответ Discord API
    "message_id": "xxx",      // ID сообщения (при отправке)
    "message": "",            // сообщение об ошибке
    "discord_raw": {...}      // сырые данные ответа
}
```

### Описание кодов ошибок

| retcode | Описание |
|---------|------|
| 0 | Успех |
| 33001 | Сетевая ошибка (сбой соединения, таймаут и т.п.) |
| 34100 | Отказ платформы (недостаточно прав, ошибки параметров и т.п.; исходный ответ в `discord_raw`) |
| 10002 | Неподдерживаемое действие (см. спецификацию кодов ошибок в «Выравнивание по стандарту (4.4.3)») |
| 10003 | Ошибка параметра (например, нет контекста сообщения при отзыве) |

## Специфичные типы событий платформы

Перед использованием этих возможностей проверяйте `platform == "discord"`.

### Ключевые отличия

1. **Система сервер/канал**: Discord использует двухуровневую структуру Guild и Channel; каналы — базовая цель отправки сообщений
2. **События Gateway**: все события получаются через WebSocket Gateway, механизм Opcode + Dispatch
3. **Подписка Intents**: типы событий подписываются битовой маской; `MESSAGE_CONTENT` требует права Privileged
4. **Типы сегментов**: поддерживает текст, изображение, файл, видео, аудио, Embed, Sticker и другие сегменты
5. **Формат Mention**: Discord использует формат `<@user_id>` для упоминаний пользователей

### Поля расширения

Все специфичные поля помечены префиксом `discord_`:
- `discord_raw`: сырые данные события Discord
- `discord_raw_type`: имя исходного типа события (например `MESSAGE_CREATE`)
- `discord_guild_id`: ID сервера
- `discord_channel_id`: ID канала
- `discord_interaction`: данные события взаимодействия (INTERACTION_CREATE)

### Сопоставление detail_type

| Сценарий Discord | detail_type | Описание |
|---|---|---|
| Сообщение канала | `channel` | Тип расширения ErisPulse |
| ЛС | `private` | Стандартный тип OneBot12 |

### Сопоставление типов событий

| Событие Discord | OneBot12 type | detail_type | Описание |
|---|---|---|---|
| MESSAGE_CREATE | message | channel/private | Сообщение создано |
| MESSAGE_UPDATE | message | channel/private | Сообщение отредактировано (id `MESSAGE_UPDATE:исходный_id`) |
| MESSAGE_DELETE | notice | group_message_delete / private_message_delete | Сообщение удалено (id `MESSAGE_DELETE:исходный_id`) |
| MESSAGE_REACTION_ADD | notice | group_message_reaction_add | Реакция добавлена (id `MESSAGE_REACTION_ADD:исходный_id`) |
| MESSAGE_REACTION_REMOVE | notice | group_message_reaction_remove | Реакция удалена (id `MESSAGE_REACTION_REMOVE:исходный_id`) |
| GUILD_MEMBER_ADD | notice | group_member_increase | Участник вошёл |
| GUILD_MEMBER_REMOVE | notice | group_member_decrease | Участник вышел |
| GUILD_MEMBER_UPDATE | notice | group_member_update | Информация об участнике обновлена |
| GUILD_ROLE_CREATE | notice | group_role_create | Роль создана |
| GUILD_ROLE_DELETE | notice | group_role_delete | Роль удалена |
| CHANNEL_CREATE | notice | channel_create | Канал создан |
| CHANNEL_DELETE | notice | channel_delete | Канал удалён |
| INTERACTION_CREATE | notice | discord_interaction | Взаимодействие (кнопки, команды и т.п.) |

> С 4.4.3 у несоздающих событий вроде MESSAGE_UPDATE / MESSAGE_DELETE, REACTION_ADD / REMOVE
> `id` = `"ИМЯ_СОБЫТИЯ:исходный_id"`, чтобы избежать столкновения с id событий MESSAGE_CREATE и дедупликации фреймворком.

### Примеры специальных полей

```python
# Текстовое сообщение канала
{
  "type": "message",
  "detail_type": "channel",
  "user_id": "ID_отправителя",
  "user_nickname": "имя_пользователя",
  "group_id": "ID_канала",
  "message_id": "message_id",
  "self": {
    "platform": "discord",
    "user_id": "BotID",
    "account_id": "default"
  },
  "discord_raw": {...},
  "discord_raw_type": "MESSAGE_CREATE",
  "discord_guild_id": "ID_сервера",
  "discord_channel_id": "ID_канала",
  "message": [
    {"type": "text", "data": {"text": "Hello"}}
  ],
  "alt_message": "Hello"
}

# Сообщение ЛС
{
  "type": "message",
  "detail_type": "private",
  "user_id": "ID_отправителя",
  "user_nickname": "имя_пользователя",
  "message_id": "message_id",
  "discord_raw": {...},
  "discord_raw_type": "MESSAGE_CREATE",
  "discord_channel_id": "ID_DM_канала",
  "message": [
    {"type": "text", "data": {"text": "Содержимое ЛС"}}
  ],
  "alt_message": "Содержимое ЛС"
}

# Сообщение с Embed
{
  "type": "message",
  "detail_type": "channel",
  "message": [
    {"type": "discord_embed", "data": {"embed": {...}}}
  ],
  "alt_message": "[Embed-сообщение]"
}

# Сообщение с вложением
{
  "type": "message",
  "detail_type": "channel",
  "message": [
    {"type": "text", "data": {"text": "Посмотрите на это изображение"}},
    {"type": "image", "data": {"file": "URL_изображения", "url": "URL_изображения", "file_name": "image.png"}}
  ],
  "alt_message": "Посмотрите на это изображение[изображение]"
}
```

### Типы сегментов сообщения

Содержимое сообщения Discord автоматически преобразуется в соответствующие сегменты по полям `content`, `attachments` и `embeds`:

| Источник | Тип после преобразования | Описание |
|---|---|---|
| текст content | `text` | Обычный текстовый контент |
| content `<@id>` | `mention` | Упоминание пользователя |
| content `<@&id>` | `discord_role_mention` | Упоминание роли |
| content `<#id>` | `discord_channel_mention` | Упоминание канала |
| attachments (image/*) | `image` | Вложение-изображение |
| attachments (video/*) | `video` | Вложение-видео |
| attachments (audio/*) | `audio` | Вложение-аудио |
| attachments (прочее) | `file` | Вложение-файл |
| embeds | `discord_embed` | Embed-сообщение |
| sticker_items | `discord_sticker` | Стикер |

### Сегмент discord_embed

```json
{
  "type": "discord_embed",
  "data": {
    "embed": {
      "title": "Заголовок",
      "description": "Описание",
      "color": 12345,
      "fields": [...],
      "image": {"url": "..."},
      "thumbnail": {"url": "..."},
      "footer": {"text": "..."}
    }
  }
}
```

## Подключение Gateway

### Процесс подключения

1. Вызов `GET /gateway/bot` для получения URL шлюза WebSocket
2. Подключение к `wss://gateway.discord.gg/?v=10&encoding=json`
3. Получение opcode 10 HELLO: содержит `heartbeat_interval`
4. Отправка opcode 2 IDENTIFY: несёт token, intents, properties
5. Запуск цикла сердцебиения: периодическая отправка opcode 1 Heartbeat по `heartbeat_interval`
6. Получение opcode 0 Dispatch: диспетчеризация событий (`t`=имя события, `s`=номер, `d`=данные)
7. Получение opcode 11 Heartbeat ACK: подтверждение сердцебиения

### Описание Opcode

| Opcode | Название | Направление | Описание |
|--------|------|------|------|
| 0 | Dispatch | Получение | Диспетчеризация событий (с полями `t`, `s`, `d`) |
| 1 | Heartbeat | Отправка/Получение | Сердцебиение (несёт последний seq) |
| 2 | Identify | Отправка | Аутентификация |
| 6 | Resume | Отправка | Возобновление сессии |
| 7 | Reconnect | Получение | Сервер требует переподключения |
| 9 | Invalid Session | Получение | Недействительная сессия |
| 10 | Hello | Получение | Рукопожатие подключения (с heartbeat_interval) |
| 11 | Heartbeat ACK | Получение | Подтверждение сердцебиения |

### Переподключение и RESUME

- После обрыва соединения адаптер автоматически повторяет подключение
- Если есть `session_id`, сначала пробуется RESUME (opcode 6) для восстановления сессии
- RESUME несёт `token`, `session_id` и последний `seq`; пропущенные события досылаются после восстановления
- При opcode 7 (Reconnect) сохраняется состояние сессии и выполняется переподключение
- При opcode 9 (Invalid Session) и `d=false` сессия очищается и выполняется повторный IDENTIFY

### Механизм сердцебиения

- После HELLO ожидание `heartbeat_interval * random()` мс перед первым сердцебиением
- Далее сердцебиение каждые `heartbeat_interval` мс
- Сердцебиение несёт последнее значение `seq` (opcode 1, `d: seq`)
- Если после отправки сердцебиения в течение `heartbeat_interval` не приходит ACK (opcode 11), соединение считается аварийным и переподключается

## Примеры использования

### Обработка сообщений канала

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

### Обработка ЛС

```python
@message.on_message()
async def handle_private_msg(event):
    if event.get("platform") != "discord":
        return
    if not event.is_dm():
        return

    text = event.get_text()
    user_id = event.get("user_id")

    await discord.Send.To("user", user_id).Text(f"Вы сказали: {text}")
```

### Отправка Embed-сообщений

```python
embed = {
    "title": "Объявление сервера",
    "description": "Добро пожаловать в адаптер ErisPulse Discord",
    "color": 3447003,
    "fields": [
        {"name": "Версия", "value": "4.4.3", "inline": True},
        {"name": "Фреймворк", "value": "ErisPulse", "inline": True},
    ],
    "footer": {"text": "Powered by ErisPulse"},
    "timestamp": "2025-01-01T00:00:00.000Z",
}
await discord.Send.To("group", channel_id).Embed(embed)
```

### Использование специфичных методов Discord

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
            f"Получено Embed: {len(embeds)}"
        )
```

### Обработка событий взаимодействия

С 4.4.3 INTERACTION_CREATE диспетчеризуется как `notice` / `discord_interaction`:

```python
from ErisPulse.Core.Event import notice

@notice.on_notice()
async def handle_interaction(event):
    if event.get("platform") != "discord":
        return
    if event.get("detail_type") != "discord_interaction":
        return

    interaction = event.get_interaction_data()  # эквивалентно event["discord_interaction"]
    if interaction.get("type") == 3:  # MESSAGE_COMPONENT
        await event.reply("Кнопка нажата!")
```
