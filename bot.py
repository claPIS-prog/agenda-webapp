import io
import json
import os
import re
import smtplib
import ssl
import zipfile
from datetime import date, datetime
from email.message import EmailMessage
from pathlib import Path
from urllib.parse import quote, urlencode
from urllib.request import urlopen

from fastapi import APIRouter, Request
from telegram import KeyboardButton, ReplyKeyboardMarkup, Update, WebAppInfo
from telegram.ext import Application, CommandHandler, ContextTypes, MessageHandler, filters

try:
    from db import db_conn
except Exception:
    try:
        from database import db_conn
    except Exception:
        db_conn = None

try:
    from alert import (
        calcola_saldo_crediti as _calcola_saldo_crediti_alert,
        formatta_con_alert as _componi_testo_ingresso_alert,
        get_soglia_alert as _resolve_alert_crediti_soglia_alert,
        valuta_alert_crediti as _valuta_alert_crediti,
    )
    _HAS_ALERT_MODULE = True
except Exception:
    _HAS_ALERT_MODULE = False


def _parse_env_value(raw_val: str) -> str:
    val = raw_val.lstrip("\ufeff").strip()
    if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
        return val[1:-1].strip()
    if " #" in val:
        val = val.split(" #", 1)[0].strip()
    return val


def _load_env_files() -> None:
    here = Path(__file__).resolve().parent
    cwd = Path.cwd().resolve()
    candidates = [
        here / ".env",
        here / "routers" / ".env",
        here.parent / ".env",
        cwd / ".env",
        cwd / "routers" / ".env",
    ]
    seen: set[Path] = set()
    for env_path in candidates:
        resolved = env_path.resolve()
        if resolved in seen or not resolved.exists() or not resolved.is_file():
            continue
        seen.add(resolved)
        for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
            try:
                content = resolved.read_text(encoding=enc)
                break
            except Exception:
                content = ""
        if not content:
            continue
        for raw_line in content.splitlines():
            line = raw_line.lstrip("\ufeff").strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            if line.lower().startswith("export "):
                line = line[7:].strip()
            if "=" not in line:
                continue
            key, val = line.split("=", 1)
            key = key.lstrip("\ufeff").strip()
            if not key:
                continue
            parsed = _parse_env_value(val)
            current = (os.environ.get(key) or "").strip()
            if not current or current.lower() in ("mio-token", "your_bot_token", "token_bot", "inserisci_token", "changeme"):
                os.environ[key] = parsed


_load_env_files()


def _resolve_bot_token() -> str:
    _load_env_files()
    for var_name in ("TELEGRAM_BOT_TOKEN", "BOT_TOKEN"):
        val = (os.environ.get(var_name) or "").strip().strip('"').strip("'")
        if val and val.lower() not in ("mio-token", "your_bot_token", "token_bot", "inserisci_token", "changeme"):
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


def _resolve_email_config() -> dict[str, str]:
    _load_env_files()
    sender = (os.environ.get("EMAIL_SENDER") or os.environ.get("SMTP_USER") or "").strip()
    password = (os.environ.get("EMAIL_PASSWORD") or os.environ.get("SMTP_PASSWORD") or "").strip().replace(" ", "")
    receiver = (os.environ.get("EMAIL_RECEIVER") or sender or "claudiopiscopo@gmail.com").strip()
    smtp_host = (os.environ.get("SMTP_HOST") or os.environ.get("EMAIL_HOST") or "smtp.gmail.com").strip()
    smtp_port_raw = (os.environ.get("SMTP_PORT") or os.environ.get("EMAIL_PORT") or "465").strip()
    try:
        smtp_port = int(smtp_port_raw)
    except ValueError:
        smtp_port = 465
    return {
        "sender": sender,
        "password": password,
        "receiver": receiver,
        "smtp_host": smtp_host,
        "smtp_port": str(smtp_port),
    }


def _resolve_alert_crediti_soglia() -> float:
    if _HAS_ALERT_MODULE:
        try:
            return float(_resolve_alert_crediti_soglia_alert("alert", 0.0))
        except Exception:
            pass
    _load_env_files()
    for key in ("ALERT", "BOT_ALERT_CREDITI_SOGLIA", "ALERT_CREDITI_SOGLIA", "SOGLIA_ALERT_CREDITI"):
        raw = (os.environ.get(key) or "").strip()
        if raw:
            try:
                return max(0.0, float(raw.replace(",", ".")))
            except ValueError:
                pass
    return 0.0


