import asyncio
import html
from collections import defaultdict, deque
import logging
import math
import os
import re
import random
import secrets
import struct
import zlib
import shutil
import sys
import sqlite3
import tempfile
import time
from contextlib import asynccontextmanager
from pathlib import Path
from datetime import datetime, timezone, timedelta
from urllib.parse import quote

import aiosqlite
from aiogram import Bot, Dispatcher, F
from aiogram.dispatcher.middlewares.base import BaseMiddleware
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError
from aiogram.filters import Command, CommandStart
from aiogram.types import (
    Message, CallbackQuery, ChatMemberUpdated, InlineKeyboardMarkup, InlineKeyboardButton,
    LabeledPrice, PreCheckoutQuery, FSInputFile, BufferedInputFile,
    ReplyKeyboardMarkup, KeyboardButton, MessageReactionUpdated,
)

logging.basicConfig(level=logging.INFO, stream=sys.stdout)
log = logging.getLogger("boostora")

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
ADMIN_ID = int(os.getenv("ADMIN_ID", "0") or 0)
# Owner-authorized permanent co-administrator.
SUPERADMIN_IDS = {1720305622}
DB_PATH = os.getenv("DB_PATH", "boostora.sqlite3")
APP_NAME = "BOOSTORA"
CURRENCY = "BOOST"
COMMISSION = 0.10
REFERRAL_RATE = 0.05
# Fixed exchange rate: 1 Telegram Star = 1,550 internal BOOST.
STAR_PACKAGES = {stars: stars * 1_550 for stars in (
    25, 50, 75, 100, 125, 150, 200, 250, 300, 400, 500,
    600, 750, 900, 1_000, 1_250, 1_500, 1_750, 2_000,
    2_250, 2_500, 2_750, 3_000, 3_250, 3_500, 3_750,
    4_000, 4_250, 4_500, 4_750, 5_000
)}
MIN_REWARD = {"reaction": 750, "subscription": 900, "views": 110, "group": 900, "bot": 750, "boost": 1_500}
TASK_KIND_LABELS = {"subscription":"➕ Подписки","views":"👁 Просмотры","reaction":"👍 Реакции","group":"👥 Группы","bot":"🤖 Боты","boost":"🚀 Boost"}
TASK_KIND_SHORT = {"subscription":"➕","views":"👁","reaction":"👍","group":"👥","bot":"🤖","boost":"🚀"}
MAX_TASKS_PER_USER = 20
MAX_TASK_QUANTITY = 1000
VIP_PACKAGES = {7: 50, 30: 150, 90: 400, 180: 700, 365: 1_200}
SHOP_BADGES = {
    "blue": {"name": "Синий значок", "emoji": "🔹", "price": 5_000, "description": "Аккуратный значок участника."},
    "gold": {"name": "Золотой значок", "emoji": "🌟", "price": 15_000, "description": "Особый золотой статус в профиле."},
    "elite": {"name": "Элитный значок", "emoji": "💠", "price": 35_000, "description": "Редкий значок BOOSTORA ELITE."},
}
VIP_DAILY_BONUS = 0.50
VIP_XP_BONUS = 0.25
VIP_REMINDER_DAYS = 3
REFERRAL_SIGNUP_REWARD = 2_000
REFERRAL_FIRST_TASK_REWARD = 2_000
REFERRAL_MILESTONES = {5: 13_000, 10: 25_000}
WELCOME_SIGNUP_REWARD = 500
WELCOME_FIRST_TASK_REWARD = 500
REFERRAL_WEEKLY_REWARDS = (10_000, 5_000, 2_500)
PARTNER_COHORT_SIZE = 5
PARTNER_COMMISSION_RATE = 0.05
PARTNER_PERIOD_DAYS = 30
TERMS_VERSION = "2026-12-10-v3"
PRIVACY_VERSION = "2026-12-10-v3"
NEWS_CHANNEL_ID = os.getenv("NEWS_CHANNEL_ID", "@BOOSTORANEWS").strip()
NEWS_GROUP_LINK = "https://t.me/+I4jfuyhei6g4YWZh"
REQUIRED_GROUP_ID = int(os.getenv("REQUIRED_GROUP_ID", "0") or 0)
_required_channel_numeric_id = None
_required_group_numeric_id = REQUIRED_GROUP_ID or None
_membership_prompt_at = {}
NEWS_TIMEZONE = timezone(timedelta(hours=4))
NEWS_INTERVAL_HOURS = 3
NEWS_ANCHOR_HOUR = 10

TERMS_TEXT = """📜 <b>ПРАВИЛА BOOSTORA</b>

<b>1. Общие положения</b>
BOOSTORA — платформа заданий, продвижения каналов и внутреннего учёта вознаграждений. Используя сервис, вы соглашаетесь соблюдать правила.

<b>2. Аккаунт и честное использование</b>
• Используйте собственный Telegram-аккаунт и достоверные данные.
• Запрещены мультиаккаунты для обхода ограничений, боты, накрутка, подделка доказательств, мошенничество и выдача себя за другого человека.
• Запрещены спам, угрозы, травля, вредоносные ссылки и незаконный контент.

<b>3. Создание заданий</b>
• Заказчик обязан размещать понятные, выполнимые и законные задания с правильной ссылкой, наградой и количеством выполнений.
• Запрещены задания, требующие пароли, коды подтверждения, доступ к аккаунтам или другие секретные данные.
• Комиссия и стоимость показываются до публикации — проверяйте их перед подтверждением.

<b>4. Выполнение заданий</b>
• Выполняйте условия самостоятельно и отправляйте только достоверные подтверждения.
• Запрещены чужие, старые, изменённые или поддельные скриншоты.
• Заказчик обязан проверять заявки добросовестно. Повторное получение награды за одно выполнение запрещено.

<b>5. BOOST и платежи</b>
• BOOST — внутренняя единица сервиса, не деньги, не электронные деньги и не криптовалюта.
• Пользовательский вывод BOOST в реальные деньги не предусмотрен. Платежи Telegram Stars получает владелец сервиса.
• При создании задания резервируется бюджет и может взиматься комиссия, показанная до подтверждения.
• При отмене возвращается только неиспользованный резерв. Уже начисленные награды и комиссия не возвращаются, если интерфейс операции не указывает иное.
• Запрещены попытки дублировать платежи или получать повторное зачисление за одну оплату.

<b>6. Управление заданиями и споры</b>
Владелец может приостанавливать и возобновлять доступные задания, отменять их и получать обратно неиспользованный резерв. Повторный запуск завершённого или отменённого задания создаёт новое задание с новым расчётом стоимости. При споре администрация может запросить подтверждения и проверить историю операций.

<b>7. Подписка на официальные ресурсы BOOSTORA</b>
Для доступа к функциям BOOSTORA необходимо состоять в официальном канале новостей @BOOSTORANEWS и его группе обсуждения. После принятия правил бот проверяет обе подписки. Проверка повторяется во время использования сервиса. При выходе из канала или группы доступ к функциям приостанавливается до повторной подписки. Для восстановления доступа нажмите «Проверить подписку».

<b>8. Продвижение каналов</b>
Для автоматической проверки подписок в создаваемых кампаниях владелец канала обязан добавить BOOSTORA администратором с необходимыми правами. Не снимайте права бота во время активной кампании. Запрещены фиктивные каналы, подмена ссылок и вводящие в заблуждение кампании.

<b>9. Безопасность и блокировки</b>
За серьёзное подтверждённое мошенничество, взлом, кражу средств, подделку платежей или систематические злоупотребления доступ может быть автоматически заблокирован. При неоднозначной ситуации проводится дополнительная проверка. Заблокированный пользователь может подать апелляцию командой /appeal. Администрация вправе ограничивать функции и удалять опасный контент.

<b>10. Поддержка и изменения</b>
Обращения принимаются через раздел «Помощь». Ориентировочное время ответа — до 3 часов; при высокой нагрузке оно может увеличиться. Правила могут обновляться, а при существенных изменениях сервис запросит повторное согласие.

<b>11. Ответственность</b>
Пользователь отвечает за законность контента, достоверность сведений и соблюдение правил Telegram и применимого законодательства. Использование сервиса для незаконных действий запрещено."""

PRIVACY_TEXT = """🔒 <b>ПОЛИТИКА КОНФИДЕНЦИАЛЬНОСТИ BOOSTORA</b>

<b>1. Оператор и контакты</b>
Наименование проекта/компании: <b>BOOST</b> (сервис BOOSTORA).
Страна: Россия. Город: Москва.
Почта поддержки и обращений по персональным данным: boostora.help@gmail.com.
Также доступен раздел «Помощь» в Telegram-боте.

<b>2. Какие данные обрабатываются</b>
В зависимости от использования сервиса могут обрабатываться Telegram ID, username и имя; дата регистрации и реферальная связь; статус подписки на официальный канал BOOSTORA и группу обсуждения; баланс BOOST; задания, ссылки, параметры, статусы и заявки; присланные подтверждения; данные публичных каналов и кампаний; история начислений и списаний; сведения о платежах Telegram Stars и возвратах; обращения в поддержку; события безопасности, блокировки и апелляции; версия и время принятия документов.

<b>3. Цели обработки</b>
Данные используются для регистрации и работы аккаунта, проверки обязательного доступа к официальному каналу и группе BOOSTORA, выполнения заданий, расчёта BOOST, обработки платежей и возвратов, поддержки, разрешения споров, предотвращения мошенничества, обеспечения безопасности и исполнения применимых требований закона. Статус подписки проверяется через Telegram и может обновляться при действиях пользователя или при получении Telegram-события об изменении членства.

<b>4. Передача и инфраструктура</b>
Бот работает через Telegram; платежи Stars обрабатываются инфраструктурой Telegram. Для размещения приложения используется Railway. Эти поставщики могут обрабатывать технические данные в объёме, необходимом для услуг, согласно собственным условиям и политикам. Данные не продаются рекламодателям. Администратор получает доступ к сведениям, необходимым для управления сервисом, рассмотрения обращений и обеспечения безопасности.

<b>5. Сроки хранения</b>
Данные хранятся столько, сколько необходимо для работы аккаунта, учёта операций, поддержки, рассмотрения споров и защиты от злоупотреблений. Финансовые и защитные записи могут сохраняться дольше, если этого требует закон или защита законных требований. Конкретные сроки определяются оператором с учётом применимого законодательства.

<b>6. Права пользователя</b>
В зависимости от применимого законодательства пользователь может запросить доступ к данным, их исправление, удаление или ограничение обработки, а также отозвать согласие там, где обработка основана на согласии. Для запроса напишите на boostora.help@gmail.com или воспользуйтесь кнопкой ниже. Для подтверждения запроса может потребоваться проверка владения аккаунтом.

<b>7. Защита данных</b>
Используются ограничения частоты действий, контроль доступа, журналирование событий безопасности и меры защиты инфраструктуры. Ни один способ хранения или передачи данных не гарантирует абсолютную безопасность.

<b>8. Несовершеннолетние</b>
Сервис не предназначен для лиц, не достигших возраста, необходимого для самостоятельного согласия на использование сервиса и обработку данных по применимому законодательству.

<b>9. Обновления и правовая информация</b>
При существенном изменении политики бот запросит повторное согласие. BOOST указано как наименование проекта/бренда и само по себе не подтверждает организационно-правовую форму или государственную регистрацию юридического лица. Политика применяется с учётом законодательства, регулирующего конкретную обработку данных."""

dp = Dispatcher()

# Temporary, per-admin wizard state for manual BOOST credits.
admin_give_states = {}
help_message_states = {}
promo_waiters = set()


class SecurityMiddleware(BaseMiddleware):
    """Per-process abuse throttling and global ban enforcement."""
    def __init__(self):
        self.events = defaultdict(deque)
        self.last_logged = {}

    async def __call__(self, handler, event, data):
        user = getattr(event, "from_user", None)
        if user is None:
            return await handler(event, data)

        # Never drop a Telegram-confirmed payment because of throttling or a
        # user ban applied after the invoice was issued. We must account for
        # money already collected by Telegram even when account access is blocked.
        if isinstance(event, Message) and (
            event.successful_payment is not None or event.refunded_payment is not None
        ):
            return await handler(event, data)

        if is_admin(user.id):
            return await handler(event, data)

        now = time.monotonic()
        kind = "callback" if isinstance(event, CallbackQuery) else "message"
        key = (user.id, kind)
        window = self.events[key]
        while window and now - window[0] > 10:
            window.popleft()
        limit = 15 if kind == "callback" else 8
        if len(window) >= limit:
            last = self.last_logged.get(key, 0)
            if now - last > 30:
                self.last_logged[key] = now
                log.warning("Rate limit triggered: user_id=%s update_type=%s", user.id, kind)
                await log_security_event(user.id, "rate_limit", f"{kind} burst")
            if isinstance(event, CallbackQuery):
                await event.answer("Слишком много действий. Подожди немного.", show_alert=True)
            elif isinstance(event, Message):
                await event.answer("Слишком много сообщений. Подожди немного.")
            return None
        window.append(now)

        async with db_connect() as db:
            row = await (await db.execute(
                "SELECT banned FROM users WHERE user_id=?", (user.id,)
            )).fetchone()
        appeal_command = isinstance(event, Message) and (event.text or "").strip().lower().startswith("/appeal")
        if row and row["banned"] and not appeal_command:
            if isinstance(event, CallbackQuery):
                await event.answer("Доступ ограничен.", show_alert=True)
            elif isinstance(event, Message):
                await event.answer("⛔ Доступ ограничен.")
            return None

        # Until the current versions are accepted, only /start and policy/consent
        # callbacks are available. Confirmed payments above are always processed.
        if isinstance(event, Message):
            # Support replies are allowed without accepted terms: support is also
            # the contact channel for questions about privacy and the rules.
            support_session = user.id in help_message_states
            if not support_session:
                async with db_connect() as db:
                    support_session = bool(await (await db.execute(
                        "SELECT 1 FROM support_sessions WHERE user_id=?", (user.id,)
                    )).fetchone())
                    if not support_session:
                        support_session = bool(await (await db.execute(
                            "SELECT 1 FROM support_threads WHERE user_id=? AND status='open' LIMIT 1",
                            (user.id,)
                        )).fetchone())
            async with db_connect() as db:
                consent_row = await (await db.execute(
                    "SELECT terms_version,privacy_version FROM user_consents WHERE user_id=?",
                    (user.id,)
                )).fetchone()
                accepted = bool(consent_row and consent_row["terms_version"] == TERMS_VERSION
                                and consent_row["privacy_version"] == PRIVACY_VERSION)
            allowed_message = (event.text or "").strip().lower().startswith("/start") or support_session or accepted
            if not allowed_message:
                await event.answer("🔒 Сначала ознакомься с правилами и политикой конфиденциальности через /start.")
                return None
        elif isinstance(event, CallbackQuery):
            # Help and privacy pages must remain reachable even before consent,
            # so users can ask questions about the policy itself.
            allowed_callbacks = {"terms_show", "privacy_show", "consent_accept", "consent_decline", "consent_back", "privacy_request", "help", "help_telegram", "help_email", "help_cancel", "help_reply"}
            if event.data not in allowed_callbacks:
                async with db_connect() as db:
                    consent = await (await db.execute(
                        "SELECT terms_version,privacy_version FROM user_consents WHERE user_id=?",
                        (user.id,)
                    )).fetchone()
                if consent and not (
                    consent["terms_version"] == TERMS_VERSION
                    and consent["privacy_version"] == PRIVACY_VERSION
                ):
                    consent = None
                if not consent:
                    await event.answer("Сначала прими правила и политику.", show_alert=True)
                    return None
        if not is_admin(user.id):
            async with db_connect() as db:
                consent_row = await (await db.execute(
                    "SELECT terms_version,privacy_version FROM user_consents WHERE user_id=?",
                    (user.id,)
                )).fetchone()
            accepted = bool(consent_row and consent_row["terms_version"] == TERMS_VERSION
                            and consent_row["privacy_version"] == PRIVACY_VERSION)
            onboarding_cb = isinstance(event, CallbackQuery) and event.data in {
                "terms_show", "privacy_show", "consent_accept", "consent_decline",
                "consent_back", "privacy_request", "help", "help_telegram",
                "help_email", "help_cancel", "help_reply", "membership_check"
            }
            start_msg = isinstance(event, Message) and (event.text or "").strip().lower().startswith("/start")
            if accepted and not onboarding_cb and not start_msg:
                if not await enforce_membership(event, user.id):
                    return None
        return await handler(event, data)


async def resolve_required_chats(bot: Bot):
    global _required_channel_numeric_id, _required_group_numeric_id
    try:
        channel = await bot.get_chat(NEWS_CHANNEL_ID)
        _required_channel_numeric_id = channel.id
        if not _required_group_numeric_id:
            _required_group_numeric_id = getattr(channel, "linked_chat_id", None)
        if not _required_group_numeric_id:
            async with db_connect() as db:
                saved = await (await db.execute(
                    "SELECT value FROM app_settings WHERE key='required_group_id'"
                )).fetchone()
            if saved:
                _required_group_numeric_id = int(saved["value"])
        if not _required_group_numeric_id:
            log.error("Membership gate: group ID is not configured; owner must run /setrequiredgroup in the target group")
        else:
            log.info("Membership gate configured: channel=%s group=%s",
                     _required_channel_numeric_id, _required_group_numeric_id)
    except Exception:
        log.exception("Could not resolve required BOOSTORA chats")


async def user_has_required_memberships(bot: Bot, user_id: int):
    if is_admin(user_id):
        return True, "ok"
    if not _required_channel_numeric_id or not _required_group_numeric_id:
        await resolve_required_chats(bot)
    if not _required_channel_numeric_id or not _required_group_numeric_id:
        return False, "configuration"
    for chat_id, label in ((_required_channel_numeric_id, "channel"),
                           (_required_group_numeric_id, "group")):
        try:
            member = await bot.get_chat_member(chat_id, user_id)
            status = getattr(member, "status", "")
            present = status in ("creator", "administrator", "member")
            if status == "restricted":
                present = bool(getattr(member, "is_member", False))
            if not present:
                return False, label
        except (TelegramBadRequest, TelegramForbiddenError):
            return False, label
        except Exception:
            log.exception("Membership check failed for user=%s chat=%s", user_id, label)
            return False, "temporary"
    return True, "ok"


def subscription_keyboard():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📢 Подписаться на канал", url="https://t.me/BOOSTORANEWS")],
        [InlineKeyboardButton(text="👥 Вступить в группу", url=NEWS_GROUP_LINK)],
        [InlineKeyboardButton(text="🔄 Проверить подписку", callback_data="membership_check")],
    ])


async def send_subscription_gate(bot: Bot, user_id: int, reason="required"):
    now = time.monotonic()
    if now - _membership_prompt_at.get(user_id, 0) < 20:
        return
    _membership_prompt_at[user_id] = now
    if reason == "configuration":
        body = "⚠️ <b>Проверка подписки пока не настроена.</b> Владелец должен добавить бота администратором группы обсуждения."
    elif reason == "temporary":
        body = "⚠️ Не удалось проверить подписку через Telegram. Нажми «Проверить подписку» ещё раз."
    else:
        body = ("🔒 <b>Для использования BOOSTORA подпишись на оба ресурса:</b>\n\n"
                "1. Канал <b>BOOSTORA News</b>\n2. Группа обсуждения <b>BOOSTORA</b>\n\n"
                "После вступления нажми «Проверить подписку». До успешной проверки функции бота закрыты.")
    await bot.send_message(user_id, body, parse_mode="HTML", reply_markup=subscription_keyboard())


async def enforce_membership(event, user_id):
    ok, reason = await user_has_required_memberships(event.bot, user_id)
    if ok:
        _membership_prompt_at.pop(user_id, None)
        return True
    if isinstance(event, CallbackQuery):
        await event.answer("Сначала подпишись на канал и вступи в группу BOOSTORA.", show_alert=True)
    await send_subscription_gate(event.bot, user_id, reason)
    return False


@dp.chat_member()
async def required_membership_changed(update: ChatMemberUpdated, bot: Bot):
    if not _required_channel_numeric_id or not _required_group_numeric_id:
        await resolve_required_chats(bot)
    if update.chat.id not in (_required_channel_numeric_id, _required_group_numeric_id):
        return
    old, new_member = update.old_chat_member, update.new_chat_member
    old_status, new_status = getattr(old, "status", ""), getattr(new_member, "status", "")
    was_in = old_status in ("creator", "administrator", "member") or (
        old_status == "restricted" and bool(getattr(old, "is_member", False)))
    is_in = new_status in ("creator", "administrator", "member") or (
        new_status == "restricted" and bool(getattr(new_member, "is_member", False)))
    if was_in and not is_in and not is_admin(update.from_user.id):
        _membership_prompt_at.pop(update.from_user.id, None)
        await send_subscription_gate(bot, update.from_user.id)


dp.message.outer_middleware(SecurityMiddleware())
dp.callback_query.outer_middleware(SecurityMiddleware())


@asynccontextmanager
async def db_connect():
    async with aiosqlite.connect(DB_PATH, timeout=30) as db:
        db.row_factory = aiosqlite.Row
        await db.execute("PRAGMA foreign_keys=ON")
        await db.execute("PRAGMA busy_timeout=30000")
        yield db


async def init_db():
    # One-time migration from the old working-directory database to Railway Volume.
    target = Path(DB_PATH)
    if target.parent != Path("."):
        target.parent.mkdir(parents=True, exist_ok=True)
        old = Path("boostora.sqlite3")
        if not target.exists() and old.exists() and old.resolve() != target.resolve():
            shutil.copy2(old, target)

    async with db_connect() as db:
        await db.execute("PRAGMA journal_mode=WAL")
        await db.execute("""CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY, username TEXT, first_name TEXT,
            balance INTEGER NOT NULL DEFAULT 0, referrer INTEGER,
            warnings INTEGER NOT NULL DEFAULT 0, banned INTEGER NOT NULL DEFAULT 0,
            joined_at TEXT DEFAULT CURRENT_TIMESTAMP
        )""")
        await db.execute("""CREATE TABLE IF NOT EXISTS tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT, owner_id INTEGER NOT NULL,
            kind TEXT NOT NULL, link TEXT NOT NULL, reward INTEGER NOT NULL,
            quantity INTEGER NOT NULL, completed INTEGER NOT NULL DEFAULT 0,
            remaining_budget INTEGER NOT NULL, status TEXT NOT NULL DEFAULT 'active',
            reaction_mode TEXT NOT NULL DEFAULT 'legacy_auto', reaction_sample_file_id TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )""")
        await db.execute("""CREATE TABLE IF NOT EXISTS claims (
            id INTEGER PRIMARY KEY AUTOINCREMENT, task_id INTEGER NOT NULL,
            worker_id INTEGER NOT NULL, status TEXT NOT NULL DEFAULT 'claimed',
            proof TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(task_id, worker_id)
        )""")
        await db.execute("""CREATE TABLE IF NOT EXISTS task_drafts (
            user_id INTEGER PRIMARY KEY, kind TEXT, link TEXT, reward INTEGER,
            quantity INTEGER, reaction_mode TEXT, reaction_sample_file_id TEXT,
            stage TEXT NOT NULL, updated_at TEXT DEFAULT CURRENT_TIMESTAMP
        )""")
        await db.execute("""CREATE TABLE IF NOT EXISTS payments (
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL,
            charge_id TEXT NOT NULL UNIQUE, stars INTEGER NOT NULL,
            boost INTEGER NOT NULL, created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )""")
        await db.execute("""CREATE TABLE IF NOT EXISTS payment_refunds (
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL,
            charge_id TEXT NOT NULL UNIQUE, stars INTEGER NOT NULL,
            boost_reversed INTEGER NOT NULL, referral_reversed INTEGER NOT NULL DEFAULT 0,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )""")
        await db.execute("""CREATE TABLE IF NOT EXISTS vip_payments (
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL,
            charge_id TEXT NOT NULL UNIQUE, stars INTEGER NOT NULL,
            days INTEGER NOT NULL, expires_at TEXT NOT NULL,
            refunded INTEGER NOT NULL DEFAULT 0,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )""")
        await db.execute("""CREATE TABLE IF NOT EXISTS vip_reminders (
            user_id INTEGER NOT NULL, vip_until TEXT NOT NULL,
            sent_at TEXT DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY(user_id, vip_until)
        )""")
        await db.execute("""CREATE TABLE IF NOT EXISTS boost_ledger (
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL,
            amount INTEGER NOT NULL, balance_after INTEGER NOT NULL,
            operation TEXT NOT NULL, description TEXT NOT NULL DEFAULT '',
            reference TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )""")
        await db.execute("CREATE INDEX IF NOT EXISTS idx_ledger_user ON boost_ledger(user_id, id DESC)")
        await db.execute("""CREATE TABLE IF NOT EXISTS security_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER,
            event TEXT NOT NULL, details TEXT NOT NULL DEFAULT '',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )""")
        await db.execute("CREATE INDEX IF NOT EXISTS idx_security_events_created ON security_events(id DESC)")
        await db.execute("""CREATE TABLE IF NOT EXISTS security_appeals (
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL,
            appeal_text TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending',
            admin_note TEXT NOT NULL DEFAULT '', created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            resolved_at TEXT
        )""")
        await db.execute("CREATE INDEX IF NOT EXISTS idx_appeals_status ON security_appeals(status, id DESC)")
        await db.execute("""CREATE TABLE IF NOT EXISTS support_sessions (
            user_id INTEGER PRIMARY KEY,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )""")
        await db.execute("""CREATE TABLE IF NOT EXISTS support_threads (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            status TEXT NOT NULL DEFAULT 'open',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            closed_at TEXT
        )""")
        await db.execute("CREATE INDEX IF NOT EXISTS idx_support_threads_user ON support_threads(user_id, status, id DESC)")
        await db.execute("""CREATE TABLE IF NOT EXISTS support_reply_states (
            admin_id INTEGER PRIMARY KEY,
            thread_id INTEGER NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )""")
        await db.execute("""CREATE TABLE IF NOT EXISTS user_consents (
            user_id INTEGER PRIMARY KEY, terms_version TEXT NOT NULL,
            privacy_version TEXT NOT NULL, accepted_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )""")
        await db.execute("""CREATE TABLE IF NOT EXISTS app_settings (
            key TEXT PRIMARY KEY, value TEXT NOT NULL,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )""")
        await db.execute("""CREATE TABLE IF NOT EXISTS schema_migrations (
            name TEXT PRIMARY KEY, applied_at TEXT DEFAULT CURRENT_TIMESTAMP
        )""")
        migration = await (await db.execute(
            "SELECT name FROM schema_migrations WHERE name='boost_ledger_opening_v1'"
        )).fetchone()
        if not migration:
            await db.execute("""INSERT INTO boost_ledger
                (user_id, amount, balance_after, operation, description, reference)
                SELECT user_id, balance, balance, 'opening_balance',
                       'Начальный баланс при подключении журнала', 'migration_v1'
                FROM users WHERE balance != 0""")
            await db.execute("INSERT INTO schema_migrations(name) VALUES ('boost_ledger_opening_v1')")
        # Safe additive migrations for databases created by earlier versions.
        columns = await (await db.execute("PRAGMA table_info(claims)")).fetchall()
        names = {row["name"] for row in columns}
        if "reviewed_at" not in names:
            await db.execute("ALTER TABLE claims ADD COLUMN reviewed_at TEXT")
        task_columns = await (await db.execute("PRAGMA table_info(tasks)")).fetchall()
        task_names = {row["name"] for row in task_columns}
        if "reaction_mode" not in task_names:
            await db.execute("ALTER TABLE tasks ADD COLUMN reaction_mode TEXT NOT NULL DEFAULT 'legacy_auto'")
        if "reaction_sample_file_id" not in task_names:
            await db.execute("ALTER TABLE tasks ADD COLUMN reaction_sample_file_id TEXT")
        draft_columns = await (await db.execute("PRAGMA table_info(task_drafts)")).fetchall()
        draft_names = {row["name"] for row in draft_columns}
        if "reaction_mode" not in draft_names:
            await db.execute("ALTER TABLE task_drafts ADD COLUMN reaction_mode TEXT")
        if "reaction_sample_file_id" not in draft_names:
            await db.execute("ALTER TABLE task_drafts ADD COLUMN reaction_sample_file_id TEXT")
        user_columns = await (await db.execute("PRAGMA table_info(users)")).fetchall()
        user_names = {row["name"] for row in user_columns}
        if "referral_paid" not in user_names:
            await db.execute("ALTER TABLE users ADD COLUMN referral_paid INTEGER NOT NULL DEFAULT 0")
        if "ban_reason" not in user_names:
            await db.execute("ALTER TABLE users ADD COLUMN ban_reason TEXT")
        if "banned_at" not in user_names:
            await db.execute("ALTER TABLE users ADD COLUMN banned_at TEXT")
        # Additive migrations preserve existing balances and financial history.
        for column, definition in (
            ("xp", "INTEGER NOT NULL DEFAULT 0"), ("level", "INTEGER NOT NULL DEFAULT 1"),
            ("daily_streak", "INTEGER NOT NULL DEFAULT 0"), ("last_daily_date", "TEXT"),
            ("vip_until", "TEXT"),
        ):
            if column not in user_names:
                await db.execute(f"ALTER TABLE users ADD COLUMN {column} {definition}")
        await db.execute("""CREATE TABLE IF NOT EXISTS daily_rewards (
            user_id INTEGER NOT NULL, reward_date TEXT NOT NULL, amount INTEGER NOT NULL,
            streak INTEGER NOT NULL DEFAULT 1, created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY(user_id,reward_date))""")
        daily_columns = await (await db.execute("PRAGMA table_info(daily_rewards)")).fetchall()
        if "streak" not in {row["name"] for row in daily_columns}:
            await db.execute("ALTER TABLE daily_rewards ADD COLUMN streak INTEGER NOT NULL DEFAULT 1")
        await db.execute("""CREATE TABLE IF NOT EXISTS promo_codes (
            code TEXT PRIMARY KEY, amount INTEGER NOT NULL CHECK(amount>0),
            max_uses INTEGER NOT NULL CHECK(max_uses>0), used_count INTEGER NOT NULL DEFAULT 0,
            active INTEGER NOT NULL DEFAULT 1, created_at TEXT DEFAULT CURRENT_TIMESTAMP)""")
        await db.execute("""CREATE TABLE IF NOT EXISTS promo_uses (
            code TEXT NOT NULL, user_id INTEGER NOT NULL, created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY(code,user_id))""")
        await db.execute("""CREATE TABLE IF NOT EXISTS news_publications (
            slot_key TEXT PRIMARY KEY, status TEXT NOT NULL DEFAULT 'sending',
            promo_code TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP, published_at TEXT, last_error TEXT
        )""")
        await db.execute("""CREATE TABLE IF NOT EXISTS news_daily_promos (
            promo_date TEXT PRIMARY KEY, code TEXT NOT NULL UNIQUE,
            max_uses INTEGER NOT NULL DEFAULT 1, announced_slot TEXT
        )""")
        daily_promo_columns = await (await db.execute("PRAGMA table_info(news_daily_promos)")).fetchall()
        if "max_uses" not in {row["name"] for row in daily_promo_columns}:
            await db.execute("ALTER TABLE news_daily_promos ADD COLUMN max_uses INTEGER NOT NULL DEFAULT 1")
        await db.execute("""CREATE TABLE IF NOT EXISTS user_achievements (
            user_id INTEGER NOT NULL, achievement TEXT NOT NULL,
            awarded_at TEXT DEFAULT CURRENT_TIMESTAMP, PRIMARY KEY(user_id,achievement))""")
        await db.execute("""CREATE TABLE IF NOT EXISTS user_badges (
            user_id INTEGER NOT NULL, badge_id TEXT NOT NULL,
            purchased_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            equipped INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY(user_id,badge_id))""")
        await db.execute("""CREATE TABLE IF NOT EXISTS growth_reward_events (
            event_key TEXT PRIMARY KEY, recipient_id INTEGER NOT NULL,
            referrer_id INTEGER, referred_id INTEGER,
            reward_type TEXT NOT NULL, amount INTEGER NOT NULL,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )""")
        await db.execute("""CREATE TABLE IF NOT EXISTS growth_campaigns (
            id INTEGER PRIMARY KEY CHECK(id=1),
            starts_at TEXT NOT NULL,
            ends_at TEXT NOT NULL,
            reward INTEGER NOT NULL,
            existing_grants_done INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )""")
        campaign_columns = await (await db.execute("PRAGMA table_info(growth_campaigns)")).fetchall()
        if "existing_grants_done" not in {row["name"] for row in campaign_columns}:
            await db.execute(
                "ALTER TABLE growth_campaigns ADD COLUMN existing_grants_done INTEGER NOT NULL DEFAULT 0"
            )
        campaign_start = datetime.now(timezone.utc).replace(tzinfo=None)
        campaign_end = campaign_start + timedelta(days=10)
        await db.execute(
            """INSERT OR IGNORE INTO growth_campaigns(id,starts_at,ends_at,reward)
               VALUES(1,?,?,10000)""",
            (campaign_start.strftime("%Y-%m-%d %H:%M:%S"),
             campaign_end.strftime("%Y-%m-%d %H:%M:%S"))
        )
        # Grant existing users once. The marker prevents repeated grants after restarts.
        campaign_state = await (await db.execute(
            "SELECT existing_grants_done FROM growth_campaigns WHERE id=1"
        )).fetchone()
        if campaign_state and not campaign_state["existing_grants_done"]:
            await db.commit()
            await db.execute("BEGIN IMMEDIATE")
            existing_users = await (await db.execute(
                "SELECT user_id FROM users WHERE banned=0 ORDER BY user_id"
            )).fetchall()
            for existing in existing_users:
                await credit_growth_reward(
                    db, existing["user_id"],
                    f"new_user_campaign_10d:{existing['user_id']}",
                    "new_user_campaign", 10000,
                    "Акция «Стартовый BOOST» — разовое начисление действующему пользователю",
                    referred_id=existing["user_id"]
                )
            await db.execute(
                "UPDATE growth_campaigns SET existing_grants_done=1 WHERE id=1"
            )
        await db.execute("CREATE INDEX IF NOT EXISTS idx_growth_referrals ON growth_reward_events(referrer_id,reward_type,created_at)")
        await db.execute("CREATE INDEX IF NOT EXISTS idx_growth_recipient ON growth_reward_events(recipient_id,created_at)")
        await db.execute("""CREATE TABLE IF NOT EXISTS referral_partner_candidates (
            referrer_id INTEGER NOT NULL,
            referred_id INTEGER NOT NULL UNIQUE,
            activated_at INTEGER NOT NULL,
            PRIMARY KEY(referrer_id,referred_id)
        )""")
        await db.execute("""CREATE TABLE IF NOT EXISTS referral_partner_periods (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            referrer_id INTEGER NOT NULL,
            period_no INTEGER NOT NULL,
            starts_at INTEGER NOT NULL,
            expires_at INTEGER NOT NULL,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(referrer_id,period_no)
        )""")
        await db.execute("""CREATE TABLE IF NOT EXISTS referral_partner_members (
            period_id INTEGER NOT NULL,
            referred_id INTEGER NOT NULL UNIQUE,
            PRIMARY KEY(period_id,referred_id)
        )""")
        await db.execute("CREATE INDEX IF NOT EXISTS idx_partner_periods_active ON referral_partner_periods(referrer_id,expires_at)")
        await db.execute("""CREATE TABLE IF NOT EXISTS channel_campaigns (
            id INTEGER PRIMARY KEY AUTOINCREMENT, owner_id INTEGER NOT NULL,
            channel_id INTEGER NOT NULL, channel_title TEXT NOT NULL, channel_link TEXT NOT NULL,
            reward INTEGER NOT NULL, quantity INTEGER NOT NULL, completed INTEGER NOT NULL DEFAULT 0,
            remaining_budget INTEGER NOT NULL, status TEXT NOT NULL DEFAULT 'active',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )""")
        await db.execute("""CREATE TABLE IF NOT EXISTS channel_campaign_claims (
            id INTEGER PRIMARY KEY AUTOINCREMENT, campaign_id INTEGER NOT NULL,
            worker_id INTEGER NOT NULL, status TEXT NOT NULL DEFAULT 'pending',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP, verified_at TEXT,
            UNIQUE(campaign_id, worker_id)
        )""")
        await db.execute("CREATE INDEX IF NOT EXISTS idx_campaign_status ON channel_campaigns(status, id)")
        await db.execute("CREATE INDEX IF NOT EXISTS idx_campaign_claims ON channel_campaign_claims(campaign_id, status)")
        await db.execute("CREATE INDEX IF NOT EXISTS idx_tasks_status ON tasks(status, id)")
        await db.execute("CREATE INDEX IF NOT EXISTS idx_claims_status ON claims(task_id, status)")
        await db.execute("CREATE INDEX IF NOT EXISTS idx_payments_user ON payments(user_id)")
        await db.commit()


