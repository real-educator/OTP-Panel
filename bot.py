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

try:
    import firebase_admin
    from firebase_admin import credentials, db as firebase_db

    FIREBASE_SDK_AVAILABLE = True
except ImportError:
    FIREBASE_SDK_AVAILABLE = False

# ==================== CONFIGURATION ====================
BOT_TOKEN = os.getenv("BOT_TOKEN", "YOUR_BOT_TOKEN_HERE")
ADMIN_IDS = {7513729138}  # Admin numeric Telegram User IDs
DB_PATH = os.getenv("DB_PATH", "otp_bot.db")

# Firebase Realtime Database settings (apne project ke hisaab se set karein)
FIREBASE_DB_URL = os.getenv("FIREBASE_DB_URL", "")  # e.g. "https://your-project-default-rtdb.firebaseio.com"
FIREBASE_CRED_PATH = os.getenv("FIREBASE_CRED_PATH", "firebase_service_account.json")
FIREBASE_SMS_ROOT = os.getenv("FIREBASE_SMS_ROOT", "devices")  # path: devices/{device_id}/messages

# Default Welcome Image
DEFAULT_WELCOME_IMAGE = os.getenv(
    "WELCOME_IMAGE",
    "https://images.unsplash.com/photo-1618005182384-a83a8bd57fbe?auto=format&fit=crop&w=1200&q=80",
)

# OTP scan delay after user selects platform (10 seconds as requested)
OTP_SCAN_DELAY_SECONDS = 10

# Platform keywords & senders for matching incoming messages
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
logger = logging.getLogger("KSHATRIYA_REAL_OTP_BOT")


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


def init_firebase_if_configured() -> bool:
    """Initializes Firebase Admin Realtime Database if SDK & credentials exist."""
    if not FIREBASE_SDK_AVAILABLE or not FIREBASE_DB_URL:
        return False
    try:
        if not firebase_admin._apps:
            if os.path.exists(FIREBASE_CRED_PATH):
                cred = credentials.Certificate(FIREBASE_CRED_PATH)
                firebase_admin.initialize_app(cred, {"databaseURL": FIREBASE_DB_URL})
            else:
                logger.warning("Firebase service account file not found; using local fallback store.")
                return False
        return True
    except Exception as exc:
        logger.error(f"Firebase init error: {exc}")
        return False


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
        [KeyboardButton("➕ ɢɪᴠᴇ ᴘᴏɪɴᴛꜱ"), KeyboardButton("🎫 ɢᴇɴ ɢɪꜰᴛ ᴄᴏᴅᴇ")],
        [KeyboardButton("📢 ʙʀᴏᴀᴅᴄᴀꜱᴛ"), KeyboardButton("⚙️ ꜱᴇᴛ ᴘᴏɪɴᴛꜱ/ᴘʀɪᴄᴇ")],
        [KeyboardButton("🏦 ꜱᴇᴛ ᴜᴘɪ"), KeyboardButton("🔗 ꜱᴇᴛ ꜰᴏʀᴄᴇ ᴊᴏɪɴ")],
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
            CREATE TABLE IF NOT EXISTS firebase_accounts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                device_id TEXT NOT NULL,
                label TEXT,
                phone_number TEXT UNIQUE NOT NULL,
                is_online INTEGER DEFAULT 1,
                number_visible INTEGER DEFAULT 1,
                assigned_to INTEGER,
                assigned_at TEXT,
                last_otp TEXT,
                last_platform TEXT,
                last_otp_at TEXT,
                raw_json TEXT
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


async def get_assigned_number(user_id: int) -> Optional[dict[str, Any]]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            """
            SELECT * FROM firebase_accounts
            WHERE assigned_to = ? AND is_online = 1 AND number_visible = 1
            ORDER BY id DESC LIMIT 1
            """,
            (user_id,),
        )
        row = await cur.fetchone()
        return dict(row) if row else None


async def assign_new_number(user_id: int) -> Optional[dict[str, Any]]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            """
            SELECT * FROM firebase_accounts
            WHERE assigned_to = ? AND is_online = 1 AND number_visible = 1
            ORDER BY id DESC LIMIT 1
            """,
            (user_id,),
        )
        existing = await cur.fetchone()
        if existing:
            return dict(existing)

        free_cur = await db.execute(
            """
            SELECT * FROM firebase_accounts
            WHERE assigned_to IS NULL AND is_online = 1 AND number_visible = 1
            ORDER BY id ASC LIMIT 1
            """
        )
        free_row = await free_cur.fetchone()
        if not free_row:
            return None

        await db.execute(
            """
            UPDATE firebase_accounts
            SET assigned_to = ?, assigned_at = ?
            WHERE id = ?
            """,
            (user_id, now_iso(), free_row["id"]),
        )
        await db.commit()

        updated_cur = await db.execute("SELECT * FROM firebase_accounts WHERE id = ?", (free_row["id"],))
        updated = await updated_cur.fetchone()
        return dict(updated) if updated else None


