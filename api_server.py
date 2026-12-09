import asyncio
import json
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
from typing import Any
import uvicorn

import httpx
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

# локальний запуск: читаємо змінні з файлу .env поруч зі скриптом (на Render його немає)
_env_file = Path(__file__).resolve().parent / ".env"
if _env_file.exists():
    for _line in _env_file.read_text(encoding="utf-8-sig").splitlines():
        _key, _sep, _value = _line.strip().partition("=")
        if _sep and not _key.startswith("#"):
            os.environ.setdefault(_key.strip(), _value.strip().strip("\"'"))

BOT_TOKEN = os.environ["BOT_TOKEN"].strip()  # токен тільки зі змінної середовища
ADMIN_ID = 1085019303

SUPABASE_URL = os.getenv("SUPABASE_URL", "").strip().rstrip("/")
SUPABASE_SERVICE_KEY = os.getenv("SUPABASE_SERVICE_KEY", "").strip()
USE_SUPABASE = bool(SUPABASE_URL and SUPABASE_SERVICE_KEY)

BASE_DIR = Path(__file__).resolve().parent
PLAYERS_FILE = BASE_DIR / "players.json"
SUPPORT_FILE = BASE_DIR / "support_tickets.json"

print("Сховище рейтингу:", "Supabase" if USE_SUPABASE else "ЛОКАЛЬНИЙ ФАЙЛ (дані можуть зникати!)")

async def run_bot() -> None:
    """Бот працює в тому ж процесі, що й сервер. Після збою пробує знову."""
    import bot as telegram_bot

    while True:
        try:
            await telegram_bot.main(handle_signals=False)
            return
        except Exception as exc:
            print("Бот зупинився з помилкою:", type(exc).__name__, "- повтор через 30 с")
            await asyncio.sleep(30)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # RUN_BOT=1 задається тільки на Render, щоб не запустити другу копію з комп'ютера
    task = asyncio.create_task(run_bot()) if os.getenv("RUN_BOT") == "1" else None
    print("Бот:", "увімкнено" if task else "вимкнено")
    yield
    if task:
        task.cancel()


