"""Autenticazione degli utenti della Mini App.

Regole (versione sicura):
- L'identita' arriva SOLO da un initData di Telegram con firma valida e non scaduto.
- Se manca o non e' valido NON si diventa piu' admin: get_current_user() restituisce None.
- Admin = ID in AUTHORIZED_IDS. Amico = riga attiva nella tabella amici (stato, date,
  data_revoca). Chiunque altro e' rifiutato.

Il blocco vero e proprio delle richieste sta in security.py (middleware), controllato
dalla variabile d'ambiente AUTH_MODE (off | log | enforce).
"""
import os
from datetime import date

from fastapi import Request

from config import AUTHORIZED_IDS, BOT_TOKEN
from telegram_init_data import parse, validate

# Percorsi API riservati agli admin (modificabili con la variabile ADMIN_ONLY_PREFIXES,
# elenco separato da virgole, che sostituisce questo elenco).
ADMIN_ONLY_DEFAULT = (
    "/api/utilita",          # backup, copia progetto, RESET del database
    "/api/amici",            # elenco amici (include le password)
    "/api/salva_amico",
    "/api/aggiungi_amico",
    "/api/rimuovi_amico",
    "/api/permessi",
    "/api/salva_permessi",
    "/api/lista_permessi",
)

MOTIVO_OK = "ok"
MOTIVO_MANCANTE = "initdata-mancante"
MOTIVO_NON_VALIDO = "initdata-non-valido"
MOTIVO_NON_AUTORIZZATO = "utente-non-autorizzato"


def auth_mode() -> str:
    """off = come prima (nessun controllo), log = controlla e scrive nei log ma non blocca,
    enforce = blocca. Se non impostata o non riconosciuta: log."""
    valore = (os.getenv("AUTH_MODE") or "log").strip().lower()
    return valore if valore in ("off", "log", "enforce") else "log"


def _validita_initdata_secondi() -> int:
    try:
        return max(0, int(os.getenv("INITDATA_MAX_AGE", "86400")))
    except ValueError:
        return 86400


def admin_only_prefixes() -> tuple[str, ...]:
    raw = os.getenv("ADMIN_ONLY_PREFIXES")
    if raw is None:
        return ADMIN_ONLY_DEFAULT
    return tuple(p.strip().rstrip("/") for p in raw.split(",") if p.strip())


def is_admin_only(path: str) -> bool:
    path = path.rstrip("/") or "/"
    return any(path == p or path.startswith(p + "/") for p in admin_only_prefixes())


def estrai_init_data(request: Request) -> str | None:
    if request is None:
        return None
    return request.headers.get("X-Telegram-Init-Data") or request.query_params.get("initData") or None


def _parse_data(s):
    if not s:
        return None
    s = str(s).strip()
    if not s or s == "-":
        return None
    try:
        if "/" in s:
            p = s.split("/")
            if len(p) == 3:
                return date(int(p[2]), int(p[1]), int(p[0]))
        if "-" in s and len(s) >= 10:
            p = s[:10].split("-")
            if len(p) == 3:
                return date(int(p[0]), int(p[1]), int(p[2]))
    except Exception:
        pass
    return None


def _is_amico_autorizzato(telegram_id: int) -> bool:
    """Amico attivo: stato 'attivo', oggi dentro data_inizio/data_fine e prima di data_revoca
    (le stesse regole che usa il bot in bot.py)."""
    try:
        from db import db_conn

        conn = db_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT id, data_inizio, data_fine, data_revoca FROM amici
                    WHERE CAST(telegram_id AS TEXT) = %s
                      AND LOWER(COALESCE(stato, '')) = 'attivo'
                    ORDER BY id DESC
                    LIMIT 1
                    """,
                    (str(telegram_id),),
                )
                row = cur.fetchone()
                if not row:
                    return False
                oggi = date.today()
                d_inizio = _parse_data(row.get("data_inizio"))
                d_fine = _parse_data(row.get("data_fine"))
                d_revoca = _parse_data(row.get("data_revoca"))
                if d_inizio and oggi < d_inizio:
                    return False
                if d_fine and oggi > d_fine:
                    return False
                if d_revoca and oggi >= d_revoca:
                    return False
                return True
        finally:
            conn.close()
    except Exception:
        return False


def utente_da_request(request: Request) -> tuple[dict | None, str]:
    """Restituisce (utente, motivo). Utente e' None se l'accesso va negato."""
    init_data = estrai_init_data(request)
    if not init_data:
        return None, MOTIVO_MANCANTE
    try:
        # expires_in = 0 disattiva la scadenza (la libreria altrimenti userebbe 24 ore).
        validate(init_data, BOT_TOKEN, {"expires_in": _validita_initdata_secondi()})
        user = (parse(init_data) or {}).get("user")
        user_id = int(user["id"])
    except Exception:
        return None, MOTIVO_NON_VALIDO

    nome = str(user.get("first_name", "") or "")
    if user_id in AUTHORIZED_IDS:
        return {"id": user_id, "first_name": nome, "is_admin": True, "is_amico": False}, MOTIVO_OK
    if _is_amico_autorizzato(user_id):
        return {"id": user_id, "first_name": nome, "is_admin": False, "is_amico": True}, MOTIVO_OK
    return None, MOTIVO_NON_AUTORIZZATO


def get_current_user(request: Request):
    """Compatibilita' con i router esistenti: utente verificato oppure None.
    Non esiste piu' nessun ripiego 'sei admin'."""
    utente, _ = utente_da_request(request)
    return utente
