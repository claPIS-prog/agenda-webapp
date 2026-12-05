import os
from pathlib import Path
from urllib.parse import quote
from fastapi import APIRouter, Request
from telegram import Update, ReplyKeyboardMarkup, KeyboardButton, WebAppInfo
from telegram.ext import Application, CommandHandler, MessageHandler, ContextTypes, filters


def _parse_env_value(raw_val: str) -> str:
    val = raw_val.strip()
    if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
        return val[1:-1]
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
            current = (os.environ.get(key) or "").strip()
            if not current or current.upper() in ("9171637536:AAE4gPKdg-9SPK3iYRCdp7qmnvpSLYDAuhc", "YOUR_BOT_TOKEN", "TOKEN_BOT"):
                os.environ[key] = parsed


_load_env_files()


def _resolve_bot_token() -> str:
    for var_name in ("TELEGRAM_BOT_TOKEN", "BOT_TOKEN"):
        val = (os.environ.get(var_name) or "").strip()
        if val and val.upper() not in ("MIO-TOKEN", "YOUR_BOT_TOKEN", "TOKEN_BOT"):
            return val
    return ""


def _resolve_admin_ids() -> set[str]:
    _load_env_files()
    raw = (os.environ.get("AUTHORIZED_IDS") or "").strip()
    ids: set[str] = set()
    if raw:
        for part in raw.replace(";", ",").split(","):
            cleaned = part.strip()
            if cleaned:
                ids.add(cleaned)
    return ids


def _resolve_bot_password() -> str:
    _load_env_files()
    return (os.environ.get("BOT_PASSWORD") or "").strip()


BOT_TOKEN = _resolve_bot_token()
AUTHORIZED_IDS = _resolve_admin_ids()
BOT_PASSWORD = _resolve_bot_password()

WEBAPP_BASE_URL = (
    os.environ.get("WEBAPP_URL")
    or os.environ.get("RENDER_EXTERNAL_URL")
    or "https://agenda-webapp.onrender.com"
).strip().rstrip("/")

COMANDI_PAGINE: dict[str, tuple[str, str]] = {
    "Nominativo": ("nominativi.html", "form Nominativo"),
    "Lista": ("elenco.html", "Elenco"),
    "Scadenza": ("scadenze.html", "Scadenze"),
    "Rinnovi": ("rinnovi.html", "Rinnovi"),
    "Lista Rinnovi": ("lista_rinnovi.html", "Lista Rinnovi"),
    "Note": ("note.html", "Note"),
    "Tabelle": ("tabelle.html", "Tabelle"),
    "Sicurezza": ("sicurezza.html", "Sicurezza"),
    "Contabilità": ("contabilita.html", "Contabilità"),
    "Personale": ("personale.html", "Area Personale"),
}

router = APIRouter()
telegram_app: Application | None = None

# Sessioni autenticate in memoria (valide sia in polling che in webhook)
_AUTH_SESSIONS: set[str] = set()


def _is_admin_id(telegram_id: int | str | None) -> bool:
    if telegram_id in (None, ""):
        return False
    tid_str = str(telegram_id).strip()
    admin_ids = _resolve_admin_ids()
    return tid_str in admin_ids


def _verifica_admin_env(telegram_id: int | str | None, password_inserita: str) -> tuple[bool, str]:
    """
    Doppia chiave admin letta esclusivamente dal file .env:
    1) telegram_id presente in AUTHORIZED_IDS
    2) password corrispondente a BOT_PASSWORD
    """
    tid_str = str(telegram_id or "").strip()
    if not _is_admin_id(tid_str):
        return False, f"Accesso negato: ID Telegram ({tid_str}) non autorizzato."

    expected_pwd = _resolve_bot_password()
    if not expected_pwd:
        return False, "BOT_PASSWORD non configurata nel file .env."

    if (password_inserita or "").strip() == expected_pwd:
        return True, ""

    return False, "Password errata."


def _is_authenticated(user_id: int | str | None, context: ContextTypes.DEFAULT_TYPE | None = None) -> bool:
    if user_id in (None, ""):
        return False
    uid_str = str(user_id).strip()
    if not _is_admin_id(uid_str):
        _AUTH_SESSIONS.discard(uid_str)
        return False
    if uid_str in _AUTH_SESSIONS:
        return True
    if context and context.user_data and context.user_data.get("authenticated") is True:
        _AUTH_SESSIONS.add(uid_str)
        return True
    return False


def _set_authenticated(user_id: int | str, context: ContextTypes.DEFAULT_TYPE | None = None) -> None:
    uid_str = str(user_id).strip()
    _AUTH_SESSIONS.add(uid_str)
    if context is not None:
        context.user_data["authenticated"] = True
        context.user_data["awaiting_password"] = False


def _clear_authenticated(user_id: int | str, context: ContextTypes.DEFAULT_TYPE | None = None) -> None:
    uid_str = str(user_id).strip()
    _AUTH_SESSIONS.discard(uid_str)
    if context is not None:
        context.user_data["authenticated"] = False
        context.user_data["awaiting_password"] = True


def _build_webapp_url(path_and_file: str, user_id: int | str | None = None, nome: str = "") -> str:
    params: list[str] = []
    if user_id not in (None, ""):
        params.append(f"telegram_id={quote(str(user_id))}")
        params.append(f"user_id={quote(str(user_id))}")
    if nome:
        params.append(f"nome={quote(nome)}")
    sep = "&" if "?" in path_and_file else "?"
    query = f"{sep}{'&'.join(params)}" if params else ""
    return f"{WEBAPP_BASE_URL}/{path_and_file.lstrip('/')}{query}"


def build_main_keyboard(user_id: int | str | None = None, nome: str = "") -> ReplyKeyboardMarkup:
    def _btn(label: str, page: str) -> KeyboardButton:
        return KeyboardButton(label, web_app=WebAppInfo(url=_build_webapp_url(page, user_id, nome)))

    rows = [
        [
            _btn("Nominativo", "nominativi.html"),
            _btn("Lista", "elenco.html"),
            _btn("Scadenza", "scadenze.html"),
        ],
        [
            _btn("Rinnovi", "rinnovi.html"),
            _btn("Lista Rinnovi", "lista_rinnovi.html"),
            _btn("Note", "note.html"),
        ],
        [
            _btn("Tabelle", "tabelle.html"),
            _btn("Sicurezza", "sicurezza.html"),
            _btn("Contabilità", "contabilita.html"),
        ],
        [
            _btn("Personale", "personale.html"),
        ],
    ]
    return ReplyKeyboardMarkup(rows, resize_keyboard=True)


async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    user = update.effective_user
    uid = user.id if user else ""
    nome = (user.first_name or user.username or "Admin") if user else "Admin"

    if not _is_admin_id(uid):
        await update.message.reply_text(
            f"Accesso negato: ID Telegram ({uid}) non autorizzato."
        )
        return

    if _is_authenticated(uid, context):
        await update.message.reply_text(
            f"Benvenuto {nome}!\nSeleziona un'operazione:",
            reply_markup=build_main_keyboard(uid, nome),
        )
        return

    if context and context.user_data is not None:
        context.user_data["awaiting_password"] = True

    await update.message.reply_text(
        f"Doppia chiave di accesso (Admin ID: {uid}).\nInserisci la password:"
    )


async def cmd_logout(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    user = update.effective_user
    uid = user.id if user else ""
    if uid:
        _clear_authenticated(uid, context)
    await update.message.reply_text(
        f"Sessione chiusa (ID Telegram: {uid}).\nInvia /start oppure scrivi la password per rientrare:"
    )


async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message or not update.message.text:
        return
    txt = update.message.text.strip()
    user = update.effective_user
    uid = user.id if user else ""
    nome = (user.first_name or user.username or "Admin") if user else "Admin"

    if not _is_admin_id(uid):
        await update.message.reply_text(
            f"Accesso negato: ID Telegram ({uid}) non autorizzato."
        )
        return

    if not _is_authenticated(uid, context):
        ok, err_msg = _verifica_admin_env(uid, txt)
        if ok:
            _set_authenticated(uid, context)
            try:
                await update.message.delete()
            except Exception:
                pass
            await update.message.reply_text(
                f"Accesso verificato! Benvenuto {nome}.\nSeleziona un'operazione:",
                reply_markup=build_main_keyboard(uid, nome),
            )
        else:
            if context and context.user_data is not None:
                context.user_data["awaiting_password"] = True
            await update.message.reply_text(
                f"{err_msg}\nID Telegram: {uid}\nRiprova inserendo la password:"
            )
        return

    markup = build_main_keyboard(uid, nome)

    if txt in COMANDI_PAGINE:
        pagina, etichetta = COMANDI_PAGINE[txt]
        url = _build_webapp_url(pagina, uid, nome)
        await update.message.reply_text(
            f"Apri {etichetta} da qui:\n{url}",
            reply_markup=markup,
        )
        return

    await update.message.reply_text(
        f"Comando selezionato: {txt}",
        reply_markup=markup,
    )


def get_application() -> Application | None:
    global telegram_app, BOT_TOKEN, AUTHORIZED_IDS, BOT_PASSWORD
    _load_env_files()
    if not BOT_TOKEN:
        BOT_TOKEN = _resolve_bot_token()
    AUTHORIZED_IDS = _resolve_admin_ids()
    BOT_PASSWORD = _resolve_bot_password()

    if telegram_app is not None:
        return telegram_app
    if not BOT_TOKEN:
        return None
    app_bot = Application.builder().token(BOT_TOKEN).build()
    app_bot.add_handler(CommandHandler("start", cmd_start))
    app_bot.add_handler(CommandHandler("logout", cmd_logout))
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