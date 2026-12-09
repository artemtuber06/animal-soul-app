import asyncio
import json
import os
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import httpx
from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command, CommandStart
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    MenuButtonWebApp,
    Message,
    WebAppInfo,
)

# локальний запуск: читаємо змінні з файлу .env поруч зі скриптом (на Render його немає)
_env_file = Path(__file__).resolve().parent / ".env"
if _env_file.exists():
    for _line in _env_file.read_text(encoding="utf-8-sig").splitlines():
        _key, _sep, _value = _line.strip().partition("=")
        if _sep and not _key.startswith("#"):
            os.environ.setdefault(_key.strip(), _value.strip().strip("\"'"))

BOT_TOKEN = os.environ["BOT_TOKEN"].strip()  # токен тільки зі змінної середовища
WEB_APP_URL = "https://animal-soul-app.vercel.app"
BOT_USERNAME = "animal_soul_bot"
ADMIN_ID = 1085019303

BASE_DIR = Path(__file__).resolve().parent
DATA_FILE = BASE_DIR / "collections.json"
PLAYERS_FILE = BASE_DIR / "players.json"
SUPPORT_FILE = BASE_DIR / "support_tickets.json"
FRONTEND_DATA_FILE = (
    BASE_DIR.parent / "animal-soul-app" / "public" / "data" / "collections.json"
)

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def now_iso() -> str:
    return now_utc().isoformat()


def parse_iso(ts: str | None) -> datetime | None:
    if not ts:
        return None
    try:
        dt = datetime.fromisoformat(ts)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except ValueError:
        return None


def default_catalog() -> dict[str, Any]:
    return {
        "botUsername": BOT_USERNAME,
        "sets": [
            {
                "id": "crocodiles",
                "code": "CRO",
                "title": "Crocodile Set",
                "subtitle": "12 карток • 3D Ready",
                "cards": [
                    {
                        "id": "AS-CRO-001-0001",
                        "num": "#001",
                        "name": "Inferno Croc",
                        "rarity": "Rare",
                        "element": "Fire",
                        "owner": "Artem",
                        "stars": 1,
                        "maxStars": 5,
                        "description": "Вогняний крокодил із набору ANIMAL SOUL.",
                        "image": "",
                        "model3d": "",
                        "stats": {"power": 85, "speed": 70, "defense": 80},
                    }
                ],
            }
        ],
    }


def load_json(path: Path, default: Any) -> Any:
    if not path.exists():
        save_json(path, default)
        return json.loads(json.dumps(default))
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def save_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)


def load_catalog() -> dict[str, Any]:
    return load_json(DATA_FILE, default_catalog())


def save_catalog(data: dict[str, Any]) -> None:
    save_json(DATA_FILE, data)
    if FRONTEND_DATA_FILE.parent.exists():
        save_json(FRONTEND_DATA_FILE, data)


SUPABASE_URL = os.getenv("SUPABASE_URL", "").strip().rstrip("/")
SUPABASE_SERVICE_KEY = os.getenv("SUPABASE_SERVICE_KEY", "").strip()
USE_SUPABASE = bool(SUPABASE_URL and SUPABASE_SERVICE_KEY)


def sb_request(method: str, table: str, params: dict | None = None, body: Any = None,
               prefer: str = "return=representation") -> Any:
    headers = {"apikey": SUPABASE_SERVICE_KEY, "Prefer": prefer}
    if not SUPABASE_SERVICE_KEY.startswith("sb_"):
        headers["Authorization"] = f"Bearer {SUPABASE_SERVICE_KEY}"
    with httpx.Client(timeout=10) as client:
        res = client.request(
            method, f"{SUPABASE_URL}/rest/v1/{table}", params=params, json=body, headers=headers
        )
        res.raise_for_status()
        return res.json() if res.content else None


