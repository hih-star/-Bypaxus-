import asyncio
import logging
import sqlite3
import re
from datetime import datetime, timedelta
from aiogram import Bot, Dispatcher, types, F

logging.basicConfig(level=logging.INFO)

# ⚙️ Твои данные автоматически успешно внесены в код:
TOKEN = "8976382006:AAHQH5__zz-IWAbPqctSAbyCCAl0sP-ejy0"  
OWNER_ID = 2086855964     

bot = Bot(token=TOKEN)
dp = Dispatcher()

conn = sqlite3.connect("chat_manager.db", check_same_thread=False)
cursor = conn.cursor()

# Создание таблиц базы данных
cursor.execute('''CREATE TABLE IF NOT EXISTS users (
    user_id INTEGER PRIMARY KEY, username TEXT, game_nick TEXT, ds_nick TEXT, lock_change INTEGER DEFAULT 0, last_activity TEXT
)''')
cursor.execute('''CREATE TABLE IF NOT EXISTS moderators (user_id INTEGER PRIMARY KEY)''')
cursor.execute('''CREATE TABLE IF NOT EXISTS message_logs (user_id INTEGER, timestamp TEXT)''')
conn.commit()

def is_owner(user_id: int) -> bool: return user_id == OWNER_ID
def is_moderator(user_id: int) -> bool:
    if is_owner(user_id): return True
    cursor.execute("SELECT 1 FROM moderators WHERE user_id = ?", (user_id,))
    return cursor.fetchone() is not None

def log_activity(user_id: int, username: str):
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    cursor.execute("INSERT INTO message_logs (user_id, timestamp) VALUES (?, ?)", (user_id, now_str))
    if username.startswith("@"):
        cursor.execute("""
            INSERT INTO users (user_id, username, last_activity) VALUES (?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET username = ?, last_activity = ?
        """, (user_id, username.lower(), now_str, username.lower(), now_str))
    conn.commit()

def get_stats(user_id: int):
    now = datetime.now()
    day = (now - timedelta(days=1)).strftime("%Y-%m-%d %H:%M:%S")
    week = (now - timedelta(weeks=1)).strftime("%Y-%m-%d %H:%M:%S")
    month = (now - timedelta(days=30)).strftime("%Y-%m-%d %H:%M:%S")
    cursor.execute("SELECT COUNT(*) FROM message_logs WHERE user_id = ? AND timestamp >= ?", (user_id, day))
    d = cursor.fetchone()[0]
    cursor.execute("SELECT COUNT(*) FROM message_logs WHERE user_id = ? AND timestamp >= ?", (user_id, week))
    w = cursor.fetchone()[0]
    cursor.execute("SELECT COUNT(*) FROM message_logs WHERE user_id = ? AND timestamp >= ?", (user_id, month))
    m = cursor.fetchone()[0]
    return d, w, m

def find_user_by_mention(text: str):
    match = re.search(r"@\w+", text)
    if not match: return None, None
    uname = match.group(0).lower()
    cursor.execute("SELECT user_id FROM users WHERE username = ?", (uname,))
    row = cursor.fetchone()
    return (row[0], uname) if row else (None, uname)

def parse_time(text: str) -> int:
    match = re.search(r"(\d+)([мчд])", text.lower())
    if not match: return 0
    val, unit = int(match.group(1)), match.group(2)
    if unit == 'м': return val
    if unit == 'ч': return val * 60
    if unit == 'д': return val * 1440
    return 0

@dp.message.middleware()
async def track_messages(handler, event: types.Message, data):
    if event.from_user and not event.from_user.is_bot:
        uname = f"@{event.from_user.username}" if event.from_user.username else event.from_user.full_name
        log_activity(event.from_user.id, uname)
    return await handler(event, data)

# --- УПРАВЛЕНИЕ МОДЕРАТОРАМИ ---
@dp.message(F.text.startswith("!модератор!"))
async def add_mod(message: types.Message):
    if not is_owner(message.from_user.id): return
    t_id, uname = find_user_by_mention(message.text)
    if not t_id and message.reply_to_message: t_id = message.reply_to_message.from_user.id
    if not t_id: return await message.reply("❌ Пользователь не найден в базе бота. Он должен написать хоть одно сообщение в этот чат.")
    
    cursor.execute("INSERT OR IGNORE INTO moderators (user_id) VALUES (?)", (t_id,))
    conn.commit()
    await message.reply("✅ Пользователь назначен модератором.")

# --- СИСТЕМА НАКАЗАНИЙ ---
@dp.message(F.text.startswith("!мут"))
async def mute_user(message: types.Message):
    if not is_moderator(message.from_user.id): return
    t_id, _ = find_user_by_mention(message.text)
    if not t_id and message.reply_to_message: t_id = message.reply_to_message.from_user.id
    if not t_id: return await message.reply("❌ Укажите пользователя через @username или ответом на его сообщение.")
    
    minutes = parse_time(message.text) or 15
    until = datetime.now() + timedelta(minutes=minutes)
    try:
        await bot.restrict_chat_member(chat_id=message.chat.id, user_id=t_id, permissions=types.ChatPermissions(can_send_messages=False), until_date=until)
        await message.reply(f"🤫 Пользователю выдан мут на {minutes} мин.")
    except Exception: await message.reply("Не удалось выдать мут. Проверьте права бота.")

