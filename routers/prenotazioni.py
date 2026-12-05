import base64
import json
import os
import smtplib
from email.message import EmailMessage
from pathlib import Path
from typing import Any
from urllib.parse import urlencode
from urllib.request import Request as UrlRequest, urlopen

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse

try:
    from db import db_conn
except Exception:
    db_conn = None

BASE_DIR = Path(__file__).resolve().parent.parent
router = APIRouter()


def _parse_env_value(raw_val: str) -> str:
    val = raw_val.strip()
    if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
        return val[1:-1]
    if " #" in val:
        val = val.split(" #", 1)[0].strip()
    return val


def _load_env_fallback() -> None:
    candidates = [
        BASE_DIR / ".env",
        BASE_DIR.parent / ".env",
        Path.cwd() / ".env",
    ]
    seen: set[Path] = set()
    for p in candidates:
        rp = p.resolve()
        if rp in seen or not rp.exists() or not rp.is_file():
            continue
        seen.add(rp)
        for line in rp.read_text(encoding="utf-8", errors="replace").splitlines():
            s = line.strip()
            if not s or s.startswith("#") or "=" not in s:
                continue
            k, v = s.split("=", 1)
            k = k.strip()
            if k and not (os.environ.get(k) or "").strip():
                os.environ[k] = _parse_env_value(v)


_load_env_fallback()


def _estrai_id(row: Any) -> int | None:
    if not row:
        return None
    if isinstance(row, dict):
        val = row.get("id")
        return int(val) if val is not None else None
    return int(row[0]) if row[0] is not None else None


def _data_str(val: Any) -> str:
    if not val:
        return ""
    s = str(val).strip()
    if len(s) >= 10 and s[4] == "-" and s[7] == "-":
        return f"{s[8:10]}/{s[5:7]}/{s[0:4]}"
    return s[:10]


