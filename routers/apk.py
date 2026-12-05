from datetime import datetime
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel
from typing import Any, Dict, Optional
from db import db_conn, get_current_user

router = APIRouter()


class ApkPayload(BaseModel):
    nome: Optional[str] = None
    apk: Optional[str] = None
    servizio: Optional[str] = None
    link: Optional[str] = None
    token: Optional[str] = None
    scadenza: Optional[str] = None
    note: Optional[str] = None
    dati: Optional[Dict[str, Any]] = None


def _ensure_table(cur):
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS apk (
            id SERIAL PRIMARY KEY,
            nome TEXT NOT NULL,
            servizio TEXT DEFAULT '',
            link TEXT DEFAULT '',
            token TEXT DEFAULT '',
            scadenza TEXT DEFAULT '',
            note TEXT DEFAULT '',
            creato_il TEXT NOT NULL
        )
        """
    )


def _extract_fields(payload: ApkPayload) -> Dict[str, str]:
    d = payload.dati or {}
    nome = (
        payload.nome
        or payload.apk
        or d.get("nome")
        or d.get("apk")
        or d.get("nome_file")
        or ""
    )
    return {
        "nome": str(nome).strip(),
        "servizio": str(payload.servizio if payload.servizio is not None else d.get("servizio", d.get("nominativo", ""))).strip(),
        "link": str(payload.link if payload.link is not None else d.get("link", "")).strip(),
        "token": str(payload.token if payload.token is not None else d.get("token", d.get("file_token", ""))).strip(),
        "scadenza": str(payload.scadenza if payload.scadenza is not None else d.get("scadenza", "")).strip(),
        "note": str(payload.note if payload.note is not None else d.get("note", d.get("informazioni", ""))).strip(),
    }


@router.get("/api/apk")
def api_apk_lista(request: Request):
    get_current_user(request)
    conn = db_conn()
    try:
        with conn.cursor() as cur:
            _ensure_table(cur)
            cur.execute(
                "SELECT id, nome, servizio, link, token, scadenza, note, creato_il FROM apk ORDER BY id DESC"
            )
            return cur.fetchall()
    finally:
        conn.close()


@router.post("/api/apk")
def api_apk_crea(payload: ApkPayload, request: Request):
    get_current_user(request)
    fields = _extract_fields(payload)
    if not fields["nome"]:
        raise HTTPException(status_code=400, detail="Campo 'nome' obbligatorio")

    conn = db_conn()
    try:
        with conn.cursor() as cur:
            _ensure_table(cur)
            cur.execute(
                """
                INSERT INTO apk (nome, servizio, link, token, scadenza, note, creato_il)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                RETURNING id
                """,
                (
                    fields["nome"],
                    fields["servizio"],
                    fields["link"],
                    fields["token"],
                    fields["scadenza"],
                    fields["note"],
                    datetime.now().isoformat(),
                ),
            )
            row = cur.fetchone()
            conn.commit()
            new_id = row["id"] if isinstance(row, dict) else row[0]
            return {"ok": True, "id": new_id}
    finally:
        conn.close()


@router.put("/api/apk/{item_id}")
def api_apk_modifica(item_id: int, payload: ApkPayload, request: Request):
    get_current_user(request)
    fields = _extract_fields(payload)
    conn = db_conn()
    try:
        with conn.cursor() as cur:
            _ensure_table(cur)
            cur.execute(
                """
                UPDATE apk
                SET nome = COALESCE(NULLIF(%s, ''), nome),
                    servizio = %s,
                    link = %s,
                    token = %s,
                    scadenza = %s,
                    note = %s
                WHERE id = %s
                """,
                (
                    fields["nome"],
                    fields["servizio"],
                    fields["link"],
                    fields["token"],
                    fields["scadenza"],
                    fields["note"],
                    item_id,
                ),
            )
            if cur.rowcount == 0:
                raise HTTPException(status_code=404, detail="Record non trovato")
            conn.commit()
    finally:
        conn.close()
    return {"ok": True}


@router.delete("/api/apk/{item_id}")
def api_apk_cancella(item_id: int, request: Request):
    get_current_user(request)
    conn = db_conn()
    try:
        with conn.cursor() as cur:
            _ensure_table(cur)
            cur.execute("DELETE FROM apk WHERE id = %s", (item_id,))
            if cur.rowcount == 0:
                raise HTTPException(status_code=404, detail="Record non trovato")
            conn.commit()
    finally:
        conn.close()
    return {"ok": True}