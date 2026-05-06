import telebot
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton
import sqlite3
import datetime
import time
import hashlib
import sys
import logging
import random
import string
from datetime import timedelta

# ===== НАСТРОЙКИ =====
TOKEN = "8341799576:AAG500x6fxx97eexsfcqYhH9MDiRjpKXRmI"
ADMIN_ID = 5108310001
CHANNEL_USERNAME = "@dausi_vpn"  # ЗАМЕНИТЕ НА ВАШ КАНАЛ
CHANNEL_URL = "https://t.me/dausi_vpn"  # ЗАМЕНИТЕ НА ССЫЛКУ ВАШЕГО КАНАЛА

# Тарифы
PLANS = {
    "1m": {"name": "1 месяц", "price": 79, "days": 30, "emoji": "📆"},
    "3m": {"name": "3 месяца", "price": 199, "days": 90, "emoji": "📅"},
    "8m": {"name": "8 месяцев", "price": 550, "days": 240, "emoji": "🗓️"}
}

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

bot = telebot.TeleBot(TOKEN)

# ==== БАЗА ДАННЫХ ====
def init_db():
    conn = sqlite3.connect('depous_vpn.db')
    c = conn.cursor()
    c.execute('''CREATE TABLE IF NOT EXISTS users (
        user_id INTEGER PRIMARY KEY,
        username TEXT,
        first_name TEXT,
        subscribe_date TEXT,
        expire_date TEXT,
        vpn_key TEXT,
        is_active INTEGER DEFAULT 1
    )''')
    
    for col in ['first_name', 'vpn_key', 'is_active']:
        try:
            c.execute(f"ALTER TABLE users ADD COLUMN {col} TEXT")
        except sqlite3.OperationalError:
            pass
    
    c.execute('''CREATE TABLE IF NOT EXISTS payments (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        plan TEXT,
        amount INTEGER,
        date TEXT,
        status TEXT DEFAULT 'pending'
    )''')
    
    conn.commit()
    conn.close()
    print("✅ База данных Depous VPN готова")

init_db()

# ==== ФУНКЦИИ ПРОВЕРКИ ПОДПИСКИ ====
def check_channel_subscription(user_id):
    try:
        chat_member = bot.get_chat_member(CHANNEL_USERNAME, user_id)
        return chat_member.status in ['member', 'administrator', 'creator']
    except:
        return False

def get_subscription_keyboard():
    markup = InlineKeyboardMarkup(row_width=1)
    markup.add(
        InlineKeyboardButton("📢 ПОДПИСАТЬСЯ НА КАНАЛ", url=CHANNEL_URL),
        InlineKeyboardButton("🔄 ПРОВЕРИТЬ ПОДПИСКУ", callback_data="check_subscription")
    )
    return markup

# ==== ПОЛЬЗОВАТЕЛЬСКИЕ ФУНКЦИИ ====
def create_or_update_user(user_id, username, first_name):
    conn = sqlite3.connect('depous_vpn.db')
    c = conn.cursor()
    c.execute("""
        INSERT OR REPLACE INTO users (user_id, username, first_name, subscribe_date)
        VALUES (?, ?, ?, ?)
    """, (user_id, username or "", first_name or "", datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
    conn.commit()
    conn.close()

def get_user_subscription(user_id):
    conn = sqlite3.connect('depous_vpn.db')
    c = conn.cursor()
    c.execute("SELECT expire_date, vpn_key FROM users WHERE user_id = ?", (user_id,))
    result = c.fetchone()
    conn.close()
    
    if result and result[0]:
        expire_date = datetime.datetime.strptime(result[0], "%Y-%m-%d %H:%M:%S")
        if expire_date > datetime.datetime.now():
            return {"has_subscription": True, "expire_date": expire_date, "key": result[1]}
    return {"has_subscription": False, "expire_date": None, "key": None}

def activate_subscription(user_id, plan_key):
    plan = PLANS[plan_key]
    expire_date = datetime.datetime.now() + timedelta(days=plan["days"])
    vpn_key = generate_vpn_key(user_id)
    
    conn = sqlite3.connect('depous_vpn.db')
    c = conn.cursor()
    c.execute("""
        UPDATE users 
        SET expire_date = ?, vpn_key = ?, is_active = 1
        WHERE user_id = ?
    """, (expire_date.strftime("%Y-%m-%d %H:%M:%S"), vpn_key, user_id))
    conn.commit()
    conn.close()
    
    return expire_date, vpn_key

def generate_vpn_key(user_id):
    unique_string = f"{user_id}{datetime.datetime.now().timestamp()}{''.join(random.choices(string.ascii_uppercase + string.digits, k=6))}"
    return f"DEPOUS-{hashlib.md5(unique_string.encode()).hexdigest()[:12].upper()}"

def add_payment(user_id, plan_key):
    plan = PLANS[plan_key]
    conn = sqlite3.connect('depous_vpn.db')
    c = conn.cursor()
    c.execute("""
        INSERT INTO payments (user_id, plan, amount, date, status)
        VALUES (?, ?, ?, ?, ?)
    """, (user_id, plan["name"], plan["price"], datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "paid"))
    conn.commit()
    conn.close()

# ==== КЛАВИАТУРЫ ====
def get_main_keyboard():
    markup = InlineKeyboardMarkup(row_width=2)
    markup.add(
        InlineKeyboardButton("🛒 КУПИТЬ VPN", callback_data="buy"),
        InlineKeyboardButton("🔑 МОЙ КЛЮЧ", callback_data="my_key")
    )
    markup.add(
        InlineKeyboardButton("📊 ПРОВЕРИТЬ ПОДПИСКУ", callback_data="check_subscription"),
        InlineKeyboardButton("❓ ПОМОЩЬ", callback_data="help")
    )
    return markup

def get_plans_keyboard():
    markup = InlineKeyboardMarkup(row_width=1)
    for key, plan in PLANS.items():
        markup.add(InlineKeyboardButton(f"{plan['emoji']} {plan['name']} - {plan['price']}₽", callback_data=f"select_plan_{key}"))
    markup.add(InlineKeyboardButton("🔙 НАЗАД", callback_data="back_to_main"))
    return markup

def get_payment_keyboard(plan_key):
    markup = InlineKeyboardMarkup(row_width=1)
    markup.add(
        InlineKeyboardButton("✅ Я ОПЛАТИЛ", callback_data=f"confirm_payment_{plan_key}"),
        InlineKeyboardButton("🔙 НАЗАД", callback_data="back_to_plans")
    )
    return markup

def get_back_keyboard():
    markup = InlineKeyboardMarkup()
    markup.add(InlineKeyboardButton("🔙 НАЗАД", callback_data="back_to_main"))
    return markup

# ==== ОТПРАВКА СООБЩЕНИЙ ====
def send_subscription_required(message):
    text = (
        "🚫 ДОСТУП ЗАПРЕЩЁН!\n\n"
        "Для использования бота Depous VPN необходимо подписаться на наш канал:\n"
        f"{CHANNEL_URL}\n\n"
        "После подписки нажмите кнопку проверки ниже"
    )
    bot.send_message(message.chat.id, text, reply_markup=get_subscription_keyboard())

def send_welcome(message):
    user = message.from_user
    create_or_update_user(user.id, user.username, user.first_name)
    
    text = (
        f"🌟 ДОБРО ПОЖАЛОВАТЬ В DEPOUS VPN! 🌟\n\n"
        f"👋 Привет, {user.first_name}!\n\n"
        "🔒 Ваша безопасность - наша забота\n\n"
        "✅ Анонимный и быстрый VPN\n"
        "✅ Безлимитный трафик\n"
        "✅ Высокая скорость\n"
        "✅ Поддержка 24/7\n\n"
        "👉 Выберите действие в меню ниже"
    )
    bot.send_message(message.chat.id, text, reply_markup=get_main_keyboard())

def send_my_key(message):
    user_id = message.from_user.id
    subscription = get_user_subscription(user_id)
    
    if subscription["has_subscription"]:
        days_left = (subscription["expire_date"] - datetime.datetime.now()).days
        text = (
            "🔑 ВАША ПОДПИСКА DEPOUS VPN 🔑\n\n"
            f"📅 Действительна до: {subscription['expire_date'].strftime('%d.%m.%Y')}\n"
            f"⏰ Осталось дней: {days_left}\n\n"
            f"🔐 Ваш VPN ключ:\n{subscription['key']}"
        )
    else:
        text = "⛔ НЕТ АКТИВНОЙ ПОДПИСКИ\n\nНажмите кнопку КУПИТЬ VPN в главном меню."
    
    bot.send_message(message.chat.id, text, reply_markup=get_back_keyboard())

def send_payment_info(message, plan_key):
    plan = PLANS[plan_key]
    text = (
        f"💳 ОПЛАТА ТАРИФА DEPOUS VPN {plan['name']}\n\n"
        f"💰 Сумма: {plan['price']}₽\n\n"
        "🏦 РЕКВИЗИТЫ ДЛЯ ОПЛАТЫ:\n"
        "2200701238687989\n"
        "Т-Банк\n\n"
        "⚠️ После оплаты нажмите кнопку ниже"
    )
    bot.send_message(message.chat.id, text, reply_markup=get_payment_keyboard(plan_key))

def send_key_message(message, expire_date, vpn_key):
    days_left = (expire_date - datetime.datetime.now()).days
    
    text = (
        f"🔐 ВАШ VPN КЛЮЧ DEPOUS VPN ГОТОВ! 🔐\n\n"
        f"{vpn_key}\n\n"
        f"📅 Действителен до: {expire_date.strftime('%d.%m.%Y')}\n"
        f"⏰ Осталось дней: {days_left}\n\n"
        "📖 ИНСТРУКЦИЯ ПО ПОДКЛЮЧЕНИЮ:\n"
        "1️⃣ Скачайте приложение Happ\n"
        "2️⃣ Нажмите на кнопку '+' в приложении\n"
        "3️⃣ Выберите 'вставить из буфера обмена'\n"
        "4️⃣ Скопируйте и вставьте полученный ключ\n"
        "5️⃣ Нажмите 'Подключиться'\n\n"
        "✅ ГОТОВО! Ваше соединение защищено Depous VPN!\n\n"
        "👨‍💻 Поддержка: @depous_vpn"
    )
    bot.send_message(message.chat.id, text)

def send_help(message):
    text = (
        "❓ ПОМОЩЬ DEPOUS VPN ❓\n\n"
        "1️⃣ Выберите тариф в меню КУПИТЬ VPN\n"
        "2️⃣ Оплатите на карту: 2200701238687989\n"
        "3️⃣ Нажмите кнопку Я ОПЛАТИЛ\n"
        "4️⃣ Получите VPN ключ\n\n"
        "📌 ВОПРОСЫ И ПРОБЛЕМЫ:\n"
        "👨‍💻 Поддержка: @depous_vpn\n\n"
        "⚡ Обычно ответ приходит в течение 5-15 минут"
    )
    bot.send_message(message.chat.id, text, reply_markup=get_back_keyboard())

def send_admin_notification(user, plan_key):
    plan = PLANS[plan_key]
    text = (
        f"💰 НОВАЯ ОПЛАТА DEPOUS VPN!\n\n"
        f"👤 Пользователь: @{user.username or 'нет'}\n"
        f"🆔 ID: {user.id}\n"
        f"📦 Тариф: {plan['name']}\n"
        f"💰 Сумма: {plan['price']}₽\n"
        f"📅 Время: {datetime.datetime.now().strftime('%d.%m.%Y %H:%M:%S')}"
    )
    try:
        bot.send_message(ADMIN_ID, text)
    except:
        pass

# ==== ОБРАБОТЧИКИ ====
@bot.message_handler(commands=['start'])
def handle_start(message):
    if not check_channel_subscription(message.from_user.id):
        send_subscription_required(message)
        return
    send_welcome(message)

@bot.callback_query_handler(func=lambda call: True)
def handle_callback(call):
    user_id = call.from_user.id
    
    if call.data != "check_subscription" and not check_channel_subscription(user_id):
        bot.answer_callback_query(call.id, "❌ Подпишитесь на канал Depous VPN!", show_alert=True)
        return
    
    if call.data == "check_subscription":
        if check_channel_subscription(user_id):
            bot.answer_callback_query(call.id, "✅ Подписка подтверждена!")
            bot.edit_message_text("✅ Доступ к Depous VPN открыт!", call.message.chat.id, call.message.message_id)
            send_welcome(call.message)
        else:
            bot.answer_callback_query(call.id, "❌ Вы не подписаны на канал!", show_alert=True)
    
    elif call.data == "buy":
        bot.edit_message_text("💎 ВЫБЕРИТЕ ТАРИФ DEPOUS VPN", call.message.chat.id, call.message.message_id, reply_markup=get_plans_keyboard())
    
    elif call.data == "my_key":
        send_my_key(call.message)
    
    elif call.data == "help":
        send_help(call.message)
    
    elif call.data == "back_to_main":
        bot.edit_message_text("🏠 ГЛАВНОЕ МЕНЮ DEPOUS VPN", call.message.chat.id, call.message.message_id, reply_markup=get_main_keyboard())
    
    elif call.data == "back_to_plans":
        bot.edit_message_text("💎 ВЫБЕРИТЕ ТАРИФ DEPOUS VPN", call.message.chat.id, call.message.message_id, reply_markup=get_plans_keyboard())
    
    elif call.data.startswith("select_plan_"):
        plan_key = call.data.replace("select_plan_", "")
        send_payment_info(call.message, plan_key)
    
    elif call.data.startswith("confirm_payment_"):
        plan_key = call.data.replace("confirm_payment_", "")
        expire_date, vpn_key = activate_subscription(user_id, plan_key)
        add_payment(user_id, plan_key)
        send_key_message(call.message, expire_date, vpn_key)
        send_admin_notification(call.from_user, plan_key)
        bot.answer_callback_query(call.id, "✅ Оплата подтверждена! Ключ Depous VPN отправлен.")
    
    bot.answer_callback_query(call.id)

# ==== ЗАПУСК ====
if __name__ == "__main__":
    print("=" * 50)
    print("🤖 DEPOUS VPN БОТ")
    print("=" * 50)
    
    try:
        bot_info = bot.get_me()
        print(f"✅ Бот запущен: @{bot_info.username}")
        print(f"📢 Канал: {CHANNEL_USERNAME}")
        print("🚀 Depous VPN готов к работе!")
    except Exception as e:
        print(f"❌ Ошибка: {e}")
        print("💡 Включите Cloudflare WARP или другой VPN")
        sys.exit(1)
    
    while True:
        try:
            bot.infinity_polling(timeout=60)
        except Exception as e:
            print(f"⚠️ Ошибка: {e}")
            time.sleep(10)