BOT_TOKEN = _resolve_bot_token()
AUTHORIZED_IDS = _resolve_admin_ids()
BOT_PASSWORD = _resolve_bot_password()

WEBAPP_BASE_URL = (
    os.environ.get("WEBAPP_URL")
    or os.environ.get("RENDER_EXTERNAL_URL")
    or "https://agenda-webapp.onrender.com"
).strip().rstrip("/")

# (label_pulsante, file_html, etichetta_testo, chiavi_permesso_in_amici_html)
PULSANTI_CONFIG: list[tuple[str, str, str, tuple[str, ...]]] = [
    ("Nominativo", "nominativi.html", "form Nominativo", ("Nominativo", "Nuovo Nominativo")),
    ("Lista", "elenco.html", "Elenco", ("Lista", "Lista Contatti")),
    ("Scadenza", "scadenze.html", "Scadenze", ("Scadenza", "Scadenze")),
    ("Rinnovi", "rinnovi.html", "Rinnovi", ("Rinnovi", "Nuovo Rinnovo")),
    ("Lista Rinnovi", "lista_rinnovi.html", "Lista Rinnovi", ("Lista Rinnovi", "Storico Rinnovi")),
    ("Lista Pagamenti", "lista_pagamenti.html", "Lista Pagamenti", ("Lista Pagamenti", "Pagamenti", "Lista Rinnovi")),
    ("Pagamenti", "lista_pagamenti.html", "Pagamenti", ("Pagamenti", "Lista Pagamenti")),
    ("Tabelle", "tabelle.html", "Tabelle", ("Tabelle",)),
    ("Sicurezza", "sicurezza.html", "Sicurezza", ("Sicurezza",)),
    ("Contabilità", "contabilita.html", "Contabilità", ("Contabilità",)),
    ("Note", "note.html", "Note", ("Note", "Nota")),
    ("Personale", "personale.html", "Area Personale", ("Personale",)),
]

RIGHE_TASTIERA: list[tuple[str, ...]] = [
    ("Nominativo", "Lista", "Scadenza"),
    ("Rinnovi", "Lista Rinnovi", "Lista Pagamenti"),
    ("Tabelle", "Sicurezza", "Contabilità"),
    ("Note", "Pagamenti", "Personale"),
]

_PULSANTI_BY_LABEL: dict[str, tuple[str, str, str, tuple[str, ...]]] = {
    item[0]: item for item in PULSANTI_CONFIG
}

COMANDI_PAGINE: dict[str, tuple[str, str]] = {
    label: (page, etichetta) for label, page, etichetta, _ in PULSANTI_CONFIG
}

router = APIRouter()
telegram_app: Application | None = None

# uid -> {"is_admin": bool, "nome": str, "permessi": dict[str, bool]}
_AUTH_SESSIONS: dict[str, dict] = {}


def _parse_data_db(val) -> date | None:
    if not val:
        return None
    if isinstance(val, date):
        return val
    s = str(val).strip()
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


def _parse_permessi_db(raw_val) -> dict[str, bool]:
    if isinstance(raw_val, dict):
        return {str(k): bool(v) for k, v in raw_val.items()}
    if isinstance(raw_val, str) and raw_val.strip():
        try:
            parsed = json.loads(raw_val)
            if isinstance(parsed, dict):
                return {str(k): bool(v) for k, v in parsed.items()}
        except Exception:
            pass
    return {}


def _is_admin_id(telegram_id: int | str | None) -> bool:
    if telegram_id in (None, ""):
        return False
    return str(telegram_id).strip() in _resolve_admin_ids()