@dp.message(F.text.startswith("!бан"))
async def ban_user(message: types.Message):
    if not is_moderator(message.from_user.id): return
    t_id, _ = find_user_by_mention(message.text)
    if not t_id and message.reply_to_message: t_id = message.reply_to_message.from_user.id
    if not t_id: return await message.reply("❌ Укажите пользователя.")
    
    minutes = parse_time(message.text) or 1440
    until = datetime.now() + timedelta(minutes=minutes)
    try:
        await bot.ban_chat_member(chat_id=message.chat.id, user_id=t_id, until_date=until)
        await message.reply("🔨 Нарушитель успешно забанен.")
    except Exception: await message.reply("Не удалось забанить пользователя.")

# --- УПРАВЛЕНИЕ АНКЕТАМИ ---
@dp.message(F.text.startswith("!заблокировать изменение!"))
async def lock_card(message: types.Message):
    if not is_moderator(message.from_user.id): return
    t_id, _ = find_user_by_mention(message.text)
    if not t_id and message.reply_to_message: t_id = message.reply_to_message.from_user.id
    if not t_id: return await message.reply("❌ Пользователь не найден.")
    
    cursor.execute("UPDATE users SET lock_change = 1 WHERE user_id = ?", (t_id,))
    conn.commit()
    await message.reply("🔒 Редактирование карты для этого игрока успешно заблокировано.")

@dp.message(F.text.startswith("+ник дс") | F.text.startswith("+ник сервер"))
async def set_profile_nick(message: types.Message):
    is_mod = is_moderator(message.from_user.id)
    t_id, uname = find_user_by_mention(message.text)
    
    if t_id or uname: 
        if not is_mod: return await message.reply("❌ Только модераторы могут принудительно менять чужие ники!")
        if not t_id: return await message.reply("❌ Этот юзернейм еще ни разу не писал в чат с момента запуска бота.")
        by_mod = True
    elif message.reply_to_message and is_mod: 
        t_id = message.reply_to_message.from_user.id
        by_mod = True
    else: 
        t_id = message.from_user.id
        by_mod = False

    if not by_mod:
        cursor.execute("SELECT lock_change FROM users WHERE user_id = ?", (t_id,))
        res = cursor.fetchone()
        if res and res[0] == 1: return await message.reply("❌ Модераторы заблокировали вам возможность менять карту!")

    text = message.text
    clean_text = text.replace("+ник сервер", "").replace("+ник дс", "")
    if uname: clean_text = clean_text.replace(uname, "").replace(uname.upper(), "")
    val = clean_text.strip()

    if not val: return await message.reply("Никнейм не может быть пустым пространством!")

    field, f_name = ("game_nick", "Ник на сервере") if "+ник сервер" in text else ("ds_nick", "Ник в ДС")
    cursor.execute(f"UPDATE users SET {field} = ? WHERE user_id = ?", (val, t_id))
    conn.commit()
    await message.reply(f"✅ Данные обновлены! *{f_name}*: `{val}`", parse_mode="Markdown")

@dp.message(F.text.lower().startswith("кто ты"))
async def show_card(message: types.Message):
    t_id, _ = find_user_by_mention(message.text)
    if t_id:
        cursor.execute("SELECT username, game_nick, ds_nick, last_activity, lock_change FROM users WHERE user_id = ?", (t_id,))
        row = cursor.fetchone()
    elif message.reply_to_message:
        t_id = message.reply_to_message.from_user.id
        cursor.execute("SELECT username, game_nick, ds_nick, last_activity, lock_change FROM users WHERE user_id = ?", (t_id,))
        row = cursor.fetchone()
    else:
        t_id = message.from_user.id
        cursor.execute("SELECT username, game_nick, ds_nick, last_activity, lock_change FROM users WHERE user_id = ?", (t_id,))
        row = cursor.fetchone()

    if not row: return await message.reply("❌ Об этом пользователе еще нет записей в базе данных.")

    tg_nick, g_nick, d_nick, l_act, lock = row
    g_nick = g_nick or "Не указан"
    d_nick = d_nick or "Не указан"
    status = "🔒 Заблокирована" if lock == 1 else "🔓 Открыта"
    d_c, w_c, m_c = get_stats(t_id)

    card = (
        f"🪪 **КУРТКА ИГРОКА**\n━━━━━━━━━━━━━━━━━━\n"
        f"🔹 **Ник в ТГ:** {tg_nick}\n🔹 **Ник на сервере:** `{g_nick}`\n🔹 **Ник в ДС:** `{d_nick}`\n━━━━━━━━━━━━━━━━━━\n"
        f"📊 **Сообщений в:**\n• День: {d_c}\n• Неделю: {w_c}\n• Месяц: {m_c}\n━━━━━━━━━━━━━━━━━━\n"
        f"🕒 **Последний раз писал:** {l_act or 'Нет данных'}\n"
        f"⚙️ **Изменение карты:** {status}"
    )
    await message.reply(card, parse_mode="Markdown")

async def main():
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
