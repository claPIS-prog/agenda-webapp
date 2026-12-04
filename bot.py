import os
from fastapi import APIRouter, Request
from telegram import Update, ReplyKeyboardMarkup, KeyboardButton, WebAppInfo
from telegram.ext import Application, CommandHandler, MessageHandler, ContextTypes, filters

BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN") or os.environ.get("BOT_TOKEN") or ""
WEBAPP_BASE_URL = (
    os.environ.get("WEBAPP_URL")
    or os.environ.get("RENDER_EXTERNAL_URL")
    or "https://agenda-webapp.onrender.com"
).rstrip("/")

router = APIRouter()
telegram_app: Application | None = None


def build_main_keyboard(user_id: int | str | None = None) -> ReplyKeyboardMarkup:
    qs = f"?telegram_id={user_id}&user_id={user_id}" if user_id else ""
    rows = [
        [
            KeyboardButton("Nominativo", web_app=WebAppInfo(url=f"{WEBAPP_BASE_URL}/nominativi.html{qs}")),
            KeyboardButton("Lista"),
            KeyboardButton("Scadenza"),
        ],
        [
            KeyboardButton("Rinnovi"),
            KeyboardButton("Lista Rinnovi"),
            KeyboardButton("Note"),
        ],
        [
            KeyboardButton("Tabelle"),
            KeyboardButton("Sicurezza"),
            KeyboardButton("Contabilità"),
        ],
        [
            KeyboardButton("Personale", web_app=WebAppInfo(url=f"{WEBAPP_BASE_URL}/personale.html{qs}")),
            KeyboardButton("Files", web_app=WebAppInfo(url=f"{WEBAPP_BASE_URL}/index.html{qs}#moduloFiles")),
        ],
    ]
    return ReplyKeyboardMarkup(rows, resize_keyboard=True)


async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    uid = user.id if user else ""
    nome = (user.first_name or user.username or "Utente") if user else "Utente"
    await update.message.reply_text(
        f"Benvenuto {nome}!\nSeleziona un'operazione:",
        reply_markup=build_main_keyboard(uid),
    )


async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message or not update.message.text:
        return
    txt = update.message.text.strip()
    user = update.effective_user
    uid = user.id if user else ""
    qs = f"?telegram_id={uid}&user_id={uid}" if uid else ""

    if txt == "Nominativo":
        await update.message.reply_text(
            f"Apri il form Nominativo da qui:\n{WEBAPP_BASE_URL}/nominativi.html{qs}",
            reply_markup=build_main_keyboard(uid),
        )
        return

    if txt == "Files":
        await update.message.reply_text(
            f"Apri il modulo Files da qui:\n{WEBAPP_BASE_URL}/index.html{qs}#moduloFiles",
            reply_markup=build_main_keyboard(uid),
        )
        return

    if txt == "Personale":
        await update.message.reply_text(
            f"Apri Area Personale da qui:\n{WEBAPP_BASE_URL}/personale.html{qs}",
            reply_markup=build_main_keyboard(uid),
        )
        return

    await update.message.reply_text(
        f"Comando selezionato: {txt}",
        reply_markup=build_main_keyboard(uid),
    )


def get_application() -> Application | None:
    global telegram_app
    if telegram_app is not None:
        return telegram_app
    if not BOT_TOKEN:
        return None
    app_bot = Application.builder().token(BOT_TOKEN).build()
    app_bot.add_handler(CommandHandler("start", cmd_start))
    app_bot.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))
    telegram_app = app_bot
    return telegram_app


@router.post("/webhook/telegram")
@router.post("/api/telegram/webhook")
async def telegram_webhook(request: Request):
    app_bot = get_application()
    if app_bot is None:
        return {"ok": False, "detail": "Token bot non configurato"}
    data = await request.json()
    update = Update.de_json(data, app_bot.bot)
    await app_bot.process_update(update)
    return {"ok": True}


if __name__ == "__main__":
    app_bot = get_application()
    if app_bot is None:
        print("Errore: imposta BOT_TOKEN o TELEGRAM_BOT_TOKEN prima di avviare bot.py.")
    else:
        print("Bot avviato in polling...")
        app_bot.run_polling(allowed_updates=Update.ALL_TYPES)