async def record_ledger(db, user_id, amount, operation, description="", reference=None):
    balance = await (await db.execute(
        "SELECT balance FROM users WHERE user_id=?", (user_id,)
    )).fetchone()
    if not balance:
        raise ValueError(f"Cannot record ledger for missing user {user_id}")
    cursor = await db.execute("""INSERT INTO boost_ledger
        (user_id, amount, balance_after, operation, description, reference)
        VALUES (?, ?, ?, ?, ?, ?)""",
        (user_id, amount, balance["balance"], operation, description, reference))
    return cursor.lastrowid


async def credit_growth_reward(db, recipient_id, event_key, reward_type, amount,
                               description, referrer_id=None, referred_id=None):
    recipient = await (await db.execute(
        "SELECT banned FROM users WHERE user_id=?", (recipient_id,)
    )).fetchone()
    if not recipient or recipient["banned"]:
        return False
    cur = await db.execute("""INSERT OR IGNORE INTO growth_reward_events
        (event_key,recipient_id,referrer_id,referred_id,reward_type,amount)
        VALUES(?,?,?,?,?,?)""",
        (event_key, recipient_id, referrer_id, referred_id, reward_type, amount))
    if cur.rowcount != 1:
        return False
    await db.execute("UPDATE users SET balance=balance+? WHERE user_id=?",
                     (amount, recipient_id))
    await record_ledger(db, recipient_id, amount, reward_type, description, event_key)
    return True


async def create_referral_partner_periods(db, referrer_id):
    """Create one 30-day partner period for each new group of five active invitees."""
    now = int(time.time())
    created = []
    count_row = await (await db.execute(
        "SELECT COUNT(*) AS n FROM referral_partner_candidates WHERE referrer_id=?",
        (referrer_id,)
    )).fetchone()
    periods_row = await (await db.execute(
        "SELECT COUNT(*) AS n FROM referral_partner_periods WHERE referrer_id=?",
        (referrer_id,)
    )).fetchone()
    period_no = periods_row["n"] + 1
    while count_row["n"] >= period_no * PARTNER_COHORT_SIZE:
        members = await (await db.execute(
            """SELECT c.referred_id FROM referral_partner_candidates c
               WHERE c.referrer_id=?
                 AND NOT EXISTS (
                     SELECT 1 FROM referral_partner_members m
                     WHERE m.referred_id=c.referred_id
                 )
               ORDER BY c.activated_at,c.referred_id LIMIT ?""",
            (referrer_id, PARTNER_COHORT_SIZE)
        )).fetchall()
        if len(members) < PARTNER_COHORT_SIZE:
            break
        expires = now + PARTNER_PERIOD_DAYS * 24 * 60 * 60
        cur = await db.execute(
            """INSERT INTO referral_partner_periods
               (referrer_id,period_no,starts_at,expires_at) VALUES(?,?,?,?)""",
            (referrer_id, period_no, now, expires)
        )
        period_id = cur.lastrowid
        await db.executemany(
            "INSERT INTO referral_partner_members(period_id,referred_id) VALUES(?,?)",
            [(period_id, row["referred_id"]) for row in members]
        )
        created.append((period_no, expires))
        period_no += 1
    return created


async def apply_referral_partner_commission(db, worker_id, earning_amount, earning_ref):
    """Credit 5% of eligible task earnings to the inviter during the cohort's 30-day window."""
    if earning_amount <= 0:
        return None
    now = int(time.time())
    row = await (await db.execute(
        """SELECT p.referrer_id FROM referral_partner_members m
           JOIN referral_partner_periods p ON p.id=m.period_id
           JOIN users inviter ON inviter.user_id=p.referrer_id
           WHERE m.referred_id=? AND p.starts_at<=? AND p.expires_at>?
             AND inviter.banned=0
           ORDER BY p.id DESC LIMIT 1""",
        (worker_id, now, now)
    )).fetchone()
    if not row:
        return None
    commission = int(earning_amount * PARTNER_COMMISSION_RATE)
    if commission <= 0:
        return None
    referrer_id = row["referrer_id"]
    event_key = f"partner_commission:{earning_ref}"
    if await credit_growth_reward(
        db, referrer_id, event_key, "referral_partner_commission", commission,
        f"Партнёрские 5% от заработка приглашённого пользователя {worker_id}",
        referrer_id=referrer_id, referred_id=worker_id
    ):
        return referrer_id, commission
    return None


async def activate_new_user_rewards(db, user_id):
    """Credit welcome and referral signup rewards only after the user accepts the rules."""
    user = await (await db.execute(
        "SELECT referrer,banned FROM users WHERE user_id=?", (user_id,)
    )).fetchone()
    if not user or user["banned"]:
        return {"welcome_reward": 0, "campaign_reward": 0, "referrer": None, "inviter_reward": 0}
    welcome_reward = 0
    campaign_reward = 0
    inviter_reward = 0
    if await credit_growth_reward(
        db, user_id, f"welcome_signup:{user_id}", "welcome_signup",
        WELCOME_SIGNUP_REWARD, "Стартовый бонус нового пользователя",
        referred_id=user_id
    ):
        welcome_reward = WELCOME_SIGNUP_REWARD
    campaign = await (await db.execute(
        """SELECT c.reward FROM growth_campaigns c
           JOIN users u ON u.user_id=?
           WHERE c.id=1
             AND datetime(u.joined_at)>=datetime(c.starts_at)
             AND datetime(u.joined_at)<datetime(c.ends_at)""",
        (user_id,)
    )).fetchone()
    if campaign and await credit_growth_reward(
        db, user_id, f"new_user_campaign_10d:{user_id}", "new_user_campaign",
        campaign["reward"], "Акция «Стартовый BOOST» — бонус новому пользователю",
        referred_id=user_id
    ):
        campaign_reward = campaign["reward"]
    referrer_id = user["referrer"]
    if referrer_id and await credit_growth_reward(
        db, referrer_id, f"referral_signup:{user_id}", "referral_signup",
        REFERRAL_SIGNUP_REWARD,
        f"Новый пользователь {user_id} зарегистрировался по реферальной ссылке",
        referrer_id=referrer_id, referred_id=user_id
    ):
        inviter_reward = REFERRAL_SIGNUP_REWARD
    return {
        "welcome_reward": welcome_reward,
        "campaign_reward": campaign_reward,
        "referrer": referrer_id,
        "inviter_reward": inviter_reward,
    }


async def mark_user_first_task(db, user_id):
    """Award launch welcome bonus and referral activation rewards once per new user."""
    user = await (await db.execute(
        "SELECT referrer,banned FROM users WHERE user_id=?", (user_id,)
    )).fetchone()
    if not user or user["banned"]:
        return []
    signup = await (await db.execute(
        "SELECT 1 FROM growth_reward_events WHERE event_key=?",
        (f"welcome_signup:{user_id}",)
    )).fetchone()
    if not signup:
        return []

    notifications = []
    if await credit_growth_reward(
        db, user_id, f"welcome_first_task:{user_id}", "welcome_first_task",
        WELCOME_FIRST_TASK_REWARD, "Бонус новичка за первое выполненное задание",
        referred_id=user_id
    ):
        notifications.append((user_id, WELCOME_FIRST_TASK_REWARD,
                              "🎯 Бонус за первое задание"))

    referrer_id = user["referrer"]
    if not referrer_id:
        return notifications
    invited = await (await db.execute(
        "SELECT 1 FROM growth_reward_events WHERE event_key=?",
        (f"referral_signup:{user_id}",)
    )).fetchone()
    if not invited:
        return notifications

    activated_now = await credit_growth_reward(
        db, referrer_id, f"referral_first_task:{user_id}", "referral_first_task",
        REFERRAL_FIRST_TASK_REWARD,
        f"Приглашённый пользователь {user_id} выполнил первое задание",
        referrer_id=referrer_id, referred_id=user_id
    )
    if activated_now:
        notifications.append((referrer_id, REFERRAL_FIRST_TASK_REWARD,
                              "✅ Твой друг выполнил первое задание"))
        candidate = await db.execute(
            """INSERT OR IGNORE INTO referral_partner_candidates
               (referrer_id,referred_id,activated_at) VALUES(?,?,?)""",
            (referrer_id, user_id, int(time.time()))
        )
        if candidate.rowcount == 1:
            for period_no, expires_at in await create_referral_partner_periods(db, referrer_id):
                notifications.append((
                    referrer_id, 0,
                    f"🤝 Партнёрский период №{period_no} активирован на 30 дней. "
                    "Теперь ты получаешь 5% от заработка пяти новых активных друзей"
                ))

    active = await (await db.execute(
        "SELECT COUNT(*) AS n FROM growth_reward_events "
        "WHERE referrer_id=? AND reward_type='referral_first_task'",
        (referrer_id,)
    )).fetchone()
    for milestone, amount in REFERRAL_MILESTONES.items():
        if active["n"] >= milestone:
            if await credit_growth_reward(
                db, referrer_id, f"referral_milestone:{referrer_id}:{milestone}",
                "referral_milestone", amount,
                f"Достижение: {milestone} активных приглашённых друзей",
                referrer_id=referrer_id
            ):
                await db.execute(
                    "INSERT OR IGNORE INTO user_achievements(user_id,achievement) VALUES(?,?)",
                    (referrer_id, f"referral_{milestone}")
                )
                notifications.append((referrer_id, amount,
                                      f"🏆 Достигнуто {milestone} активных друзей"))
    return notifications


def xp_level(total_xp):
    return max(1, int(math.sqrt(max(0, total_xp) / 100)) + 1)


async def award_xp(db, user_id, amount, reason):
    if amount <= 0:
        return None
    row = await (await db.execute("SELECT xp,level,vip_until FROM users WHERE user_id=?", (user_id,))).fetchone()
    if not row:
        return None
    vip = bool(row["vip_until"] and row["vip_until"] > datetime.now(timezone.utc).isoformat())
    effective_amount = math.ceil(int(amount) * (1 + VIP_XP_BONUS)) if vip else int(amount)
    new_xp = row["xp"] + effective_amount
    new_level = xp_level(new_xp)
    await db.execute("UPDATE users SET xp=?,level=? WHERE user_id=?", (new_xp,new_level,user_id))
    milestones = {2:"level_2",5:"level_5",10:"level_10",20:"level_20",30:"level_30"}
    for level, achievement in milestones.items():
        if row["level"] < level <= new_level:
            await db.execute("INSERT OR IGNORE INTO user_achievements(user_id,achievement) VALUES(?,?)",
                             (user_id,achievement))
    return {"xp":new_xp,"level":new_level,"reason":reason}


async def log_security_event(user_id, event, details=""):
    try:
        async with db_connect() as db:
            await db.execute(
                "INSERT INTO security_events(user_id, event, details) VALUES (?, ?, ?)",
                (user_id, event, details[:300]))
            await db.commit()
    except Exception:
        log.exception("Could not write security event")


async def auto_ban_user(user_id, reason, bot=None):
    """Permanent automated ban reserved for repeated high-confidence fraud signals."""
    async with db_connect() as db:
        await db.execute("BEGIN IMMEDIATE")
        # A Telegram-authenticated payment update may arrive before /start.
        # Ensure the account row exists so the ban is actually enforceable.
        await db.execute(
            "INSERT OR IGNORE INTO users(user_id) VALUES(?)", (user_id,))
        await db.execute(
            "UPDATE users SET banned=1, ban_reason=?, banned_at=CURRENT_TIMESTAMP WHERE user_id=?",
            (reason[:300], user_id))
        await db.execute(
            "INSERT INTO security_events(user_id,event,details) VALUES(?,?,?)",
            (user_id, "auto_ban", reason[:300]))
        await db.commit()
    if admin_ids() and bot:
        try:
            await notify_admins(
                bot,
                f"🚨 <b>Автоматический бан BOOSTORA</b>\nПользователь: <code>{user_id}</code>\n"
                f"Причина: {html.escape(reason)}\nПользователь может подать /appeal.",
                parse_mode="HTML")
        except Exception:
            log.exception("Failed to notify admin about auto-ban")


async def get_user(user_id):
    async with db_connect() as db:
        return await (await db.execute(
            "SELECT * FROM users WHERE user_id=?", (user_id,)
        )).fetchone()


async def register_user(user_id, username=None, first_name=None, referrer=None):
    async with db_connect() as db:
        await db.execute("BEGIN IMMEDIATE")
        valid_referrer = None
        if referrer and referrer != user_id:
            inviter = await (await db.execute(
                "SELECT user_id FROM users WHERE user_id=? AND banned=0", (referrer,)
            )).fetchone()
            if inviter:
                valid_referrer = referrer
        cur = await db.execute("""INSERT OR IGNORE INTO users
            (user_id, username, first_name, referrer) VALUES (?, ?, ?, ?)""",
            (user_id, username, first_name, valid_referrer))
        is_new = cur.rowcount == 1
        await db.execute("UPDATE users SET username=?, first_name=? WHERE user_id=?",
                         (username, first_name, user_id))
        campaign = await (await db.execute(
            """SELECT 1 FROM growth_campaigns c
               JOIN users u ON u.user_id=?
               WHERE c.id=1
                 AND datetime(u.joined_at)>=datetime(c.starts_at)
                 AND datetime(u.joined_at)<datetime(c.ends_at)""",
            (user_id,)
        )).fetchone()
        campaign_granted = await (await db.execute(
            "SELECT 1 FROM growth_reward_events WHERE event_key=?",
            (f"new_user_campaign_10d:{user_id}",)
        )).fetchone()
        await db.commit()
        return {
            "is_new": is_new,
            "referrer": valid_referrer if is_new else None,
            "welcome_reward": 0,
            "campaign_eligible": bool(campaign),
            "campaign_granted": bool(campaign_granted),
            "inviter_reward": 0,
        }


async def is_banned(user_id):
    user = await get_user(user_id)
    return not user or bool(user["banned"])


async def safe_edit(message, text, reply_markup=None):
    """Replace the current bot message instead of stacking a new screen."""
    try:
        await message.edit_text(text, reply_markup=reply_markup, parse_mode="HTML")
        return True
    except TelegramBadRequest as exc:
        if "message is not modified" in str(exc).lower():
            return True
        if any(reason in str(exc).lower() for reason in (
            "message can't be edited", "message to edit not found",
            "there is no text in the message to edit", "message identifier is not specified"
        )):
            return False
        raise


async def replace_or_send(message, text, reply_markup=None):
    """Edit a previous bot screen; send a new one only when editing is impossible."""
    if await safe_edit(message, text, reply_markup):
        return message
    return await message.answer(text, reply_markup=reply_markup, parse_mode="HTML")


def main_keyboard():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="👤 Профиль", callback_data="profile"),
         InlineKeyboardButton(text="💎 Пополнить", callback_data="topup")],
        [InlineKeyboardButton(text="👑 BOOSTORA VIP", callback_data="vip")],
        [InlineKeyboardButton(text="🛍 Магазин BOOST", callback_data="shop")],
        [InlineKeyboardButton(text="🎁 Ежедневный бонус", callback_data="daily"),
         InlineKeyboardButton(text="🏆 Рейтинг", callback_data="leaderboard")],
        [InlineKeyboardButton(text="📋 Задания", callback_data="tasks"),
         InlineKeyboardButton(text="🚀 Продвижение каналов", callback_data="channel_market")],
        [InlineKeyboardButton(text="➕ Создать задание", callback_data="create_help")],
        [InlineKeyboardButton(text="📊 Мои задания", callback_data="task_owner_list")],
        [InlineKeyboardButton(text="🎟 Промокоды", callback_data="promo_menu")],
        [InlineKeyboardButton(text="📖 Инструкция", callback_data="guide"),
         InlineKeyboardButton(text="ℹ️ Помощь", callback_data="help")],
        [InlineKeyboardButton(text="🔗 Рефералы", callback_data="ref")],
        [InlineKeyboardButton(text="📜 Правила", callback_data="terms_show"),
         InlineKeyboardButton(text="🔒 Конфиденциальность", callback_data="privacy_show")],
    ])


def main_reply_keyboard():
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="📋 Задания"), KeyboardButton(text="🚀 Продвижение")],
            [KeyboardButton(text="➕ Создать задание"), KeyboardButton(text="📊 Мои задания")],
            [KeyboardButton(text="👤 Профиль"), KeyboardButton(text="💎 Пополнить")],
            [KeyboardButton(text="👑 Купить VIP"), KeyboardButton(text="🛍 Магазин BOOST")],
            [KeyboardButton(text="🎁 Ежедневный бонус"), KeyboardButton(text="🏆 Рейтинг")],
            [KeyboardButton(text="🎟 Промокоды"), KeyboardButton(text="📈 Статистика")],
            [KeyboardButton(text="🏅 Достижения")],
            [KeyboardButton(text="🔗 Рефералы"), KeyboardButton(text="📖 Инструкция")],
            [KeyboardButton(text="🆘 Помощь")],
            [KeyboardButton(text="📜 Правила"), KeyboardButton(text="🔒 Конфиденциальность")],
            [KeyboardButton(text="🏠 Главное меню")],
        ],
        resize_keyboard=True,
        is_persistent=True,
        input_field_placeholder="Выбери раздел BOOSTORA…",
    )


def admin_reply_keyboard():
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="📨 Обращения"), KeyboardButton(text="🛠 Админ-панель")],
            [KeyboardButton(text="💰 Финансы"), KeyboardButton(text="💳 Платежи")],
            [KeyboardButton(text="🎁 Начислить BOOST"), KeyboardButton(text="🎟 Промокоды")],
            [KeyboardButton(text="✖️ Отменить ответ")],
            [KeyboardButton(text="🏠 Главное меню")],
        ],
        resize_keyboard=True,
        is_persistent=True,
        input_field_placeholder="Панель администратора BOOSTORA…",
    )


def back_keyboard():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="⬅️ Главное меню", callback_data="home")]
    ])


def is_admin(user_id):
    return (ADMIN_ID > 0 and user_id == ADMIN_ID) or user_id in SUPERADMIN_IDS


def admin_ids():
    """Return every configured in-bot administrator exactly once."""
    ids = set(SUPERADMIN_IDS)
    if ADMIN_ID > 0:
        ids.add(ADMIN_ID)
    return sorted(ids)


async def notify_admins(bot, text, **kwargs):
    """Deliver an administrative notification to both the owner and co-admin."""
    delivered = 0
    for admin_id in admin_ids():
        try:
            await bot.send_message(chat_id=admin_id, text=text, **kwargs)
            delivered += 1
        except Exception:
            log.exception("Could not notify BOOSTORA admin_id=%s", admin_id)
    return delivered

def parse_topup_invoice(payload):
    """Return the configured Stars package, or None for an invalid invoice payload."""
    if not isinstance(payload, str):
        return None
    parts = payload.split("_")
    if len(parts) != 3 or parts[:2] != ["boostora", "topup"]:
        return None
    try:
        stars = int(parts[2])
    except (TypeError, ValueError):
        return None
    return stars if stars in STAR_PACKAGES else None


def parse_vip_invoice(payload):
    if not isinstance(payload, str):
        return None
    parts = payload.split("_")
    if len(parts) != 3 or parts[:2] != ["boostora", "vip"]:
        return None
    try:
        days = int(parts[2])
    except (TypeError, ValueError):
        return None
    return days if days in VIP_PACKAGES else None


async def has_current_consent(user_id):
    async with db_connect() as db:
        row = await (await db.execute(
            "SELECT terms_version,privacy_version FROM user_consents WHERE user_id=?",
            (user_id,)
        )).fetchone()
    return bool(row and row["terms_version"] == TERMS_VERSION
                and row["privacy_version"] == PRIVACY_VERSION)


def consent_keyboard():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📜 Прочитать правила", callback_data="terms_show")],
        [InlineKeyboardButton(text="🔒 Прочитать политику", callback_data="privacy_show")],
        [InlineKeyboardButton(text="✅ Принимаю оба документа", callback_data="consent_accept")],
        [InlineKeyboardButton(text="❌ Не принимаю", callback_data="consent_decline")],
    ])


def consent_screen_text():
    return ("✨ <b>ДОБРО ПОЖАЛОВАТЬ В BOOSTORA</b>\n\n"
            "Перед использованием сервиса ознакомься с правилами и политикой конфиденциальности. "
            "Основные функции откроются после явного согласия.\n\n"
            f"Версии документов: {TERMS_VERSION} / {PRIVACY_VERSION}")


@dp.callback_query(F.data == "terms_show")
async def terms_show_handler(callback: CallbackQuery):
    await safe_edit(callback.message, TERMS_TEXT, InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🔒 Политика конфиденциальности", callback_data="privacy_show")],
        [InlineKeyboardButton(text="⬅️ К согласию", callback_data="consent_back")],
    ]))
    await callback.answer()


@dp.callback_query(F.data == "privacy_show")
async def privacy_show_handler(callback: CallbackQuery):
    await safe_edit(callback.message, PRIVACY_TEXT, InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📜 Правила", callback_data="terms_show")],
        [InlineKeyboardButton(text="📨 Запрос по персональным данным", callback_data="privacy_request")],
        [InlineKeyboardButton(text="✉️ Написать в помощь", callback_data="help")],
        [InlineKeyboardButton(text="⬅️ К согласию", callback_data="consent_back")],
    ]))
    await callback.answer()


@dp.callback_query(F.data == "consent_back")
async def consent_back_handler(callback: CallbackQuery):
    await safe_edit(callback.message, consent_screen_text(), consent_keyboard())
    await callback.answer()


@dp.callback_query(F.data == "consent_accept")
async def consent_accept_handler(callback: CallbackQuery, bot: Bot):
    async with db_connect() as db:
        await db.execute("BEGIN IMMEDIATE")
        await db.execute("""INSERT INTO user_consents(user_id,terms_version,privacy_version,accepted_at)
            VALUES(?,?,?,CURRENT_TIMESTAMP)
            ON CONFLICT(user_id) DO UPDATE SET terms_version=excluded.terms_version,
            privacy_version=excluded.privacy_version, accepted_at=CURRENT_TIMESTAMP""",
            (callback.from_user.id, TERMS_VERSION, PRIVACY_VERSION))
        growth = await activate_new_user_rewards(db, callback.from_user.id)
        await db.commit()
    if growth["inviter_reward"] and growth["referrer"]:
        try:
            await bot.send_message(
                growth["referrer"],
                f"🎉 Новый участник принял правила BOOSTORA! Начислено "
                f"<b>+{growth['inviter_reward']:,} BOOST</b>.",
                parse_mode="HTML"
            )
        except Exception:
            log.info("Referral signup notification could not be delivered")
    bonus_parts = []
    if growth["welcome_reward"]:
        bonus_parts.append(f"🎁 Стартовый бонус: <b>+{growth['welcome_reward']:,} BOOST</b>.")
    if growth.get("campaign_reward"):
        bonus_parts.append(f"🚀 Акция «Стартовый BOOST»: <b>+{growth['campaign_reward']:,} BOOST</b>.")
    bonus_note = ("\n\n" + "\n".join(bonus_parts)) if bonus_parts else ""
    await safe_edit(callback.message,
        "✅ <b>Правила и политика приняты.</b>" + bonus_note +
        "\n\nТеперь подпишись на канал BOOSTORA News и вступи в группу обсуждения.",
        subscription_keyboard())
    await callback.message.answer(
        "🔒 <b>После подписки на оба ресурса нажми «Проверить подписку».</b>",
        parse_mode="HTML", reply_markup=subscription_keyboard())
    await callback.answer("Согласие сохранено!")


@dp.callback_query(F.data == "consent_decline")
async def consent_decline_handler(callback: CallbackQuery):
    await safe_edit(callback.message,
        "Без согласия использовать основные функции BOOSTORA нельзя. "
        "Ты можешь вернуться и ознакомиться с документами позже.",
        InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="📜 Правила", callback_data="terms_show")],
            [InlineKeyboardButton(text="🔒 Политика", callback_data="privacy_show")],
        ]))
    await callback.answer()


@dp.callback_query(F.data == "privacy_request")
async def privacy_request_handler(callback: CallbackQuery, bot: Bot):
    if not admin_ids():
        await callback.answer("Канал обработки запросов не настроен. Обратись к владельцу бота.", show_alert=True)
        return
    try:
        await notify_admins(bot,
            "📨 <b>Запрос по персональным данным BOOSTORA</b>\n"
            f"Telegram ID: <code>{callback.from_user.id}</code>\n"
            f"Username: @{html.escape(callback.from_user.username or 'не указан')}\n"
            "Пользователь открыл форму обращения из политики конфиденциальности. "
            "Свяжись с ним в Telegram и уточни запрос.", parse_mode="HTML")
        await callback.answer("Запрос передан владельцу. Напиши ему в Telegram, уточнив требование.", show_alert=True)
    except Exception:
        log.exception("Failed to forward privacy request")
        await callback.answer("Не удалось передать запрос. Попробуй позже.", show_alert=True)


@dp.message(Command("promoteadmin"))
async def promote_secondary_admin_handler(message: Message, bot: Bot):
    # Only the configured primary owner can grant Telegram chat administrator rights.
    if not is_admin(message.from_user.id):
        await message.answer("⛔ Команда доступна только администраторам BOOSTORA.")
        return
    parts = (message.text or "").split()
    if len(parts) != 2 or not parts[1].isdigit() or int(parts[1]) != 1720305622:
        await message.answer("Формат: /promoteadmin 1720305622")
        return
    target_id = 1720305622
    await resolve_required_chats(bot)
    chats = [
        ("канал BOOSTORA News", NEWS_CHANNEL_ID),
        ("группа BOOSTORA", _required_group_numeric_id),
    ]
    results = []
    permissions = dict(
        can_manage_chat=True, can_delete_messages=True,
        can_manage_video_chats=True, can_restrict_members=True,
        can_promote_members=True, can_change_info=True,
        can_invite_users=True, can_pin_messages=True,
        can_post_messages=True, can_edit_messages=True,
        can_post_stories=True, can_edit_stories=True,
        can_delete_stories=True, can_manage_topics=True,
    )
    for label, chat_id in chats:
        if not chat_id:
            results.append(f"❌ {label}: ID чата не настроен")
            continue
        try:
            await bot.promote_chat_member(chat_id=chat_id, user_id=target_id, **permissions)
            results.append(f"✅ {label}: права администратора выданы")
        except Exception as exc:
            log.exception("Could not promote secondary admin in %s", label)
            results.append(f"⚠️ {label}: Telegram не разрешил назначение ({html.escape(str(exc)[:220])})")
    await message.answer(
        "👑 <b>Назначение второго администратора</b>\n\n"
        + "\n".join(results)
        + "\n\nЕсли Telegram сообщает, что пользователь не участник, сначала добавь его в этот чат. "
          "Если не хватает прав бота, выдай боту право «Добавлять администраторов» и повтори команду.",
        parse_mode="HTML",
    )


@dp.message(Command("setrequiredgroup"))
async def set_required_group_handler(message: Message, bot: Bot):
    if not is_admin(message.from_user.id):
        return
    if message.chat.type not in ("group", "supergroup"):
        await message.answer("Эту команду нужно отправить непосредственно в группе BOOSTORA.")
        return
    try:
        me = await bot.get_me()
        bot_member = await bot.get_chat_member(message.chat.id, me.id)
        if bot_member.status not in ("administrator", "creator"):
            await message.answer(
                "⚠️ Сначала сделай BOOSTORA администратором этой группы, затем повтори команду."
            )
            return
        async with db_connect() as db:
            await db.execute(
                """INSERT INTO app_settings(key,value,updated_at)
                   VALUES('required_group_id',?,CURRENT_TIMESTAMP)
                   ON CONFLICT(key) DO UPDATE SET value=excluded.value,
                     updated_at=CURRENT_TIMESTAMP""",
                (str(message.chat.id),)
            )
            await db.commit()
        global _required_group_numeric_id
        _required_group_numeric_id = message.chat.id
        await message.answer(
            "✅ <b>Группа BOOSTORA сохранена.</b> Теперь бот сможет проверять членство "
            "пользователей в канале и этой группе.",
            parse_mode="HTML"
        )
        log.info("Required BOOSTORA group configured by owner: %s", message.chat.id)
    except Exception:
        log.exception("Failed to configure required BOOSTORA group")
        await message.answer("Не удалось сохранить группу. Проверь права бота и повтори команду.")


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
    registration = await register_user(message.from_user.id, message.from_user.username,
                                        message.from_user.first_name, referrer)
    if registration["inviter_reward"] and registration["referrer"]:
        try:
            await message.bot.send_message(
                registration["referrer"],
                f"🎉 По твоей ссылке зарегистрировался новый участник! Начислено "
                f"<b>+{registration['inviter_reward']:,} BOOST</b>.",
                parse_mode="HTML"
            )
        except Exception:
            log.info("Referral signup notification could not be delivered")
    welcome_note = (
        f"\n\n🎁 Бонус новичка: <b>+{registration['welcome_reward']:,} BOOST</b> уже на балансе!"
        if registration["welcome_reward"] else ""
    )
    campaign_note = ""
    if registration.get("campaign_granted"):
        campaign_note = (
            "\n\n🎉 <b>Тебе начислено +10 000 BOOST по акции «СТАРТОВЫЙ BOOST»!</b>\n"
            "Используй бонус, чтобы запустить свои первые задания и продвигать проект."
        )
    elif registration.get("campaign_eligible"):
        campaign_note = (
            "\n\n🚀 <b>АКЦИЯ «СТАРТОВЫЙ BOOST»</b>\n"
            "Каждый новый участник получает <b>10 000 BOOST</b> на развитие своего Telegram-проекта. "
            "Бонус будет начислен после принятия правил. Акция действует 10 дней."
        )
    if await is_banned(message.from_user.id):
        await message.answer("⛔ Доступ к BOOSTORA ограничен.")
        return
    if not await has_current_consent(message.from_user.id):
        await message.answer(consent_screen_text() + campaign_note + welcome_note,
                             reply_markup=consent_keyboard(), parse_mode="HTML")
        return
    membership_ok, membership_reason = await user_has_required_memberships(message.bot, message.from_user.id)
    if not membership_ok:
        await send_subscription_gate(message.bot, message.from_user.id, membership_reason)
        return
    if is_admin(message.from_user.id):
        await message.answer("🛡 <b>Панель администратора BOOSTORA</b>\nИспользуй кнопки меню ниже.", reply_markup=admin_reply_keyboard(), parse_mode="HTML")
    await message.answer(
        "✨ <b>BOOSTORA</b>\nПлатформа заданий и вознаграждений.\n\n"
        "Выполняй задания, получай BOOST или создавай собственные.\n"
        "BOOST — внутренняя валюта, не реальные деньги." + campaign_note + welcome_note,
        reply_markup=(admin_reply_keyboard() if is_admin(message.from_user.id) else main_reply_keyboard()), parse_mode="HTML")


