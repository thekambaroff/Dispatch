import asyncio
import os
import sqlite3
import time
from datetime import datetime
from zoneinfo import ZoneInfo

from aiogram import Bot, Dispatcher, F
from aiogram.types import (Message, CallbackQuery, InlineKeyboardMarkup,
                           InlineKeyboardButton, ReplyKeyboardMarkup, KeyboardButton)

TOKEN = os.getenv("BOT_TOKEN", "9056242306:AAFXaGR5xoXkQyJUZQX5eClOcrhmSR-AIdE")
TZ = ZoneInfo("Asia/Tashkent")
SHIFT_HOURS = (1, 9, 17)
CONFIRM_SECONDS = 10 * 60

EMAILS = [
    "foks.logistics@gmail.com",
    "Adamunited.us@gmail.com",
    "Adamunited.us+1@gmail.com",
    "Adamunited.us+2@gmail.com",
]

db = sqlite3.connect("bot.db")
db.executescript("""
CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, nick TEXT);
CREATE TABLE IF NOT EXISTS emails(
    id INTEGER PRIMARY KEY, user_id INTEGER, since REAL, deadline REAL);
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT);
""")
for i in range(len(EMAILS)):
    db.execute("INSERT OR IGNORE INTO emails(id) VALUES(?)", (i,))
db.commit()

dp = Dispatcher()

MENU = ReplyKeyboardMarkup(resize_keyboard=True, keyboard=[
    [KeyboardButton(text="📧 Gmail tanlash"), KeyboardButton(text="📊 Status")],
    [KeyboardButton(text="🔓 Bo'shatish")],
])


def get_user(uid):
    return db.execute("SELECT nick FROM users WHERE id=?", (uid,)).fetchone()


def rows():
    return db.execute("""SELECT e.id, e.user_id, u.nick, e.since
                         FROM emails e LEFT JOIN users u ON u.id=e.user_id
                         ORDER BY e.id""").fetchall()


def email_keyboard():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"{'🔴' if uid else '🟢'} {EMAILS[i]}",
                              callback_data=f"take:{i}")]
        for i, uid, _, _ in rows()
    ])


def status_text():
    lines = ["📊 Gmail holati:\n"]
    for i, uid, nick, since in rows():
        if uid:
            t = datetime.fromtimestamp(since, TZ).strftime("%d.%m %H:%M")
            lines.append(f"🔴 {EMAILS[i]}\n     Band: {nick} ({t} dan)")
        else:
            lines.append(f"🟢 {EMAILS[i]}\n     Bo'sh")
    return "\n".join(lines)


def release(uid):
    cur = db.execute("""UPDATE emails SET user_id=NULL, since=NULL, deadline=NULL
                        WHERE user_id=?""", (uid,))
    db.commit()
    return cur.rowcount


@dp.message(F.chat.type == "private")
async def on_message(m: Message):
    uid, text = m.from_user.id, (m.text or "").strip()
    user = get_user(uid)

    if user is None:
        db.execute("INSERT INTO users(id) VALUES(?)", (uid,))
        db.commit()
        await m.answer("Salom! Nickingizni yozing:")
        return

    if user[0] is None:
        if not 2 <= len(text) <= 20 or text.startswith("/"):
            await m.answer("Nick 2-20 ta belgidan iborat bo'lsin:")
            return
        db.execute("UPDATE users SET nick=? WHERE id=?", (text, uid))
        db.commit()
        await m.answer(f"Ro'yxatdan o'tdingiz, {text}!", reply_markup=MENU)
        await m.answer("Hozir qaysi Gmailni ishlatyapsiz?",
                       reply_markup=email_keyboard())
        return

    if text == "📊 Status":
        await m.answer(status_text(), reply_markup=MENU)
    elif text == "🔓 Bo'shatish":
        msg = "Gmail bo'shatildi ✅" if release(uid) else "Sizda band Gmail yo'q."
        await m.answer(msg, reply_markup=MENU)
    elif text == "📧 Gmail tanlash":
        await m.answer("Qaysi Gmailni ishlatyapsiz?", reply_markup=email_keyboard())
    else:
        await m.answer("Menyudan tanlang 👇", reply_markup=MENU)


