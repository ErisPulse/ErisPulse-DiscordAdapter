import asyncio
import base64
import json
import logging
import os
import random
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple, Union
from urllib.parse import unquote, urlparse
from urllib.request import url2pathname

from ErisPulse.Core import client
from ErisPulse.Core.Bases.adapter import BaseAdapter
from ErisPulse.Core.Bases.websocket import WSMessage
from ErisPulse.Core.Bases import BotAccountConfig
from ErisPulse.Core.Event import register_event_mixin, unregister_platform_event_methods
from ErisPulse.Core.i18n import i18n

from .Converter import DiscordConverter


# 常见媒体格式的魔数前缀
_MEDIA_MAGIC_PREFIXES = (
    b"\x89PNG\r\n\x1a\n",
    b"\xff\xd8\xff",
    b"GIF87a",
    b"GIF89a",
    b"OggS",
    b"fLaC",
    b"ID3",
    b"RIFF",
    b"%PDF",
    b"PK\x03\x04",
    b"\x1a\x45\xdf\xa3",
)


def _looks_like_media_bytes(data: bytes) -> bool:
    """按魔数判断 bytes 是否为常见媒体/文件格式"""
    if any(data.startswith(prefix) for prefix in _MEDIA_MAGIC_PREFIXES):
        return True
    if len(data) > 12 and data[4:8] == b"ftyp":
        return True
    return len(data) > 2 and data[0] == 0xFF and data[1] & 0xE0 == 0xE0


def _decode_base64_media(value: str) -> Optional[bytes]:
    """标准 base64 字符串解码为 bytes（解码结果须通过魔数校验）；不满足返回 None"""
    if not value or value.strip() != value:
        return None
    try:
        decoded = base64.b64decode(value, validate=True)
    except Exception:
        return None
    return decoded if _looks_like_media_bytes(decoded) else None


def _decode_data_uri(value: str) -> Optional[bytes]:
    """data: URI 解码为 bytes；格式不合法或解码失败返回 None"""
    head, sep, payload = value.partition(",")
    if not sep or not head.startswith("data:"):
        return None
    if head.endswith(";base64"):
        try:
            return base64.b64decode(payload, validate=True)
        except Exception:
            return None
    return unquote(payload).encode("utf-8")


def _file_url_to_path(value: str) -> str:
    """file:// URL 剥前缀并转换为本地路径；其余字符串原样返回"""
    if value.startswith("file://"):
        return url2pathname(urlparse(value).path)
    return value


def _url_basename(url: str) -> Optional[str]:
    """URL path 末段作为文件名（unquote，天然剥去 query）；为空返回 None"""
    name = os.path.basename(unquote(urlparse(url).path))
    return name or None


def _forward_node_text(node: Dict) -> str:
    """提取合并转发节点 content 中全部 text 段文本（段间直接连接）"""
    data = node.get("data") or {}
    return "".join(
        str(seg.get("data", {}).get("text") or "")
        for seg in (data.get("content") or [])
        if isinstance(seg, dict) and seg.get("type") == "text"
    )


def _forward_nodes_plain(nodes, separator: str = "\n") -> str:
    """合并转发节点降级纯文本：每条「昵称: 正文」"""
    lines = []
    for node in nodes if isinstance(nodes, list) else [nodes]:
        if not isinstance(node, dict):
            continue
        data = node.get("data") or {}
        nickname = str(data.get("nickname") or "").strip()
        text = _forward_node_text(node).strip()
        if nickname and text:
            lines.append(f"{nickname}: {text}")
        elif text:
            lines.append(text)
    return separator.join(lines)


def _build_forward_discord_embed(
    nodes, title: str = "合并聊天记录", max_fields: int = 25
):
    """渲染合并转发为 Discord Embed（title + 每条消息一个 field）

    Discord 限制：field name ≤256、value ≤1024、单 embed 最多 25 个 field
    """
    fields = []
    remaining = 0
    for node in nodes if isinstance(nodes, list) else [nodes]:
        if not isinstance(node, dict):
            continue
        data = node.get("data") or {}
        nickname = str(data.get("nickname") or "").strip() or " "
        text = _forward_node_text(node).strip()
        if not text:
            continue
        if len(fields) >= max_fields:
            remaining += 1
            continue
        fields.append({
            "name": nickname[:256],
            "value": text[:1024],
            "inline": False,
        })
    if not fields:
        return None
    if remaining:
        fields.append({
            "name": "…",
            "value": f"还有 {remaining} 条消息未展示",
            "inline": False,
        })
    return {"title": title[:256], "fields": fields}

try:
    from ErisPulse.runtime.tasks import spawn_background
except ImportError:  # pragma: no cover
    spawn_background = None

__version__ = "4.4.9"

# 软依赖的框架最低版本（运行时检测，仅提示不强制）
MIN_FRAMEWORK_VERSION = (2, 7, 1)

# Gateway Intents
INTENT_GUILDS = 1 << 0
INTENT_GUILD_MEMBERS = 1 << 1
INTENT_GUILD_MESSAGES = 1 << 9
INTENT_MESSAGE_CONTENT = 1 << 15
DEFAULT_INTENTS = (
    INTENT_GUILDS | INTENT_GUILD_MESSAGES | INTENT_MESSAGE_CONTENT
)  # 33281

# Discord Gateway Opcodes
OP_DISPATCH = 0
OP_HEARTBEAT = 1
OP_IDENTIFY = 2
OP_RESUME = 6
OP_RECONNECT = 7
OP_INVALID_SESSION = 9
OP_HELLO = 10
OP_HEARTBEAT_ACK = 11

API_BASE = "https://discord.com/api/v10"

# OneBot12 标准动作名：Discord REST 无对应资源登记/分片接口（调用时返回 retcode=10002）
UNSUPPORTED_STANDARD_ACTIONS = frozenset(
    {
        "upload_file",
        "get_file",
        "upload_file_fragmented",
        "upload_file_fragmented_prepare",
        "upload_file_fragmented_transfer",
        "upload_file_fragmented_finish",
        "get_file_fragmented",
        "get_file_fragmented_prepare",
        "get_file_fragmented_transfer",
    }
)


# Gateway Intents 选项（面板多选展示，value 为位序号）
INTENT_OPTIONS = [
    {"label": "0 GUILDS 频道基础", "value": 0},
    {"label": "1 GUILD_MEMBERS 频道成员 ⚠特权", "value": 1},
    {"label": "2 GUILD_MODERATION 审核日志", "value": 2},
    {"label": "3 GUILD_EMOJIS_AND_STICKERS 表情与贴纸", "value": 3},
    {"label": "4 GUILD_INTEGRATIONS 集成", "value": 4},
    {"label": "5 GUILD_WEBHOOKS Webhook", "value": 5},
    {"label": "6 GUILD_INVITES 邀请", "value": 6},
    {"label": "7 GUILD_VOICE_STATES 语音状态", "value": 7},
    {"label": "8 GUILD_PRESENCES 成员状态 ⚠特权", "value": 8},
    {"label": "9 GUILD_MESSAGES 频道消息", "value": 9},
    {"label": "10 GUILD_MESSAGE_REACTIONS 消息表态", "value": 10},
    {"label": "11 GUILD_MESSAGE_TYPING 正在输入", "value": 11},
    {"label": "12 DIRECT_MESSAGES 私信", "value": 12},
    {"label": "13 DIRECT_MESSAGE_REACTIONS 私信表态", "value": 13},
    {"label": "14 DIRECT_MESSAGE_TYPING 私信输入", "value": 14},
    {"label": "15 MESSAGE_CONTENT 消息内容 ⚠特权", "value": 15},
    {"label": "16 GUILD_SCHEDULED_EVENTS 日程事件", "value": 16},
    {"label": "20 GUILD_AUTO_MODERATION_CONFIGURATION 自动审核配置", "value": 20},
    {"label": "21 GUILD_AUTO_MODERATION_EXECUTION 自动审核执行", "value": 21},
]


@dataclass
class DiscordAccountConfig(BotAccountConfig):
    token: str = field(
        default="",
        metadata={
            "description": {"i18n": "discord.token", "default": "Discord Bot Token"},
            "required": True,
            "secret": True,
            "ui": {
                "widget": "password",
                "group": "basic",
                "order": 2,
                "placeholder": {"i18n": "discord.token.ph", "default": "请输入 Discord Bot Token"},
            },
        },
    )
    intents: int = field(
        default=DEFAULT_INTENTS,
        metadata={
            "description": {
                "i18n": "discord.intents",
                "default": "Gateway Intents（默认 GUILDS|GUILD_MESSAGES|MESSAGE_CONTENT = 33281；"
                "带 ⚠ 的需在开发者后台开启特权意图）",
            },
            "required": False,
            "ui": {
                "widget": "multiselect",
                "value_type": "mask",
                "group": "advanced",
                "order": 3,
                "options": INTENT_OPTIONS,
            },
        },
    )