def load_players() -> dict[str, Any]:
    if not USE_SUPABASE:
        return load_json(PLAYERS_FILE, {"users": {}})

    users = {u["tg_id"]: {**u, "history": []} for u in sb_request("GET", "players", {"select": "*"})}
    # історія за 7 днів потрібна для статистики адміна
    since = (now_utc() - timedelta(days=7)).isoformat()
    events = sb_request(
        "GET", "player_events",
        {"select": "*", "created_at": f"gte.{since}", "order": "created_at.desc"},
    )
    for ev in events:
        if ev["tg_id"] in users:
            users[ev["tg_id"]]["history"].append({**ev, "ts": ev["created_at"]})
    return {"users": users}


def save_user(user: dict[str, Any]) -> None:
    """Зберігає тільки профіль, щоб бот не затирав рахунок із гри."""
    if not USE_SUPABASE:
        db = load_players()
        db.setdefault("users", {})[user["tg_id"]] = user
        save_json(PLAYERS_FILE, db)
        return

    fields = ("tg_id", "username", "full_name", "nickname", "nick_locked", "updated_at")
    sb_request(
        "POST", "players", {"on_conflict": "tg_id"}, {k: user[k] for k in fields if k in user},
        prefer="resolution=merge-duplicates,return=minimal",
    )


def load_support() -> list[dict[str, Any]]:
    if not USE_SUPABASE:
        return load_json(SUPPORT_FILE, [])
    return sb_request("GET", "support_tickets", {"select": "*", "order": "id.asc"})


def add_ticket(ticket: dict[str, Any]) -> dict[str, Any]:
    if USE_SUPABASE:
        return sb_request("POST", "support_tickets", body=ticket)[0]
    tickets = load_support()
    ticket = {"id": len(tickets) + 1, **ticket}
    save_json(SUPPORT_FILE, tickets + [ticket])
    return ticket


def upsert_user_from_message(message: Message) -> dict[str, Any] | None:
    if not message.from_user:
        return None
    tg_id = str(message.from_user.id)
    username = message.from_user.username or ""
    full_name = message.from_user.full_name or ""

    db = load_players()
    users = db.setdefault("users", {})
    user = users.get(tg_id)

    if not user:
        user = {
            "tg_id": tg_id,
            "username": username,
            "full_name": full_name,
            "nickname": username or "",
            "nick_locked": bool(username),
            "record": 0,
            "wins": 0,
            "losses": 0,
            "history": [],
            "updated_at": now_iso(),
        }
    else:
        user["username"] = username or user.get("username", "")
        user["full_name"] = full_name or user.get("full_name", "")
        if not user.get("nickname") and username:
            user["nickname"] = username
            user["nick_locked"] = True
        user["updated_at"] = now_iso()

    save_user(user)
    return user


def is_admin_id(user_id: int | None) -> bool:
    return bool(user_id and user_id == ADMIN_ID)


def is_admin(message: Message) -> bool:
    return is_admin_id(message.from_user.id if message.from_user else None)


def find_card_by_id(
    data: dict[str, Any], card_id: str
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    for s in data.get("sets", []):
        for c in s.get("cards", []):
            if c.get("id", "").lower() == card_id.lower():
                return s, c
    return None, None


def build_share_url(card_id: str) -> str:
    return f"https://t.me/{BOT_USERNAME}?startapp=card_{card_id}"


def build_open_3d_keyboard(url: str = WEB_APP_URL) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🐊 Відкрити ANIMAL SOUL", web_app=WebAppInfo(url=url))]
        ]
    )


def build_card_keyboard(card_id: str) -> InlineKeyboardMarkup:
    card_url = f"{WEB_APP_URL}/?card={card_id}"
    game_url = f"{WEB_APP_URL}/?mode=game&card={card_id}"
    share_url = build_share_url(card_id)

    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Відкрити 3D", web_app=WebAppInfo(url=card_url))],
            [InlineKeyboardButton(text="Гра / Арена", web_app=WebAppInfo(url=game_url))],
            [InlineKeyboardButton(text="Посилання картки", url=share_url)],
        ]
    )