def _get_amico_record(telegram_id: int | str | None) -> dict | None:
    if telegram_id in (None, "") or db_conn is None:
        return None
    tid_str = str(telegram_id).strip()

    try:
        conn = db_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT id, nome, telegram_id, password, stato,
                           data_inizio, data_revoca, data_fine, permessi_json
                    FROM amici
                    WHERE CAST(telegram_id AS TEXT) = %s
                    ORDER BY id DESC
                    LIMIT 1
                    """,
                    (tid_str,),
                )
                row = cur.fetchone()
                if not row:
                    return None

                if isinstance(row, dict):
                    nome = str(row.get("nome") or "").strip()
                    pwd = str(row.get("password") or "").strip()
                    stato = str(row.get("stato") or "").strip().lower()
                    d_inizio = _parse_data_db(row.get("data_inizio"))
                    d_revoca = _parse_data_db(row.get("data_revoca"))
                    d_fine = _parse_data_db(row.get("data_fine"))
                    permessi = _parse_permessi_db(row.get("permessi_json"))
                else:
                    nome = str(row[1] or "").strip() if len(row) > 1 else ""
                    pwd = str(row[3] or "").strip() if len(row) > 3 else ""
                    stato = str(row[4] or "").strip().lower() if len(row) > 4 else ""
                    d_inizio = _parse_data_db(row[5]) if len(row) > 5 else None
                    d_revoca = _parse_data_db(row[6]) if len(row) > 6 else None
                    d_fine = _parse_data_db(row[7]) if len(row) > 7 else None
                    permessi = _parse_permessi_db(row[8]) if len(row) > 8 else {}

                if stato != "attivo":
                    return None

                oggi = date.today()
                if d_inizio and oggi < d_inizio:
                    return None
                if d_fine and oggi > d_fine:
                    return None
                if d_revoca and oggi >= d_revoca:
                    return None

                return {
                    "nome": nome,
                    "password": pwd,
                    "permessi": permessi,
                }
        finally:
            conn.close()
    except Exception:
        return None


def _verifica_accesso_iniziale(telegram_id: int | str | None) -> tuple[str, dict | None, str]:
    tid_str = str(telegram_id or "").strip()
    if _is_admin_id(tid_str):
        return "admin", None, ""

    amico = _get_amico_record(tid_str)
    if amico is not None:
        return "amico", amico, ""

    return "negato", None, f"Accesso negato: ID Telegram ({tid_str}) non autorizzato."


def _verifica_password_utente(telegram_id: int | str | None, password_inserita: str) -> tuple[bool, str, dict, str]:
    tid_str = str(telegram_id or "").strip()
    pwd_in = (password_inserita or "").strip()

    if _is_admin_id(tid_str):
        expected_pwd = _resolve_bot_password()
        if not expected_pwd:
            return False, "", {}, "BOT_PASSWORD non configurata nel file .env."
        if pwd_in == expected_pwd:
            return True, "Admin", {}, ""
        return False, "", {}, "Password errata."

    amico = _get_amico_record(tid_str)
    if amico is None:
        return False, "", {}, f"Accesso negato: ID Telegram ({tid_str}) non autorizzato o non attivo."

    expected_amico_pwd = amico.get("password") or ""
    if not expected_amico_pwd or pwd_in == expected_amico_pwd:
        return True, amico.get("nome") or "Amico", amico.get("permessi") or {}, ""

    return False, "", {}, "Password errata."


def _is_authenticated(user_id: int | str | None, context: ContextTypes.DEFAULT_TYPE | None = None) -> bool:
    if user_id in (None, ""):
        return False
    uid_str = str(user_id).strip()
    ruolo, _, _ = _verifica_accesso_iniziale(uid_str)
    if ruolo == "negato":
        _AUTH_SESSIONS.pop(uid_str, None)
        return False
    if uid_str in _AUTH_SESSIONS:
        return True
    if context and context.user_data and context.user_data.get("authenticated") is True:
        _AUTH_SESSIONS[uid_str] = {
            "is_admin": ruolo == "admin",
            "nome": str(context.user_data.get("nome_autorizzato") or ""),
            "permessi": context.user_data.get("permessi_autorizzati") or {},
        }
        return True
    return False


def _set_authenticated(
    user_id: int | str,
    is_admin: bool,
    nome_autorizzato: str,
    permessi: dict[str, bool],
    context: ContextTypes.DEFAULT_TYPE | None = None,
) -> None:
    uid_str = str(user_id).strip()
    _AUTH_SESSIONS[uid_str] = {
        "is_admin": is_admin,
        "nome": nome_autorizzato,
        "permessi": permessi,
    }
    if context is not None:
        context.user_data["authenticated"] = True
        context.user_data["awaiting_password"] = False
        context.user_data["is_admin"] = is_admin
        context.user_data["nome_autorizzato"] = nome_autorizzato
        context.user_data["permessi_autorizzati"] = permessi


def _clear_authenticated(user_id: int | str, context: ContextTypes.DEFAULT_TYPE | None = None) -> None:
    uid_str = str(user_id).strip()
    _AUTH_SESSIONS.pop(uid_str, None)
    if context is not None:
        context.user_data["authenticated"] = False
        context.user_data["awaiting_password"] = True


def _get_session_info(user_id: int | str | None, context: ContextTypes.DEFAULT_TYPE | None = None) -> dict:
    uid_str = str(user_id or "").strip()
    if uid_str in _AUTH_SESSIONS:
        return _AUTH_SESSIONS[uid_str]
    if context and context.user_data:
        return {
            "is_admin": bool(context.user_data.get("is_admin")),
            "nome": str(context.user_data.get("nome_autorizzato") or ""),
            "permessi": context.user_data.get("permessi_autorizzati") or {},
        }
    return {"is_admin": False, "nome": "", "permessi": {}}


def _has_module_permission(
    user_id: int | str | None,
    label: str,
    context: ContextTypes.DEFAULT_TYPE | None = None,
) -> bool:
    info = _get_session_info(user_id, context)
    if info.get("is_admin"):
        return True

    amico = _get_amico_record(user_id)
    if amico is None:
        return False

    permessi = amico.get("permessi") or {}
    info["permessi"] = permessi
    if str(user_id).strip() in _AUTH_SESSIONS:
        _AUTH_SESSIONS[str(user_id).strip()]["permessi"] = permessi

    chiavi_ammessi = (label,)
    for cfg_label, _, _, keys in PULSANTI_CONFIG:
        if cfg_label == label:
            chiavi_ammessi = keys
            break

    return any(bool(permessi.get(k)) for k in chiavi_ammessi)


def _has_alert_crediti_permission(
    user_id: int | str | None,
    context: ContextTypes.DEFAULT_TYPE | None = None,
) -> bool:
    info = _get_session_info(user_id, context)
    if info.get("is_admin"):
        return True

    amico = _get_amico_record(user_id)
    if amico is None:
        return False

    permessi = amico.get("permessi") or {}
    return any(
        bool(permessi.get(k))
        for k in ("Alert Crediti", "alert_crediti", "Saldo Crediti", "Crediti")
    )


def _num_val(val) -> float:
    if val is None or val == "":
        return 0.0
    try:
        return float(val)
    except (ValueError, TypeError):
        return 0.0


def _format_saldo(val: float) -> str:
    if abs(val - round(val)) < 1e-9:
        return str(int(round(val)))
    return f"{val:.2f}".rstrip("0").rstrip(".")


def _calcola_saldo_crediti() -> float | None:
    if _HAS_ALERT_MODULE:
        try:
            return _calcola_saldo_crediti_alert()
        except Exception:
            pass
    if db_conn is None:
        return None
    try:
        conn = db_conn()
        try:
            with conn.cursor() as cur:
                stock_iniziale = 0.0
                crediti_acquistati = 0.0
                crediti_dati = 0.0

                try:
                    cur.execute(
                        """
                        SELECT quantita, fornitore, modalita_pagamento, note
                        FROM crediti
                        """
                    )
                    rows_cred = cur.fetchall() or []
                    for r in rows_cred:
                        if isinstance(r, dict):
                            q = _num_val(r.get("quantita"))
                            forn = str(r.get("fornitore") or r.get("modalita_pagamento") or "").strip().lower()
                            note = str(r.get("note") or "").strip().lower()
                        else:
                            q = _num_val(r[0] if len(r) > 0 else 0)
                            forn = str(r[1] or r[2] or "").strip().lower()
                            note = str(r[3] or "").strip().lower()

                        if "stock" in forn or "inizial" in forn or "stock" in note or "inizial" in note:
                            stock_iniziale += q
                        else:
                            crediti_acquistati += q
                except Exception:
                    conn.rollback()

                try:
                    cur.execute(
                        """
                        SELECT COALESCE(SUM(COALESCE(num_credito_dato, 0)), 0) AS tot
                        FROM rinnovi
                        """
                    )
                    row_rinn = cur.fetchone()
                    if row_rinn:
                        if isinstance(row_rinn, dict):
                            crediti_dati = _num_val(row_rinn.get("tot"))
                        else:
                            crediti_dati = _num_val(row_rinn[0])
                except Exception:
                    conn.rollback()

                return round(stock_iniziale + crediti_acquistati - crediti_dati, 4)
        finally:
            conn.close()
    except Exception:
        return None


def _messaggio_alert_crediti(
    user_id: int | str | None,
    context: ContextTypes.DEFAULT_TYPE | None = None,
) -> str:
    abilitato = _has_alert_crediti_permission(user_id, context)
    if not abilitato:
        return ""
    if _HAS_ALERT_MODULE:
        try:
            esito = _valuta_alert_crediti(abilitato=True)
            return str(esito.get("messaggio") or "")
        except Exception:
            pass
    saldo = _calcola_saldo_crediti()
    if saldo is None:
        return ""
    soglia = _resolve_alert_crediti_soglia()
    if soglia > 0 and saldo > soglia:
        return ""
    return f"Attenzione. Il tuo credito a disposizione e {_format_saldo(saldo)}"


def _componi_testo_ingresso(
    base_text: str,
    user_id: int | str | None,
    context: ContextTypes.DEFAULT_TYPE | None = None,
) -> str:
    alert = _messaggio_alert_crediti(user_id, context)
    if _HAS_ALERT_MODULE:
        try:
            return _componi_testo_ingresso_alert(base_text, alert)
        except Exception:
            pass
    if alert:
        return f"{base_text}\n{alert}"
    return base_text


def _normalizza_data_gg_mm_aaaa(val: str) -> str:
    s = str(val or "").strip()
    if not s:
        return ""
    if len(s) >= 10 and s[4] == "-" and s[7] == "-":
        return f"{s[8:10]}/{s[5:7]}/{s[0:4]}"
    return s[:10]


def _normalizza_ora_hh_mm_ss(val: str) -> str:
    s = str(val or "").strip()
    if not s:
        return "00:00:00"
    parti = s.split(":")
    if len(parti) == 2:
        return f"{parti[0].zfill(2)}:{parti[1].zfill(2)}:00"
    if len(parti) >= 3:
        sec = parti[2].split(".")[0].zfill(2)
        return f"{parti[0].zfill(2)}:{parti[1].zfill(2)}:{sec}"
    return s


def _chiave_ordinamento_ingresso(rec: dict) -> tuple:
    d_str = _normalizza_data_gg_mm_aaaa(rec.get("data_ingresso") or "")
    o_str = _normalizza_ora_hh_mm_ss(rec.get("ora_entrata") or "")
    dt_sort = datetime.min
    try:
        dt_sort = datetime.strptime(f"{d_str} {o_str}", "%d/%m/%Y %H:%M:%S")
    except Exception:
        pass
    try:
        rec_id = int(rec.get("id") or 0)
    except Exception:
        rec_id = 0
    return (dt_sort, rec_id)


def _recupera_ingressi_nominativo(nominativo: str) -> list[dict]:
    nom = (nominativo or "").strip()
    if not nom:
        return []

    if db_conn is not None:
        try:
            conn = db_conn()
            try:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        SELECT id, nominativo, data_ingresso, ora_entrata, data_uscita, ora_uscita
                        FROM ingressi
                        WHERE LOWER(TRIM(COALESCE(nominativo, ''))) = LOWER(%s)
                        ORDER BY id DESC
                        """,
                        (nom,),
                    )
                    rows = cur.fetchall() or []
                    risultato: list[dict] = []
                    for r in rows:
                        if isinstance(r, dict):
                            risultato.append(dict(r))
                        else:
                            risultato.append({
                                "id": r[0] if len(r) > 0 else None,
                                "nominativo": r[1] if len(r) > 1 else nom,
                                "data_ingresso": r[2] if len(r) > 2 else "",
                                "ora_entrata": r[3] if len(r) > 3 else "",
                                "data_uscita": r[4] if len(r) > 4 else "",
                                "ora_uscita": r[5] if len(r) > 5 else "",
                            })
                    if risultato:
                        return risultato
            finally:
                conn.close()
        except Exception:
            pass

    try:
        qs = urlencode({"nominativo": nom})
        url = f"{WEBAPP_BASE_URL}/api/ingressi/dettaglio?{qs}"
        with urlopen(url, timeout=5) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            if isinstance(data, list):
                return data
    except Exception:
        pass

    return []