DiscordAccountConfig._schema_meta = {
    "group_labels": {
        "basic": {"i18n": "discord.group.basic", "default": "基本设置"},
        "advanced": {"i18n": "discord.group.advanced", "default": "高级设置"},
    }
}  # type: ignore[attr-defined]


class DiscordEventMixin:
    """Discord 平台事件扩展方法"""

    def get_channel_id(self) -> str:
        return self.get("discord_channel_id", "")

    def get_guild_id(self) -> str:
        return self.get("discord_guild_id", "")

    def get_username(self) -> str:
        return self.get("user_nickname", "")

    def get_global_name(self) -> str:
        raw = self.get("discord_raw", {})
        author = raw.get("author", {}) or raw.get("user", {})
        return author.get("global_name", "") or author.get("username", "")

    def is_dm(self) -> bool:
        return self.get("detail_type") == "private"

    def get_embeds(self) -> list:
        embeds = []
        for seg in self.get("message", []):
            if seg.get("type") == "discord_embed":
                embed = seg.get("data", {}).get("embed")
                if embed:
                    embeds.append(embed)
        return embeds

    def get_attachments(self) -> list:
        result = []
        for seg in self.get("message", []):
            if seg.get("type") in ("image", "file", "video", "audio"):
                result.append(seg.get("data", {}))
        return result

    def get_interaction_data(self) -> dict:
        return self.get("discord_interaction", {})


register_event_mixin("discord", DiscordEventMixin)