# ==================== 10s DELAY + PLATFORM OTP SCANNER ====================
def extract_platform_otp(sender: str, body: str, platform: str) -> Optional[str]:
    """
    Checks whether `sender` or `body` belongs to `platform`, and extracts an OTP code.
    """
    combined = f"{sender or ''} {body or ''}".lower()
    keywords = PLATFORM_KEYWORDS.get(platform, [platform.lower()])

    if not any(kw in combined for kw in keywords):
        return None

    # Prefer explicit OTP/code/verification patterns first, fallback to 4-8 digit standalone token
    contextual_match = re.search(
        r"(?:otp|code|pin|verification|verify|passcode)[^\d]{0,12}(\d{4,8})\b",
        body or "",
        flags=re.IGNORECASE,
    )
    if contextual_match:
        return contextual_match.group(1)

    digit_match = re.search(r"\b(\d{4,8})\b", body or "")
    return digit_match.group(1) if digit_match else None


def _read_firebase_device_messages_sync(device_id: str) -> tuple[bool, list[dict[str, Any]]]:
    """
    Reads online status & recent messages for `device_id` from Firebase Realtime Database:
      devices/{device_id}/online -> bool
      devices/{device_id}/messages -> { msg_key: { sender, body, timestamp } }
    Returns (is_device_online, messages_list).
    """
    if not init_firebase_if_configured():
        return True, []

    ref = firebase_db.reference(f"{FIREBASE_SMS_ROOT}/{device_id}")
    data = ref.get() or {}
    if not isinstance(data, dict):
        return False, []

    is_online = bool(data.get("online", True))
    raw_msgs = data.get("messages") or {}
    msgs: list[dict[str, Any]] = []

    if isinstance(raw_msgs, dict):
        for _, item in raw_msgs.items():
            if isinstance(item, dict):
                msgs.append(item)
    elif isinstance(raw_msgs, list):
        for item in raw_msgs:
            if isinstance(item, dict):
                msgs.append(item)

    # Sort newest first if timestamp exists
    msgs.sort(key=lambda m: float(m.get("timestamp") or 0), reverse=True)
    return is_online, msgs


async def scan_device_otp_after_delay(
    account_row: dict[str, Any], platform: str, request_started_ts: float
) -> tuple[str, Optional[str]]:
    """
    Waits OTP_SCAN_DELAY_SECONDS (10s) after user requests OTP, then scans the device's
    incoming messages for an OTP matching `platform`.
    Returns status_code: ("ok", otp_code) | ("offline", None) | ("not_found", None)
    """
    await asyncio.sleep(OTP_SCAN_DELAY_SECONDS)

    device_id = str(account_row.get("device_id") or account_row.get("label") or "default_device")
    is_online, msgs = await asyncio.to_thread(_read_firebase_device_messages_sync, device_id)

    if not is_online:
        return "offline", None

    # 1. Check live messages from Firebase device (preferring messages arrived recently / around request)
    for m in msgs[:25]:
        ts = float(m.get("timestamp") or 0)
        # If timestamp is in ms (> 1e12), normalize to seconds
        if ts > 1e12:
            ts = ts / 1000.0
        # Allow messages from 90s before request up to now so slightly delayed SMS still match
        if ts and ts < (request_started_ts - 90):
            continue

        sender = str(m.get("sender") or "")
        body = str(m.get("body") or m.get("message") or m.get("text") or "")
        otp = extract_platform_otp(sender, body, platform)
        if otp:
            return "ok", otp

    # 2. Fallback check against stored/uploaded last_otp if its platform matches
    stored_platform = (account_row.get("last_platform") or "").strip().lower()
    stored_otp_raw = (account_row.get("last_otp") or "").strip()
    if stored_otp_raw and stored_platform == platform.lower():
        otp = extract_platform_otp(stored_platform, stored_otp_raw, platform)
        if otp:
            return "ok", otp

    return "not_found", None


# ==================== FORCE JOIN CHECK ====================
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
    lines.append("Join karne ke baad `/start` ya koi bhi button dabayein.")

    if update.message:
        await update.message.reply_text(
            "\n".join(lines),
            parse_mode=ParseMode.MARKDOWN,
            disable_web_page_preview=True,
        )


# ==================== WELCOME MESSAGE ====================
async def send_welcome(update: Update, context: ContextTypes.DEFAULT_TYPE, user_id: int) -> None:
    if not update.message:
        return

    welcome_img = (await get_setting("welcome_image")).strip() or DEFAULT_WELCOME_IMAGE
    per_otp = await get_setting("per_otp_points")
    per_ref = await get_setting("per_refer_points")

    caption = (
        f"⚡ *{sc('welcome to instant otp hub')}* ⚡\n\n"
        f"✨ *ꜰᴇᴀᴛᴜʀᴇꜱ:*\n"
        f"├ 📱 ᴏɴʟɪɴᴇ & ᴠɪꜱɪʙʟᴇ ɴᴜᴍʙᴇʀ ᴀꜱꜱɪɢɴᴍᴇɴᴛ\n"
        f"├ ⏱️ 10ꜱ ʟɪᴠᴇ ᴅᴇᴠɪᴄᴇ ꜱᴍꜱ ꜱᴄᴀɴ & ᴘʟᴀᴛꜰᴏʀᴍ ᴏᴛᴘ\n"
        f"├ 🎁 ʀᴇꜰᴇʀ & ᴇᴀʀɴ: *{per_ref} ᴘᴏɪɴᴛꜱ* / ʀᴇꜰᴇʀ\n"
        f"├ 💎 ᴏᴛᴘ ᴄᴏꜱᴛ: *{per_otp} ᴘᴏɪɴᴛꜱ* / ᴏᴛᴘ\n"
        f"└ 💳 ɪɴꜱᴛᴀɴᴛ ᴜᴘɪ ᴘᴏɪɴᴛꜱ ʙᴜʏ & ɢɪꜰᴛ ᴄᴏᴅᴇꜱ\n\n"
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
    except Exception as exc:
        logger.warning(f"Welcome image fallback to text: {exc}")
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

    acc = await assign_new_number(user.id)
    if not acc:
        await update.message.reply_text(
            f"❌ *{sc('no online visible numbers available')}*\n\n"
            "Abhi koi online aur visible Firebase number available nahi hai. Kripya thodi der baad try karein.",
            parse_mode=ParseMode.MARKDOWN,
            reply_markup=main_reply_keyboard(user.id),
        )
        return

    await update.message.reply_text(
        f"📱 *{sc('number assigned')}*\n\n"
        f"├ 📞 *ɴᴜᴍʙᴇʀ:* `{acc['phone_number']}`\n"
        f"├ 📲 *ᴅᴇᴠɪᴄᴇ ɪᴅ:* `{acc['device_id']}`\n"
        f"├ 🟢 *ꜱᴛᴀᴛᴜꜱ:* Online & Visible\n"
        f"└ 👇 Ab *🔐 ɢᴇᴛ ᴏᴛᴘ* dabayein aur platform select karein.",
        parse_mode=ParseMode.MARKDOWN,
        reply_markup=main_reply_keyboard(user.id),
    )


async def action_ask_platform(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user or not update.message:
        return

    acc = await get_assigned_number(user.id)
    if not acc:
        await update.message.reply_text(
            f"⚠️ *{sc('no active number')}*\n\n"
            "Pehle *📱 ɢᴇᴛ ɴᴜᴍʙᴇʀ* dabakar ek online number lein.",
            parse_mode=ParseMode.MARKDOWN,
            reply_markup=main_reply_keyboard(user.id),
        )
        return

    await update.message.reply_text(
        f"🎯 *{sc('select platform')}*\n\n"
        f"Number: `{acc['phone_number']}` (`{acc['device_id']}`)\n"
        "Niche keyboard buttons mein se platform chunein. Selection ke **10 second** baad device ke messages scan kiye jayenge:",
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
            f"Required: *{otp_cost} points* | Your Balance: *{user_data['points']} points*\n"
            "Points ke liye *🛒 ʙᴜʏ ᴘᴏɪɴᴛꜱ*, *🎁 ʀᴇꜰᴇʀ & ᴇᴀʀɴ*, ya *🎟️ ʀᴇᴅᴇᴇᴍ ᴄᴏᴅᴇ* use karein.",
            parse_mode=ParseMode.MARKDOWN,
            reply_markup=main_reply_keyboard(user.id),
        )
        return

    acc = await get_assigned_number(user.id)
    if not acc:
        await update.message.reply_text(
            f"⚠️ *{sc('number offline or missing')}*\n\n"
            "Kripya *📱 ɢᴇᴛ ɴᴜᴍʙᴇʀ* se naya online number assign karein.",
            parse_mode=ParseMode.MARKDOWN,
            reply_markup=main_reply_keyboard(user.id),
        )
        return

    request_started_ts = time.time()
    status_msg = await update.message.reply_text(
        f"⏳ *{sc('scanning device in 10s')}*\n\n"
        f"├ 📞 *ɴᴜᴍʙᴇʀ:* `{acc['phone_number']}`\n"
        f"├ 🌐 *ᴘʟᴀᴛꜰᴏʀᴍ:* *{platform}*\n"
        f"└ ⏱️ *10 seconds* baad device messages mein *{platform}* ka OTP scan kiya jayega...",
        parse_mode=ParseMode.MARKDOWN,
        reply_markup=main_reply_keyboard(user.id),
    )

    status_code, otp_code = await scan_device_otp_after_delay(acc, platform, request_started_ts)

    if status_code == "offline":
        await status_msg.edit_text(
            f"🔴 *{sc('device offline')}*\n\n"
            f"Device `{acc['device_id']}` (`{acc['phone_number']}`) abhi offline hai. Points deduct nahi kiye gaye.",
            parse_mode=ParseMode.MARKDOWN,
        )
        return

    if status_code != "ok" or not otp_code:
        await status_msg.edit_text(
            f"📭 *{sc('no matching otp found')}*\n\n"
            f"├ 📞 *ɴᴜᴍʙᴇʀ:* `{acc['phone_number']}`\n"
            f"├ 🌐 *ᴘʟᴀᴛꜰᴏʀᴍ:* *{platform}*\n"
            f"└ ℹ️ Last 10s scan mein *{platform}* ki koi OTP nahi mili (0 points deducted). OTP bhej kar dobara *🔐 ɢᴇᴛ ᴏᴛᴘ* try karein.",
            parse_mode=ParseMode.MARKDOWN,
        )
        return

    new_balance = await add_points(user.id, -otp_cost)
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "UPDATE firebase_accounts SET last_otp = ?, last_platform = ?, last_otp_at = ? WHERE id = ?",
            (otp_code, platform, now_iso(), acc["id"]),
        )
        await db.commit()

    await status_msg.edit_text(
        f"✅ *{sc('platform otp matched')}*\n\n"
        f"├ 🌐 *ᴘʟᴀᴛꜰᴏʀᴍ:* *{platform}*\n"
        f"├ 📞 *ɴᴜᴍʙᴇʀ:* `{acc['phone_number']}`\n"
        f"├ 🔐 *ᴏᴛᴘ ᴄᴏᴅᴇ:* `{otp_code}`\n"
        f"├ ➖ *ᴅᴇᴅᴜᴄᴛᴇᴅ:* {otp_cost} points\n"
        f"└ 💰 *ʙᴀʟᴀɴᴄᴇ:* *{new_balance} points*",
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
        f"Har valid naye referral par aapko *{per_ref} points* milenge!\n"
        f"Total Referrals: *{u['referral_count']}*\n\n"
        f"🔗 *ʏᴏᴜʀ ʀᴇꜰᴇʀ ʟɪɴᴋ:*\n`{ref_link}`",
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
        f"└ 📸 *ꜱᴛᴇᴘ:* Upar UPI ID par payment karein aur **payment screenshot** yahan bhej dein.",
        parse_mode=ParseMode.MARKDOWN,
        reply_markup=main_reply_keyboard(user.id),
    )


async def action_redeem_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user or not update.message:
        return
    context.user_data["awaiting_gift_code"] = True
    await update.message.reply_text(
        f"🎟️ *{sc('redeem gift code')}*\n\n"
        "Apna gift code message mein bhejein:",
        parse_mode=ParseMode.MARKDOWN,
        reply_markup=main_reply_keyboard(user.id),
    )


async def action_stats(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user or not update.message:
        return
    async with aiosqlite.connect(DB_PATH) as db:
        total_users = (await (await db.execute("SELECT COUNT(*) FROM users")).fetchone())[0]
        total_fb = (await (await db.execute("SELECT COUNT(*) FROM firebase_accounts")).fetchone())[0]
        online_fb = (
            await (
                await db.execute(
                    "SELECT COUNT(*) FROM firebase_accounts WHERE is_online = 1 AND number_visible = 1"
                )
            ).fetchone()
        )[0]

    await update.message.reply_text(
        f"📊 *{sc('live bot stats')}*\n\n"
        f"├ 👥 *ᴛᴏᴛᴀʟ ᴜꜱᴇʀꜱ:* *{total_users}*\n"
        f"├ 🔥 *ꜰɪʀᴇʙᴀꜱᴇ ᴀᴄᴄᴏᴜɴᴛꜱ:* *{total_fb}*\n"
        f"└ 🟢 *ᴏɴʟɪɴᴇ & ᴠɪꜱɪʙʟᴇ:* *{online_fb}*",
        parse_mode=ParseMode.MARKDOWN,
        reply_markup=main_reply_keyboard(user.id),
    )


async def action_help(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user or not update.message:
        return
    await update.message.reply_text(
        f"ℹ️ *{sc('how to use')}*\n\n"
        "1. *📱 ɢᴇᴛ ɴᴜᴍʙᴇʀ* se online/visible number lein.\n"
        "2. *🔐 ɢᴇᴛ ᴏᴛᴘ* dabayein aur platform (`WhatsApp`, `Facebook`, `Google`, `UIDAI`, `Flipkart`, `Amazon`, etc.) chunein.\n"
        "3. 10 second scan ke baad matching OTP screen par mil jayega.\n\n"
        "🛠️ *ᴅᴇᴠᴇʟᴏᴘᴇᴅ ʙʏ :- @KSHATRIYA_OP*",
        parse_mode=ParseMode.MARKDOWN,
        reply_markup=main_reply_keyboard(user.id),
    )


# ==================== ADMIN PANEL & ACTIONS ====================
async def open_admin_panel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user or not update.message or not is_admin(user.id):
        return
    context.user_data.pop("admin_state", None)
    await update.message.reply_text(
        f"👑 *{sc('admin control panel')}*\n\n"
        "Niche di gayi reply buttons se sabhi settings aur actions manage karein:",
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
        total_fb = (await (await db.execute("SELECT COUNT(*) FROM firebase_accounts")).fetchone())[0]
        online_fb = (
            await (
                await db.execute(
                    "SELECT COUNT(*) FROM firebase_accounts WHERE is_online = 1 AND number_visible = 1"
                )
            ).fetchone()
        )[0]
        pending_pay = (
            await (
                await db.execute("SELECT COUNT(*) FROM payment_requests WHERE status = 'pending'")
            ).fetchone()
        )[0]

    per_otp = await get_setting("per_otp_points")
    per_ref = await get_setting("per_refer_points")
    price_inr = await get_setting("point_price_inr")
    upi_id = await get_setting("upi_id")
    force_ch = await get_setting("force_channels") or "None"
    fb_live = "Connected" if init_firebase_if_configured() else "Fallback/Not Configured"

    await update.message.reply_text(
        f"📈 *{sc('admin system status')}*\n\n"
        f"├ 🔥 *ꜰɪʀᴇʙᴀꜱᴇ ʀᴛᴅʙ:* *{fb_live}*\n"
        f"├ 👥 *ᴜꜱᴇʀꜱ:* *{total_users}*\n"
        f"├ 💎 *ᴛᴏᴛᴀʟ ᴜꜱᴇʀ ᴘᴏɪɴᴛꜱ:* *{total_points}*\n"
        f"├ 📱 *ꜰɪʀᴇʙᴀꜱᴇ ᴀᴄᴄᴏᴜɴᴛꜱ:* *{total_fb}* (Online/Visible: *{online_fb}*)\n"
        f"├ 💳 *ᴘᴇɴᴅɪɴɢ ᴘᴀʏᴍᴇɴᴛꜱ:* *{pending_pay}*\n"
        f"├ 🎯 *ᴘᴇʀ ᴏᴛᴘ / ʀᴇꜰᴇʀ:* *{per_otp}* / *{per_ref}* pts\n"
        f"├ 💵 *ᴘᴏɪɴᴛ ᴘʀɪᴄᴇ:* ₹{price_inr}\n"
        f"├ 🏦 *ᴜᴘɪ ɪᴅ:* `{upi_id}`\n"
        f"└ 🔗 *ꜰᴏʀᴄᴇ ᴊᴏɪɴ:* `{force_ch}`",
        parse_mode=ParseMode.MARKDOWN,
        reply_markup=admin_reply_keyboard(),
    )


async def admin_pending_payments(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user or not update.message or not is_admin(user.id):
        return

    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT * FROM payment_requests WHERE status = 'pending' ORDER BY id ASC LIMIT 10"
        )
        rows = await cur.fetchall()

    if not rows:
        await update.message.reply_text(
            "✅ Koi pending payment request nahi hai.",
            reply_markup=admin_reply_keyboard(),
        )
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
                f"💳 *ᴘᴀʏᴍᴇɴᴛ ʀᴇQᴜᴇꜱᴛ #{r['id']}*\n"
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
            cur = await db.execute("SELECT * FROM payment_requests WHERE id = ?", (req_id,))
            req = await cur.fetchone()
            if not req or req["status"] != "pending":
                await query.edit_message_caption(caption="⚠️ Request already processed or not found.")
                return

            await db.execute(
                "UPDATE payment_requests SET status = 'approved', reviewed_by = ?, reviewed_at = ? WHERE id = ?",
                (query.from_user.id, now_iso(), req_id),
            )
            await db.commit()
            new_bal = await add_points(req["user_id"], int(req["points_requested"]))

            await query.edit_message_caption(
                caption=(
                    f"✅ *APPROVED #{req_id}*\n"
                    f"User `{req['user_id']}` ko *{req['points_requested']} points* add kar diye gaye (New Balance: {new_bal})."
                ),
                parse_mode=ParseMode.MARKDOWN,
            )
            try:
                await context.bot.send_message(
                    chat_id=req["user_id"],
                    text=f"🎉 Aapka payment (#{req_id}) approve ho gaya hai! *{req['points_requested']} points* add kar diye gaye hain.",
                    parse_mode=ParseMode.MARKDOWN,
                )
            except TelegramError:
                pass

        elif data.startswith("pay_dec_"):
            req_id = int(data.replace("pay_dec_", ""))
            cur = await db.execute("SELECT * FROM payment_requests WHERE id = ?", (req_id,))
            req = await cur.fetchone()
            if not req or req["status"] != "pending":
                await query.edit_message_caption(caption="⚠️ Request already processed or not found.")
                return

            await db.execute(
                "UPDATE payment_requests SET status = 'declined', reviewed_by = ?, reviewed_at = ? WHERE id = ?",
                (query.from_user.id, now_iso(), req_id),
            )
            await db.commit()

            await query.edit_message_caption(
                caption=f"❌ *DECLINED #{req_id}* for User `{req['user_id']}`.",
                parse_mode=ParseMode.MARKDOWN,
            )
            try:
                await context.bot.send_message(
                    chat_id=req["user_id"],
                    text=f"❌ Aapka payment screenshot (#{req_id}) decline kar diya gaya hai.",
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

        added = 0
        skipped = 0
        entries: list[tuple[str, str, str, int, int, str, str, str]] = []

        try:
            parsed = json.loads(text_data)
            if isinstance(parsed, list):
                for idx, item in enumerate(parsed):
                    if isinstance(item, dict):
                        phone = str(item.get("phone") or item.get("number") or item.get("phone_number") or "").strip()
                        device_id = str(item.get("device_id") or item.get("id") or f"device_{idx+1}").strip()
                        label = str(item.get("label") or item.get("project") or device_id).strip()
                        online = 1 if item.get("online", True) else 0
                        visible = 1 if item.get("visible", True) else 0
                        last_otp = str(item.get("otp") or item.get("last_otp") or "").strip()
                        last_plat = str(item.get("platform") or item.get("last_platform") or "").strip()
                        if phone:
                            entries.append((device_id, label, phone, online, visible, last_otp, last_plat, json.dumps(item)))
        except json.JSONDecodeError:
            # Line format: +919876543210|device_1|AccLabel|online|visible|otp|platform
            for i, line in enumerate(text_data.splitlines()):
                line = line.strip()
                if not line:
                    continue
                parts = [p.strip() for p in line.split("|")]
                phone = parts[0]
                device_id = parts[1] if len(parts) > 1 and parts[1] else f"device_{i+1}"
                label = parts[2] if len(parts) > 2 and parts[2] else device_id
                online = 0 if (len(parts) > 3 and parts[3].lower() in ("0", "false", "offline")) else 1
                visible = 0 if (len(parts) > 4 and parts[4].lower() in ("0", "false", "hidden")) else 1
                last_otp = parts[5] if len(parts) > 5 else ""
                last_plat = parts[6] if len(parts) > 6 else ""
                entries.append((device_id, label, phone, online, visible, last_otp, last_plat, line))

        async with aiosqlite.connect(DB_PATH) as db:
            for device_id, label, phone, online, visible, last_otp, last_plat, raw_json in entries:
                try:
                    await db.execute(
                        """
                        INSERT INTO firebase_accounts
                        (device_id, label, phone_number, is_online, number_visible, last_otp, last_platform, raw_json)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (device_id, label, phone, online, visible, last_otp, last_plat, raw_json),
                    )
                    added += 1
                except aiosqlite.IntegrityError:
                    skipped += 1
            await db.commit()

        context.user_data.pop("admin_state", None)
        await msg.reply_text(
            f"🔥 *{sc('firebase accounts imported')}*\n\n"
            f"├ ✅ *ᴀᴅᴅᴇᴅ:* *{added}*\n"
            f"├ ⏭️ *ᴅᴜᴘʟɪᴄᴀᴛᴇ/ꜱᴋɪᴘᴘᴇᴅ:* *{skipped}*\n"
            f"└ 📄 *ꜰɪʟᴇ:* `{doc.file_name}`",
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
        await msg.reply_text(
            "🖼️ *Welcome image update ho gayi hai!*",
            parse_mode=ParseMode.MARKDOWN,
            reply_markup=admin_reply_keyboard(),
        )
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
            f"📸 *{sc('screenshot submitted')}*\n\n"
            f"Request ID: *#{req_id}* | User ID: `{user.id}`\n"
            "Admin aapka payment verify karke points approve kar dega.",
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
                        f"🆕 *ɴᴇᴡ ᴘᴀʏᴍᴇɴᴛ ꜱꜱ #{req_id}*\n"
                        f"├ 👤 *ᴜꜱᴇʀ ɪᴅ:* `{user.id}`\n"
                        f"├ 🏷️ *ɴᴀᴍᴇ:* {user.first_name or 'User'} (@{user.username or 'none'})\n"
                        f"├ 💎 *ᴘᴏɪɴᴛꜱ:* *{default_pts}*\n"
                        f"└ 💵 *ᴇꜱᴛ. ᴀᴍᴏᴜɴᴛ:* ₹{amount_inr}"
                    ),
                    parse_mode=ParseMode.MARKDOWN,
                    reply_markup=kb,
                )
            except TelegramError as exc:
                logger.warning(f"Failed sending payment SS to admin {adm_id}: {exc}")


# ==================== TEXT / REPLY KEYBOARD ROUTER ====================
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

        if state == "awaiting_give_points":
            parts = text.split()
            if len(parts) == 2 and parts[0].lstrip("-").isdigit() and parts[1].lstrip("-").isdigit():
                target_id = int(parts[0])
                pts = int(parts[1])
                await ensure_user(target_id, None, "User")
                new_bal = await add_points(target_id, pts)
                await msg.reply_text(
                    f"✅ User `{target_id}` ko *{pts} points* de diye gaye. Balance: *{new_bal}*.",
                    parse_mode=ParseMode.MARKDOWN,
                    reply_markup=admin_reply_keyboard(),
                )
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
                    f"🎫 *{sc('gift code generated')}*\n\n"
                    f"├ 🔑 *ᴄᴏᴅᴇ:* `{code}`\n"
                    f"├ 💎 *ᴘᴏɪɴᴛꜱ:* *{pts}*\n"
                    f"└ 🔢 *ᴍᴀx ᴜꜱᴇꜱ:* *{max_uses}*",
                    parse_mode=ParseMode.MARKDOWN,
                    reply_markup=admin_reply_keyboard(),
                )
            else:
                await msg.reply_text("⚠️ Format: `<points> [max_uses]`", parse_mode=ParseMode.MARKDOWN, reply_markup=admin_reply_keyboard())
            return

        if state == "awaiting_broadcast":
            async with aiosqlite.connect(DB_PATH) as db:
                cur = await db.execute("SELECT user_id FROM users")
                all_users = [r[0] for r in await cur.fetchall()]

            sent = 0
            failed = 0
            for uid in all_users:
                try:
                    await context.bot.send_message(
                        chat_id=uid,
                        text=f"📢 *{sc('broadcast announcement')}*\n\n{text}",
                        parse_mode=ParseMode.MARKDOWN,
                    )
                    sent += 1
                except TelegramError:
                    failed += 1

            await msg.reply_text(
                f"📢 Broadcast done: *{sent}* sent, *{failed}* failed.",
                parse_mode=ParseMode.MARKDOWN,
                reply_markup=admin_reply_keyboard(),
            )  
            return

        if state == "awaiting_rates":
            parts = text.split()
            if len(parts) == 3:
                await set_setting("per_otp_points", parts[0])
                await set_setting("per_refer_points", parts[1])
                await set_setting("point_price_inr", parts[2])
                await msg.reply_text(
                    f"⚙️ Updated: OTP = *{parts[0]}* pts | Refer = *{parts[1]}* pts | Price = *₹{parts[2]}*.",
                    parse_mode=ParseMode.MARKDOWN,
                    reply_markup=admin_reply_keyboard(),
                )    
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
                await msg.reply_text(
                f"🔗 Force Join updated: `{cleaned or 'Disabled'}`",
                parse_mode=ParseMode.MARKDOWN,
                reply_markup=admin_reply_keyboard(),
            )
            return

    if context.user_data.get("awaiting_gift_code"):
        context.user_data.pop("awaiting_gift_code")
        code = text.upper()
        async with aiosqlite.connect(DB_PATH) as db:
            db.row_factory = aiosqlite.Row
            cur = await db.execute("SELECT * FROM gift_codes WHERE code = ?", (code,))
            gc = await cur.fetchone()
            if not gc:
                await msg.reply_text("❌ Invalid gift code.", reply_markup=main_reply_keyboard(user.id))
                return
            if gc["used_count"] >= gc["max_uses"]:
                await msg.reply_text("❌ Gift code limit reached.", reply_markup=main_reply_keyboard(user.id))
                return
            red_cur = await db.execute(
                "SELECT 1 FROM gift_redemptions WHERE code = ? AND user_id = ?",
                (code, user.id),
            )
            if await red_cur.fetchone():
                await msg.reply_text("⚠️ Aap yeh code pehle hi redeem kar chuke hain.", reply_markup=main_reply_keyboard(user.id))
                return

            await db.execute(
                "INSERT INTO gift_redemptions (code, user_id, redeemed_at) VALUES (?, ?, ?)",
                (code, user.id, now_iso()),
            )
            await db.execute(
                "UPDATE gift_codes SET used_count = used_count + 1 WHERE code = ?",
                (code,),
            )
            await db.commit()

        new_bal = await add_points(user.id, int(gc["points"]))
        await msg.reply_text(
            f"🎉 *{sc('gift redeemed')}*\n\nAapko *{gc['points']} points* mile! Balance: *{new_bal}*.",
            parse_mode=ParseMode.MARKDOWN,
            reply_markup=main_reply_keyboard(user.id),
        )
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
            await msg.reply_text(
                "📂 Firebase accounts file (`.json` ya `.txt`) upload karein.\n"
                "Line format: `+919876543210|device_1|Label|online|visible|otp|platform`",
                parse_mode=ParseMode.MARKDOWN,
                reply_markup=admin_reply_keyboard(),
            )
        elif text == "➕ ɢɪᴠᴇ ᴘᴏɪɴᴛꜱ":
            context.user_data["admin_state"] = "awaiting_give_points"
            await msg.reply_text("➕ `<user_id> <points>` bhejein.", parse_mode=ParseMode.MARKDOWN, reply_markup=admin_reply_keyboard())
        elif text == "🎫 ɢᴇɴ ɢɪꜰᴛ ᴄᴏᴅᴇ":
            context.user_data["admin_state"] = "awaiting_gift_gen"
            await msg.reply_text("🎫 `<points> [max_uses]` bhejein.", parse_mode=ParseMode.MARKDOWN, reply_markup=admin_reply_keyboard())
        elif text == "📢 ʙʀᴏᴀᴅᴄᴀꜱᴛ":
            context.user_data["admin_state"] = "awaiting_broadcast"
            await msg.reply_text("📢 Broadcast message bhejein:", reply_markup=admin_reply_keyboard())
        elif text == "⚙️ ꜱᴇᴛ ᴘᴏɪɴᴛꜱ/ᴘʀɪᴄᴇ":
            context.user_data["admin_state"] = "awaiting_rates"
            await msg.reply_text("⚙️ `<per_otp_points> <per_refer_points> <price_inr>` bhejein:", parse_mode=ParseMode.MARKDOWN, reply_markup=admin_reply_keyboard())
        elif text == "🏦 ꜱᴇᴛ ᴜᴘɪ":
            context.user_data["admin_state"] = "awaiting_upi"
            await msg.reply_text("🏦 Nayi UPI ID bhejein:", parse_mode=ParseMode.MARKDOWN, reply_markup=admin_reply_keyboard())
        elif text == "🔗 ꜱᴇᴛ ꜰᴏʀᴄᴇ ᴊᴏɪɴ":
            context.user_data["admin_state"] = "awaiting_force_join"
            await msg.reply_text("🔗 Comma-separated `@channel` ya channel IDs (`none` for off):", parse_mode=ParseMode.MARKDOWN, reply_markup=admin_reply_keyboard())
        elif text == "🖼️ ꜱᴇᴛ ᴡᴇʟᴄᴏᴍᴇ ɪᴍɢ":
            context.user_data["admin_state"] = "awaiting_welcome_image"
            await msg.reply_text("🖼️ Welcome image photo bhejein:", reply_markup=admin_reply_keyboard())
        elif text == "💳 ᴘᴇɴᴅɪɴɢ ᴘᴀʏᴍᴇɴᴛꜱ":
            await admin_pending_payments(update, context)
    else:
        await msg.reply_text("👇 Niche diye gaye keyboard buttons ka use karein.", reply_markup=main_reply_keyboard(user.id))


# ==================== STARTUP ====================
async def post_init(application: Application) -> None:
    await init_db()
    init_firebase_if_configured()

    commands = [
        BotCommand("start", "Start bot & welcome banner"),
        BotCommand("number", "Get online & visible number"),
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