def _ensure_schema(cur: Any) -> None:
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS resellers (
            id SERIAL PRIMARY KEY,
            nominativo TEXT NOT NULL UNIQUE
        );
        """
    )
    cur.execute("ALTER TABLE resellers ADD COLUMN IF NOT EXISTS codice VARCHAR(50) NOT NULL DEFAULT '';")
    cur.execute("ALTER TABLE resellers ADD COLUMN IF NOT EXISTS ruolo VARCHAR(100) NOT NULL DEFAULT 'Reseller';")
    cur.execute("ALTER TABLE resellers ADD COLUMN IF NOT EXISTS telegram_id VARCHAR(64) NOT NULL DEFAULT '';")
    cur.execute("ALTER TABLE resellers ADD COLUMN IF NOT EXISTS telegram_username VARCHAR(100) NOT NULL DEFAULT '';")
    cur.execute("ALTER TABLE resellers ADD COLUMN IF NOT EXISTS telefono VARCHAR(50) NOT NULL DEFAULT '';")
    cur.execute("ALTER TABLE resellers ADD COLUMN IF NOT EXISTS whatsapp VARCHAR(50) NOT NULL DEFAULT '';")
    cur.execute("ALTER TABLE resellers ADD COLUMN IF NOT EXISTS email VARCHAR(255) NOT NULL DEFAULT '';")
    cur.execute("ALTER TABLE resellers ADD COLUMN IF NOT EXISTS canale_telegram BOOLEAN NOT NULL DEFAULT TRUE;")
    cur.execute("ALTER TABLE resellers ADD COLUMN IF NOT EXISTS canale_email BOOLEAN NOT NULL DEFAULT TRUE;")
    cur.execute("ALTER TABLE resellers ADD COLUMN IF NOT EXISTS canale_sms BOOLEAN NOT NULL DEFAULT TRUE;")
    cur.execute("ALTER TABLE resellers ADD COLUMN IF NOT EXISTS canale_whatsapp BOOLEAN NOT NULL DEFAULT TRUE;")
    cur.execute("ALTER TABLE resellers ADD COLUMN IF NOT EXISTS attivo BOOLEAN NOT NULL DEFAULT TRUE;")
    cur.execute("ALTER TABLE resellers ADD COLUMN IF NOT EXISTS note TEXT NOT NULL DEFAULT '';")
    cur.execute(
        """
        INSERT INTO resellers (nominativo, codice, ruolo, attivo)
        VALUES ('Claudio', 'RES-01', 'Reseller', TRUE), ('Marco', 'RES-02', 'Reseller', TRUE)
        ON CONFLICT (nominativo) DO NOTHING;
        """
    )

    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS prenotazioni (
            id SERIAL PRIMARY KEY,
            numero VARCHAR(100) NOT NULL DEFAULT '',
            motivo TEXT NOT NULL DEFAULT '',
            dettaglio TEXT NOT NULL DEFAULT '',
            dispositivo VARCHAR(50) NOT NULL DEFAULT 'in possesso',
            quale_dispositivo VARCHAR(50) NOT NULL DEFAULT 'Cellulare',
            data_per_il VARCHAR(20) NOT NULL DEFAULT '',
            ora_per_il VARCHAR(20) NOT NULL DEFAULT '',
            luogo TEXT NOT NULL DEFAULT '',
            amico_di VARCHAR(255) NOT NULL DEFAULT '',
            telegram_id VARCHAR(64) NOT NULL DEFAULT '',
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        );
        """
    )
    cur.execute("ALTER TABLE prenotazioni ADD COLUMN IF NOT EXISTS numero VARCHAR(100) NOT NULL DEFAULT '';")
    cur.execute("ALTER TABLE prenotazioni ADD COLUMN IF NOT EXISTS motivo TEXT NOT NULL DEFAULT '';")
    cur.execute("ALTER TABLE prenotazioni ADD COLUMN IF NOT EXISTS dettaglio TEXT NOT NULL DEFAULT '';")
    cur.execute("ALTER TABLE prenotazioni ADD COLUMN IF NOT EXISTS dispositivo VARCHAR(50) NOT NULL DEFAULT 'in possesso';")
    cur.execute("ALTER TABLE prenotazioni ADD COLUMN IF NOT EXISTS quale_dispositivo VARCHAR(50) NOT NULL DEFAULT 'Cellulare';")
    cur.execute("ALTER TABLE prenotazioni ADD COLUMN IF NOT EXISTS data_per_il VARCHAR(20) NOT NULL DEFAULT '';")
    cur.execute("ALTER TABLE prenotazioni ADD COLUMN IF NOT EXISTS ora_per_il VARCHAR(20) NOT NULL DEFAULT '';")
    cur.execute("ALTER TABLE prenotazioni ADD COLUMN IF NOT EXISTS luogo TEXT NOT NULL DEFAULT '';")
    cur.execute("ALTER TABLE prenotazioni ADD COLUMN IF NOT EXISTS amico_di VARCHAR(255) NOT NULL DEFAULT '';")
    cur.execute("ALTER TABLE prenotazioni ADD COLUMN IF NOT EXISTS telegram_id VARCHAR(64) NOT NULL DEFAULT '';")


def _row_to_dict(r: Any) -> dict[str, Any]:
    if isinstance(r, dict):
        return {
            "id": r.get("id"),
            "numero": r.get("numero") or "",
            "motivo": r.get("motivo") or "",
            "dettaglio": r.get("dettaglio") or "",
            "dispositivo": r.get("dispositivo") or "in possesso",
            "quale_dispositivo": r.get("quale_dispositivo") or "Cellulare",
            "data_per_il": _data_str(r.get("data_per_il")),
            "ora_per_il": r.get("ora_per_il") or "",
            "luogo": r.get("luogo") or "",
            "amico_di": r.get("amico_di") or "",
            "telegram_id": r.get("telegram_id") or "",
            "created_at": str(r.get("created_at") or ""),
        }
    return {
        "id": r[0] if len(r) > 0 else None,
        "numero": r[1] or "" if len(r) > 1 else "",
        "motivo": r[2] or "" if len(r) > 2 else "",
        "dettaglio": r[3] or "" if len(r) > 3 else "",
        "dispositivo": r[4] or "in possesso" if len(r) > 4 else "in possesso",
        "quale_dispositivo": r[5] or "Cellulare" if len(r) > 5 else "Cellulare",
        "data_per_il": _data_str(r[6]) if len(r) > 6 else "",
        "ora_per_il": r[7] or "" if len(r) > 7 else "",
        "luogo": r[8] or "" if len(r) > 8 else "",
        "amico_di": r[9] or "" if len(r) > 9 else "",
        "telegram_id": r[10] or "" if len(r) > 10 else "",
        "created_at": str(r[11] or "") if len(r) > 11 else "",
    }