def build_admin_main_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="📊 Статистика", callback_data="adm:stats:all"),
                InlineKeyboardButton(text="👥 Гравці", callback_data="adm:users"),
            ],
            [
                InlineKeyboardButton(text="📩 Звернення", callback_data="adm:tickets"),
                InlineKeyboardButton(text="🃏 Набори карток", callback_data="adm:sets"),
            ],
            [
                InlineKeyboardButton(text="⚙️ Шпаргалка команд", callback_data="adm:help"),
            ],
            [
                InlineKeyboardButton(text="🐊 Відкрити Mini App", web_app=WebAppInfo(url=WEB_APP_URL)),
            ],
        ]
    )


def build_stats_keyboard(active_period: str = "all") -> InlineKeyboardMarkup:
    def label(code: str, title: str) -> str:
        return f"✅ {title}" if active_period == code else title

    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text=label("all", "Весь час"), callback_data="adm:stats:all"),
                InlineKeyboardButton(text=label("7d", "7 днів"), callback_data="adm:stats:7d"),
                InlineKeyboardButton(text=label("1h", "1 година"), callback_data="adm:stats:1h"),
            ],
            [
                InlineKeyboardButton(text="👥 Список гравців", callback_data="adm:users"),
                InlineKeyboardButton(text="⬅️ Меню адміна", callback_data="adm:menu"),
            ],
        ]
    )


def build_back_admin_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="📊 Статистика", callback_data="adm:stats:all"),
                InlineKeyboardButton(text="⬅️ Меню адміна", callback_data="adm:menu"),
            ]
        ]
    )


def format_admin_menu_text() -> str:
    db = load_players()
    users = list(db.get("users", {}).values())
    tickets = load_support()
    return (
        "🛠 <b>Адмін-панель ANIMAL SOUL</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"👥 Усього гравців у базі: <b>{len(users)}</b>\n"
        f"📩 Звернень у підтримку: <b>{len(tickets)}</b>\n\n"
        "Обери розділ кнопками нижче:"
    )


def format_stats_text(period: str = "all") -> str:
    db = load_players()
    users = list(db.get("users", {}).values())
    tickets = load_support()
    now = now_utc()

    if period == "1h":
        cutoff = now - timedelta(hours=1)
        period_title = "за 1 годину"
    elif period == "7d":
        cutoff = now - timedelta(days=7)
        period_title = "за 7 днів"
    else:
        cutoff = None
        period_title = "за весь час"

    if cutoff is None:
        total_users = len(users)
        active_users = sum(
            1 for u in users if int(u.get("wins", 0)) + int(u.get("losses", 0)) > 0 or int(u.get("record", 0)) > 0
        )
        total_wins = sum(int(u.get("wins", 0)) for u in users)
        total_losses = sum(int(u.get("losses", 0)) for u in users)
        top_record = max((int(u.get("record", 0)) for u in users), default=0)
        tickets_count = len(tickets)
    else:
        total_users = len(users)
        active_users = 0
        total_wins = 0
        total_losses = 0
        top_record = 0

        for u in users:
            history = u.get("history") or []
            u_wins = 0
            u_losses = 0
            u_rec = 0
            if history:
                for ev in history:
                    ev_dt = parse_iso(ev.get("ts"))
                    if ev_dt and ev_dt >= cutoff:
                        u_rec = max(u_rec, int(ev.get("score", 0)))
                        u_wins += int(ev.get("wins_delta", 0))
                        u_losses += int(ev.get("losses_delta", 0))
            else:
                upd_dt = parse_iso(u.get("updated_at"))
                if upd_dt and upd_dt >= cutoff:
                    u_rec = int(u.get("record", 0))
                    u_wins = int(u.get("wins", 0))
                    u_losses = int(u.get("losses", 0))

            if u_wins > 0 or u_losses > 0 or u_rec > 0:
                active_users += 1
            total_wins += u_wins
            total_losses += u_losses
            top_record = max(top_record, u_rec)

        tickets_count = sum(
            1 for t in tickets if (parse_iso(t.get("created_at")) or datetime.min.replace(tzinfo=timezone.utc)) >= cutoff
        )

    return (
        f"📊 <b>Статистика ANIMAL SOUL ({period_title})</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"• Усього гравців у базі: <b>{total_users}</b>\n"
        f"• Зіграли за період: <b>{active_users}</b>\n"
        f"• Найвищий рекорд: <b>{top_record}</b>\n"
        f"• Виграшів: <b>{total_wins}</b>\n"
        f"• Програшів: <b>{total_losses}</b>\n"
        f"• Звернень у підтримку: <b>{tickets_count}</b>"
    )


