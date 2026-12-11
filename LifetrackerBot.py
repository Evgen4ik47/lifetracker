
import os
import sqlite3
from datetime import datetime, date, timedelta
from telegram import Update, ReplyKeyboardMarkup, InlineKeyboardMarkup, InlineKeyboardButton
from telegram.ext import (
    Application, CommandHandler, MessageHandler,
    CallbackQueryHandler, ConversationHandler,
    ContextTypes, filters
)

TOKEN = '9046938781:AAEk9U-SREHPPagsRZsfRKiJF1YRuGHGs5s'
DB = "lifetracker.db"

WAIT, DELETE = 1, 2

MENU = ReplyKeyboardMarkup([
    ["📝 Заметка", "🏃 Тренировка"],
    ["🥗 Питание", "💧 Вода"],
    ["📚 Мои заметки", "🗑 Удалить заметку"],
    ["🔎 Поиск заметок", "📊 Мой день"],
    ["📅 Неделя", "❓ Помощь"]
], resize_keyboard=True)

BUTTONS = {
    "📝 Заметка", "🏃 Тренировка", "🥗 Питание",
    "💧 Вода", "📚 Мои заметки", "🗑 Удалить заметку",
    "🔎 Поиск заметок", "📊 Мой день",
    "📅 Неделя", "❓ Помощь"
}


def db():
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row

    c.executescript("""
    CREATE TABLE IF NOT EXISTS notes(
        user_id INTEGER,
        created_at TEXT,
        body TEXT
    );

    CREATE TABLE IF NOT EXISTS workouts(
        user_id INTEGER,
        created_at TEXT,
        activity TEXT,
        minutes INTEGER
    );

    CREATE TABLE IF NOT EXISTS meals(
        user_id INTEGER,
        created_at TEXT,
        body TEXT
    );

    CREATE TABLE IF NOT EXISTS water(
        user_id INTEGER,
        created_at TEXT,
        glasses INTEGER
    );
    """)

    c.commit()
    return c


def now():
    return datetime.now().isoformat(timespec="minutes")


def today(n=0):
    return (date.today() - timedelta(days=n)).isoformat()


async def start(u, c):
    c.user_data.clear()

    await u.message.reply_text(
        "Привет! Я LifeTracker ✨"
        "Заметки, тренировки, питание, вода и статистика."
        "Можешь свободно переключать разделы — "
        "кнопки меню не сохраняются как записи.",
        reply_markup=MENU
    )
    return WAIT


async def help_cmd(u, c):
    await u.effective_message.reply_text(
        "📝 Заметка — сохранить текст"
        "📚 Мои заметки — просмотр"
        "🗑 Удалить заметку — удалить выбранную"
        "🔎 Поиск — поиск по словам"
        "🏃 Тренировка — активность и минуты"
        "🥗 Питание — дневник"
        "💧 Вода — отметить стаканы"
        "📊 Мой день / 📅 Неделя — статистика"
        "/cancel — отменить действие",
        reply_markup=MENU
    )


async def cancel(u, c):
    c.user_data.clear()

    await u.effective_message.reply_text(
        "Отменено. Выбирай раздел 👇",
        reply_markup=MENU
    )
    return WAIT


async def list_notes(u, c, term=None):
    uid = u.effective_user.id

    with db() as x:
        if term:
            rows = x.execute(
                """SELECT rowid nid, created_at, body
                FROM notes
                WHERE user_id=? AND body LIKE ?
                ORDER BY rowid DESC LIMIT 20""",
                (uid, "%" + term + "%")
            ).fetchall()
        else:
            rows = x.execute(
                """SELECT rowid nid, created_at, body
                FROM notes
                WHERE user_id=?
                ORDER BY rowid DESC LIMIT 15""",
                (uid,)
            ).fetchall()

    if not rows:
        await u.effective_message.reply_text(
            "Заметок не найдено." if term else "Пока заметок нет.",
            reply_markup=MENU
        )
        return

    out = ["📚 Твои заметки:"]

    for r in rows:
        out.append(
            f"#{r['nid']} · {r['created_at'].replace('T', ' ')}"
            f"{r['body']}"
        )

    await u.effective_message.reply_text(
        "\n".join(out)[:4000],
        reply_markup=MENU
    )


async def delete_menu(u, c):
    with db() as x:
        rows = x.execute(
            """SELECT rowid nid, body FROM notes
            WHERE user_id=?
            ORDER BY rowid DESC LIMIT 15""",
            (u.effective_user.id,)
        ).fetchall()

    if not rows:
        await u.message.reply_text(
            "Удалять нечего — заметок пока нет.",
            reply_markup=MENU
        )
        return WAIT

    keys = []

    for r in rows:
        label = r["body"].replace("\n", " ")

        if len(label) > 35:
            label = label[:32] + "..."

        keys.append([
            InlineKeyboardButton(
                "🗑 " + label,
                callback_data=f"del:{r['nid']}"
            )
        ])

    keys.append([
        InlineKeyboardButton("Отмена", callback_data="del:cancel")
    ])

    await u.message.reply_text(
        "Выбери заметку для удаления:",
        reply_markup=InlineKeyboardMarkup(keys)
    )

    return DELETE


async def delete_cb(u, c):
    q = u.callback_query
    await q.answer()

    if q.data == "del:cancel":
        await q.edit_message_text("Удаление отменено.")
    else:
        nid = int(q.data.split(":")[1])

        with db() as x:
            cur = x.execute(
                "DELETE FROM notes WHERE rowid=? AND user_id=?",
                (nid, u.effective_user.id)
            )

        await q.edit_message_text(
            "✅ Заметка удалена."
            if cur.rowcount else "Заметка уже не найдена."
        )

    await q.message.reply_text(
        "Что делаем дальше?",
        reply_markup=MENU
    )

    return WAIT


async def summary(u, c, week=False):
    uid = u.effective_user.id
    start_date = today(6) if week else today()

    with db() as x:
        notes = x.execute(
            "SELECT COUNT(*) FROM notes WHERE user_id=? AND created_at>=?",
            (uid, start_date)
        ).fetchone()[0]

        w = x.execute(
            "SELECT activity, minutes FROM workouts WHERE user_id=? AND created_at>=?",
            (uid, start_date)
        ).fetchall()

        meals = x.execute(
            "SELECT body FROM meals WHERE user_id=? AND created_at>=?",
            (uid, start_date)
        ).fetchall()

        water = x.execute(
            "SELECT COALESCE(SUM(glasses),0) FROM water WHERE user_id=? AND created_at>=?",
            (uid, start_date)
        ).fetchone()[0]

    total = sum(r["minutes"] for r in w)

    title = "📅 За последние 7 дней" if week else "📊 Твой день"

    await u.message.reply_text(
        f"{title}"
        f"📝 Заметок: {notes}"
        f"🏃 Активностей: {len(w)} · {total} мин."
        f"🥗 Записей питания: {len(meals)}"
        f"💧 Отмечено воды: {water} стак.",
        reply_markup=MENU
    )


async def handle(u, c):
    t = u.message.text.strip()
    uid = u.effective_user.id

    if t in BUTTONS:
        c.user_data.pop("mode", None)
        c.user_data.pop("activity", None)

        if t == "📝 Заметка":
            c.user_data["mode"] = "note"
            await u.message.reply_text("Напиши текст заметки. Для отмены /cancel.")

        elif t == "🏃 Тренировка":
            c.user_data["mode"] = "activity"
            await u.message.reply_text("Какую активность записать?")

        elif t == "🥗 Питание":
            c.user_data["mode"] = "food"
            await u.message.reply_text("Что хочешь записать?")

        elif t == "💧 Вода":
            c.user_data["mode"] = "water"
            await u.message.reply_text("Сколько стаканов воды отметить? Введи число от 1 до 30.")

        elif t == "📚 Мои заметки":
            await list_notes(u, c)

        elif t == "🗑 Удалить заметку":
            return await delete_menu(u, c)

        elif t == "🔎 Поиск заметок":
            c.user_data["mode"] = "search"
            await u.message.reply_text("Напиши слово или фразу для поиска.")

        elif t == "📊 Мой день":
            await summary(u, c)

        elif t == "📅 Неделя":
            await summary(u, c, True)

        elif t == "❓ Помощь":
            await help_cmd(u, c)

        return WAIT

    mode = c.user_data.get("mode")

    if not mode:
        await u.message.reply_text(
            "Выбери действие в меню 👇",
            reply_markup=MENU
        )
        return WAIT

    if mode == "note":
        with db() as x:
            x.execute(
                "INSERT INTO notes VALUES(?,?,?)",
                (uid, now(), t)
            )

        c.user_data.pop("mode", None)
        await u.message.reply_text("✅ Заметка сохранена!", reply_markup=MENU)

    elif mode == "activity":
        c.user_data["activity"] = t
        c.user_data["mode"] = "minutes"
        await u.message.reply_text("Сколько минут длилась активность?")

    elif mode == "minutes":
        try:
            mins = int(t)
            if not 1 <= mins <= 1440:
                raise ValueError
        except ValueError:
            await u.message.reply_text("Введи число от 1 до 1440.")
            return WAIT

        with db() as x:
            x.execute(
                "INSERT INTO workouts VALUES(?,?,?,?)",
                (uid, now(), c.user_data.pop("activity", "Активность"), mins)
            )

        c.user_data.pop("mode", None)
        await u.message.reply_text("💪 Тренировка записана!", reply_markup=MENU)

    elif mode == "food":
        with db() as x:
            x.execute(
                "INSERT INTO meals VALUES(?,?,?)",
                (uid, now(), t)
            )

        c.user_data.pop("mode", None)
        await u.message.reply_text("🥗 Запись сохранена!", reply_markup=MENU)

    elif mode == "water":
        try:
            n = int(t)
            if not 1 <= n <= 30:
                raise ValueError
        except ValueError:
            await u.message.reply_text("Введи число от 1 до 30.")
            return WAIT

        with db() as x:
            x.execute(
                "INSERT INTO water VALUES(?,?,?)",
                (uid, now(), n)
            )

        c.user_data.pop("mode", None)
        await u.message.reply_text("💧 Записал!", reply_markup=MENU)

    elif mode == "search":
        c.user_data.pop("mode", None)
        await list_notes(u, c, t)

    return WAIT


def main():
    if not TOKEN:
        raise RuntimeError(
            "Не задан BOT_TOKEN. Укажи токен в переменной окружения BOT_TOKEN."
        )

    db().close()

    app = Application.builder().token(TOKEN).build()

    conv = ConversationHandler(
        entry_points=[
            CommandHandler("start", start),
            MessageHandler(filters.TEXT & ~filters.COMMAND, handle)
        ],
        states={
            WAIT: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, handle),
                CallbackQueryHandler(delete_cb, pattern=r"^del:")
            ],
            DELETE: [
                CallbackQueryHandler(delete_cb, pattern=r"^del:")
            ]
        },
        fallbacks=[
            CommandHandler("cancel", cancel),
            CommandHandler("help", help_cmd)
        ],
        allow_reentry=True
    )

    app.add_handler(conv)
    app.add_handler(CommandHandler("help", help_cmd))
    app.add_handler(CommandHandler("cancel", cancel))

    print("LifeTracker Pro запущен. Для остановки нажми Ctrl+C.")
    app.run_polling()


if __name__ == "__main__":
    main()