@dp.callback_query(F.data.startswith("take:"))
async def take(c: CallbackQuery):
    uid, i = c.from_user.id, int(c.data.split(":")[1])
    user = get_user(uid)
    if not user or not user[0]:
        await c.answer("Avval /start bosib ro'yxatdan o'ting", show_alert=True)
        return

    owner = db.execute("SELECT user_id FROM emails WHERE id=?", (i,)).fetchone()[0]
    if owner == uid:
        await c.answer("Bu Gmail allaqachon sizda")
        return
    if owner:
        await c.answer("❌ Bu Gmail band!", show_alert=True)
        return

    release(uid)  # bir odamda faqat bitta Gmail
    db.execute("UPDATE emails SET user_id=?, since=?, deadline=NULL WHERE id=?",
               (uid, time.time(), i))
    db.commit()
    await c.message.edit_text(f"✅ Siz tanladingiz: {EMAILS[i]}\nStatus: 🔴 Band")
    await c.answer()


@dp.callback_query(F.data.startswith("ok:"))
async def confirm(c: CallbackQuery):
    i = int(c.data.split(":")[1])
    cur = db.execute("""UPDATE emails SET deadline=NULL
                        WHERE id=? AND user_id=? AND deadline>?""",
                     (i, c.from_user.id, time.time()))
    db.commit()
    if cur.rowcount:
        await c.message.edit_text(f"✅ Tasdiqlandi: {EMAILS[i]}")
    else:
        await c.message.edit_text("⌛ Bu so'rov eskirgan. Statusni tekshiring.")
    await c.answer()


@dp.callback_query(F.data == "free")
async def free(c: CallbackQuery):
    release(c.from_user.id)
    await c.message.edit_text("🔓 Gmail bo'shatildi.")
    await c.answer()


async def send(bot, uid, text, kb=None):
    try:
        await bot.send_message(uid, text, reply_markup=kb)
    except Exception as e:
        print("Yuborilmadi:", uid, e)


async def ask_shift(bot):
    busy = db.execute("SELECT id, user_id FROM emails WHERE user_id IS NOT NULL").fetchall()
    for i, uid in busy:
        db.execute("UPDATE emails SET deadline=? WHERE id=? AND user_id=?",
                   (time.time() + CONFIRM_SECONDS, i, uid))
        db.commit()
        kb = InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="✅ Ha", callback_data=f"ok:{i}"),
            InlineKeyboardButton(text="❌ Yo'q", callback_data="free"),
        ]])
        await send(bot, uid, f"🔄 Shift almashdi!\n{EMAILS[i]} ni haliyam ishlatyapsizmi?\n"
                             "10 minut ichida tasdiqlang.", kb)


async def scheduler(bot):
    while True:
        now = datetime.now(TZ)
        slot = now.strftime("%Y-%m-%d-%H")
        last = db.execute("SELECT value FROM meta WHERE key='slot'").fetchone()
        if now.hour in SHIFT_HOURS and now.minute < 5 and (not last or last[0] != slot):
            db.execute("INSERT OR REPLACE INTO meta VALUES('slot', ?)", (slot,))
            db.commit()
            await ask_shift(bot)

        expired = db.execute("SELECT id, user_id FROM emails WHERE deadline<=?",
                             (time.time(),)).fetchall()
        for i, uid in expired:
            release(uid)
            await send(bot, uid, f"⌛ Tasdiqlanmadi. {EMAILS[i]} bandlikdan chiqarildi.")

        await asyncio.sleep(15)


async def main():
    bot = Bot(TOKEN)
    task = asyncio.create_task(scheduler(bot))
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())