app = FastAPI(lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class StatsPayload(BaseModel):
    tg_id: str
    nickname: str
    username: str = ""
    record: int = 0
    wins: int = 0
    losses: int = 0


class SupportPayload(BaseModel):
    tg_id: str
    nickname: str = ""
    username: str = ""
    message: str


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def parse_iso(ts: str | None) -> datetime | None:
    if not ts:
        return None
    try:
        dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except ValueError:
        return None


def load_json(path: Path, default: Any) -> Any:
    if not path.exists():
        path.write_text(json.dumps(default, ensure_ascii=False, indent=2), encoding="utf-8")
        return json.loads(json.dumps(default))
    return json.loads(path.read_text(encoding="utf-8"))


def save_json(path: Path, data: Any) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def sb_headers(prefer: str = "return=representation") -> dict[str, str]:
    headers = {
        "apikey": SUPABASE_SERVICE_KEY,
        "Content-Type": "application/json",
        "Prefer": prefer,
    }
    # новим ключам sb_secret_ достатньо apikey, старому service_role потрібен ще Authorization
    if not SUPABASE_SERVICE_KEY.startswith("sb_"):
        headers["Authorization"] = f"Bearer {SUPABASE_SERVICE_KEY}"
    return headers


def sb_get_all_players() -> list[dict[str, Any]]:
    url = f"{SUPABASE_URL}/rest/v1/players?select=*"
    with httpx.Client(timeout=10) as client:
        res = client.get(url, headers=sb_headers())
        res.raise_for_status()
        return res.json()


def sb_get_player(tg_id: str) -> dict[str, Any] | None:
    url = f"{SUPABASE_URL}/rest/v1/players?tg_id=eq.{tg_id}&select=*"
    with httpx.Client(timeout=10) as client:
        res = client.get(url, headers=sb_headers())
        res.raise_for_status()
        rows = res.json()
        return rows[0] if rows else None


def sb_upsert_player(row: dict[str, Any]) -> None:
    url = f"{SUPABASE_URL}/rest/v1/players?on_conflict=tg_id"
    with httpx.Client(timeout=10) as client:
        res = client.post(url, headers=sb_headers("resolution=merge-duplicates,return=minimal"), json=row)
        res.raise_for_status()


def sb_insert_event(event_row: dict[str, Any]) -> None:
    url = f"{SUPABASE_URL}/rest/v1/player_events"
    with httpx.Client(timeout=10) as client:
        res = client.post(url, headers=sb_headers("return=minimal"), json=event_row)
        res.raise_for_status()


def sb_get_events_since(cutoff_iso: str) -> list[dict[str, Any]]:
    url = f"{SUPABASE_URL}/rest/v1/player_events"
    with httpx.Client(timeout=10) as client:
        params = {"created_at": f"gte.{cutoff_iso}", "select": "*"}
        res = client.get(url, headers=sb_headers(), params=params)
        res.raise_for_status()
        return res.json()


def sb_insert_ticket(ticket_row: dict[str, Any]) -> dict[str, Any]:
    url = f"{SUPABASE_URL}/rest/v1/support_tickets"
    with httpx.Client(timeout=10) as client:
        res = client.post(url, headers=sb_headers("return=representation"), json=ticket_row)
        res.raise_for_status()
        rows = res.json()
        return rows[0] if rows else ticket_row


@app.api_route("/health", methods=["GET", "HEAD"])
def health() -> dict[str, bool]:
    # сюди «стукає» UptimeRobot; запит до бази не дає Supabase стати на паузу
    if USE_SUPABASE:
        with httpx.Client(timeout=10) as client:
            client.get(
                f"{SUPABASE_URL}/rest/v1/players?select=tg_id&limit=1", headers=sb_headers()
            ).raise_for_status()
    return {"ok": True}


@app.get("/api/leaderboard")
def get_leaderboard(tg_id: str = "", period: str = "all") -> dict[str, Any]:
    now = now_utc()
    cutoff: datetime | None = None
    if period == "1h":
        cutoff = now - timedelta(hours=1)
    elif period == "7d":
        cutoff = now - timedelta(days=7)

    if USE_SUPABASE:
        users = sb_get_all_players()
        me = next((u for u in users if str(u.get("tg_id")) == str(tg_id)), None) if tg_id else None

        if cutoff is None:
            players = [
                {
                    "tg_id": u.get("tg_id"),
                    "nickname": (u.get("nickname") or "").strip(),
                    "record": int(u.get("record", 0)),
                    "wins": int(u.get("wins", 0)),
                    "losses": int(u.get("losses", 0)),
                }
                for u in users
                if (u.get("nickname") or "").strip()
            ]
            return {"players": players, "me": me, "period": period, "storage": "supabase"}

        events = sb_get_events_since(cutoff.isoformat())
        agg: dict[str, dict[str, int]] = {}
        for ev in events:
            uid = str(ev.get("tg_id", ""))
            if not uid:
                continue
            cur = agg.setdefault(uid, {"record": 0, "wins": 0, "losses": 0})
            cur["record"] = max(cur["record"], int(ev.get("score", 0)))
            cur["wins"] += int(ev.get("wins_delta", 0))
            cur["losses"] += int(ev.get("losses_delta", 0))

        players = []
        for u in users:
            nick = (u.get("nickname") or "").strip()
            if not nick:
                continue
            uid = str(u.get("tg_id", ""))
            stats = agg.get(uid, {"record": 0, "wins": 0, "losses": 0})
            players.append(
                {
                    "tg_id": uid,
                    "nickname": nick,
                    "record": stats["record"],
                    "wins": stats["wins"],
                    "losses": stats["losses"],
                }
            )
        return {"players": players, "me": me, "period": period, "storage": "supabase"}

    db = load_json(PLAYERS_FILE, {"users": {}})
    users_list = list(db.get("users", {}).values())
    players = []
    for u in users_list:
        nick = (u.get("nickname") or "").strip()
        if not nick:
            continue
        if cutoff is None:
            players.append(
                {
                    "tg_id": u.get("tg_id"),
                    "nickname": nick,
                    "record": int(u.get("record", 0)),
                    "wins": int(u.get("wins", 0)),
                    "losses": int(u.get("losses", 0)),
                }
            )
        else:
            history = u.get("history") or []
            p_rec = 0
            p_wins = 0
            p_losses = 0
            for ev in history:
                ev_dt = parse_iso(ev.get("ts"))
                if ev_dt and ev_dt >= cutoff:
                    p_rec = max(p_rec, int(ev.get("score", 0)))
                    p_wins += int(ev.get("wins_delta", 0))
                    p_losses += int(ev.get("losses_delta", 0))
            players.append(
                {
                    "tg_id": u.get("tg_id"),
                    "nickname": nick,
                    "record": p_rec,
                    "wins": p_wins,
                    "losses": p_losses,
                }
            )
    me = db.get("users", {}).get(tg_id) if tg_id else None
    return {"players": players, "me": me, "period": period, "storage": "local"}


@app.post("/api/player/stats")
def post_player_stats(payload: StatsPayload) -> dict[str, Any]:
    clean_nick = payload.nickname.strip().lstrip("@")[:24]
    now_str = now_utc().isoformat()

    if USE_SUPABASE:
        existing = sb_get_player(payload.tg_id) or {}
        prev_record = int(existing.get("record", 0))
        prev_wins = int(existing.get("wins", 0))
        prev_losses = int(existing.get("losses", 0))

        new_record = max(prev_record, int(payload.record))
        new_wins = max(prev_wins, int(payload.wins))
        new_losses = max(prev_losses, int(payload.losses))

        wins_delta = max(0, new_wins - prev_wins)
        losses_delta = max(0, new_losses - prev_losses)

        locked_nick = (
            existing.get("nickname")
            if existing.get("nick_locked") and existing.get("nickname")
            else clean_nick
        )
        sb_upsert_player(
            {
                "tg_id": payload.tg_id,
                "username": payload.username or existing.get("username", ""),
                "full_name": existing.get("full_name", ""),
                "nickname": locked_nick,
                "nick_locked": bool(locked_nick),
                "record": new_record,
                "wins": new_wins,
                "losses": new_losses,
                "updated_at": now_str,
            }
        )

        if wins_delta > 0 or losses_delta > 0 or new_record > prev_record:
            sb_insert_event(
                {
                    "tg_id": payload.tg_id,
                    "score": int(payload.record) if int(payload.record) > 0 else new_record,
                    "wins_delta": wins_delta,
                    "losses_delta": losses_delta,
                    "created_at": now_str,
                }
            )

        return {"ok": True, "nickname": locked_nick}

    db = load_json(PLAYERS_FILE, {"users": {}})
    users = db.setdefault("users", {})
    existing = users.get(payload.tg_id, {})

    prev_record = int(existing.get("record", 0))
    prev_wins = int(existing.get("wins", 0))
    prev_losses = int(existing.get("losses", 0))

    new_record = max(prev_record, int(payload.record))
    new_wins = max(prev_wins, int(payload.wins))
    new_losses = max(prev_losses, int(payload.losses))

    wins_delta = max(0, new_wins - prev_wins)
    losses_delta = max(0, new_losses - prev_losses)

    history = list(existing.get("history") or [])
    if wins_delta > 0 or losses_delta > 0 or new_record > prev_record:
        history.append(
            {
                "ts": now_str,
                "score": int(payload.record) if int(payload.record) > 0 else new_record,
                "wins_delta": wins_delta,
                "losses_delta": losses_delta,
            }
        )
        history = history[-300:]

    locked_nick = (
        existing.get("nickname")
        if existing.get("nick_locked") and existing.get("nickname")
        else clean_nick
    )
    users[payload.tg_id] = {
        "tg_id": payload.tg_id,
        "username": payload.username or existing.get("username", ""),
        "full_name": existing.get("full_name", ""),
        "nickname": locked_nick,
        "nick_locked": bool(locked_nick),
        "record": new_record,
        "wins": new_wins,
        "losses": new_losses,
        "history": history,
        "updated_at": now_str,
    }
    save_json(PLAYERS_FILE, db)
    return {"ok": True, "nickname": locked_nick}


@app.post("/api/support")
async def post_support(payload: SupportPayload) -> dict[str, Any]:
    now_str = now_utc().isoformat()
    clean_msg = payload.message.strip()

    if USE_SUPABASE:
        created = sb_insert_ticket(
            {
                "tg_id": payload.tg_id,
                "username": payload.username,
                "nickname": payload.nickname,
                "message": clean_msg,
                "created_at": now_str,
            }
        )
        ticket_id = created.get("id", 1)
    else:
        tickets = load_json(SUPPORT_FILE, [])
        ticket = {
            "id": len(tickets) + 1,
            "tg_id": payload.tg_id,
            "username": payload.username,
            "nickname": payload.nickname,
            "message": clean_msg,
            "created_at": now_str,
        }
        tickets.append(ticket)
        save_json(SUPPORT_FILE, tickets)
        ticket_id = ticket["id"]

    tg_handle = f"@{payload.username}" if payload.username else "без @username"
    text = (
        f"📩 <b>Нове звернення #{ticket_id}</b>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"👤 Гравець: <b>{payload.nickname or 'не задано'}</b> ({tg_handle})\n"
        f"🆔 TG ID: <code>{payload.tg_id}</code>\n"
        f"💬 Текст:\n<blockquote>{clean_msg}</blockquote>\n\n"
        f"✍️ Відповісти: <code>/reply {payload.tg_id} Текст</code>\n"
        f"🏷 Змінити нік: <code>/set_nick {payload.tg_id} НовийНік</code>"
    )
    reply_markup = {
        "inline_keyboard": [
            [
                {"text": "📊 Статистика", "callback_data": "adm:stats:all"},
                {"text": "👥 Гравці", "callback_data": "adm:users"},
            ]
        ]
    }
    async with httpx.AsyncClient(timeout=10) as client:
        await client.post(
            f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage",
            json={
                "chat_id": ADMIN_ID,
                "text": text,
                "parse_mode": "HTML",
                "reply_markup": reply_markup,
            },
        )
    return {"ok": True, "ticket_id": ticket_id}


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=int(os.getenv("PORT", "8000")))