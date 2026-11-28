import asyncio
import json
import logging
import os
import random
import re
import string
import time
from datetime import datetime, timezone
from typing import Any, Optional

import aiohttp
import aiosqlite
from telegram import (
    BotCommand,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
    Update,
)
from telegram.constants import ParseMode
from telegram.error import TelegramError
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

# ==================== CONFIGURATION ====================
BOT_TOKEN = os.getenv("BOT_TOKEN", "YOUR_BOT_TOKEN_HERE")
ADMIN_IDS = {7513729138}  # Admin numeric Telegram User IDs
DB_PATH = os.getenv("DB_PATH", "otp_bot.db")

DEFAULT_PANEL_URL = os.getenv("NUMBER_PANEL_URL", "")
DEFAULT_PANEL_API_KEY = os.getenv("NUMBER_PANEL_API_KEY", "")

DEFAULT_WELCOME_IMAGE = os.getenv(
    "WELCOME_IMAGE",
    "https://images.unsplash.com/photo-1618005182384-a83a8bd57fbe?auto=format&fit=crop&w=1200&q=80",
)

OTP_SCAN_DELAY_SECONDS = 10

PLATFORM_KEYWORDS: dict[str, list[str]] = {
    "WhatsApp": ["whatsapp", "wa"],
    "Facebook": ["facebook", "fb", "meta"],
    "Google": ["google", "g-", "gmail", "accounts.google"],
    "UIDAI": ["uidai", "myaadhaar", "aadhaar", "aadhar"],
    "Flipkart": ["flipkart", "fkrt"],
    "Amazon": ["amazon", "amzn"],
    "Instagram": ["instagram", "insta", "ig"],
    "Telegram": ["telegram", "tg"],
}
PLATFORMS = list(PLATFORM_KEYWORDS.keys())

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger("KSHATRIYA_REAL_DEVICE_BOT")


# ==================== STYLING HELPERS ====================
SMALL_CAPS_MAP = {
    "a": "ᴀ", "b": "ʙ", "c": "ᴄ", "d": "ᴅ", "e": "ᴇ", "f": "ꜰ", "g": "ɢ",
    "h": "ʜ", "i": "ɪ", "j": "ᴊ", "k": "ᴋ", "l": "ʟ", "m": "ᴍ", "n": "ɴ",
    "o": "ᴏ", "p": "ᴘ", "q": "ǫ", "r": "ʀ", "s": "ꜱ", "t": "ᴛ", "u": "ᴜ",
    "v": "ᴠ", "w": "ᴡ", "x": "x", "y": "ʏ", "z": "ᴢ",
}


def sc(text: str) -> str:
    return "".join(SMALL_CAPS_MAP.get(ch.lower(), ch) for ch in text)


def is_admin(user_id: int) -> bool:
    return user_id in ADMIN_IDS


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


# ==================== REPLY KEYBOARDS ====================
def main_reply_keyboard(user_id: int) -> ReplyKeyboardMarkup:
    rows = [
        [KeyboardButton("📱 ɢᴇᴛ ɴᴜᴍʙᴇʀ"), KeyboardButton("🔐 ɢᴇᴛ ᴏᴛᴘ")],
        [KeyboardButton("💰 ᴍʏ ᴘᴏɪɴᴛꜱ"), KeyboardButton("🛒 ʙᴜʏ ᴘᴏɪɴᴛꜱ")],
        [KeyboardButton("🎁 ʀᴇꜰᴇʀ & ᴇᴀʀɴ"), KeyboardButton("🎟️ ʀᴇᴅᴇᴇᴍ ᴄᴏᴅᴇ")],
        [KeyboardButton("📊 ꜱᴛᴀᴛꜱ"), KeyboardButton("ℹ️ ʜᴇʟᴘ")],
    ]
    if is_admin(user_id):
        rows.append([KeyboardButton("👑 ᴀᴅᴍɪɴ ᴘᴀɴᴇʟ")])
    return ReplyKeyboardMarkup(rows, resize_keyboard=True, is_persistent=True)


def platform_reply_keyboard() -> ReplyKeyboardMarkup:
    rows = [
        [KeyboardButton("WhatsApp"), KeyboardButton("Facebook")],
        [KeyboardButton("Google"), KeyboardButton("UIDAI")],
        [KeyboardButton("Flipkart"), KeyboardButton("Amazon")],
        [KeyboardButton("Instagram"), KeyboardButton("Telegram")],
        [KeyboardButton("⬅️ ʙᴀᴄᴋ ᴛᴏ ᴍᴇɴᴜ")],
    ]
    return ReplyKeyboardMarkup(rows, resize_keyboard=True, one_time_keyboard=False)


def admin_reply_keyboard() -> ReplyKeyboardMarkup:
    rows = [
        [KeyboardButton("📈 ʙᴏᴛ ꜱᴛᴀᴛꜱ"), KeyboardButton("📂 ᴜᴘʟᴏᴀᴅ ꜰɪʀᴇʙᴀꜱᴇ")],
        [KeyboardButton("🔄 5 ʀᴀɴᴅᴏᴍ ᴛᴏ ᴘᴀɴᴇʟ"), KeyboardButton("🔗 ꜱᴇᴛ ᴘᴀɴᴇʟ ʟɪɴᴋ")],
        [KeyboardButton("➕ ɢɪᴠᴇ ᴘᴏɪɴᴛꜱ"), KeyboardButton("🎫 ɢᴇɴ ɢɪꜰᴛ ᴄᴏᴅᴇ")],
        [KeyboardButton("📢 ʙʀᴏᴀᴅᴄᴀꜱᴛ"), KeyboardButton("⚙️ ꜱᴇᴛ ᴘᴏɪɴᴛꜱ/ᴘʀɪᴄᴇ")],
        [KeyboardButton("🏦 ꜱᴇᴛ ᴜᴘɪ"), KeyboardButton("🛡️ ꜱᴇᴛ ꜰᴏʀᴄᴇ ᴊᴏɪɴ")],
        [KeyboardButton("🖼️ ꜱᴇᴛ ᴡᴇʟᴄᴏᴍᴇ ɪᴍɢ"), KeyboardButton("💳 ᴘᴇɴᴅɪɴɢ ᴘᴀʏᴍᴇɴᴛꜱ")],
        [KeyboardButton("⬅️ ʙᴀᴄᴋ ᴛᴏ ᴍᴇɴᴜ")],
    ]
    return ReplyKeyboardMarkup(rows, resize_keyboard=True, is_persistent=True)