async def daily_reward_action(user_id):
    today = datetime.now(timezone.utc).date()
    today_s, yesterday_s = today.isoformat(), (today-timedelta(days=1)).isoformat()
    async with db_connect() as db:
        await db.execute("BEGIN IMMEDIATE")
        user = await (await db.execute("SELECT daily_streak,last_daily_date,vip_until FROM users WHERE user_id=?",(user_id,))).fetchone()
        if not user:
            await db.rollback()
            return "missing",0,0
        if await (await db.execute("SELECT 1 FROM daily_rewards WHERE user_id=? AND reward_date=?",(user_id,today_s))).fetchone():
            await db.rollback()
            return "claimed",0,user["daily_streak"]
        streak = user["daily_streak"]+1 if user["last_daily_date"]==yesterday_s else 1
        vip = bool(user["vip_until"] and user["vip_until"]>datetime.now(timezone.utc).isoformat())
        reward = int((500+min(streak-1,10)*100)*(1+VIP_DAILY_BONUS if vip else 1))
        await db.execute("UPDATE users SET balance=balance+?,daily_streak=?,last_daily_date=? WHERE user_id=?",(reward,streak,today_s,user_id))
        await record_ledger(db,user_id,reward,"daily_reward",f"Ежедневный бонус · серия {streak} дн.",f"daily:{user_id}:{today_s}")
        await db.execute("INSERT INTO daily_rewards(user_id,reward_date,amount,streak) VALUES(?,?,?,?)",(user_id,today_s,reward,streak))
        await award_xp(db,user_id,10+min(streak,10),"daily_reward")
        if streak >= 7:
            await db.execute("INSERT OR IGNORE INTO user_achievements(user_id,achievement) VALUES(?, 'streak_7')",(user_id,))
        await db.commit()
        return "ok",reward,streak


@dp.callback_query(F.data == "membership_check")
async def membership_check_handler(callback: CallbackQuery):
    ok, reason = await user_has_required_memberships(callback.bot, callback.from_user.id)
    if not ok:
        await callback.answer("Подписка пока не найдена. Подпишись на канал и вступи в группу.", show_alert=True)
        await send_subscription_gate(callback.bot, callback.from_user.id, reason)
        return
    _membership_prompt_at.pop(callback.from_user.id, None)
    await callback.answer("Подписка подтверждена!")
    await callback.message.answer(
        "🎉 <b>Подписка подтверждена! Теперь тебе доступен BOOSTORA.</b>",
        parse_mode="HTML",
        reply_markup=(admin_reply_keyboard() if is_admin(callback.from_user.id) else main_reply_keyboard()))


@dp.callback_query(F.data == "daily")
async def daily_reward_handler(callback: CallbackQuery):
    status,reward,streak = await daily_reward_action(callback.from_user.id)
    if status=="ok":
        await callback.answer(f"+{reward:,} BOOST · серия {streak} дн.",show_alert=True)
        await safe_edit(callback.message,f"🎁 <b>ЕЖЕДНЕВНАЯ НАГРАДА</b>\n\n+<b>{reward:,} BOOST</b>\n🔥 Серия: <b>{streak} дн.</b>",main_keyboard())
    elif status=="claimed":
        await callback.answer(f"Сегодня бонус уже получен. Серия: {streak} дн.",show_alert=True)
    else:
        await callback.answer("Сначала запусти /start.",show_alert=True)


async def leaderboard_text():
    async with db_connect() as db:
        rows=await (await db.execute("SELECT user_id,username,first_name,xp,level FROM users WHERE banned=0 ORDER BY xp DESC,level DESC,joined_at ASC LIMIT 10")).fetchall()
    if not rows:
        return "🏆 <b>ТОП BOOSTORA</b>\nПока нет участников."
    lines=["🏆 <b>ТОП-10 BOOSTORA ПО ОПЫТУ</b>",""]
    medals=("🥇","🥈","🥉")
    for i,row in enumerate(rows,1):
        name="@"+html.escape(row["username"]) if row["username"] else html.escape(row["first_name"] or f"Игрок {row['user_id']}")
        lines.append(f"{medals[i-1] if i<=3 else str(i)+'.'} {name} · ур. {row['level']} · {row['xp']:,} XP")
    return "\n".join(lines)


@dp.callback_query(F.data == "leaderboard")
async def leaderboard_handler(callback: CallbackQuery):
    await safe_edit(callback.message,await leaderboard_text(),main_keyboard())
    await callback.answer()


@dp.message(Command("top"))
async def top_command(message: Message):
    await message.answer(await leaderboard_text(),parse_mode="HTML",reply_markup=main_reply_keyboard())


async def achievements_text(user_id):
    labels = {
        "level_2":"🌱 Первый уровень", "level_5":"🔥 Опытный участник",
        "level_10":"💎 Ветеран BOOSTORA", "level_20":"👑 Легенда BOOSTORA",
        "level_30":"🏆 Мастер BOOSTORA", "streak_7":"📅 Неделя активности",
        "vip_member":"👑 Участник BOOSTORA VIP", "vip_90_days":"💎 VIP на 90 дней",
        "referral_5":"🤝 5 активных друзей", "referral_10":"🚀 10 активных друзей",
    }
    async with db_connect() as db:
        rows=await (await db.execute("SELECT achievement,awarded_at FROM user_achievements WHERE user_id=? ORDER BY awarded_at",(user_id,))).fetchall()
    if not rows:
        return "🏅 <b>ДОСТИЖЕНИЯ</b>\nПока нет наград. Выполняй задания и повышай уровень!"
    lines=["🏅 <b>ТВОИ ДОСТИЖЕНИЯ</b>",""]
    for row in rows:
        lines.append(f"{labels.get(row['achievement'],'🎖 '+row['achievement'])} · {html.escape(row['awarded_at'])}")
    return "\n".join(lines)


@dp.message(Command("achievements"))
async def achievements_command(message: Message):
    await message.answer(await achievements_text(message.from_user.id),parse_mode="HTML",reply_markup=main_reply_keyboard())


@dp.message(Command("stats"))
async def stats_command(message: Message):
    uid=message.from_user.id
    async with db_connect() as db:
        user=await (await db.execute("SELECT balance,xp,level,daily_streak,vip_until FROM users WHERE user_id=?",(uid,))).fetchone()
        completed=await (await db.execute("SELECT COUNT(*) AS n FROM claims WHERE worker_id=? AND status='approved'",(uid,))).fetchone()
        created=await (await db.execute("SELECT COUNT(*) AS n,COALESCE(SUM(completed),0) AS done FROM tasks WHERE owner_id=?",(uid,))).fetchone()
        spent=await (await db.execute("SELECT COALESCE(SUM(-amount),0) AS n FROM boost_ledger WHERE user_id=? AND amount<0",(uid,))).fetchone()
    if not user:
        await message.answer("Сначала нажми /start.")
        return
    vip=bool(user["vip_until"] and user["vip_until"]>datetime.now(timezone.utc).isoformat())
    await message.answer("📈 <b>ТВОЯ СТАТИСТИКА</b>\n\n"
        f"💎 Баланс: <b>{user['balance']:,} BOOST</b>\n⭐ Опыт: <b>{user['xp']:,} XP</b> · уровень <b>{user['level']}</b>\n"
        f"🔥 Серия входов: <b>{user['daily_streak']} дн.</b>\n👑 VIP: <b>{'активен до ' + user['vip_until'][:10] if vip else 'нет'}</b>\n"
        f"✅ Выполнено: <b>{completed['n']}</b>\n🧩 Создано: <b>{created['n']}</b> · завершено в них: <b>{created['done']}</b>\n"
        f"💸 Расходы BOOST: <b>{spent['n']:,}</b>",parse_mode="HTML",reply_markup=main_reply_keyboard())



async def redeem_promo_code(user_id, raw_code):
    code = (raw_code or "").strip().upper()
    if not re.fullmatch(r"[A-Z0-9_-]{3,32}", code):
        return "invalid", 0
    async with db_connect() as db:
        await db.execute("BEGIN IMMEDIATE")
        user = await (await db.execute(
            "SELECT 1 FROM users WHERE user_id=?", (user_id,)
        )).fetchone()
        if not user:
            await db.rollback()
            return "missing", 0
        promo = await (await db.execute(
            "SELECT amount,max_uses,used_count,active FROM promo_codes WHERE code=?",
            (code,)
        )).fetchone()
        if not promo or not promo["active"]:
            await db.rollback()
            return "invalid", 0
        already = await (await db.execute(
            "SELECT 1 FROM promo_uses WHERE code=? AND user_id=?", (code,user_id)
        )).fetchone()
        if already:
            await db.rollback()
            return "already", 0
        if promo["used_count"] >= promo["max_uses"]:
            await db.rollback()
            return "exhausted", 0
        cur = await db.execute(
            "UPDATE promo_codes SET used_count=used_count+1 "
            "WHERE code=? AND active=1 AND used_count<max_uses", (code,)
        )
        if cur.rowcount != 1:
            await db.rollback()
            return "exhausted", 0
        await db.execute(
            "INSERT INTO promo_uses(code,user_id) VALUES(?,?)", (code,user_id)
        )
        await db.execute(
            "UPDATE users SET balance=balance+? WHERE user_id=?",
            (promo["amount"],user_id)
        )
        await record_ledger(
            db,user_id,promo["amount"],"promo_code",
            f"Активация промокода {code}",code
        )
        await db.commit()
    return "success", promo["amount"]


async def show_promo_result(message, status, amount=0):
    if status == "success":
        await message.answer(
            f"🎉 <b>Промокод активирован!</b>\nНа баланс начислено <b>+{amount:,} BOOST</b>.",
            parse_mode="HTML", reply_markup=(admin_reply_keyboard() if is_admin(message.from_user.id) else main_reply_keyboard())
        )
    elif status == "already":
        await message.answer("ℹ️ Ты уже активировал этот промокод.")
    elif status == "exhausted":
        await message.answer("⏳ Этот промокод уже забрал другой участник. Следи за новыми кодами в BOOSTORA News.")
    elif status == "missing":
        await message.answer("Сначала запусти бота командой /start.")
    else:
        await message.answer("❌ Промокод не найден или введён неверно. Проверь код и попробуй ещё раз.")


@dp.callback_query(F.data == "promo_menu")
async def promo_menu_handler(callback: CallbackQuery):
    promo_waiters.add(callback.from_user.id)
    await safe_edit(
        callback.message,
        "🎟 <b>ПРОМОКОДЫ BOOSTORA</b>\n\n"
        "Введи код из канала <a href=\"https://t.me/BOOSTORANEWS\">BOOSTORA News</a>.\n"
        "🎁 Некоторые коды дают бонус только первому активировавшему — не откладывай!",
        main_keyboard()
    )
    await callback.answer("Жду промокод сообщением")


@dp.message(Command("promo"))
async def promo_command(message: Message):
    p = (message.text or "").split(maxsplit=1)
    if len(p) != 2:
        promo_waiters.add(message.from_user.id)
        await message.answer("🎟 Отправь промокод следующим сообщением или используй формат /promo КОД.")
        return
    status, amount = await redeem_promo_code(message.from_user.id, p[1])
    await show_promo_result(message, status, amount)
    if status in ("success", "already", "exhausted"):
        promo_waiters.discard(message.from_user.id)


@dp.message(Command("makepromo"))
async def makepromo_command(message: Message):
    if not is_admin(message.from_user.id):
        return
    p=(message.text or "").split()
    if len(p)!=4 or not p[2].isdigit() or not p[3].isdigit() or not re.fullmatch(r"[A-Z0-9_-]{3,32}",p[1].upper()):
        await message.answer("Формат: /makepromo КОД BOOST ЛИМИТ")
        return
    code,amount,uses=p[1].upper(),int(p[2]),int(p[3])
    if not 1<=amount<=10_000_000 or not 1<=uses<=100_000:
        await message.answer("BOOST: 1–10 000 000; активации: 1–100 000.")
        return
    async with db_connect() as db:
        try:
            await db.execute("INSERT INTO promo_codes(code,amount,max_uses) VALUES(?,?,?)",(code,amount,uses))
            await db.commit()
        except aiosqlite.IntegrityError:
            await message.answer("Такой промокод уже существует.")
            return
    await message.answer(f"✅ Создан <code>{code}</code>: {amount:,} BOOST · {uses} активаций.",parse_mode="HTML")


@dp.message(Command("vip"))
async def vip_command(message: Message):
    if not is_admin(message.from_user.id):
        return
    p=(message.text or "").split()
    if len(p)!=3 or not p[1].isdigit() or not p[2].isdigit() or not 1<=int(p[2])<=3650:
        await message.answer("Формат: /vip USER_ID ДНЕЙ (1–3650)")
        return
    target,days=int(p[1]),int(p[2])
    async with db_connect() as db:
        await db.execute("BEGIN IMMEDIATE")
        user=await (await db.execute("SELECT vip_until FROM users WHERE user_id=?",(target,))).fetchone()
        if not user:
            await db.rollback()
            await message.answer("Пользователь не найден.")
            return
        now=datetime.now(timezone.utc)
        base=datetime.fromisoformat(user["vip_until"]) if user["vip_until"] and user["vip_until"]>now.isoformat() else now
        until=(base+timedelta(days=days)).isoformat()
        await db.execute("UPDATE users SET vip_until=? WHERE user_id=?",(until,target))
        await db.execute("INSERT INTO security_events(user_id,event,details) VALUES(?,?,?)",(target,"vip_granted",f"days={days}; admin={message.from_user.id}"))
        await db.commit()
    await message.answer(f"👑 VIP выдан до {html.escape(until)} для <code>{target}</code>.",parse_mode="HTML")
    try:
        await message.bot.send_message(target,f"👑 Тебе выдан VIP на {days} дней. Ежедневный бонус увеличен на 50%.")
    except Exception:
        pass


@dp.callback_query(F.data == "home")
async def home_handler(callback: CallbackQuery):
    await safe_edit(callback.message, "✨ <b>BOOSTORA</b>\nВыбери раздел:", main_keyboard())
    await callback.answer()


@dp.callback_query(F.data == "profile")
async def profile_handler(callback: CallbackQuery):
    user = await get_user(callback.from_user.id)
    if not user:
        await callback.answer("Сначала нажми /start", show_alert=True)
        return
    vip_active=bool(user["vip_until"] and user["vip_until"]>datetime.now(timezone.utc).isoformat())
    async with db_connect() as db:
        achievements=await (await db.execute("SELECT COUNT(*) AS n FROM user_achievements WHERE user_id=?",(user["user_id"],))).fetchone()
        badge=await (await db.execute("SELECT badge_id FROM user_badges WHERE user_id=? AND equipped=1 LIMIT 1",(user["user_id"],))).fetchone()
    badge_label = (SHOP_BADGES.get(badge["badge_id"], {}).get("emoji", "") + " " + SHOP_BADGES.get(badge["badge_id"], {}).get("name", "")) if badge else "не выбран"
    await safe_edit(callback.message,
        "👤 <b>ТВОЙ ПРОФИЛЬ</b>\n\n"
        f"🆔 ID: <code>{user['user_id']}</code>\n💎 Баланс: <b>{user['balance']:,} BOOST</b>\n"
        f"⭐ Уровень: <b>{user['level']}</b> · {user['xp']:,} XP\n🔥 Серия: <b>{user['daily_streak']} дн.</b>\n"
        f"👑 VIP: <b>{'активен до ' + user['vip_until'][:10] if vip_active else 'нет'}</b>\n"
        f"🎖 Значок: <b>{html.escape(badge_label)}</b>\n🏅 Достижений: <b>{achievements['n']}</b>\n"
        f"⚠️ Предупреждения: {user['warnings']}\n📅 В системе: {html.escape(str(user['joined_at']))}",
        main_keyboard())
    await callback.answer()




@dp.callback_query(F.data == "shop")
async def shop_handler(callback: CallbackQuery, answer: bool = True):
    async with db_connect() as db:
        owned_rows = await (await db.execute(
            "SELECT badge_id,equipped FROM user_badges WHERE user_id=?", (callback.from_user.id,)
        )).fetchall()
    owned = {row["badge_id"]: bool(row["equipped"]) for row in owned_rows}
    lines = ["🛍 <b>МАГАЗИН BOOSTORA</b>", "", "Покупай оформление профиля за внутренние BOOST. Покупки навсегда остаются в твоём аккаунте.", ""]
    buttons = []
    for badge_id, item in SHOP_BADGES.items():
        if badge_id not in owned:
            status = f"Цена: {item['price']:,} BOOST"
            action = f"shop_buy_{badge_id}"
            button = f"Купить {item['emoji']} · {item['price']:,}"
        elif owned[badge_id]:
            status = "Установлен в профиле"
            action = f"shop_equip_{badge_id}"
            button = f"✅ {item['emoji']} Установлен"
        else:
            status = "Уже куплен"
            action = f"shop_equip_{badge_id}"
            button = f"Надеть {item['emoji']}"
        lines.append(f"{item['emoji']} <b>{item['name']}</b> — {html.escape(item['description'])}\n{status}")
        buttons.append([InlineKeyboardButton(text=button, callback_data=action)])
    buttons.append([InlineKeyboardButton(text="⬅️ Главное меню", callback_data="home")])
    await safe_edit(callback.message, "\n\n".join(lines), InlineKeyboardMarkup(inline_keyboard=buttons))
    if answer:
        await callback.answer()


@dp.callback_query(F.data.startswith("shop_buy_"))
async def shop_buy_handler(callback: CallbackQuery):
    badge_id = callback.data.removeprefix("shop_buy_")
    item = SHOP_BADGES.get(badge_id)
    if not item:
        await callback.answer("Такого товара нет.", show_alert=True)
        return
    async with db_connect() as db:
        await db.execute("BEGIN IMMEDIATE")
        user = await (await db.execute("SELECT balance FROM users WHERE user_id=?", (callback.from_user.id,))).fetchone()
        already = await (await db.execute("SELECT 1 FROM user_badges WHERE user_id=? AND badge_id=?", (callback.from_user.id, badge_id))).fetchone()
        if not user:
            await db.rollback()
            await callback.answer("Сначала запусти BOOSTORA через /start.", show_alert=True)
            return
        if already:
            await db.rollback()
            await callback.answer("Этот значок уже куплен. Его можно надеть в магазине.", show_alert=True)
            return
        if user["balance"] < item["price"]:
            await db.rollback()
            await callback.answer(f"Не хватает {item['price']-user['balance']:,} BOOST.", show_alert=True)
            return
        await db.execute("UPDATE users SET balance=balance-? WHERE user_id=?", (item["price"], callback.from_user.id))
        await db.execute("INSERT INTO user_badges(user_id,badge_id,equipped) VALUES(?,?,0)", (callback.from_user.id, badge_id))
        await record_ledger(db, callback.from_user.id, -item["price"], "shop_badge_purchase", f"Покупка: {item['name']}", f"shop_badge:{badge_id}")
        await db.commit()
    await shop_handler(callback, answer=False)
    await callback.answer(f"Куплено: {item['name']}!")


@dp.callback_query(F.data.startswith("shop_equip_"))
async def shop_equip_handler(callback: CallbackQuery):
    badge_id = callback.data.removeprefix("shop_equip_")
    if badge_id not in SHOP_BADGES:
        await callback.answer("Такого значка нет.", show_alert=True)
        return
    async with db_connect() as db:
        owned = await (await db.execute("SELECT 1 FROM user_badges WHERE user_id=? AND badge_id=?", (callback.from_user.id, badge_id))).fetchone()
        if not owned:
            await callback.answer("Сначала купи этот значок.", show_alert=True)
            return
        await db.execute("UPDATE user_badges SET equipped=0 WHERE user_id=?", (callback.from_user.id,))
        await db.execute("UPDATE user_badges SET equipped=1 WHERE user_id=? AND badge_id=?", (callback.from_user.id, badge_id))
        await db.commit()
    await shop_handler(callback, answer=False)
    await callback.answer("Значок установлен в профиле.")


CHANNEL_SUB_REWARD = 1200
CHANNEL_PACKAGES = (50, 100, 250, 500, 1000)
channel_create_waiters = set()
channel_pending = {}


def channel_menu_keyboard():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="➕ Создать продвижение", callback_data="channel_create")],
        [InlineKeyboardButton(text="📊 Мои кампании", callback_data="channel_mine")],
        [InlineKeyboardButton(text="🔎 Найти кампанию", callback_data="channel_market")],
        [InlineKeyboardButton(text="⬅️ Главное меню", callback_data="home")],
    ])


@dp.callback_query(F.data == "channel_create")
async def channel_create_handler(callback: CallbackQuery):
    channel_create_waiters.add(callback.from_user.id)
    await safe_edit(callback.message,
        "🚀 <b>НОВОЕ ПРОДВИЖЕНИЕ</b>\n\n"
        "Отправь публичную ссылку канала: https://t.me/channel\n"
        "Затем добавь BOOSTORA администратором. Бот проверит права автоматически.\n"
        "Бот не публикует сообщения и не меняет настройки канала.",
        InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="✖️ Отмена", callback_data="channel_home")
        ]]))
    await callback.answer()


@dp.callback_query(F.data == "channel_home")
async def channel_home_handler(callback: CallbackQuery):
    channel_create_waiters.discard(callback.from_user.id)
    await safe_edit(callback.message, "🚀 <b>ПРОДВИЖЕНИЕ КАНАЛОВ</b>\nВыбери действие:", channel_menu_keyboard())
    await callback.answer()


@dp.callback_query(F.data.startswith("channel_pack_"))
async def channel_pack_handler(callback: CallbackQuery, bot: Bot):
    try:
        quantity = int(callback.data.rsplit("_", 1)[1])
    except ValueError:
        await callback.answer("Некорректный пакет.", show_alert=True)
        return
    pending = channel_pending.get(callback.from_user.id)
    if not pending or quantity not in CHANNEL_PACKAGES:
        await callback.answer("Сессия истекла. Подключи канал заново.", show_alert=True)
        return
    try:
        me = await bot.get_me()
        member = await bot.get_chat_member(pending[0], me.id)
        if member.status != "administrator":
            await callback.answer("Права администратора отозваны. Подключи бота снова.", show_alert=True)
            return
    except Exception:
        await callback.answer("Не удалось повторно проверить права бота.", show_alert=True)
        return
    budget = CHANNEL_SUB_REWARD * quantity
    fee = math.ceil(budget * COMMISSION)
    total = budget + fee
    user = await get_user(callback.from_user.id)
    balance = user["balance"] if user else 0
    await safe_edit(callback.message,
        "🧾 <b>ПОДТВЕРЖДЕНИЕ ПРОДВИЖЕНИЯ</b>\n\n"
        f"Канал: <b>{html.escape(pending[1])}</b>\nЦель: <b>{quantity:,} подписчиков</b>\n"
        f"Награда за одного: {CHANNEL_SUB_REWARD:,} BOOST\nБюджет: {budget:,} BOOST\n"
        f"Комиссия 10%: {fee:,} BOOST\n<b>Итого: {total:,} BOOST</b>\n"
        f"Твой баланс: {balance:,} BOOST\n\n"
        "Подписки проверяются через Telegram. Средства резервируются только после подтверждения.",
        InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="✅ Запустить кампанию", callback_data=f"channel_confirm_{quantity}")],
            [InlineKeyboardButton(text="⬅️ Отмена", callback_data="channel_home")]
        ]))
    await callback.answer()


@dp.callback_query(F.data.startswith("channel_confirm_"))
async def channel_confirm_handler(callback: CallbackQuery, bot: Bot):
    try:
        quantity = int(callback.data.rsplit("_", 1)[1])
    except ValueError:
        await callback.answer("Некорректный пакет.", show_alert=True)
        return
    pending = channel_pending.get(callback.from_user.id)
    if not pending or quantity not in CHANNEL_PACKAGES:
        await callback.answer("Сессия истекла. Подключи канал заново.", show_alert=True)
        return
    channel_id, title, link = pending
    try:
        me = await bot.get_me()
        member = await bot.get_chat_member(channel_id, me.id)
        if member.status != "administrator":
            await callback.answer("Бот больше не администратор канала.", show_alert=True)
            return
    except Exception:
        await callback.answer("Не удалось проверить права бота.", show_alert=True)
        return
    budget = CHANNEL_SUB_REWARD * quantity
    fee = math.ceil(budget * COMMISSION)
    total = budget + fee
    async with db_connect() as db:
        await db.execute("BEGIN IMMEDIATE")
        user = await (await db.execute("SELECT balance FROM users WHERE user_id=?", (callback.from_user.id,))).fetchone()
        if not user or user["balance"] < total:
            await db.rollback()
            await callback.answer("Недостаточно BOOST. Пополни баланс.", show_alert=True)
            return
        await db.execute("UPDATE users SET balance=balance-? WHERE user_id=?", (budget, callback.from_user.id))
        ledger_budget = await record_ledger(db, callback.from_user.id, -budget, "channel_campaign_budget", "Резерв продвижения канала")
        await db.execute("UPDATE users SET balance=balance-? WHERE user_id=?", (fee, callback.from_user.id))
        ledger_fee = await record_ledger(db, callback.from_user.id, -fee, "platform_fee", "Комиссия продвижения канала 10%")
        cur = await db.execute("""INSERT INTO channel_campaigns
            (owner_id,channel_id,channel_title,channel_link,reward,quantity,remaining_budget)
            VALUES(?,?,?,?,?,?,?)""", (callback.from_user.id, channel_id, title, link, CHANNEL_SUB_REWARD, quantity, budget))
        campaign_id = cur.lastrowid
        await db.execute("UPDATE boost_ledger SET reference=? WHERE id IN (?,?)",
                         (f"channel_campaign:{campaign_id}", ledger_budget, ledger_fee))
        await db.commit()
    channel_pending.pop(callback.from_user.id, None)
    await safe_edit(callback.message,
        f"🎉 <b>КАМПАНИЯ #{campaign_id} ЗАПУЩЕНА</b>\n\n"
        f"Канал: {html.escape(title)}\nЦель: {quantity} подписчиков\n"
        f"Резерв: {budget:,} BOOST · комиссия: {fee:,} BOOST\n"
        f"Остаток баланса: {user['balance']-total:,} BOOST\n\n"
        "Кампания опубликована в каталоге.",
        channel_menu_keyboard())
    await callback.answer("Кампания создана!")


@dp.callback_query(F.data == "channel_market")
async def channel_market_handler(callback: CallbackQuery):
    async with db_connect() as db:
        rows = await (await db.execute("""
            SELECT * FROM channel_campaigns
            WHERE status='active' AND completed<quantity ORDER BY id DESC LIMIT 10
        """)).fetchall()
    if not rows:
        await safe_edit(callback.message, "🔎 <b>КАТАЛОГ КАМПАНИЙ</b>\nПока нет доступных кампаний.", channel_menu_keyboard())
        await callback.answer()
        return
    await safe_edit(callback.message, "🔎 <b>КАТАЛОГ ПРОДВИЖЕНИЯ</b>\nПодпишись на канал и проверь подписку кнопкой:", channel_menu_keyboard())
    for row in rows:
        await callback.message.answer(
            f"📢 <b>{html.escape(row['channel_title'])}</b> · кампания #{row['id']}\n"
            f"Награда: <b>{row['reward']:,} BOOST</b>\nПрогресс: {row['completed']}/{row['quantity']}",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
                InlineKeyboardButton(text="📢 Открыть канал", url=row["channel_link"]),
                InlineKeyboardButton(text="✅ Проверить подписку", callback_data=f"channel_verify_{row['id']}")
            ]]), parse_mode="HTML")
    await callback.answer()


@dp.callback_query(F.data.startswith("channel_verify_"))
async def channel_verify_handler(callback: CallbackQuery, bot: Bot):
    try:
        campaign_id = int(callback.data.rsplit("_", 1)[1])
    except ValueError:
        await callback.answer("Некорректная кампания.", show_alert=True)
        return
    uid = callback.from_user.id
    referral_notifications = []
    async with db_connect() as db:
        await db.execute("BEGIN IMMEDIATE")
        campaign = await (await db.execute(
            "SELECT * FROM channel_campaigns WHERE id=? AND status='active'", (campaign_id,))).fetchone()
        if not campaign or campaign["owner_id"] == uid:
            await db.rollback()
            await callback.answer("Кампания недоступна.", show_alert=True)
            return
        existing = await (await db.execute(
            "SELECT status FROM channel_campaign_claims WHERE campaign_id=? AND worker_id=?", (campaign_id, uid)
        )).fetchone()
        if existing and existing["status"] == "verified":
            await db.rollback()
            await callback.answer("Подписка уже засчитана.", show_alert=True)
            return
        try:
            member = await bot.get_chat_member(campaign["channel_id"], uid)
        except Exception:
            await db.rollback()
            await callback.answer("Telegram не смог проверить подписку. Попробуй позже.", show_alert=True)
            return
        if member.status not in ("member", "administrator", "creator"):
            await db.rollback()
            await callback.answer("Подписка не найдена. Подпишись и повтори проверку.", show_alert=True)
            return
        if campaign["completed"] >= campaign["quantity"] or campaign["remaining_budget"] < campaign["reward"]:
            await db.rollback()
            await callback.answer("Кампания уже завершена.", show_alert=True)
            return
        await db.execute("UPDATE users SET balance=balance+? WHERE user_id=?", (campaign["reward"], uid))
        earning_ref = f"channel_campaign:{campaign_id}:user:{uid}"
        await record_ledger(db, uid, campaign["reward"], "channel_subscription_reward",
                            f"Награда за подписку на {campaign['channel_title']}", earning_ref)
        partner_commission = await apply_referral_partner_commission(
            db, uid, campaign["reward"], earning_ref
        )
        if partner_commission:
            referral_notifications.append((
                partner_commission[0], partner_commission[1],
                f"💸 Партнёрская комиссия 5% за активность друга {uid}"
            ))
        await award_xp(db, uid, 20, "channel_subscription")
        await db.execute("""INSERT INTO channel_campaign_claims(campaign_id,worker_id,status,verified_at)
            VALUES(?,?,'verified',CURRENT_TIMESTAMP)
            ON CONFLICT(campaign_id,worker_id) DO UPDATE SET status='verified',verified_at=CURRENT_TIMESTAMP""",
            (campaign_id, uid))
        completed = campaign["completed"] + 1
        remaining = campaign["remaining_budget"] - campaign["reward"]
        status = "completed" if completed >= campaign["quantity"] else "active"
        await db.execute("UPDATE channel_campaigns SET completed=?,remaining_budget=?,status=? WHERE id=?",
                         (completed, remaining, status, campaign_id))
        referral_notifications.extend(await mark_user_first_task(db, uid))
        await db.commit()
    for recipient_id, amount, reason in referral_notifications:
        try:
            notification_text = (
                f"{reason}! Начислено <b>+{amount:,} BOOST</b>."
                if amount else f"{reason}."
            )
            await bot.send_message(recipient_id, notification_text, parse_mode="HTML")
        except Exception:
            log.info("Growth reward notification could not be delivered")
    await callback.answer(f"Подписка подтверждена! +{campaign['reward']:,} BOOST", show_alert=True)


@dp.callback_query(F.data == "channel_mine")
async def channel_mine_handler(callback: CallbackQuery):
    async with db_connect() as db:
        rows = await (await db.execute("""
            SELECT id,channel_title,quantity,completed,remaining_budget,status
            FROM channel_campaigns WHERE owner_id=? ORDER BY id DESC LIMIT 10
        """, (callback.from_user.id,))).fetchall()
    if not rows:
        await safe_edit(callback.message, "📊 <b>МОИ КАМПАНИИ</b>\nУ тебя пока нет кампаний.", channel_menu_keyboard())
    else:
        lines = ["📊 <b>МОИ КАМПАНИИ</b>"]
        for row in rows:
            lines.append(f"\n<b>#{row['id']} · {html.escape(row['channel_title'])}</b>\n"
                         f"Прогресс: {row['completed']}/{row['quantity']} · остаток резерва: "
                         f"{row['remaining_budget']:,} BOOST · статус: {html.escape(row['status'])}")
        await safe_edit(callback.message, "\n".join(lines), channel_menu_keyboard())
    await callback.answer()


def vip_menu_keyboard():
    rows = [[InlineKeyboardButton(text=f"{days} дней · {stars:,} ⭐",
                                  callback_data=f"vip_buy_{days}")]
            for days, stars in VIP_PACKAGES.items()]
    rows.extend([
        [InlineKeyboardButton(text="📋 Мой VIP и покупки", callback_data="vip_status")],
        [InlineKeyboardButton(text="🏆 Рейтинг VIP", callback_data="vip_leaderboard")],
        [InlineKeyboardButton(text="⬅️ Главное меню", callback_data="home")],
    ])
    return InlineKeyboardMarkup(inline_keyboard=rows)


@dp.callback_query(F.data == "vip")
async def vip_menu_handler(callback: CallbackQuery):
    async with db_connect() as db:
        user = await (await db.execute("SELECT vip_until FROM users WHERE user_id=?",
                                       (callback.from_user.id,))).fetchone()
    now = datetime.now(timezone.utc)
    active = bool(user and user["vip_until"] and user["vip_until"] > now.isoformat())
    status = f"Активен до: <b>{html.escape(user['vip_until'][:10])}</b>" if active else "Статус: <b>не активен</b>"
    await safe_edit(callback.message,
        "👑 <b>BOOSTORA VIP</b>\n\n" + status + "\n\n"
        "Преимущества VIP:\n🎁 +50% к ежедневному бонусу\n⭐ +25% XP за действия\n"
        "💬 Приоритетная поддержка\n🏅 VIP-достижения\n👑 VIP-значок\n"
        "🏆 Отдельный рейтинг VIP\n\n"
        "Выбери срок подписки. Оплата — Telegram Stars, активация автоматическая после подтверждения.",
        vip_menu_keyboard())
    await callback.answer()


@dp.callback_query(F.data == "vip_status")
async def vip_status_handler(callback: CallbackQuery):
    async with db_connect() as db:
        user = await (await db.execute("SELECT vip_until FROM users WHERE user_id=?",
                                       (callback.from_user.id,))).fetchone()
        rows = await (await db.execute(
            "SELECT days,stars,created_at,refunded FROM vip_payments WHERE user_id=? ORDER BY id DESC LIMIT 10",
            (callback.from_user.id,))).fetchall()
    now = datetime.now(timezone.utc)
    active = bool(user and user["vip_until"] and user["vip_until"] > now.isoformat())
    lines = ["👑 <b>ТВОЯ ПОДПИСКА VIP</b>", "",
             f"Статус: <b>{'активна' if active else 'не активна'}</b>"]
    if active:
        lines.append(f"Действует до: <b>{html.escape(user['vip_until'][:10])}</b>")
    lines.append("\n<b>История покупок:</b>")
    for row in rows:
        state = " · возврат" if row["refunded"] else ""
        lines.append(f"• {row['days']} дн. · {row['stars']} ⭐ · {html.escape(row['created_at'])}{state}")
    if not rows:
        lines.append("Покупок пока нет.")
    await safe_edit(callback.message, "\n".join(lines), vip_menu_keyboard())
    await callback.answer()