def _get_resellers() -> list[dict[str, Any]]:
    _load_env_fallback()
    resellers: list[dict[str, Any]] = [
        {
            "codice": "RES-01",
            "nominativo": "Claudio",
            "ruolo": "Reseller",
            "telegram_id": (os.environ.get("RESELLER_CLAUDIO_TG_ID") or os.environ.get("CLAUDIO_TELEGRAM_ID") or "").strip(),
            "telegram_username": "",
            "telefono": (os.environ.get("RESELLER_CLAUDIO_PHONE") or os.environ.get("CLAUDIO_PHONE") or "").strip(),
            "whatsapp": (os.environ.get("RESELLER_CLAUDIO_WHATSAPP") or os.environ.get("RESELLER_CLAUDIO_PHONE") or os.environ.get("CLAUDIO_PHONE") or "").strip(),
            "email": (os.environ.get("RESELLER_CLAUDIO_EMAIL") or os.environ.get("CLAUDIO_EMAIL") or "").strip(),
            "canale_telegram": True,
            "canale_email": True,
            "canale_sms": True,
            "canale_whatsapp": True,
            "attivo": True,
            "note": "",
        },
        {
            "codice": "RES-02",
            "nominativo": "Marco",
            "ruolo": "Reseller",
            "telegram_id": (os.environ.get("RESELLER_MARCO_TG_ID") or os.environ.get("MARCO_TELEGRAM_ID") or "").strip(),
            "telegram_username": "",
            "telefono": (os.environ.get("RESELLER_MARCO_PHONE") or os.environ.get("MARCO_PHONE") or "").strip(),
            "whatsapp": (os.environ.get("RESELLER_MARCO_WHATSAPP") or os.environ.get("RESELLER_MARCO_PHONE") or os.environ.get("MARCO_PHONE") or "").strip(),
            "email": (os.environ.get("RESELLER_MARCO_EMAIL") or os.environ.get("MARCO_EMAIL") or "").strip(),
            "canale_telegram": True,
            "canale_email": True,
            "canale_sms": True,
            "canale_whatsapp": True,
            "attivo": True,
            "note": "",
        },
    ]

    if db_conn is not None:
        conn = None
        try:
            conn = db_conn()
            with conn.cursor() as cur:
                _ensure_schema(cur)
                cur.execute(
                    """
                    SELECT nominativo, codice, ruolo, telegram_id, telegram_username,
                           telefono, whatsapp, email, canale_telegram, canale_email,
                           canale_sms, canale_whatsapp, attivo, note
                    FROM resellers
                    WHERE LOWER(TRIM(COALESCE(nominativo, ''))) IN ('claudio', 'marco')
                    """
                )
                rows = cur.fetchall() or []
                conn.commit()
                for r in rows:
                    if isinstance(r, dict):
                        rec = {
                            "nominativo": str(r.get("nominativo") or "").strip(),
                            "codice": str(r.get("codice") or "").strip(),
                            "ruolo": str(r.get("ruolo") or "Reseller").strip(),
                            "telegram_id": str(r.get("telegram_id") or "").strip(),
                            "telegram_username": str(r.get("telegram_username") or "").strip(),
                            "telefono": str(r.get("telefono") or "").strip(),
                            "whatsapp": str(r.get("whatsapp") or "").strip(),
                            "email": str(r.get("email") or "").strip(),
                            "canale_telegram": bool(r.get("canale_telegram", True)),
                            "canale_email": bool(r.get("canale_email", True)),
                            "canale_sms": bool(r.get("canale_sms", True)),
                            "canale_whatsapp": bool(r.get("canale_whatsapp", True)),
                            "attivo": bool(r.get("attivo", True)),
                            "note": str(r.get("note") or "").strip(),
                        }
                    else:
                        rec = {
                            "nominativo": str(r[0] or "").strip(),
                            "codice": str(r[1] or "").strip(),
                            "ruolo": str(r[2] or "Reseller").strip(),
                            "telegram_id": str(r[3] or "").strip(),
                            "telegram_username": str(r[4] or "").strip(),
                            "telefono": str(r[5] or "").strip(),
                            "whatsapp": str(r[6] or "").strip(),
                            "email": str(r[7] or "").strip(),
                            "canale_telegram": bool(r[8]) if len(r) > 8 else True,
                            "canale_email": bool(r[9]) if len(r) > 9 else True,
                            "canale_sms": bool(r[10]) if len(r) > 10 else True,
                            "canale_whatsapp": bool(r[11]) if len(r) > 11 else True,
                            "attivo": bool(r[12]) if len(r) > 12 else True,
                            "note": str(r[13] or "").strip() if len(r) > 13 else "",
                        }

                    for item in resellers:
                        if item["nominativo"].lower() == rec["nominativo"].lower():
                            for k, v in rec.items():
                                if isinstance(v, bool):
                                    item[k] = v
                                elif v:
                                    item[k] = v
                            if not item["whatsapp"] and item["telefono"]:
                                item["whatsapp"] = item["telefono"]
        except Exception:
            if conn is not None:
                try:
                    conn.rollback()
                except Exception:
                    pass
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass

    return [r for r in resellers if r.get("attivo", True)]


def _formatta_testo_prenotazione(rec: dict[str, Any], reseller_rec: dict[str, Any]) -> str:
    destinatario = str(reseller_rec.get("nominativo") or "").strip() or "Reseller"
    return (
        f"Ciao {destinatario}, nuova prenotazione inoltrata:\n"
        f"- Numero: {rec.get('numero') or '-'}\n"
        f"- Motivo: {rec.get('motivo') or '-'}\n"
        f"- Dettaglio: {rec.get('dettaglio') or '-'}\n"
        f"- Dispositivo: {rec.get('dispositivo') or '-'}\n"
        f"- QualeDispositivo: {rec.get('quale_dispositivo') or '-'}\n"
        f"- DataPerIl: {rec.get('data_per_il') or '-'}\n"
        f"- OraPerIl: {rec.get('ora_per_il') or '-'}\n"
        f"- Luogo: {rec.get('luogo') or '-'}\n"
        f"- AmicoDi: {rec.get('amico_di') or '-'}"
    )


def _invia_telegram(chat_id: str, testo: str) -> bool:
    token = (os.environ.get("TELEGRAM_BOT_TOKEN") or os.environ.get("BOT_TOKEN") or "").strip()
    if not token or not chat_id:
        return False
    try:
        url = f"https://api.telegram.org/bot{token}/sendMessage"
        payload = json.dumps({"chat_id": chat_id, "text": testo}).encode("utf-8")
        req = UrlRequest(url, data=payload, headers={"Content-Type": "application/json"}, method="POST")
        with urlopen(req, timeout=8) as resp:
            return resp.status == 200
    except Exception:
        return False


