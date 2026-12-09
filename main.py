"""
Telegram earning bot starter (Python 3.11+, aiogram 3).
Features: product catalog, Telegram Stars payments, referral tracking, SQLite orders.
Set BOT_TOKEN and ADMIN_ID environment variables before running.

Install:
    pip install aiogram aiosqlite
Run:
    BOT_TOKEN="123:token" ADMIN_ID="123456789" python bot.py

Edit PRODUCTS below before launch. Telegram Stars are for digital goods/services.
"""
import asyncio
import os
import aiosqlite
from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart, Command
from aiogram.types import (
    Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton,
    LabeledPrice, PreCheckoutQuery
)

TOKEN = os.getenv("BOT_TOKEN")
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))
DB = "bot.sqlite3"

# Replace these examples with the digital product/service you actually sell.
PRODUCTS = {
    "guide": {"title": "Цифровой гайд", "description": "Полезный цифровой материал", "stars": 100},
    "service": {"title": "Консультация", "description": "Персональная онлайн-консультация", "stars": 250},
}

dp = Dispatcher()

async def init_db():
    async with aiosqlite.connect(DB) as db:
        await db.execute("""CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY, referrer INTEGER, joined_at TEXT DEFAULT CURRENT_TIMESTAMP
        )""")
        await db.execute("""CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, product_id TEXT,
            charge_id TEXT UNIQUE, stars INTEGER, paid_at TEXT DEFAULT CURRENT_TIMESTAMP
        )""")
        await db.commit()

def main_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🛍 Каталог", callback_data="catalog")],
        [InlineKeyboardButton(text="👥 Моя реферальная ссылка", callback_data="ref")],
        [InlineKeyboardButton(text="ℹ️ Помощь", callback_data="help")]
    ])

@dp.message(CommandStart())
async def start(message: Message, bot: Bot):
    args = message.text.split(maxsplit=1)
    referrer = None
    if len(args) > 1 and args[1].startswith("ref_"):
        try:
            candidate = int(args[1][4:])
            if candidate != message.from_user.id:
                referrer = candidate
        except ValueError:
            pass
    async with aiosqlite.connect(DB) as db:
        await db.execute("INSERT OR IGNORE INTO users(user_id, referrer) VALUES(?, ?)",
                         (message.from_user.id, referrer))
        await db.commit()
    await message.answer(
        "Добро пожаловать! Здесь можно выбрать и оплатить цифровой продукт.",
        reply_markup=main_kb()
    )

@dp.callback_query(F.data == "catalog")
async def catalog(call: CallbackQuery):
    rows = [[InlineKeyboardButton(
        text=f'{p["title"]} — ⭐ {p["stars"]}',
        callback_data=f"buy:{pid}"
    )] for pid, p in PRODUCTS.items()]
    await call.message.edit_text("Выберите продукт:", reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))
    await call.answer()

@dp.callback_query(F.data.startswith("buy:"))
async def buy(call: CallbackQuery, bot: Bot):
    pid = call.data.split(":", 1)[1]
    product = PRODUCTS.get(pid)
    if not product:
        await call.answer("Товар не найден", show_alert=True)
        return
    await bot.send_invoice(
        chat_id=call.from_user.id,
        title=product["title"],
        description=product["description"],
        payload=f"product:{pid}:user:{call.from_user.id}",
        currency="XTR",
        prices=[LabeledPrice(label=product["title"], amount=product["stars"])],
        provider_token=""
    )
    await call.answer()

@dp.pre_checkout_query()
async def pre_checkout(query: PreCheckoutQuery):
    await query.answer(ok=True)

@dp.message(F.successful_payment)
async def successful_payment(message: Message):
    payment = message.successful_payment
    payload = payment.invoice_payload.split(":")
    pid = payload[1] if len(payload) > 1 else "unknown"
    async with aiosqlite.connect(DB) as db:
        await db.execute(
            "INSERT OR IGNORE INTO orders(user_id, product_id, charge_id, stars) VALUES(?,?,?,?)",
            (message.from_user.id, pid, payment.telegram_payment_charge_id, payment.total_amount)
        )
        await db.commit()
    await message.answer("✅ Оплата прошла! Спасибо за покупку. Напишите администратору для получения товара.")

@dp.callback_query(F.data == "ref")
async def referral(call: CallbackQuery, bot: Bot):
    me = await bot.get_me()
    link = f"https://t.me/{me.username}?start=ref_{call.from_user.id}"
    async with aiosqlite.connect(DB) as db:
        cur = await db.execute("SELECT COUNT(*) FROM users WHERE referrer=?", (call.from_user.id,))
        count = (await cur.fetchone())[0]
    await call.message.answer(f"Ваша ссылка:\n{link}\n\nПриглашено пользователей: {count}")
    await call.answer()

@dp.callback_query(F.data == "help")
async def help_cb(call: CallbackQuery):
    await call.message.answer("Каталог — для покупки. По вопросам получения заказа: обратитесь к администратору.")
    await call.answer()

@dp.message(Command("stats"))
async def stats(message: Message):
    if message.from_user.id != ADMIN_ID:
        return
    async with aiosqlite.connect(DB) as db:
        users = (await (await db.execute("SELECT COUNT(*) FROM users")).fetchone())[0]
        orders, revenue = await (await db.execute(
            "SELECT COUNT(*), COALESCE(SUM(stars),0) FROM orders"
        )).fetchone()
    await message.answer(f"Пользователи: {users}\nОплаченные заказы: {orders}\nПолучено: ⭐ {revenue}")

async def main():
    if not TOKEN:
        raise RuntimeError("Set BOT_TOKEN environment variable.")
    await init_db()
    bot = Bot(TOKEN)
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