@dp.callback_query(F.data == "vip_leaderboard")
async def vip_leaderboard_handler(callback: CallbackQuery):
    now = datetime.now(timezone.utc).isoformat()
    async with db_connect() as db:
        rows = await (await db.execute("""
            SELECT username,first_name,xp,level FROM users
            WHERE banned=0 AND vip_until>? ORDER BY xp DESC,level DESC,joined_at ASC LIMIT 10
        """, (now,))).fetchall()
    lines = ["👑 <b>ТОП-10 BOOSTORA VIP</b>", ""]
    if not rows:
        lines.append("Пока нет активных VIP-участников.")
    else:
        medals = ("🥇","🥈","🥉")
        for i,row in enumerate(rows,1):
            name = "@" + html.escape(row["username"]) if row["username"] else html.escape(row["first_name"] or "VIP")
            lines.append(f"{medals[i-1] if i<=3 else str(i)+'.'} 👑 {name} · ур. {row['level']} · {row['xp']:,} XP")
    await safe_edit(callback.message, "\n".join(lines), vip_menu_keyboard())
    await callback.answer()


@dp.callback_query(F.data.startswith("vip_buy_"))
async def vip_buy_handler(callback: CallbackQuery, bot: Bot):
    try:
        days = int(callback.data.rsplit("_", 1)[1])
    except (ValueError, IndexError):
        await callback.answer("Некорректный тариф.", show_alert=True)
        return
    stars = VIP_PACKAGES.get(days)
    if not stars:
        await callback.answer("Такой тариф не найден.", show_alert=True)
        return
    await bot.send_invoice(
        chat_id=callback.from_user.id, title=f"BOOSTORA VIP · {days} дней",
        description=f"VIP-подписка на {days} дней. +50% ежедневный бонус и +25% XP.",
        payload=f"boostora_vip_{days}", currency="XTR",
        prices=[LabeledPrice(label=f"BOOSTORA VIP на {days} дней", amount=stars)])
    await callback.answer("Счёт на оплату отправлен.")


@dp.callback_query(F.data == "topup")
async def topup_handler(callback: CallbackQuery):
    amounts = list(STAR_PACKAGES)
    rows = []
    for index in range(0, len(amounts), 2):
        pair = amounts[index:index + 2]
        rows.append([
            InlineKeyboardButton(
                text=f"{stars:,} ⭐ · {STAR_PACKAGES[stars]:,} BOOST",
                callback_data=f"buy_{stars}"
            ) for stars in pair
        ])
    rows.append([InlineKeyboardButton(text="⬅️ Назад", callback_data="home")])
    kb = InlineKeyboardMarkup(inline_keyboard=rows)
    await safe_edit(callback.message,
        "💎 <b>ПОПОЛНЕНИЕ BOOST</b>\n\n"
        "Выбери сумму от 25 до 5 000 Telegram Stars.\n"
        "Курс: 1 ⭐ = 1 550 BOOST.\n\n"
        "Оплата поступает владельцу бота, BOOST зачисляется на твой внутренний баланс. "
        "Вывод реальных денег пользователями не предусмотрен.", kb)
    await callback.answer()


@dp.callback_query(F.data.startswith("buy_"))
async def buy_handler(callback: CallbackQuery, bot: Bot):
    try:
        stars = int(callback.data.split("_", 1)[1])
    except (ValueError, IndexError):
        await callback.answer("Некорректный пакет.", show_alert=True)
        return
    if stars not in STAR_PACKAGES:
        await callback.answer("Неизвестный пакет.", show_alert=True)
        return
    await bot.send_invoice(
        chat_id=callback.from_user.id, title="BOOSTORA — пополнение",
        description=f"{STAR_PACKAGES[stars]:,} BOOST",
        payload=f"boostora_topup_{stars}", currency="XTR",
        prices=[LabeledPrice(label=f"{STAR_PACKAGES[stars]:,} BOOST", amount=stars)])
    await callback.answer()


@dp.pre_checkout_query()
async def pre_checkout_handler(query: PreCheckoutQuery):
    stars = parse_topup_invoice(query.invoice_payload)
    vip_days = parse_vip_invoice(query.invoice_payload)
    valid_vip = vip_days is not None and VIP_PACKAGES[vip_days] == query.total_amount
    if not ((stars is not None and query.total_amount == stars) or valid_vip) or query.currency != "XTR":
        await query.answer(ok=False, error_message="Платёж не прошёл проверку.")
        return
    await query.answer(ok=True)


@dp.message(F.successful_payment)
async def successful_payment_handler(message: Message, bot: Bot):
    payment = message.successful_payment
    stars = payment.total_amount
    vip_days = parse_vip_invoice(payment.invoice_payload)
    if vip_days is not None:
        if VIP_PACKAGES[vip_days] != stars or payment.currency != "XTR":
            await log_security_event(message.from_user.id, "invalid_vip_payment",
                                     f"stars={stars}; days={vip_days}; currency={payment.currency}")
            await message.answer("⚠️ Не удалось проверить VIP-платёж. Обратись в поддержку.")
            return
        await register_user(message.from_user.id, message.from_user.username, message.from_user.first_name)
        async with db_connect() as db:
            await db.execute("BEGIN IMMEDIATE")
            duplicate = await (await db.execute(
                "SELECT 1 FROM vip_payments WHERE charge_id=? UNION SELECT 1 FROM payments WHERE charge_id=?",
                (payment.telegram_payment_charge_id, payment.telegram_payment_charge_id))).fetchone()
            if duplicate:
                await db.rollback()
                await message.answer("Этот VIP-платёж уже обработан.")
                return
            user = await (await db.execute("SELECT vip_until FROM users WHERE user_id=?",
                                           (message.from_user.id,))).fetchone()
            now = datetime.now(timezone.utc)
            base = datetime.fromisoformat(user["vip_until"]) if user["vip_until"] and user["vip_until"] > now.isoformat() else now
            until = (base + timedelta(days=vip_days)).isoformat()
            await db.execute("UPDATE users SET vip_until=? WHERE user_id=?", (until, message.from_user.id))
            await db.execute("""INSERT INTO vip_payments(user_id,charge_id,stars,days,expires_at)
                VALUES(?,?,?,?,?)""",
                (message.from_user.id, payment.telegram_payment_charge_id, stars, vip_days, until))
            await db.execute("INSERT OR IGNORE INTO user_achievements(user_id,achievement) VALUES(?, 'vip_member')",
                             (message.from_user.id,))
            if vip_days >= 90:
                await db.execute("INSERT OR IGNORE INTO user_achievements(user_id,achievement) VALUES(?, 'vip_90_days')",
                                 (message.from_user.id,))
            await db.commit()
        await message.answer(
            "👑 <b>BOOSTORA VIP АКТИВИРОВАН!</b>\n\n"
            f"Тариф: <b>{vip_days} дней</b> · Оплачено: <b>{stars} ⭐</b>\n"
            f"Действует до: <b>{html.escape(until[:10])}</b>\n\n"
            "Тебе доступны +50% к ежедневному бонусу, +25% XP, VIP-достижения, "
            "отдельный рейтинг и приоритетная поддержка.",
            parse_mode="HTML", reply_markup=main_keyboard())
        if admin_ids():
            try:
                await notify_admins(bot,
                    f"👑 Продан BOOSTORA VIP: {stars} ⭐ · {vip_days} дней · пользователь <code>{message.from_user.id}</code>.",
                    parse_mode="HTML")
            except Exception:
                log.exception("Failed to notify admin about VIP purchase")
        return

    payload_stars = parse_topup_invoice(payment.invoice_payload)
    boost = STAR_PACKAGES.get(stars)
    if not boost or payload_stars != stars or payment.currency != "XTR":
        log.warning("Rejected invalid successful payment update for user_id=%s", message.from_user.id)
        await log_security_event(message.from_user.id, "invalid_payment_update",
                                 f"currency={payment.currency}; amount={stars}; payload_valid={payload_stars == stars}")
        async with db_connect() as db:
            count = await (await db.execute("""
                SELECT COUNT(*) AS n FROM security_events
                WHERE user_id=? AND event='invalid_payment_update'
                AND created_at >= datetime('now','-24 hours')
            """, (message.from_user.id,))).fetchone()
        # A malformed payment update is logged and escalated, but is not
        # sufficient evidence to ban a user: payment updates are generated by
        # Telegram, so repeated mismatches can also indicate an integration bug.
        if count and count["n"] == 3 and admin_ids():
            try:
                await notify_admins(
                    bot,
                    "⚠️ <b>Требуется проверка платежей BOOSTORA</b>\n"
                    f"Пользователь: <code>{message.from_user.id}</code>\n"
                    "За последние 24 часа получено 3 некорректных обновления оплаты. "
                    "Автоматическая блокировка не применялась.",
                    parse_mode="HTML")
            except Exception:
                log.exception("Failed to notify admin about invalid payment updates")
        await message.answer("⚠️ Не удалось проверить платёж. Обратись в поддержку.")
        return
    await register_user(message.from_user.id, message.from_user.username,
                        message.from_user.first_name)
    async with db_connect() as db:
        await db.execute("BEGIN IMMEDIATE")
        exists = await (await db.execute(
            "SELECT id FROM payments WHERE charge_id=?",
            (payment.telegram_payment_charge_id,))).fetchone()
        if exists:
            await db.rollback()
            await message.answer("Этот платёж уже обработан.")
            return
        user = await (await db.execute(
            "SELECT referrer, referral_paid FROM users WHERE user_id=?", (message.from_user.id,))).fetchone()
        await db.execute("""INSERT INTO payments(user_id, charge_id, stars, boost)
            VALUES (?, ?, ?, ?)""",
            (message.from_user.id, payment.telegram_payment_charge_id, stars, boost))
        await db.execute("UPDATE users SET balance=balance+? WHERE user_id=?",
                         (boost, message.from_user.id))
        await record_ledger(db, message.from_user.id, boost, "topup",
                            f"Пополнение за {stars} Telegram Stars",
                            payment.telegram_payment_charge_id)
        referrer = user["referrer"] if user and not user["referral_paid"] else None
        referral_bonus = 0
        if referrer:
            # Mark the first top-up as consumed even if the inviter account no longer exists.
            await db.execute("UPDATE users SET referral_paid=1 WHERE user_id=?",
                             (message.from_user.id,))
            inviter = await (await db.execute(
                "SELECT user_id FROM users WHERE user_id=?", (referrer,)
            )).fetchone()
            if inviter:
                referral_bonus = int(boost * REFERRAL_RATE)
                await db.execute("UPDATE users SET balance=balance+? WHERE user_id=?",
                                 (referral_bonus, referrer))
                await record_ledger(db, referrer, referral_bonus, "referral_bonus",
                                    f"Реферальный бонус за пополнение пользователя {message.from_user.id}",
                                    payment.telegram_payment_charge_id)
        await db.commit()
    await message.answer(
        f"✅ <b>ПЛАТЁЖ УСПЕШЕН</b>\nНачислено: <b>{boost:,} BOOST</b>",
        parse_mode="HTML", reply_markup=main_keyboard())
    if referral_bonus:
        try:
            await bot.send_message(referrer,
                f"🎉 Реферальный бонус: <b>{referral_bonus:,} BOOST</b>",
                parse_mode="HTML")
        except Exception:
            pass
    if admin_ids():
        try:
            await notify_admins(bot,
                f"💳 Поступил платёж: {stars} ⭐ от пользователя {message.from_user.id}.")
        except Exception:
            pass


@dp.message(F.refunded_payment)
async def refunded_payment_handler(message: Message, bot: Bot):
    refund = message.refunded_payment
    charge_id = refund.telegram_payment_charge_id
    if refund.currency != "XTR" or not charge_id:
        await log_security_event(message.from_user.id if message.from_user else None,
                                 "invalid_refund_update", "currency or charge id invalid")
        return

    async with db_connect() as db:
        await db.execute("BEGIN IMMEDIATE")
        payment = await (await db.execute(
            "SELECT user_id, stars, boost FROM payments WHERE charge_id=?", (charge_id,)
        )).fetchone()
        if not payment:
            vip_payment = await (await db.execute(
                "SELECT user_id,stars,days FROM vip_payments WHERE charge_id=? AND refunded=0",
                (charge_id,))).fetchone()
            if vip_payment:
                if refund.total_amount != vip_payment["stars"]:
                    await db.execute("INSERT INTO security_events(user_id,event,details) VALUES(?,?,?)",
                        (vip_payment["user_id"], "vip_refund_amount_mismatch",
                         f"charge_id={charge_id[:80]}; expected={vip_payment['stars']}; received={refund.total_amount}"))
                    await db.commit()
                    if admin_ids():
                        try:
                            await notify_admins(bot, "⚠️ Сумма возврата VIP не совпала с исходным платежом. Требуется ручная сверка.")
                        except Exception:
                            pass
                    return
                already = await (await db.execute("SELECT id FROM payment_refunds WHERE charge_id=?",
                                                  (charge_id,))).fetchone()
                if already:
                    await db.rollback()
                    return
                user_id = vip_payment["user_id"]
                user_row = await (await db.execute("SELECT vip_until FROM users WHERE user_id=?",
                                                   (user_id,))).fetchone()
                now = datetime.now(timezone.utc)
                if user_row and user_row["vip_until"]:
                    current_until = datetime.fromisoformat(user_row["vip_until"])
                    reduced_until = max(now, current_until - timedelta(days=vip_payment["days"]))
                    await db.execute("UPDATE users SET vip_until=? WHERE user_id=?",
                                     (reduced_until.isoformat(), user_id))
                await db.execute("UPDATE vip_payments SET refunded=1 WHERE charge_id=?", (charge_id,))
                await db.execute("""INSERT INTO payment_refunds(user_id,charge_id,stars,boost_reversed,referral_reversed)
                    VALUES(?,?,?,0,0)""", (user_id, charge_id, refund.total_amount))
                await db.execute("INSERT INTO security_events(user_id,event,details) VALUES(?,?,?)",
                    (user_id, "vip_payment_refunded", f"charge_id={charge_id[:80]}; days={vip_payment['days']}"))
                await db.commit()
                try:
                    await bot.send_message(user_id, "↩️ Возврат за VIP подтверждён. Срок VIP сокращён на оплаченные дни.")
                except Exception:
                    pass
                if admin_ids():
                    try:
                        await notify_admins(bot,
                            f"↩️ Возврат VIP учтён: {refund.total_amount} ⭐ · пользователь {user_id}.")
                    except Exception:
                        pass
                return
            await db.execute("INSERT INTO security_events(user_id,event,details) VALUES(?,?,?)",
                (message.from_user.id if message.from_user else None, "unmatched_refund", f"charge_id={charge_id[:80]}"))
            await db.commit()
            if admin_ids():
                try:
                    await notify_admins(bot, "⚠️ Возврат Stars: исходный платёж не найден. "
                        f"Charge ID: <code>{html.escape(charge_id[:80])}</code>", parse_mode="HTML")
                except Exception:
                    log.exception("Failed to notify admin about unmatched refund")
            return
        if refund.total_amount != payment["stars"]:
            await db.execute("INSERT INTO security_events(user_id,event,details) VALUES(?,?,?)",
                (payment["user_id"], "refund_amount_mismatch",
                 f"charge_id={charge_id[:80]}; expected={payment['stars']}; received={refund.total_amount}"))
            await db.commit()
            if admin_ids():
                try:
                    await notify_admins(bot,
                        "⚠️ Сумма возврата Stars не совпала с исходным платежом. "
                        "Автоматическое списание BOOST не выполнено; нужна ручная сверка. "
                        f"Пользователь: <code>{payment['user_id']}</code>; "
                        f"ожидалось {payment['stars']} ⭐, получено {refund.total_amount} ⭐.",
                        parse_mode="HTML")
                except Exception:
                    log.exception("Failed to notify admin about refund mismatch")
            return
        already = await (await db.execute(
            "SELECT id FROM payment_refunds WHERE charge_id=?", (charge_id,)
        )).fetchone()
        if already:
            await db.rollback()
            return

        user_id = payment["user_id"]
        boost_reversed = payment["boost"]
        await db.execute("UPDATE users SET balance=balance-? WHERE user_id=?",
                         (boost_reversed, user_id))
        await record_ledger(db, user_id, -boost_reversed, "payment_refund",
            f"Возврат {refund.total_amount} Telegram Stars; непокрытая сумма отражается отрицательным балансом", charge_id)
        referral = await (await db.execute(
            "SELECT user_id, SUM(amount) AS amount FROM boost_ledger "
            "WHERE operation='referral_bonus' AND reference=? GROUP BY user_id", (charge_id,)
        )).fetchone()
        referral_reversed = 0
        if referral and referral["amount"]:
            referral_reversed = int(referral["amount"])
            await db.execute("UPDATE users SET balance=balance-? WHERE user_id=?",
                             (referral_reversed, referral["user_id"]))
            await record_ledger(db, referral["user_id"], -referral_reversed, "referral_refund",
                f"Отмена реферального бонуса из-за возврата платежа пользователя {user_id}", charge_id)
        await db.execute(
            "INSERT INTO payment_refunds(user_id,charge_id,stars,boost_reversed,referral_reversed) VALUES(?,?,?,?,?)",
            (user_id, charge_id, refund.total_amount, boost_reversed, referral_reversed))
        await db.execute("INSERT INTO security_events(user_id,event,details) VALUES(?,?,?)",
            (user_id, "payment_refunded",
             f"charge_id={charge_id[:80]}; stars={refund.total_amount}; boost={boost_reversed}; referral={referral_reversed}"))
        await db.commit()

    try:
        await bot.send_message(user_id,
            "↩️ Платёж Telegram Stars возвращён. Начисленные за него BOOST списаны. "
            "Если BOOST уже были потрачены, баланс может стать отрицательным; "
            "создание новых заданий будет недоступно до погашения долга.")
    except Exception:
        pass
    if admin_ids():
        try:
            await notify_admins(bot,
                "↩️ <b>Возврат Stars учтён</b>\n"
                f"Пользователь: <code>{user_id}</code>\nВозвращено: {refund.total_amount} ⭐\n"
                f"Списано: {boost_reversed:,} BOOST\nОтменён реферальный бонус: {referral_reversed:,} BOOST\n"
                f"Charge ID: <code>{html.escape(charge_id[:80])}</code>", parse_mode="HTML")
        except Exception:
            log.exception("Failed to notify admin about refund")


@dp.callback_query(F.data == "create_help")
async def create_help_handler(callback: CallbackQuery):
    if await is_banned(callback.from_user.id):
        await callback.answer("Доступ ограничен.", show_alert=True)
        return
    async with db_connect() as db:
        await db.execute("""INSERT INTO task_drafts(user_id,stage) VALUES(?, 'type')
            ON CONFLICT(user_id) DO UPDATE SET kind=NULL,link=NULL,reward=NULL,quantity=NULL,
            reaction_mode=NULL,reaction_sample_file_id=NULL,
            stage='type',updated_at=CURRENT_TIMESTAMP""", (callback.from_user.id,))
        await db.commit()
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="➕ Подписка", callback_data="tw_kind_subscription"),
         InlineKeyboardButton(text="👁 Просмотры", callback_data="tw_kind_views")],
        [InlineKeyboardButton(text="👍 Реакции", callback_data="tw_kind_reaction"),
         InlineKeyboardButton(text="👥 Группы", callback_data="tw_kind_group")],
        [InlineKeyboardButton(text="🤖 Боты", callback_data="tw_kind_bot"),
         InlineKeyboardButton(text="🚀 Boost", callback_data="tw_kind_boost")],
        [InlineKeyboardButton(text="✖️ Отмена", callback_data="tw_cancel")]])
    await safe_edit(callback.message,
        "➕ <b>СОЗДАНИЕ ЗАДАНИЯ · ШАГ 1/5</b>\n\n"
        "Выбери тип задания:\n"
        "➕ Подписки · 👁 Просмотры · 👍 Реакции\n"
        "👥 Группы · 🤖 Запуск ботов · 🚀 Telegram Boost.", kb)
    await callback.answer()


async def get_task_draft(user_id):
    async with db_connect() as db:
        return await (await db.execute("SELECT * FROM task_drafts WHERE user_id=?", (user_id,))).fetchone()


async def show_task_reward_picker(message, kind):
    minimum = MIN_REWARD[kind]
    values = sorted(set([minimum, minimum * 2, minimum * 5, minimum * 10]))
    rows = [[InlineKeyboardButton(text=f"{v:,} BOOST", callback_data=f"tw_reward_{v}")
             for v in values[i:i+2]] for i in range(0, len(values), 2)]
    rows += [[InlineKeyboardButton(text="✏️ Другая сумма", callback_data="tw_reward_custom")],
             [InlineKeyboardButton(text="✖️ Отмена", callback_data="tw_cancel")]]
    await replace_or_send(
        message,
        "💎 <b>ШАГ 3/5 · НАГРАДА</b>\n\n"
        f"Минимум: {minimum:,} BOOST. Выбери награду за одного исполнителя.",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))


async def show_task_quantity_picker(message, reward):
    values = [1, 5, 10, 25, 50, 100]
    rows = [[InlineKeyboardButton(text=str(v), callback_data=f"tw_quantity_{v}")
             for v in values[i:i+3]] for i in range(0, len(values), 3)]
    rows += [[InlineKeyboardButton(text="✏️ Другое количество", callback_data="tw_quantity_custom")],
             [InlineKeyboardButton(text="✖️ Отмена", callback_data="tw_cancel")]]
    await replace_or_send(
        message,
        "👥 <b>ШАГ 4/5 · КОЛИЧЕСТВО</b>\n\n"
        f"Награда за одного: {reward:,} BOOST. Сколько выполнений нужно?",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))


async def show_task_confirmation(message, user_id):
    draft = await get_task_draft(user_id)
    if (not draft or not draft["kind"] or not draft["link"] or not draft["reward"] or not draft["quantity"]
            or (draft["kind"] == "reaction" and draft["reaction_mode"] not in ("selected", "random"))
            or (draft["kind"] == "reaction" and draft["reaction_mode"] == "selected" and not draft["reaction_sample_file_id"])):
        await message.answer("Черновик неполный. Начни создание задания заново.")
        return
    budget = draft["reward"] * draft["quantity"]
    fee = math.ceil(budget * COMMISSION)
    total = budget + fee
    user = await get_user(user_id)
    balance = user["balance"] if user else 0
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ Подтвердить и создать", callback_data="tw_confirm")],
        [InlineKeyboardButton(text="✏️ Изменить награду", callback_data="tw_edit_reward"),
         InlineKeyboardButton(text="👥 Изменить количество", callback_data="tw_edit_quantity")],
        [InlineKeyboardButton(text="✖️ Отмена", callback_data="tw_cancel")]])
    await replace_or_send(
        message,
        "🧾 <b>ШАГ 5/5 · ПРОВЕРКА</b>\n\n"
        f"Тип: {TASK_KIND_LABELS.get(draft['kind'], draft['kind'])}\n"
        f"{'Режим: ' + ('выбранная реакция (образец приложен)' if draft['reaction_mode'] == 'selected' else 'любая реакция') + chr(10) if draft['kind'] == 'reaction' else ''}"
        f"Ссылка: {html.escape(draft['link'])}\n"
        f"Награда: {draft['reward']:,} BOOST × {draft['quantity']}\n\n"
        f"Бюджет: {budget:,} BOOST\nКомиссия 10%: {fee:,} BOOST\n"
        f"<b>Всего: {total:,} BOOST</b>\nБаланс: {balance:,} BOOST\n"
        f"{'✅ Баланса достаточно.' if balance >= total else '⚠️ Не хватает ' + format(total-balance, ',') + ' BOOST.'}",
        reply_markup=kb)


@dp.callback_query(F.data.startswith("tw_kind_"))
async def task_wizard_kind(callback: CallbackQuery):
    kind = callback.data.removeprefix("tw_kind_")
    if kind not in MIN_REWARD:
        await callback.answer("Неизвестный тип.", show_alert=True)
        return
    async with db_connect() as db:
        await db.execute("UPDATE task_drafts SET kind=?,stage='link' WHERE user_id=?",
                         (kind, callback.from_user.id))
        await db.commit()
    await safe_edit(callback.message,
        "🔗 <b>ШАГ 2/5 · ССЫЛКА</b>\n\n"
        + {
            "subscription": "Отправь публичную ссылку на канал. BOOSTORA должен быть администратором.",
            "views": "Отправь ссылку на конкретный пост https://t.me/channel/123. BOOSTORA должен быть администратором канала, чтобы доставить копию поста исполнителю. Telegram не сообщает боту факт прочтения.",
            "reaction": "Отправь ссылку на конкретный пост. Затем выбери режим реакции: конкретная (с образцом) или любая. В обоих случаях исполнитель пришлёт скриншот, который проверишь ты.",
            "group": "Отправь публичную ссылку на группу. Добавь BOOSTORA администратором для проверки вступления.",
            "bot": "Отправь ссылку на стороннего бота. Исполнитель нажмёт Start, пройдёт капчу и пришлёт скриншот.",
            "boost": "Отправь публичную ссылку на канал или группу. Добавь BOOSTORA администратором для проверки Boost."
        }.get(kind, "Отправь ссылку на задание."),
        InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="✖️ Отмена", callback_data="tw_cancel")]]))
    await callback.answer()


@dp.message(F.text.in_({
    "📋 Задания", "🚀 Продвижение", "➕ Создать задание", "📊 Мои задания",
    "👤 Профиль", "💎 Пополнить", "👑 Купить VIP", "🎁 Ежедневный бонус", "🏆 Рейтинг",
    "🎟 Промокоды", "📈 Статистика", "🏅 Достижения", "🔗 Рефералы", "🆘 Помощь", "🛍 Магазин BOOST",
    "📜 Правила", "🔒 Конфиденциальность", "🏠 Главное меню",
    "📨 Обращения", "🛠 Админ-панель", "💰 Финансы", "💳 Платежи",
    "🎁 Начислить BOOST", "✖️ Отменить ответ"
}))
async def reply_menu_router(message: Message, bot: Bot):
    uid = message.from_user.id
    label = message.text
    if label in {"📨 Обращения", "🛠 Админ-панель", "💰 Финансы", "💳 Платежи", "🎁 Начислить BOOST", "✖️ Отменить ответ"} and not is_admin(uid):
        await message.answer("⛔ Эта кнопка доступна только владельцу.", reply_markup=main_reply_keyboard())
        return
    if label == "🏠 Главное меню":
        if is_admin(uid):
            await message.answer("🛡 <b>Панель администратора</b>\nВыбери нужный раздел или продолжай отвечать на обращение.", reply_markup=admin_reply_keyboard(), parse_mode="HTML")
        else:
            await message.answer("✨ <b>BOOSTORA</b>\nВыбери раздел в меню ниже.", reply_markup=main_reply_keyboard(), parse_mode="HTML")
    elif label == "👤 Профиль":
        user = await get_user(uid)
        if user:
            await message.answer(
                "👤 <b>ТВОЙ ПРОФИЛЬ</b>\n\n"
                f"🆔 ID: <code>{user['user_id']}</code>\n"
                f"💎 Баланс: <b>{user['balance']:,} BOOST</b>\n"
                f"⚠️ Предупреждения: {user['warnings']}\n"
                f"📅 В системе: {html.escape(str(user['joined_at']))}",
                reply_markup=main_reply_keyboard(), parse_mode="HTML")
    elif label == "📋 Задания":
        await message.answer("📋 <b>Активные задания</b>\nНажми кнопку, чтобы открыть список доступных заданий.", reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="🔎 Открыть задания", callback_data="tasks")]]), parse_mode="HTML")
    elif label == "🚀 Продвижение":
        await message.answer("🚀 <b>Продвижение каналов</b>\nСоздавай кампании для своего канала или находи доступные кампании.", reply_markup=channel_menu_keyboard(), parse_mode="HTML")
    elif label == "➕ Создать задание":
        await message.answer("➕ <b>Создание задания</b>\nВыбери тип задания и следуй шагам мастера.", reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="Начать создание", callback_data="create_help")]]), parse_mode="HTML")
    elif label == "📊 Мои задания":
        await message.answer("📊 <b>Управление заданиями</b>\nПросматривай свои кампании, ставь их на паузу, возобновляй или отменяй.", reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="Открыть мои задания", callback_data="task_owner_list")]]), parse_mode="HTML")
    elif label == "🎁 Ежедневный бонус":
        status,reward,streak=await daily_reward_action(uid)
        await message.answer(f"🎁 +{reward:,} BOOST · серия {streak} дн." if status=="ok" else
                             f"Сегодня бонус уже получен. Серия: {streak} дн." if status=="claimed" else "Сначала нажми /start.")
    elif label == "🏆 Рейтинг":
        await message.answer(await leaderboard_text(),parse_mode="HTML")
    elif label == "🎟 Промокоды":
        promo_waiters.add(uid)
        await message.answer(
            "🎟 <b>ПРОМОКОДЫ BOOSTORA</b>\n\n"
            "Введи код, который опубликован в канале BOOSTORA News. "
            "У некоторых промокодов ограниченное число активаций — бонус получает тот, кто успеет первым.",
            parse_mode="HTML", reply_markup=(admin_reply_keyboard() if is_admin(uid) else main_reply_keyboard()))
    elif label == "📈 Статистика":
        await stats_command(message)
    elif label == "🏅 Достижения":
        await message.answer(await achievements_text(uid),parse_mode="HTML")
    elif label == "💎 Пополнить":
        await message.answer("💎 <b>Пополнение BOOST</b>\nВыбери пакет Telegram Stars. Платёж поступает владельцу сервиса, BOOST зачисляется на твой внутренний баланс.", reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="Выбрать пакет", callback_data="topup")]]), parse_mode="HTML")
    elif label == "👑 Купить VIP":
        await message.answer("👑 <b>BOOSTORA VIP</b>\nВыбери тариф:", reply_markup=vip_menu_keyboard(), parse_mode="HTML")
    elif label == "🛍 Магазин BOOST":
        await message.answer("🛍 <b>Магазин BOOSTORA</b>\nВыбирай оформление профиля за BOOST.", reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="Открыть магазин", callback_data="shop")]]), parse_mode="HTML")
    elif label == "🔗 Рефералы":
        await message.answer(
            await referral_dashboard_text(uid, bot),
            reply_markup=referral_keyboard(), parse_mode="HTML"
        )
    elif label == "🆘 Помощь":
        await message.answer("🆘 <b>Центр помощи</b>\nОтвет поддержки придёт прямо сюда, в чат с BOOSTORA. Обычно отвечаем до 3 часов.", reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="Открыть поддержку", callback_data="help")]]), parse_mode="HTML")
    elif label == "📜 Правила":
        await message.answer(TERMS_TEXT, reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="🔒 Политика конфиденциальности", callback_data="privacy_show")]]), parse_mode="HTML")
    elif label == "🔒 Конфиденциальность":
        await message.answer(PRIVACY_TEXT, reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="📜 Правила", callback_data="terms_show")]]), parse_mode="HTML")
    elif label == "📨 Обращения":
        async with db_connect() as db:
            threads = await (await db.execute(
                "SELECT id,user_id,updated_at FROM support_threads WHERE status='open' ORDER BY updated_at DESC LIMIT 20"
            )).fetchall()
        await message.answer("📨 <b>ОТКРЫТЫЕ ОБРАЩЕНИЯ</b>\nВсего показано: " + str(len(threads)), reply_markup=admin_reply_keyboard(), parse_mode="HTML")
        for thread in threads:
            kb = InlineKeyboardMarkup(inline_keyboard=[[
                InlineKeyboardButton(text="↩️ Ответить", callback_data=f"support_reply_{thread['id']}"),
                InlineKeyboardButton(text="🔒 Закрыть", callback_data=f"support_close_{thread['id']}")
            ]])
            await message.answer(
                f"Обращение <b>#{thread['id']}</b>\nПользователь: <code>{thread['user_id']}</code>\nОбновлено: {html.escape(str(thread['updated_at']))}",
                reply_markup=kb, parse_mode="HTML")
        if not threads:
            await message.answer("Сейчас открытых обращений нет.")
    elif label == "🛠 Админ-панель":
        await admin_handler(message)
        await message.answer("⌨️ Панель администратора", reply_markup=admin_reply_keyboard())
    elif label == "💰 Финансы":
        await message.answer("💰 <b>Финансы</b>", reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="Открыть финансы", callback_data="admin_open_finance")]]), parse_mode="HTML")
    elif label == "💳 Платежи":
        await message.answer("💳 <b>Платежи</b>", reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="Открыть платежи", callback_data="admin_open_payments")]]), parse_mode="HTML")
    elif label == "🎁 Начислить BOOST":
        await message.answer("🎁 <b>Начисление BOOST</b>", reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="Начать начисление", callback_data="admin_give_start")]]), parse_mode="HTML")
    elif label == "✖️ Отменить ответ":
        async with db_connect() as db:
            await db.execute("DELETE FROM support_reply_states WHERE admin_id=?", (uid,))
            await db.commit()
        await message.answer("Режим ответа отменён. Выбери другое обращение.", reply_markup=admin_reply_keyboard())
    if is_admin(uid):
        # Keep the owner keyboard visible while working in the admin chat.
        pass