def _invia_email(to_email: str, oggetto: str, corpo: str) -> bool:
    host = (os.environ.get("SMTP_HOST") or "").strip()
    user = (os.environ.get("SMTP_USER") or "").strip()
    password = (os.environ.get("SMTP_PASS") or os.environ.get("SMTP_PASSWORD") or "").strip()
    mittente = (os.environ.get("SMTP_FROM") or user).strip()
    port_raw = (os.environ.get("SMTP_PORT") or "587").strip()
    try:
        port = int(port_raw)
    except ValueError:
        port = 587

    if not host or not to_email or not mittente:
        return False

    try:
        msg = EmailMessage()
        msg["Subject"] = oggetto
        msg["From"] = mittente
        msg["To"] = to_email
        msg.set_content(corpo)

        if port == 465:
            with smtplib.SMTP_SSL(host, port, timeout=10) as server:
                if user and password:
                    server.login(user, password)
                server.send_message(msg)
        else:
            with smtplib.SMTP(host, port, timeout=10) as server:
                server.starttls()
                if user and password:
                    server.login(user, password)
                server.send_message(msg)
        return True
    except Exception:
        return False


def _invia_sms(telefono: str, testo: str) -> bool:
    if not telefono:
        return False

    webhook_url = (os.environ.get("SMS_WEBHOOK_URL") or "").strip()
    if webhook_url:
        try:
            payload = json.dumps({"to": telefono, "message": testo}).encode("utf-8")
            req = UrlRequest(webhook_url, data=payload, headers={"Content-Type": "application/json"}, method="POST")
            with urlopen(req, timeout=8) as resp:
                return 200 <= resp.status < 300
        except Exception:
            return False

    sid = (os.environ.get("TWILIO_ACCOUNT_SID") or "").strip()
    token = (os.environ.get("TWILIO_AUTH_TOKEN") or "").strip()
    from_num = (os.environ.get("TWILIO_SMS_FROM") or "").strip()
    if sid and token and from_num:
        try:
            url = f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json"
            data = urlencode({"To": telefono, "From": from_num, "Body": testo}).encode("utf-8")
            auth_b64 = base64.b64encode(f"{sid}:{token}".encode("utf-8")).decode("ascii")
            req = UrlRequest(
                url,
                data=data,
                headers={
                    "Authorization": f"Basic {auth_b64}",
                    "Content-Type": "application/x-www-form-urlencoded",
                },
                method="POST",
            )
            with urlopen(req, timeout=8) as resp:
                return 200 <= resp.status < 300
        except Exception:
            return False

    return False


def _invia_whatsapp(destinatario_wa: str, testo: str) -> bool:
    if not destinatario_wa:
        return False

    webhook_url = (os.environ.get("WHATSAPP_WEBHOOK_URL") or "").strip()
    if webhook_url:
        try:
            payload = json.dumps({"to": destinatario_wa, "message": testo}).encode("utf-8")
            req = UrlRequest(webhook_url, data=payload, headers={"Content-Type": "application/json"}, method="POST")
            with urlopen(req, timeout=8) as resp:
                return 200 <= resp.status < 300
        except Exception:
            return False

    sid = (os.environ.get("TWILIO_ACCOUNT_SID") or "").strip()
    token = (os.environ.get("TWILIO_AUTH_TOKEN") or "").strip()
    from_wa = (os.environ.get("TWILIO_WHATSAPP_FROM") or "").strip()
    if sid and token and from_wa:
        try:
            to_wa = destinatario_wa if destinatario_wa.startswith("whatsapp:") else f"whatsapp:{destinatario_wa}"
            from_fmt = from_wa if from_wa.startswith("whatsapp:") else f"whatsapp:{from_wa}"
            url = f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json"
            data = urlencode({"To": to_wa, "From": from_fmt, "Body": testo}).encode("utf-8")
            auth_b64 = base64.b64encode(f"{sid}:{token}".encode("utf-8")).decode("ascii")
            req = UrlRequest(
                url,
                data=data,
                headers={
                    "Authorization": f"Basic {auth_b64}",
                    "Content-Type": "application/x-www-form-urlencoded",
                },
                method="POST",
            )
            with urlopen(req, timeout=8) as resp:
                return 200 <= resp.status < 300
        except Exception:
            return False

    return False


