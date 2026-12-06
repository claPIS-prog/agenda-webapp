import json
from datetime import date, datetime
from pathlib import Path
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse

ROOT_DIR = Path(__file__).resolve().parent.parent
router = APIRouter()

MODULI_AMMESSI = [
    "Nuovo Nominativo", "Lista Contatti", "Scadenze", "Nuovo Rinnovo",
    "Storico Rinnovi", "Saldo Rinnovi", "Calcoli", "Crediti",
    "Resoconto", "Contabilità", "Evasioni", "Nota",
    "Files", "Tabelle", "Sicurezza", "Rinnovi",
    "Lista Rinnovi", "Personale", "Report", "Alert Crediti"
]


def _get_db_conn():
    for mod_name in ("database", "db"):
        try:
            mod = __import__(mod_name)
            for fn_name in ("db_conn", "get_db_conn", "get_connection", "connect"):
                fn = getattr(mod, fn_name, None)
                if callable(fn):
                    return fn()
        except Exception:
            continue
    raise HTTPException(status_code=500, detail="Funzione connessione DB non trovata in database.py.")


def _verifica_utente_se_disponibile(request: Request | None = None) -> None:
    if request is None:
        return
    for mod_name in ("auth", "database", "db"):
        try:
            mod = __import__(mod_name)
            fn = getattr(mod, "get_current_user", None)
            if callable(fn):
                fn(request)
                return
        except HTTPException:
            raise
        except Exception:
            continue


def _parse_permessi(raw_val) -> dict:
    base = {m: False for m in MODULI_AMMESSI}
    if isinstance(raw_val, str) and raw_val.strip():
        try:
            raw_val = json.loads(raw_val)
        except Exception:
            return base
    if isinstance(raw_val, dict):
        for m in MODULI_AMMESSI:
            if m in raw_val:
                base[m] = bool(raw_val[m])
        return base
    if isinstance(raw_val, list):
        for item in raw_val:
            s = str(item or "").strip()
            if s in base:
                base[s] = True
        return base
    return base


def _estrai_id(row) -> int | None:
    if not row:
        return None
    if isinstance(row, dict):
        val = row.get("id")
        return int(val) if val is not None else None
    return int(row[0]) if row[0] is not None else None


def _data_sql(val) -> date | None:
    if val is None:
        return None
    if isinstance(val, date) and not isinstance(val, datetime):
        return val
    if isinstance(val, datetime):
        return val.date()
    s = str(val).strip()[:10]
    if not s:
        return None
    if len(s) == 10 and s[4] == "-" and s[7] == "-":
        try:
            return date.fromisoformat(s)
        except ValueError:
            return None
    if len(s) == 10 and s[2] == "/" and s[5] == "/":
        try:
            dd, mm, yyyy = s.split("/")
            return date(int(yyyy), int(mm), int(dd))
        except ValueError:
            return None
    return None


def _data_str(val) -> str:
    d = _data_sql(val)
    if d is not None:
        return d.isoformat()
    if not val:
        return ""
    return str(val).strip()[:10]


def _data_it(val) -> str:
    s = _data_str(val)
    if len(s) == 10 and s[4] == "-" and s[7] == "-":
        yyyy, mm, dd = s.split("-")
        return f"{dd}/{mm}/{yyyy}"
    return s


