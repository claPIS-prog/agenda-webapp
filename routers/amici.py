import json
from pathlib import Path
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse
from db import db_conn, get_current_user

BASE_DIR = Path(__file__).resolve().parent
router = APIRouter()


def _parse_permessi(raw_val) -> dict:
    if isinstance(raw_val, dict):
        return {str(k): bool(v) for k, v in raw_val.items()}
    if isinstance(raw_val, str) and raw_val.strip():
        try:
            parsed = json.loads(raw_val)
            return {str(k): bool(v) for k, v in parsed.items()} if isinstance(parsed, dict) else {}
        except Exception:
            return {}
    return {}


def _estrai_id(row) -> int | None:
    if not row:
        return None
    if isinstance(row, dict):
        val = row.get("id")
        return int(val) if val is not None else None
    return int(row[0]) if row[0] is not None else None


def _data_str(val) -> str:
    if not val:
        return ""
    return str(val)[:10]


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
    cur.execute("ALTER TABLE amici ADD COLUMN IF NOT EXISTS telegram_id TEXT DEFAULT '';")
    cur.execute("ALTER TABLE amici ADD COLUMN IF NOT EXISTS password TEXT DEFAULT '';")
    cur.execute("ALTER TABLE amici ADD COLUMN IF NOT EXISTS stato TEXT DEFAULT 'Attivo';")
    cur.execute("ALTER TABLE amici ADD COLUMN IF NOT EXISTS data_inizio DATE;")
    cur.execute("ALTER TABLE amici ADD COLUMN IF NOT EXISTS data_revoca DATE;")
    cur.execute("ALTER TABLE amici ADD COLUMN IF NOT EXISTS data_fine DATE;")
    cur.execute("ALTER TABLE amici ADD COLUMN IF NOT EXISTS note TEXT DEFAULT '';")
    cur.execute("ALTER TABLE amici ADD COLUMN IF NOT EXISTS permessi_json JSONB DEFAULT '{}'::jsonb;")


@router.get("/amici.html")
def pagina_amici():
    percorso = BASE_DIR / "amici.html"
    if not percorso.exists():
        raise HTTPException(status_code=404, detail="amici.html non trovato.")
    return FileResponse(percorso)


@router.get("/lista_amici.html")
def pagina_lista_amici():
    percorso = BASE_DIR / "lista_amici.html"
    if not percorso.exists():
        raise HTTPException(status_code=404, detail="lista_amici.html non trovato.")
    return FileResponse(percorso)


@router.get("/api/amici")
def lista_amici(request: Request):
    """Restituisce la lista completa degli amici."""
    get_current_user(request)
    conn = None
    try:
        conn = db_conn()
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
            risultato = []
            for r in rows:
                if isinstance(r, dict):
                    record = dict(r)
                    permessi = _parse_permessi(record.get("permessi_json"))
                    d_inizio = _data_str(record.get("data_inizio"))
                    d_revoca = _data_str(record.get("data_revoca"))
                    d_fine = _data_str(record.get("data_fine"))
                    record["nome"] = record.get("nome") or ""
                    record["telegram_id"] = record.get("telegram_id") or ""
                    record["password"] = record.get("password") or ""
                    record["stato"] = record.get("stato") or "Attivo"
                    record["data_inizio"] = d_inizio
                    record["data_revoca"] = d_revoca
                    record["data_fine"] = d_fine
                    record["data_inizio_validita"] = d_inizio
                    record["data_fine_validita"] = d_fine
                    record["note"] = record.get("note") or ""
                else:
                    permessi = _parse_permessi(r[9])
                    d_inizio = _data_str(r[5])
                    d_revoca = _data_str(r[6])
                    d_fine = _data_str(r[7])
                    record = {
                        "id": r[0],
                        "nome": r[1] or "",
                        "telegram_id": r[2] or "",
                        "password": r[3] or "",
                        "stato": r[4] or "Attivo",
                        "data_inizio": d_inizio,
                        "data_revoca": d_revoca,
                        "data_fine": d_fine,
                        "data_inizio_validita": d_inizio,
                        "data_fine_validita": d_fine,
                        "note": r[8] or "",
                    }
                record["permessi"] = permessi
                record["permessi_json"] = permessi
                record["permessi_attivi"] = sum(1 for v in permessi.values() if bool(v))
                risultato.append(record)
            return risultato
    except HTTPException:
        raise
    except Exception as exc:
        if conn is not None:
            try:
                conn.rollback()
            except Exception:
                pass
        raise HTTPException(
            status_code=500,
            detail=f"Errore lettura amici: {exc}",
        ) from exc
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


