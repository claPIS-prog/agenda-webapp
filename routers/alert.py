import json
import os
import sys
from pathlib import Path
from typing import Any
from fastapi import APIRouter, HTTPException, Request

_HERE = Path(__file__).resolve().parent
_ROOT = _HERE.parent
for _p in (str(_HERE), str(_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

try:
    from db import db_conn
except Exception:
    try:
        from database import db_conn
    except Exception:
        db_conn = None

router = APIRouter()

_CONFIG_CACHE: dict[str, Any] = {}


def _parse_env_value(raw_val: str) -> str:
    val = raw_val.strip()
    if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
        return val[1:-1]
    if " #" in val:
        val = val.split(" #", 1)[0].strip()
    return val


def load_env_files() -> None:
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
            if key not in os.environ or not (os.environ.get(key) or "").strip():
                os.environ[key] = parsed


def _to_float(val: Any, default: float = 0.0) -> float:
    if val is None or val == "":
        return default
    if isinstance(val, (int, float)):
        return float(val)
    s = str(val).strip().replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return default


def format_numero(val: float | int | None) -> str:
    if val is None:
        return "0"
    num = float(val)
    if abs(num - round(num)) < 1e-9:
        return str(int(round(num)))
    return f"{num:.2f}".rstrip("0").rstrip(".")


def _ensure_alert_table(cur) -> None:
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS alert_config (
            chiave TEXT PRIMARY KEY,
            valore_json JSONB NOT NULL DEFAULT '{}'::jsonb,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        """
    )


def get_soglia_alert(chiave: str = "alert", default: float = 0.0) -> float:
    """
    Recupera la soglia globale per l'alert indicato.
    Ordine di priorita:
    1) Tabella DB `alert_config` (se presente e configurata)
    2) Variabili d'ambiente (`ALERT`, `BOT_ALERT_CREDITI_SOGLIA`, `ALERT_CREDITI_SOGLIA`, `SOGLIA_ALERT_CREDITI`)
    3) Valore di default (`0.0`)
    """
    load_env_files()

    if db_conn is not None:
        try:
            conn = db_conn()
            try:
                with conn.cursor() as cur:
                    _ensure_alert_table(cur)
                    cur.execute(
                        "SELECT valore_json FROM alert_config WHERE chiave = %s LIMIT 1;",
                        (chiave,),
                    )
                    row = cur.fetchone()
                    conn.commit()
                    if row:
                        raw_val = row["valore_json"] if isinstance(row, dict) else row[0]
                        if isinstance(raw_val, str) and raw_val.strip():
                            raw_val = json.loads(raw_val)
                        if isinstance(raw_val, dict) and "soglia" in raw_val:
                            return max(0.0, _to_float(raw_val.get("soglia"), default))
                        if raw_val is not None and not isinstance(raw_val, dict):
                            return max(0.0, _to_float(raw_val, default))
            finally:
                conn.close()
        except Exception:
            pass

    env_keys = (
        ("ALERT", "BOT_ALERT_CREDITI_SOGLIA", "ALERT_CREDITI_SOGLIA", "SOGLIA_ALERT_CREDITI")
        if chiave == "alert"
        else (chiave.upper(), "ALERT")
    )
    for k in env_keys:
        raw_env = (os.environ.get(k) or "").strip()
        if raw_env != "":
            return max(0.0, _to_float(raw_env, default))

    if chiave in _CONFIG_CACHE:
        return max(0.0, _to_float(_CONFIG_CACHE[chiave], default))

    return max(0.0, float(default))


def set_soglia_alert(soglia: float, chiave: str = "alert") -> dict[str, Any]:
    """
    Salva la soglia globale nel DB (se disponibile) e in cache memoria.
    """
    val = max(0.0, _to_float(soglia, 0.0))
    _CONFIG_CACHE[chiave] = val
    os.environ["ALERT"] = format_numero(val)

    if db_conn is not None:
        conn = None
        try:
            conn = db_conn()
            with conn.cursor() as cur:
                _ensure_alert_table(cur)
                payload = json.dumps({"soglia": val})
                cur.execute(
                    """
                    INSERT INTO alert_config (chiave, valore_json, updated_at)
                    VALUES (%s, %s::jsonb, CURRENT_TIMESTAMP)
                    ON CONFLICT (chiave) DO UPDATE
                    SET valore_json = EXCLUDED.valore_json,
                        updated_at = CURRENT_TIMESTAMP;
                    """,
                    (chiave, payload),
                )
            conn.commit()
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass

    return {"ok": True, "chiave": chiave, "alert": val, "soglia": val}


def calcola_saldo_crediti() -> float | None:
    """
    Calcola SaldoCrediti = Crediti Stock Iniziale + Crediti Acquistati - (Crediti Dati).
    """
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
                        FROM crediti;
                        """
                    )
                    rows_cred = cur.fetchall() or []
                    for r in rows_cred:
                        if isinstance(r, dict):
                            q = _to_float(r.get("quantita"), 0.0)
                            forn = str(r.get("fornitore") or r.get("modalita_pagamento") or "").strip().lower()
                            note = str(r.get("note") or "").strip().lower()
                        else:
                            q = _to_float(r[0] if len(r) > 0 else 0.0, 0.0)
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
                        FROM rinnovi;
                        """
                    )
                    row_rinn = cur.fetchone()
                    if row_rinn:
                        if isinstance(row_rinn, dict):
                            crediti_dati = _to_float(row_rinn.get("tot"), 0.0)
                        else:
                            crediti_dati = _to_float(row_rinn[0], 0.0)
                except Exception:
                    conn.rollback()

                return round(stock_iniziale + crediti_acquistati - crediti_dati, 4)
        finally:
            conn.close()
    except Exception:
        return None


def valuta_alert_crediti(
    abilitato: bool = True,
    soglia: float | None = None,
    saldo: float | None = None,
) -> dict[str, Any]:
    """
    Valuta se deve scattare l'alert crediti in base a permesso, saldo e soglia `alert`.
    Se `soglia == 0`, scatta per saldo <= 0.
    Se `soglia > 0`, scatta per saldo <= soglia.
    """
    soglia_effettiva = max(0.0, _to_float(soglia, get_soglia_alert("alert", 0.0)))
    saldo_effettivo = calcola_saldo_crediti() if saldo is None else _to_float(saldo, 0.0)

    if not abilitato or saldo_effettivo is None:
        return {
            "attivo": False,
            "tipo": "crediti",
            "saldo": saldo_effettivo,
            "alert": soglia_effettiva,
            "messaggio": "",
        }

    scatta = saldo_effettivo <= soglia_effettiva
    if not scatta:
        return {
            "attivo": False,
            "tipo": "crediti",
            "saldo": saldo_effettivo,
            "alert": soglia_effettiva,
            "messaggio": "",
        }

    msg = f"Attenzione. Il tuo credito a disposizione è {format_numero(saldo_effettivo)}"
    return {
        "attivo": True,
        "tipo": "crediti",
        "saldo": saldo_effettivo,
        "alert": soglia_effettiva,
        "messaggio": msg,
    }


def formatta_con_alert(testo_base: str, messaggio_alert: str) -> str:
    if messaggio_alert:
        return f"{testo_base}\n{messaggio_alert}"
    return testo_base


@router.get("/api/alert/config")
def api_get_alert_config():
    soglia = get_soglia_alert("alert", 0.0)
    return {"ok": True, "chiave": "alert", "alert": soglia, "soglia": soglia}


@router.post("/api/alert/config")
async def api_set_alert_config(request: Request):
    try:
        body = await request.json()
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"JSON non valido: {exc}") from exc

    raw = body or {}
    dati = raw.get("dati") if isinstance(raw.get("dati"), dict) else raw
    val = dati.get("alert") if "alert" in dati else dati.get("soglia")
    if val is None or str(val).strip() == "":
        raise HTTPException(status_code=400, detail="Valore alert mancante.")

    return set_soglia_alert(_to_float(val, 0.0), chiave="alert")


@router.get("/api/alert/crediti")
def api_get_alert_crediti(abilitato: bool = True):
    res = valuta_alert_crediti(abilitato=abilitato)
    return {"ok": True, **res}