def format_users_text() -> str:
    db = load_players()
    users = list(db.get("users", {}).values())
    if not users:
        return "👥 Користувачів поки немає."

    users.sort(key=lambda u: (int(u.get("record", 0)), int(u.get("wins", 0))), reverse=True)
    lines = [
        f"👥 <b>Користувачі ANIMAL SOUL ({len(users)}):</b>",
        "━━━━━━━━━━━━━━━━━━",
    ]
    for idx, u in enumerate(users[:35], start=1):
        tg_handle = f"@{u['username']}" if u.get("username") else "без @username"
        nick = u.get("nickname") or "—"
        lines.append(
            f"{idx}. <b>{nick}</b> • <code>{u['tg_id']}</code> ({tg_handle})\n"
            f"    🏆 Рекорд: <b>{u.get('record', 0)}</b> • В/П: {u.get('wins', 0)}/{u.get('losses', 0)}"
        )
    return "\n".join(lines)


def format_tickets_text() -> str:
    tickets = load_support()
    if not tickets:
        return "📩 Звернень у підтримку поки немає."

    lines = [
        f"📩 <b>Останні звернення ({len(tickets)}):</b>",
        "━━━━━━━━━━━━━━━━━━",
    ]
    for t in reversed(tickets[-10:]):
        tg_handle = f"@{t['username']}" if t.get("username") else "без @username"
        lines.append(
            f"<b>#{t['id']}</b> • {t.get('nickname') or '—'} ({tg_handle})\n"
            f"🆔 <code>{t.get('tg_id')}</code>\n"
            f"💬 {t.get('message')}\n"
            f"↳ <code>/reply {t.get('tg_id')} Відповідь</code> | <code>/set_nick {t.get('tg_id')} Нік</code>"
        )
    return "\n".join(lines)


def format_sets_text() -> str:
    data = load_catalog()
    sets = data.get("sets", [])
    if not sets:
        return "🃏 Наборів поки немає."

    lines = [
        "🃏 <b>Доступні набори ANIMAL SOUL:</b>",
        "━━━━━━━━━━━━━━━━━━",
    ]
    for s in sets:
        count = len(s.get("cards", []))
        lines.append(
            f"• <b>{s['title']}</b> (<code>{s['id']}</code>, код <code>{s['code']}</code>) — {count} карток"
        )
    return "\n".join(lines)


def format_admin_help_text() -> str:
    return (
        "⚙️ <b>Команди керування ANIMAL SOUL</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "<b>Гравці та підтримка:</b>\n"
        "• <code>/set_nick TG_ID НовийНік</code> — змінити нік гравцю\n"
        "• <code>/reply TG_ID Текст</code> — відповісти на звернення\n\n"
        "<b>Колекції:</b>\n"
        "• <code>/gen_set crocodiles CRO \"Crocodile Set\" Fire</code>\n"
        "• <code>/add_card crocodiles #013 \"Shadow Croc\" Mythic Shadow</code>\n"
        "• <code>/edit_card ID name=\"Нова назва\" rarity=Epic new_id=true</code>\n"
        "• <code>/card ID</code> — переглянути картку"
    )


def generate_card_id(code: str, num_str: str) -> str:
    clean_code = "".join(ch for ch in code.upper() if ch.isalnum())[:4] or "NFT"
    clean_num = num_str.lstrip("#").zfill(3)
    suffix = random.randint(1000, 9999)
    return f"AS-{clean_code}-{clean_num}-{suffix}"