def _ensure_schema(cur) -> None:
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS amici (
            id SERIAL PRIMARY KEY,
            nome TEXT DEFAULT '',
            telegram_id TEXT DEFAULT '',
            password TEXT DEFAULT '',
            stato TEXT DEFAULT 'Attivo',
            data_inizio DATE,
            data_revoca DATE,
            data_fine DATE,
            note TEXT DEFAULT '',
            permessi_json JSONB DEFAULT '{}'::jsonb,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        """
    )
    cur.execute("ALTER TABLE amici ADD COLUMN IF NOT EXISTS nome TEXT DEFAULT '';")
    cur.execute("ALTER TABLE amici ADD COLUMN IF NOT EXISTS telegram_id TEXT DEFAULT '';")
    cur.execute("ALTER TABLE amici ADD COLUMN IF NOT EXISTS password TEXT DEFAULT '';")
    cur.execute("ALTER TABLE amici ADD COLUMN IF NOT EXISTS stato TEXT DEFAULT 'Attivo';")
    cur.execute("ALTER TABLE amici ADD COLUMN IF NOT EXISTS data_inizio DATE;")
    cur.execute("ALTER TABLE amici ADD COLUMN IF NOT EXISTS data_revoca DATE;")
    cur.execute("ALTER TABLE amici ADD COLUMN IF NOT EXISTS data_fine DATE;")
    cur.execute("ALTER TABLE amici ADD COLUMN IF NOT EXISTS note TEXT DEFAULT '';")
    cur.execute("ALTER TABLE amici ADD COLUMN IF NOT EXISTS permessi_json JSONB DEFAULT '{}'::jsonb;")


def _formatta_record(r) -> dict:
    if isinstance(r, dict):
        raw = dict(r)
        permessi = _parse_permessi(raw.get("permessi_json"))
        d_inizio = _data_str(raw.get("data_inizio"))
        d_revoca = _data_str(raw.get("data_revoca"))
        d_fine = _data_str(raw.get("data_fine"))
        nome = raw.get("nome") or ""
        tg_id = raw.get("telegram_id") or ""
        pwd = raw.get("password") or ""
        stato = raw.get("stato") or "Attivo"
        note = raw.get("note") or ""
        rec_id = raw.get("id")
    else:
        permessi = _parse_permessi(r[9])
        d_inizio = _data_str(r[5])
        d_revoca = _data_str(r[6])
        d_fine = _data_str(r[7])
        rec_id = r[0]
        nome = r[1] or ""
        tg_id = r[2] or ""
        pwd = r[3] or ""
        stato = r[4] or "Attivo"
        note = r[8] or ""

    return {
        "id": rec_id,
        "nome": nome,
        "nominativo": nome,
        "telegram_id": tg_id,
        "user_id": tg_id,
        "password": pwd,
        "stato": stato,
        "data_inizio": d_inizio,
        "data_revoca": d_revoca,
        "data_fine": d_fine,
        "data_inizio_it": _data_it(d_inizio),
        "data_revoca_it": _data_it(d_revoca),
        "data_fine_it": _data_it(d_fine),
        "data_inizio_validita": d_inizio,
        "data_fine_validita": d_fine,
        "note": note,
        "informazioni": note,
        "permessi": permessi,
        "permessi_json": permessi,
        "permessi_attivi": sum(1 for v in permessi.values() if bool(v)),
    }


def _trova_html(nomi: list[str]) -> Path | None:
    for nome in nomi:
        for base in (ROOT_DIR, ROOT_DIR / "routers", ROOT_DIR / "static", ROOT_DIR / "templates"):
            p = base / nome
            if p.is_file():
                return p
    return None


@router.get("/amici.html")
@router.get("/amici")
def pagina_amici():
    percorso = _trova_html(["amici.html", "amici_4.html"])
    if not percorso:
        raise HTTPException(status_code=404, detail="amici.html non trovato.")
    return FileResponse(percorso)


@router.get("/lista_amici.html")
@router.get("/lista_amici")
def pagina_lista_amici():
    percorso = _trova_html(["lista_amici.html", "lista_amici_3.html"])
    if not percorso:
        raise HTTPException(status_code=404, detail="lista_amici.html non trovato.")
    return FileResponse(percorso)


@router.api_route("/api/amici/schema", methods=["GET", "POST"])
def schema_amici(request: Request):
    _verifica_utente_se_disponibile(request)
    conn = None
    try:
        conn = _get_db_conn()
        with conn.cursor() as cur:
            _ensure_schema(cur)
            cur.execute(
                """
                SELECT column_name, data_type
                FROM information_schema.columns
                WHERE table_schema = 'public' AND table_name = 'amici'
                ORDER BY ordinal_position;
                """
            )
            cols = cur.fetchall() or []
        conn.commit()
        colonne = [
            {"column_name": c["column_name"], "data_type": c["data_type"]}
            if isinstance(c, dict)
            else {"column_name": c[0], "data_type": c[1]}
            for c in cols
        ]
        return {"ok": True, "colonne": colonne}
    except HTTPException:
        raise
    except Exception as exc:
        if conn is not None:
            try:
                conn.rollback()
            except Exception:
                pass
        raise HTTPException(status_code=500, detail=f"Errore schema amici: {exc}") from exc
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


@router.get("/api/amici")
def lista_amici(request: Request):
    _verifica_utente_se_disponibile(request)
    conn = None
    try:
        conn = _get_db_conn()
        with conn.cursor() as cur:
            _ensure_schema(cur)
            cur.execute(
                """
                SELECT id, nome, telegram_id, password, stato,
                       data_inizio, data_revoca, data_fine, note, permessi_json
                FROM amici
                WHERE COALESCE(TRIM(nome), '') <> '72'
                ORDER BY nome ASC, id DESC;
                """
            )
            rows = cur.fetchall() or []
            conn.commit()
            return [_formatta_record(r) for r in rows]
    except HTTPException:
        raise
    except Exception as exc:
        if conn is not None:
            try:
                conn.rollback()
            except Exception:
                pass
        raise HTTPException(status_code=500, detail=f"Errore lettura amici: {exc}") from exc
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


def _persisti_amico(raw_payload: dict, forzato_id: int | None = None) -> dict:
    raw = raw_payload or {}
    dati = raw.get("dati") if isinstance(raw.get("dati"), dict) else raw
    merged = {**raw, **(dati if isinstance(dati, dict) else {})}

    nome = str(merged.get("nome") or merged.get("nominativo") or "").strip()
    telegram_id = str(merged.get("telegram_id") or merged.get("user_id") or "").strip()

    if nome == "72":
        nome = ""
    if not nome and telegram_id:
        nome = f"TG {telegram_id}"
    if not nome and not telegram_id:
        raise HTTPException(status_code=400, detail="Inserisci nominativo o ID Telegram.")

    password = str(merged.get("password") or "").strip()
    stato = str(merged.get("stato") or "Attivo").strip()
    d_inizio_sql = _data_sql(merged.get("data_inizio") or merged.get("data_inizio_validita"))
    d_revoca_sql = _data_sql(merged.get("data_revoca"))
    d_fine_sql = _data_sql(merged.get("data_fine") or merged.get("data_fine_validita"))
    note = str(merged.get("note") or merged.get("informazioni") or "").strip()

    permessi_raw = merged.get("permessi")
    if not permessi_raw:
        permessi_raw = merged.get("permessi_json")
    permessi = _parse_permessi(permessi_raw)
    permessi_json = json.dumps(permessi)

    amico_id = forzato_id
    if amico_id is None:
        raw_id = merged.get("id")
        if raw_id is not None and str(raw_id).strip() != "":
            try:
                parsed_id = int(str(raw_id).strip())
                if parsed_id > 0:
                    amico_id = parsed_id
            except ValueError:
                amico_id = None

    conn = None
    try:
        conn = _get_db_conn()
        with conn.cursor() as cur:
            _ensure_schema(cur)

            row = None
            if amico_id is not None:
                cur.execute(
                    """
                    UPDATE amici SET
                        nome = %s,
                        telegram_id = %s,
                        password = %s,
                        stato = %s,
                        data_inizio = %s,
                        data_revoca = %s,
                        data_fine = %s,
                        note = %s,
                        permessi_json = %s::jsonb
                    WHERE id = %s
                    RETURNING id, nome, telegram_id, password, stato,
                              data_inizio, data_revoca, data_fine, note, permessi_json;
                    """,
                    (
                        nome,
                        telegram_id,
                        password,
                        stato,
                        d_inizio_sql,
                        d_revoca_sql,
                        d_fine_sql,
                        note,
                        permessi_json,
                        amico_id,
                    ),
                )
                row = cur.fetchone()

            if row is None:
                cur.execute(
                    """
                    INSERT INTO amici (
                        nome, telegram_id, password, stato,
                        data_inizio, data_revoca, data_fine, note, permessi_json
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb)
                    RETURNING id, nome, telegram_id, password, stato,
                              data_inizio, data_revoca, data_fine, note, permessi_json;
                    """,
                    (
                        nome,
                        telegram_id,
                        password,
                        stato,
                        d_inizio_sql,
                        d_revoca_sql,
                        d_fine_sql,
                        note,
                        permessi_json,
                    ),
                )
                row = cur.fetchone()

            nuovo_id = _estrai_id(row)

        conn.commit()
        record_salvato = _formatta_record(row) if row else {
            "id": nuovo_id,
            "nome": nome,
            "nominativo": nome,
            "telegram_id": telegram_id,
            "password": password,
            "stato": stato,
            "data_inizio": _data_str(d_inizio_sql),
            "data_revoca": _data_str(d_revoca_sql),
            "data_fine": _data_str(d_fine_sql),
            "note": note,
            "permessi": permessi,
        }
        return {
            "ok": True,
            "id": nuovo_id,
            "permessi": permessi,
            "record": record_salvato,
        }
    except HTTPException:
        raise
    except Exception as exc:
        if conn is not None:
            try:
                conn.rollback()
            except Exception:
                pass
        raise HTTPException(status_code=500, detail=f"Errore salvataggio amico: {exc}") from exc
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


@router.post("/api/amici")
async def salva_amico(request: Request):
    _verifica_utente_se_disponibile(request)
    try:
        payload = await request.json()
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"JSON non valido: {exc}") from exc
    return _persisti_amico(payload)


@router.api_route("/api/amici/{amico_id}", methods=["PUT", "PATCH", "POST"])
async def aggiorna_amico(amico_id: int, request: Request):
    _verifica_utente_se_disponibile(request)
    try:
        payload = await request.json()
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"JSON non valido: {exc}") from exc
    return _persisti_amico(payload, forzato_id=int(amico_id))


@router.post("/api/amici/delete")
async def elimina_amico_post(request: Request):
    try:
        payload = await request.json()
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"JSON non valido: {exc}") from exc
    raw = payload or {}
    dati = raw.get("dati") if isinstance(raw.get("dati"), dict) else raw
    raw_id = dati.get("id")
    if raw_id is None or str(raw_id).strip() == "":
        raise HTTPException(status_code=400, detail="ID amico mancante.")
    return elimina_amico(int(str(raw_id).strip()), request)


@router.delete("/api/amici/{amico_id}")
def elimina_amico(amico_id: int, request: Request):
    _verifica_utente_se_disponibile(request)
    conn = None
    try:
        conn = _get_db_conn()
        with conn.cursor() as cur:
            _ensure_schema(cur)
            cur.execute("DELETE FROM amici WHERE id = %s RETURNING id;", (int(amico_id),))
            eliminato = cur.fetchone()
            if not eliminato:
                raise HTTPException(status_code=404, detail="Amico non trovato.")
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
        raise HTTPException(status_code=500, detail=f"Errore eliminazione amico: {exc}") from exc
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass