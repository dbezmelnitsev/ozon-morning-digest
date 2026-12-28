"""Отправка в Telegram через Bot API. Обычный HTTP, без библиотек-оберток."""
from __future__ import annotations

import os

import requests

API = "https://api.telegram.org/bot{token}/{method}"
LIMIT = 4096


class TelegramError(Exception):
    pass


def _split(text: str) -> list[str]:
    """Длинную сводку режу по абзацам, чтобы не разорвать строку и теги посередине."""
    if len(text) <= LIMIT:
        return [text]
    parts, cur = [], ""
    for block in text.split("\n\n"):
        if len(cur) + len(block) + 2 > LIMIT and cur:
            parts.append(cur)
            cur = block
        else:
            cur = f"{cur}\n\n{block}" if cur else block
    parts.append(cur)
    return parts


def send(text: str) -> None:
    token = os.getenv("TELEGRAM_BOT_TOKEN")
    chat_id = os.getenv("TELEGRAM_CHAT_ID")
    if not token or not chat_id:
        raise TelegramError("нет TELEGRAM_BOT_TOKEN или TELEGRAM_CHAT_ID в .env")
    for part in _split(text):
        r = requests.post(API.format(token=token, method="sendMessage"),
                          json={"chat_id": chat_id, "text": part, "parse_mode": "HTML",
                                "disable_web_page_preview": True}, timeout=30)
        if r.status_code != 200:
            raise TelegramError(f"Telegram ответил {r.status_code}: {r.text[:300]}")


def find_chat_id() -> str:
    """Помогает узнать chat_id: напишите боту любое сообщение и запустите main.py --chat-id"""
    token = os.getenv("TELEGRAM_BOT_TOKEN")
    if not token:
        raise TelegramError("нет TELEGRAM_BOT_TOKEN в .env")
    r = requests.get(API.format(token=token, method="getUpdates"), timeout=30).json()
    chats = {}
    for u in r.get("result", []):
        msg = u.get("message") or u.get("channel_post") or {}
        chat = msg.get("chat")
        if chat:
            chats[chat["id"]] = chat.get("title") or chat.get("username") or chat.get("first_name")
    if not chats:
        return "Сообщений не найдено. Напишите боту что-нибудь (или добавьте его в группу) и запустите еще раз"
    return "\n".join(f"{cid}  {name}" for cid, name in chats.items())