def parse_quoted_tokens(raw: str) -> list[str]:
    tokens: list[str] = []
    current = ""
    in_quotes = False
    for ch in raw:
        if ch == '"':
            in_quotes = not in_quotes
        elif ch.isspace() and not in_quotes:
            if current:
                tokens.append(current)
                current = ""
        else:
            current += ch
    if current:
        tokens.append(current)
    return tokens


@dp.message(CommandStart())
async def cmd_start(message: Message) -> None:
    user = upsert_user_from_message(message)
    nick_hint = (
        f"Ваш нік у рейтингу: <b>{user['nickname']}</b>"
        if user and user.get("nickname")
        else "Нік ще не задано — введіть його у вкладці «Рейтинг»."
    )
    kb = build_open_3d_keyboard(WEB_APP_URL)
    if is_admin(message):
        kb.inline_keyboard.append(
            [InlineKeyboardButton(text="🛠 Адмін-панель", callback_data="adm:menu")]
        )
    await message.answer(
        text=f"Привіт! Я ваш крокодильчик 🐊\n{nick_hint}",
        reply_markup=kb,
        parse_mode="HTML",
    )


@dp.message(Command("support"))
async def cmd_support(message: Message) -> None:
    user = upsert_user_from_message(message)
    if not user:
        return

    raw = (message.text or "").removeprefix("/support").strip()
    if not raw:
        await message.answer(
            "Напиши звернення або запит на зміну ніка:\n<code>/support Хочу змінити нік на ...</code>",
            parse_mode="HTML",
        )
        return

    ticket = {
        "tg_id": user["tg_id"],
        "username": user.get("username", ""),
        "nickname": user.get("nickname", ""),
        "message": raw,
        "created_at": now_iso(),
    }
    ticket = add_ticket(ticket)

    await message.answer("✅ Звернення надіслано адміністратору. Очікуй відповіді в цьому чаті.")

    tg_handle = f"@{user['username']}" if user.get("username") else "без @username"
    admin_text = (
        f"📩 <b>Нове звернення #{ticket['id']}</b>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"👤 Гравець: <b>{user.get('nickname') or 'не задано'}</b> ({tg_handle})\n"
        f"🆔 TG ID: <code>{user['tg_id']}</code>\n"
        f"💬 Текст:\n<blockquote>{raw}</blockquote>\n\n"
        f"✍️ Відповісти: <code>/reply {user['tg_id']} Ваша відповідь</code>\n"
        f"🏷 Змінити нік: <code>/set_nick {user['tg_id']} НовийНік</code>"
    )
    try:
        await bot.send_message(
            chat_id=ADMIN_ID,
            text=admin_text,
            reply_markup=build_back_admin_keyboard(),
            parse_mode="HTML",
        )
    except Exception:
        pass


@dp.message(Command("reply"))
async def cmd_reply(message: Message) -> None:
    if not is_admin(message):
        await message.answer("⛔ Доступ заборонено.")
        return

    parts = (message.text or "").split(maxsplit=2)
    if len(parts) < 3:
        await message.answer("Формат: <code>/reply TG_ID Текст відповіді</code>", parse_mode="HTML")
        return

    target_tg_id = parts[1].strip()
    reply_text = parts[2].strip()

    try:
        await bot.send_message(
            chat_id=int(target_tg_id),
            text=f"💬 <b>Відповідь підтримки ANIMAL SOUL:</b>\n{reply_text}",
            parse_mode="HTML",
        )
        await message.answer(
            f"✅ Відповідь надіслано користувачу <code>{target_tg_id}</code>.",
            reply_markup=build_back_admin_keyboard(),
            parse_mode="HTML",
        )
    except Exception as exc:
        await message.answer(f"❌ Не вдалося надіслати повідомлення: {exc}")


@dp.message(Command("set_nick"))
async def cmd_set_nick(message: Message) -> None:
    if not is_admin(message):
        await message.answer("⛔ Доступ заборонено.")
        return

    parts = (message.text or "").split(maxsplit=2)
    if len(parts) < 3:
        await message.answer("Формат: <code>/set_nick TG_ID НовийНік</code>", parse_mode="HTML")
        return

    target_tg_id = parts[1].strip()
    new_nick = parts[2].strip().lstrip("@")[:24]
    if len(new_nick) < 2:
        await message.answer("Нік має бути не коротшим за 2 символи.")
        return

    db = load_players()
    users = db.setdefault("users", {})
    user = users.get(target_tg_id)
    if not user:
        user = {
            "tg_id": target_tg_id,
            "username": "",
            "full_name": "",
            "nickname": new_nick,
            "nick_locked": True,
            "record": 0,
            "wins": 0,
            "losses": 0,
            "history": [],
            "updated_at": now_iso(),
        }
    else:
        user["nickname"] = new_nick
        user["nick_locked"] = True
        user["updated_at"] = now_iso()

    save_user(user)
    await message.answer(
        f"✅ Для TG ID <code>{target_tg_id}</code> встановлено нік <b>{new_nick}</b>.",
        reply_markup=build_back_admin_keyboard(),
        parse_mode="HTML",
    )


@dp.message(Command("stats"))
async def cmd_stats(message: Message) -> None:
    if not is_admin(message):
        await message.answer("⛔ Доступ заборонено.")
        return

    await message.answer(
        format_stats_text("all"),
        reply_markup=build_stats_keyboard("all"),
        parse_mode="HTML",
    )


@dp.message(Command("users"))
async def cmd_users(message: Message) -> None:
    if not is_admin(message):
        await message.answer("⛔ Доступ заборонено.")
        return

    await message.answer(
        format_users_text(),
        reply_markup=build_back_admin_keyboard(),
        parse_mode="HTML",
    )


@dp.message(Command("card"))
async def cmd_card(message: Message) -> None:
    upsert_user_from_message(message)
    data = load_catalog()
    parts = (message.text or "").split(maxsplit=1)
    if len(parts) < 2 or not parts[1].strip():
        await message.answer("Вкажи ID картки: <code>/card AS-CRO-001-0001</code>", parse_mode="HTML")
        return

    query_id = parts[1].strip()
    current_set, card = find_card_by_id(data, query_id)
    if not card:
        await message.answer(f"Картку з ID <code>{query_id}</code> не знайдено.", parse_mode="HTML")
        return

    await message.answer(
        text=(
            f"<b>{card['name']}</b> {card.get('num', '')}\n"
            f"Набір: {current_set['title'] if current_set else '—'}\n"
            f"Рідкість: {card.get('rarity', 'Rare')} • Стихія: {card.get('element', '—')}\n"
            f"ID: <code>{card['id']}</code>"
        ),
        reply_markup=build_card_keyboard(card["id"]),
        parse_mode="HTML",
    )


@dp.message(Command("sets"))
async def cmd_sets(message: Message) -> None:
    upsert_user_from_message(message)
    await message.answer(
        format_sets_text(),
        reply_markup=build_back_admin_keyboard() if is_admin(message) else None,
        parse_mode="HTML",
    )


@dp.message(Command("admin"))
async def cmd_admin(message: Message) -> None:
    if not is_admin(message):
        await message.answer("⛔ Доступ заборонено.")
        return

    await message.answer(
        format_admin_menu_text(),
        reply_markup=build_admin_main_keyboard(),
        parse_mode="HTML",
    )


