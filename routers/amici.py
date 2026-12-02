from datetime import datetime
import os
from pathlib import Path
from typing import Optional
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse
from db import db_conn, get_current_user

BASE_DIR = Path(__file__).resolve().parent
router = APIRouter()


@router.get("/amici.html")
def pagina_amici():
    percorso = BASE_DIR / "amici.html"
    if not percorso.exists():
        raise HTTPException(status_code=404, detail="amici.html non trovato.")
    return FileResponse(percorso)


@router.get("/api/amici")
def lista_amici(request: Request):
    """Restituisce la lista completa degli amici con permessi."""
    get_current_user(request)
    conn = None
    try:
        conn = db_conn()
        with conn.cursor() as cur:
            # Verifica se la tabella esiste
            cur.execute(
                """
                SELECT EXISTS (
                    SELECT 1 FROM information_schema.tables
                    WHERE table_schema = 'public' AND table_name = 'amici'
                ) AS esiste;
                """
            )
            row = cur.fetchone()
            tab_exists = False
            if row:
                if isinstance(row, dict):
                    tab_exists = bool(row.get("esiste"))
                else:
                    tab_exists = bool(row[0])

            if not tab_exists:
                return []

            # Leggi tutti gli amici
            cur.execute(
                """
                SELECT id, nome, telegram_id, password, stato, 
                       data_inizio, data_revoca, data_fine, note, permessi_json
                FROM amici ORDER BY id DESC
                """
            )
            rows = cur.fetchall() or []
            
            risultato = []
            for r in rows:
                if isinstance(r, dict):
                    record = dict(r)
                else:
                    record = {
                        "id": r[0],
                        "nome": r[1] or "",
                        "telegram_id": r[2] or "",
                        "password": r[3] or "",
                        "stato": r[4] or "Attivo",
                        "data_inizio": str(r[5])[:10] if r[5] else "",
                        "data_revoca": str(r[6])[:10] if r[6] else "",
                        "data_fine": str(r[7])[:10] if r[7] else "",
                        "note": r[8] or "",
                        "permessi_json": r[9] or "{}",
                    }
                
                # Normalizza permessi
                import json
                try:
                    permessi = json.loads(record.get("permessi_json") or "{}")
                except Exception:
                    permessi = {}
                
                record["permessi"] = permessi
                risultato.append(record)
            
            return risultato
            
    except HTTPException:
        raise
    except Exception as exc:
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
    """Salva o aggiorna un amico."""
    get_current_user(request)
    
    dati = payload.get("dati") if isinstance(payload.get("dati"), dict) else payload
    
    nome = str(dati.get("nome") or "").strip()
    telegram_id = str(dati.get("telegram_id") or "").strip()
    password = str(dati.get("password") or "").strip()
    stato = str(dati.get("stato") or "Attivo").strip()
    data_inizio = str(dati.get("data_inizio") or "").strip()
    data_revoca = str(dati.get("data_revoca") or "").strip()
    data_fine = str(dati.get("data_fine") or "").strip()
    note = str(dati.get("note") or "").strip()
    permessi = dati.get("permessi") or {}
    
    import json
    permessi_json = json.dumps(permessi)
    
    amico_id = dati.get("id")
    
    conn = None
    try:
        conn = db_conn()
        with conn.cursor() as cur:
            # Assicurati che la tabella esista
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
            
            if amico_id and int(amico_id) > 0:
                # Aggiorna esistente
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
                        permessi_json = %s
                    WHERE id = %s
                    RETURNING id;
                    """,
                    (nome, telegram_id, password, stato, 
                     data_inizio or None, data_revoca or None, data_fine or None,
                     note, permessi_json, int(amico_id)),
                )
            else:
                # Inserisci nuovo
                cur.execute(
                    """
                    INSERT INTO amici (
                        nome, telegram_id, password, stato,
                        data_inizio, data_revoca, data_fine, note, permessi_json
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                    RETURNING id;
                    """,
                    (nome, telegram_id, password, stato,
                     data_inizio or None, data_revoca or None, data_fine or None,
                     note, permessi_json),
                )
            
            row = cur.fetchone()
            nuovo_id = row[0] if row else None
        
        conn.commit()
        return {"ok": True, "id": nuovo_id}
        
    except HTTPException:
        raise
    except Exception as exc:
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


@router.delete("/api/amici/{amico_id}")
def elimina_amico(amico_id: int, request: Request):
    """Elimina un amico."""
    get_current_user(request)
    conn = None
    try:
        conn = db_conn()
        with conn.cursor() as cur:
            cur.execute("DELETE FROM amici WHERE id = %s RETURNING id;", (int(amico_id),))
            eliminato = cur.fetchone()
            if not eliminato:
                raise HTTPException(status_code=404, detail="Amico non trovato.")
        conn.commit()
        return {"ok": True, "id": eliminato[0]}
    except HTTPException:
        raise
    except Exception as exc:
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