# ==================== DATABASE LAYER ====================
async def init_db() -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                username TEXT,
                first_name TEXT,
                points INTEGER DEFAULT 10,
                referred_by INTEGER,
                referral_count INTEGER DEFAULT 0,
                joined_at TEXT
            )
            """
        )
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
            """
        )
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS firebase_pool (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                db_url TEXT UNIQUE NOT NULL,
                label TEXT,
                in_panel INTEGER DEFAULT 0,
                added_to_panel_at TEXT
            )
            """
        )
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS panel_numbers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                db_url TEXT NOT NULL,
                device_id TEXT NOT NULL,
                phone_number TEXT NOT NULL,
                is_online INTEGER DEFAULT 1,
                number_visible INTEGER DEFAULT 1,
                assigned_to INTEGER,
                assigned_at TEXT,
                last_otp TEXT,
                last_platform TEXT,
                last_otp_at TEXT
            )
            """
        )
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS gift_codes (
                code TEXT PRIMARY KEY,
                points INTEGER NOT NULL,
                max_uses INTEGER DEFAULT 1,
                used_count INTEGER DEFAULT 0,
                created_at TEXT
            )
            """
        )
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS gift_redemptions (
                code TEXT,
                user_id INTEGER,
                redeemed_at TEXT,
                PRIMARY KEY (code, user_id)
            )
            """
        )
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS payment_requests (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                points_requested INTEGER NOT NULL,
                amount_inr REAL NOT NULL,
                photo_file_id TEXT NOT NULL,
                status TEXT DEFAULT 'pending',
                created_at TEXT,
                reviewed_by INTEGER,
                reviewed_at TEXT
            )
            """
        )

        defaults = {
            "per_otp_points": "2",
            "per_refer_points": "5",
            "point_price_inr": "1.0",
            "upi_id": "set-upi@okaxis",
            "force_channels": "",
            "welcome_image": DEFAULT_WELCOME_IMAGE,
            "panel_url": DEFAULT_PANEL_URL,
            "panel_api_key": DEFAULT_PANEL_API_KEY,
        }
        for k, v in defaults.items():
            await db.execute(
                "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)",
                (k, v),
            )
        await db.commit()


async def get_setting(key: str) -> str:
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("SELECT value FROM settings WHERE key = ?", (key,))
        row = await cur.fetchone()
        return row[0] if row else ""


async def set_setting(key: str, value: str) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )
        await db.commit()


async def ensure_user(
    user_id: int, username: Optional[str], first_name: Optional[str], ref_id: Optional[int] = None
) -> tuple[dict[str, Any], bool]:
    is_new = False
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT * FROM users WHERE user_id = ?", (user_id,))
        existing = await cur.fetchone()

        if existing is None:
            is_new = True
            valid_ref = ref_id if (ref_id and ref_id != user_id) else None
            await db.execute(
                """
                INSERT INTO users (user_id, username, first_name, points, referred_by, referral_count, joined_at)
                VALUES (?, ?, ?, 10, ?, 0, ?)
                """,
                (user_id, username or "", first_name or "User", valid_ref, now_iso()),
            )
            if valid_ref:
                ref_cur = await db.execute("SELECT user_id FROM users WHERE user_id = ?", (valid_ref,))
                if await ref_cur.fetchone():
                    refer_pts = int(await get_setting("per_refer_points") or "5")
                    await db.execute(
                        "UPDATE users SET points = points + ?, referral_count = referral_count + 1 WHERE user_id = ?",
                        (refer_pts, valid_ref),
                    )
            await db.commit()
            cur = await db.execute("SELECT * FROM users WHERE user_id = ?", (user_id,))
            existing = await cur.fetchone()
        else:
            await db.execute(
                "UPDATE users SET username = ?, first_name = ? WHERE user_id = ?",
                (username or "", first_name or "User", user_id),
            )
            await db.commit()

        return dict(existing), is_new


async def add_points(user_id: int, delta: int) -> int:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "UPDATE users SET points = MAX(0, points + ?) WHERE user_id = ?",
            (delta, user_id),
        )
        await db.commit()
        cur = await db.execute("SELECT points FROM users WHERE user_id = ?", (user_id,))
        row = await cur.fetchone()
        return int(row[0]) if row else 0


# ==================== REAL FIREBASE DEVICE & PHONE PARSER ====================
def is_valid_rtdb_url(url: str) -> bool:
    u = url.strip().lower()
    return u.startswith("https://") and ("firebaseio.com" in u or "firebasedatabase.app" in u)


def normalize_rtdb_url(raw: str) -> str:
    url = raw.strip().rstrip("/")
    url = re.sub(r"^\d+[\).\-\s]+", "", url).strip()
    if url and not url.startswith("http"):
        url = "https://" + url
    return url


def extract_real_phone(obj: dict[str, Any]) -> Optional[str]:
    """
    Extracts only genuine phone numbers from common device/SIM fields;
    never synthesizes fake/hash numbers.
    """
    candidate_keys = [
        "phone",
        "phone_number",
        "phoneNumber",
        "mobile",
        "mobile_number",
        "sim_number",
        "simNumber",
        "number",
    ]
    for k in candidate_keys:
        val = obj.get(k)
        if val is None:
            continue
        s = str(val).strip()
        digits = re.sub(r"[^\d+]", "", s)
        pure_digits = re.sub(r"\D", "", digits)
        if 7 <= len(pure_digits) <= 15:
            return digits if digits.startswith("+") else f"+{pure_digits}"
    return None


def is_device_online_and_visible(obj: dict[str, Any]) -> bool:
    # Check explicit online flags if present
    online_val = obj.get("online")
    if online_val is None:
        online_val = obj.get("is_online")
    if online_val is None:
        status_val = str(obj.get("status") or "").strip().lower()
        if status_val in ("offline", "disconnected", "dead", "inactive"):
            return False
        online_flag = True
    else:
        if isinstance(online_val, bool):
            online_flag = online_val
        else:
            online_flag = str(online_val).strip().lower() in ("1", "true", "online", "active", "yes")

    # Check visibility flags if present
    vis_val = obj.get("visible")
    if vis_val is None:
        vis_val = obj.get("number_visible")
    if vis_val is None:
        visible_flag = True
    else:
        if isinstance(vis_val, bool):
            visible_flag = vis_val
        else:
            visible_flag = str(vis_val).strip().lower() not in ("0", "false", "hidden", "no")

    return online_flag and visible_flag


async def fetch_rtdb_json(session: aiohttp.ClientSession, db_url: str) -> Optional[dict[str, Any]]:
    if not is_valid_rtdb_url(db_url):
        return None
    clean_url = db_url.rstrip("/")
    endpoint = clean_url if clean_url.endswith(".json") else f"{clean_url}/.json"
    try:
        async with session.get(endpoint, timeout=aiohttp.ClientTimeout(total=6)) as resp:
            if resp.status != 200:
                return None
            data = await resp.json(content_type=None)
            return data if isinstance(data, dict) else None
    except Exception:
        return None


def extract_device_entries(data: dict[str, Any]) -> list[tuple[str, str]]:
    """
    Scans RTDB JSON for device dicts containing an online/visible flag and a real phone number.
    Returns list of (device_id, real_phone_number).
    """
    found: list[tuple[str, str]] = []

    def walk(node: Any, path_key: str = "device") -> None:
        if isinstance(node, dict):
            phone = extract_real_phone(node)
            if phone and is_device_online_and_visible(node):
                dev_id = str(node.get("device_id") or node.get("id") or path_key).strip()
                found.append((dev_id, phone))
            for k, v in node.items():
                if k not in ("messages", "sms", "otp", "otps", "logs"):
                    walk(v, str(k))
        elif isinstance(node, list):
            for idx, item in enumerate(node):
                walk(item, f"{path_key}_{idx}")

    walk(data, "device")
    # Deduplicate by phone number while keeping order
    seen_phones: set[str] = set()
    unique: list[tuple[str, str]] = []
    for dev_id, phone in found:
        if phone not in seen_phones:
            seen_phones.add(phone)
            unique.append((dev_id, phone))
    return unique


async def push_random_firebase_accounts_to_panel(count: int = 5) -> dict[str, Any]:
    panel_url = (await get_setting("panel_url")).strip()
    panel_api_key = (await get_setting("panel_api_key")).strip()

    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT * FROM firebase_pool")
        all_rows = [dict(r) for r in await cur.fetchall()]

    valid_rows = [r for r in all_rows if is_valid_rtdb_url(r["db_url"])]
    if not valid_rows:
        return {
            "selected": 0,
            "real_devices_found": 0,
            "invalid_or_non_rtdb": len(all_rows),
            "panel_url": panel_url,
        }

    selected = random.sample(valid_rows, k=min(count, len(valid_rows)))
    selected_urls = [item["db_url"] for item in selected]

    if panel_url:
        headers = {"Content-Type": "application/json"}
        if panel_api_key:
            headers["Authorization"] = f"Bearer {panel_api_key}"
        try:
            async with aiohttp.ClientSession() as session:
                async with session.post(
                    panel_url,
                    json={"accounts": selected_urls, "count": len(selected_urls)},
                    headers=headers,
                    timeout=aiohttp.ClientTimeout(total=8),
                ) as _:
                    pass
        except Exception as exc:
            logger.warning(f"External panel POST failed: {exc}")

    real_devices_found = 0
    async with aiohttp.ClientSession() as session:
        async with aiosqlite.connect(DB_PATH) as db:
            for item in selected:
                db_url = item["db_url"]
                await db.execute(
                    "UPDATE firebase_pool SET in_panel = 1, added_to_panel_at = ? WHERE id = ?",
                    (now_iso(), item["id"]),
                )
                data = await fetch_rtdb_json(session, db_url)
                if not data:
                    continue

                devices = extract_device_entries(data)
                for dev_id, phone in devices:
                    existing = await (
                        await db.execute(
                            "SELECT id FROM panel_numbers WHERE phone_number = ?",
                            (phone,),
                        )
                    ).fetchone()
                    if not existing:
                        await db.execute(
                            """
                            INSERT INTO panel_numbers
                            (db_url, device_id, phone_number, is_online, number_visible)
                            VALUES (?, ?, ?, 1, 1)
                            """,
                            (db_url, dev_id, phone),
                        )
                        real_devices_found += 1
            await db.commit()

    return {
        "selected": len(selected),
        "real_devices_found": real_devices_found,
        "invalid_or_non_rtdb": len(all_rows) - len(valid_rows),
        "panel_url": panel_url,
    }


async def get_assigned_number(user_id: int) -> Optional[dict[str, Any]]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            """
            SELECT * FROM panel_numbers
            WHERE assigned_to = ? AND is_online = 1 AND number_visible = 1
            ORDER BY assigned_at DESC, id DESC LIMIT 1
            """,
            (user_id,),
        )
        row = await cur.fetchone()
        return dict(row) if row else None


async def assign_next_real_number(user_id: int) -> Optional[dict[str, Any]]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        # Release previous assignment for this user so clicking Get Number picks a fresh real device
        await db.execute(
            "UPDATE panel_numbers SET assigned_to = NULL, assigned_at = NULL WHERE assigned_to = ?",
            (user_id,),
        )

        free_row = await (
            await db.execute(
                """
                SELECT * FROM panel_numbers
                WHERE assigned_to IS NULL AND is_online = 1 AND number_visible = 1
                ORDER BY RANDOM() LIMIT 1
                """
            )
        ).fetchone()

        if not free_row:
            await db.commit()
            return None

        await db.execute(
            "UPDATE panel_numbers SET assigned_to = ?, assigned_at = ? WHERE id = ?",
            (user_id, now_iso(), free_row["id"]),
        )
        await db.commit()

        updated = await (
            await db.execute("SELECT * FROM panel_numbers WHERE id = ?", (free_row["id"],))
        ).fetchone()
        return dict(updated) if updated else None


# ==================== 10s DELAY + PLATFORM OTP SCANNER ====================
def extract_platform_otp(sender: str, body: str, platform: str) -> Optional[str]:
    combined = f"{sender or ''} {body or ''}".lower()
    keywords = PLATFORM_KEYWORDS.get(platform, [platform.lower()])

    if not any(kw in combined for kw in keywords):
        return None

    contextual_match = re.search(
        r"(?:otp|code|pin|verification|verify|passcode)[^\d]{0,12}(\d{4,8})\b",
        body or "",
        flags=re.IGNORECASE,
    )
    if contextual_match:
        return contextual_match.group(1)

    digit_match = re.search(r"\b(\d{4,8})\b", body or "")
    return digit_match.group(1) if digit_match else None


def _find_device_node_by_id(data: dict[str, Any], target_dev_id: str) -> Optional[dict[str, Any]]:
    def search(node: Any, key_name: str = "") -> Optional[dict[str, Any]]:
        if isinstance(node, dict):
            dev_id = str(node.get("device_id") or node.get("id") or key_name).strip()
            if dev_id == target_dev_id:
                return node
            for k, v in node.items():
                res = search(v, str(k))
                if res is not None:
                    return res
        elif isinstance(node, list):
            for idx, item in enumerate(node):
                res = search(item, f"{key_name}_{idx}")
                if res is not None:
                    return res
        return None

    return search(data)


async def scan_otp_after_10s(
    num_row: dict[str, Any], platform: str, request_started_ts: float
) -> tuple[str, Optional[str]]:
    await asyncio.sleep(OTP_SCAN_DELAY_SECONDS)

    db_url = str(num_row.get("db_url") or "")
    device_id = str(num_row.get("device_id") or "")

    async with aiohttp.ClientSession() as session:
        data = await fetch_rtdb_json(session, db_url)

    if not data:
        return "unreachable", None

    dev_obj = _find_device_node_by_id(data, device_id)
    if not isinstance(dev_obj, dict):
        return "not_found", None

    if not is_device_online_and_visible(dev_obj):
        return "offline", None

    raw_msgs = dev_obj.get("messages") or dev_obj.get("sms") or dev_obj.get("otps") or {}
    msgs: list[dict[str, Any]] = []
    if isinstance(raw_msgs, dict):
        for _, v in raw_msgs.items():
            if isinstance(v, dict):
                msgs.append(v)
    elif isinstance(raw_msgs, list):
        for v in raw_msgs:
            if isinstance(v, dict):
                msgs.append(v)

    msgs.sort(key=lambda m: float(m.get("timestamp") or 0), reverse=True)

    for m in msgs[:25]:
        ts = float(m.get("timestamp") or 0)
        if ts > 1e12:
            ts = ts / 1000.0
        if ts and ts < (request_started_ts - 90):
            continue

        sender = str(m.get("sender") or m.get("from") or m.get("title") or "")
        body = str(m.get("body") or m.get("message") or m.get("text") or m.get("otp") or "")
        otp = extract_platform_otp(sender, body, platform)
        if otp:
            return "ok", otp

    return "not_found", None


# ==================== FORCE JOIN & WELCOME ====================
async def check_force_join(user_id: int, context: ContextTypes.DEFAULT_TYPE) -> list[str]:
    raw_channels = (await get_setting("force_channels")).strip()
    if not raw_channels:
        return []

    channels = [c.strip() for c in raw_channels.split(",") if c.strip()]
    not_joined = []

    for ch in channels:
        chat_target = int(ch) if ch.lstrip("-").isdigit() else ch
        try:
            member = await context.bot.get_chat_member(chat_id=chat_target, user_id=user_id)
            if member.status in ("left", "kicked"):
                not_joined.append(ch)
        except TelegramError as exc:
            logger.warning(f"Force join check failed for {ch}: {exc}")
            not_joined.append(ch)

    return not_joined


async def send_force_join_prompt(update: Update, missing_channels: list[str]) -> None:
    lines = [
        f"🔒 *{sc('force join required')}*",
        "",
        "Bot ko use karne ke liye niche diye gaye channel(s) join karein:",
    ]
    for ch in missing_channels:
        clean = ch.lstrip("@")
        lines.append(f"• {ch} (https://t.me/{clean})")
    lines.append("")
    lines.append("Join karne ke baad `/start` ya koi button dabayein.")

    if update.message:
        await update.message.reply_text(
            "\n".join(lines),
            parse_mode=ParseMode.MARKDOWN,
            disable_web_page_preview=True,
        )


async def send_welcome(update: Update, context: ContextTypes.DEFAULT_TYPE, user_id: int) -> None:
    if not update.message:
        return

    welcome_img = (await get_setting("welcome_image")).strip() or DEFAULT_WELCOME_IMAGE
    per_otp = await get_setting("per_otp_points")
    per_ref = await get_setting("per_refer_points")

    caption = (
        f"⚡ *{sc('welcome to instant otp hub')}* ⚡\n\n"
        f"✨ *ꜰᴇᴀᴛᴜʀᴇꜱ:*\n"
        f"├ 📱 ʀᴇᴀʟ ᴏɴʟɪɴᴇ ᴅᴇᴠɪᴄᴇ ɴᴜᴍʙᴇʀ ᴀꜱꜱɪɢɴᴍᴇɴᴛ\n"
        f"├ ⏱️ 10ꜱ ᴘʟᴀᴛꜰᴏʀᴍ ᴏᴛᴘ ꜱᴄᴀɴ & ᴅᴇʟɪᴠᴇʀʏ\n"
        f"├ 🎁 ʀᴇꜰᴇʀ & ᴇᴀʀɴ: *{per_ref} ᴘᴏɪɴᴛꜱ* / ʀᴇꜰᴇʀ\n"
        f"├ 💎 ᴏᴛᴘ ᴄᴏꜱᴛ: *{per_otp} ᴘᴏɪɴᴛꜱ* / ᴏᴛᴘ\n"
        f"└ 💳 ᴜᴘɪ ᴘᴏɪɴᴛꜱ ʙᴜʏ & ɢɪꜰᴛ ᴄᴏᴅᴇꜱ\n\n"
        f"🛠️ *ᴅᴇᴠᴇʟᴏᴘᴇᴅ ʙʏ :- @KSHATRIYA_OP*"
    )

    kb = main_reply_keyboard(user_id)
    try:
        if os.path.exists(welcome_img):
            with open(welcome_img, "rb") as photo_file:
                await update.message.reply_photo(
                    photo=photo_file,
                    caption=caption,
                    parse_mode=ParseMode.MARKDOWN,
                    reply_markup=kb,
                )
        else:
            await update.message.reply_photo(
                photo=welcome_img,
                caption=caption,
                parse_mode=ParseMode.MARKDOWN,
                reply_markup=kb,
            )
    except Exception:
        await update.message.reply_text(
            caption,
            parse_mode=ParseMode.MARKDOWN,
            reply_markup=kb,
        )
# ==================== USER ACTIONS ====================
async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user or not update.message:
        return

    ref_id = None
    if context.args:
        try:
            ref_id = int(context.args[0])
        except ValueError:
            ref_id = None

    await ensure_user(user.id, user.username, user.first_name, ref_id)
    missing = await check_force_join(user.id, context)
    if missing:
        await send_force_join_prompt(update, missing)
        return

    await send_welcome(update, context, user.id)


async def action_get_number(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user or not update.message:
        return

    num = await assign_next_real_number(user.id)
    if not num:
        await update.message.reply_text(
            f"❌ *{sc('no real online number found')}*\n\n"
            "Abhi koi real phone number aur online device available nahi hai.\n"
            "Admin ensure karein ki valid Firebase RTDB URLs (`https://...firebaseio.com`) upload kiye gaye hon aur unme `phone`/`online` data ho.",
            parse_mode=ParseMode.MARKDOWN,
            reply_markup=main_reply_keyboard(user.id),
        )
        return

    await update.message.reply_text(
        f"📱 *{sc('real device assigned')}*\n\n"
        f"├ 📞 *ɴᴜᴍʙᴇʀ:* `{num['phone_number']}`\n"
        f"├ 📲 *ᴅᴇᴠɪᴄᴇ:* `{num['device_id']}`\n"
        f"├ 🟢 *ꜱᴛᴀᴛᴜꜱ:* Online & Visible\n"
        f"└ 👇 Ab *🔐 ɢᴇᴛ ᴏᴛᴘ* dabayein aur platform select karein.",
        parse_mode=ParseMode.MARKDOWN,
        reply_markup=main_reply_keyboard(user.id),
    )


async def action_ask_platform(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user or not update.message:
        return

    num = await get_assigned_number(user.id)
    if not num:
        await update.message.reply_text(
            f"⚠️ *{sc('no active number')}*\n\n"
            "Pehle *📱 ɢᴇᴛ ɴᴜᴍʙᴇʀ* dabakar ek online device number lein.",
            parse_mode=ParseMode.MARKDOWN,
            reply_markup=main_reply_keyboard(user.id),
        )
        return

    await update.message.reply_text(
        f"🎯 *{sc('select platform')}*\n\n"
        f"Number: `{num['phone_number']}` (`{num['device_id']}`)\n"
        "Niche keyboard buttons mein se platform chunein. Selection ke **10 second** baad device scan hoga:",
        parse_mode=ParseMode.MARKDOWN,
        reply_markup=platform_reply_keyboard(),
    )


async def action_deliver_otp(update: Update, context: ContextTypes.DEFAULT_TYPE, platform: str) -> None:
    user = update.effective_user
    if not user or not update.message:
        return

    user_data, _ = await ensure_user(user.id, user.username, user.first_name)
    otp_cost = int(await get_setting("per_otp_points") or "2")

    if int(user_data["points"]) < otp_cost:
        await update.message.reply_text(
            f"💸 *{sc('insufficient points')}*\n\n"
            f"Required: *{otp_cost} points* | Balance: *{user_data['points']} points*",
            parse_mode=ParseMode.MARKDOWN,
            reply_markup=main_reply_keyboard(user.id),
        )
        return

    num = await get_assigned_number(user.id)
    if not num:
        await update.message.reply_text(
            f"⚠️ *{sc('no active number')}*\n\n"
            "Kripya *📱 ɢᴇᴛ ɴᴜᴍʙᴇʀ* se number assign karein.",
            parse_mode=ParseMode.MARKDOWN,
            reply_markup=main_reply_keyboard(user.id),
        )
        return

    started_ts = time.time()
    status_msg = await update.message.reply_text(
        f"⏳ *{sc('scanning device in 10s')}*\n\n"
        f"├ 📞 *ɴᴜᴍʙᴇʀ:* `{num['phone_number']}`\n"
        f"├ 📲 *ᴅᴇᴠɪᴄᴇ:* `{num['device_id']}`\n"
        f"├ 🌐 *ᴘʟᴀᴛꜰᴏʀᴍ:* *{platform}*\n"
        f"└ ⏱️ 10 second baad *{platform}* ki OTP scan hogi...",
        parse_mode=ParseMode.MARKDOWN,
        reply_markup=main_reply_keyboard(user.id),
    )

    code_status, otp_code = await scan_otp_after_10s(num, platform, started_ts)

    if code_status == "offline":
        await status_msg.edit_text(
            f"🔴 *{sc('device offline')}*\n\nDevice `{num['device_id']}` abhi offline hai (0 points deducted).",
            parse_mode=ParseMode.MARKDOWN,
        )
        return

    if code_status != "ok" or not otp_code:
        await status_msg.edit_text(
            f"📭 *{sc('no matching otp found')}*\n\n"
            f"Device `{num['device_id']}` par *{platform}* ki koi live OTP nahi mili (0 points deducted).",
            parse_mode=ParseMode.MARKDOWN,
        )
        return

    new_bal = await add_points(user.id, -otp_cost)
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "UPDATE panel_numbers SET last_otp = ?, last_platform = ?, last_otp_at = ? WHERE id = ?",
            (otp_code, platform, now_iso(), num["id"]),
        )
        await db.commit()

    await status_msg.edit_text(
        f"✅ *{sc('otp delivered')}*\n\n"
        f"├ 🌐 *ᴘʟᴀᴛꜰᴏʀᴍ:* *{platform}*\n"
        f"├ 📞 *ɴᴜᴍʙᴇʀ:* `{num['phone_number']}`\n"
        f"├ 🔐 *ᴏᴛᴘ ᴄᴏᴅᴇ:* `{otp_code}`\n"
        f"├ ➖ *ᴅᴇᴅᴜᴄᴛᴇᴅ:* {otp_cost} points\n"
        f"└ 💰 *ʙᴀʟᴀɴᴄᴇ:* *{new_bal} points*",
        parse_mode=ParseMode.MARKDOWN,
    )


async def action_my_points(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user or not update.message:
        return
    u, _ = await ensure_user(user.id, user.username, user.first_name)
    await update.message.reply_text(
        f"💰 *{sc('your wallet')}*\n\n"
        f"├ 🆔 *ᴜꜱᴇʀ ɪᴅ:* `{user.id}`\n"
        f"├ 💎 *ᴘᴏɪɴᴛꜱ:* *{u['points']}*\n"
        f"└ 👥 *ʀᴇꜰᴇʀʀᴀʟꜱ:* *{u['referral_count']}*",
        parse_mode=ParseMode.MARKDOWN,
        reply_markup=main_reply_keyboard(user.id),
    )


async def action_refer(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user or not update.message:
        return
    u, _ = await ensure_user(user.id, user.username, user.first_name)
    per_ref = await get_setting("per_refer_points") or "5"
    bot_username = context.bot.username or "YourBotUsername"
    ref_link = f"https://t.me/{bot_username}?start={user.id}"

    await update.message.reply_text(
        f"🎁 *{sc('refer & earn')}*\n\n"
        f"Har naye referral par *{per_ref} points* milenge!\n"
        f"Total Referrals: *{u['referral_count']}*\n\n"
        f"🔗 *ʀᴇꜰᴇʀ ʟɪɴᴋ:*\n`{ref_link}`",
        parse_mode=ParseMode.MARKDOWN,
        reply_markup=main_reply_keyboard(user.id),
    )


async def action_buy_points_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user or not update.message:
        return
    upi_id = await get_setting("upi_id")
    price_inr = await get_setting("point_price_inr")

    context.user_data["awaiting_payment_ss"] = True
    await update.message.reply_text(
        f"🛒 *{sc('buy points via upi')}*\n\n"
        f"├ 🏦 *ᴜᴘɪ ɪᴅ:* `{upi_id}`\n"
        f"├ 💵 *ʀᴀᴛᴇ:* ₹{price_inr} per point\n"
        f"└ 📸 *ꜱᴛᴇᴘ:* UPI payment karke **screenshot** yahan bhejein.",
        parse_mode=ParseMode.MARKDOWN,
        reply_markup=main_reply_keyboard(user.id),
    )


async def action_redeem_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user or not update.message:
        return
    context.user_data["awaiting_gift_code"] = True
    await update.message.reply_text(
        f"🎟️ *{sc('redeem gift code')}*\n\nApna gift code bhejein:",
        parse_mode=ParseMode.MARKDOWN,
        reply_markup=main_reply_keyboard(user.id),
    )


async def action_stats(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user or not update.message:
        return
    async with aiosqlite.connect(DB_PATH) as db:
        total_users = (await (await db.execute("SELECT COUNT(*) FROM users")).fetchone())[0]
        pool_cnt = (await (await db.execute("SELECT COUNT(*) FROM firebase_pool")).fetchone())[0]
        panel_cnt = (
            await (
                await db.execute("SELECT COUNT(*) FROM panel_numbers WHERE is_online=1 AND number_visible=1")
            ).fetchone()
        )[0]

    await update.message.reply_text(
        f"📊 *{sc('live bot stats')}*\n\n"
        f"├ 👥 *ᴜꜱᴇʀꜱ:* *{total_users}*\n"
        f"├ 🔥 *ꜰɪʀᴇʙᴀꜱᴇ ᴘᴏᴏʟ:* *{pool_cnt}*\n"
        f"└ 📱 *ʀᴇᴀʟ ᴏɴʟɪɴᴇ ɴᴜᴍʙᴇʀꜱ:* *{panel_cnt}*",
        parse_mode=ParseMode.MARKDOWN,
        reply_markup=main_reply_keyboard(user.id),
    )


async def action_help(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user or not update.message:
        return
    await update.message.reply_text(
        f"ℹ️ *{sc('how to use')}*\n\n"
        "1. *📱 ɢᴇᴛ ɴᴜᴍʙᴇʀ* se real online device number lein.\n"
        "2. *🔐 ɢᴇᴛ ᴏᴛᴘ* dabayein aur platform chunein.\n"
        "3. 10 second baad matching OTP mil jayega.\n\n"
        "🛠️ *ᴅᴇᴠᴇʟᴏᴘᴇᴅ ʙʏ :- @KSHATRIYA_OP*",
        parse_mode=ParseMode.MARKDOWN,
        reply_markup=main_reply_keyboard(user.id),
    )
# ==================== ADMIN PANEL ====================
async def open_admin_panel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user or not update.message or not is_admin(user.id):
        return
    context.user_data.pop("admin_state", None)
    await update.message.reply_text(
        f"👑 *{sc('admin control panel')}*\n\nNiche buttons se sabhi actions chalayein:",
        parse_mode=ParseMode.MARKDOWN,
        reply_markup=admin_reply_keyboard(),
    )


async def admin_bot_stats(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user or not update.message or not is_admin(user.id):
        return

    async with aiosqlite.connect(DB_PATH) as db:
        total_users = (await (await db.execute("SELECT COUNT(*) FROM users")).fetchone())[0]
        total_points = (await (await db.execute("SELECT COALESCE(SUM(points), 0) FROM users")).fetchone())[0]
        pool_cnt = (await (await db.execute("SELECT COUNT(*) FROM firebase_pool")).fetchone())[0]
        in_panel_pool = (await (await db.execute("SELECT COUNT(*) FROM firebase_pool WHERE in_panel=1")).fetchone())[0]
        panel_nums = (await (await db.execute("SELECT COUNT(*) FROM panel_numbers WHERE is_online=1 AND number_visible=1")).fetchone())[0]
        pending_pay = (await (await db.execute("SELECT COUNT(*) FROM payment_requests WHERE status='pending'")).fetchone())[0]

    panel_url = (await get_setting("panel_url")) or "Local Panel Store"
    per_otp = await get_setting("per_otp_points")
    per_ref = await get_setting("per_refer_points")
    price_inr = await get_setting("point_price_inr")
    upi_id = await get_setting("upi_id")
    force_ch = (await get_setting("force_channels")) or "None"

    await update.message.reply_text(
        f"📈 *{sc('admin system status')}*\n\n"
        f"├ 👥 *ᴜꜱᴇʀꜱ:* *{total_users}*\n"
        f"├ 💎 *ᴛᴏᴛᴀʟ ᴘᴏɪɴᴛꜱ:* *{total_points}*\n"
        f"├ 🔥 *ꜰɪʀᴇʙᴀꜱᴇ ᴘᴏᴏʟ:* *{pool_cnt}* (In Panel: *{in_panel_pool}*)\n"
        f"├ 📱 *ʀᴇᴀʟ ᴘᴀɴᴇʟ ɴᴜᴍʙᴇʀꜱ:* *{panel_nums}*\n"
        f"├ 🔗 *ᴘᴀɴᴇʟ ʟɪɴᴋ:* `{panel_url}`\n"
        f"├ 💳 *ᴘᴇɴᴅɪɴɢ ᴘᴀʏᴍᴇɴᴛꜱ:* *{pending_pay}*\n"
        f"├ 🎯 *ᴘᴇʀ ᴏᴛᴘ / ʀᴇꜰᴇʀ:* *{per_otp}* / *{per_ref}* pts\n"
        f"├ 💵 *ᴘᴏɪɴᴛ ᴘʀɪᴄᴇ:* ₹{price_inr}\n"
        f"├ 🏦 *ᴜᴘɪ ɪᴅ:* `{upi_id}`\n"
        f"└ 🛡️ *ꜰᴏʀᴄᴇ ᴊᴏɪɴ:* `{force_ch}`",
        parse_mode=ParseMode.MARKDOWN,
        reply_markup=admin_reply_keyboard(),
    )


async def admin_pending_payments(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user or not update.message or not is_admin(user.id):
        return

    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT * FROM payment_requests WHERE status='pending' ORDER BY id ASC LIMIT 10")
        rows = await cur.fetchall()

    if not rows:
        await update.message.reply_text("✅ Koi pending payment request nahi hai.", reply_markup=admin_reply_keyboard())
        return

    for r in rows:
        kb = InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton(f"✅ Approve (+{r['points_requested']} pts)", callback_data=f"pay_app_{r['id']}"),
                    InlineKeyboardButton("❌ Decline", callback_data=f"pay_dec_{r['id']}"),
                ]
            ]
        )
        await update.message.reply_photo(
            photo=r["photo_file_id"],
            caption=(
                f"💳 *ᴘᴀʏᴍᴇɴᴛ #{r['id']}*\n"
                f"├ 👤 *ᴜꜱᴇʀ ɪᴅ:* `{r['user_id']}`\n"
                f"├ 💎 *ᴘᴏɪɴᴛꜱ:* *{r['points_requested']}*\n"
                f"└ 💵 *ᴀᴍᴏᴜɴᴛ:* ₹{r['amount_inr']}"
            ),
            parse_mode=ParseMode.MARKDOWN,
            reply_markup=kb,
        )


async def handle_payment_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not query or not query.from_user:
        return
    if not is_admin(query.from_user.id):
        await query.answer("Admin only!", show_alert=True)
        return

    data = query.data or ""
    await query.answer()

    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        if data.startswith("pay_app_"):
            req_id = int(data.replace("pay_app_", ""))
            req = await (await db.execute("SELECT * FROM payment_requests WHERE id=?", (req_id,))).fetchone()
            if not req or req["status"] != "pending":
                await query.edit_message_caption(caption="⚠️ Already processed.")
                return
            await db.execute(
                "UPDATE payment_requests SET status='approved', reviewed_by=?, reviewed_at=? WHERE id=?",
                (query.from_user.id, now_iso(), req_id),
            )
            await db.commit()
            new_bal = await add_points(req["user_id"], int(req["points_requested"]))
            await query.edit_message_caption(
                caption=f"✅ Approved #{req_id} for `{req['user_id']}` (Balance: {new_bal}).",
                parse_mode=ParseMode.MARKDOWN,
            )
            try:
                await context.bot.send_message(
                    chat_id=req["user_id"],
                    text=f"🎉 Payment (#{req_id}) approved! *{req['points_requested']} points* added.",
                    parse_mode=ParseMode.MARKDOWN,
                )
            except TelegramError:
                pass

        elif data.startswith("pay_dec_"):
            req_id = int(data.replace("pay_dec_", ""))
            req = await (await db.execute("SELECT * FROM payment_requests WHERE id=?", (req_id,))).fetchone()
            if not req or req["status"] != "pending":
                await query.edit_message_caption(caption="⚠️ Already processed.")
                return
            await db.execute(
                "UPDATE payment_requests SET status='declined', reviewed_by=?, reviewed_at=? WHERE id=?",
                (query.from_user.id, now_iso(), req_id),
            )
            await db.commit()
            await query.edit_message_caption(
                caption=f"❌ Declined #{req_id} for `{req['user_id']}`.",
                parse_mode=ParseMode.MARKDOWN,
            )
            try:
                await context.bot.send_message(
                    chat_id=req["user_id"],
                    text=f"❌ Payment screenshot (#{req_id}) declined.",
                    parse_mode=ParseMode.MARKDOWN,
                )
            except TelegramError:
                pass


# ==================== DOCUMENT & PHOTO HANDLERS ====================
async def handle_document(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    msg = update.message
    if not user or not msg or not msg.document:
        return

    if is_admin(user.id) and context.user_data.get("admin_state") == "awaiting_firebase_file":
        doc = msg.document
        raw_bytes = await (await doc.get_file()).download_as_bytearray()
        text_data = raw_bytes.decode("utf-8", errors="ignore").strip()

        candidate_urls: list[str] = []
        try:
            parsed = json.loads(text_data)
            if isinstance(parsed, list):
                for item in parsed:
                    if isinstance(item, str):
                        candidate_urls.append(normalize_rtdb_url(item))
                    elif isinstance(item, dict):
                        candidate_urls.append(normalize_rtdb_url(str(item.get("url") or item.get("db_url") or "")))
        except json.JSONDecodeError:
            for line in text_data.splitlines():
                u = normalize_rtdb_url(line)
                if u:
                    candidate_urls.append(u)

        valid_urls = [u for u in candidate_urls if is_valid_rtdb_url(u)]
        ignored_count = len(candidate_urls) - len(valid_urls)

        added = 0
        skipped = 0
        async with aiosqlite.connect(DB_PATH) as db:
            for idx, u in enumerate(valid_urls):
                try:
                    await db.execute(
                        "INSERT INTO firebase_pool (db_url, label, in_panel) VALUES (?, ?, 0)",
                        (u, f"FB-{idx+1}"),
                    )
                    added += 1
                except aiosqlite.IntegrityError:
                    skipped += 1
            await db.commit()

        context.user_data.pop("admin_state", None)
        await msg.reply_text(
            f"🔥 *{sc('firebase rtdb import')}*\n\n"
            f"├ ✅ *ᴠᴀʟɪᴅ ʀᴛᴅʙ ᴀᴅᴅᴇᴅ:* *{added}*\n"
            f"├ ⏭️ *ᴅᴜᴘʟɪᴄᴀᴛᴇ:* *{skipped}*\n"
            f"├ 🚫 *ɴᴏɴ-ʀᴛᴅʙ ɪɢɴᴏʀᴇᴅ:* *{ignored_count}*\n"
            f"└ 💡 Sirf `firebaseio.com` / `firebasedatabase.app` URLs import kiye jaate hain.",
            parse_mode=ParseMode.MARKDOWN,
            reply_markup=admin_reply_keyboard(),
        )


async def handle_photo(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    msg = update.message
    if not user or not msg or not msg.photo:
        return

    photo_id = msg.photo[-1].file_id

    if is_admin(user.id) and context.user_data.get("admin_state") == "awaiting_welcome_image":
        await set_setting("welcome_image", photo_id)
        context.user_data.pop("admin_state", None)
        await msg.reply_text("🖼️ Welcome image update ho gayi!", reply_markup=admin_reply_keyboard())
        return

    if context.user_data.get("awaiting_payment_ss"):
        context.user_data.pop("awaiting_payment_ss", None)
        price_inr = float(await get_setting("point_price_inr") or "1.0")
        default_pts = 10
        amount_inr = round(default_pts * price_inr, 2)

        async with aiosqlite.connect(DB_PATH) as db:
            cur = await db.execute(
                """
                INSERT INTO payment_requests (user_id, points_requested, amount_inr, photo_file_id, status, created_at)
                VALUES (?, ?, ?, ?, 'pending', ?)
                """,
                (user.id, default_pts, amount_inr, photo_id, now_iso()),
            )
            await db.commit()
            req_id = cur.lastrowid

        await msg.reply_text(
            f"📸 *{sc('screenshot submitted')}*\n\nRequest ID: *#{req_id}* | User ID: `{user.id}`",
            parse_mode=ParseMode.MARKDOWN,
            reply_markup=main_reply_keyboard(user.id),
        )

        kb = InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton(f"✅ Approve (+{default_pts} pts)", callback_data=f"pay_app_{req_id}"),
                    InlineKeyboardButton("❌ Decline", callback_data=f"pay_dec_{req_id}"),
                ]
            ]
        )
        for adm_id in ADMIN_IDS:
            try:
                await context.bot.send_photo(
                    chat_id=adm_id,
                    photo=photo_id,
                    caption=(
                        f"🆕 *ᴘᴀʏᴍᴇɴᴛ ꜱꜱ #{req_id}*\n"
                        f"├ 👤 *ᴜꜱᴇʀ ɪᴅ:* `{user.id}`\n"
                        f"├ 💎 *ᴘᴏɪɴᴛꜱ:* *{default_pts}*\n"
                        f"└ 💵 *ᴀᴍᴏᴜɴᴛ:* ₹{amount_inr}"
                    ),
                    parse_mode=ParseMode.MARKDOWN,
                    reply_markup=kb,
                )
            except TelegramError:
                pass
# ==================== TEXT / REPLY BUTTON ROUTER ====================
async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    msg = update.message
    if not user or not msg or not msg.text:
        return

    text = msg.text.strip()
    await ensure_user(user.id, user.username, user.first_name)

    missing = await check_force_join(user.id, context)
    if missing:
        await send_force_join_prompt(update, missing)
        return

    if is_admin(user.id) and context.user_data.get("admin_state"):
        state = context.user_data.pop("admin_state")

        if state == "awaiting_panel_link":
            cleaned = "" if text.lower() in ("none", "off", "clear") else text
            await set_setting("panel_url", cleaned)
            await msg.reply_text(f"🔗 Panel link set to: `{cleaned or 'Local Panel Store'}`", parse_mode=ParseMode.MARKDOWN, reply_markup=admin_reply_keyboard())
            return

        if state == "awaiting_give_points":
            parts = text.split()
            if len(parts) == 2 and parts[0].lstrip("-").isdigit() and parts[1].lstrip("-").isdigit():
                target_id = int(parts[0])
                pts = int(parts[1])
                await ensure_user(target_id, None, "User")
                new_bal = await add_points(target_id, pts)
                await msg.reply_text(f"✅ User `{target_id}` ko *{pts} points* diye gaye. Balance: *{new_bal}*.", parse_mode=ParseMode.MARKDOWN, reply_markup=admin_reply_keyboard())
            else:
                await msg.reply_text("⚠️ Format: `<user_id> <points>`", parse_mode=ParseMode.MARKDOWN, reply_markup=admin_reply_keyboard())
            return

        if state == "awaiting_gift_gen":
            parts = text.split()
            if parts and parts[0].isdigit():
                pts = int(parts[0])
                max_uses = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 1
                code = "KSH-" + "".join(random.choices(string.ascii_uppercase + string.digits, k=8))
                async with aiosqlite.connect(DB_PATH) as db:
                    await db.execute(
                        "INSERT INTO gift_codes (code, points, max_uses, used_count, created_at) VALUES (?, ?, ?, 0, ?)",
                        (code, pts, max_uses, now_iso()),
                    )
                    await db.commit()
                await msg.reply_text(
                    f"🎫 *{sc('gift code generated')}*\n\n├ 🔑 `{code}`\n├ 💎 *{pts} pts*\n└ 🔢 *{max_uses} uses*",
                    parse_mode=ParseMode.MARKDOWN,
                    reply_markup=admin_reply_keyboard(),
                )
            else:
                await msg.reply_text("⚠️ Format: `<points> [max_uses]`", parse_mode=ParseMode.MARKDOWN, reply_markup=admin_reply_keyboard())
            return

        if state == "awaiting_broadcast":
            async with aiosqlite.connect(DB_PATH) as db:
                all_users = [r[0] for r in await (await db.execute("SELECT user_id FROM users")).fetchall()]
            sent = 0
            failed = 0
            for uid in all_users:
                try:
                    await context.bot.send_message(
                        chat_id=uid,
                        text=f"📢 *{sc('broadcast')}*\n\n{text}",
                        parse_mode=ParseMode.MARKDOWN,
                    )
                    sent += 1
                except TelegramError:
                    failed += 1
            await msg.reply_text(f"📢 Sent: *{sent}*, Failed: *{failed}*.", parse_mode=ParseMode.MARKDOWN, reply_markup=admin_reply_keyboard())
            return

        if state == "awaiting_rates":
            parts = text.split()
            if len(parts) == 3:
                await set_setting("per_otp_points", parts[0])
                await set_setting("per_refer_points", parts[1])
                await set_setting("point_price_inr", parts[2])
                await msg.reply_text(f"⚙️ Updated: OTP={parts[0]} | Refer={parts[1]} | Price=₹{parts[2]}", reply_markup=admin_reply_keyboard())
            else:
                await msg.reply_text("⚠️ Format: `<per_otp_points> <per_refer_points> <price_inr>`", parse_mode=ParseMode.MARKDOWN, reply_markup=admin_reply_keyboard())
            return

        if state == "awaiting_upi":
            await set_setting("upi_id", text)
            await msg.reply_text(f"🏦 UPI ID set to: `{text}`", parse_mode=ParseMode.MARKDOWN, reply_markup=admin_reply_keyboard())
            return

        if state == "awaiting_force_join":
            cleaned = "" if text.lower() in ("none", "off", "clear") else text
            await set_setting("force_channels", cleaned)
            await msg.reply_text(f"🛡️ Force Join set to: `{cleaned or 'Disabled'}`", parse_mode=ParseMode.MARKDOWN, reply_markup=admin_reply_keyboard())
            return

    if context.user_data.get("awaiting_gift_code"):
        context.user_data.pop("awaiting_gift_code")
        code = text.upper()
        async with aiosqlite.connect(DB_PATH) as db:
            db.row_factory = aiosqlite.Row
            gc = await (await db.execute("SELECT * FROM gift_codes WHERE code=?", (code,))).fetchone()
            if not gc:
                await msg.reply_text("❌ Invalid gift code.", reply_markup=main_reply_keyboard(user.id))
                return
            if gc["used_count"] >= gc["max_uses"]:
                await msg.reply_text("❌ Gift code limit reached.", reply_markup=main_reply_keyboard(user.id))
                return
            if await (await db.execute("SELECT 1 FROM gift_redemptions WHERE code=? AND user_id=?", (code, user.id))).fetchone():
                await msg.reply_text("⚠️ Already redeemed.", reply_markup=main_reply_keyboard(user.id))
                return
            await db.execute("INSERT INTO gift_redemptions (code, user_id, redeemed_at) VALUES (?, ?, ?)", (code, user.id, now_iso()))
            await db.execute("UPDATE gift_codes SET used_count = used_count + 1 WHERE code=?", (code,))
            await db.commit()
        new_bal = await add_points(user.id, int(gc["points"]))
        await msg.reply_text(f"🎉 *{gc['points']} points* added! Balance: *{new_bal}*.", parse_mode=ParseMode.MARKDOWN, reply_markup=main_reply_keyboard(user.id))
        return

    if text in PLATFORMS:
        await action_deliver_otp(update, context, text)
        return

    if text == "📱 ɢᴇᴛ ɴᴜᴍʙᴇʀ":
        await action_get_number(update, context)
    elif text == "🔐 ɢᴇᴛ ᴏᴛᴘ":
        await action_ask_platform(update, context)
    elif text == "💰 ᴍʏ ᴘᴏɪɴᴛꜱ":
        await action_my_points(update, context)
    elif text == "🛒 ʙᴜʏ ᴘᴏɪɴᴛꜱ":
        await action_buy_points_start(update, context)
    elif text == "🎁 ʀᴇꜰᴇʀ & ᴇᴀʀɴ":
        await action_refer(update, context)
    elif text == "🎟️ ʀᴇᴅᴇᴇᴍ ᴄᴏᴅᴇ":
        await action_redeem_start(update, context)
    elif text == "📊 ꜱᴛᴀᴛꜱ":
        await action_stats(update, context)
    elif text == "ℹ️ ʜᴇʟᴘ":
        await action_help(update, context)
    elif text == "👑 ᴀᴅᴍɪɴ ᴘᴀɴᴇʟ":
        await open_admin_panel(update, context)
    elif text == "⬅️ ʙᴀᴄᴋ ᴛᴏ ᴍᴇɴᴜ":
        context.user_data.pop("admin_state", None)
        await msg.reply_text("🏠 Main menu open ho gaya hai.", reply_markup=main_reply_keyboard(user.id))
    elif is_admin(user.id):
        if text == "📈 ʙᴏᴛ ꜱᴛᴀᴛꜱ":
            await admin_bot_stats(update, context)
        elif text == "📂 ᴜᴘʟᴏᴀᴅ ꜰɪʀᴇʙᴀꜱᴇ":
            context.user_data["admin_state"] = "awaiting_firebase_file"
            await msg.reply_text("📂 Firebase RTDB URLs (`https://...firebaseio.com`) ki `.txt` ya `.json` file upload karein:", reply_markup=admin_reply_keyboard())
        elif text == "🔄 5 ʀᴀɴᴅᴏᴍ ᴛᴏ ᴘᴀɴᴇʟ":
            res = await push_random_firebase_accounts_to_panel(count=5)
            await msg.reply_text(
                f"🔄 *{sc('panel sync result')}*\n\n"
                f"├ 🎲 *ʀᴀɴᴅᴏᴍ ʀᴛᴅʙ ꜱᴇʟᴇᴄᴛᴇᴅ:* *{res.get('selected', 0)}*\n"
                f"├ 📱 *ʀᴇᴀʟ ᴅᴇᴠɪᴄᴇꜱ ꜰᴏᴜɴᴅ:* *{res.get('real_devices_found', 0)}*\n"
                f"└ 🚫 *ɴᴏɴ-ʀᴛᴅʙ ɪɢɴᴏʀᴇᴅ:* *{res.get('invalid_or_non_rtdb', 0)}*",
                parse_mode=ParseMode.MARKDOWN,
                reply_markup=admin_reply_keyboard(),
            )
        elif text == "🔗 ꜱᴇᴛ ᴘᴀɴᴇʟ ʟɪɴᴋ":
            context.user_data["admin_state"] = "awaiting_panel_link"
            await msg.reply_text("🔗 Panel endpoint URL bhejein (`none` for local store):", reply_markup=admin_reply_keyboard())
        elif text == "➕ ɢɪᴠᴇ ᴘᴏɪɴᴛꜱ":
            context.user_data["admin_state"] = "awaiting_give_points"
            await msg.reply_text("➕ `<user_id> <points>` bhejein:", parse_mode=ParseMode.MARKDOWN, reply_markup=admin_reply_keyboard())
        elif text == "🎫 ɢᴇɴ ɢɪꜰᴛ ᴄᴏᴅᴇ":
            context.user_data["admin_state"] = "awaiting_gift_gen"
            await msg.reply_text("🎫 `<points> [max_uses]` bhejein:", parse_mode=ParseMode.MARKDOWN, reply_markup=admin_reply_keyboard())
        elif text == "📢 ʙʀᴏᴀᴅᴄᴀꜱᴛ":
            context.user_data["admin_state"] = "awaiting_broadcast"
            await msg.reply_text("📢 Broadcast message bhejein:", reply_markup=admin_reply_keyboard())
        elif text == "⚙️ ꜱᴇᴛ ᴘᴏɪɴᴛꜱ/ᴘʀɪᴄᴇ":
            context.user_data["admin_state"] = "awaiting_rates"
            await msg.reply_text("⚙️ `<per_otp_points> <per_refer_points> <price_inr>` bhejein:", parse_mode=ParseMode.MARKDOWN, reply_markup=admin_reply_keyboard())
        elif text == "🏦 ꜱᴇᴛ ᴜᴘɪ":
            context.user_data["admin_state"] = "awaiting_upi"
            await msg.reply_text("🏦 Nayi UPI ID bhejein:", reply_markup=admin_reply_keyboard())
        elif text == "🛡️ ꜱᴇᴛ ꜰᴏʀᴄᴇ ᴊᴏɪɴ":
            context.user_data["admin_state"] = "awaiting_force_join"
            await msg.reply_text("🛡️ `@channel` usernames (`none` for off):", parse_mode=ParseMode.MARKDOWN, reply_markup=admin_reply_keyboard())
        elif text == "🖼️ ꜱᴇᴛ ᴡᴇʟᴄᴏᴍᴇ ɪᴍɢ":
            context.user_data["admin_state"] = "awaiting_welcome_image"
            await msg.reply_text("🖼️ Welcome photo bhejein:", reply_markup=admin_reply_keyboard())
        elif text == "💳 ᴘᴇɴᴅɪɴɢ ᴘᴀʏᴍᴇɴᴛꜱ":
            await admin_pending_payments(update, context)
    else:
        await msg.reply_text("👇 Niche diye gaye keyboard buttons ka use karein.", reply_markup=main_reply_keyboard(user.id))


# ==================== STARTUP ====================
async def post_init(application: Application) -> None:
    await init_db()
    commands = [
        BotCommand("start", "Start bot & welcome banner"),
        BotCommand("number", "Get real online device number"),
        BotCommand("otp", "Select platform & scan OTP after 10s"),
        BotCommand("points", "Check points balance"),
        BotCommand("buy", "Buy points via UPI & send SS"),
        BotCommand("refer", "Referral link & rewards"),
        BotCommand("redeem", "Redeem gift code"),
        BotCommand("stats", "Bot live statistics"),
        BotCommand("help", "Usage instructions"),
        BotCommand("admin", "Open admin control panel"),
    ]
    await application.bot.set_my_commands(commands)


def main() -> None:
    if BOT_TOKEN == "YOUR_BOT_TOKEN_HERE":
        raise RuntimeError("BOT_TOKEN set karein.")

    app = Application.builder().token(BOT_TOKEN).post_init(post_init).build()

    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("number", action_get_number))
    app.add_handler(CommandHandler("otp", action_ask_platform))
    app.add_handler(CommandHandler("points", action_my_points))
    app.add_handler(CommandHandler("buy", action_buy_points_start))
    app.add_handler(CommandHandler("refer", action_refer))
    app.add_handler(CommandHandler("redeem", action_redeem_start))
    app.add_handler(CommandHandler("stats", action_stats))
    app.add_handler(CommandHandler("help", action_help))
    app.add_handler(CommandHandler("admin", open_admin_panel))

    app.add_handler(CallbackQueryHandler(handle_payment_callback, pattern=r"^pay_(app|dec)_\d+$"))
    app.add_handler(MessageHandler(filters.Document.ALL, handle_document))
    app.add_handler(MessageHandler(filters.PHOTO, handle_photo))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))

    logger.info("Bot running — Developed By :- @KSHATRIYA_OP")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()