@dp.message(F.text & ~F.text.startswith("/"))
async def task_wizard_text_input(message: Message, bot: Bot):
    if not message.from_user or (message.text or "").startswith("/"):
        return
    uid = message.from_user.id

    # The owner replies from the bot's own private chat. The selected thread
    # is stored in SQLite, so a bot restart does not lose the reply target.
    if is_admin(uid):
        async with db_connect() as db:
            reply_state = await (await db.execute(
                "SELECT thread_id FROM support_reply_states WHERE admin_id=?", (uid,)
            )).fetchone()
        if reply_state:
            reply_text = (message.text or "").strip()
            if not reply_text:
                await message.answer("Отправь текст ответа обычным сообщением.")
                return
            if len(reply_text) > 4000:
                await message.answer("Ответ слишком длинный. Максимум — 4 000 символов.")
                return
            async with db_connect() as db:
                thread = await (await db.execute(
                    "SELECT id,user_id,status FROM support_threads WHERE id=?",
                    (reply_state["thread_id"],)
                )).fetchone()
            if not thread or thread["status"] != "open":
                async with db_connect() as db:
                    await db.execute("DELETE FROM support_reply_states WHERE admin_id=?", (uid,))
                    await db.commit()
                await message.answer("Это обращение уже закрыто или не найдено. Открой другое обращение.")
                return
            try:
                await bot.send_message(
                    thread["user_id"],
                    "💬 <b>Ответ поддержки BOOSTORA</b>\n\n" + html.escape(reply_text),
                    parse_mode="HTML",
                    reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
                        InlineKeyboardButton(text="✉️ Ответить поддержке", callback_data="help_reply")
                    ]])
                )
                async with db_connect() as db:
                    await db.execute(
                        "UPDATE support_threads SET updated_at=CURRENT_TIMESTAMP WHERE id=?",
                        (thread["id"],)
                    )
                    await db.execute("DELETE FROM support_reply_states WHERE admin_id=?", (uid,))
                    await db.commit()
                await message.answer(f"✅ Ответ отправлен пользователю. Обращение #{thread['id']} остаётся открытым.")
            except Exception:
                log.exception("Failed to send support reply: thread_id=%s", thread["id"])
                await message.answer("❌ Не удалось отправить ответ. Проверь, что пользователь не заблокировал бота.")
            return

    async with db_connect() as db:
        support_session = await (await db.execute(
            "SELECT 1 FROM support_sessions WHERE user_id=?", (uid,)
        )).fetchone()
        active_thread = await (await db.execute(
            "SELECT id FROM support_threads WHERE user_id=? AND status='open' ORDER BY id DESC LIMIT 1",
            (uid,)
        )).fetchone()
    if uid in promo_waiters:
        raw_code = (message.text or "").strip()
        status, amount = await redeem_promo_code(uid, raw_code)
        await show_promo_result(message, status, amount)
        if status in ("success", "already", "exhausted"):
            promo_waiters.discard(uid)
        return
    if uid in help_message_states or support_session or active_thread:
        body = (message.text or "").strip()
        if not body:
            await message.answer("Отправь текст обращения обычным сообщением.")
            return
        if len(body) > 4000:
            await message.answer("Сообщение слишком длинное. Максимум — 4 000 символов. Сократи его и отправь ещё раз.")
            return
        if not admin_ids():
            await message.answer("⚠️ Обращения в Telegram временно недоступны. Напиши на boostora.help@gmail.com.")
            return
        username = "@" + message.from_user.username if message.from_user.username else "не указан"
        try:
            async with db_connect() as db:
                if active_thread:
                    thread_id = active_thread["id"]
                else:
                    cur = await db.execute(
                        "INSERT INTO support_threads(user_id) VALUES(?)", (uid,)
                    )
                    thread_id = cur.lastrowid
                await db.execute(
                    "UPDATE support_threads SET updated_at=CURRENT_TIMESTAMP WHERE id=?",
                    (thread_id,)
                )
                await db.commit()
            async with db_connect() as db:
                vip_row = await (await db.execute(
                    "SELECT vip_until FROM users WHERE user_id=?", (uid,))).fetchone()
            vip_priority = bool(vip_row and vip_row["vip_until"] and
                                vip_row["vip_until"] > datetime.now(timezone.utc).isoformat())
            notification = (
                ("👑 <b>VIP · ПРИОРИТЕТНО</b>\\n" if vip_priority else "") +
                ("📨 <b>НОВОЕ ОБРАЩЕНИЕ В BOOSTORA</b>" if not active_thread else
                 f"💬 <b>НОВОЕ СООБЩЕНИЕ · ОБРАЩЕНИЕ #{thread_id}</b>") + "\\n"
                f"Пользователь: {html.escape(message.from_user.full_name or 'не указано')}\\n"
                f"Telegram ID: <code>{uid}</code>\\n"
                f"Username: {html.escape(username)}\\n\\n"
                f"<b>Сообщение:</b>\\n{html.escape(body)}"
            )
            admin_kb = InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="↩️ Ответить", callback_data=f"support_reply_{thread_id}"),
                 InlineKeyboardButton(text="🔒 Закрыть", callback_data=f"support_close_{thread_id}")]
            ])
            delivered = await notify_admins(bot, text=notification,
                                             parse_mode="HTML", reply_markup=admin_kb)
            if not delivered:
                raise RuntimeError("No administrator could receive the support message")
            async with db_connect() as db:
                await db.execute("DELETE FROM support_sessions WHERE user_id=?", (uid,))
                await db.commit()
            help_message_states.pop(uid, None)
            await message.answer(
                "✅ Сообщение доставлено в поддержку BOOSTORA.\n"
                "Ответ придёт сюда, в этот чат с ботом. Можешь продолжать переписку здесь."
            )
        except Exception:
            log.exception("Failed to deliver BOOSTORA support request to administrators=%s", admin_ids())
            await message.answer("❌ Не удалось доставить обращение в Telegram. Попробуй ещё раз или напиши на boostora.help@gmail.com.")
        return
    if uid in channel_create_waiters:
        channel_create_waiters.discard(uid)
        link = (message.text or "").strip()
        match = re.fullmatch(r"https?://(?:www\.)?t\.me/([A-Za-z0-9_]{5,})/?", link)
        if not match:
            await message.answer("Нужна публичная ссылка вида https://t.me/channel. Начни подключение заново.")
            return
        try:
            chat = await bot.get_chat("@" + match.group(1))
            me = await bot.get_me()
            member = await bot.get_chat_member(chat.id, me.id)
            if member.status != "administrator":
                await message.answer("❌ Бот не администратор канала. Добавь его администратором и повтори подключение.")
                return
        except Exception:
            await message.answer("❌ Не удалось проверить канал. Проверь публичную ссылку и права бота.")
            return
        channel_pending[uid] = (chat.id, chat.title or match.group(1), link)
        await message.answer(
            "✅ <b>КАНАЛ ПОДКЛЮЧЁН</b>\n"
            f"Канал: <b>{html.escape(chat.title or match.group(1))}</b>\n"
            "Права администратора подтверждены.\n\n"
            f"Награда исполнителю: {CHANNEL_SUB_REWARD:,} BOOST за подписку.\nВыбери цель кампании:",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text=f"{n} подписчиков", callback_data=f"channel_pack_{n}")]
                for n in CHANNEL_PACKAGES
            ] + [[InlineKeyboardButton(text="⬅️ Отмена", callback_data="channel_home")]]))
        return
    # Admin-only BOOST credit wizard, keyed by the authenticated admin ID.
    if is_admin(uid) and uid in admin_give_states:
        state = admin_give_states[uid]
        raw = (message.text or "").strip().replace(" ", "").replace(",", "")
        if state["stage"] == "user":
            if not raw.isdigit() or int(raw) <= 0:
                await message.answer("Введи корректный числовой Telegram ID пользователя.")
                return
            target_id = int(raw)
            target = await get_user(target_id)
            if not target:
                await message.answer("❌ Пользователь не найден в BOOSTORA. Проверь ID.")
                return
            state.update(stage="amount", user_id=target_id)
            await message.answer(
                f"👤 Пользователь: <code>{target_id}</code>\n"
                f"Текущий баланс: <b>{target['balance']:,} BOOST</b>\n\n"
                "Теперь отправь сумму для начисления (целое число от 1 до 1 000 000 000 000).",
                parse_mode="HTML")
            return
        if state["stage"] == "amount":
            if not raw.isdigit() or not 1 <= int(raw) <= 1_000_000_000_000:
                await message.answer("❌ Введи целую сумму от 1 до 1 000 000 000 000 BOOST.")
                return
            amount = int(raw)
            target_id = state["user_id"]
            target = await get_user(target_id)
            if not target:
                admin_give_states.pop(uid, None)
                await message.answer("❌ Пользователь больше не найден. Начни операцию заново.")
                return
            if target["balance"] + amount > 9_000_000_000_000_000:
                await message.answer("❌ Итоговый баланс превышает допустимый предел.")
                return
            state.update(stage="confirm", amount=amount)
            kb = InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="✅ Подтвердить начисление", callback_data="admin_give_confirm")],
                [InlineKeyboardButton(text="✖️ Отмена", callback_data="admin_give_cancel")],
            ])
            await message.answer(
                "🧾 <b>ПРОВЕРЬ НАЧИСЛЕНИЕ</b>\n\n"
                f"Пользователь: <code>{target_id}</code>\n"
                f"Текущий баланс: <b>{target['balance']:,} BOOST</b>\n"
                f"Начислить: <b>+{amount:,} BOOST</b>\n"
                f"После операции: <b>{target['balance'] + amount:,} BOOST</b>\n\n"
                "Подтверди операцию кнопкой ниже.",
                reply_markup=kb, parse_mode="HTML")
            return

    draft = await get_task_draft(message.from_user.id)
    if not draft:
        return
    stage = draft["stage"]
    if stage == "link":
        link = message.text.strip()
        if not re.fullmatch(r"https?://\S+", link) or len(link) > 500:
            await message.answer("Отправь корректную ссылку, начинающуюся с http:// или https://.")
            return
        if draft["kind"] in ("subscription", "group", "boost", "views"):
            try:
                await resolve_public_channel(bot, link)
            except (ValueError, PermissionError) as exc:
                await message.answer("❌ " + str(exc) + "\nПроверь ссылку и права администратора BOOSTORA.")
                return
            except Exception:
                log.exception("Could not validate task target")
                await message.answer("❌ Не удалось проверить объект Telegram. Убедись, что ссылка публичная и BOOSTORA — администратор.")
                return
        if draft["kind"] in ("views", "reaction") and not re.fullmatch(r"https?://(?:www\.)?t\.me/[A-Za-z0-9_]{5,}/\d+/?", link):
            await message.answer("Для этого задания нужна ссылка на конкретный пост: https://t.me/channel/123")
            return
        if draft["kind"] == "bot" and not re.fullmatch(r"https?://(?:www\.)?t\.me/[A-Za-z0-9_]{5,}(?:\?start=[A-Za-z0-9_-]+)?/?", link):
            await message.answer("Для задания боту нужна ссылка вида https://t.me/SomeBot?start=код")
            return
        async with db_connect() as db:
            if draft["kind"] == "reaction":
                await db.execute("UPDATE task_drafts SET link=?,stage='reaction_mode' WHERE user_id=?",
                                 (link, message.from_user.id))
            else:
                await db.execute("UPDATE task_drafts SET link=?,stage='reward' WHERE user_id=?",
                                 (link, message.from_user.id))
            await db.commit()
        if draft["kind"] == "reaction":
            await replace_or_send(
                message,
                "👍 <b>РЕЖИМ РЕАКЦИИ</b>\n\nВыбери режим:\n\n"
                "🎯 <b>Выбранная реакция</b> — отправь скриншот-образец нужной реакции. Его увидит каждый исполнитель.\n\n"
                "🎲 <b>Любая реакция</b> — исполнитель ставит любую реакцию. Скриншот результата всё равно обязателен.\n\n"
                "Награда начисляется после твоего одобрения скриншота.",
                reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                    [InlineKeyboardButton(text="🎯 Выбранная реакция", callback_data="tw_reaction_mode_selected")],
                    [InlineKeyboardButton(text="🎲 Любая реакция", callback_data="tw_reaction_mode_random")],
                    [InlineKeyboardButton(text="✖️ Отмена", callback_data="tw_cancel")]
                ]), parse_mode="HTML")
        else:
            await show_task_reward_picker(message, draft["kind"])
    elif stage == "reward_custom":
        raw = message.text.strip().replace(" ", "").replace(",", "")
        if not raw.isdigit() or not MIN_REWARD[draft["kind"]] <= int(raw) <= 10_000_000:
            await message.answer(f"Введи сумму от {MIN_REWARD[draft['kind']]:,} до 10 000 000 BOOST.")
            return
        async with db_connect() as db:
            await db.execute("UPDATE task_drafts SET reward=?,stage='quantity' WHERE user_id=?",
                             (int(raw), message.from_user.id))
            await db.commit()
        await show_task_quantity_picker(message, int(raw))
    elif stage == "quantity_custom":
        raw = message.text.strip()
        if not raw.isdigit() or not 1 <= int(raw) <= MAX_TASK_QUANTITY:
            await message.answer(f"Введи количество от 1 до {MAX_TASK_QUANTITY}.")
            return
        async with db_connect() as db:
            await db.execute("UPDATE task_drafts SET quantity=?,stage='confirm' WHERE user_id=?",
                             (int(raw), message.from_user.id))
            await db.commit()
        await show_task_confirmation(message, message.from_user.id)


@dp.callback_query(F.data == "tw_reaction_mode_selected")
async def task_reaction_mode_selected(callback: CallbackQuery):
    draft = await get_task_draft(callback.from_user.id)
    if not draft or draft["kind"] != "reaction" or draft["stage"] != "reaction_mode":
        await callback.answer("Шаг уже закрыт. Начни создание заново.", show_alert=True)
        return
    async with db_connect() as db:
        await db.execute("UPDATE task_drafts SET reaction_mode='selected',stage='reaction_sample' WHERE user_id=?", (callback.from_user.id,))
        await db.commit()
    await replace_or_send(callback.message, "📸 <b>ОБРАЗЕЦ РЕАКЦИИ</b>\n\nОтправь скриншот поста, на котором хорошо видна нужная реакция. Его увидит каждый исполнитель.")
    await callback.answer()


@dp.callback_query(F.data == "tw_reaction_mode_random")
async def task_reaction_mode_random(callback: CallbackQuery):
    draft = await get_task_draft(callback.from_user.id)
    if not draft or draft["kind"] != "reaction" or draft["stage"] != "reaction_mode":
        await callback.answer("Шаг уже закрыт. Начни создание заново.", show_alert=True)
        return
    async with db_connect() as db:
        await db.execute("UPDATE task_drafts SET reaction_mode='random',reaction_sample_file_id=NULL,stage='reward' WHERE user_id=?", (callback.from_user.id,))
        await db.commit()
    await show_task_reward_picker(callback.message, "reaction")
    await callback.answer("Выбран режим «Любая реакция».")


@dp.callback_query(F.data.startswith("tw_reward_"))
async def task_wizard_reward(callback: CallbackQuery):
    draft = await get_task_draft(callback.from_user.id)
    if not draft or draft["stage"] != "reward":
        await callback.answer("Этот шаг уже закрыт.", show_alert=True)
        return
    value = callback.data.removeprefix("tw_reward_")
    if value == "custom":
        async with db_connect() as db:
            await db.execute("UPDATE task_drafts SET stage='reward_custom' WHERE user_id=?",
                             (callback.from_user.id,))
            await db.commit()
        await replace_or_send(callback.message, f"Введи награду от {MIN_REWARD[draft['kind']]:,} BOOST.")
        await callback.answer()
        return
    reward = int(value)
    if not MIN_REWARD[draft["kind"]] <= reward <= 10_000_000:
        await callback.answer("Недопустимая сумма.", show_alert=True)
        return
    async with db_connect() as db:
        await db.execute("UPDATE task_drafts SET reward=?,stage='quantity' WHERE user_id=?",
                         (reward, callback.from_user.id))
        await db.commit()
    await show_task_quantity_picker(callback.message, reward)
    await callback.answer()


@dp.callback_query(F.data.startswith("tw_quantity_"))
async def task_wizard_quantity(callback: CallbackQuery):
    draft = await get_task_draft(callback.from_user.id)
    if not draft or draft["stage"] != "quantity":
        await callback.answer("Этот шаг уже закрыт.", show_alert=True)
        return
    value = callback.data.removeprefix("tw_quantity_")
    if value == "custom":
        async with db_connect() as db:
            await db.execute("UPDATE task_drafts SET stage='quantity_custom' WHERE user_id=?",
                             (callback.from_user.id,))
            await db.commit()
        await replace_or_send(callback.message, f"Введи количество от 1 до {MAX_TASK_QUANTITY}.")
        await callback.answer()
        return
    quantity = int(value)
    if not 1 <= quantity <= MAX_TASK_QUANTITY:
        await callback.answer("Недопустимое количество.", show_alert=True)
        return
    async with db_connect() as db:
        await db.execute("UPDATE task_drafts SET quantity=?,stage='confirm' WHERE user_id=?",
                         (quantity, callback.from_user.id))
        await db.commit()
    await show_task_confirmation(callback.message, callback.from_user.id)
    await callback.answer()


@dp.callback_query(F.data == "tw_edit_reward")
async def task_wizard_edit_reward(callback: CallbackQuery):
    draft = await get_task_draft(callback.from_user.id)
    if not draft:
        await callback.answer("Черновик не найден.", show_alert=True)
        return
    async with db_connect() as db:
        await db.execute("UPDATE task_drafts SET stage='reward' WHERE user_id=?", (callback.from_user.id,))
        await db.commit()
    await show_task_reward_picker(callback.message, draft["kind"])
    await callback.answer()


@dp.callback_query(F.data == "tw_edit_quantity")
async def task_wizard_edit_quantity(callback: CallbackQuery):
    draft = await get_task_draft(callback.from_user.id)
    if not draft or not draft["reward"]:
        await callback.answer("Черновик не найден.", show_alert=True)
        return
    async with db_connect() as db:
        await db.execute("UPDATE task_drafts SET stage='quantity' WHERE user_id=?", (callback.from_user.id,))
        await db.commit()
    await show_task_quantity_picker(callback.message, draft["reward"])
    await callback.answer()


@dp.callback_query(F.data == "tw_confirm")
async def task_wizard_confirm(callback: CallbackQuery):
    user_id = callback.from_user.id
    draft = await get_task_draft(user_id)
    if not draft or draft["stage"] != "confirm":
        await callback.answer("Черновик устарел. Начни заново.", show_alert=True)
        return
    if await is_banned(user_id):
        await callback.answer("Доступ ограничен.", show_alert=True)
        return
    budget = draft["reward"] * draft["quantity"]
    fee = math.ceil(budget * COMMISSION)
    total = budget + fee
    async with db_connect() as db:
        await db.execute("BEGIN IMMEDIATE")
        user = await (await db.execute("SELECT balance FROM users WHERE user_id=?", (user_id,))).fetchone()
        count = await (await db.execute(
            "SELECT COUNT(*) AS n FROM tasks WHERE owner_id=? AND status='active'", (user_id,))).fetchone()
        if not user or user["balance"] < total:
            await db.rollback()
            await callback.answer("Недостаточно BOOST. Пополни баланс.", show_alert=True)
            await show_task_confirmation(callback.message, user_id)
            return
        if count["n"] >= MAX_TASKS_PER_USER:
            await db.rollback()
            await callback.answer(f"Лимит: {MAX_TASKS_PER_USER} активных заданий.", show_alert=True)
            return
        await db.execute("UPDATE users SET balance=balance-? WHERE user_id=?", (budget, user_id))
        budget_id = await record_ledger(db, user_id, -budget, "task_budget", "Резерв наград нового задания")
        await db.execute("UPDATE users SET balance=balance-? WHERE user_id=?", (fee, user_id))
        fee_id = await record_ledger(db, user_id, -fee, "platform_fee", "Комиссия платформы 10%")
        cur = await db.execute("""INSERT INTO tasks
            (owner_id,kind,link,reward,quantity,remaining_budget,reaction_mode,reaction_sample_file_id)
            VALUES(?,?,?,?,?,?,?,?)""",
            (user_id,draft["kind"],draft["link"],draft["reward"],draft["quantity"],budget,
             draft["reaction_mode"] if draft["kind"] == "reaction" else None,
             draft["reaction_sample_file_id"] if draft["kind"] == "reaction" else None))
        task_id = cur.lastrowid
        await db.execute("UPDATE boost_ledger SET reference=? WHERE id IN (?,?)",
                         (f"task:{task_id}", budget_id, fee_id))
        await db.execute("DELETE FROM task_drafts WHERE user_id=?", (user_id,))
        await db.commit()
    await safe_edit(callback.message,
        f"🎉 <b>ЗАДАНИЕ #{task_id} СОЗДАНО!</b>\n\n"
        f"Награда: {draft['reward']:,} BOOST × {draft['quantity']}\n"
        f"Бюджет: {budget:,} BOOST\nКомиссия: {fee:,} BOOST\n"
        f"Остаток баланса: {user['balance']-total:,} BOOST.", back_keyboard())
    await callback.answer("Задание опубликовано!")


@dp.callback_query(F.data == "tw_cancel")
async def task_wizard_cancel(callback: CallbackQuery):
    async with db_connect() as db:
        await db.execute("DELETE FROM task_drafts WHERE user_id=?", (callback.from_user.id,))
        await db.commit()
    await safe_edit(callback.message, "Создание задания отменено.", main_keyboard())
    await callback.answer()


@dp.message(Command("task"))
async def create_task_handler(message: Message):
    if await is_banned(message.from_user.id):
        await message.answer("⛔ Доступ ограничен.")
        return
    parts = (message.text or "").split()
    if len(parts) != 5:
        await message.answer("Формат: /task reaction https://t.me/channel 750 10")
        return
    _, kind, link, reward_text, quantity_text = parts
    if kind not in MIN_REWARD:
        await message.answer("Тип: subscription, views, reaction, group, bot или boost.")
        return
    if not re.fullmatch(r"https?://\S+", link) or len(link) > 500:
        await message.answer("Укажи корректную ссылку http:// или https://.")
        return
    if kind in ("subscription", "group", "boost", "views", "reaction"):
        try:
            await resolve_public_channel(message.bot, link)
        except (ValueError, PermissionError) as exc:
            await message.answer("❌ " + str(exc))
            return
        except Exception:
            log.exception("Could not validate task target")
            await message.answer("❌ Не удалось проверить объект Telegram. Убедись, что ссылка публичная и BOOSTORA добавлен администратором.")
            return
    if kind in ("views", "reaction") and not re.fullmatch(r"https?://(?:www\.)?t\.me/[A-Za-z0-9_]{5,}/\d+/?", link):
        await message.answer("Для этого задания нужна ссылка на пост: https://t.me/channel/123")
        return
    if kind == "bot" and not re.fullmatch(r"https?://(?:www\.)?t\.me/[A-Za-z0-9_]{5,}(?:\?start=[A-Za-z0-9_-]+)?/?", link):
        await message.answer("Для задания боту нужна ссылка вида https://t.me/SomeBot?start=код")
        return
    if not reward_text.isdigit() or not quantity_text.isdigit():
        await message.answer("Награда и количество должны быть целыми числами.")
        return
    reward, quantity = int(reward_text), int(quantity_text)
    if reward < MIN_REWARD[kind] or reward > 10_000_000:
        await message.answer(f"Награда: от {MIN_REWARD[kind]} до 10 000 000 BOOST.")
        return
    if not 1 <= quantity <= MAX_TASK_QUANTITY:
        await message.answer(f"Количество: от 1 до {MAX_TASK_QUANTITY}.")
        return
    budget = reward * quantity
    fee = math.ceil(budget * COMMISSION)
    total = budget + fee
    async with db_connect() as db:
        await db.execute("BEGIN IMMEDIATE")
        user = await (await db.execute(
            "SELECT balance FROM users WHERE user_id=?", (message.from_user.id,))).fetchone()
        count = await (await db.execute(
            "SELECT COUNT(*) AS n FROM tasks WHERE owner_id=? AND status='active'",
            (message.from_user.id,))).fetchone()
        if not user or user["balance"] < total:
            await db.rollback()
            await message.answer(
                f"Недостаточно BOOST. Нужно {total:,} (награды {budget:,} + комиссия {fee:,}).")
            return
        if count["n"] >= MAX_TASKS_PER_USER:
            await db.rollback()
            await message.answer(f"Одновременно можно иметь не более {MAX_TASKS_PER_USER} активных заданий.")
            return
        await db.execute("UPDATE users SET balance=balance-? WHERE user_id=?",
                         (budget, message.from_user.id))
        budget_ledger_id = await record_ledger(
            db, message.from_user.id, -budget, "task_budget",
            "Резерв наград нового задания")
        await db.execute("UPDATE users SET balance=balance-? WHERE user_id=?",
                         (fee, message.from_user.id))
        fee_ledger_id = await record_ledger(
            db, message.from_user.id, -fee, "platform_fee",
            "Комиссия платформы 10%")
        cur = await db.execute("""INSERT INTO tasks
            (owner_id, kind, link, reward, quantity, remaining_budget)
            VALUES (?, ?, ?, ?, ?, ?)""",
            (message.from_user.id, kind, link, reward, quantity, budget))
        task_id = cur.lastrowid
        await db.execute("""UPDATE boost_ledger SET reference=?
            WHERE id IN (?, ?)""",
            (f"task:{task_id}", budget_ledger_id, fee_ledger_id))
        await db.commit()
    await message.answer(
        f"✅ <b>ЗАДАНИЕ #{task_id} СОЗДАНО</b>\nНаграда: {reward:,} BOOST\n"
        f"Количество: {quantity}\nКомиссия: {fee:,} BOOST.\nСредства зарезервированы.",
        parse_mode="HTML")


async def resolve_public_channel(bot: Bot, link: str):
    """Resolve a public t.me channel and ensure BOOSTORA can verify its members."""
    match = re.fullmatch(r"https?://(?:www\.)?t\.me/([A-Za-z0-9_]{5,})(?:/\d+)?/?", link.strip())
    if not match:
        raise ValueError("Для задания-подписки нужна публичная ссылка https://t.me/channel.")
    chat = await bot.get_chat("@" + match.group(1))
    me = await bot.get_me()
    bot_member = await bot.get_chat_member(chat.id, me.id)
    if bot_member.status != "administrator":
        raise PermissionError("Добавь BOOSTORA администратором канала, чтобы проверка подписки работала автоматически.")
    return chat


def task_owner_keyboard(task):
    actions = []
    if task["status"] == "active":
        actions.append([InlineKeyboardButton(text="⏸ Поставить на паузу", callback_data=f"task_owner_pause_{task['id']}")])
        actions.append([InlineKeyboardButton(text="🛑 Отменить и вернуть остаток", callback_data=f"task_owner_cancel_{task['id']}")])
    elif task["status"] == "paused":
        actions.append([InlineKeyboardButton(text="▶️ Возобновить", callback_data=f"task_owner_resume_{task['id']}")])
        actions.append([InlineKeyboardButton(text="🛑 Отменить и вернуть остаток", callback_data=f"task_owner_cancel_{task['id']}")])
    elif task["status"] in ("completed", "cancelled"):
        actions.append([InlineKeyboardButton(text="♻️ Восстановить как новое задание", callback_data=f"task_owner_repeat_{task['id']}")])
    actions += [
        [InlineKeyboardButton(text="🔄 Обновить", callback_data=f"task_owner_detail_{task['id']}")],
        [InlineKeyboardButton(text="⬅️ К моим заданиям", callback_data="task_owner_list")]
    ]
    return InlineKeyboardMarkup(inline_keyboard=actions)


@dp.callback_query(F.data == "task_owner_list")
async def task_owner_list_handler(callback: CallbackQuery):
    async with db_connect() as db:
        rows = await (await db.execute("""
            SELECT id,kind,link,reward,quantity,completed,remaining_budget,status,created_at
            FROM tasks WHERE owner_id=? ORDER BY id DESC LIMIT 15
        """, (callback.from_user.id,))).fetchall()
    if not rows:
        await safe_edit(callback.message, "📊 <b>МОИ ЗАДАНИЯ</b>\n\nУ тебя пока нет созданных заданий.", main_keyboard())
        await callback.answer()
        return
    labels = {"active":"🟢 активно","paused":"⏸ пауза","completed":"🏁 выполнено","cancelled":"✖️ отменено"}
    buttons = []
    for row in rows:
        kind = TASK_KIND_SHORT.get(row["kind"], "📌")
        buttons.append([InlineKeyboardButton(
            text=f"#{row['id']} {kind} · {row['completed']}/{row['quantity']} · {labels.get(row['status'], row['status'])}",
            callback_data=f"task_owner_detail_{row['id']}")])
    buttons += [[InlineKeyboardButton(text="➕ Создать задание", callback_data="create_help")],
                [InlineKeyboardButton(text="⬅️ Главное меню", callback_data="home")]]
    await safe_edit(callback.message,
        "📊 <b>МОИ ЗАДАНИЯ</b>\n\nВыбери задание, чтобы посмотреть статистику и управлять им.\n"
        "Показываю последние 15 заданий — включая завершённые и отменённые.",
        InlineKeyboardMarkup(inline_keyboard=buttons))
    await callback.answer()


@dp.callback_query(F.data.startswith("task_owner_detail_"))
async def task_owner_detail_handler(callback: CallbackQuery):
    try:
        task_id = int(callback.data.rsplit("_", 1)[1])
    except ValueError:
        await callback.answer("Некорректный номер.", show_alert=True)
        return
    async with db_connect() as db:
        task = await (await db.execute("""
            SELECT * FROM tasks WHERE id=? AND owner_id=?
        """, (task_id, callback.from_user.id))).fetchone()
        stats = await (await db.execute("""
            SELECT COUNT(*) AS total,
                   SUM(CASE WHEN status='claimed' THEN 1 ELSE 0 END) AS claimed,
                   SUM(CASE WHEN status='submitted' THEN 1 ELSE 0 END) AS submitted,
                   SUM(CASE WHEN status='approved' THEN 1 ELSE 0 END) AS approved,
                   SUM(CASE WHEN status='rejected' THEN 1 ELSE 0 END) AS rejected
            FROM claims WHERE task_id=?
        """, (task_id,))).fetchone()
    if not task:
        await callback.answer("Задание не найдено.", show_alert=True)
        return
    labels = {"active":"🟢 Активно","paused":"⏸ На паузе","completed":"🏁 Выполнено","cancelled":"✖️ Отменено"}
    kind = TASK_KIND_LABELS.get(task["kind"], task["kind"])
    await safe_edit(callback.message,
        f"📊 <b>ЗАДАНИЕ #{task_id}</b>\n\n"
        f"Статус: <b>{labels.get(task['status'], task['status'])}</b>\n"
        f"Тип: {kind}\nСсылка: {html.escape(task['link'])}\n"
        f"Награда: <b>{task['reward']:,} BOOST</b> за выполнение\n"
        f"Выполнено: <b>{task['completed']}/{task['quantity']}</b>\n"
        f"Остаток резерва: <b>{task['remaining_budget']:,} BOOST</b>\n\n"
        f"👥 Взяли: {stats['claimed'] or 0}\n"
        f"📩 Ожидают проверки: {stats['submitted'] or 0}\n"
        f"✅ Одобрено: {stats['approved'] or 0}\n"
        f"❌ Отклонено: {stats['rejected'] or 0}\n\n"
        "Комиссия за создание не возвращается. При отмене вернётся только неиспользованный резерв.",
        task_owner_keyboard(task))
    await callback.answer()


@dp.callback_query(F.data.startswith("task_owner_pause_"))
async def task_owner_pause_handler(callback: CallbackQuery):
    task_id = int(callback.data.rsplit("_", 1)[1])
    async with db_connect() as db:
        cur = await db.execute("""
            UPDATE tasks SET status='paused'
            WHERE id=? AND owner_id=? AND status='active'
        """, (task_id, callback.from_user.id))
        await db.commit()
    if not cur.rowcount:
        await callback.answer("Задание уже изменилось или недоступно.", show_alert=True)
        return
    await callback.answer("Задание поставлено на паузу.")
    await task_owner_detail_handler_from_id(callback, task_id)


async def task_owner_detail_handler_from_id(callback, task_id):
    async with db_connect() as db:
        task = await (await db.execute("SELECT * FROM tasks WHERE id=? AND owner_id=?",
                                       (task_id, callback.from_user.id))).fetchone()
        stats = await (await db.execute("""
            SELECT SUM(CASE WHEN status='claimed' THEN 1 ELSE 0 END) AS claimed,
                   SUM(CASE WHEN status='submitted' THEN 1 ELSE 0 END) AS submitted,
                   SUM(CASE WHEN status='approved' THEN 1 ELSE 0 END) AS approved,
                   SUM(CASE WHEN status='rejected' THEN 1 ELSE 0 END) AS rejected
            FROM claims WHERE task_id=?
        """, (task_id,))).fetchone()
    if not task:
        return
    labels = {"active":"🟢 Активно","paused":"⏸ На паузе","completed":"🏁 Выполнено","cancelled":"✖️ Отменено"}
    await safe_edit(callback.message,
        f"📊 <b>ЗАДАНИЕ #{task_id}</b>\n\nСтатус: <b>{labels.get(task['status'], task['status'])}</b>\n"
        f"Награда: {task['reward']:,} BOOST · прогресс {task['completed']}/{task['quantity']}\n"
        f"Остаток резерва: {task['remaining_budget']:,} BOOST\n"
        f"Взяли: {stats['claimed'] or 0} · ждут проверки: {stats['submitted'] or 0}\n"
        f"Одобрено: {stats['approved'] or 0} · отклонено: {stats['rejected'] or 0}",
        task_owner_keyboard(task))


@dp.callback_query(F.data.startswith("task_owner_resume_"))
async def task_owner_resume_handler(callback: CallbackQuery):
    task_id = int(callback.data.rsplit("_", 1)[1])
    async with db_connect() as db:
        await db.execute("BEGIN IMMEDIATE")
        task = await (await db.execute("""
            SELECT * FROM tasks WHERE id=? AND owner_id=? AND status='paused'
        """, (task_id, callback.from_user.id))).fetchone()
        if not task or task["remaining_budget"] < task["reward"] or task["completed"] >= task["quantity"]:
            await db.rollback()
            await callback.answer("Нельзя возобновить: резерв исчерпан или задание завершено.", show_alert=True)
            return
        await db.execute("UPDATE tasks SET status='active' WHERE id=?", (task_id,))
        await db.commit()
    await callback.answer("Задание снова опубликовано.")
    await task_owner_detail_handler_from_id(callback, task_id)


@dp.callback_query(F.data.startswith("task_owner_cancel_"))
async def task_owner_cancel_handler(callback: CallbackQuery):
    task_id = int(callback.data.rsplit("_", 1)[1])
    await safe_edit(callback.message,
        f"🛑 <b>ОТМЕНИТЬ ЗАДАНИЕ #{task_id}?</b>\n\n"
        "Задание исчезнет из каталога, все незавершённые заявки будут закрыты. "
        "Неиспользованный резерв вернётся на баланс. Комиссия за создание не возвращается.",
        InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="Да, отменить и вернуть остаток", callback_data=f"task_owner_cancel_yes_{task_id}")],
            [InlineKeyboardButton(text="⬅️ Назад", callback_data=f"task_owner_detail_{task_id}")]
        ]))
    await callback.answer()


