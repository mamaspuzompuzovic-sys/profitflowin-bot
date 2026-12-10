
import asyncio
import math
import os
import re
import sqlite3
import tempfile
from html import escape
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from urllib.parse import urlsplit

import aiosqlite
from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command, CommandStart
from aiogram.types import (
    Message,
    CallbackQuery,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
    LabeledPrice,
    PreCheckoutQuery,
    FSInputFile,
)
from aiogram.exceptions import TelegramBadRequest

# =========================================================
# BOOSTORA — configuration
# =========================================================

BOT_TOKEN = os.getenv("BOT_TOKEN")
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))
DB_PATH = os.getenv("DB_PATH", "boostora.sqlite3")

APP_NAME = "BOOSTORA"
CURRENCY = "BOOST"
COMMISSION = 0.10

# Telegram Stars -> internal BOOST
STAR_PACKAGES = {
    50: 90_000,
    2499: 4_500_000,
}

MIN_REWARD = {
    "reaction": 750,
    "subscription": 900,
}
MAX_TASK_REWARD = 10_000_000

dp = Dispatcher()


# =========================================================
# Database
# =========================================================

@asynccontextmanager
async def db_connect():
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        yield db


async def init_db():
    async with db_connect() as db:
        await db.execute("PRAGMA journal_mode=WAL")

        await db.execute("""
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                username TEXT,
                first_name TEXT,
                balance INTEGER NOT NULL DEFAULT 0,
                referrer INTEGER,
                warnings INTEGER NOT NULL DEFAULT 0,
                banned INTEGER NOT NULL DEFAULT 0,
                joined_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)

        await db.execute("""
            CREATE TABLE IF NOT EXISTS tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                owner_id INTEGER NOT NULL,
                kind TEXT NOT NULL,
                link TEXT NOT NULL,
                reward INTEGER NOT NULL,
                quantity INTEGER NOT NULL,
                completed INTEGER NOT NULL DEFAULT 0,
                remaining_budget INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'active',
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)

        await db.execute("""
            CREATE TABLE IF NOT EXISTS claims (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER NOT NULL,
                worker_id INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'claimed',
                proof TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(task_id, worker_id)
            )
        """)

        await db.execute("""
            CREATE TABLE IF NOT EXISTS payments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                charge_id TEXT NOT NULL UNIQUE,
                stars INTEGER NOT NULL,
                boost INTEGER NOT NULL,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)

        await db.execute("""
            CREATE TABLE IF NOT EXISTS ledger (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                amount INTEGER NOT NULL,
                reason TEXT NOT NULL,
                reference TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS daily_rewards (
                user_id INTEGER NOT NULL,
                reward_date TEXT NOT NULL,
                amount INTEGER NOT NULL,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (user_id, reward_date)
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS promo_codes (
                code TEXT PRIMARY KEY,
                amount INTEGER NOT NULL,
                max_uses INTEGER NOT NULL,
                used_count INTEGER NOT NULL DEFAULT 0,
                active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS promo_uses (
                code TEXT NOT NULL,
                user_id INTEGER NOT NULL,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (code, user_id)
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS referral_rewards (
                referred_user_id INTEGER PRIMARY KEY,
                referrer_id INTEGER NOT NULL,
                amount INTEGER NOT NULL,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS withdrawal_requests (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                amount INTEGER NOT NULL CHECK(amount > 0),
                status TEXT NOT NULL DEFAULT 'pending'
                    CHECK(status IN ('pending', 'cancelled', 'rejected', 'paid')),
                provider_reference TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)
        await db.execute("""
            CREATE INDEX IF NOT EXISTS idx_withdrawals_status
            ON withdrawal_requests(status, id DESC)
        """)
        await db.execute("CREATE INDEX IF NOT EXISTS idx_ledger_user ON ledger(user_id, id DESC)")

        # Legacy user withdrawal requests are closed safely. Any BOOST previously
        # reserved for a pending request is returned exactly once.
        await db.execute("BEGIN IMMEDIATE")
        cursor = await db.execute("""
            SELECT id, user_id, amount
            FROM withdrawal_requests
            WHERE status='pending'
            ORDER BY id
        """)
        legacy_requests = await cursor.fetchall()
        for request in legacy_requests:
            cursor = await db.execute(
                "SELECT user_id FROM users WHERE user_id=?",
                (request["user_id"],)
            )
            if not await cursor.fetchone():
                continue
            cursor = await db.execute("""
                UPDATE withdrawal_requests
                SET status='cancelled', updated_at=CURRENT_TIMESTAMP
                WHERE id=? AND status='pending'
            """, (request["id"],))
            if cursor.rowcount != 1:
                continue
            await db.execute(
                "UPDATE users SET balance=balance+? WHERE user_id=?",
                (request["amount"], request["user_id"])
            )
            await db.execute("""
                INSERT INTO ledger (user_id, amount, reason, reference)
                VALUES (?, ?, 'withdrawal_release_legacy', ?)
            """, (
                request["user_id"],
                request["amount"],
                f"legacy_withdrawal:{request['id']}"
            ))
        await db.commit()


async def register_user(user_id, username=None, first_name=None, referrer=None):
    async with db_connect() as db:
        await db.execute("""
            INSERT OR IGNORE INTO users
            (user_id, username, first_name, referrer)
            VALUES (?, ?, ?, NULL)
        """, (user_id, username, first_name))
        if referrer and referrer != user_id:
            cursor = await db.execute(
                "SELECT user_id FROM users WHERE user_id=? AND banned=0",
                (referrer,)
            )
            if await cursor.fetchone():
                await db.execute("""
                    UPDATE users SET referrer=?
                    WHERE user_id=? AND referrer IS NULL
                """, (referrer, user_id))
        await db.execute("""
            UPDATE users
            SET username=?, first_name=?
            WHERE user_id=?
        """, (username, first_name, user_id))
        await db.commit()


async def create_database_backup(destination):
    """Create a transactionally consistent SQLite snapshot, including WAL changes."""
    async with db_connect() as source:
        target = sqlite3.connect(destination)
        try:
            await source.backup(target)
        finally:
            target.close()


async def get_user(user_id):
    async with db_connect() as db:
        cursor = await db.execute(
            "SELECT * FROM users WHERE user_id=?", (user_id,)
        )
        return await cursor.fetchone()


async def create_withdrawal_request(user_id, amount):
    """Reserve BOOST for a pending withdrawal request; no external payout is sent."""
    if amount < 1:
        return "invalid", None
    async with db_connect() as db:
        await db.execute("BEGIN IMMEDIATE")
        cursor = await db.execute(
            "SELECT balance, banned FROM users WHERE user_id=?", (user_id,)
        )
        user = await cursor.fetchone()
        if not user or user["banned"]:
            await db.rollback()
            return "unavailable", None
        if user["balance"] < amount:
            await db.rollback()
            return "insufficient", None
        cursor = await db.execute("""
            UPDATE users SET balance=balance-?
            WHERE user_id=? AND balance>=? AND banned=0
        """, (amount, user_id, amount))
        if cursor.rowcount != 1:
            await db.rollback()
            return "insufficient", None
        cursor = await db.execute("""
            INSERT INTO withdrawal_requests (user_id, amount)
            VALUES (?, ?)
        """, (user_id, amount))
        request_id = cursor.lastrowid
        await db.execute("""
            INSERT INTO ledger (user_id, amount, reason, reference)
            VALUES (?, ?, 'withdrawal_hold', ?)
        """, (user_id, -amount, f"withdrawal:{request_id}"))
        await db.commit()
        return "created", request_id


async def cancel_withdrawal_request(user_id, request_id):
    """Cancel only the owner's pending request and release its reserved BOOST."""
    async with db_connect() as db:
        await db.execute("BEGIN IMMEDIATE")
        cursor = await db.execute("""
            SELECT amount FROM withdrawal_requests
            WHERE id=? AND user_id=? AND status='pending'
        """, (request_id, user_id))
        request = await cursor.fetchone()
        if not request:
            await db.rollback()
            return "not_pending", 0
        cursor = await db.execute("""
            UPDATE withdrawal_requests
            SET status='cancelled', updated_at=CURRENT_TIMESTAMP
            WHERE id=? AND user_id=? AND status='pending'
        """, (request_id, user_id))
        if cursor.rowcount != 1:
            await db.rollback()
            return "not_pending", 0
        amount = request["amount"]
        cursor = await db.execute(
            "UPDATE users SET balance=balance+? WHERE user_id=?",
            (amount, user_id)
        )
        if cursor.rowcount != 1:
            await db.rollback()
            return "user_missing", 0
        await db.execute("""
            INSERT INTO ledger (user_id, amount, reason, reference)
            VALUES (?, ?, 'withdrawal_release', ?)
        """, (user_id, amount, f"withdrawal:{request_id}"))
        await db.commit()
        return "cancelled", amount


async def cancel_task(user_id, task_id):
    """Cancel an active task and refund its unspent reward reserve atomically."""
    async with db_connect() as db:
        await db.execute("BEGIN IMMEDIATE")
        cursor = await db.execute(
            "SELECT * FROM tasks WHERE id=?", (task_id,)
        )
        task = await cursor.fetchone()
        if not task:
            await db.rollback()
            return "not_found", 0
        if task["owner_id"] != user_id:
            await db.rollback()
            return "not_owner", 0
        if task["status"] != "active":
            await db.rollback()
            return "not_active", 0

        cursor = await db.execute(
            "SELECT COUNT(*) AS n FROM claims WHERE task_id=? AND status='submitted'",
            (task_id,)
        )
        if (await cursor.fetchone())["n"]:
            await db.rollback()
            return "pending_reviews", 0

        refund = task["remaining_budget"]
        await db.execute(
            "UPDATE claims SET status='cancelled' WHERE task_id=? AND status='claimed'",
            (task_id,)
        )
        await db.execute(
            "UPDATE tasks SET status='cancelled', remaining_budget=0 WHERE id=? AND status='active'",
            (task_id,)
        )
        if refund:
            cursor = await db.execute(
                "UPDATE users SET balance=balance+? WHERE user_id=?",
                (refund, user_id)
            )
            if cursor.rowcount != 1:
                await db.rollback()
                return "user_missing", 0
            await db.execute("""
                INSERT INTO ledger (user_id, amount, reason, reference)
                VALUES (?, ?, 'task_refund', ?)
            """, (user_id, refund, f"task:{task_id}"))
        await db.commit()
        return "cancelled", refund


def main_keyboard():
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(
                text="👤 Профиль",
                callback_data="profile"
            ),
            InlineKeyboardButton(
                text="💎 Пополнить",
                callback_data="topup"
            ),
        ],
        [
            InlineKeyboardButton(
                text="📋 Задания",
                callback_data="tasks"
            ),
            InlineKeyboardButton(
                text="➕ Создать задание",
                callback_data="create_help"
            ),
        ],
        [
            InlineKeyboardButton(
                text="🎁 Ежедневный бонус",
                callback_data="daily"
            ),
            InlineKeyboardButton(
                text="🎟 Промокод",
                callback_data="promo_help"
            ),
        ],
        [
            InlineKeyboardButton(
                text="🔗 Реферальная ссылка",
                callback_data="ref"
            ),
            InlineKeyboardButton(
                text="ℹ️ Помощь",
                callback_data="help"
            ),
        ],
    ])


async def is_banned(user_id):
    user = await get_user(user_id)
    return not user or bool(user["banned"])


def is_valid_task_link(link):
    try:
        parsed = urlsplit(link)
        return (
            parsed.scheme == "https"
            and parsed.hostname in {"t.me", "www.t.me", "telegram.me", "www.telegram.me"}
            and bool(parsed.path.strip("/"))
            and parsed.username is None
            and parsed.password is None
            and parsed.port is None
        )
    except ValueError:
        return False


# =========================================================
# Start and profile
# =========================================================

@dp.message(CommandStart())
async def start_handler(message: Message):
    referrer = None
    args = (message.text or "").split(maxsplit=1)

    if len(args) > 1:
        payload = args[1].strip()
        if payload.startswith("ref_") and payload[4:].isdigit():
            candidate = int(payload[4:])
            if candidate != message.from_user.id:
                referrer = candidate

    await register_user(
        message.from_user.id,
        message.from_user.username,
        message.from_user.first_name,
        referrer
    )

    if await is_banned(message.from_user.id):
        await message.answer("⛔ Доступ к BOOSTORA ограничен.")
        return

    await message.answer(
        "✨ <b>BOOSTORA</b>\n"
        "Платформа заданий и вознаграждений.\n\n"
        "Выполняй задания, получай BOOST или создавай "
        "собственные задания.\n\n"
        "Выбери нужный раздел:",
        reply_markup=main_keyboard(),
        parse_mode="HTML"
    )




@dp.callback_query(F.data == "create_help")
async def create_help_handler(callback: CallbackQuery):
    await callback.message.answer(
        "➕ <b>Создание задания</b>\n\n"
        "Отправь команду в формате:\n"
        "<code>/task reaction https://t.me/channel 750 10</code>\n\n"
        "Или для подписки:\n"
        "<code>/task subscription https://t.me/channel 900 10</code>\n\n"
        "Последние два числа — награда за действие и количество мест.",
        parse_mode="HTML"
    )
    await callback.answer()


@dp.callback_query(F.data == "help")
async def help_handler(callback: CallbackQuery):
    await callback.message.answer(
        "ℹ️ <b>Помощь BOOSTORA</b>\n\n"
        "/start — открыть меню\n"
        "/task — создать задание\n/cancel_task ID — отменить задание и вернуть остаток\n"
        "/proof — отправить подтверждение\n"
        "/promo — активировать промокод\n"
        "/ledger — история операций\n"
        "/withdraw СУММА — заявка на вывод BOOST\n"
        "/cancel_withdraw ID — отменить заявку\n\n"
        "Выбирай задания в разделе «Задания», выполняй их "
        "и отправляй доказательство владельцу.",
        parse_mode="HTML"
    )
    await callback.answer()


@dp.callback_query(F.data == "ref")
async def referral_handler(callback: CallbackQuery):
    me = await callback.bot.get_me()
    link = f"https://t.me/{me.username}?start=ref_{callback.from_user.id}"
    async with db_connect() as db:
        cursor = await db.execute(
            "SELECT COUNT(*) AS n FROM users WHERE referrer=?",
            (callback.from_user.id,)
        )
        invited = (await cursor.fetchone())["n"]
        cursor = await db.execute(
            "SELECT COALESCE(SUM(amount), 0) AS n FROM referral_rewards WHERE referrer_id=?",
            (callback.from_user.id,)
        )
        earned = (await cursor.fetchone())["n"]
    await callback.message.answer(
        "🔗 <b>Твоя реферальная ссылка</b>\n\n"
        f"<code>{link}</code>\n\n"
        f"👥 Приглашено: {invited}\n"
        f"💎 Получено бонусов: {earned:,} BOOST\n\n"
        "За первого приглашённого, выполнившего задание с подтверждением, "
        "начисляется 5 000 BOOST.",
        parse_mode="HTML"
    )
    await callback.answer()

@dp.callback_query(F.data == "profile")
async def profile_handler(callback: CallbackQuery):
    user = await get_user(callback.from_user.id)

    if not user:
        await callback.answer("Сначала нажми /start", show_alert=True)
        return

    try:
        await callback.message.edit_text(
            "👤 <b>ТВОЙ ПРОФИЛЬ</b>\n\n"
            f"🆔 ID: <code>{user['user_id']}</code>\n"
            f"💎 Баланс: <b>{user['balance']:,} BOOST</b>\n"
            f"⚠️ Предупреждения: {user['warnings']}\n\n"
            "Добро пожаловать в BOOSTORA!",
            reply_markup=main_keyboard(),
            parse_mode="HTML"
        )
    except TelegramBadRequest as exc:
        if "message is not modified" not in str(exc).lower():
            raise
    await callback.answer()


# =========================================================
# Stars payments
# =========================================================

@dp.callback_query(F.data == "topup")
async def topup_handler(callback: CallbackQuery):
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(
                text="50 ⭐ — 90 000 BOOST",
                callback_data="buy_50"
            )
        ],
        [
            InlineKeyboardButton(
                text="2499 ⭐ — 4 500 000 BOOST",
                callback_data="buy_2499"
            )
        ],
        [
            InlineKeyboardButton(
                text="⬅️ Назад",
                callback_data="profile"
            )
        ],
    ])

    await callback.message.edit_text(
        "💎 <b>ПОПОЛНЕНИЕ BOOST</b>\n\n"
        "Выбери пакет Telegram Stars.\n"
        "BOOST — внутренняя валюта платформы, "
        "не являющаяся денежным балансом.",
        reply_markup=keyboard,
        parse_mode="HTML"
    )
    await callback.answer()