def _inoltra_a_reseller(rec: dict[str, Any]) -> dict[str, Any]:
    resellers = _get_resellers()
    esiti: list[dict[str, Any]] = []
    for r in resellers:
        nominativo = r["nominativo"]
        testo = _formatta_testo_prenotazione(rec, r)
        oggetto = f"Prenotazione #{rec.get('numero') or rec.get('id') or ''} - {rec.get('motivo') or 'Nuova richiesta'}"

        stato_tg = _invia_telegram(r.get("telegram_id", ""), testo) if r.get("canale_telegram", True) else False
        stato_mail = _invia_email(r.get("email", ""), oggetto, testo) if r.get("canale_email", True) else False
        stato_sms = _invia_sms(r.get("telefono", ""), testo) if r.get("canale_sms", True) else False
        wa_target = r.get("whatsapp") or r.get("telefono") or ""
        stato_wa = _invia_whatsapp(wa_target, testo) if r.get("canale_whatsapp", True) else False

        esiti.append(
            {
                "codice": r.get("codice", ""),
                "nominativo": nominativo,
                "telegram": stato_tg,
                "email": stato_mail,
                "sms": stato_sms,
                "whatsapp": stato_wa,
            }
        )
    return {"resellers": esiti}


@router.get("/prenotazioni.html")
def pagina_prenotazioni():
    percorso = BASE_DIR / "prenotazioni.html"
    if not percorso.exists():
        raise HTTPException(status_code=404, detail="prenotazioni.html non trovato.")
    return FileResponse(percorso)


@router.get("/api/prenotazioni")
def lista_prenotazioni(request: Request):
    if db_conn is None:
        raise HTTPException(status_code=500, detail="Connessione database non disponibile.")
    conn = None
    try:
        conn = db_conn()
        with conn.cursor() as cur:
            _ensure_schema(cur)
            cur.execute("SELECT * FROM prenotazioni ORDER BY id DESC;")
            rows = cur.fetchall() or []
            conn.commit()
            return [_row_to_dict(r) for r in rows]
    except HTTPException:
        raise
    except Exception as exc:
        if conn is not None:
            try:
                conn.rollback()
            except Exception:
                pass
        raise HTTPException(status_code=500, detail=f"Errore lettura prenotazioni: {exc}") from exc
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


@router.post("/api/prenotazioni")
async def crea_prenotazione(payload: dict, request: Request):
    if db_conn is None:
        raise HTTPException(status_code=500, detail="Connessione database non disponibile.")
    dati = payload.get("dati") if isinstance(payload.get("dati"), dict) else payload

    numero = str(dati.get("numero") or "").strip()
    motivo = str(dati.get("motivo") or "").strip()
    dettaglio = str(dati.get("dettaglio") or "").strip()
    dispositivo = str(dati.get("dispositivo") or "in possesso").strip()
    quale_dispositivo = str(dati.get("quale_dispositivo") or "Cellulare").strip()
    data_per_il = str(dati.get("data_per_il") or "").strip()
    ora_per_il = str(dati.get("ora_per_il") or "").strip()
    luogo = str(dati.get("luogo") or "").strip()
    amico_di = str(dati.get("amico_di") or "").strip()
    telegram_id = str(dati.get("telegram_id") or dati.get("user_id") or "").strip()
    inoltra = bool(dati.get("inoltra", True))

    if not motivo and not numero:
        raise HTTPException(status_code=400, detail="Inserisci almeno Numero o Motivo.")

    conn = None
    try:
        conn = db_conn()
        with conn.cursor() as cur:
            _ensure_schema(cur)
            cur.execute(
                """
                INSERT INTO prenotazioni (
                    numero, motivo, dettaglio, dispositivo, quale_dispositivo,
                    data_per_il, ora_per_il, luogo, amico_di, telegram_id
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING *;
                """,
                (
                    numero,
                    motivo,
                    dettaglio,
                    dispositivo,
                    quale_dispositivo,
                    data_per_il,
                    ora_per_il,
                    luogo,
                    amico_di,
                    telegram_id,
                ),
            )
            row = cur.fetchone()
            conn.commit()
            record = _row_to_dict(row)
            notifiche = _inoltra_a_reseller(record) if inoltra else {"resellers": []}
            return {"ok": True, "id": record.get("id"), "record": record, "notifiche": notifiche}
    except HTTPException:
        raise
    except Exception as exc:
        if conn is not None:
            try:
                conn.rollback()
            except Exception:
                pass
        raise HTTPException(status_code=500, detail=f"Errore salvataggio prenotazione: {exc}") from exc
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