@router.post("/api/amici")
async def salva_amico(payload: dict, request: Request):
    """Aggiorna rigorosamente il record con ID indicato o inserisce un nuovo record se l'ID non esiste."""
    get_current_user(request)
    dati = payload.get("dati") if isinstance(payload.get("dati"), dict) else payload
    
    # Estrai tutti i campi dal payload
    nome = str(dati.get("nome") or dati.get("nominativo") or "").strip()
    if not nome or nome == "72":
        raise HTTPException(status_code=400, detail="Nome amico non valido.")
    
    telegram_id = str(dati.get("telegram_id") or dati.get("user_id") or "").strip()
    password = str(dati.get("password") or "").strip()
    stato = str(dati.get("stato") or "Attivo").strip()
    data_inizio = str(dati.get("data_inizio") or dati.get("data_inizio_validita") or "").strip()
    data_revoca = str(dati.get("data_revoca") or "").strip()
    data_fine = str(dati.get("data_fine") or dati.get("data_fine_validita") or "").strip()
    note = str(dati.get("note") or dati.get("informazioni") or "").strip()
    permessi = _parse_permessi(dati.get("permessi"))
    permessi_json = json.dumps(permessi)
    
    raw_id = dati.get("id")
    amico_id = None
    if raw_id is not None and str(raw_id).strip() != "":
        try:
            parsed_id = int(str(raw_id).strip())
            if parsed_id > 0:
                amico_id = parsed_id
        except ValueError:
            amico_id = None
    
    conn = None
    try:
        conn = db_conn()
        with conn.cursor() as cur:
            _ensure_schema(cur)
            if amico_id is not None:
                # Aggiorna ESCLUSIVAMENTE il record con questo ID (mai fare fallback sul nome!)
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
                    RETURNING id;
                    """,
                    (
                        nome,
                        telegram_id,
                        password,
                        stato,
                        data_inizio or None,
                        data_revoca or None,
                        data_fine or None,
                        note,
                        permessi_json,
                        amico_id,
                    ),
                )
                row = cur.fetchone()
                aggiornato_id = _estrai_id(row)
                if aggiornato_id is None:
                    raise HTTPException(
                        status_code=404,
                        detail=f"Record con ID {amico_id} non trovato su database.",
                    )
                nuovo_id = aggiornato_id
            else:
                cur.execute(
                    """
                    INSERT INTO amici (
                        nome, telegram_id, password, stato,
                        data_inizio, data_revoca, data_fine, note, permessi_json
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb)
                    RETURNING id;
                    """,
                    (
                        nome,
                        telegram_id,
                        password,
                        stato,
                        data_inizio or None,
                        data_revoca or None,
                        data_fine or None,
                        note,
                        permessi_json,
                    ),
                )
                row = cur.fetchone()
                nuovo_id = _estrai_id(row)
        conn.commit()
        return {"ok": True, "id": nuovo_id, "permessi": permessi}
    except HTTPException:
        raise
    except Exception as exc:
        if conn is not None:
            try:
                conn.rollback()
            except Exception:
                pass
        raise HTTPException(
            status_code=500,
            detail=f"Errore salvataggio amico: {exc}",
        ) from exc
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


@router.api_route("/api/amici/{amico_id}", methods=["PUT", "PATCH", "POST"])
async def aggiorna_amico(amico_id: int, payload: dict, request: Request):
    """Aggiorna un amico esistente tramite ID (supporta PUT, PATCH e POST)."""
    dati = payload.get("dati") if isinstance(payload.get("dati"), dict) else dict(payload)
    dati["id"] = amico_id
    return await salva_amico({"dati": dati}, request)


@router.post("/api/amici/delete")
async def elimina_amico_post(payload: dict, request: Request):
    """Fallback POST per eliminare un amico se DELETE non è consentito."""
    dati = payload.get("dati") if isinstance(payload.get("dati"), dict) else payload
    raw_id = dati.get("id")
    if raw_id is None or str(raw_id).strip() == "":
        raise HTTPException(status_code=400, detail="ID amico mancante.")
    return elimina_amico(int(str(raw_id).strip()), request)


@router.delete("/api/amici/{amico_id}")
def elimina_amico(amico_id: int, request: Request):
    """Elimina un amico."""
    get_current_user(request)
    conn = None
    try:
        conn = db_conn()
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
        raise HTTPException(
            status_code=500,
            detail=f"Errore eliminazione amico: {exc}",
        ) from exc
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass