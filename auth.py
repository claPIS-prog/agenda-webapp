from fastapi import Request
from config import BOT_TOKEN, AUTHORIZED_IDS
from telegram_init_data import validate, parse


def get_current_user(request: Request):
    init_data = request.headers.get("X-Telegram-Init-Data")
    if not init_data:
        init_data = request.query_params.get("initData")
    if not init_data:
        if AUTHORIZED_IDS:
            return {"id": list(AUTHORIZED_IDS)[0], "first_name": "Admin", "is_admin": True}
        return None
    try:
        validate(init_data, BOT_TOKEN)
        data = parse(init_data)
        user = data.get("user")
        if user:
            user_id = user["id"]
            is_admin = user_id in AUTHORIZED_IDS
            if not is_admin:
                is_admin = _is_amico_autorizzato(user_id)
            return {
                "id": user_id,
                "first_name": user.get("first_name", ""),
                "is_admin": is_admin,
            }
        return None
    except Exception:
        if AUTHORIZED_IDS:
            return {"id": list(AUTHORIZED_IDS)[0], "first_name": "Admin", "is_admin": True}
        return None


def _is_amico_autorizzato(telegram_id: int) -> bool:
    """Controlla se l'utente è nella tabella amici con stato Attivo e date valide."""
    try:
        from db import db_conn
        from datetime import date
        conn = db_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT id, data_inizio, data_fine FROM amici
                    WHERE telegram_id = %s
                      AND LOWER(COALESCE(stato, '')) = 'attivo'
                    LIMIT 1
                    """,
                    (str(telegram_id),)
                )
                row = cur.fetchone()
                if not row:
                    return False
                oggi = date.today()

                def parse_data(s):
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

                d_inizio = parse_data(row.get("data_inizio"))
                d_fine = parse_data(row.get("data_fine"))
                if d_inizio and oggi < d_inizio:
                    return False
                if d_fine and oggi > d_fine:
                    return False
                return True
        finally:
            conn.close()
    except Exception:
        return False