def _messaggio_bentornato_amico(nominativo: str, salta_piu_recente: bool = False) -> str:
    nom = (nominativo or "Amico").strip()
    records = _recupera_ingressi_nominativo(nom)
    if not records:
        return f"Ciao {nom}, bentornato!"

    ordinati = sorted(records, key=_chiave_ordinamento_ingresso, reverse=True)
    target = ordinati[1] if (salta_piu_recente and len(ordinati) > 1) else ordinati[0]

    data_fmt = _normalizza_data_gg_mm_aaaa(target.get("data_ingresso") or "")
    ora_fmt = _normalizza_ora_hh_mm_ss(target.get("ora_entrata") or "")

    if data_fmt:
        return f"Ciao {nom}, bentornato! Il tuo ultimo ingresso/visita e del {data_fmt} delle h.{ora_fmt}"
    return f"Ciao {nom}, bentornato!"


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


def build_main_keyboard(
    user_id: int | str | None = None,
    nome: str = "",
    context: ContextTypes.DEFAULT_TYPE | None = None,
) -> ReplyKeyboardMarkup:
    def _btn(label: str, page: str) -> KeyboardButton:
        return KeyboardButton(label, web_app=WebAppInfo(url=_build_webapp_url(page, user_id, nome)))

    rows: list[list[KeyboardButton]] = []
    visti: set[str] = set()

    for riga_labels in RIGHE_TASTIERA:
        row: list[KeyboardButton] = []
        for label in riga_labels:
            cfg = _PULSANTI_BY_LABEL.get(label)
            if not cfg:
                continue
            visti.add(label)
            _, page, _, _ = cfg
            if _has_module_permission(user_id, label, context):
                row.append(_btn(label, page))
        if row:
            rows.append(row)

    extra_row: list[KeyboardButton] = []
    for label, page, _, _ in PULSANTI_CONFIG:
        if label in visti:
            continue
        if _has_module_permission(user_id, label, context):
            extra_row.append(_btn(label, page))
            if len(extra_row) == 3:
                rows.append(extra_row)
                extra_row = []
    if extra_row:
        rows.append(extra_row)

    return ReplyKeyboardMarkup(rows, resize_keyboard=True)