@dp.callback_query(F.data.startswith("buy_"))
async def buy_handler(callback: CallbackQuery, bot: Bot):
    try:
        stars = int(callback.data.split("_", 1)[1])
    except (ValueError, IndexError):
        await callback.answer("Некорректный пакет.", show_alert=True)
        return

    if await is_banned(callback.from_user.id):
        await callback.answer("Доступ ограничен.", show_alert=True)
        return

    if stars not in STAR_PACKAGES:
        await callback.answer("Неизвестный пакет.", show_alert=True)
        return

    await bot.send_invoice(
        chat_id=callback.from_user.id,
        title="BOOSTORA — пополнение",
        description=f"{STAR_PACKAGES[stars]:,} BOOST",
        payload=f"boostora_topup_{stars}",
        currency="XTR",
        prices=[
            LabeledPrice(
                label=f"{STAR_PACKAGES[stars]:,} BOOST",
                amount=stars
            )
        ],
    )
    await callback.answer()


@dp.pre_checkout_query()
async def pre_checkout_handler(query: PreCheckoutQuery):
    parts = query.invoice_payload.split("_")

    if len(parts) != 3 or parts[0] != "boostora" or parts[1] != "topup":
        await query.answer(
            ok=False,
            error_message="Некорректный платёж."
        )
        return

    try:
        stars = int(parts[2])
    except ValueError:
        await query.answer(ok=False, error_message="Ошибка пакета.")
        return

    if (
        stars not in STAR_PACKAGES
        or query.total_amount != stars
        or query.currency != "XTR"
    ):
        await query.answer(
            ok=False,
            error_message="Сумма платежа не совпадает."
        )
        return

    await query.answer(ok=True)