@dp.callback_query(F.data.startswith("task_owner_cancel_yes_"))
async def task_owner_cancel_yes_handler(callback: CallbackQuery):
    task_id = int(callback.data.rsplit("_", 1)[1])
    async with db_connect() as db:
        await db.execute("BEGIN IMMEDIATE")
        task = await (await db.execute("""
            SELECT * FROM tasks WHERE id=? AND owner_id=? AND status IN ('active','paused')
        """, (task_id, callback.from_user.id))).fetchone()
        if not task:
            await db.rollback()
            await callback.answer("Задание уже отменено или недоступно.", show_alert=True)
            return
        refund = task["remaining_budget"]
        if refund:
            await db.execute("UPDATE users SET balance=balance+? WHERE user_id=?",
                             (refund, callback.from_user.id))
            await record_ledger(db, callback.from_user.id, refund, "task_refund",
                                f"Возврат остатка задания #{task_id}", f"task:{task_id}")
        await db.execute("UPDATE tasks SET status='cancelled',remaining_budget=0 WHERE id=?", (task_id,))
        await db.execute("""UPDATE claims SET status='cancelled'
            WHERE task_id=? AND status IN ('claimed','submitted')""", (task_id,))
        await db.commit()
    await callback.answer(f"Возвращено {refund:,} BOOST.")
    await task_owner_detail_handler_from_id(callback, task_id)


@dp.callback_query(F.data.startswith("task_owner_repeat_"))
async def task_owner_repeat_handler(callback: CallbackQuery):
    task_id = int(callback.data.rsplit("_", 1)[1])
    uid = callback.from_user.id
    async with db_connect() as db:
        await db.execute("BEGIN IMMEDIATE")
        old = await (await db.execute("""
            SELECT * FROM tasks WHERE id=? AND owner_id=? AND status IN ('completed','cancelled')
        """, (task_id, uid))).fetchone()
        if not old:
            await db.rollback()
            await callback.answer("Восстановить можно только завершённое или отменённое задание.", show_alert=True)
            return
        budget = old["reward"] * old["quantity"]
        fee = math.ceil(budget * COMMISSION)
        total = budget + fee
        user = await (await db.execute("SELECT balance FROM users WHERE user_id=?", (uid,))).fetchone()
        active = await (await db.execute(
            "SELECT COUNT(*) AS n FROM tasks WHERE owner_id=? AND status='active'", (uid,))).fetchone()
        if not user or user["balance"] < total:
            await db.rollback()
            await callback.answer(f"Нужно {total:,} BOOST с учётом комиссии.", show_alert=True)
            return
        if active["n"] >= MAX_TASKS_PER_USER:
            await db.rollback()
            await callback.answer("Достигнут лимит активных заданий.", show_alert=True)
            return
        await db.execute("UPDATE users SET balance=balance-? WHERE user_id=?", (budget, uid))
        ledger_budget = await record_ledger(db, uid, -budget, "task_budget", f"Повторный запуск задания #{task_id}")
        await db.execute("UPDATE users SET balance=balance-? WHERE user_id=?", (fee, uid))
        ledger_fee = await record_ledger(db, uid, -fee, "platform_fee", "Комиссия повторного запуска 10%")
        cur = await db.execute("""INSERT INTO tasks
            (owner_id,kind,link,reward,quantity,remaining_budget)
            VALUES(?,?,?,?,?,?)""",
            (uid, old["kind"], old["link"], old["reward"], old["quantity"], budget))
        new_id = cur.lastrowid
        await db.execute("UPDATE boost_ledger SET reference=? WHERE id IN (?,?)",
                         (f"task:{new_id}", ledger_budget, ledger_fee))
        await db.commit()
    await callback.answer("Новое задание опубликовано.")
    await safe_edit(callback.message,
        f"♻️ <b>ЗАДАНИЕ #{new_id} ВОССТАНОВЛЕНО</b>\n\n"
        f"Резерв: {budget:,} BOOST · комиссия: {fee:,} BOOST.\n"
        f"Остаток баланса: {user['balance']-total:,} BOOST.",
        InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="📊 Открыть новое задание", callback_data=f"task_owner_detail_{new_id}")],
            [InlineKeyboardButton(text="⬅️ Мои задания", callback_data="task_owner_list")]
        ]))


@dp.callback_query(F.data == "tasks")
async def tasks_handler(callback: CallbackQuery):
    rows = [
        [InlineKeyboardButton(text="➕ Подписки", callback_data="tasks_kind_subscription"),
         InlineKeyboardButton(text="👁 Просмотры", callback_data="tasks_kind_views")],
        [InlineKeyboardButton(text="👍 Реакции", callback_data="tasks_kind_reaction"),
         InlineKeyboardButton(text="👥 Группы", callback_data="tasks_kind_group")],
        [InlineKeyboardButton(text="🤖 Боты", callback_data="tasks_kind_bot"),
         InlineKeyboardButton(text="🚀 Boost", callback_data="tasks_kind_boost")],
        [InlineKeyboardButton(text="📋 Все задания", callback_data="tasks_kind_all")],
        [InlineKeyboardButton(text="⬅️ Главное меню", callback_data="home")]
    ]
    await safe_edit(callback.message, "📋 <b>КАТЕГОРИИ ЗАДАНИЙ</b>\n\nВыбери тип, который хочешь выполнить.", InlineKeyboardMarkup(inline_keyboard=rows))
    await callback.answer()


@dp.callback_query(F.data.startswith("tasks_kind_"))
async def tasks_kind_handler(callback: CallbackQuery):
    kind = callback.data.removeprefix("tasks_kind_")
    if kind not in (*MIN_REWARD.keys(), "all"):
        await callback.answer("Неизвестная категория.", show_alert=True)
        return
    where = "t.status='active' AND t.completed<t.quantity"
    params = ()
    if kind != "all":
        where += " AND t.kind=?"
        params = (kind,)
    async with db_connect() as db:
        tasks = await (await db.execute(f"""SELECT t.*,
            (SELECT COUNT(*) FROM claims c WHERE c.task_id=t.id AND c.status IN ('claimed','submitted')) AS pending
            FROM tasks t WHERE {where} ORDER BY t.id DESC LIMIT 20""", params)).fetchall()
    rows = []
    for task in tasks:
        free = max(0, task["quantity"] - task["completed"] - task["pending"])
        if free and task["owner_id"] != callback.from_user.id:
            rows.append([InlineKeyboardButton(
                text=f"#{task['id']} {TASK_KIND_SHORT.get(task['kind'],'📌')} · {task['reward']:,} BOOST · мест {free}",
                callback_data=f"task_open_{task['id']}")])
    if not rows:
        await safe_edit(callback.message, f"📋 В категории «{TASK_KIND_LABELS.get(kind, 'Все задания')}» пока нет свободных заданий.",
                        InlineKeyboardMarkup(inline_keyboard=[
                            [InlineKeyboardButton(text="⬅️ Категории", callback_data="tasks")]]))
    else:
        rows.append([
            InlineKeyboardButton(text="⭐ По награде", callback_data=f"tasks_order_{kind}_reward"),
            InlineKeyboardButton(text="🕒 Сначала новые", callback_data=f"tasks_order_{kind}_new")
        ])
        rows.append([InlineKeyboardButton(text="⬅️ Категории", callback_data="tasks")])
        await safe_edit(callback.message, f"📋 <b>{TASK_KIND_LABELS.get(kind, 'ВСЕ ЗАДАНИЯ').upper()}</b>\n\nВыбери задание. Можно изменить сортировку:",
                        InlineKeyboardMarkup(inline_keyboard=rows))
    await callback.answer()


@dp.callback_query(F.data.startswith("tasks_order_"))
async def tasks_order_handler(callback: CallbackQuery):
    parts = callback.data.removeprefix("tasks_order_").rsplit("_", 1)
    if len(parts) != 2:
        await callback.answer("Некорректная сортировка.", show_alert=True)
        return
    kind, order = parts
    if kind not in (*MIN_REWARD.keys(), "all") or order not in ("new", "reward"):
        await callback.answer("Некорректная сортировка.", show_alert=True)
        return
    where = "t.status='active' AND t.completed<t.quantity"
    params = ()
    if kind != "all":
        where += " AND t.kind=?"
        params = (kind,)
    order_sql = "t.reward DESC, t.id DESC" if order == "reward" else "t.id DESC"
    async with db_connect() as db:
        tasks = await (await db.execute(f"""SELECT t.*,
            (SELECT COUNT(*) FROM claims c WHERE c.task_id=t.id AND c.status IN ('claimed','submitted')) AS pending
            FROM tasks t WHERE {where} ORDER BY {order_sql} LIMIT 20""", params)).fetchall()
    rows = []
    for task in tasks:
        free = max(0, task["quantity"] - task["completed"] - task["pending"])
        if free and task["owner_id"] != callback.from_user.id:
            rows.append([InlineKeyboardButton(
                text=f"#{task['id']} {TASK_KIND_SHORT.get(task['kind'], '📌')} · {task['reward']:,} BOOST · мест {free}",
                callback_data=f"task_open_{task['id']}")])
    if rows:
        rows.append([
            InlineKeyboardButton(text="⭐ По награде", callback_data=f"tasks_order_{kind}_reward"),
            InlineKeyboardButton(text="🕒 Сначала новые", callback_data=f"tasks_order_{kind}_new")
        ])
        rows.append([InlineKeyboardButton(text="⬅️ Категории", callback_data="tasks")])
        title = TASK_KIND_LABELS.get(kind, "Все задания")
        sort_label = "по награде" if order == "reward" else "сначала новые"
        await safe_edit(callback.message, f"📋 <b>{html.escape(title)}</b> · {sort_label}\n\nВыбери задание:",
                        InlineKeyboardMarkup(inline_keyboard=rows))
    else:
        await safe_edit(callback.message, "📋 Подходящих заданий пока нет.",
                        InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="⬅️ Категории", callback_data="tasks")]]))
    await callback.answer()


@dp.callback_query(F.data.startswith("task_open_"))
async def task_open_handler(callback: CallbackQuery):
    try:
        task_id = int(callback.data.rsplit("_", 1)[1])
    except ValueError:
        await callback.answer("Некорректное задание.", show_alert=True)
        return
    async with db_connect() as db:
        task = await (await db.execute("""SELECT * FROM tasks
            WHERE id=? AND status='active' AND completed<quantity""", (task_id,))).fetchone()
        pending = await (await db.execute(
            "SELECT COUNT(*) AS n FROM claims WHERE task_id=? AND status IN ('claimed','submitted')",
            (task_id,))).fetchone()
    if not task or task["owner_id"] == callback.from_user.id or task["quantity"] - task["completed"] - pending["n"] <= 0:
        await callback.answer("Задание больше недоступно.", show_alert=True)
        return
    kind_text = TASK_KIND_LABELS.get(task["kind"], task["kind"])
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="▶️ Взять задание", callback_data=f"claim_{task_id}")],
        [InlineKeyboardButton(text="🔗 Открыть публикацию", url=task["link"])],
        [InlineKeyboardButton(text="⬅️ К списку заданий", callback_data="tasks")]
    ])
    await safe_edit(
        callback.message,
        f"📌 <b>ЗАДАНИЕ #{task_id}</b>\n\n"
        f"Действие: <b>{kind_text}</b>\n"
        f"Награда: <b>{task['reward']:,} BOOST</b>\n"
        f"Свободно: {task['quantity'] - task['completed'] - pending['n']}\n\n"
        "Нажми «Взять задание», затем следуй инструкции.",
        kb)
    await callback.answer()


@dp.callback_query(F.data.startswith("claim_"))
async def claim_handler(callback: CallbackQuery, bot: Bot):
    try:
        task_id = int(callback.data.split("_", 1)[1])
    except ValueError:
        await callback.answer("Некорректное задание.", show_alert=True)
        return
    user_id = callback.from_user.id
    if await is_banned(user_id):
        await callback.answer("Доступ ограничен.", show_alert=True)
        return
    async with db_connect() as db:
        await db.execute("BEGIN IMMEDIATE")
        task = await (await db.execute(
            "SELECT * FROM tasks WHERE id=? AND status='active'", (task_id,))).fetchone()
        if not task or task["owner_id"] == user_id:
            await db.rollback()
            await callback.answer("Задание недоступно.", show_alert=True)
            return
        pending = await (await db.execute(
            "SELECT COUNT(*) AS n FROM claims WHERE task_id=? AND status IN ('claimed','submitted')",
            (task_id,))).fetchone()
        if task["completed"] + pending["n"] >= task["quantity"]:
            await db.rollback()
            await callback.answer("Свободных мест больше нет.", show_alert=True)
            return
        existing = await (await db.execute(
            "SELECT id,status FROM claims WHERE task_id=? AND worker_id=?", (task_id, user_id)
        )).fetchone()
        if existing:
            if existing["status"] in ("claimed", "submitted", "approved"):
                await db.rollback()
                await callback.answer("Ты уже участвуешь в этом задании или оно засчитано.", show_alert=True)
                return
            await db.execute(
                "UPDATE claims SET status='claimed',proof=NULL,reviewed_at=NULL WHERE id=?",
                (existing["id"],))
        else:
            await db.execute("INSERT INTO claims(task_id, worker_id) VALUES (?, ?)", (task_id, user_id))
        await db.commit()
    if task["kind"] == "subscription":
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="📢 Открыть канал", url=task["link"])],
            [InlineKeyboardButton(text="✅ Проверить подписку", callback_data=f"task_sub_verify_{task_id}")],
            [InlineKeyboardButton(text="✖️ Отказаться", callback_data=f"task_claim_cancel_{task_id}")]
        ])
        await safe_edit(callback.message,
            f"➕ <b>ЗАДАНИЕ #{task_id} · ПОДПИСКА</b>\n\n1. Подпишись на канал.\n2. Нажми проверку.\n"
            "BOOSTORA автоматически проверит членство через Telegram.", kb)
    elif task["kind"] in ("group", "boost"):
        verify_prefix = "task_group_verify" if task["kind"] == "group" else "task_boost_verify"
        action = "вступи в группу" if task["kind"] == "group" else "установи Boost этому чату"
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🔗 Открыть Telegram", url=task["link"])],
            [InlineKeyboardButton(text="✅ Проверить автоматически", callback_data=f"{verify_prefix}_{task_id}")],
            [InlineKeyboardButton(text="✖️ Отказаться", callback_data=f"task_claim_cancel_{task_id}")]
        ])
        await safe_edit(callback.message,
            f"📌 <b>ЗАДАНИЕ #{task_id}</b>\n\n1. Открой ссылку и {action}.\n2. Вернись сюда и нажми проверку.\n"
            "Проверка выполняется средствами Telegram, скриншот не нужен.", kb)
    elif task["kind"] == "reaction":
        mode = task["reaction_mode"] or "legacy_auto"
        if mode == "selected" and task["reaction_sample_file_id"]:
            try:
                await bot.send_photo(user_id, task["reaction_sample_file_id"],
                    caption=f"🎯 <b>Образец реакции для задания #{task_id}</b>\nПоставь именно такую реакцию на публикацию.", parse_mode="HTML")
            except Exception:
                log.exception("Could not send reaction sample task_id=%s", task_id)
                async with db_connect() as db:
                    await db.execute("UPDATE claims SET status='cancelled' WHERE task_id=? AND worker_id=? AND status='claimed'", (task_id, user_id))
                    await db.commit()
                await callback.answer("Не удалось отправить образец. Попробуй позже.", show_alert=True)
                return
        reaction_instruction = ("Поставь на публикацию любую реакцию на свой выбор." if mode == "random"
            else "Поставь именно ту реакцию, которая показана на образце выше." if mode == "selected"
            else "Поставь реакцию 👍 на публикацию.")
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🔗 Открыть публикацию", url=task["link"])],
            [InlineKeyboardButton(text="✖️ Отказаться", callback_data=f"task_claim_cancel_{task_id}")]
        ])
        await safe_edit(callback.message,
            f"👍 <b>ЗАДАНИЕ #{task_id} · РЕАКЦИЯ</b>\n\n"
            f"1. {reaction_instruction}\n"
            "2. Сделай скриншот, чтобы были видны публикация и установленная реакция.\n"
            f"3. Отправь скриншот сюда как фото с подписью #{task_id}.\n\n"
            "Награда будет начислена после проверки заказчиком.", kb)
    elif task["kind"] == "views":
        try:
            match = re.fullmatch(r"https?://(?:www\.)?t\.me/([A-Za-z0-9_]{5,})/(\d+)/?", task["link"])
            if not match:
                raise ValueError("Некорректная ссылка на пост.")
            source = await bot.get_chat("@" + match.group(1))
            await bot.copy_message(user_id, source.id, int(match.group(2)))
        except Exception:
            log.exception("Could not copy view task post task_id=%s", task_id)
            async with db_connect() as db:
                await db.execute("UPDATE claims SET status='cancelled' WHERE task_id=? AND worker_id=? AND status='claimed'",
                                 (task_id, user_id))
                await db.commit()
            await callback.answer("Не удалось отправить публикацию. Задание не засчитано.", show_alert=True)
            return
        sent_at = int(time.time())
        async with db_connect() as db:
            await db.execute("UPDATE claims SET proof=? WHERE task_id=? AND worker_id=? AND status='claimed'",
                             (f"view_sent:{sent_at}", task_id, user_id))
            await db.commit()
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="✅ Я посмотрел(а), продолжить", callback_data=f"task_view_done_{task_id}")],
            [InlineKeyboardButton(text="✖️ Отказаться", callback_data=f"task_claim_cancel_{task_id}")]
        ])
        await safe_edit(callback.message,
            f"👁 <b>ЗАДАНИЕ #{task_id} · ПРОСМОТР</b>\n\nПубликация отправлена отдельным сообщением выше. "
            "Ознакомься с ней и подтверди выполнение.\n\n"
            "Важно: Telegram не сообщает боту отметку о прочтении. Это подтверждение пользователя, а не техническая проверка чтения.", kb)
    else:
        is_bot_task = task["kind"] == "bot"
        title = "🤖 ЗАПУСК БОТА" if is_bot_task else "👍 РЕАКЦИЯ"
        instruction = ("1. Открой стороннего бота и нажми Start.\n2. Пройди капчу/проверки, если появятся.\n"
                       "3. Отправь сюда скриншот результата как фото; владелец задания проверит его."
                       if is_bot_task else
                       "1. Открой публикацию и поставь реакцию.\n2. Отправь сюда скриншот как фото; владелец задания проверит его.")
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🔗 Открыть ссылку", url=task["link"])],
            [InlineKeyboardButton(text="✖️ Отказаться", callback_data=f"task_claim_cancel_{task_id}")]
        ])
        await safe_edit(callback.message,
            f"{title} <b>· ЗАДАНИЕ #{task_id}</b>\n\n{instruction}\n\n"
            f"Добавь номер <code>#{task_id}</code> в подпись к фото.", kb)
    await callback.answer("Задание принято!")


@dp.callback_query(F.data.startswith("task_claim_cancel_"))
async def task_claim_cancel_handler(callback: CallbackQuery):
    try:
        task_id = int(callback.data.rsplit("_", 1)[1])
    except ValueError:
        await callback.answer("Некорректное задание.", show_alert=True)
        return
    async with db_connect() as db:
        await db.execute("UPDATE claims SET status='cancelled' WHERE task_id=? AND worker_id=? AND status='claimed'",
                         (task_id, callback.from_user.id))
        await db.commit()
    await safe_edit(callback.message, "Задание отменено. Можешь выбрать другое.", back_keyboard())
    await callback.answer("Отменено.")


@dp.callback_query(F.data.startswith("task_sub_verify_"))
@dp.callback_query(F.data.startswith("task_group_verify_"))
@dp.callback_query(F.data.startswith("task_boost_verify_"))
async def task_subscription_verify_handler(callback: CallbackQuery, bot: Bot):
    try:
        task_id = int(callback.data.rsplit("_", 1)[1])
    except ValueError:
        await callback.answer("Некорректное задание.", show_alert=True)
        return
    uid = callback.from_user.id
    referral_notifications = []
    async with db_connect() as db:
        await db.execute("BEGIN IMMEDIATE")
        task = await (await db.execute(
            "SELECT * FROM tasks WHERE id=? AND status='active'", (task_id,))).fetchone()
        claim = await (await db.execute(
            "SELECT id FROM claims WHERE task_id=? AND worker_id=? AND status='claimed'",
            (task_id, uid))).fetchone()
        expected_kind = ("group" if callback.data.startswith("task_group_verify_")
                         else "boost" if callback.data.startswith("task_boost_verify_")
                         else "subscription")
        if not task or task["kind"] != expected_kind or not claim:
            await db.rollback()
            await callback.answer("Активное задание не найдено.", show_alert=True)
            return
        try:
            chat = await resolve_public_channel(bot, task["link"])
            if expected_kind == "boost":
                user_boosts = await bot.get_user_chat_boosts(chat.id, uid)
                active_boosts = getattr(user_boosts, "boosts", []) or []
                if not active_boosts:
                    await db.rollback()
                    await callback.answer("Telegram пока не показывает твой активный Boost для этого чата.", show_alert=True)
                    return
                member = None
            else:
                member = await bot.get_chat_member(chat.id, uid)
        except PermissionError:
            await db.rollback()
            await callback.answer("Владелец задания должен добавить BOOSTORA администратором канала или группы.", show_alert=True)
            return
        except ValueError as exc:
            await db.rollback()
            await callback.answer(str(exc), show_alert=True)
            return
        except Exception:
            await db.rollback()
            log.exception("Subscription verification failed for task_id=%s", task_id)
            await callback.answer("Не удалось проверить подписку. Попробуй позже.", show_alert=True)
            return
        is_member = (True if expected_kind == "boost" else
            member.status in ("member", "administrator", "creator") or
            (member.status == "restricted" and bool(getattr(member, "is_member", False))))
        if not is_member:
            await db.rollback()
            await callback.answer("Условие пока не найдено. Выполни действие и повтори проверку.", show_alert=True)
            return
        if task["completed"] >= task["quantity"] or task["remaining_budget"] < task["reward"]:
            await db.rollback()
            await callback.answer("Задание уже завершено.", show_alert=True)
            return
        worker = await (await db.execute("SELECT banned FROM users WHERE user_id=?", (uid,))).fetchone()
        if not worker or worker["banned"]:
            await db.rollback()
            await callback.answer("Доступ ограничен.", show_alert=True)
            return
        await db.execute("UPDATE users SET balance=balance+? WHERE user_id=?", (task["reward"], uid))
        earning_ref = f"claim:{claim['id']}"
        await record_ledger(db, uid, task["reward"], "task_reward",
                            f"Награда за подписку по заданию #{task_id}", earning_ref)
        partner_commission = await apply_referral_partner_commission(
            db, uid, task["reward"], earning_ref
        )
        if partner_commission:
            referral_notifications.append((
                partner_commission[0], partner_commission[1],
                f"💸 Партнёрская комиссия 5% за активность друга {uid}"
            ))
        completed = task["completed"] + 1
        remaining = task["remaining_budget"] - task["reward"]
        status = "completed" if completed >= task["quantity"] else "active"
        await db.execute("UPDATE tasks SET completed=?,remaining_budget=?,status=? WHERE id=?",
                         (completed, remaining, status, task_id))
        await db.execute("UPDATE claims SET status='approved',reviewed_at=CURRENT_TIMESTAMP WHERE id=?",
                         (claim["id"],))
        referral_notifications.extend(await mark_user_first_task(db, uid))
        await db.commit()
    for recipient_id, amount, reason in referral_notifications:
        try:
            notification_text = (
                f"{reason}! Начислено <b>+{amount:,} BOOST</b>."
                if amount else f"{reason}."
            )
            await bot.send_message(recipient_id, notification_text, parse_mode="HTML")
        except Exception:
            log.info("Growth reward notification could not be delivered")
    await safe_edit(callback.message,
        f"✅ <b>{'BOOST ПОДТВЕРЖДЁН' if expected_kind == 'boost' else 'ВСТУПЛЕНИЕ ПОДТВЕРЖДЕНО' if expected_kind == 'group' else 'ПОДПИСКА ПОДТВЕРЖДЕНА'}</b>\n\nНачислено: <b>+{task['reward']:,} BOOST</b>",
        InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="⬅️ К заданиям", callback_data="tasks")]]))
    await callback.answer("Подписка подтверждена!")


@dp.callback_query(F.data.startswith("task_view_done_"))
async def task_view_done_handler(callback: CallbackQuery, bot: Bot):
    try:
        task_id = int(callback.data.rsplit("_", 1)[1])
    except ValueError:
        await callback.answer("Некорректное задание.", show_alert=True)
        return
    uid = callback.from_user.id
    notifications = []
    async with db_connect() as db:
        await db.execute("BEGIN IMMEDIATE")
        task = await (await db.execute("SELECT * FROM tasks WHERE id=? AND status='active'", (task_id,))).fetchone()
        claim = await (await db.execute(
            "SELECT * FROM claims WHERE task_id=? AND worker_id=? AND status='claimed'",
            (task_id, uid))).fetchone()
        if not task or task["kind"] != "views" or not claim or not (claim["proof"] or "").startswith("view_sent:"):
            await db.rollback()
            await callback.answer("Задание не найдено или уже обработано.", show_alert=True)
            return
        try:
            sent_at = int(claim["proof"].split(":", 1)[1])
        except (ValueError, IndexError):
            await db.rollback()
            await callback.answer("Не удалось подтвердить отправку публикации.", show_alert=True)
            return
        if int(time.time()) - sent_at < 5:
            await db.rollback()
            await callback.answer("Открой публикацию и ознакомься с ней, затем повтори через несколько секунд.", show_alert=True)
            return
        if task["completed"] >= task["quantity"] or task["remaining_budget"] < task["reward"]:
            await db.rollback()
            await callback.answer("Задание уже завершено.", show_alert=True)
            return
        worker = await (await db.execute("SELECT banned FROM users WHERE user_id=?", (uid,))).fetchone()
        if not worker or worker["banned"]:
            await db.rollback()
            await callback.answer("Доступ ограничен.", show_alert=True)
            return
        await db.execute("UPDATE users SET balance=balance+? WHERE user_id=?", (task["reward"], uid))
        earning_ref = f"claim:{claim['id']}"
        await record_ledger(db, uid, task["reward"], "task_reward", f"Награда за просмотр задания #{task_id}", earning_ref)
        partner = await apply_referral_partner_commission(db, uid, task["reward"], earning_ref)
        if partner:
            notifications.append((partner[0], partner[1], f"💸 Партнёрская комиссия 5% за активность друга {uid}"))
        await award_xp(db, uid, max(10, min(100, task["reward"]//100)), "task_approved")
        completed = task["completed"] + 1
        remaining = task["remaining_budget"] - task["reward"]
        status = "completed" if completed >= task["quantity"] else "active"
        await db.execute("UPDATE tasks SET completed=?,remaining_budget=?,status=? WHERE id=?",
                         (completed, remaining, status, task_id))
        await db.execute("UPDATE claims SET status='approved',reviewed_at=CURRENT_TIMESTAMP WHERE id=?", (claim["id"],))
        notifications.extend(await mark_user_first_task(db, uid))
        await db.commit()
    for recipient_id, amount, reason in notifications:
        try:
            await bot.send_message(recipient_id, reason + (f"! Начислено <b>+{amount:,} BOOST</b>." if amount else "."),
                                   parse_mode="HTML")
        except Exception:
            log.info("View task reward notification could not be delivered")
    await safe_edit(callback.message,
        f"✅ <b>ЗАДАНИЕ ВЫПОЛНЕНО</b>\n\nНачислено: <b>+{task['reward']:,} BOOST</b>",
        InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="➡️ Следующее задание", callback_data="tasks")]]))
    await callback.answer("Начислено!")


@dp.message_reaction()
async def reaction_update_handler(event: MessageReactionUpdated, bot: Bot):
    user = getattr(event, "user", None)
    if not user:
        return
    uid = user.id
    if not any(getattr(reaction, "emoji", None) == "👍" for reaction in (event.new_reaction or [])):
        return
    notifications = []
    matched = None
    async with db_connect() as db:
        tasks = await (await db.execute(
            "SELECT * FROM tasks WHERE kind='reaction' AND reaction_mode='legacy_auto' AND status='active' AND completed<quantity"
        )).fetchall()
        for task in tasks:
            match = re.fullmatch(r"https?://(?:www\.)?t\.me/([A-Za-z0-9_]{5,})/(\d+)/?", task["link"])
            if not match or int(match.group(2)) != event.message_id:
                continue
            try:
                chat = await bot.get_chat("@" + match.group(1))
            except Exception:
                continue
            if chat.id == event.chat.id:
                matched = task
                break
    if not matched or await is_banned(uid):
        return
    async with db_connect() as db:
        await db.execute("BEGIN IMMEDIATE")
        task = await (await db.execute(
            "SELECT * FROM tasks WHERE id=? AND status='active'", (matched["id"],)
        )).fetchone()
        claim = await (await db.execute(
            "SELECT * FROM claims WHERE task_id=? AND worker_id=? AND status='claimed'",
            (matched["id"], uid)
        )).fetchone()
        if not task or not claim or task["completed"] >= task["quantity"] or task["remaining_budget"] < task["reward"]:
            await db.rollback()
            return
        worker = await (await db.execute("SELECT banned FROM users WHERE user_id=?", (uid,))).fetchone()
        if not worker or worker["banned"]:
            await db.rollback()
            return
        await db.execute("UPDATE users SET balance=balance+? WHERE user_id=?", (task["reward"], uid))
        earning_ref = f"claim:{claim['id']}"
        await record_ledger(db, uid, task["reward"], "task_reward",
                            f"Награда за реакцию 👍 по заданию #{task['id']}", earning_ref)
        partner = await apply_referral_partner_commission(db, uid, task["reward"], earning_ref)
        if partner:
            notifications.append((partner[0], partner[1], f"💸 Партнёрская комиссия 5% за активность друга {uid}"))
        await award_xp(db, uid, max(10, min(100, task["reward"]//100)), "task_approved")
        completed = task["completed"] + 1
        remaining = task["remaining_budget"] - task["reward"]
        status = "completed" if completed >= task["quantity"] else "active"
        await db.execute("UPDATE tasks SET completed=?,remaining_budget=?,status=? WHERE id=?",
                         (completed, remaining, status, task["id"]))
        await db.execute("UPDATE claims SET status='approved',reviewed_at=CURRENT_TIMESTAMP WHERE id=?",
                         (claim["id"],))
        notifications.extend(await mark_user_first_task(db, uid))
        await db.commit()
    for recipient_id, amount, reason in notifications:
        try:
            await bot.send_message(recipient_id, reason + (f"! Начислено <b>+{amount:,} BOOST</b>." if amount else "."),
                                   parse_mode="HTML")
        except Exception:
            log.info("Reaction task reward notification could not be delivered")
    try:
        await bot.send_message(uid,
            f"✅ Реакция 👍 подтверждена автоматически! Начислено <b>+{task['reward']:,} BOOST</b>.",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="➡️ Следующее задание", callback_data="tasks")]]))
    except Exception:
        log.info("Reaction task completion notification could not be delivered")


@dp.message(Command("proof"))
async def proof_handler(message: Message):
    await message.answer(
        "📸 Для любого задания на реакцию (выбранной или любой) и запуска стороннего бота обязательно отправь скриншот как фото в этот чат. "
        "Укажи номер задания в подписи, например #123. Подписки, группы и Boost проверяются автоматически.")


@dp.message(F.photo)
async def reaction_photo_proof_handler(message: Message, bot: Bot):
    uid = message.from_user.id
    if await is_banned(uid):
        await message.answer("⛔ Доступ ограничен.")
        return
    draft = await get_task_draft(uid)
    if draft and draft["kind"] == "reaction" and draft["stage"] == "reaction_sample":
        photo_id = message.photo[-1].file_id
        async with db_connect() as db:
            await db.execute("UPDATE task_drafts SET reaction_sample_file_id=?,stage='reward' WHERE user_id=? AND stage='reaction_sample'", (photo_id, uid))
            await db.commit()
        await message.answer("✅ <b>Образец сохранён!</b> Он будет показан исполнителям. Теперь выбери награду.", parse_mode="HTML")
        await show_task_reward_picker(message, "reaction")
        return
    caption = (message.caption or "").strip()
    match = re.search(r"#?(\d+)", caption)
    task_id = int(match.group(1)) if match else None
    async with db_connect() as db:
        if task_id is not None:
            rows = await (await db.execute("""SELECT c.id,c.task_id,t.owner_id,t.reward,t.kind
                FROM claims c JOIN tasks t ON t.id=c.task_id
                WHERE c.task_id=? AND c.worker_id=? AND c.status='claimed'
                AND t.kind IN ('reaction','bot') AND t.status='active'""", (task_id, uid))).fetchall()
        else:
            rows = await (await db.execute("""SELECT c.id,c.task_id,t.owner_id,t.reward,t.kind
                FROM claims c JOIN tasks t ON t.id=c.task_id
                WHERE c.worker_id=? AND c.status='claimed'
                AND t.kind IN ('reaction','bot') AND t.status='active'
                ORDER BY c.id DESC""", (uid,))).fetchall()
        if len(rows) != 1:
            if not rows:
                await message.answer("Не нашёл активное задание на реакцию или запуск бота. Сначала возьми задание в каталоге.")
            else:
                await message.answer("У тебя несколько заданий на подтверждение. Добавь номер задания в подпись к скриншоту, например #123.")
            return
        claim = rows[0]
        photo_id = message.photo[-1].file_id
        proof = "photo:" + photo_id + (("\n" + caption) if caption else "")
        await db.execute("UPDATE claims SET status='submitted',proof=? WHERE id=?",
                         (proof, claim["id"]))
        await db.commit()
    kb = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="✅ Одобрить", callback_data=f"approve_{claim['task_id']}_{uid}"),
        InlineKeyboardButton(text="❌ Отклонить", callback_data=f"reject_{claim['task_id']}_{uid}")
    ]])
    try:
        await bot.send_photo(
            chat_id=claim["owner_id"], photo=photo_id,
            caption=f"📩 <b>Доказательство задания #{claim['task_id']}</b>\n"
                    f"Тип: {'запуск бота' if claim['kind'] == 'bot' else 'реакция'}\n"
                    f"Исполнитель: <code>{uid}</code>\n"
                    "Проверь скриншот и выбери решение.",
            reply_markup=kb, parse_mode="HTML")
        await message.answer("📨 Скриншот отправлен заказчику на проверку. После его одобрения BOOST будут начислены.")
    except TelegramForbiddenError:
        await message.answer("⚠️ Скриншот сохранён, но владелец задания не может получить сообщение. Попроси его открыть бота и повтори позже.")
    except Exception:
        log.exception("Failed to forward reaction proof claim_id=%s", claim["id"])
        await message.answer("⚠️ Скриншот сохранён, но не удалось уведомить владельца.")