class DiscordAdapter(BaseAdapter):
    """Discord 适配器，支持多账户 Gateway WebSocket + REST API"""

    min_sdk_version = "2.12.1"

    AccountConfigClass = DiscordAccountConfig

    # ==================== 连接与请求行为参数（集中定义） ====================
    # 指数退避上限（秒）：_reconnect_delay 的基数封顶值（基数为 default_retry_interval）
    RECONNECT_MAX_DELAY = 60.0
    # 退避抖动比例：_reconnect_delay 在基数上叠加 [0, 基数*比例) 的随机量
    RECONNECT_JITTER_RATIO = 0.3
    # 连续失败阈值：_connect_account 达到该次数后转入冷却等待
    RECONNECT_COOLDOWN_AFTER = 8
    # 冷却时长（秒）：_reconnect_delay 达阈值时返回；冷却结束后计数归零重新试探
    RECONNECT_COOLDOWN_DELAY = 300.0
    # 会话稳定阈值（秒）：_connect_account 会话持续超过该值后重置退避计数
    STABLE_SESSION_SECONDS = 60.0
    # HELLO 等待超时（秒）：_wait_hello；超时抛 ConnectionError 进入退避重连
    HELLO_WAIT_TIMEOUT = 10.0
    # 接收空闲超时（秒）：_listen；期间无任何数据判定半开连接并触发重连
    RECV_IDLE_TIMEOUT = 90.0
    # 无效会话关闭前等待（秒）：_handle_gateway_message OP_INVALID_SESSION 分支
    INVALID_SESSION_CLOSE_DELAY = 2.0
    # 429 重试次数上限：call_api / _send_with_attachments
    RATE_LIMIT_MAX_RETRIES = 3
    # 429 单次等待上限（秒）：retry_after / Retry-After 的钳制值
    RATE_LIMIT_MAX_WAIT = 60.0
    # 429 默认等待（秒）：响应未提供 retry_after / Retry-After 时的兜底值
    RATE_LIMIT_DEFAULT_WAIT = 1.0
    # 附件上传请求超时（秒）：_send_with_attachments
    UPLOAD_TIMEOUT = 300.0
    # REST 请求超时（秒）：call_api
    default_timeout = 30
    # 重连退避基数（秒）：_reconnect_delay
    default_retry_interval = 5

    # ==================== Api DSL ====================

    class Api(BaseAdapter.Api):
        """Discord 标准 API 动作实现（ApiDSL）

        {!--< tips >!--}
        1. get_self_info → GET /users/@me
        2. get_user_info → GET /users/{id}
        3. get_guild_info → GET /guilds/{id}?with_counts=true
        4. get_guild_list → GET /users/@me/guilds
        5. get_channel_info → GET /channels/{id}；get_channel_list → GET /guilds/{id}/channels
        6. delete_message → DELETE /channels/{ch}/messages/{mid}（登记表补全 channel_id）
        7. leave_guild → DELETE /users/@me/guilds/{gid}
        {!--< /tips >!--}
        """

        async def get_self_info(self) -> dict:
            r = await self._adapter.call_api("/users/@me", _account_id=self._account_id)
            if r.get("status") != "ok":
                return r
            u = r.get("data") or {}
            r["data"] = {
                "user_id": str(u.get("id", "")),
                "user_name": u.get("username", ""),
                "user_displayname": u.get("global_name") or u.get("username", ""),
                "bot": bool(u.get("bot", False)),
            }
            return r

        async def get_user_info(self, user_id: str) -> dict:
            """获取用户信息；Discord 不提供备注，user_remark 固定为空字符串。
            :param user_id: [str] 用户 ID。
            :return: [dict] 标准 API 响应，失败响应原样返回。
            """
            r = await self._adapter.call_api(
                f"/users/{user_id}", _account_id=self._account_id
            )
            if r.get("status") != "ok":
                return r
            u = r.get("data") or {}
            r["data"] = {
                "user_id": str(u.get("id", user_id)),
                "user_name": u.get("username", ""),
                "user_displayname": u.get("global_name") or u.get("username", ""),
                "user_remark": "",
                "bot": bool(u.get("bot", False)),
            }
            return r

        async def get_guild_info(self, guild_id: str) -> dict:
            r = await self._adapter.call_api(
                f"/guilds/{guild_id}", _account_id=self._account_id,
                method="GET", with_counts="true",
            )
            if r.get("status") != "ok":
                return r
            g = r.get("data") or {}
            member_count = g.get("approximate_member_count", 0)
            r["data"] = {
                "guild_id": str(g.get("id", guild_id)),
                "guild_name": g.get("name", ""),
                "guild_member_count": member_count,
                # 旧字段保留，避免破坏已有调用方
                "group_id": str(g.get("id", guild_id)),
                "group_name": g.get("name", ""),
                "group_member_count": member_count,
            }
            return r

        async def get_guild_list(self) -> dict:
            r = await self._adapter.call_api(
                "/users/@me/guilds", _account_id=self._account_id
            )
            if r.get("status") != "ok":
                return r
            items = r.get("data") or []
            r["data"] = [
                {
                    "guild_id": str(g.get("id", "")),
                    "guild_name": g.get("name", ""),
                    # 旧字段保留，避免破坏已有调用方
                    "group_id": str(g.get("id", "")),
                    "group_name": g.get("name", ""),
                }
                for g in items
                if isinstance(g, dict)
            ]
            return r

        async def get_channel_info(self, guild_id: Optional[str] = None, channel_id: Optional[str] = None) -> dict:
            # 兼容旧签名 get_channel_info(channel_id)：只传一个位置参数时视为 channel_id
            if channel_id is None:
                guild_id, channel_id = None, guild_id
            r = await self._adapter.call_api(
                f"/channels/{channel_id}", _account_id=self._account_id
            )
            if r.get("status") != "ok":
                return r
            c = r.get("data") or {}
            r["data"] = {
                "channel_id": str(c.get("id", channel_id)),
                "channel_name": c.get("name", ""),
                "guild_id": str(c.get("guild_id", "")),
            }
            return r

        async def get_channel_list(self, guild_id: str, *, joined_only: bool = False) -> dict:
            r = await self._adapter.call_api(
                f"/guilds/{guild_id}/channels", _account_id=self._account_id
            )
            if r.get("status") != "ok":
                return r
            items = r.get("data") or []
            r["data"] = [
                {"channel_id": str(c.get("id", "")), "channel_name": c.get("name", "")}
                for c in items
                if isinstance(c, dict)
            ]
            return r

        async def get_guild_member_info(self, guild_id: str, user_id: str) -> dict:
            r = await self._adapter.call_api(
                f"/guilds/{guild_id}/members/{user_id}", _account_id=self._account_id
            )
            if r.get("status") != "ok":
                return r
            m = r.get("data") or {}
            u = m.get("user", {}) or {}
            r["data"] = {
                "user_id": str(u.get("id", user_id)),
                "user_name": u.get("username", ""),
                "user_displayname": m.get("nick") or u.get("global_name") or u.get("username", ""),
                "discord_roles": [str(x) for x in m.get("roles", [])],
            }
            return r

        async def delete_message(self, message_id: str) -> dict:
            return await self._adapter._delete_message_by_id(str(message_id), account_id=self._account_id)

        async def leave_guild(self, guild_id: str) -> dict:
            return await self._adapter.call_api(
                f"/users/@me/guilds/{guild_id}", _account_id=self._account_id,
                method="DELETE",
            )

        async def get_guild_member_list(self, guild_id: str) -> dict:
            return self._adapter.make_error(retcode=10002, message="Discord 暂不支持获取频道成员列表")

        async def set_guild_name(self, guild_id: str, guild_name: str) -> dict:
            return self._adapter.make_error(retcode=10002, message="Discord 暂不支持修改频道名称")

        async def get_channel_member_info(self, guild_id: str, channel_id: str, user_id: str) -> dict:
            return self._adapter.make_error(retcode=10002, message="Discord 暂不支持获取频道成员信息")

        async def get_channel_member_list(self, guild_id: str, channel_id: str) -> dict:
            return self._adapter.make_error(retcode=10002, message="Discord 暂不支持获取频道成员列表")

        async def leave_channel(self, guild_id: str, channel_id: str) -> dict:
            return self._adapter.make_error(retcode=10002, message="Discord 暂不支持退出频道")

        async def get_status(self) -> dict:
            ad = self._adapter
            bots = []
            for name, state in ad._runtime_state.items():
                bots.append({
                    "self": {"platform": ad.platform, "user_id": state.get("bot_id", ""), "account_id": name},
                    "online": bool(state.get("ws") is not None),
                })
            return ad.make_response(data={"good": any(b["online"] for b in bots), "bots": bots})

        async def get_version(self) -> dict:
            from . import __version__

            return self._adapter.make_response(
                data={"impl": "ErisPulse-DiscordAdapter", "version": __version__, "onebot_version": "12"}
            )

        async def get_supported_actions(self) -> dict:
            actions = {
                "get_self_info", "get_user_info", "get_guild_info", "get_guild_list",
                "get_channel_info", "get_channel_list", "get_guild_member_info",
                "delete_message", "leave_guild", "get_status", "get_version",
                "get_supported_actions",
            }
            return self._adapter.make_response(data=sorted(actions))

    class Send(BaseAdapter.Send):
        def __init__(self, adapter, target_type=None, target_id=None, account_id=None):
            super().__init__(adapter, target_type, target_id, account_id)

        def Text(self, text: str):
            return self.Raw_ob12([{"type": "text", "data": {"text": text}}])

        def Embed(self, embeds: Union[dict, list]):
            if isinstance(embeds, dict):
                return self.Raw_ob12(
                    [
                        {"type": "discord_embed", "data": {"embed": embeds}},
                    ]
                )
            else:
                return self.Raw_ob12(
                    [{"type": "discord_embed", "data": {"embed": e}} for e in embeds]
                )

        def MergeForward(self, nodes, title: str = "合并聊天记录"):
            """发送合并转发消息（Discord Embed：标题 + 每条消息一个 field）

            :param nodes: go-cqhttp 扩展的 OneBot v11 合并转发节点数组（或单节点 dict）
            :param title: Embed 标题
            :return: asyncio.Task
            """
            if isinstance(nodes, dict):
                nodes = [nodes]
            return asyncio.create_task(
                self._do_send_merge_forward(
                    [n for n in nodes if isinstance(n, dict)], title
                )
            )

        async def _do_send_merge_forward(self, nodes, title: str = "合并聊天记录"):
            embed = _build_forward_discord_embed(nodes, title)
            if not embed:
                return self._adapter.make_error(
                    retcode=10006, message="MergeForward: 节点无有效文本内容"
                )
            ctx = self.send_context
            return await self._adapter._send_segments(
                ctx.get("account_id"),
                ctx["target_type"],
                ctx["target_id"],
                [{"type": "discord_embed", "data": {"embed": embed}}],
            )

        def Image(
            self,
            file: Union[str, bytes],
            filename: str = "image.png",
            caption: str = "",
        ):
            if isinstance(file, bytes):
                return self.Raw_ob12(
                    [
                        {
                            "type": "image",
                            "data": {"file": file, "file_name": filename},
                        },
                    ]
                )
            else:
                embed: dict = {"image": {"url": file}}
                if caption:
                    embed["description"] = caption
                return self.Embed(embed)

        def File(self, file: Union[str, bytes], filename: str = ""):
            data = {"file": file}
            if filename:
                data["file_name"] = filename
            return self.Raw_ob12([{"type": "file", "data": data}])

        def Reply(
            self,
            content: Union[str, list, None] = None,
            message_id: Union[str, int, None] = None,
        ):
            """
            回复消息。支持两种调用方式：
            - Reply(message_id): 链式修饰，返回 self
            - Reply(content, message_id): 一步发送回复
            """
            # 链式修饰模式：Reply(message_id)
            if content is not None and message_id is None:
                self._reply_message_id = content
                return self

            # 终端发送模式：Reply(content, message_id)
            if isinstance(content, str):
                content = [{"type": "text", "data": {"text": content}}]

            ctx = self.send_context

            async def _send():
                segments = self._apply_modifiers(content)
                return await self._adapter._send_segments(
                    ctx.get("account_id"),
                    ctx["target_type"],
                    ctx["target_id"],
                    segments,
                    reply_message_id=message_id,
                )

            return asyncio.create_task(_send())

        def Recall(self, message_id: Union[str, int]):
            ctx = self.send_context

            async def _send():
                channel_id = await self._adapter._resolve_target_channel(
                    ctx.get("account_id"), ctx["target_type"], ctx["target_id"]
                )
                return await self._adapter.call_api(
                    endpoint=f"/channels/{channel_id}/messages/{message_id}",
                    _account_id=ctx.get("account_id"),
                    method="DELETE",
                )

            return asyncio.create_task(_send())

        _keyboard_rows = None

        def Raw_ob12(self, message: Union[Dict, List[Dict]], **kwargs):
            if isinstance(message, dict):
                message = [message]

            # Keyboard() 修饰器暂存的通用 rows → 标准 keyboard 段
            if self._keyboard_rows is not None:
                message = list(message) + [
                    {"type": "keyboard", "data": {"rows": self._keyboard_rows}}
                ]
                self._keyboard_rows = None

            # node 段解析：纯 node 列表自动路由合并转发 Embed；混合列表降级为纯文本
            if message and all(
                isinstance(seg, dict) and seg.get("type") == "node" for seg in message
            ):
                return asyncio.create_task(
                    self._do_send_merge_forward([seg for seg in message])
                )
            message = [
                {"type": "text", "data": {"text": _forward_nodes_plain(seg)}}
                if isinstance(seg, dict) and seg.get("type") == "node"
                else seg
                for seg in message
            ]

            ctx = self.send_context

            async def _send():
                segments = self._apply_modifiers(message)
                return await self._adapter._send_segments(
                    ctx.get("account_id"),
                    ctx["target_type"],
                    ctx["target_id"],
                    segments,
                )

            return asyncio.create_task(_send())

        def Keyboard(self, rows):
            """
            附加按钮/组件（跨平台交互组件标准）

            :param rows: 通用标准结构 [[{"label": "..", "type": "callback|link", "data": ".."}]]
            :return: Send 实例，支持链式调用

            :example:
            >>> rows = [[{"label": "点击", "type": "callback", "data": "btn:1"}]]
            >>> await discord.Send.To("channel", cid).Keyboard(rows).Text("请选择")
            """
            self._keyboard_rows = rows
            return self

        def Raw_json(self, json_str: str):
            data = json.loads(json_str)

            ctx = self.send_context

            async def _send():
                channel_id = await self._adapter._resolve_target_channel(
                    ctx.get("account_id"), ctx["target_type"], ctx["target_id"]
                )
                endpoint = data.pop("endpoint", f"/channels/{channel_id}/messages")
                return await self._adapter.call_api(
                    endpoint=endpoint,
                    _account_id=ctx.get("account_id"),
                    method="POST",
                    _json=data,
                )

            return asyncio.create_task(_send())

    # ==================== 适配器初始化 ====================

    def __init__(self, sdk_ref=None):
        super().__init__(sdk_ref)
        self._runtime_state: Dict[str, dict] = {}
        self._converters: Dict[str, DiscordConverter] = {}
        self._connect_tasks: Dict[str, asyncio.Task] = {}
        self._dm_channels: Dict[str, str] = {}
        self._message_targets: Dict[str, str] = {}
        self._running = False
        self._register_i18n()
        self._check_framework_version()
        self._get_logger().info(f"DiscordAdapter v{__version__} 已加载")

    @staticmethod
    def _parse_version(version_str: str) -> tuple:
        """解析版本号为可比较的三元组（忽略 dev/预发布后缀，如 2.8.0-dev.3 → (2, 8, 0)）"""
        parts = []
        for piece in str(version_str).split("."):
            digits = "".join(ch for ch in piece if ch.isdigit())
            parts.append(int(digits) if digits else 0)
        while len(parts) < 3:
            parts.append(0)
        return tuple(parts[:3])

    def _check_framework_version(self):
        """软依赖检测：框架版本过低时打警告（不阻断加载）"""
        try:
            from importlib.metadata import version as _pkg_version

            raw = _pkg_version("ErisPulse")
        except Exception as e:
            # 框架版本不可读（源码运行/未安装元数据）时跳过检测
            self._get_logger().debug(f"框架版本检测跳过(无法读取版本): {e}")
            return
        try:
            if self._parse_version(raw) < MIN_FRAMEWORK_VERSION:
                self._get_logger().warning(
                    f"当前 ErisPulse 版本 {raw} 过低：DiscordAdapter v{__version__} 需要 >= "
                    f"{'.'.join(map(str, MIN_FRAMEWORK_VERSION))}"
                    "（BaseConverter / Api DSL / spawn_background 等特性），"
                    "部分功能可能不可用，建议升级框架"
                )
        except Exception as e:
            # 版本号解析失败不阻断加载
            self._get_logger().debug(f"框架版本解析失败(跳过比较): {raw!r}: {e}")

    def _register_i18n(self):
        """注册配置字段与日志消息的 i18n 翻译"""
        try:
            from ErisPulse.runtime.config_schema import register_config_i18n
            register_config_i18n(DiscordAccountConfig, "zh-CN", domain="discord")
            register_config_i18n(DiscordAccountConfig, "en", {
                "discord.token": "Discord Bot Token",
                "discord.token.ph": "Enter your Discord Bot Token",
                "discord.intents": "Gateway Intents bitmask (default GUILDS|GUILD_MESSAGES|MESSAGE_CONTENT = 33281)",
                "discord.group.basic": "Basic",
                "discord.group.advanced": "Advanced",
            }, domain="discord")
        except Exception as e:
            # 配置字段 i18n 注册失败时面板文案走兜底（软降级）
            self._get_logger().debug(f"配置字段 i18n 注册失败(使用兜底文案): {e}")

        zh_CN = {
            "discord.no_config_create_default": "未找到配置文件，创建默认账户配置",
            "discord.save_default_failed": "保存默认账户配置失败: {error}",
            "discord.missing_token": "Bot {name} 缺少token配置，已跳过",
            "discord.accounts_loaded": "Discord适配器初始化完成，共加载 {count} 个机器人",
            "discord.api_request": "账户 {name} API {method} {endpoint} → {status}",
            "discord.api_call_failed": "账户 {name} 调用 Discord API 失败: {error}",
            "discord.api_error": "API调用失败: {error}",
            "discord.rate_limited": "账户 {name} API 限流(429)，{seconds}秒后重试（第 {attempt} 次）",
            "discord.dm_create_failed": "创建 DM 频道失败，回退到原始 ID: {id}",
            "discord.upload_failed": "账户 {name} 上传附件失败: {error}",
            "discord.upload_error": "附件上传失败: {error}",
            "discord.account_starting": "启动 Discord 账户: {name}",
            "discord.adapter_started": "Discord适配器启动完成，共 {count} 个机器人",
            "discord.gateway_url_failed": "获取 Gateway URL 失败: {message}",
            "discord.ws_connected": "账户 {name} Gateway WebSocket 已连接",
            "discord.no_hello": "未收到 HELLO 消息",
            "discord.hello_timeout": "等待 HELLO 消息超时（{seconds}秒）",
            "discord.recv_idle_timeout": "账户 {name} {seconds}秒内未收到任何数据，判定连接半开，触发重连",
            "discord.hello_mismatch": "期望 HELLO(op=10)，收到 op={op}",
            "discord.reconnect_wait": "账户 {name} {seconds}秒后重连...",
            "discord.connect_error": "账户 {name} 连接异常: {error}",
            "discord.identify_sent": "账户 {name} 已发送 IDENTIFY",
            "discord.resume_sent": "账户 {name} 已发送 RESUME (session={session}, seq={seq})",
            "discord.heartbeat_sent": "账户 {name} 发送心跳 (seq={seq})",
            "discord.heartbeat_unacked": "账户 {name} 心跳未确认，准备重连",
            "discord.heartbeat_error": "账户 {name} 心跳异常: {error}",
            "discord.binary_received": "账户 {name} 收到二进制数据",
            "discord.close_received": "账户 {name} 收到 CLOSE 帧",
            "discord.error_frame": "账户 {name} 收到 ERROR 帧",
            "discord.listen_error": "账户 {name} 监听异常: {error}",
            "discord.json_parse_failed": "账户 {name} JSON 解析失败: {data}",
            "discord.resume_success": "账户 {name} RESUME 成功",
            "discord.heartbeat_acked": "账户 {name} 收到心跳确认",
            "discord.server_heartbeat_request": "账户 {name} 服务器请求心跳",
            "discord.server_reconnect": "账户 {name} 服务器要求重连",
            "discord.invalid_session": "账户 {name} 无效会话 (可恢复: {resumable})",
            "discord.unknown_op": "账户 {name} 收到未知 op={op}",
            "discord.ready": "账户 {name} 已就绪 (bot_id: {bot_id}, session: {session})",
            "discord.ws_close_failed": "关闭账户 {name} WebSocket 失败: {error}",
            "discord.adapter_shutdown": "Discord适配器已关闭",
        }
        en = {
            "discord.no_config_create_default": "No config found, creating default account config",
            "discord.save_default_failed": "Failed to save default account config: {error}",
            "discord.missing_token": "Bot {name} missing token config, skipped",
            "discord.accounts_loaded": "Discord adapter initialized, loaded {count} bot(s)",
            "discord.api_request": "Account {name} API {method} {endpoint} → {status}",
            "discord.api_call_failed": "Account {name} Discord API call failed: {error}",
            "discord.api_error": "API call failed: {error}",
            "discord.rate_limited": "Account {name} API rate limited (429), retrying in {seconds}s (attempt {attempt})",
            "discord.dm_create_failed": "Failed to create DM channel, falling back to original ID: {id}",
            "discord.upload_failed": "Account {name} upload attachment failed: {error}",
            "discord.upload_error": "Attachment upload failed: {error}",
            "discord.account_starting": "Starting Discord account: {name}",
            "discord.adapter_started": "Discord adapter started, {count} bot(s) total",
            "discord.gateway_url_failed": "Failed to get Gateway URL: {message}",
            "discord.ws_connected": "Account {name} Gateway WebSocket connected",
            "discord.no_hello": "Did not receive HELLO message",
            "discord.hello_timeout": "Timed out waiting for HELLO message ({seconds}s)",
            "discord.recv_idle_timeout": "Account {name} received no data for {seconds}s, treating connection as half-open, reconnecting",
            "discord.hello_mismatch": "Expected HELLO (op=10), got op={op}",
            "discord.reconnect_wait": "Account {name} reconnecting in {seconds}s...",
            "discord.connect_error": "Account {name} connection error: {error}",
            "discord.identify_sent": "Account {name} sent IDENTIFY",
            "discord.resume_sent": "Account {name} sent RESUME (session={session}, seq={seq})",
            "discord.heartbeat_sent": "Account {name} sent heartbeat (seq={seq})",
            "discord.heartbeat_unacked": "Account {name} heartbeat not acknowledged, reconnecting",
            "discord.heartbeat_error": "Account {name} heartbeat error: {error}",
            "discord.binary_received": "Account {name} received binary data",
            "discord.close_received": "Account {name} received CLOSE frame",
            "discord.error_frame": "Account {name} received ERROR frame",
            "discord.listen_error": "Account {name} listen error: {error}",
            "discord.json_parse_failed": "Account {name} JSON parse failed: {data}",
            "discord.resume_success": "Account {name} RESUME success",
            "discord.heartbeat_acked": "Account {name} received heartbeat ack",
            "discord.server_heartbeat_request": "Account {name} server requested heartbeat",
            "discord.server_reconnect": "Account {name} server requested reconnect",
            "discord.invalid_session": "Account {name} invalid session (resumable: {resumable})",
            "discord.unknown_op": "Account {name} received unknown op={op}",
            "discord.ready": "Account {name} ready (bot_id: {bot_id}, session: {session})",
            "discord.ws_close_failed": "Failed to close account {name} WebSocket: {error}",
            "discord.adapter_shutdown": "Discord adapter shut down",
        }
        try:
            i18n.register("zh-CN", zh_CN, domain="discord")
            i18n.register("en", en, domain="discord")
        except Exception as e:
            # i18n 注册失败时文案走 i18n.t 的 default 兜底（软降级）
            self._get_logger().debug(f"i18n zh-CN/en 注册失败(使用兜底文案): {e}")

    def _get_config_key(self) -> str:
        return "DiscordAdapter"

    # 账户加载使用框架默认实现（AccountConfigClass 模板 + 校验）；
    # 空 token 账户在 start() 中跳过。

    # ==================== REST API ====================

    @staticmethod
    def _build_discord_components(rows) -> Optional[list]:
        """通用 keyboard rows → Discord components（action row + buttons）

        按钮映射：callback → style:1 + custom_id；link → style:5 + url
        """
        if not rows:
            return None
        components = []
        try:
            for row in rows:
                buttons = []
                for b in row or []:
                    if not isinstance(b, dict):
                        continue
                    label = b.get("label", "")
                    if b.get("type") == "link":
                        buttons.append({
                            "type": 2, "style": 5, "label": label,
                            "url": b.get("data", ""),
                        })
                    else:
                        buttons.append({
                            "type": 2, "style": 1, "label": label,
                            "custom_id": b.get("data", ""),
                        })
                if buttons:
                    components.append({"type": 1, "components": buttons})
        except (TypeError, AttributeError):
            return None
        return components or None

    def _register_outbound_message(self, result: dict, channel_id: str):
        """登记出站消息 message_id → channel_id（供 delete_message 使用）"""
        if isinstance(result, dict) and result.get("status") == "ok" and result.get("message_id"):
            self._message_targets[result["message_id"]] = str(channel_id)
            while len(self._message_targets) > 800:
                self._message_targets.pop(next(iter(self._message_targets)), None)

    def _store_event_msg_id(self, event: dict, channel_id: str):
        """登记入站消息 message_id → channel_id"""
        msg_id = str(event.get("message_id", ""))
        if msg_id and channel_id:
            self._message_targets[msg_id] = str(channel_id)
            while len(self._message_targets) > 800:
                self._message_targets.pop(next(iter(self._message_targets)), None)

    async def _delete_message_by_id(self, message_id: str, account_id: Optional[str] = None) -> dict:
        """按消息登记表撤回消息（Discord 需要 channel_id + message_id）"""
        channel_id = self._message_targets.get(message_id)
        if not channel_id:
            return self.make_error(retcode=10003, message=f"未找到消息 {message_id} 的目标上下文，无法撤回")
        return await self.call_api(
            f"/channels/{channel_id}/messages/{message_id}",
            _account_id=account_id, method="DELETE",
        )

    def _rate_limit_wait(self, resp, raw_response) -> float:
        """解析 429 响应的退避等待秒数

        优先读响应体 ``retry_after``（秒），其次读 ``Retry-After`` 响应头（秒）；
        均缺失或非法时用 ``RATE_LIMIT_DEFAULT_WAIT``，结果钳制到
        ``[0, RATE_LIMIT_MAX_WAIT]``。

        :param resp: HTTP 响应对象（提供 headers）
        :param raw_response: 解析后的响应体（可能非 dict）
        :return: [float] 等待秒数
        """
        wait = None
        if isinstance(raw_response, dict):
            try:
                wait = float(raw_response.get("retry_after"))
            except (TypeError, ValueError):
                wait = None
        if wait is None:
            try:
                wait = float(resp.headers.get("Retry-After"))
            except (TypeError, ValueError, AttributeError):
                wait = None
        if wait is None or wait < 0:
            wait = self.RATE_LIMIT_DEFAULT_WAIT
        return min(wait, self.RATE_LIMIT_MAX_WAIT)

    async def call_api(
        self,
        endpoint: str,
        _account_id: Optional[str] = None,
        method: str = "GET",
        _json: Optional[dict] = None,
        **params,
    ):
        """
        调用 Discord REST API（标准文件动作前置拦截 + 原始端点透传）

        不支持的标准动作返回 retcode=10002；Discord REST 的真实失败透传
        retcode=34100（原始响应保留在 discord_raw）。
        HTTP 429 按 retry_after / Retry-After 退避重试，最多
        ``RATE_LIMIT_MAX_RETRIES`` 次，单次等待封顶 ``RATE_LIMIT_MAX_WAIT``；
        重试耗尽后按普通失败透传。请求超时使用 ``default_timeout``。

        :param endpoint: 平台端点（如 /channels/{id}/messages）或标准动作名
        :param _account_id: 账户标识（旧参数名，与 params 内 account_id 双兼容）
        :param method: HTTP 方法（GET/DELETE/PATCH/PUT/POST）
        :param _json: 请求体（优先于 params）
        :param params: 查询参数或请求体字段
        :return: 标准响应字典（status / retcode / data / message_id / message）
        :raises ValueError: 无可用账户时由账户解析抛出
        """
        # 标准字段 account_id 与旧名 _account_id 双兼容（ApiDSL.Using 传标准名）
        account_id = params.pop("account_id", None) or _account_id
        if endpoint in UNSUPPORTED_STANDARD_ACTIONS:
            return self.make_error(
                retcode=10002,
                message=f"Discord 适配器不支持的标准动作: {endpoint}",
            )
        account_name, account = self._resolve_account(account_id)
        url = f"{API_BASE}{endpoint}"
        headers = {"Authorization": f"Bot {account.token}"}

        method = method.upper()

        try:
            for attempt in range(self.RATE_LIMIT_MAX_RETRIES + 1):
                if method == "GET":
                    resp = await client.get(url, headers=headers, params=params, timeout=self.default_timeout)
                elif method == "DELETE":
                    resp = await client.delete(url, headers=headers, timeout=self.default_timeout)
                elif method == "PATCH":
                    body = _json if _json is not None else params
                    resp = await client.patch(url, headers=headers, json=body, timeout=self.default_timeout)
                elif method == "PUT":
                    body = _json if _json is not None else params
                    resp = await client.put(url, headers=headers, json=body, timeout=self.default_timeout)
                else:
                    body = _json if _json is not None else params
                    resp = await client.post(url, headers=headers, json=body, timeout=self.default_timeout)

                status = resp.status
                try:
                    raw_response = await resp.json()
                except Exception:
                    raw_response = {}

                if status == 429 and attempt < self.RATE_LIMIT_MAX_RETRIES:
                    wait = self._rate_limit_wait(resp, raw_response)
                    self.logger.warning(
                        i18n.t(
                            "discord.rate_limited",
                            name=account_name, seconds=wait, attempt=attempt + 1,
                            default="账户 {name} API 限流(429)，{seconds}秒后重试（第 {attempt} 次）",
                        )
                    )
                    await asyncio.sleep(wait)
                    continue
                break

            self.logger.debug(i18n.t("discord.api_request", name=account_name, method=method, endpoint=endpoint, status=status, default="账户 {name} API {method} {endpoint} → {status}"))

            is_ok = 200 <= status < 300
            message_id = ""
            if isinstance(raw_response, dict):
                message_id = str(raw_response.get("id", ""))

            error_msg = ""
            if not is_ok and isinstance(raw_response, dict):
                error_msg = str(raw_response.get("message", ""))

            result = self.make_response(
                status="ok" if is_ok else "failed",
                retcode=0 if is_ok else 34100,
                data=raw_response if is_ok else None,
                message_id=message_id,
                message=error_msg,
                raw=raw_response,
            )
            result["discord_raw"] = raw_response
            return result

        except Exception as e:
            self.logger.error(i18n.t("discord.api_call_failed", name=account_name, error=str(e), default="账户 {name} 调用 Discord API 失败: {error}"))
            return self.make_error(
                retcode=33001,
                message=i18n.t("discord.api_error", error=str(e), default="API调用失败: {error}"),
                raw=None,
            )

    async def _resolve_target_channel(
        self, account_id: str, target_type: str, target_id: str
    ) -> str:
        """将发送目标解析为 Discord channel_id（私信需先创建 DM 频道）"""
        if target_type in ("group", "channel"):
            return str(target_id)

        # 私信：创建或获取 DM 频道
        cache_key = f"{account_id}:{target_id}"
        if cache_key in self._dm_channels:
            return self._dm_channels[cache_key]

        resp = await self.call_api(
            "/users/@me/channels",
            _account_id=account_id,
            method="POST",
            recipient_id=str(target_id),
        )
        if resp.get("status") == "ok" and isinstance(resp.get("data"), dict):
            channel_id = str(resp["data"].get("id", ""))
            if channel_id:
                self._dm_channels[cache_key] = channel_id
                return channel_id

        self.logger.warning(i18n.t("discord.dm_create_failed", id=target_id, default="创建 DM 频道失败，回退到原始 ID: {id}"))
        return str(target_id)

    async def _send_segments(
        self,
        account_id: str,
        target_type: str,
        target_id: str,
        segments: List[Dict],
        reply_message_id: Union[str, int, None] = None,
    ):
        """将 OneBot12 消息段转换为 Discord payload 并发送"""
        content_parts = []
        embeds = []
        files = []
        components = None
        skipped_media = []

        for seg in segments:
            seg_type = seg.get("type", "")
            data = seg.get("data", {})

            if seg_type == "text":
                content_parts.append(data.get("text", ""))
            elif seg_type == "keyboard":
                # 标准 keyboard 段（跨平台交互组件标准）→ Discord components
                components = self._build_discord_components(data.get("rows", []))
            elif seg_type == "discord_embed":
                embed = data.get("embed")
                if embed:
                    embeds.append(embed)
            elif seg_type in ("image", "file", "video", "audio"):
                file_data = data.get("file")
                resolved_bytes = None
                derived_name = None
                if isinstance(file_data, bytes):
                    resolved_bytes = file_data
                elif isinstance(file_data, str) and file_data:
                    if seg_type == "image" and file_data.startswith(("http://", "https://")):
                        # image 段 URL 保持 Embed 外链形态
                        embed = {"image": {"url": file_data}}
                        if data.get("caption"):
                            embed["description"] = data["caption"]
                        embeds.append(embed)
                        continue
                    resolved_bytes, derived_name = await self._resolve_media_bytes(file_data)
                    if resolved_bytes is None:
                        skipped_media.append(seg_type)
                        continue
                if resolved_bytes is None:
                    continue
                filename = (
                    data.get("filename")
                    or data.get("file_name")
                    or derived_name
                    or self._default_media_name(seg_type, resolved_bytes or b"")
                )
                files.append((filename, resolved_bytes))
            elif seg_type == "mention":
                content_parts.append(f"<@{data.get('user_id', '')}>")
            elif seg_type == "mention_all":
                content_parts.append("@everyone")
            elif seg_type == "reply":
                if reply_message_id is None:
                    reply_message_id = data.get("message_id")
            else:
                self.logger.warning(f"未处理的消息段类型，已跳过: {seg_type}")

        payload = {}
        if content_parts:
            payload["content"] = "".join(content_parts)
        if embeds:
            payload["embeds"] = embeds
        if components:
            payload["components"] = components
        if reply_message_id is not None:
            payload["message_reference"] = {"message_id": str(reply_message_id)}

        # 确保 payload 非空
        if not payload and not files:
            payload["content"] = ""

        channel_id = await self._resolve_target_channel(
            account_id, target_type, target_id
        )

        if files:
            result = await self._send_with_attachments(
                account_id, channel_id, payload, files
            )
        else:
            result = await self.call_api(
                endpoint=f"/channels/{channel_id}/messages",
                _account_id=account_id,
                method="POST",
                _json=payload,
            )
        self._register_outbound_message(result, channel_id)
        if skipped_media:
            note = f"[跳过无法解析的媒体段: {', '.join(skipped_media)}]"
            result["message"] = ((result.get("message") or "") + " " + note).strip()
        return result

    async def _resolve_media_bytes(self, value: str) -> Tuple[Optional[bytes], Optional[str]]:
        """字符串媒体形态分类解析为 bytes：http(s) 下载；file:// 剥前缀；本地路径读取；data:/base64 解码。

        返回 (bytes, 文件名提示)；解析失败记录 warning 并返回 (None, None)。
        """
        if value.startswith(("http://", "https://")):
            try:
                resp = await client.get(value)
                if resp.status != 200:
                    self.logger.warning(f"媒体下载失败(HTTP {resp.status})，跳过段: {value[:200]}")
                    return None, None
                return await resp.read(), _url_basename(value)
            except Exception as e:
                self.logger.warning(f"媒体下载失败，跳过段: {e}")
                return None, None
        local = _file_url_to_path(value)
        if os.path.isfile(local):
            try:
                with open(local, "rb") as f:
                    return f.read(), os.path.basename(local)
            except OSError as e:
                self.logger.warning(f"媒体文件读取失败，跳过段: {e}")
                return None, None
        if value.startswith("data:"):
            decoded = _decode_data_uri(value)
            if decoded is None:
                self.logger.warning("data: URI 解码失败，跳过段")
                return None, None
            return decoded, None
        decoded = _decode_base64_media(value)
        if decoded is not None:
            return decoded, None
        self.logger.warning(f"无法解析的媒体地址，跳过段: {value[:200]}")
        return None, None

    @staticmethod
    def _default_media_name(seg_type: str, data: bytes) -> str:
        """按段类型与 bytes 魔数生成默认文件名（真实扩展名）"""
        if seg_type == "image":
            return "image.jpg" if data.startswith(b"\xff\xd8\xff") else "image.png"
        return {
            "video": "video.mp4",
            "audio": "audio.mp3",
            "file": "file.bin",
        }.get(seg_type, "file.bin")

    async def _send_with_attachments(
        self, account_id: str, channel_id: str, payload: dict, files: list
    ):
        """通过 multipart/form-data 上传附件并发送消息

        请求超时使用 ``UPLOAD_TIMEOUT``；HTTP 429 按 retry_after / Retry-After
        退避重试，最多 ``RATE_LIMIT_MAX_RETRIES`` 次。
        """
        import aiohttp

        account_name, account = self._resolve_account(account_id)
        url = f"{API_BASE}/channels/{channel_id}/messages"
        headers = {"Authorization": f"Bot {account.token}"}

        form = aiohttp.FormData()
        form.add_field(
            "payload_json",
            json.dumps(payload),
            content_type="application/json",
        )
        for i, (filename, file_bytes) in enumerate(files):
            form.add_field(
                f"files[{i}]",
                file_bytes,
                filename=filename or f"file_{i}",
                content_type="application/octet-stream",
            )

        try:
            for attempt in range(self.RATE_LIMIT_MAX_RETRIES + 1):
                resp = await client.post(url, headers=headers, data=form, timeout=self.UPLOAD_TIMEOUT)
                status = resp.status
                try:
                    raw_response = await resp.json()
                except Exception:
                    raw_response = {}
                if status == 429 and attempt < self.RATE_LIMIT_MAX_RETRIES:
                    wait = self._rate_limit_wait(resp, raw_response)
                    self.logger.warning(
                        i18n.t(
                            "discord.rate_limited",
                            name=account_name, seconds=wait, attempt=attempt + 1,
                            default="账户 {name} API 限流(429)，{seconds}秒后重试（第 {attempt} 次）",
                        )
                    )
                    await asyncio.sleep(wait)
                    continue
                break

            is_ok = 200 <= status < 300
            message_id = ""
            if isinstance(raw_response, dict):
                message_id = str(raw_response.get("id", ""))

            error_msg = ""
            if not is_ok and isinstance(raw_response, dict):
                error_msg = str(raw_response.get("message", ""))

            result = self.make_response(
                status="ok" if is_ok else "failed",
                retcode=0 if is_ok else 34100,
                data=raw_response if is_ok else None,
                message_id=message_id,
                message=error_msg,
                raw=raw_response,
            )
            result["discord_raw"] = raw_response
            return result
        except Exception as e:
            self.logger.error(i18n.t("discord.upload_failed", name=account_name, error=str(e), default="账户 {name} 上传附件失败: {error}"))
            return self.make_error(
                retcode=33001,
                message=i18n.t("discord.upload_error", error=str(e), default="附件上传失败: {error}"),
                raw=None,
            )

    # ==================== Gateway 连接 ====================

    async def start(self):
        self._running = True
        # 刷新账户缓存，确保 _resolve_account 能找到 Dashboard 配置的账户
        self._accounts_data = self.accounts

        for account_name, account in self.enabled_accounts.items():
            if not account.token:
                self.logger.warning(i18n.t("discord.missing_token", name=account_name, default="Bot {name} 缺少token配置，已跳过"))
                continue

            converter = DiscordConverter()
            self._converters[account_name] = converter

            self._runtime_state[account_name] = {
                "ws": None,
                "session_id": None,
                "seq": None,
                "heartbeat_task": None,
                "bot_id": "",
                "heartbeat_ack": True,
            }

            coro = self._connect_account(account_name)
            # 生命周期任务使用 spawn_background（owner 归属，shutdown 自动回收）
            self._connect_tasks[account_name] = (
                spawn_background(coro) if spawn_background is not None else asyncio.create_task(coro)
            )
            self.logger.info(i18n.t("discord.account_starting", name=account_name, default="启动 Discord 账户: {name}"))

        self.logger.info(
            i18n.t("discord.adapter_started", count=len(self.enabled_accounts), default="Discord适配器启动完成，共 {count} 个机器人")
        )

    async def _connect_account(self, account_name: str):
        """单个账户的 Gateway 连接主循环（HELLO 显式超时 + 指数退避重连）

        重连等待随连续失败/短会话次数指数增长（基数 ``default_retry_interval``，
        封顶 ``RECONNECT_MAX_DELAY`` 并叠加抖动）；达到 ``RECONNECT_COOLDOWN_AFTER``
        次后等待 ``RECONNECT_COOLDOWN_DELAY`` 冷却，随后计数归零重新试探，不永久停止。
        会话持续超过 ``STABLE_SESSION_SECONDS`` 时重置计数。重连前显式关闭旧连接。

        :param account_name: [str] 账户名。
        :return: [None] 无返回值；``self._running`` 为 False 时退出循环。
        """
        account = self.accounts[account_name]
        state = self._runtime_state.get(account_name, {})
        loop = asyncio.get_running_loop()
        failures = 0

        while self._running:
            # 重连前显式关闭旧 websocket，避免半开连接残留
            await self._close_state_ws(state)
            if failures > 0:
                delay = self._reconnect_delay(failures)
                self.logger.info(
                    i18n.t("discord.reconnect_wait", name=account_name, seconds=f"{delay:.1f}", default="账户 {name} {seconds}秒后重连...")
                )
                await asyncio.sleep(delay)
                if failures >= self.RECONNECT_COOLDOWN_AFTER:
                    # 冷却结束：计数归零，从最短退避重新试探（不永久停止重连）
                    failures = 0

            session_start = loop.time()
            try:
                # 获取 Gateway URL
                gw = await self.call_api("/gateway/bot", _account_id=account_name)
                if gw.get("status") != "ok":
                    raise ConnectionError(i18n.t("discord.gateway_url_failed", message=gw.get('message'), default="获取 Gateway URL 失败: {message}"))
                gw_data = gw.get("data", {})
                gw_url = gw_data.get("url", "wss://gateway.discord.gg")
                gw_url = gw_url.split("?")[0]
                ws_url = f"{gw_url}?v=10&encoding=json"

                # 如果有 session，优先使用 resume_gateway_url
                if state.get("session_id") and state.get("resume_gateway_url"):
                    resume_url = state["resume_gateway_url"].split("?")[0]
                    ws_url = f"{resume_url}?v=10&encoding=json"

                # 连接 WebSocket
                ws = await client.ws_connect(ws_url)
                state["ws"] = ws
                self._runtime_state[account_name] = state
                self.logger.info(i18n.t("discord.ws_connected", name=account_name, default="账户 {name} Gateway WebSocket 已连接"))

                # 接收 HELLO（显式超时）
                heartbeat_interval = await self._wait_hello(account_name, ws)

                # IDENTIFY 或 RESUME
                if state.get("session_id"):
                    await self._resume(account_name, account)
                else:
                    await self._identify(account_name, account)

                # 启动心跳
                state["heartbeat_ack"] = True
                state["heartbeat_task"] = asyncio.create_task(
                    self._heartbeat(account_name, heartbeat_interval)
                )

                # 监听事件
                await self._listen(account_name)

                if not self._running:
                    return

            except asyncio.CancelledError:
                raise
            except Exception as e:
                self.logger.error(
                    i18n.t("discord.connect_error", name=account_name, error=str(e), default="账户 {name} 连接异常: {error}"),
                    exc_info=True,
                )
                failures += 1
                if not self._running:
                    return
                continue
            finally:
                # 会话结束（正常/异常/退出）统一取消心跳并关闭连接
                await self._cancel_heartbeat(state)
                await self._close_state_ws(state)

            if loop.time() - session_start >= self.STABLE_SESSION_SECONDS:
                failures = 0
            else:
                failures += 1

    def _reconnect_delay(self, attempt: int) -> float:
        """计算第 attempt 次重连前的等待时长（指数退避 + 抖动 + 冷却）

        :param attempt: [int] 连续失败/短会话次数，从 1 开始计数。
        :return: [float] 等待秒数；达到 ``RECONNECT_COOLDOWN_AFTER`` 时返回冷却时长。
        """
        if attempt >= self.RECONNECT_COOLDOWN_AFTER:
            return self.RECONNECT_COOLDOWN_DELAY
        base = min(
            self.default_retry_interval * (2 ** (attempt - 1)),
            self.RECONNECT_MAX_DELAY,
        )
        return base + random.uniform(0, base * self.RECONNECT_JITTER_RATIO)

    @staticmethod
    async def _close_state_ws(state: dict) -> None:
        """关闭并置空账户状态中的 websocket（不存在或已关闭时无操作）；关闭失败记 debug 不抛出

        :param state: [dict] 账户运行时状态。
        :return: [None] 无返回值。
        """
        ws = state.get("ws")
        state["ws"] = None
        if ws is not None and not (hasattr(ws, "closed") and ws.closed):
            try:
                await ws.close()
            except Exception as e:
                # 关闭失败不阻塞清理（best-effort），引用已置空
                logging.getLogger(__name__).debug(f"关闭账户 WebSocket 失败(忽略): {e}")

    @staticmethod
    async def _cancel_heartbeat(state: dict) -> None:
        """取消账户心跳任务并置空（不存在或已结束时仅置空）

        :param state: [dict] 账户运行时状态。
        :return: [None] 无返回值。
        """
        ht = state.get("heartbeat_task")
        state["heartbeat_task"] = None
        if ht and not ht.done():
            ht.cancel()
            try:
                await ht
            except asyncio.CancelledError:
                # 等待被取消任务结束属清理路径，debug 留痕
                logging.getLogger(__name__).debug("心跳任务取消回收完成")

    async def _wait_hello(self, account_name: str, ws) -> float:
        """等待 HELLO(op=10) 并返回心跳间隔秒数

        :param account_name: [str] 账户名（日志用）。
        :param ws: [Any] 新建的 websocket 连接。
        :return: [float] 心跳间隔秒数（HELLO 未携带时用 41.25）。
        :raises ConnectionError: 等待超时（``HELLO_WAIT_TIMEOUT``）、非文本帧或 op 非 HELLO。
        """
        try:
            msg = await asyncio.wait_for(ws.receive(), timeout=self.HELLO_WAIT_TIMEOUT)
        except asyncio.TimeoutError:
            raise ConnectionError(
                i18n.t("discord.hello_timeout", seconds=self.HELLO_WAIT_TIMEOUT, default="等待 HELLO 消息超时（{seconds}秒）")
            )
        if msg.type != WSMessage.TEXT:
            raise ConnectionError(i18n.t("discord.no_hello", default="未收到 HELLO 消息"))

        hello = json.loads(msg.data)
        if hello.get("op") != OP_HELLO:
            raise ConnectionError(
                i18n.t("discord.hello_mismatch", op=hello.get('op'), default="期望 HELLO(op=10)，收到 op={op}")
            )

        return hello.get("d", {}).get("heartbeat_interval", 41250) / 1000.0

    async def _identify(self, account_name: str, account: DiscordAccountConfig):
        state = self._runtime_state[account_name]
        ws = state["ws"]

        identify_payload = {
            "op": OP_IDENTIFY,
            "d": {
                "token": account.token,
                "intents": account.intents,
                "properties": {
                    "os": "linux",
                    "browser": "erispulse",
                    "device": "erispulse",
                },
            },
        }
        await ws.send_text(json.dumps(identify_payload))
        self.logger.info(i18n.t("discord.identify_sent", name=account_name, default="账户 {name} 已发送 IDENTIFY"))

    async def _resume(self, account_name: str, account: DiscordAccountConfig):
        state = self._runtime_state[account_name]
        ws = state["ws"]

        resume_payload = {
            "op": OP_RESUME,
            "d": {
                "token": account.token,
                "session_id": state["session_id"],
                "seq": state["seq"],
            },
        }
        await ws.send_text(json.dumps(resume_payload))
        self.logger.info(
            i18n.t(
                "discord.resume_sent",
                name=account_name,
                session=state["session_id"],
                seq=state["seq"],
                default="账户 {name} 已发送 RESUME (session={session}, seq={seq})",
            )
        )

    async def _heartbeat(self, account_name: str, interval: float):
        state = self._runtime_state.get(account_name, {})

        # 首次心跳使用随机 jitter
        await asyncio.sleep(interval * random.random())

        while self._running:
            try:
                ws = state.get("ws")
                if not ws or (hasattr(ws, "closed") and ws.closed):
                    return

                state["heartbeat_ack"] = False
                seq = state.get("seq")
                await ws.send_text(json.dumps({"op": OP_HEARTBEAT, "d": seq}))
                self.logger.debug(i18n.t("discord.heartbeat_sent", name=account_name, seq=seq, default="账户 {name} 发送心跳 (seq={seq})"))

                await asyncio.sleep(interval)

                if not state.get("heartbeat_ack"):
                    self.logger.warning(i18n.t("discord.heartbeat_unacked", name=account_name, default="账户 {name} 心跳未确认，准备重连"))
                    if ws and not (hasattr(ws, "closed") and ws.closed):
                        try:
                            await ws.close()
                        except Exception as e:
                            # 半开连接关闭失败不阻塞重连流程
                            self.logger.debug(f"账户 {account_name} 心跳未确认后关闭连接失败(忽略): {e}")
                    return

            except asyncio.CancelledError:
                return
            except Exception as e:
                self.logger.error(i18n.t("discord.heartbeat_error", name=account_name, error=str(e), default="账户 {name} 心跳异常: {error}"))
                return

    async def _listen(self, account_name: str):
        """监听 Gateway 事件（接收空闲超时判定半开连接）

        超过 ``RECV_IDLE_TIMEOUT`` 无任何数据时返回，由连接循环按退避重连。

        :param account_name: [str] 账户名。
        :return: [None] 无返回值；连接关闭、出错或判定半开时返回。
        """
        state = self._runtime_state.get(account_name, {})
        ws = state.get("ws")
        if not ws:
            return

        try:
            while self._running:
                try:
                    msg = await asyncio.wait_for(ws.receive(), timeout=self.RECV_IDLE_TIMEOUT)
                except asyncio.TimeoutError:
                    self.logger.warning(
                        i18n.t("discord.recv_idle_timeout", name=account_name, seconds=self.RECV_IDLE_TIMEOUT, default="账户 {name} {seconds}秒内未收到任何数据，判定连接半开，触发重连")
                    )
                    break
                if msg.type == WSMessage.TEXT:
                    await self._handle_gateway_message(account_name, msg.data)
                elif msg.type == WSMessage.BINARY:
                    self.logger.debug(i18n.t("discord.binary_received", name=account_name, default="账户 {name} 收到二进制数据"))
                elif msg.type == WSMessage.CLOSE:
                    self.logger.info(i18n.t("discord.close_received", name=account_name, default="账户 {name} 收到 CLOSE 帧"))
                    break
                elif msg.type == WSMessage.ERROR:
                    self.logger.error(i18n.t("discord.error_frame", name=account_name, default="账户 {name} 收到 ERROR 帧"))
                    break
        except Exception as e:
            self.logger.error(
                i18n.t("discord.listen_error", name=account_name, error=str(e), default="账户 {name} 监听异常: {error}"),
                exc_info=True,
            )
        finally:
            try:
                bot_id = state.get("bot_id", "")
                await self.emit_meta("disconnect", bot_id)
            except Exception as e:
                # 监听退出时 disconnect meta 事件发送失败不阻塞清理
                self.logger.debug(f"账户 {account_name} 发送 disconnect meta 失败(忽略): {e}")

    async def _handle_gateway_message(self, account_name: str, raw_data: str):
        state = self._runtime_state.get(account_name, {})
        ws = state.get("ws")

        try:
            data = json.loads(raw_data)
        except json.JSONDecodeError:
            self.logger.error(i18n.t("discord.json_parse_failed", name=account_name, data=raw_data[:200], default="账户 {name} JSON 解析失败: {data}"))
            return

        op = data.get("op")

        if op == OP_DISPATCH:
            event_name = data.get("t", "")
            seq = data.get("s")
            if seq is not None:
                state["seq"] = seq

            payload = data.get("d", {})

            if event_name == "READY":
                await self._handle_ready(account_name, payload)
                return

            if event_name == "RESUMED":
                self.logger.info(i18n.t("discord.resume_success", name=account_name, default="账户 {name} RESUME 成功"))
                return

            await self._handle_dispatch(account_name, event_name, payload)

        elif op == OP_HEARTBEAT_ACK:
            state["heartbeat_ack"] = True
            self.logger.debug(i18n.t("discord.heartbeat_acked", name=account_name, default="账户 {name} 收到心跳确认"))

        elif op == OP_HEARTBEAT:
            seq = state.get("seq")
            if ws:
                await ws.send_text(json.dumps({"op": OP_HEARTBEAT, "d": seq}))
            self.logger.debug(i18n.t("discord.server_heartbeat_request", name=account_name, default="账户 {name} 服务器请求心跳"))

        elif op == OP_RECONNECT:
            self.logger.info(i18n.t("discord.server_reconnect", name=account_name, default="账户 {name} 服务器要求重连"))
            if ws and not (hasattr(ws, "closed") and ws.closed):
                try:
                    await ws.close()
                except Exception as e:
                    # 服务器要求重连时关闭失败不阻塞重连流程
                    self.logger.debug(f"账户 {account_name} 重连前关闭连接失败(忽略): {e}")

        elif op == OP_INVALID_SESSION:
            resumable = data.get("d")
            self.logger.warning(i18n.t("discord.invalid_session", name=account_name, resumable=resumable, default="账户 {name} 无效会话 (可恢复: {resumable})"))
            if not resumable:
                state["session_id"] = None
                state["seq"] = None
            if ws and not (hasattr(ws, "closed") and ws.closed):
                try:
                    await asyncio.sleep(self.INVALID_SESSION_CLOSE_DELAY)
                    await ws.close()
                except Exception as e:
                    # 无效会话关闭失败不阻塞重连流程
                    self.logger.debug(f"账户 {account_name} 无效会话关闭连接失败(忽略): {e}")

        else:
            self.logger.debug(i18n.t("discord.unknown_op", name=account_name, op=op, default="账户 {name} 收到未知 op={op}"))

    async def _handle_ready(self, account_name: str, payload: dict):
        state = self._runtime_state.get(account_name, {})
        user = payload.get("user", {})
        bot_id = str(user.get("id", ""))
        session_id = payload.get("session_id", "")
        resume_gateway_url = payload.get("resume_gateway_url", "")

        state["bot_id"] = bot_id
        state["session_id"] = session_id
        state["resume_gateway_url"] = resume_gateway_url

        # 更新转换器
        converter = self._converters.get(account_name)
        if converter:
            converter.bot_id = bot_id

        await self.emit_meta("connect", bot_id)
        self.logger.info(
            i18n.t(
                "discord.ready",
                name=account_name,
                bot_id=bot_id,
                session=session_id,
                default="账户 {name} 已就绪 (bot_id: {bot_id}, session: {session})",
            )
        )

    async def _handle_dispatch(self, account_name: str, event_name: str, data: dict):
        converter = self._converters.get(account_name)
        if not converter:
            return

        onebot_event = converter.convert(data, event_name)
        if onebot_event:
            if onebot_event.get("type") == "message":
                channel_id = str(
                    onebot_event.get("channel_id")
                    or onebot_event.get("group_id")
                    or onebot_event.get("user_id", "")
                )
                self._store_event_msg_id(onebot_event, channel_id)
            onebot_event["self"]["account_id"] = account_name
            from ErisPulse.Core import adapter as adapter_mgr

            await adapter_mgr.emit(onebot_event)

    # ==================== 关闭 ====================

    async def shutdown(self):
        self._running = False

        # 取消连接任务
        for task in self._connect_tasks.values():
            if not task.done():
                task.cancel()
        if self._connect_tasks:
            await asyncio.gather(*self._connect_tasks.values(), return_exceptions=True)
        self._connect_tasks.clear()

        # 关闭 WebSocket 连接和心跳任务
        for account_name, state in self._runtime_state.items():
            ht = state.get("heartbeat_task")
            if ht and not ht.done():
                ht.cancel()

            ws = state.get("ws")
            bot_id = state.get("bot_id", "")
            if ws and hasattr(ws, "closed") and not ws.closed:
                try:
                    await ws.close()
                except Exception as e:
                    self.logger.error(
                        i18n.t("discord.ws_close_failed", name=account_name, error=str(e), default="关闭账户 {name} WebSocket 失败: {error}")
                    )

            try:
                await self.emit_meta("disconnect", bot_id)
            except Exception as e:
                # 关闭期 disconnect meta 事件发送失败不阻塞清理
                self.logger.debug(f"账户 {account_name} 关闭时发送 disconnect meta 失败(忽略): {e}")

        self._runtime_state.clear()
        self._converters.clear()
        self._dm_channels.clear()

        try:
            unregister_platform_event_methods("discord")
        except Exception as e:
            # 关闭期平台事件方法注销属 best-effort 清理
            self.logger.debug(f"注销平台事件方法失败(忽略): {e}")

        self.logger.info(i18n.t("discord.adapter_shutdown", default="Discord适配器已关闭"))