@dp.message(F.successful_payment)
async def successful_payment_handler(message: Message):
    payment = message.successful_payment
    stars = payment.total_amount
    boost = STAR_PACKAGES.get(stars)

    if (
        not boost
        or payment.currency != "XTR"
        or payment.invoice_payload != f"boostora_topup_{stars}"
    ):
        await message.answer("⚠️ Не удалось распознать платёж.")
        return

    charge_id = payment.telegram_payment_charge_id

    async with db_connect() as db:
        await db.execute("BEGIN IMMEDIATE")

        cursor = await db.execute(
            "SELECT id FROM payments WHERE charge_id=?",
            (charge_id,)
        )
        existing = await cursor.fetchone()

        if existing:
            await db.rollback()
            await message.answer("Этот платёж уже был обработан.")
            return

        await db.execute("""
            INSERT INTO payments (user_id, charge_id, stars, boost)
            VALUES (?, ?, ?, ?)
        """, (message.from_user.id, charge_id, stars, boost))

        cursor = await db.execute("""
            UPDATE users SET balance=balance+?
            WHERE user_id=?
        """, (boost, message.from_user.id))
        if cursor.rowcount == 0:
            await db.rollback()
            await message.answer("Сначала зарегистрируйся командой /start, затем обратись в поддержку по этому платежу.")
            return
        await db.execute("""
            INSERT INTO ledger (user_id, amount, reason, reference)
            VALUES (?, ?, 'stars_topup', ?)
        """, (message.from_user.id, boost, charge_id))

        await db.commit()

    await message.answer(
        "✅ <b>ПЛАТЁЖ УСПЕШЕН</b>\n\n"
        f"Начислено: <b>{boost:,} BOOST</b>",
        parse_mode="HTML",
        reply_markup=main_keyboard()
    )


# =========================================================
# Tasks
# =========================================================

@dp.message(Command("cancel_task"))
async def cancel_task_handler(message: Message):
    if await is_banned(message.from_user.id):
        await message.answer("⛔ Доступ ограничен.")
        return
    parts = (message.text or "").split()
    if len(parts) != 2 or not parts[1].isdigit():
        await message.answer("Формат: /cancel_task ID")
        return
    status, refund = await cancel_task(message.from_user.id, int(parts[1]))
    messages = {
        "not_found": "Задание не найдено.",
        "not_owner": "Отменить задание может только его владелец.",
        "not_active": "Это задание уже закрыто или отменено.",
        "pending_reviews": "Сначала обработай все отправленные доказательства. Отмена пока невозможна.",
        "user_missing": "Не удалось выполнить возврат: аккаунт владельца не найден.",
    }
    if status == "cancelled":
        await message.answer(
            f"🛑 Задание отменено. Возвращено: <b>{refund:,} BOOST</b>.\n"
            "Уже выплаченные награды не возвращаются.",
            parse_mode="HTML"
        )
    else:
        await message.answer(messages.get(status, "Не удалось отменить задание."))


@dp.message(Command("task"))
async def create_task_handler(message: Message):
    if await is_banned(message.from_user.id):
        await message.answer("⛔ Доступ ограничен.")
        return

    parts = (message.text or "").split()

    if len(parts) != 5:
        await message.answer(
            "➕ <b>Создание задания</b>\n\n"
            "Формат:\n"
            "<code>/task reaction https://t.me/channel 750 10</code>\n\n"
            "Или подписка:\n"
            "<code>/task subscription https://t.me/channel 900 10</code>\n\n"
            "Параметры: тип, ссылка, награда за действие, количество.",
            parse_mode="HTML"
        )
        return

    _, kind, link, reward_text, quantity_text = parts

    if kind not in MIN_REWARD:
        await message.answer("Тип: reaction или subscription.")
        return

    if not is_valid_task_link(link):
        await message.answer("Используй безопасную HTTPS-ссылку на t.me или telegram.me.")
        return

    if not re.match(r"^\d+$", reward_text) or not re.match(r"^\d+$", quantity_text):
        await message.answer("Награда и количество должны быть числами.")
        return

    reward = int(reward_text)
    quantity = int(quantity_text)

    if reward > MAX_TASK_REWARD:
        await message.answer(f"Максимальная награда за действие: {MAX_TASK_REWARD:,} BOOST.")
        return

    if reward < MIN_REWARD[kind]:
        await message.answer(
            f"Минимальная награда для этого типа: "
            f"{MIN_REWARD[kind]} BOOST."
        )
        return

    if quantity < 1 or quantity > 1000:
        await message.answer("Количество должно быть от 1 до 1000.")
        return

    budget = reward * quantity
    fee = math.ceil(budget * COMMISSION)
    total = budget + fee

    async with db_connect() as db:
        await db.execute("BEGIN IMMEDIATE")

        cursor = await db.execute(
            "SELECT balance FROM users WHERE user_id=?",
            (message.from_user.id,)
        )
        user = await cursor.fetchone()

        if not user or user["balance"] < total:
            await db.rollback()
            await message.answer(
                "Недостаточно BOOST.\n\n"
                f"Награды: {budget:,} BOOST\n"
                f"Комиссия 10%: {fee:,} BOOST\n"
                f"Всего нужно: {total:,} BOOST"
            )
            return

        await db.execute(
            "UPDATE users SET balance=balance-? WHERE user_id=?",
            (total, message.from_user.id)
        )
        await db.execute("""
            INSERT INTO ledger (user_id, amount, reason, reference)
            VALUES (?, ?, 'task_reserve', ?)
        """, (message.from_user.id, -total, "task creation"))

        cursor = await db.execute("""
            INSERT INTO tasks
            (owner_id, kind, link, reward, quantity, remaining_budget)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (
            message.from_user.id,
            kind,
            link,
            reward,
            quantity,
            budget
        ))

        task_id = cursor.lastrowid
        await db.commit()

    await message.answer(
        "✅ <b>ЗАДАНИЕ СОЗДАНО</b>\n\n"
        f"Номер: #{task_id}\n"
        f"Тип: {kind}\n"
        f"Награда: {reward:,} BOOST\n"
        f"Количество: {quantity}\n"
        f"Комиссия: {fee:,} BOOST\n\n"
        "Средства за награды зарезервированы.",
        parse_mode="HTML"
    )


@dp.callback_query(F.data == "tasks")
async def tasks_handler(callback: CallbackQuery):
    async with db_connect() as db:
        cursor = await db.execute("""
            SELECT tasks.*,
                (SELECT COUNT(*) FROM claims c
                 WHERE c.task_id=tasks.id
                 AND c.status IN ('claimed', 'submitted')) AS reserved
            FROM tasks
            WHERE status='active'
              AND completed + (
                SELECT COUNT(*) FROM claims c
                WHERE c.task_id=tasks.id
                AND c.status IN ('claimed', 'submitted')
              ) < quantity
            ORDER BY id DESC LIMIT 10
        """)
        tasks = await cursor.fetchall()

    if not tasks:
        await callback.message.edit_text(
            "📋 Сейчас активных заданий нет.",
            reply_markup=main_keyboard()
        )
        await callback.answer()
        return

    for task in tasks:
        keyboard = InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(
                text="Выполнить",
                callback_data=f"claim_{task['id']}"
            )
        ]])

        await callback.message.answer(
            f"📌 <b>Задание #{task['id']}</b>\n\n"
            f"Тип: {task['kind']}\n"
            f"Награда: <b>{task['reward']:,} BOOST</b>\n"
            f"Свободных мест: {task['quantity'] - task['completed'] - task['reserved']}\n"
            f"Ссылка: {escape(task['link'])}",
            reply_markup=keyboard,
            parse_mode="HTML"
        )

    await callback.answer()


@dp.callback_query(F.data.startswith("claim_"))
async def claim_handler(callback: CallbackQuery):
    try:
        task_id = int(callback.data.split("_", 1)[1])
    except (ValueError, IndexError):
        await callback.answer("Некорректное задание.", show_alert=True)
        return

    user_id = callback.from_user.id

    if await is_banned(user_id):
        await callback.answer("Доступ ограничен.", show_alert=True)
        return

    async with db_connect() as db:
        # Serialize slot reservation so simultaneous clicks cannot overbook.
        await db.execute("BEGIN IMMEDIATE")
        cursor = await db.execute(
            "SELECT * FROM tasks WHERE id=? AND status='active'",
            (task_id,)
        )
        task = await cursor.fetchone()

        if not task:
            await db.rollback()
            await callback.answer("Задание недоступно.", show_alert=True)
            return

        if task["owner_id"] == user_id:
            await db.rollback()
            await callback.answer("Нельзя выполнять своё задание.", show_alert=True)
            return

        cursor = await db.execute("""
            SELECT COUNT(*) AS active_claims
            FROM claims
            WHERE task_id=? AND status IN ('claimed', 'submitted')
        """, (task_id,))
        active_claims = (await cursor.fetchone())["active_claims"]

        available = task["quantity"] - task["completed"] - active_claims
        if available <= 0:
            await db.rollback()
            await callback.answer("Все места уже заняты.", show_alert=True)
            return

        try:
            await db.execute("""
                INSERT INTO claims (task_id, worker_id)
                VALUES (?, ?)
            """, (task_id, user_id))
            await db.commit()
        except aiosqlite.IntegrityError:
            await db.rollback()
            await callback.answer("Ты уже откликался на это задание.", show_alert=True)
            return

    await callback.message.answer(
        f"Ты взял задание #{task_id}.\n\n"
        f"Ссылка: {escape(task['link'])}\n\n"
        f"После выполнения отправь подтверждение:\n"
        f"<code>/proof {task_id} текст_подтверждения</code>",
        parse_mode="HTML"
    )
    await callback.answer("Задание принято!")


@dp.message(Command("proof"))
async def proof_handler(message: Message, bot: Bot):
    if await is_banned(message.from_user.id):
        await message.answer("⛔ Доступ ограничен.")
        return

    parts = (message.text or "").split(maxsplit=2)

    if len(parts) < 3 or not parts[1].isdigit():
        await message.answer(
            "Формат: /proof ID задания описание или ссылка на доказательство"
        )
        return

    task_id = int(parts[1])
    proof = parts[2][:1000]

    async with db_connect() as db:
        await db.execute("BEGIN IMMEDIATE")
        cursor = await db.execute("""
            SELECT c.id, t.owner_id, t.reward
            FROM claims c
            JOIN tasks t ON t.id=c.task_id
            WHERE c.task_id=? AND c.worker_id=?
            AND c.status='claimed' AND t.status='active'
        """, (task_id, message.from_user.id))
        claim = await cursor.fetchone()

        if not claim:
            await db.rollback()
            await message.answer("Активное задание не найдено.")
            return

        cursor = await db.execute("""
            UPDATE claims SET status='submitted', proof=?
            WHERE id=? AND status='claimed'
        """, (proof, claim["id"]))
        if cursor.rowcount == 0:
            await db.rollback()
            await message.answer("Подтверждение уже отправлено.")
            return
        await db.commit()

    keyboard = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(
            text="✅ Подтвердить и выплатить",
            callback_data=f"approve_{task_id}_{message.from_user.id}"
        ),
        InlineKeyboardButton(
            text="❌ Отклонить",
            callback_data=f"reject_{task_id}_{message.from_user.id}"
        )
    ]])

    try:
        await bot.send_message(
            claim["owner_id"],
            f"📩 <b>Новое подтверждение</b>\n\n"
            f"Задание: #{task_id}\n"
            f"Исполнитель: <code>{message.from_user.id}</code>\n"
            f"Доказательство: {escape(proof)}",
            reply_markup=keyboard,
            parse_mode="HTML"
        )
    except Exception:
        pass

    await message.answer(
        "📨 Подтверждение отправлено владельцу задания. "
        "Ожидай проверки."
    )


@dp.callback_query(F.data.startswith("approve_"))
async def approve_handler(callback: CallbackQuery, bot: Bot):
    parts = callback.data.split("_")
    if len(parts) != 3:
        await callback.answer("Ошибка запроса.", show_alert=True)
        return

    try:
        task_id = int(parts[1])
        worker_id = int(parts[2])
    except ValueError:
        await callback.answer("Некорректные данные заявки.", show_alert=True)
        return

    async with db_connect() as db:
        await db.execute("BEGIN IMMEDIATE")

        cursor = await db.execute(
            "SELECT * FROM tasks WHERE id=?",
            (task_id,)
        )
        task = await cursor.fetchone()

        cursor = await db.execute("""
            SELECT * FROM claims
            WHERE task_id=? AND worker_id=? AND status='submitted'
        """, (task_id, worker_id))
        claim = await cursor.fetchone()

        if not task or not claim:
            await db.rollback()
            await callback.answer("Заявка уже обработана.", show_alert=True)
            return

        if callback.from_user.id != task["owner_id"]:
            await db.rollback()
            await callback.answer("Только владелец задания может подтвердить.", show_alert=True)
            return

        if task["status"] != "active" or task["completed"] >= task["quantity"]:
            await db.rollback()
            await callback.answer("Задание уже закрыто.", show_alert=True)
            return

        reward = task["reward"]

        if task["remaining_budget"] < reward:
            await db.rollback()
            await callback.answer("Недостаточно средств в резерве.", show_alert=True)
            return

        await db.execute("""
            UPDATE users SET balance=balance+?
            WHERE user_id=?
        """, (reward, worker_id))
        await db.execute("""
            INSERT INTO ledger (user_id, amount, reason, reference)
            VALUES (?, ?, 'task_reward', ?)
        """, (worker_id, reward, f"task:{task_id}"))

        cursor = await db.execute("""
            SELECT u.referrer
            FROM users u
            JOIN users r ON r.user_id=u.referrer AND r.banned=0
            WHERE u.user_id=?
        """, (worker_id,))
        worker_row = await cursor.fetchone()
        if worker_row and worker_row["referrer"]:
            referral_bonus = 5000
            await db.execute("""
                INSERT OR IGNORE INTO referral_rewards
                (referred_user_id, referrer_id, amount)
                VALUES (?, ?, ?)
            """, (worker_id, worker_row["referrer"], referral_bonus))
            cursor = await db.execute("SELECT changes() AS inserted")
            if (await cursor.fetchone())["inserted"]:
                await db.execute("""
                    UPDATE users SET balance=balance+?
                    WHERE user_id=?
                """, (referral_bonus, worker_row["referrer"]))
                await db.execute("""
                    INSERT INTO ledger (user_id, amount, reason, reference)
                    VALUES (?, ?, 'referral_bonus', ?)
                """, (worker_row["referrer"], referral_bonus, f"invite:{worker_id}"))

        await db.execute("""
            UPDATE claims SET status='approved'
            WHERE id=?
        """, (claim["id"],))

        new_completed = task["completed"] + 1
        new_status = (
            "completed"
            if new_completed >= task["quantity"]
            else "active"
        )
        new_remaining_budget = task["remaining_budget"] - reward

        await db.execute("""
            UPDATE tasks
            SET completed=?, remaining_budget=?, status=?
            WHERE id=?
        """, (
            new_completed,
            new_remaining_budget,
            new_status,
            task_id
        ))

        await db.commit()

    try:
        await callback.message.edit_reply_markup(reply_markup=None)
    except Exception:
        pass

    await callback.answer("Выплата подтверждена!")

    try:
        await bot.send_message(
            worker_id,
            "✅ <b>Задание подтверждено!</b>\n\n"
            f"Тебе начислено: <b>{reward:,} BOOST</b>.",
            parse_mode="HTML"
        )
    except Exception:
        pass

    if new_status == "completed":
        try:
            await bot.send_message(
                task["owner_id"],
                f"🏁 Задание #{task_id} полностью выполнено."
            )
        except Exception:
            pass



@dp.callback_query(F.data.startswith("reject_"))
async def reject_handler(callback: CallbackQuery, bot: Bot):
    parts = callback.data.split("_")
    if len(parts) != 3:
        await callback.answer("Ошибка запроса.", show_alert=True)
        return
    try:
        task_id = int(parts[1])
        worker_id = int(parts[2])
    except ValueError:
        await callback.answer("Некорректные данные заявки.", show_alert=True)
        return

    async with db_connect() as db:
        await db.execute("BEGIN IMMEDIATE")
        cursor = await db.execute(
            "SELECT owner_id FROM tasks WHERE id=?",
            (task_id,)
        )
        task = await cursor.fetchone()
        if not task:
            await db.rollback()
            await callback.answer("Задание не найдено.", show_alert=True)
            return
        if callback.from_user.id != task["owner_id"]:
            await db.rollback()
            await callback.answer("Только владелец задания может отклонить.", show_alert=True)
            return
        cursor = await db.execute("""
            UPDATE claims SET status='rejected'
            WHERE task_id=? AND worker_id=? AND status='submitted'
        """, (task_id, worker_id))
        if cursor.rowcount == 0:
            await db.rollback()
            await callback.answer("Заявка уже обработана.", show_alert=True)
            return
        await db.commit()

    try:
        await callback.message.edit_reply_markup(reply_markup=None)
    except TelegramBadRequest:
        pass
    await callback.answer("Заявка отклонена.")
    try:
        await bot.send_message(
            worker_id,
            f"❌ Подтверждение по заданию #{task_id} отклонено владельцем. "
            "Место освобождено; повторно взять это задание нельзя."
        )
    except Exception:
        pass


# =========================================================
# BOOSTORA 2.0 — daily rewards, promo codes and admin tools
# =========================================================

DAILY_REWARD = 500


@dp.callback_query(F.data == "daily")
async def daily_reward_handler(callback: CallbackQuery):
    user_id = callback.from_user.id
    if await is_banned(user_id):
        await callback.answer("Доступ ограничен.", show_alert=True)
        return
    today = datetime.now(timezone.utc).date().isoformat()
    async with db_connect() as db:
        await db.execute("BEGIN IMMEDIATE")
        try:
            await db.execute(
                "INSERT INTO daily_rewards (user_id, reward_date, amount) VALUES (?, ?, ?)",
                (user_id, today, DAILY_REWARD)
            )
        except aiosqlite.IntegrityError:
            await db.rollback()
            await callback.answer("Сегодня бонус уже получен. Возвращайся завтра!", show_alert=True)
            return
        await db.execute(
            "UPDATE users SET balance=balance+? WHERE user_id=?",
            (DAILY_REWARD, user_id)
        )
        await db.execute("""
            INSERT INTO ledger (user_id, amount, reason, reference)
            VALUES (?, ?, 'daily_reward', ?)
        """, (user_id, DAILY_REWARD, today))
        await db.commit()
    await callback.answer(f"+{DAILY_REWARD} BOOST начислено!", show_alert=True)


@dp.callback_query(F.data == "promo_help")
async def promo_help_handler(callback: CallbackQuery):
    await callback.message.answer(
        "🎟 Для активации отправь команду: <code>/promo КОД</code>",
        parse_mode="HTML"
    )
    await callback.answer()


@dp.message(Command("promo"))
async def promo_handler(message: Message):
    parts = (message.text or "").split(maxsplit=1)
    if len(parts) != 2:
        await message.answer("Формат: /promo КОД")
        return
    code = parts[1].strip().upper()
    if not re.fullmatch(r"[A-Z0-9_-]{3,32}", code):
        await message.answer("Некорректный формат промокода.")
        return
    user_id = message.from_user.id
    if await is_banned(user_id):
        await message.answer("⛔ Доступ ограничен.")
        return

    async with db_connect() as db:
        await db.execute("BEGIN IMMEDIATE")
        cursor = await db.execute("""
            SELECT amount, max_uses, used_count, active
            FROM promo_codes WHERE code=?
        """, (code,))
        promo = await cursor.fetchone()
        if not promo or not promo["active"] or promo["used_count"] >= promo["max_uses"]:
            await db.rollback()
            await message.answer("Промокод не найден или лимит активаций исчерпан.")
            return
        try:
            await db.execute(
                "INSERT INTO promo_uses (code, user_id) VALUES (?, ?)",
                (code, user_id)
            )
        except aiosqlite.IntegrityError:
            await db.rollback()
            await message.answer("Ты уже активировал этот промокод.")
            return
        await db.execute(
            "UPDATE promo_codes SET used_count=used_count+1 WHERE code=?",
            (code,)
        )
        await db.execute(
            "UPDATE users SET balance=balance+? WHERE user_id=?",
            (promo["amount"], user_id)
        )
        await db.execute("""
            INSERT INTO ledger (user_id, amount, reason, reference)
            VALUES (?, ?, 'promo_code', ?)
        """, (user_id, promo["amount"], code))
        await db.commit()
    await message.answer(
        f"🎉 Промокод активирован! Начислено {promo['amount']:,} BOOST."
    )




@dp.message(Command("finance"))
async def finance_handler(message: Message):
    if not ADMIN_ID or message.from_user.id != ADMIN_ID:
        await message.answer("⛔ Раздел доступен только владельцу.")
        return

    async with db_connect() as db:
        cursor = await db.execute("""
            SELECT
                COUNT(*) AS payments_count,
                COUNT(DISTINCT user_id) AS buyers_count,
                COALESCE(SUM(stars), 0) AS stars_received,
                COALESCE(SUM(boost), 0) AS boost_issued
            FROM payments
        """)
        totals = await cursor.fetchone()
        cursor = await db.execute("""
            SELECT stars, boost, created_at
            FROM payments
            ORDER BY id DESC
            LIMIT 10
        """)
        recent = await cursor.fetchall()

    lines = [
        "👑 <b>ФИНАНСЫ ВЛАДЕЛЬЦА BOOSTORA</b>",
        "",
        f"⭐ Получено Telegram Stars: <b>{totals['stars_received']:,}</b>",
        f"🧾 Успешных платежей: <b>{totals['payments_count']}</b>",
        f"👥 Покупателей: <b>{totals['buyers_count']}</b>",
        f"💎 Начислено пользователям: <b>{totals['boost_issued']:,} BOOST</b>",
        "",
        "Важно: BOOST — внутренняя валюта пользователей, не деньги.",
        "Stars учитываются отдельно; этот отчёт не означает, что Stars уже выведены на банковский счёт."
    ]
    if recent:
        lines.extend(["", "<b>Последние пополнения:</b>"])
        for row in recent:
            lines.append(
                f"⭐ {row['stars']} Stars → {row['boost']:,} BOOST "
                f"({escape(row['created_at'])})"
            )
    await message.answer("\\n".join(lines), parse_mode="HTML")


@dp.message(Command("backup"))
async def backup_handler(message: Message):
    if not ADMIN_ID or message.from_user.id != ADMIN_ID:
        await message.answer("⛔ Команда доступна только администратору.")
        return
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            prefix="boostora-backup-", suffix=".sqlite3", delete=False
        ) as temp_file:
            temp_path = temp_file.name
        await create_database_backup(temp_path)
        await message.answer_document(
            FSInputFile(temp_path, filename="boostora-backup.sqlite3"),
            caption="🔐 Резервная копия базы BOOSTORA. Храни файл в безопасном месте."
        )
    except Exception:
        await message.answer("Не удалось создать или отправить резервную копию.")
        raise
    finally:
        if temp_path and os.path.exists(temp_path):
            os.unlink(temp_path)


@dp.message(Command("myid"))
async def myid_handler(message: Message):
    await message.answer(
        f"Твой Telegram ID: <code>{message.from_user.id}</code>\n"
        "Используй его для настройки ADMIN_ID в Railway Variables, "
        "если это твой бот.",
        parse_mode="HTML"
    )


@dp.message(Command("admin"))
async def admin_handler(message: Message):
    if not ADMIN_ID or message.from_user.id != ADMIN_ID:
        await message.answer("⛔ Команда доступна только администратору.")
        return
    async with db_connect() as db:
        cursor = await db.execute("SELECT COUNT(*) AS n FROM users")
        users_count = (await cursor.fetchone())["n"]
        cursor = await db.execute("SELECT COUNT(*) AS n FROM tasks")
        tasks_count = (await cursor.fetchone())["n"]
        cursor = await db.execute("SELECT COUNT(*) AS n FROM claims WHERE status='submitted'")
        pending_count = (await cursor.fetchone())["n"]
        cursor = await db.execute("SELECT COALESCE(SUM(balance), 0) AS n FROM users")
        balance_sum = (await cursor.fetchone())["n"]
        cursor = await db.execute("SELECT COUNT(*) AS n FROM payments")
        payments_count = (await cursor.fetchone())["n"]
    await message.answer(
        "🛡 <b>BOOSTORA ADMIN</b>\n\n"
        f"👥 Пользователей: {users_count}\n"
        f"📋 Заданий: {tasks_count}\n"
        f"⏳ На проверке: {pending_count}\n"
        f"💎 Балансы: {balance_sum:,} BOOST\n"
        f"⭐ Платежей Stars: {payments_count}\n\n"
        "Создать промокод: <code>/makepromo CODE AMOUNT USES</code>\nЗаявки на вывод: <code>/withdrawals</code>",
        parse_mode="HTML"
    )


@dp.message(Command("makepromo"))
async def makepromo_handler(message: Message):
    if not ADMIN_ID or message.from_user.id != ADMIN_ID:
        await message.answer("⛔ Команда доступна только администратору.")
        return
    parts = (message.text or "").split()
    if len(parts) != 4:
        await message.answer("Формат: /makepromo CODE AMOUNT USES")
        return
    code = parts[1].upper()
    if not re.fullmatch(r"[A-Z0-9_-]{3,32}", code):
        await message.answer("Код: 3–32 символа A-Z, 0-9, _ или -.")
        return
    if not parts[2].isdigit() or not parts[3].isdigit():
        await message.answer("Сумма и лимит должны быть числами.")
        return
    amount, uses = int(parts[2]), int(parts[3])
    if amount < 1 or amount > 10_000_000 or uses < 1 or uses > 100_000:
        await message.answer("Сумма: 1–10 000 000 BOOST; активации: 1–100 000.")
        return
    async with db_connect() as db:
        try:
            await db.execute(
                "INSERT INTO promo_codes (code, amount, max_uses) VALUES (?, ?, ?)",
                (code, amount, uses)
            )
            await db.commit()
        except aiosqlite.IntegrityError:
            await message.answer("Такой промокод уже существует.")
            return
    await message.answer(
        f"✅ Промокод <code>{code}</code> создан: {amount:,} BOOST, активаций: {uses}.",
        parse_mode="HTML"
    )


@dp.message(Command("ledger"))
async def ledger_handler(message: Message):
    async with db_connect() as db:
        cursor = await db.execute("""
            SELECT amount, reason, created_at
            FROM ledger WHERE user_id=?
            ORDER BY id DESC LIMIT 10
        """, (message.from_user.id,))
        rows = await cursor.fetchall()
    if not rows:
        await message.answer("История операций пока пуста.")
        return
    lines = ["📒 <b>Последние операции</b>"]
    for row in rows:
        sign = "+" if row["amount"] > 0 else ""
        lines.append(f"{sign}{row['amount']:,} BOOST — {escape(row['reason'])} ({escape(row['created_at'])})")
    await message.answer("\n".join(lines), parse_mode="HTML")



# =========================================================
# Application startup
# =========================================================

async def main():
    if not BOT_TOKEN:
        raise RuntimeError(
            "BOT_TOKEN is not set. Add BOT_TOKEN in Railway Variables."
        )

    await init_db()

    bot = Bot(token=BOT_TOKEN)
    try:
        print("BOOSTORA is starting...")
        await dp.start_polling(bot)
    finally:
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())