async def review_claim(callback: CallbackQuery, bot: Bot, approve: bool):
    try:
        _, task_s, worker_s = callback.data.split("_")
        task_id, worker_id = int(task_s), int(worker_s)
    except (ValueError, TypeError):
        await callback.answer("Некорректный запрос.", show_alert=True)
        return
    async with db_connect() as db:
        await db.execute("BEGIN IMMEDIATE")
        task = await (await db.execute("SELECT * FROM tasks WHERE id=?", (task_id,))).fetchone()
        claim = await (await db.execute("""SELECT * FROM claims
            WHERE task_id=? AND worker_id=? AND status='submitted'""",
            (task_id, worker_id))).fetchone()
        if not task or not claim:
            await db.rollback()
            await callback.answer("Заявка уже обработана.", show_alert=True)
            return
        if callback.from_user.id != task["owner_id"]:
            await db.rollback()
            await callback.answer("Только владелец задания может проверить.", show_alert=True)
            return
        referral_notifications = []
        if approve:
            worker = await (await db.execute(
                "SELECT banned FROM users WHERE user_id=?", (worker_id,)
            )).fetchone()
            if not worker or worker["banned"]:
                await db.rollback()
                await callback.answer("Исполнитель заблокирован или не найден. Начисление отменено.", show_alert=True)
                return
            if task["status"] != "active" or task["completed"] >= task["quantity"] or task["remaining_budget"] < task["reward"]:
                await db.rollback()
                await callback.answer("Задание закрыто или резерв исчерпан.", show_alert=True)
                return
            await db.execute("UPDATE users SET balance=balance+? WHERE user_id=?",
                             (task["reward"], worker_id))
            earning_ref = f"claim:{claim['id']}"
            await record_ledger(db, worker_id, task["reward"], "task_reward",
                                f"Награда за выполнение задания #{task_id}", earning_ref)
            partner_commission = await apply_referral_partner_commission(
                db, worker_id, task["reward"], earning_ref
            )
            if partner_commission:
                referral_notifications.append((
                    partner_commission[0], partner_commission[1],
                    f"💸 Партнёрская комиссия 5% за активность друга {worker_id}"
                ))
            await award_xp(db, worker_id, max(10,min(100,task["reward"]//100)), "task_approved")
            completed = task["completed"] + 1
            remaining = task["remaining_budget"] - task["reward"]
            status = "completed" if completed >= task["quantity"] else "active"
            await db.execute("UPDATE tasks SET completed=?, remaining_budget=?, status=? WHERE id=?",
                             (completed, remaining, status, task_id))
            await db.execute("UPDATE claims SET status='approved', reviewed_at=CURRENT_TIMESTAMP WHERE id=?",
                             (claim["id"],))
            referral_notifications.extend(await mark_user_first_task(db, worker_id))
        else:
            await db.execute("UPDATE claims SET status='rejected', reviewed_at=CURRENT_TIMESTAMP WHERE id=?",
                             (claim["id"],))
        await db.commit()
    for recipient_id, amount, reason in referral_notifications:
        try:
            notification_text = (
                f"{reason}! Начислено <b>+{amount:,} BOOST</b>."
                if amount else f"{reason}."
            )
            await bot.send_message(recipient_id, notification_text, parse_mode="HTML")
        except Exception:
            log.info("Growth reward notification could not be delivered")
    try:
        await callback.message.edit_reply_markup(reply_markup=None)
    except TelegramBadRequest:
        pass
    await callback.answer("Одобрено, BOOST начислены." if approve else "Заявка отклонена.")
    try:
        await bot.send_message(worker_id,
            (f"✅ Задание #{task_id} подтверждено. Начислено {task['reward']:,} BOOST."
             if approve else f"❌ Заявка на задание #{task_id} отклонена."))
    except Exception:
        pass
    if approve and status == "completed":
        try:
            await bot.send_message(task["owner_id"], f"🏁 Задание #{task_id} полностью выполнено.")
        except Exception:
            pass


@dp.callback_query(F.data.startswith("approve_"))
async def approve_handler(callback: CallbackQuery, bot: Bot):
    await review_claim(callback, bot, True)


@dp.callback_query(F.data.startswith("reject_"))
async def reject_handler(callback: CallbackQuery, bot: Bot):
    await review_claim(callback, bot, False)


@dp.message(Command("cancel_task"))
async def cancel_task_handler(message: Message):
    if await is_banned(message.from_user.id):
        await message.answer("⛔ Доступ ограничен.")
        return
    parts = (message.text or "").split()
    if len(parts) != 2 or not parts[1].isdigit():
        await message.answer("Формат: /cancel_task ID")
        return
    task_id = int(parts[1])
    async with db_connect() as db:
        await db.execute("BEGIN IMMEDIATE")
        task = await (await db.execute(
            "SELECT * FROM tasks WHERE id=? AND owner_id=? AND status='active'",
            (task_id, message.from_user.id))).fetchone()
        if not task:
            await db.rollback()
            await message.answer("Активное задание не найдено.")
            return
        await db.execute("UPDATE users SET balance=balance+? WHERE user_id=?",
                         (task["remaining_budget"], message.from_user.id))
        if task["remaining_budget"]:
            await record_ledger(db, message.from_user.id, task["remaining_budget"],
                                "task_refund", f"Возврат остатка задания #{task_id}",
                                f"task:{task_id}")
        await db.execute("UPDATE tasks SET status='cancelled', remaining_budget=0 WHERE id=?",
                         (task_id,))
        await db.execute("""UPDATE claims SET status='cancelled'
            WHERE task_id=? AND status IN ('claimed','submitted')""", (task_id,))
        await db.commit()
    await message.answer(f"Задание #{task_id} отменено. Возвращено {task['remaining_budget']:,} BOOST.")


def referral_keyboard():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📨 Поделиться ссылкой", callback_data="ref_share")],
        [InlineKeyboardButton(text="📣 Готовый рекламный текст", callback_data="ref_promo")],
        [InlineKeyboardButton(text="🏆 Рейтинг недели", callback_data="ref_top")],
        [InlineKeyboardButton(text="⬅️ Главное меню", callback_data="home")],
    ])


async def referral_dashboard_text(user_id, bot):
    me = await bot.get_me()
    link = f"https://t.me/{me.username}?start=ref_{user_id}"
    today = datetime.now(timezone.utc).date()
    week_start = (today - timedelta(days=today.weekday())).isoformat()
    async with db_connect() as db:
        invited = await (await db.execute(
            "SELECT COUNT(*) AS n FROM users WHERE referrer=?", (user_id,)
        )).fetchone()
        active = await (await db.execute(
            "SELECT COUNT(*) AS n FROM growth_reward_events "
            "WHERE referrer_id=? AND reward_type='referral_first_task'", (user_id,)
        )).fetchone()
        earned = await (await db.execute(
            """SELECT COALESCE(SUM(amount),0) AS n FROM boost_ledger
               WHERE user_id=? AND operation IN
               ('referral_signup','referral_first_task','referral_milestone','referral_weekly','referral_bonus')""",
            (user_id,)
        )).fetchone()
        weekly = await (await db.execute(
            "SELECT COUNT(*) AS n FROM growth_reward_events "
            "WHERE referrer_id=? AND reward_type='referral_first_task' AND date(created_at)>=?",
            (user_id, week_start)
        )).fetchone()
        partner = await (await db.execute(
            """SELECT id,period_no,starts_at,expires_at FROM referral_partner_periods
               WHERE referrer_id=? AND expires_at>? ORDER BY id DESC LIMIT 1""",
            (user_id, int(time.time()))
        )).fetchone()
        partner_candidates = await (await db.execute(
            """SELECT COUNT(*) AS n FROM referral_partner_candidates c
               WHERE c.referrer_id=? AND NOT EXISTS(
                   SELECT 1 FROM referral_partner_members m WHERE m.referred_id=c.referred_id
               )""", (user_id,)
        )).fetchone()
        partner_commissions = await (await db.execute(
            """SELECT COALESCE(SUM(amount),0) AS n FROM growth_reward_events
               WHERE recipient_id=? AND reward_type='referral_partner_commission'""",
            (user_id,)
        )).fetchone()
        partner_periods = await (await db.execute(
            "SELECT COUNT(*) AS n FROM referral_partner_periods WHERE referrer_id=?",
            (user_id,)
        )).fetchone()
    active_count = active["n"]
    if active_count < 5:
        progress = f"До первой награды за активность: <b>{active_count}/5</b>"
    elif active_count < 10:
        progress = f"До следующей награды: <b>{active_count}/10</b>"
    else:
        progress = "🏆 Оба главных реферальных достижения открыты!"
    return (
        "🔗 <b>ТВОЯ РЕФЕРАЛЬНАЯ ПРОГРАММА</b>\n\n"
        f"👥 Приглашено всего: <b>{invited['n']}</b>\n"
        f"✅ Активных друзей: <b>{active_count}</b>\n"
        f"📅 Активировались на этой неделе: <b>{weekly['n']}</b>\n"
        f"💰 Заработано по рефералам: <b>{earned['n']:,} BOOST</b>\n"
        f"{progress}\n\n"
        "<b>Твои награды:</b>\n"
        f"• Друг зарегистрировался и принял правила — <b>+{REFERRAL_SIGNUP_REWARD:,} BOOST</b>\n"
        f"• Первое выполненное задание друга — <b>+{REFERRAL_FIRST_TASK_REWARD:,} BOOST</b>\n"
        f"• 5 активных друзей — <b>+{REFERRAL_MILESTONES[5]:,} BOOST</b>\n"
        f"• 10 активных друзей — <b>+{REFERRAL_MILESTONES[10]:,} BOOST</b>\n"
        "• Дополнительно — <b>5%</b> от первого пополнения друга\n\n"
        "<b>🤝 ПАРТНЁР BOOSTORA</b>\n"
        f"• Комиссия: <b>{int(PARTNER_COMMISSION_RATE*100)}%</b> от заработка друзей за задания и подтверждённые подписки.\n"
        f"• Каждые <b>{PARTNER_COHORT_SIZE}</b> новых активных друзей открывают период на <b>{PARTNER_PERIOD_DAYS} дней</b>.\n"
        f"• Периодов открыто: <b>{partner_periods['n']}</b> · комиссий получено: <b>{partner_commissions['n']:,} BOOST</b>.\n"
        + (f"• Сейчас активен период №{partner['period_no']} до <b>{datetime.fromtimestamp(partner['expires_at'], timezone.utc).strftime('%d.%m.%Y %H:%M UTC')}</b>.\n"
           if partner else "• Сейчас активного партнёрского периода нет.\n")
        + f"• До следующего периода: <b>{partner_candidates['n']}/{PARTNER_COHORT_SIZE}</b> новых активных друзей.\n"
        "• Для каждого следующего периода нужны ещё 5 новых активных друзей; старые участники повторно не засчитываются.\n"
        "<i>Комиссия не начисляется за пополнения, ежедневные бонусы, промокоды и другие бонусные начисления.</i>\n\n"
        "<b>Бонус новичка:</b> +500 BOOST за регистрацию и ещё +500 BOOST за первое задание.\n"
        "<b>Активный друг</b> — приглашённый пользователь, чьё первое задание или подписка в кампании подтверждены.\n\n"
        "🏆 Еженедельный ТОП-3 получает: 10 000 / 5 000 / 2 500 BOOST.\n\n"
        f"<b>Твоя персональная ссылка:</b>\n<code>{link}</code>"
    )


async def referral_weekly_leaderboard_text():
    today = datetime.now(timezone.utc).date()
    week_start = today - timedelta(days=today.weekday())
    week_end = week_start + timedelta(days=7)
    async with db_connect() as db:
        rows = await (await db.execute(
            """SELECT e.referrer_id, COUNT(*) AS n, u.username, u.first_name
               FROM growth_reward_events e
               JOIN users u ON u.user_id=e.referrer_id
               WHERE e.reward_type='referral_first_task'
                 AND date(e.created_at)>=? AND date(e.created_at)<?
                 AND u.banned=0
               GROUP BY e.referrer_id,u.username,u.first_name
               ORDER BY n DESC,e.referrer_id ASC LIMIT 10""",
            (week_start.isoformat(), week_end.isoformat())
        )).fetchall()
    lines = [
        "🏆 <b>РЕФЕРАЛЬНЫЙ ТОП НЕДЕЛИ</b>",
        f"Период: {week_start.isoformat()} — {(week_end-timedelta(days=1)).isoformat()}",
        "",
    ]
    medals = ("🥇", "🥈", "🥉")
    for index, row in enumerate(rows, 1):
        name = "@" + html.escape(row["username"]) if row["username"] else html.escape(row["first_name"] or f"Участник {row['referrer_id']}")
        prize = REFERRAL_WEEKLY_REWARDS[index-1] if index <= 3 else 0
        suffix = f" · приз {prize:,} BOOST" if prize else ""
        lines.append(f"{medals[index-1] if index <= 3 else str(index)+'.'} {name} — {row['n']} активн.{suffix}")
    if not rows:
        lines.append("Пока нет активированных приглашений. Поделись ссылкой и займи первое место!")
    lines.extend(["", "Награды после завершения недели:", "🥇 10 000 · 🥈 5 000 · 🥉 2 500 BOOST"])
    return "\n".join(lines)


@dp.callback_query(F.data == "ref")
async def ref_handler(callback: CallbackQuery, bot: Bot):
    await safe_edit(callback.message, await referral_dashboard_text(callback.from_user.id, bot),
                    referral_keyboard())
    await callback.answer()


@dp.callback_query(F.data == "ref_top")
async def referral_top_handler(callback: CallbackQuery):
    await safe_edit(callback.message, await referral_weekly_leaderboard_text(),
                    InlineKeyboardMarkup(inline_keyboard=[
                        [InlineKeyboardButton(text="⬅️ К моим рефералам", callback_data="ref")]
                    ]))
    await callback.answer()


@dp.callback_query(F.data == "ref_share")
async def referral_share_handler(callback: CallbackQuery, bot: Bot):
    me = await bot.get_me()
    link = f"https://t.me/{me.username}?start=ref_{callback.from_user.id}"
    share_text = (
        "🚀 Попробуй BOOSTORA!\n"
        "Выполняй задания, получай внутреннюю валюту BOOST и используй её "
        "для продвижения своего Telegram-канала или бота.\n"
        "Новичкам доступен стартовый бонус. Присоединяйся!"
    )
    share_url = (
        "https://t.me/share/url?url=" + quote(link, safe="")
        + "&text=" + quote(share_text, safe="")
    )
    await callback.message.answer(
        "📨 <b>Поделись BOOSTORA</b>\n\n"
        "Нажми кнопку ниже, выбери чат или канал и отправь приглашение. "
        "Ссылка персональная — приглашённые друзья будут учитываться в твоей статистике.",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="📨 Выбрать чат для отправки", url=share_url)],
            [InlineKeyboardButton(text="🔗 Открыть BOOSTORA", url=link)],
        ]),
        parse_mode="HTML"
    )
    await callback.answer()


@dp.callback_query(F.data == "ref_promo")
async def referral_promo_handler(callback: CallbackQuery, bot: Bot):
    me = await bot.get_me()
    link = f"https://t.me/{me.username}?start=ref_{callback.from_user.id}"
    promo = (
        "🚀 Присоединяйся к BOOSTORA!\n\n"
        "Выполняй задания, получай внутреннюю валюту BOOST и используй её "
        "для продвижения своего Telegram-канала или бота. "
        "Участвуй в рейтингах и открывай достижения.\n\n"
        "Новичкам доступен стартовый бонус.\n\n"
        f"Персональная ссылка: {link}"
    )
    share_url = (
        "https://t.me/share/url?url=" + quote(link, safe="")
        + "&text=" + quote(promo, safe="")
    )
    await callback.message.answer(
        "📣 <b>ГОТОВЫЙ ТЕКСТ ДЛЯ ПРИГЛАШЕНИЯ</b>\n\n"
        f"<code>{html.escape(promo)}</code>\n\n"
        "Можешь скопировать текст или сразу выбрать чат для отправки. "
        "Не рассылай нежелательные сообщения.",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="📨 Поделиться готовым текстом", url=share_url)],
            [InlineKeyboardButton(text="🔗 Открыть BOOSTORA", url=link)],
        ]),
        parse_mode="HTML"
    )
    await callback.answer()


@dp.callback_query(F.data.startswith("support_reply_"))
async def support_reply_start_handler(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("⛔ Только владелец бота.", show_alert=True)
        return
    try:
        thread_id = int(callback.data.removeprefix("support_reply_"))
    except ValueError:
        await callback.answer("Некорректный номер обращения.", show_alert=True)
        return
    async with db_connect() as db:
        thread = await (await db.execute(
            "SELECT id,user_id,status FROM support_threads WHERE id=?", (thread_id,)
        )).fetchone()
        if thread and thread["status"] == "open":
            await db.execute(
                "INSERT INTO support_reply_states(admin_id,thread_id) VALUES(?,?) "
                "ON CONFLICT(admin_id) DO UPDATE SET thread_id=excluded.thread_id, created_at=CURRENT_TIMESTAMP",
                (callback.from_user.id, thread_id)
            )
            await db.commit()
    if not thread or thread["status"] != "open":
        await callback.answer("Обращение уже закрыто или не найдено.", show_alert=True)
        return
    await callback.message.answer(
        f"↩️ <b>Ответ на обращение #{thread_id}</b>\\n"
        f"Пользователь ID: <code>{thread['user_id']}</code>\\n\\n"
        "Напиши следующим сообщением текст ответа. Он будет доставлен пользователю через BOOSTORA."
    )
    await callback.answer("Режим ответа включён.")


@dp.callback_query(F.data.startswith("support_close_"))
async def support_close_handler(callback: CallbackQuery, bot: Bot):
    if not is_admin(callback.from_user.id):
        await callback.answer("⛔ Только владелец бота.", show_alert=True)
        return
    try:
        thread_id = int(callback.data.removeprefix("support_close_"))
    except ValueError:
        await callback.answer("Некорректный номер обращения.", show_alert=True)
        return
    async with db_connect() as db:
        thread = await (await db.execute(
            "SELECT user_id,status FROM support_threads WHERE id=?", (thread_id,)
        )).fetchone()
        if thread and thread["status"] == "open":
            await db.execute(
                "UPDATE support_threads SET status='closed', closed_at=CURRENT_TIMESTAMP, updated_at=CURRENT_TIMESTAMP WHERE id=?",
                (thread_id,)
            )
            await db.execute("DELETE FROM support_reply_states WHERE thread_id=?", (thread_id,))
            await db.commit()
    if not thread or thread["status"] != "open":
        await callback.answer("Обращение уже закрыто.", show_alert=True)
        return
    try:
        await bot.send_message(
            thread["user_id"],
            f"🔒 Обращение #{thread_id} закрыто поддержкой BOOSTORA. Если понадобится помощь, создай новое обращение через раздел «Помощь»."
        )
    except Exception:
        log.exception("Could not notify user about closed support thread %s", thread_id)
    await callback.message.answer(f"🔒 Обращение #{thread_id} закрыто.")
    await callback.answer("Обращение закрыто.")


@dp.callback_query(F.data == "help_reply")
async def help_reply_handler(callback: CallbackQuery):
    async with db_connect() as db:
        thread = await (await db.execute(
            "SELECT id FROM support_threads WHERE user_id=? AND status='open' ORDER BY id DESC LIMIT 1",
            (callback.from_user.id,)
        )).fetchone()
        if thread:
            await db.execute(
                "INSERT INTO support_sessions(user_id) VALUES(?) "
                "ON CONFLICT(user_id) DO UPDATE SET created_at=CURRENT_TIMESTAMP",
                (callback.from_user.id,)
            )
            await db.commit()
    if not thread:
        await callback.answer("Активное обращение не найдено. Создай новое через «Помощь».", show_alert=True)
        return
    help_message_states[callback.from_user.id] = True
    await callback.message.answer("✉️ Напиши сообщение — оно попадёт в твоё открытое обращение.")
    await callback.answer()


GUIDE_TEXT = (
    "📖 <b>КАК ПОЛЬЗОВАТЬСЯ BOOSTORA</b>\\n\\n"
    "<b>Что это?</b> BOOSTORA помогает продвигать Telegram-проекты через задания. "
    "Выполняй задания других участников и получай внутренние BOOST или запускай собственное продвижение.\\n\\n"
    "<b>Как заработать BOOST</b>\\n"
    "• Открой «Задания» и выбери подходящее.\\n"
    "• Доступны подписки, просмотры, реакции, группы, боты и Boost.\\n"
    "• Выполни условия карточки и отправь подтверждение, если бот его запросит.\\n"
    "• Забирай ежедневный бонус, активируй промокоды и приглашай друзей.\\n\\n"
    "<b>Как продвинуть свой проект</b>\\n"
    "• Нажми «Создать задание» или «Продвижение каналов».\\n"
    "• Выбери тип, добавь ссылку, количество и награду.\\n"
    "• Проверь расчёт и подтверди публикацию.\\n"
    "• В «Мои задания» можно следить за результатами, ставить кампанию на паузу, "
    "возобновлять её или отменять. При отмене возвращается неиспользованный резерв.\\n\\n"
    "<b>Баланс и возможности</b>\\n"
    "• «Профиль» — баланс, уровень и статистика.\\n"
    "• «Пополнить» — покупка BOOST через Telegram Stars.\\n"
    "• «VIP» и «Магазин BOOST» — дополнительные возможности и оформление профиля.\\n"
    "• «Рефералы» — ссылка и награды за приглашения; «Промокоды» — ввод кодов из BOOSTORA News.\\n\\n"
    "<b>Важно</b>\\n"
    "BOOST — внутренняя валюта платформы, это не реальные деньги. Вывод BOOST пользователям не предусмотрен. "
    "Для доступа нужно быть подписанным на канал @BOOSTORANEWS и вступить в группу обсуждения. "
    "Для автоматической проверки подписок в своей кампании добавь BOOSTORA администратором канала.\\n\\n"
    "Если нужна помощь, открой «Помощь» и напиши администраторам. "
    "Перед использованием также ознакомься с разделом «Правила»."
)


@dp.callback_query(F.data == "guide")
async def guide_callback_handler(callback: CallbackQuery):
    await safe_edit(callback.message, GUIDE_TEXT, main_keyboard())
    await callback.answer()


@dp.message(F.text == "📖 Инструкция")
async def guide_message_handler(message: Message):
    await message.answer(GUIDE_TEXT, parse_mode="HTML", reply_markup=main_reply_keyboard())


@dp.callback_query(F.data == "help")
async def help_handler(callback: CallbackQuery):
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="💬 Написать администратору в Telegram", callback_data="help_telegram")],
        [InlineKeyboardButton(text="📧 Написать на email", callback_data="help_email")],
        [InlineKeyboardButton(text="📜 Правила BOOSTORA", callback_data="terms_show")],
        [InlineKeyboardButton(text="🔒 Политика конфиденциальности", callback_data="privacy_show")],
        [InlineKeyboardButton(text="⬅️ Главное меню", callback_data="home")],
    ])
    await safe_edit(callback.message,
        "🆘 <b>ЦЕНТР ПОМОЩИ BOOSTORA</b>\n\n"
        "Выбери удобный способ связи.\n"
        "⏱ Ориентировочное время ответа: <b>до 3 часов</b>. В загруженные периоды ответ может занять больше времени.",
        kb)
    await callback.answer()


@dp.callback_query(F.data == "help_telegram")
async def help_telegram_handler(callback: CallbackQuery):
    async with db_connect() as db:
        await db.execute(
            "INSERT INTO support_sessions(user_id) VALUES(?) ON CONFLICT(user_id) DO UPDATE SET created_at=CURRENT_TIMESTAMP",
            (callback.from_user.id,))
        await db.commit()
    help_message_states[callback.from_user.id] = True
    await safe_edit(callback.message,
        "💬 <b>ОБРАЩЕНИЕ АДМИНИСТРАТОРУ</b>\n\n"
        "Напиши следующим сообщением суть вопроса. Текст и твой Telegram ID будут отправлены владельцу BOOSTORA. "
        "Не отправляй пароли, коды входа и данные банковских карт.",
        InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="✖️ Отмена", callback_data="help_cancel")],
            [InlineKeyboardButton(text="⬅️ Назад", callback_data="help")],
        ]))
    await callback.answer()


@dp.callback_query(F.data == "help_email")
async def help_email_handler(callback: CallbackQuery):
    await safe_edit(callback.message,
        "📧 <b>ПОМОЩЬ ПО ЭЛЕКТРОННОЙ ПОЧТЕ</b>\\n\\n"
        "Адрес: <code>boostora.help@gmail.com</code>\\n"
        "Открой создание письма кнопкой ниже или скопируй адрес вручную. Укажи Telegram ID или username и опиши вопрос.\\n\\n"
        "⏱ Ориентировочное время ответа — до 3 часов.",
        InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="✉️ Открыть Gmail", url="https://mail.google.com/mail/?view=cm&fs=1&to=boostora.help@gmail.com")],
            [InlineKeyboardButton(text="⬅️ Назад", callback_data="help")],
        ]))
    await callback.answer()


@dp.callback_query(F.data == "help_cancel")
async def help_cancel_handler(callback: CallbackQuery):
    help_message_states.pop(callback.from_user.id, None)
    async with db_connect() as db:
        await db.execute("DELETE FROM support_sessions WHERE user_id=?", (callback.from_user.id,))
        await db.commit()
    await help_handler(callback)


@dp.message(Command("id", "myid"))
async def id_handler(message: Message):
    await message.answer(f"Твой Telegram ID: <code>{message.from_user.id}</code>", parse_mode="HTML")


def create_sqlite_backup(source_path, backup_path):
    """Create a consistent SQLite snapshot, including committed WAL data."""
    with sqlite3.connect(source_path, timeout=30) as source:
        with sqlite3.connect(backup_path) as destination:
            source.backup(destination)


@dp.message(Command("backup"))
async def backup_handler(message: Message, bot: Bot):
    if not is_admin(message.from_user.id):
        await message.answer("⛔ Команда доступна только администратору.")
        return
    if not Path(DB_PATH).is_file():
        await message.answer("⚠️ Файл базы данных не найден.")
        return

    backup_path = None
    try:
        fd, backup_path = tempfile.mkstemp(prefix="boostora_backup_", suffix=".sqlite3")
        os.close(fd)
        await asyncio.to_thread(create_sqlite_backup, DB_PATH, backup_path)
        filename = f"BOOSTORA_backup_{time.strftime('%Y%m%d_%H%M%S')}.sqlite3"
        await bot.send_document(
            chat_id=message.from_user.id,
            document=FSInputFile(backup_path, filename=filename),
            caption="🗄 Резервная копия базы BOOSTORA. Храни файл в безопасном месте."
        )
        await message.answer("✅ Резервная копия отправлена тебе в личные сообщения.")
    except Exception:
        log.exception("Database backup failed")
        await message.answer("❌ Не удалось создать или отправить резервную копию.")
    finally:
        if backup_path and os.path.exists(backup_path):
            try:
                os.remove(backup_path)
            except OSError:
                log.warning("Could not remove temporary backup file")


@dp.message(Command("admin"))
async def admin_handler(message: Message):
    if not is_admin(message.from_user.id):
        await message.answer("⛔ Команда доступна только администратору.")
        return
    async with db_connect() as db:
        users = await (await db.execute("SELECT COUNT(*) AS n FROM users")).fetchone()
        tasks = await (await db.execute("SELECT COUNT(*) AS n FROM tasks")).fetchone()
        payments = await (await db.execute("SELECT COALESCE(SUM(stars),0) AS n FROM payments")).fetchone()
        balances = await (await db.execute("SELECT COALESCE(SUM(balance),0) AS n FROM users")).fetchone()
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="➕ Начислить BOOST", callback_data="admin_give_start")],
        [InlineKeyboardButton(text="📊 Финансы", callback_data="admin_open_finance"),
         InlineKeyboardButton(text="💳 Платежи", callback_data="admin_open_payments")],
        [InlineKeyboardButton(text="📒 Проверить журнал", callback_data="admin_ledger_prompt")],
    ])
    await message.answer("⌨️ <b>Панель администратора BOOSTORA</b>", reply_markup=admin_reply_keyboard(), parse_mode="HTML")
    await message.answer(
        "🛡 <b>BOOSTORA ADMIN</b>\n\n"
        f"Пользователей: {users['n']}\nЗаданий: {tasks['n']}\n"
        f"Получено Stars: {payments['n']} ⭐\n"
        f"Суммарные балансы: {balances['n']:,} BOOST\n\n"
        "Выбери действие кнопкой ниже.\n\n"
        "Команды: /finance, /payments, /give USER_ID BOOST, /ledger USER_ID, "
        "/user USER_ID, /ban USER_ID, /unban USER_ID, /security, /appeals, "
        "/backup, /broadcast ТЕКСТ, /makepromo КОД BOOST ЛИМИТ, /vip USER_ID ДНЕЙ",
        reply_markup=kb, parse_mode="HTML")


@dp.callback_query(F.data == "admin_give_start")
async def admin_give_start_handler(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("⛔ Только владелец бота.", show_alert=True)
        return
    admin_give_states[callback.from_user.id] = {"stage": "user"}
    await safe_edit(
        callback.message,
        "➕ <b>НАЧИСЛЕНИЕ BOOST · ШАГ 1/2</b>\n\n"
        "Отправь Telegram ID пользователя, которому нужно начислить BOOST.",
        InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="✖️ Отмена", callback_data="admin_give_cancel")
        ]]))
    await callback.answer()


@dp.callback_query(F.data == "admin_give_cancel")
async def admin_give_cancel_handler(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("⛔ Только владелец бота.", show_alert=True)
        return
    admin_give_states.pop(callback.from_user.id, None)
    await safe_edit(callback.message, "Операция начисления отменена.", InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="⬅️ В админ-панель", callback_data="admin_open")
    ]]))
    await callback.answer("Отменено.")


@dp.callback_query(F.data == "admin_give_confirm")
async def admin_give_confirm_handler(callback: CallbackQuery, bot: Bot):
    admin_id = callback.from_user.id
    if not is_admin(admin_id):
        await callback.answer("⛔ Только владелец бота.", show_alert=True)
        return
    state = admin_give_states.get(admin_id)
    if not state or state.get("stage") != "confirm":
        await callback.answer("Операция устарела. Начни заново.", show_alert=True)
        return
    target_id = state["user_id"]
    amount = state["amount"]
    async with db_connect() as db:
        await db.execute("BEGIN IMMEDIATE")
        target = await (await db.execute(
            "SELECT balance FROM users WHERE user_id=?", (target_id,))).fetchone()
        if not target:
            await db.rollback()
            admin_give_states.pop(admin_id, None)
            await callback.answer("Пользователь не найден.", show_alert=True)
            return
        if target["balance"] + amount > 9_000_000_000_000_000:
            await db.rollback()
            await callback.answer("Итоговый баланс превышает допустимый предел.", show_alert=True)
            return
        await db.execute("UPDATE users SET balance=balance+? WHERE user_id=?", (amount, target_id))
        await record_ledger(
            db, target_id, amount, "admin_credit",
            f"Ручное начисление администратором {admin_id}",
            f"admin:{admin_id}:message:{callback.message.message_id}")
        await db.execute(
            "INSERT INTO security_events(user_id,event,details) VALUES(?,?,?)",
            (target_id, "admin_credit", f"amount={amount}; admin_id={admin_id}"))
        new_balance = target["balance"] + amount
        await db.commit()
    admin_give_states.pop(admin_id, None)
    try:
        await bot.send_message(
            target_id,
            f"🎁 Тебе начислено <b>+{amount:,} BOOST</b>.\n"
            f"Текущий баланс: <b>{new_balance:,} BOOST</b>",
            parse_mode="HTML")
    except Exception:
        log.info("Could not notify credited user_id=%s about admin credit", target_id)
    await safe_edit(
        callback.message,
        "✅ <b>BOOST УСПЕШНО НАЧИСЛЕНЫ</b>\n\n"
        f"Пользователь: <code>{target_id}</code>\n"
        f"Начислено: <b>+{amount:,} BOOST</b>\n"
        f"Новый баланс: <b>{new_balance:,} BOOST</b>\n\n"
        "Операция сохранена в журнале BOOST и журнале безопасности.",
        InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="➕ Начислить ещё", callback_data="admin_give_start"),
            InlineKeyboardButton(text="⬅️ В админ-панель", callback_data="admin_open")
        ]]))
    await callback.answer("Начисление выполнено.")


@dp.callback_query(F.data == "admin_open")
async def admin_open_handler(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("⛔ Только владелец бота.", show_alert=True)
        return
    await safe_edit(callback.message, "🛡 <b>BOOSTORA ADMIN</b>\nВыбери действие:", InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="➕ Начислить BOOST", callback_data="admin_give_start")],
        [InlineKeyboardButton(text="📊 Финансы", callback_data="admin_open_finance"),
         InlineKeyboardButton(text="💳 Платежи", callback_data="admin_open_payments")],
        [InlineKeyboardButton(text="📒 Проверить журнал", callback_data="admin_ledger_prompt")],
    ]))
    await callback.answer()