@dp.callback_query(F.data.startswith("adm:"))
async def cb_admin_panel(callback: CallbackQuery) -> None:
    if not is_admin_id(callback.from_user.id if callback.from_user else None):
        await callback.answer("⛔ Доступ заборонено.", show_alert=True)
        return

    data = callback.data or ""
    msg = callback.message
    if not msg:
        await callback.answer()
        return

    if data == "adm:menu":
        await msg.edit_text(
            format_admin_menu_text(),
            reply_markup=build_admin_main_keyboard(),
            parse_mode="HTML",
        )
    elif data.startswith("adm:stats"):
        parts = data.split(":")
        period = parts[2] if len(parts) >= 3 else "all"
        await msg.edit_text(
            format_stats_text(period),
            reply_markup=build_stats_keyboard(period),
            parse_mode="HTML",
        )
    elif data == "adm:users":
        await msg.edit_text(
            format_users_text(),
            reply_markup=build_back_admin_keyboard(),
            parse_mode="HTML",
        )
    elif data == "adm:tickets":
        await msg.edit_text(
            format_tickets_text(),
            reply_markup=build_back_admin_keyboard(),
            parse_mode="HTML",
        )
    elif data == "adm:sets":
        await msg.edit_text(
            format_sets_text(),
            reply_markup=build_back_admin_keyboard(),
            parse_mode="HTML",
        )
    elif data == "adm:help":
        await msg.edit_text(
            format_admin_help_text(),
            reply_markup=build_back_admin_keyboard(),
            parse_mode="HTML",
        )

    await callback.answer()


@dp.message(Command("gen_set"))
async def cmd_gen_set(message: Message) -> None:
    if not is_admin(message):
        await message.answer("⛔ Доступ заборонено.")
        return

    raw = (message.text or "").removeprefix("/gen_set").strip()
    tokens = parse_quoted_tokens(raw)
    if len(tokens) < 3:
        await message.answer(
            "Формат: <code>/gen_set crocodiles CRO \"Crocodile Set\" Fire</code>",
            parse_mode="HTML",
        )
        return

    set_id = tokens[0].lower()
    code = tokens[1].upper()
    title = tokens[2]
    element = tokens[3] if len(tokens) >= 4 else "Fire"

    rarities = ["Common", "Rare", "Epic", "Legendary", "Mythic"]
    cards = []
    for idx in range(1, 13):
        num_str = f"#{idx:03d}"
        card_id = generate_card_id(code, num_str)
        rarity = rarities[min((idx - 1) // 3, len(rarities) - 1)]
        cards.append(
            {
                "id": card_id,
                "num": num_str,
                "name": f"{element} {title.split()[0]} {num_str}",
                "rarity": rarity,
                "element": element,
                "owner": "Artem",
                "stars": 1,
                "maxStars": 5,
                "description": f"Автозгенерована картка {num_str} набору {title}.",
                "image": "",
                "model3d": "",
                "stats": {
                    "power": 60 + idx * 5,
                    "speed": 55 + idx * 4,
                    "defense": 58 + idx * 4,
                },
            }
        )

    data = load_catalog()
    new_set_obj = {
        "id": set_id,
        "code": code,
        "title": title,
        "subtitle": f"12 карток • Стихія: {element} • 3D Ready",
        "cards": cards,
    }

    existing_set = next((s for s in data.get("sets", []) if s["id"] == set_id), None)
    if existing_set:
        existing_set.update(new_set_obj)
    else:
        data.setdefault("sets", []).append(new_set_obj)

    save_catalog(data)
    first_id = cards[0]["id"]

    await message.answer(
        text=(
            f"✅ Згенеровано набір <b>{title}</b> (<code>{set_id}</code>) — 12 карток.\n"
            f"Перша картка: <code>{first_id}</code>\n"
            f"Посилання: {build_share_url(first_id)}"
        ),
        reply_markup=build_card_keyboard(first_id),
        parse_mode="HTML",
    )


@dp.message(Command("add_card"))
async def cmd_add_card(message: Message) -> None:
    if not is_admin(message):
        await message.answer("⛔ Доступ заборонено.")
        return

    raw = (message.text or "").removeprefix("/add_card").strip()
    tokens = parse_quoted_tokens(raw)
    if len(tokens) < 3:
        await message.answer(
            "Формат: <code>/add_card crocodiles #013 \"Shadow Croc\" Mythic Shadow</code>",
            parse_mode="HTML",
        )
        return

    set_id = tokens[0].lower()
    num_str = tokens[1] if tokens[1].startswith("#") else f"#{tokens[1]}"
    name = tokens[2]
    rarity = tokens[3] if len(tokens) >= 4 else "Rare"
    element = tokens[4] if len(tokens) >= 5 else "Fire"

    data = load_catalog()
    target_set = next((s for s in data.get("sets", []) if s["id"] == set_id), None)
    if not target_set:
        await message.answer(f"Набір <code>{set_id}</code> не знайдено.", parse_mode="HTML")
        return

    card_id = generate_card_id(target_set.get("code", "NFT"), num_str)
    new_card = {
        "id": card_id,
        "num": num_str,
        "name": name,
        "rarity": rarity,
        "element": element,
        "owner": "Artem",
        "stars": 1,
        "maxStars": 5,
        "description": f"{name} ({rarity}, {element}).",
        "image": "",
        "model3d": "",
        "stats": {"power": 90, "speed": 85, "defense": 85},
    }
    target_set.setdefault("cards", []).append(new_card)
    save_catalog(data)

    await message.answer(
        text=(
            f"✅ Додано картку <b>{name}</b> ({num_str}) у <b>{target_set['title']}</b>\n"
            f"ID: <code>{card_id}</code>"
        ),
        reply_markup=build_card_keyboard(card_id),
        parse_mode="HTML",
    )


@dp.message(Command("edit_card"))
async def cmd_edit_card(message: Message) -> None:
    if not is_admin(message):
        await message.answer("⛔ Доступ заборонено.")
        return

    raw = (message.text or "").removeprefix("/edit_card").strip()
    parts = raw.split()
    if not parts:
        await message.answer(
            "Формат: <code>/edit_card ID name=\"Нова назва\" rarity=Epic new_id=true</code>",
            parse_mode="HTML",
        )
        return

    target_id = parts[0]
    data = load_catalog()
    current_set, card = find_card_by_id(data, target_id)
    if not card:
        await message.answer(f"Картку <code>{target_id}</code> не знайдено.", parse_mode="HTML")
        return

    rest = raw[len(target_id) :].strip()
    i = 0
    n = len(rest)
    while i < n:
        while i < n and rest[i].isspace():
            i += 1
        eq_pos = rest.find("=", i)
        if eq_pos == -1:
            break
        key = rest[i:eq_pos].strip().lower()
        val_start = eq_pos + 1
        if val_start < n and rest[val_start] == '"':
            end_quote = rest.find('"', val_start + 1)
            if end_quote == -1:
                val = rest[val_start + 1 :]
                i = n
            else:
                val = rest[val_start + 1 : end_quote]
                i = end_quote + 1
        else:
            next_space = rest.find(" ", val_start)
            if next_space == -1:
                val = rest[val_start:]
                i = n
            else:
                val = rest[val_start:next_space]
                i = next_space + 1

        if key == "name" and val:
            card["name"] = val
        elif key == "rarity" and val:
            card["rarity"] = val
        elif key == "element" and val:
            card["element"] = val
        elif key == "new_id" and val.lower() in ("1", "true", "yes", "так"):
            code = current_set.get("code", "NFT") if current_set else "NFT"
            card["id"] = generate_card_id(code, card.get("num", "#001"))

    save_catalog(data)
    await message.answer(
        text=(
            f"✅ Оновлено картку <b>{card['name']}</b>\n"
            f"Рідкість: {card.get('rarity')} • Стихія: {card.get('element')}\n"
            f"Актуальний ID: <code>{card['id']}</code>"
        ),
        reply_markup=build_card_keyboard(card["id"]),
        parse_mode="HTML",
    )


async def main(handle_signals: bool = True) -> None:
    load_catalog()
    load_players()
    print("Сховище гравців:", "Supabase" if USE_SUPABASE else "ЛОКАЛЬНИЙ ФАЙЛ")
    await bot.set_chat_menu_button(
        menu_button=MenuButtonWebApp(
            text="Відкрити 3D",
            web_app=WebAppInfo(url=WEB_APP_URL),
        )
    )
    await dp.start_polling(bot, handle_signals=handle_signals)


if __name__ == "__main__":
    asyncio.run(main())