@router.put("/api/prenotazioni/{prenotazione_id}")
async def modifica_prenotazione(prenotazione_id: int, payload: dict, request: Request):
    if db_conn is None:
        raise HTTPException(status_code=500, detail="Connessione database non disponibile.")
    dati = payload.get("dati") if isinstance(payload.get("dati"), dict) else payload

    numero = str(dati.get("numero") or "").strip()
    motivo = str(dati.get("motivo") or "").strip()
    dettaglio = str(dati.get("dettaglio") or "").strip()
    dispositivo = str(dati.get("dispositivo") or "in possesso").strip()
    quale_dispositivo = str(dati.get("quale_dispositivo") or "Cellulare").strip()
    data_per_il = str(dati.get("data_per_il") or "").strip()
    ora_per_il = str(dati.get("ora_per_il") or "").strip()
    luogo = str(dati.get("luogo") or "").strip()
    amico_di = str(dati.get("amico_di") or "").strip()
    telegram_id = str(dati.get("telegram_id") or dati.get("user_id") or "").strip()
    inoltra = bool(dati.get("inoltra", True))

    conn = None
    try:
        conn = db_conn()
        with conn.cursor() as cur:
            _ensure_schema(cur)
            cur.execute(
                """
                UPDATE prenotazioni SET
                    numero = %s,
                    motivo = %s,
                    dettaglio = %s,
                    dispositivo = %s,
                    quale_dispositivo = %s,
                    data_per_il = %s,
                    ora_per_il = %s,
                    luogo = %s,
                    amico_di = %s,
                    telegram_id = %s
                WHERE id = %s
                RETURNING *;
                """,
                (
                    numero,
                    motivo,
                    dettaglio,
                    dispositivo,
                    quale_dispositivo,
                    data_per_il,
                    ora_per_il,
                    luogo,
                    amico_di,
                    telegram_id,
                    int(prenotazione_id),
                ),
            )
            row = cur.fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Prenotazione non trovata.")
            conn.commit()
            record = _row_to_dict(row)
            notifiche = _inoltra_a_reseller(record) if inoltra else {"resellers": []}
            return {"ok": True, "id": record.get("id"), "record": record, "notifiche": notifiche}
    except HTTPException:
        raise
    except Exception as exc:
        if conn is not None:
            try:
                conn.rollback()
            except Exception:
                pass
        raise HTTPException(status_code=500, detail=f"Errore modifica prenotazione: {exc}") from exc
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


@router.delete("/api/prenotazioni/{prenotazione_id}")
def elimina_prenotazione(prenotazione_id: int, request: Request):
    if db_conn is None:
        raise HTTPException(status_code=500, detail="Connessione database non disponibile.")
    conn = None
    try:
        conn = db_conn()
        with conn.cursor() as cur:
            _ensure_schema(cur)
            cur.execute("DELETE FROM prenotazioni WHERE id = %s RETURNING id;", (int(prenotazione_id),))
            eliminato = cur.fetchone()
            if not eliminato:
                raise HTTPException(status_code=404, detail="Prenotazione non trovata.")
            conn.commit()
            return {"ok": True, "id": _estrai_id(eliminato)}
    except HTTPException:
        raise
    except Exception as exc:
        if conn is not None:
            try:
                conn.rollback()
            except Exception:
                pass
        raise HTTPException(status_code=500, detail=f"Errore cancellazione prenotazione: {exc}") from exc
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass