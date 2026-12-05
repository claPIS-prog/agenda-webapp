import os
from pathlib import Path
from fastapi import APIRouter, Request
from telegram import Update, ReplyKeyboardMarkup, KeyboardButton, WebAppInfo
from telegram.ext import Application, CommandHandler, MessageHandler, ContextTypes, filters


def _parse_env_value(raw_val: str) -> str:
    val = raw_val.strip()
    if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
        return val[1:-1]
    # Rimuove eventuali commenti inline solo se non racchiusi tra apici
    if " #" in val:
        val = val.split(" #", 1)[0].strip()
    return val


def _load_env_files() -> None:
    here = Path(__file__).resolve().parent
    cwd = Path.cwd().resolve()
    candidates = [
        here / ".env",
        here.parent / ".env",
        cwd / ".env",
    ]
    seen: set[Path] = set()
    for env_path in candidates:
        resolved = env_path.resolve()
        if resolved in seen or not resolved.exists() or not resolved.is_file():
            continue
        seen.add(resolved)
        for raw_line in resolved.read_text(encoding="utf-8", errors="replace").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            key = key.strip()
            if not key:
                continue
            parsed = _parse_env_value(val)
            # Carica se non già impostata oppure se l'attuale è vuota/segnaposto
            current = (os.environ.get(key) or "").strip()
            if not current or current.upper() in ("MIO-TOKEN", "YOUR_BOT_TOKEN", "TOKEN_BOT"):
                os.environ[key] = parsed


_load_env_files()


def _resolve_bot_token() -> str:
    for var_name in ("TELEGRAM_BOT_TOKEN", "BOT_TOKEN"):
        val = (os.environ.get(var_name) or "").strip()
        if val and val.upper() not in ("MIO-TOKEN", "YOUR_BOT_TOKEN", "TOKEN_BOT"):
            return val
    return ""


BOT_TOKEN = _resolve_bot_token()
WEBAPP_BASE_URL = (
    os.environ.get("WEBAPP_URL")
    or os.environ.get("RENDER_EXTERNAL_URL")
    or "https://agenda-webapp.onrender.com"
).strip().rstrip("/")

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
    global telegram_app, BOT_TOKEN
    if not BOT_TOKEN:
        _load_env_files()
        BOT_TOKEN = _resolve_bot_token()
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
        print("Errore: inserisci un token valido in BOT_TOKEN o TELEGRAM_BOT_TOKEN nel file .env.")
    else:
        print("Bot avviato in polling...")
        app_bot.run_polling(allowed_updates=Update.ALL_TYPES)
```[cite: 6]

### Cosa devi fare una sola volta
* Nel tuo file `.env` sostituisci `BOT_TOKEN=MIO-TOKEN` con il token reale del bot (senza virgolette o spazi superflui).
* Se vuoi che funzioni anche se lanci lo script da fuori `C:\agenda_bot` o senza `.env`, puoi salvare una volta in PowerShell:
  `[Environment]::SetEnvironmentVariable("BOT_TOKEN", "TUO_TOKEN_REALE", "User")`

Vuoi che applichiamo la stessa logica di caricamento `.env` anche a `routers/sicurezza.py` così anche backup, reset e invio email non dipendono mai dalla shell?