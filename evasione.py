from datetime import datetime
import os
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
import psycopg2
from pydantic import BaseModel, Field

BASE_DIR = Path(__file__).resolve().parent
router = APIRouter()


class EvasionePayload(BaseModel):
    nominativo: Optional[str] = ""
    rinnovo_id: Optional[str] = ""
    EvasRisPagAcconto: float = Field(default=0.0, ge=0)
    EvasRisPagAccontoData: Optional[str] = ""
    EvasRisPagAccontoMP: float = Field(default=0.0, ge=0)
    EvasRisPagAccontoNote: Optional[str] = ""
    EvasRisPagSaldo: float = Field(default=0.0, ge=0)
    EvasRisPagSaldoData: Optional[str] = ""
    EvasRisPagSaldoMP: float = Field(default=0.0, ge=0)
    EvasRisPagSaldoNote: Optional[str] = ""


def _valida_data_gg_mm_aaaa(valore: Optional[str], nome_campo: str) -> str:
    testo = (valore or "").strip()
    if not testo:
        return ""
    try:
        dt = datetime.strptime(testo, "%d/%m/%Y")
        return dt.strftime("%d/%m/%Y")
    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail=f"Formato data non valido per {nome_campo}: usare GG/MM/AAAA.",
        ) from exc


def _get_pg_conn():
    db_url = os.getenv("DATABASE_URL", "").strip()
    if not db_url:
        raise HTTPException(status_code=500, detail="DATABASE_URL non configurata.")
    if db_url.startswith("postgres://"):
        db_url = db_url.replace("postgres://", "postgresql://", 1)
    return psycopg2.connect(db_url)


def _assicura_tabella_evasioni(cur) -> None:
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS evasioni (
            id SERIAL PRIMARY KEY,
            nominativo TEXT DEFAULT '',
            rinnovo_id TEXT DEFAULT '',
            evas_ris_pag_acconto NUMERIC(12, 2) DEFAULT 0,
            evas_ris_pag_acconto_data VARCHAR(10) DEFAULT '',
            evas_ris_pag_acconto_mp NUMERIC(12, 2) DEFAULT 0,
            evas_ris_pag_acconto_note TEXT DEFAULT '',
            evas_ris_pag_saldo NUMERIC(12, 2) DEFAULT 0,
            evas_ris_pag_saldo_data VARCHAR(10) DEFAULT '',
            evas_ris_pag_saldo_mp NUMERIC(12, 2) DEFAULT 0,
            evas_ris_pag_saldo_note TEXT DEFAULT '',
            totale_evaso NUMERIC(12, 2) DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        """
    )
    cur.execute(
        """
        ALTER TABLE evasioni
            ALTER COLUMN evas_ris_pag_acconto_mp TYPE NUMERIC(12, 2)
            USING COALESCE(NULLIF(TRIM(evas_ris_pag_acconto_mp::text), ''), '0')::NUMERIC(12, 2),
            ALTER COLUMN evas_ris_pag_acconto_mp SET DEFAULT 0;
        """
    )
    cur.execute(
        """
        ALTER TABLE evasioni
            ALTER COLUMN evas_ris_pag_saldo_mp TYPE NUMERIC(12, 2)
            USING COALESCE(NULLIF(TRIM(evas_ris_pag_saldo_mp::text), ''), '0')::NUMERIC(12, 2),
            ALTER COLUMN evas_ris_pag_saldo_mp SET DEFAULT 0;
        """
    )


def _riga_to_dict(row) -> dict:
    acconto = round(float(row[3] or 0.0), 2)
    acconto_mp = round(float(row[5] or 0.0), 2)
    saldo = round(float(row[7] or 0.0), 2)
    saldo_mp = round(float(row[9] or 0.0), 2)
    totale = round(float(row[11] if row[11] is not None else (acconto + saldo)), 2)

    return {
        "id": row[0],
        "nominativo": row[1] or "",
        "rinnovo_id": row[2] or "",
        "EvasRisPagAcconto": acconto,
        "EvasRisPagAccontoData": row[4] or "",
        "EvasRisPagAccontoMP": acconto_mp,
        "EvasRisPagAccontoNote": row[6] or "",
        "EvasRisPagSaldo": saldo,
        "EvasRisPagSaldoData": row[8] or "",
        "EvasRisPagSaldoMP": saldo_mp,
        "EvasRisPagSaldoNote": row[10] or "",
        "totale_evaso": totale,
        "created_at": row[12].isoformat() if row[12] else "",
    }


@router.get("/evasione.html")
def pagina_evasione():
    percorso = BASE_DIR / "evasione.html"
    if not percorso.exists():
        percorso = BASE_DIR.parent / "evasione.html"
    if not percorso.exists():
        raise HTTPException(status_code=404, detail="evasione.html non trovato.")
    return FileResponse(percorso)


@router.get("/lista_evasioni.html")
def pagina_lista_evasioni():
    percorso = BASE_DIR / "lista_evasioni.html"
    if not percorso.exists():
        percorso = BASE_DIR.parent / "lista_evasioni.html"
    if not percorso.exists():
        raise HTTPException(status_code=404, detail="lista_evasioni.html non trovato.")
    return FileResponse(percorso)


@router.get("/api/evasione")
@router.get("/api/evasioni")
@router.get("/api/evasioni/lista")
def lista_evasioni():
    conn = None
    try:
        conn = _get_pg_conn()
        with conn:
            with conn.cursor() as cur:
                _assicura_tabella_evasioni(cur)
                cur.execute(
                    """
                    SELECT
                        id,
                        nominativo,
                        rinnovo_id,
                        evas_ris_pag_acconto,
                        evas_ris_pag_acconto_data,
                        evas_ris_pag_acconto_mp,
                        evas_ris_pag_acconto_note,
                        evas_ris_pag_saldo,
                        evas_ris_pag_saldo_data,
                        evas_ris_pag_saldo_mp,
                        evas_ris_pag_saldo_note,
                        totale_evaso,
                        created_at
                    FROM evasioni
                    ORDER BY id DESC;
                    """
                )
                righe = cur.fetchall()
        return [_riga_to_dict(r) for r in righe]
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Errore lettura evasioni: {exc}",
        ) from exc
    finally:
        if conn is not None:
            conn.close()


@router.get("/api/evasione/{evasione_id}")
@router.get("/api/evasioni/{evasione_id}")
def dettaglio_evasione(evasione_id: int):
    conn = None
    try:
        conn = _get_pg_conn()
        with conn:
            with conn.cursor() as cur:
                _assicura_tabella_evasioni(cur)
                cur.execute(
                    """
                    SELECT
                        id,
                        nominativo,
                        rinnovo_id,
                        evas_ris_pag_acconto,
                        evas_ris_pag_acconto_data,
                        evas_ris_pag_acconto_mp,
                        evas_ris_pag_acconto_note,
                        evas_ris_pag_saldo,
                        evas_ris_pag_saldo_data,
                        evas_ris_pag_saldo_mp,
                        evas_ris_pag_saldo_note,
                        totale_evaso,
                        created_at
                    FROM evasioni
                    WHERE id = %s;
                    """,
                    (evasione_id,),
                )
                row = cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Evasione non trovata.")
        return _riga_to_dict(row)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Errore lettura dettaglio evasione: {exc}",
        ) from exc
    finally:
        if conn is not None:
            conn.close()


@router.post("/api/evasione")
@router.post("/api/evasioni")
def salva_evasione(payload: EvasionePayload):
    data_acconto = _valida_data_gg_mm_aaaa(
        payload.EvasRisPagAccontoData,
        "EvasRisPagAccontoData",
    )
    data_saldo = _valida_data_gg_mm_aaaa(
        payload.EvasRisPagSaldoData,
        "EvasRisPagSaldoData",
    )

    acconto = round(float(payload.EvasRisPagAcconto or 0.0), 2)
    acconto_mp = round(float(payload.EvasRisPagAccontoMP or 0.0), 2)
    saldo = round(float(payload.EvasRisPagSaldo or 0.0), 2)
    saldo_mp = round(float(payload.EvasRisPagSaldoMP or 0.0), 2)
    totale_evaso = round(acconto + saldo, 2)

    nominativo = (payload.nominativo or "").strip()
    rinnovo_id = (payload.rinnovo_id or "").strip()
    acconto_note = (payload.EvasRisPagAccontoNote or "").strip()
    saldo_note = (payload.EvasRisPagSaldoNote or "").strip()

    conn = None
    try:
        conn = _get_pg_conn()
        with conn:
            with conn.cursor() as cur:
                _assicura_tabella_evasioni(cur)
                cur.execute(
                    """
                    INSERT INTO evasioni (
                        nominativo,
                        rinnovo_id,
                        evas_ris_pag_acconto,
                        evas_ris_pag_acconto_data,
                        evas_ris_pag_acconto_mp,
                        evas_ris_pag_acconto_note,
                        evas_ris_pag_saldo,
                        evas_ris_pag_saldo_data,
                        evas_ris_pag_saldo_mp,
                        evas_ris_pag_saldo_note,
                        totale_evaso
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    RETURNING id;
                    """,
                    (
                        nominativo,
                        rinnovo_id,
                        acconto,
                        data_acconto,
                        acconto_mp,
                        acconto_note,
                        saldo,
                        data_saldo,
                        saldo_mp,
                        saldo_note,
                        totale_evaso,
                    ),
                )
                nuovo_id = cur.fetchone()[0]

        return {
            "ok": True,
            "id": nuovo_id,
            "totale_evaso": totale_evaso,
            "dati": {
                "nominativo": nominativo,
                "rinnovo_id": rinnovo_id,
                "EvasRisPagAcconto": acconto,
                "EvasRisPagAccontoData": data_acconto,
                "EvasRisPagAccontoMP": acconto_mp,
                "EvasRisPagAccontoNote": acconto_note,
                "EvasRisPagSaldo": saldo,
                "EvasRisPagSaldoData": data_saldo,
                "EvasRisPagSaldoMP": saldo_mp,
                "EvasRisPagSaldoNote": saldo_note,
            },
        }
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Errore database evasione: {exc}",
        ) from exc
    finally:
        if conn is not None:
            conn.close()


@router.put("/api/evasione/{evasione_id}")
@router.put("/api/evasioni/{evasione_id}")
def aggiorna_evasione(evasione_id: int, payload: EvasionePayload):
    data_acconto = _valida_data_gg_mm_aaaa(
        payload.EvasRisPagAccontoData,
        "EvasRisPagAccontoData",
    )
    data_saldo = _valida_data_gg_mm_aaaa(
        payload.EvasRisPagSaldoData,
        "EvasRisPagSaldoData",
    )

    acconto = round(float(payload.EvasRisPagAcconto or 0.0), 2)
    acconto_mp = round(float(payload.EvasRisPagAccontoMP or 0.0), 2)
    saldo = round(float(payload.EvasRisPagSaldo or 0.0), 2)
    saldo_mp = round(float(payload.EvasRisPagSaldoMP or 0.0), 2)
    totale_evaso = round(acconto + saldo, 2)

    nominativo = (payload.nominativo or "").strip()
    rinnovo_id = (payload.rinnovo_id or "").strip()
    acconto_note = (payload.EvasRisPagAccontoNote or "").strip()
    saldo_note = (payload.EvasRisPagSaldoNote or "").strip()

    conn = None
    try:
        conn = _get_pg_conn()
        with conn:
            with conn.cursor() as cur:
                _assicura_tabella_evasioni(cur)
                cur.execute(
                    """
                    UPDATE evasioni
                    SET
                        nominativo = %s,
                        rinnovo_id = %s,
                        evas_ris_pag_acconto = %s,
                        evas_ris_pag_acconto_data = %s,
                        evas_ris_pag_acconto_mp = %s,
                        evas_ris_pag_acconto_note = %s,
                        evas_ris_pag_saldo = %s,
                        evas_ris_pag_saldo_data = %s,
                        evas_ris_pag_saldo_mp = %s,
                        evas_ris_pag_saldo_note = %s,
                        totale_evaso = %s
                    WHERE id = %s
                    RETURNING id;
                    """,
                    (
                        nominativo,
                        rinnovo_id,
                        acconto,
                        data_acconto,
                        acconto_mp,
                        acconto_note,
                        saldo,
                        data_saldo,
                        saldo_mp,
                        saldo_note,
                        totale_evaso,
                        evasione_id,
                    ),
                )
                aggiornato = cur.fetchone()
        if not aggiornato:
            raise HTTPException(status_code=404, detail="Evasione non trovata.")
        return {"ok": True, "id": aggiornato[0], "totale_evaso": totale_evaso}
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Errore aggiornamento evasione: {exc}",
        ) from exc
    finally:
        if conn is not None:
            conn.close()


@router.delete("/api/evasione/{evasione_id}")
@router.delete("/api/evasioni/{evasione_id}")
def elimina_evasione(evasione_id: int):
    conn = None
    try:
        conn = _get_pg_conn()
        with conn:
            with conn.cursor() as cur:
                _assicura_tabella_evasioni(cur)
                cur.execute(
                    "DELETE FROM evasioni WHERE id = %s RETURNING id;",
                    (evasione_id,),
                )
                eliminato = cur.fetchone()
        if not eliminato:
            raise HTTPException(status_code=404, detail="Evasione non trovata.")
        return {"ok": True, "id": eliminato[0]}
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Errore cancellazione evasione: {exc}",
        ) from exc
    finally:
        if conn is not None:
            conn.close()