_SAFE_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def _quote_ident(name: str) -> str:
    if not _SAFE_IDENT_RE.match(name):
        raise ValueError(f"Identificatore SQL non valido: {name!r}")
    return f'"{name}"'


def _crea_archivio_backup_zip() -> tuple[bytes, str, dict[str, int]]:
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    zip_filename = f"backup_agenda_{timestamp}.zip"
    conteggi_tabelle: dict[str, int] = {}
    dump_db: dict[str, list] = {}

    if db_conn is not None:
        conn = db_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT table_name
                    FROM information_schema.tables
                    WHERE table_schema = 'public'
                    ORDER BY table_name
                    """
                )
                tabelle_rows = cur.fetchall() or []
                tabelle = []
                for r in tabelle_rows:
                    t_name = r.get("table_name") if isinstance(r, dict) else r[0]
                    if t_name:
                        tabelle.append(str(t_name))

                for tabella in tabelle:
                    try:
                        cur.execute(f"SELECT * FROM {_quote_ident(tabella)}")
                        righe = cur.fetchall() or []
                        righe_serializzabili = [
                            dict(row) if isinstance(row, dict) else list(row)
                            for row in righe
                        ]
                        dump_db[tabella] = righe_serializzabili
                        conteggi_tabelle[tabella] = len(righe_serializzabili)
                    except Exception as e:
                        conn.rollback()
                        dump_db[tabella] = [{"errore_lettura": str(e)}]
                        conteggi_tabelle[tabella] = -1
        finally:
            conn.close()

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        metadata = {
            "generato_il": datetime.now().isoformat(),
            "tabelle": conteggi_tabelle,
        }
        zf.writestr("metadata.json", json.dumps(metadata, indent=2, ensure_ascii=False, default=str))
        zf.writestr("database_backup.json", json.dumps(dump_db, indent=2, ensure_ascii=False, default=str))

        _load_env_files()
        db_file_env = (os.environ.get("DB_FILE") or "").strip()
        if db_file_env:
            db_path = Path(db_file_env)
            if not db_path.is_absolute():
                db_path = Path(__file__).resolve().parent / db_path
            if db_path.is_file():
                zf.write(db_path, arcname=db_path.name)

    return buf.getvalue(), zip_filename, conteggi_tabelle


def _invia_backup_email(zip_bytes: bytes, zip_filename: str, conteggi_tabelle: dict[str, int]) -> str:
    cfg = _resolve_email_config()
    sender = cfg["sender"]
    password = cfg["password"]
    receiver = cfg["receiver"]
    smtp_host = cfg["smtp_host"]
    smtp_port = int(cfg["smtp_port"])

    if not sender or not password or not receiver:
        raise RuntimeError("Configurazione email incompleta nel file .env (EMAIL_SENDER / EMAIL_PASSWORD / EMAIL_RECEIVER).")

    msg = EmailMessage()
    ora_it = datetime.now().strftime("%d/%m/%Y %H:%M:%S")
    msg["Subject"] = f"Backup Agenda WebApp - {ora_it}"
    msg["From"] = sender
    msg["To"] = receiver

    dettaglio_tabelle = "\n".join(
        f"- {nome}: {cnt} record" for nome, cnt in conteggi_tabelle.items()
    ) or "- Nessuna tabella trovata"

    msg.set_content(
        f"Backup generato il {ora_it}.\n\n"
        f"Riepilogo tabelle:\n{dettaglio_tabelle}\n\n"
        f"Archivio allegato: {zip_filename}"
    )

    msg.add_attachment(
        zip_bytes,
        maintype="application",
        subtype="zip",
        filename=zip_filename,
    )

    context = ssl.create_default_context()
    if smtp_port == 465:
        with smtplib.SMTP_SSL(smtp_host, smtp_port, context=context, timeout=30) as server:
            server.login(sender, password)
            server.send_message(msg)
    else:
        with smtplib.SMTP(smtp_host, smtp_port, timeout=30) as server:
            server.starttls(context=context)
            server.login(sender, password)
            server.send_message(msg)

    return receiver


async def cmd_backup(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    user = update.effective_user
    uid = user.id if user else ""
    nome_tg = (user.first_name or user.username or "Utente") if user else "Utente"

    ruolo, _, err_msg = _verifica_accesso_iniziale(uid)
    if ruolo == "negato":
        await update.message.reply_text(err_msg)
        return

    if not _is_authenticated(uid, context):
        await update.message.reply_text("Sessione non autenticata. Invia /start e inserisci la password.")
        return

    if ruolo != "admin":
        await update.message.reply_text("Comando /backup riservato all'amministratore.")
        return

    info = _get_session_info(uid, context)
    nome_auth = info.get("nome") or nome_tg
    markup = build_main_keyboard(uid, nome_auth, context)

    await update.message.reply_text("⏳ Creazione backup, compressione e invio email in corso...", reply_markup=markup)

    try:
        zip_bytes, zip_filename, conteggi = _crea_archivio_backup_zip()
        destinatario = _invia_backup_email(zip_bytes, zip_filename, conteggi)
        tot_tabelle = len(conteggi)
        await update.message.reply_text(
            f"✅ Backup completato e inviato a {destinatario}\n"
            f"File: {zip_filename}\n"
            f"Tabelle esportate: {tot_tabelle}",
            reply_markup=markup,
        )
    except Exception as e:
        await update.message.reply_text(f"❌ Errore durante il backup: {e}", reply_markup=markup)


async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    user = update.effective_user
    uid = user.id if user else ""
    nome_tg = (user.first_name or user.username or "Utente") if user else "Utente"

    ruolo, amico, err_msg = _verifica_accesso_iniziale(uid)
    if ruolo == "negato":
        await update.message.reply_text(err_msg)
        return

    if _is_authenticated(uid, context):
        info = _get_session_info(uid, context)
        nome_auth = info.get("nome") or nome_tg
        testo = _messaggio_bentornato_amico(nome_auth) if not info.get("is_admin") else f"Benvenuto {nome_auth}!"
        msg = _componi_testo_ingresso(f"{testo}\nSeleziona un'operazione:", uid, context)
        await update.message.reply_text(
            msg,
            reply_markup=build_main_keyboard(uid, nome_auth, context),
        )
        return

    if ruolo == "amico" and amico and not (amico.get("password") or "").strip():
        nome_auth = amico.get("nome") or nome_tg
        permessi = amico.get("permessi") or {}
        _set_authenticated(uid, False, nome_auth, permessi, context)
        testo = _messaggio_bentornato_amico(nome_auth)
        msg = _componi_testo_ingresso(f"{testo}\nSeleziona un'operazione:", uid, context)
        await update.message.reply_text(
            msg,
            reply_markup=build_main_keyboard(uid, nome_auth, context),
        )
        return

    if context and context.user_data is not None:
        context.user_data["awaiting_password"] = True

    ruolo_label = "Admin" if ruolo == "admin" else "Amico"
    await update.message.reply_text(
        f"Doppia chiave di accesso ({ruolo_label} ID: {uid}).\nInserisci la password:"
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


async def handle_web_app_data(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message or not update.message.web_app_data:
        return
    user = update.effective_user
    uid = user.id if user else ""
    nome_tg = (user.first_name or user.username or "Utente") if user else "Utente"

    ruolo, _, err_msg = _verifica_accesso_iniziale(uid)
    if ruolo == "negato":
        await update.message.reply_text(err_msg)
        return

    raw_data = update.message.web_app_data.data or ""
    action = ""
    try:
        payload = json.loads(raw_data)
        if isinstance(payload, dict):
            action = str(payload.get("action") or "").strip().lower()
    except Exception:
        action = raw_data.strip().lower()

    if action == "home":
        info = _get_session_info(uid, context)
        nome_auth = info.get("nome") or nome_tg
        await update.message.reply_text(
            f"Benvenuto {nome_auth}!\nSeleziona un'operazione:",
            reply_markup=build_main_keyboard(uid, nome_auth, context),
        )


async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message or not update.message.text:
        return
    txt = update.message.text.strip()
    user = update.effective_user
    uid = user.id if user else ""
    nome_tg = (user.first_name or user.username or "Utente") if user else "Utente"

    ruolo, _, err_msg = _verifica_accesso_iniziale(uid)
    if ruolo == "negato":
        await update.message.reply_text(err_msg)
        return

    if not _is_authenticated(uid, context):
        ok, nome_db, permessi_db, pwd_err = _verifica_password_utente(uid, txt)
        if ok:
            nome_finale = nome_db or nome_tg
            is_admin = ruolo == "admin"
            _set_authenticated(uid, is_admin, nome_finale, permessi_db, context)
            try:
                await update.message.delete()
            except Exception:
                pass
            testo = _messaggio_bentornato_amico(nome_finale) if not is_admin else f"Accesso verificato! Benvenuto {nome_finale}."
            msg = _componi_testo_ingresso(f"{testo}\nSeleziona un'operazione:", uid, context)
            await update.message.reply_text(
                msg,
                reply_markup=build_main_keyboard(uid, nome_finale, context),
            )
        else:
            if context and context.user_data is not None:
                context.user_data["awaiting_password"] = True
            await update.message.reply_text(
                f"{pwd_err}\nID Telegram: {uid}\nRiprova inserendo la password:"
            )
        return

    if txt.lower() in ("/backup", "backup"):
        await cmd_backup(update, context)
        return

    info = _get_session_info(uid, context)
    nome_auth = info.get("nome") or nome_tg
    markup = build_main_keyboard(uid, nome_auth, context)

    if txt in COMANDI_PAGINE:
        if not _has_module_permission(uid, txt, context):
            await update.message.reply_text(
                f"Permesso non abilitato per il modulo: {txt}",
                reply_markup=markup,
            )
            return
        pagina, etichetta = COMANDI_PAGINE[txt]
        url = _build_webapp_url(pagina, uid, nome_auth)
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
    resolved_tok = _resolve_bot_token()
    if resolved_tok:
        BOT_TOKEN = resolved_tok
    AUTHORIZED_IDS = _resolve_admin_ids()
    BOT_PASSWORD = _resolve_bot_password()

    if telegram_app is not None:
        return telegram_app
    if not BOT_TOKEN:
        return None
    app_bot = Application.builder().token(BOT_TOKEN).build()
    app_bot.add_handler(CommandHandler("start", cmd_start))
    app_bot.add_handler(CommandHandler("logout", cmd_logout))
    app_bot.add_handler(CommandHandler("backup", cmd_backup))
    app_bot.add_handler(MessageHandler(filters.StatusUpdate.WEB_APP_DATA, handle_web_app_data))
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
        print("Errore: imposta BOT_TOKEN o TELEGRAM_BOT_TOKEN nel file .env (oppure nelle variabili d'ambiente) prima di avviare bot.py.")
        print(f"Percorso .env controllato: {Path(__file__).resolve().parent / '.env'}")
    else:
        print("Bot avviato in polling...")
        app_bot.run_polling(allowed_updates=Update.ALL_TYPES)