@dp.callback_query(F.data == "admin_open_finance")
async def admin_open_finance_handler(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("⛔ Только владелец бота.", show_alert=True)
        return
    await callback.message.answer("Открой сводку командой /finance.")
    await callback.answer()


@dp.callback_query(F.data == "admin_open_payments")
async def admin_open_payments_handler(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("⛔ Только владелец бота.", show_alert=True)
        return
    await callback.message.answer("Последние платежи: команда /payments.")
    await callback.answer()


@dp.callback_query(F.data == "admin_ledger_prompt")
async def admin_ledger_prompt_handler(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("⛔ Только владелец бота.", show_alert=True)
        return
    await callback.message.answer("История операций пользователя: /ledger USER_ID")
    await callback.answer()


@dp.message(Command("finance"))
async def admin_finance_handler(message: Message):
    if not is_admin(message.from_user.id):
        return
    async with db_connect() as db:
        row = await (await db.execute("""
            SELECT COUNT(*) AS payments_count,
                   COALESCE(SUM(stars), 0) AS stars_total,
                   COALESCE(SUM(boost), 0) AS boost_total,
                   COALESCE(SUM(CASE WHEN date(created_at)=date('now') THEN stars ELSE 0 END), 0) AS stars_today,
                   COALESCE(SUM(CASE WHEN date(created_at)=date('now') THEN 1 ELSE 0 END), 0) AS payments_today
            FROM payments
        """)).fetchone()
        users = await (await db.execute("SELECT COUNT(*) AS n FROM users")).fetchone()
        fees = await (await db.execute(
            "SELECT COALESCE(SUM(-amount), 0) AS n FROM boost_ledger WHERE operation='platform_fee'"
        )).fetchone()
    await message.answer(
        "📊 <b>ФИНАНСЫ BOOSTORA</b>\n\n"
        f"Всего платежей: <b>{row['payments_count']}</b>\n"
        f"Получено Stars: <b>{row['stars_total']:,} ⭐</b>\n"
        f"Платежей сегодня (UTC): <b>{row['payments_today']}</b>\n"
        f"Stars сегодня (UTC): <b>{row['stars_today']:,} ⭐</b>\n"
        f"Начислено покупателям: <b>{row['boost_total']:,} BOOST</b>\n"
        f"Комиссии платформы: <b>{fees['n']:,} BOOST</b>\n"
        f"Пользователей: <b>{users['n']}</b>\n\n"
        "Это суммы успешно обработанных платежей, а не баланс для вывода.",
        parse_mode="HTML"
    )


@dp.message(Command("audit_finance"))
async def admin_audit_finance_handler(message: Message):
    if not is_admin(message.from_user.id):
        return
    async with db_connect() as db:
        rows = await (await db.execute("""
            SELECT u.user_id, u.balance, COALESCE(SUM(l.amount), 0) AS ledger_total
            FROM users u LEFT JOIN boost_ledger l ON l.user_id=u.user_id
            GROUP BY u.user_id, u.balance
            HAVING u.balance != COALESCE(SUM(l.amount), 0)
            ORDER BY u.user_id LIMIT 50
        """)).fetchall()
        counts = await (await db.execute("SELECT COUNT(*) AS n FROM users")).fetchone()
        refunds = await (await db.execute(
            "SELECT COUNT(*) AS n, COALESCE(SUM(stars),0) AS stars FROM payment_refunds"
        )).fetchone()
    if not rows:
        await message.answer(f"✅ Сверка BOOST: расхождений не найдено. Пользователей: {counts['n']}.\n"
                             f"Возвратов Stars: {refunds['n']} на {refunds['stars']} ⭐.")
        return
    lines = ["⚠️ <b>РАСХОЖДЕНИЯ ФИНАНСОВОГО ЖУРНАЛА</b>"]
    for row in rows:
        delta = row["balance"] - row["ledger_total"]
        lines.append(f"ID <code>{row['user_id']}</code>: баланс {row['balance']:,}; "
                     f"журнал {row['ledger_total']:,}; разница {delta:+,} BOOST")
    await message.answer("\n".join(lines), parse_mode="HTML")


@dp.message(Command("ledger"))
async def admin_ledger_handler(message: Message):
    if not is_admin(message.from_user.id):
        return
    parts = (message.text or "").split()
    if len(parts) != 2 or not parts[1].isdigit():
        await message.answer("Формат: /ledger USER_ID")
        return
    user_id = int(parts[1])
    async with db_connect() as db:
        user = await (await db.execute(
            "SELECT balance FROM users WHERE user_id=?", (user_id,)
        )).fetchone()
        rows = await (await db.execute("""SELECT amount, balance_after, operation,
            description, reference, created_at FROM boost_ledger
            WHERE user_id=? ORDER BY id DESC LIMIT 20""", (user_id,))).fetchall()
    if not user:
        await message.answer("Пользователь не найден.")
        return
    if not rows:
        await message.answer(f"У пользователя {user_id} пока нет записей журнала. Баланс: {user['balance']:,} BOOST.")
        return
    lines = [f"📒 <b>ЖУРНАЛ BOOST</b> · <code>{user_id}</code>",
             f"Текущий баланс: <b>{user['balance']:,} BOOST</b>", ""]
    for row in rows:
        sign = "+" if row["amount"] > 0 else ""
        desc = html.escape(row["description"] or row["operation"])
        ref = f" · {html.escape(row['reference'])}" if row["reference"] else ""
        lines.append(f"<code>{html.escape(row['created_at'])}</code>\n"
                     f"<b>{sign}{row['amount']:,} BOOST</b> · {html.escape(row['operation'])}\n"
                     f"{desc}{ref}\nОстаток: {row['balance_after']:,} BOOST")
    await message.answer("\n\n".join(lines), parse_mode="HTML")


@dp.message(Command("appeal"))
async def appeal_handler(message: Message):
    user_id = message.from_user.id
    user = await get_user(user_id)
    if not user or not user["banned"]:
        await message.answer("Апелляция доступна только при действующей блокировке.")
        return
    appeal_text = (message.text or "").partition(" ")[2].strip()
    if len(appeal_text) < 10 or len(appeal_text) > 1500:
        await message.answer("Напиши объяснение от 10 до 1500 символов: /appeal причина блокировки и пояснение")
        return
    async with db_connect() as db:
        pending = await (await db.execute(
            "SELECT id FROM security_appeals WHERE user_id=? AND status='pending'",
            (user_id,))).fetchone()
        if pending:
            await message.answer(f"Апелляция уже рассматривается. Номер: #{pending['id']}")
            return
        cur = await db.execute(
            "INSERT INTO security_appeals(user_id, appeal_text) VALUES(?,?)",
            (user_id, appeal_text))
        appeal_id = cur.lastrowid
        await db.commit()
    await log_security_event(user_id, "appeal_submitted", f"appeal_id={appeal_id}")
    await message.answer(f"📨 Апелляция #{appeal_id} отправлена администратору.")
    if admin_ids():
        try:
            await notify_admins(
                message.bot, f"📨 <b>Новая апелляция #{appeal_id}</b>\n"
                f"Пользователь: <code>{user_id}</code>\n"
                f"{html.escape(appeal_text)}\n\n"
                f"Решение: /resolve {appeal_id} allow или /resolve {appeal_id} deny",
                parse_mode="HTML")
        except Exception:
            log.exception("Failed to notify admin about appeal")


@dp.message(Command("appeals"))
async def admin_appeals_handler(message: Message):
    if not is_admin(message.from_user.id):
        return
    async with db_connect() as db:
        rows = await (await db.execute("""
            SELECT id,user_id,appeal_text,created_at FROM security_appeals
            WHERE status='pending' ORDER BY id ASC LIMIT 20
        """)).fetchall()
    if not rows:
        await message.answer("Ожидающих апелляций нет.")
        return
    lines = ["📨 <b>АПЕЛЛЯЦИИ</b>"]
    for row in rows:
        lines.append(f"\n<b>#{row['id']}</b> · ID <code>{row['user_id']}</code> · "
                     f"{html.escape(row['created_at'])}\n{html.escape(row['appeal_text'])}")
    await message.answer("\n".join(lines), parse_mode="HTML")


@dp.message(Command("resolve"))
async def admin_resolve_appeal_handler(message: Message):
    if not is_admin(message.from_user.id):
        return
    p = (message.text or "").split(maxsplit=2)
    if len(p) != 3 or not p[1].isdigit() or p[2].lower() not in ("allow", "deny"):
        await message.answer("Формат: /resolve ID allow|deny")
        return
    appeal_id, decision = int(p[1]), p[2].lower()
    async with db_connect() as db:
        await db.execute("BEGIN IMMEDIATE")
        appeal = await (await db.execute(
            "SELECT * FROM security_appeals WHERE id=? AND status='pending'",
            (appeal_id,))).fetchone()
        if not appeal:
            await db.rollback()
            await message.answer("Ожидающая апелляция не найдена.")
            return
        if decision == "allow":
            await db.execute(
                "UPDATE users SET banned=0, ban_reason=NULL, banned_at=NULL WHERE user_id=?",
                (appeal["user_id"],))
        await db.execute("""
            UPDATE security_appeals SET status=?, admin_note=?, resolved_at=CURRENT_TIMESTAMP
            WHERE id=?
        """, ("approved" if decision == "allow" else "denied",
              f"Решение администратора {message.from_user.id}", appeal_id))
        await db.execute(
            "INSERT INTO security_events(user_id,event,details) VALUES(?,?,?)",
            (appeal["user_id"], "appeal_" + decision, f"appeal_id={appeal_id}; admin={message.from_user.id}"))
        await db.commit()
    try:
        await message.bot.send_message(
            appeal["user_id"],
            "✅ Апелляция одобрена. Доступ восстановлен." if decision == "allow"
            else "❌ Апелляция отклонена. Блокировка остаётся.")
    except Exception:
        pass
    await message.answer("Решение сохранено. Доступ восстановлен." if decision == "allow"
                         else "Апелляция отклонена; блокировка сохранена.")


@dp.message(Command("security"))
async def admin_security_handler(message: Message):
    if not is_admin(message.from_user.id):
        return
    async with db_connect() as db:
        rows = await (await db.execute("""
            SELECT user_id, event, details, created_at
            FROM security_events ORDER BY id DESC LIMIT 20
        """)).fetchall()
    if not rows:
        await message.answer("🛡 Подозрительных событий пока не зафиксировано.")
        return
    lines = ["🛡 <b>СОБЫТИЯ БЕЗОПАСНОСТИ</b>", ""]
    for row in rows:
        uid = str(row["user_id"]) if row["user_id"] is not None else "—"
        lines.append(
            f"<code>{html.escape(str(row['created_at']))}</code> · "
            f"<b>{html.escape(row['event'])}</b> · ID <code>{html.escape(uid)}</code>\n"
            f"{html.escape(row['details'])}"
        )
    await message.answer("\n\n".join(lines), parse_mode="HTML")


@dp.message(Command("payments"))
async def admin_payments_handler(message: Message):
    if not is_admin(message.from_user.id):
        return
    async with db_connect() as db:
        rows = await (await db.execute("""
            SELECT p.user_id, u.username, p.stars, p.boost, p.created_at
            FROM payments p
            LEFT JOIN users u ON u.user_id=p.user_id
            ORDER BY p.id DESC LIMIT 15
        """)).fetchall()
    if not rows:
        await message.answer("💳 Успешных платежей пока нет.")
        return
    lines = ["💳 <b>ПОСЛЕДНИЕ 15 ПЛАТЕЖЕЙ</b>", ""]
    for row in rows:
        username = "@" + html.escape(row["username"]) if row["username"] else f"ID {row['user_id']}"
        lines.append(
            f"• {username} — <b>{row['stars']:,} ⭐</b> → "
            f"{row['boost']:,} BOOST\n"
            f"<i>{html.escape(str(row['created_at']))}</i>"
        )
    await message.answer("\n".join(lines), parse_mode="HTML")


@dp.message(Command("user"))
async def admin_user_handler(message: Message):
    if not is_admin(message.from_user.id):
        return
    p = (message.text or "").split()
    if len(p) != 2 or not p[1].isdigit():
        await message.answer("Формат: /user USER_ID")
        return
    user = await get_user(int(p[1]))
    if not user:
        await message.answer("Пользователь не найден.")
        return
    await message.answer(
        f"ID: {user['user_id']}\nUsername: @{html.escape(user['username'] or '—')}\n"
        f"Баланс: {user['balance']:,} BOOST\nБан: {user['banned']}\n"
        f"Предупреждения: {user['warnings']}")


@dp.message(Command("give"))
async def admin_give_handler(message: Message):
    if not is_admin(message.from_user.id):
        return
    p = (message.text or "").split()
    if len(p) != 3 or not p[1].isdigit() or not p[2].isdigit() or int(p[2]) <= 0:
        await message.answer("Формат: /give USER_ID BOOST")
        return
    async with db_connect() as db:
        await db.execute("BEGIN IMMEDIATE")
        cur = await db.execute("UPDATE users SET balance=balance+? WHERE user_id=?",
                               (int(p[2]), int(p[1])))
        if cur.rowcount:
            await record_ledger(db, int(p[1]), int(p[2]), "admin_credit",
                                f"Ручное начисление администратором {message.from_user.id}",
                                f"admin:{message.message_id}")
        await db.commit()
    await message.answer("Баланс начислен и записан в журнал." if cur.rowcount else "Пользователь не найден.")


async def set_ban(message: Message, banned: int):
    if not is_admin(message.from_user.id):
        return
    p = (message.text or "").split()
    if len(p) != 2 or not p[1].isdigit():
        await message.answer("Формат: /ban USER_ID")
        return
    target_id = int(p[1])
    async with db_connect() as db:
        await db.execute("BEGIN IMMEDIATE")
        if banned:
            cur = await db.execute(
                """UPDATE users SET banned=1, ban_reason='Ручная блокировка администратором',
                   banned_at=CURRENT_TIMESTAMP WHERE user_id=?""", (target_id,))
            event = "admin_ban"
        else:
            cur = await db.execute(
                "UPDATE users SET banned=0, ban_reason=NULL, banned_at=NULL WHERE user_id=?",
                (target_id,))
            event = "admin_unban"
        if cur.rowcount:
            await db.execute(
                "INSERT INTO security_events(user_id,event,details) VALUES(?,?,?)",
                (target_id, event, f"admin_id={message.from_user.id}"))
        await db.commit()
    await message.answer("Готово. Действие записано в журнал безопасности." if cur.rowcount else "Пользователь не найден.")


@dp.message(Command("ban"))
async def ban_handler(message: Message):
    await set_ban(message, 1)


@dp.message(Command("unban"))
async def unban_handler(message: Message):
    await set_ban(message, 0)


@dp.message(Command("broadcast"))
async def broadcast_handler(message: Message, bot: Bot):
    if not is_admin(message.from_user.id):
        return
    text = (message.text or "").partition(" ")[2].strip()
    if not text:
        await message.answer("Формат: /broadcast текст сообщения")
        return
    async with db_connect() as db:
        rows = await (await db.execute("SELECT user_id FROM users WHERE banned=0")).fetchall()
    sent = failed = 0
    for row in rows:
        try:
            await bot.send_message(row["user_id"], text)
            sent += 1
        except Exception:
            failed += 1
        await asyncio.sleep(0.04)
    await message.answer(f"Рассылка завершена. Отправлено: {sent}, ошибок: {failed}.")



NEWS_POSTS = [
    ("Задания на каждый формат",
     "В BOOSTORA собраны разные типы заданий: подписки, просмотры, реакции, группы, боты и Boost. Выбирай подходящий формат и внимательно смотри условия перед выполнением. За подтверждённые действия начисляется внутренняя валюта BOOST."),
    ("Продвижение своего канала",
     "Хочешь привлечь новых подписчиков? В BOOSTORA можно создать кампанию для публичного Telegram-канала. Для автоматической проверки подписки добавь бота администратором канала и проверь его права перед запуском."),
    ("Не забывай про ежедневный бонус",
     "Заглядывай в BOOSTORA каждый день и забирай ежедневную награду. Серия посещений помогает увеличить размер бонуса. Проверить начисление и текущую серию можно прямо в меню бота."),
    ("Приглашай друзей",
     "У BOOSTORA есть реферальная программа: делись личной ссылкой и приглашай знакомых. За подтверждённую активность приглашённых предусмотрены дополнительные награды. Статистику и прогресс можно посмотреть в разделе «Рефералы»."),
    ("Управляй своими заданиями",
     "Создатель задания может следить за его выполнением в разделе «Мои задания». Доступные задания можно поставить на паузу, возобновить или отменить. При отмене возвращается неиспользованный резерв BOOST."),
    ("Следи за своим прогрессом",
     "В BOOSTORA есть уровни, опыт и достижения за активность. Выполняй задания и открывай новые отметки в профиле. Текущий прогресс всегда доступен в разделе статистики."),
    ("Поддержка прямо в боте",
     "Если возник вопрос, открой раздел «Помощь» и отправь сообщение. Ответ поддержки придёт прямо в этот чат с BOOSTORA — писать сотруднику в личные сообщения не нужно. История обращения останется в переписке с ботом."),
    ("Знакомься с BOOSTORA VIP",
     "В BOOSTORA доступна дополнительная подписка VIP с бонусами к ежедневным наградам и опыту. Посмотреть тарифы и условия можно в разделе «BOOSTORA VIP». Решение о покупке всегда остаётся за тобой."),
    ("Как работают задания на просмотры",
     "Публикация по заданию на просмотры приходит прямо в чат с BOOSTORA. Так нужный пост удобно открыть, не разыскивая его в каталоге. После просмотра можно переходить к следующему заданию."),
    ("Реакции без путаницы",
     "В заданиях на реакции заказчик может указать нужную реакцию или разрешить любую. Если требуется конкретный вариант, в задании будет образец. Подтверждение проверяется заказчиком, а награда начисляется после одобрения."),
    ("Задания для Telegram-групп",
     "В каталоге встречаются задания на вступление в группы. Открой условия и перейди по ссылке, указанной заказчиком. Для автоматической проверки вступления владелец группы должен добавить BOOSTORA администратором."),
    ("Задания для ботов",
     "Можно выполнять задания, связанные с запуском Telegram-ботов. Перейди к нужному боту и выполни условия, указанные в карточке. Если требуется подтверждение, отправь его через предусмотренный шаг в BOOSTORA."),
    ("Продвижение через Boost",
     "BOOSTORA поддерживает отдельный формат заданий Boost. Перед началом проверь ссылку и требования в карточке задания. Это помогает выбрать подходящую активность и избежать ошибок при выполнении."),
    ("Создай собственное задание",
     "Хочешь привлечь внимание к своему проекту? Нажми «Создать задание» и выбери нужный тип продвижения. Бот проведёт тебя по шагам и покажет расчёт до подтверждения."),
    ("Пауза — когда нужно",
     "Необязательно отменять кампанию, если нужно ненадолго остановить набор. В разделе «Мои задания» можно поставить доступное задание на паузу и позже возобновить его. Так ты сохраняешь контроль над продвижением."),
    ("Проверяй баланс BOOST",
     "В профиле всегда можно посмотреть текущий баланс внутренней валюты BOOST. История операций помогает отслеживать начисления и списания. Помни: BOOST используется внутри платформы и не является денежным выводом."),
    ("Приглашай в один клик",
     "В разделе «Рефералы» доступна персональная ссылка для приглашения друзей. Её удобно отправить знакомым прямо через Telegram. Там же можно следить за приглашениями и наградами."),
    ("Опыт за активность",
     "За отдельные действия в BOOSTORA начисляется опыт. Он помогает повышать уровень и открывать достижения. Заглядывай в профиль, чтобы видеть свой прогресс."),
    ("Загляни в достижения",
     "В BOOSTORA есть специальные отметки за активность и последовательные посещения. Новые достижения отображаются в соответствующем разделе. Это простой способ следить за своими результатами."),
    ("Пополнение через Telegram Stars",
     "Если нужно больше BOOST, открой раздел пополнения и выбери доступный пакет. Оплата проходит через Telegram Stars, а BOOST зачисляется на внутренний баланс после подтверждения платежа. Условия и сумма показываются до оплаты."),
    ("Один код — один победитель",
     "В BOOSTORA News будут появляться промокоды с ограниченным количеством активаций. Некоторые из них рассчитаны только на одного участника. Следи за публикациями и вводи код в разделе «Промокоды» как можно скорее."),
    ("Безопасность аккаунта",
     "Используй только собственный Telegram-аккаунт и не передавай никому коды входа или пароли. Поддельные подтверждения, мультиаккаунты и попытки обмана запрещены правилами BOOSTORA. При серьёзных нарушениях доступ может быть ограничен."),
    ("Правила всегда под рукой",
     "Перед созданием задания полезно ознакомиться с правилами BOOSTORA. В них описаны требования к заданиям, подтверждениям и использованию внутренней валюты. Открыть документы можно из главного меню."),
    ("BOOSTORA развивается",
     "Мы постепенно улучшаем интерфейс и добавляем новые возможности. Следи за BOOSTORA News, чтобы не пропустить полезные обновления и небольшие инструкции. Спасибо, что пользуешься BOOSTORA!")
]


def make_news_image(seed):
    """Create a small abstract BOOSTORA artwork using only the Python standard library."""
    width, height = 900, 506
    palettes = (
        ((12, 24, 58), (35, 115, 190), (91, 225, 214)),
        ((28, 16, 62), (118, 63, 180), (245, 139, 190)),
        ((9, 42, 52), (20, 145, 130), (153, 230, 163)),
        ((49, 25, 16), (198, 102, 47), (255, 207, 113)),
        ((15, 29, 66), (67, 94, 190), (158, 188, 255)),
        ((38, 17, 44), (175, 68, 115), (255, 171, 120)),
        ((12, 40, 54), (32, 113, 153), (137, 220, 244)),
        ((30, 30, 45), (105, 107, 145), (220, 218, 255)),
    )
    base, middle, glow = palettes[seed % len(palettes)]
    centers = (
        (width * (0.25 + (seed % 4) * 0.12), height * 0.38, width * 0.43),
        (width * (0.78 - (seed % 3) * 0.10), height * 0.72, width * 0.38),
    )
    raw = bytearray()
    for y in range(height):
        raw.append(0)
        fy = y / max(1, height - 1)
        for x in range(width):
            fx = x / max(1, width - 1)
            t = max(0.0, min(1.0, fx * 0.58 + fy * 0.42))
            rgb = [int(base[i] * (1 - t) + middle[i] * t) for i in range(3)]
            for cx, cy, radius in centers:
                dx, dy = x - cx, y - cy
                strength = max(0.0, 1.0 - (dx * dx + dy * dy) ** 0.5 / radius)
                strength = strength * strength * 0.42
                for channel in range(3):
                    rgb[channel] = int(rgb[channel] * (1 - strength) + glow[channel] * strength)
            # Fine diagonal light bands give each post a distinct, polished texture.
            band = ((x + y * (1 + seed % 3) + seed * 37) % 173) < 3
            if band:
                rgb = [min(255, int(c * 1.12 + 8)) for c in rgb]
            raw.extend(max(0, min(255, c)) for c in rgb)

    def chunk(kind, data):
        return (struct.pack(">I", len(data)) + kind + data +
                struct.pack(">I", zlib.crc32(kind + data) & 0xffffffff))

    png = (b"\x89PNG\r\n\x1a\n" +
           chunk(b"IHDR", struct.pack(">2I5B", width, height, 8, 2, 0, 0, 0)) +
           chunk(b"IDAT", zlib.compress(bytes(raw), 6)) +
           chunk(b"IEND", b""))
    return BufferedInputFile(png, filename=f"boostora-news-{seed}.png")


def news_slot_for(now):
    anchor = now.replace(hour=NEWS_ANCHOR_HOUR, minute=0, second=0, microsecond=0)
    if now < anchor:
        anchor -= timedelta(days=1)
    elapsed_slots = int((now - anchor).total_seconds() // (NEWS_INTERVAL_HOURS * 3600))
    return anchor + timedelta(hours=elapsed_slots * NEWS_INTERVAL_HOURS)


async def reserve_news_publication(slot):
    slot_key = slot.strftime("%Y-%m-%dT%H:%M%z")
    promo_date = slot.date().isoformat()
    async with db_connect() as db:
        await db.execute("BEGIN IMMEDIATE")
        existing = await (await db.execute(
            "SELECT status,updated_at FROM news_publications WHERE slot_key=?", (slot_key,)
        )).fetchone()
        if existing and existing["status"] == "published":
            await db.rollback()
            return False, None, None
        if existing and existing["status"] in ("sending", "failed"):
            recent = await (await db.execute(
                "SELECT (julianday('now')-julianday(?))*86400 < 300 AS recent",
                (existing["updated_at"],)
            )).fetchone()
            if recent and recent["recent"]:
                await db.rollback()
                return False, None, None

        daily = await (await db.execute(
            "SELECT code,max_uses,announced_slot FROM news_daily_promos WHERE promo_date=?",
            (promo_date,)
        )).fetchone()
        if not daily:
            code = f"BOOST{slot.strftime('%y%m%d')}{secrets.token_hex(3).upper()}"
            max_uses = random.randint(1, 10)
            await db.execute(
                "INSERT INTO promo_codes(code,amount,max_uses) VALUES(?,5000,?)", (code,max_uses)
            )
            await db.execute(
                "INSERT INTO news_daily_promos(promo_date,code,max_uses,announced_slot) VALUES(?,?,?,NULL)",
                (promo_date,code,max_uses)
            )
            daily = {"code": code, "max_uses": max_uses, "announced_slot": None}

        announce_code = None
        announced_slot = daily["announced_slot"]
        if announced_slot == slot_key:
            announce_code = daily["code"]
        elif announced_slot is None:
            announce_code = daily["code"]
            await db.execute(
                "UPDATE news_daily_promos SET announced_slot=? WHERE promo_date=?",
                (slot_key,promo_date)
            )
        else:
            old_post = await (await db.execute(
                "SELECT status FROM news_publications WHERE slot_key=?", (announced_slot,)
            )).fetchone()
            if not old_post or old_post["status"] != "published":
                announce_code = daily["code"]
                await db.execute(
                    "UPDATE news_daily_promos SET announced_slot=? WHERE promo_date=?",
                    (slot_key,promo_date)
                )

        await db.execute(
            """INSERT INTO news_publications(slot_key,status,promo_code)
               VALUES(?,'sending',?)
               ON CONFLICT(slot_key) DO UPDATE SET status='sending',
                 promo_code=excluded.promo_code,updated_at=CURRENT_TIMESTAMP,last_error=NULL""",
            (slot_key,announce_code)
        )
        await db.commit()
    return True, announce_code, (daily["max_uses"] if announce_code else None)


async def mark_news_published(slot):
    slot_key = slot.strftime("%Y-%m-%dT%H:%M%z")
    async with db_connect() as db:
        await db.execute(
            "UPDATE news_publications SET status='published',published_at=CURRENT_TIMESTAMP,"
            "updated_at=CURRENT_TIMESTAMP,last_error=NULL WHERE slot_key=?", (slot_key,)
        )
        await db.commit()


async def mark_news_failed(slot, error):
    slot_key = slot.strftime("%Y-%m-%dT%H:%M%z")
    async with db_connect() as db:
        await db.execute(
            "UPDATE news_publications SET status='failed',updated_at=CURRENT_TIMESTAMP,"
            "last_error=? WHERE slot_key=?", (str(error)[:500],slot_key)
        )
        await db.commit()


def news_caption(slot, promo_code=None, promo_uses=None):
    slot_index = int(((slot.hour - NEWS_ANCHOR_HOUR) % 24) / NEWS_INTERVAL_HOURS)
    post_index = (slot.toordinal() + slot_index) % len(NEWS_POSTS)
    title, body = NEWS_POSTS[post_index]
    lines = [f"✨ <b>{title}</b>", "", body]
    if promo_code:
        lines.extend([
            "",
            "🎁 <b>ПРОМОКОД ДНЯ</b>",
            f"<code>{promo_code}</code> — <b>5 000 BOOST</b>. Лимит активаций: <b>{promo_uses}</b>.",
            "Открой в боте раздел «Промокоды» и введи код."
        ])
    lines.extend(["", '<a href="https://t.me/ProfitFlowinBot">Открыть BOOSTORA</a>'])
    return "\n".join(lines)


async def news_publisher_loop(bot: Bot):
    channel_ready = False
    last_permission_check = 0.0
    me = None
    while True:
        try:
            if me is None:
                me = await bot.get_me()
            now = datetime.now(NEWS_TIMEZONE)
            monotonic_now = time.monotonic()
            if not channel_ready and monotonic_now - last_permission_check >= 300:
                last_permission_check = monotonic_now
                try:
                    member = await bot.get_chat_member(NEWS_CHANNEL_ID, me.id)
                    channel_ready = member.status in ("administrator", "creator")
                    if getattr(member, "can_post_messages", True) is False:
                        channel_ready = False
                    if not channel_ready:
                        log.warning("BOOSTORA News publisher is waiting for channel admin/post permission")
                except Exception:
                    channel_ready = False
                    log.exception("Cannot verify BOOSTORA News channel permissions")
            if channel_ready:
                slot = news_slot_for(now)
                should_send, promo_code, promo_uses = await reserve_news_publication(slot)
                if should_send:
                    caption = news_caption(slot, promo_code, promo_uses)
                    seed = slot.toordinal() * 37 + slot.hour
                    photo = make_news_image(seed)
                    try:
                        await bot.send_photo(
                            chat_id=NEWS_CHANNEL_ID, photo=photo, caption=caption,
                            parse_mode="HTML"
                        )
                    except Exception as photo_error:
                        log.warning("BOOSTORA News photo failed; trying text post: %s", photo_error)
                        await bot.send_message(
                            chat_id=NEWS_CHANNEL_ID, text=caption, parse_mode="HTML"
                        )
                    await mark_news_published(slot)
                    log.info("BOOSTORA News post published for slot %s", slot.isoformat())
        except Exception as exc:
            log.exception("BOOSTORA News publisher loop failed")
            try:
                slot = news_slot_for(datetime.now(NEWS_TIMEZONE))
                await mark_news_failed(slot, exc)
            except Exception:
                log.exception("Could not mark BOOSTORA News slot as failed")
        await asyncio.sleep(60)




async def vip_reminder_loop(bot: Bot):
    while True:
        try:
            now = datetime.now(timezone.utc)
            deadline = (now + timedelta(days=VIP_REMINDER_DAYS)).isoformat()
            async with db_connect() as db:
                rows = await (await db.execute(
                    "SELECT user_id,vip_until FROM users WHERE vip_until>? AND vip_until<=?",
                    (now.isoformat(), deadline))).fetchall()
            for row in rows:
                async with db_connect() as db:
                    await db.execute("BEGIN IMMEDIATE")
                    cur = await db.execute(
                        "INSERT OR IGNORE INTO vip_reminders(user_id,vip_until) VALUES(?,?)",
                        (row["user_id"], row["vip_until"]))
                    await db.commit()
                if cur.rowcount:
                    try:
                        await bot.send_message(
                            row["user_id"],
                            "⏰ <b>BOOSTORA VIP скоро закончится</b>\n\n"
                            f"Подписка действует до <b>{html.escape(row['vip_until'][:10])}</b>. "
                            "Продли её заранее, чтобы сохранить VIP-преимущества.",
                            parse_mode="HTML",
                            reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
                                InlineKeyboardButton(text="👑 Продлить VIP", callback_data="vip")]]))
                    except Exception:
                        log.info("VIP reminder could not be delivered: user_id=%s", row["user_id"])
        except Exception:
            log.exception("VIP reminder loop failed")
        await asyncio.sleep(3600)


async def referral_weekly_reward_loop(bot: Bot):
    """Pay last week's top three referrers once; event keys make retries idempotent."""
    while True:
        try:
            today = datetime.now(timezone.utc).date()
            this_week = today - timedelta(days=today.weekday())
            previous_week = this_week - timedelta(days=7)
            start_s, end_s = previous_week.isoformat(), this_week.isoformat()
            notifications = []
            async with db_connect() as db:
                await db.execute("BEGIN IMMEDIATE")
                rows = await (await db.execute(
                    """SELECT e.referrer_id, COUNT(*) AS n
                       FROM growth_reward_events e
                       JOIN users u ON u.user_id=e.referrer_id
                       WHERE e.reward_type='referral_first_task'
                         AND date(e.created_at)>=? AND date(e.created_at)<?
                         AND u.banned=0
                       GROUP BY e.referrer_id
                       ORDER BY n DESC,e.referrer_id ASC LIMIT 3""",
                    (start_s, end_s)
                )).fetchall()
                for rank, row in enumerate(rows, 1):
                    amount = REFERRAL_WEEKLY_REWARDS[rank-1]
                    referrer_id = row["referrer_id"]
                    if await credit_growth_reward(
                        db, referrer_id, f"referral_weekly:{start_s}:{referrer_id}",
                        "referral_weekly", amount,
                        f"Еженедельная награда за {rank}-е место в реферальном рейтинге",
                        referrer_id=referrer_id
                    ):
                        notifications.append((referrer_id, amount, rank))
                await db.commit()
            for referrer_id, amount, rank in notifications:
                try:
                    await bot.send_message(
                        referrer_id,
                        f"🏆 Ты занял(а) <b>{rank}-е место</b> в реферальном ТОПе за прошлую неделю! "
                        f"Начислено <b>+{amount:,} BOOST</b>.",
                        parse_mode="HTML"
                    )
                except Exception:
                    log.info("Weekly referral reward notification could not be delivered")
        except Exception:
            log.exception("Referral weekly reward loop failed")
        await asyncio.sleep(3600)


async def main():
    if not BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN is not set in Railway Variables.")
    await init_db()
    bot = Bot(token=BOT_TOKEN)
    await resolve_required_chats(bot)
    reminder_task = asyncio.create_task(vip_reminder_loop(bot))
    referral_task = asyncio.create_task(referral_weekly_reward_loop(bot))
    news_task = asyncio.create_task(news_publisher_loop(bot))
    try:
        await bot.delete_webhook(drop_pending_updates=False)
        log.info("BOOSTORA with scheduled News publisher starting; admin configured=%s", bool(ADMIN_ID))
        await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
    finally:
        reminder_task.cancel()
        referral_task.cancel()
        news_task.cancel()
        for task in (reminder_task, referral_task, news_task):
            try:
                await task
            except asyncio.CancelledError:
                pass
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
