from datetime import datetime
import os
from pathlib import Path
from typing import Optional
from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse
import psycopg2

BASE_DIR = Path(__file__).resolve().parent
router = APIRouter()


def _get_pg_conn():
    try:
        from db import db_conn
        return db_conn()
    except Exception:
        pass
    db_url = os.getenv("DATABASE_URL", "").strip()
    if not db_url:
        raise HTTPException(status_code=500, detail="DATABASE_URL non configurata.")
    if db_url.startswith("postgres://"):
        db_url = db_url.replace("postgres://", "postgresql://", 1)
    return psycopg2.connect(db_url)


def _val(row, key: str, idx: int = 0):
    if row is None:
        return None
    if isinstance(row, dict):
        return row.get(key)
    return row[idx] if len(row) > idx else None


def _to_float(val, default: float = 0.0) -> float:
    if val is None or str(val).strip() == "":
        return float(default)
    pulito = str(val).replace("€", "").replace(",", ".").strip()
    try:
        num = float(pulito)
        return num if num == num else float(default)
    except Exception:
        return float(default)


def _parse_data_iso(val) -> Optional[datetime]:
    if not val:
        return None
    s = str(val).strip()[:10]
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    return None


def _dentro_periodo(data_val, data_da: str = "", data_a: str = "") -> bool:
    dt_da = _parse_data_iso(data_da)
    dt_a = _parse_data_iso(data_a)
    if not dt_da and not dt_a:
        return True
    dt_row = _parse_data_iso(data_val)
    if not dt_row:
        return True
    if dt_da and dt_row < dt_da:
        return False
    if dt_a and dt_row > dt_a:
        return False
    return True


def _tabella_esiste(cur, nome_tabella: str) -> bool:
    cur.execute(
        """
        SELECT EXISTS (
            SELECT 1
            FROM information_schema.tables
            WHERE table_schema = 'public' AND table_name = %s
        ) AS esiste;
        """,
        (nome_tabella,),
    )
    row = cur.fetchone()
    return bool(_val(row, "esiste", 0))


def _colonne_tabella(cur, nome_tabella: str) -> list[str]:
    cur.execute(
        """
        SELECT column_name
        FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = %s
        ORDER BY ordinal_position;
        """,
        (nome_tabella,),
    )
    rows = cur.fetchall() or []
    return [str(_val(r, "column_name", 0)) for r in rows]


def _riga_to_dict(row, col_names: list[str]) -> dict:
    if isinstance(row, dict):
        return dict(row)
    return {col_names[i]: row[i] for i in range(min(len(col_names), len(row)))}


def _is_acquisto_valido(rd: dict) -> bool:
    testo_descr = " ".join(
        str(rd.get(k) or "").lower()
        for k in ("tipo", "causale", "operazione", "categoria", "modalita_pagamento", "note", "descrizione")
    )
    if "saldo iniziale" in testo_descr or "omaggio" in testo_descr:
        return False
    return True


def _calcola_pagamenti_per_acquisti(
    cur,
    reseller_da: str = "",
    reseller_a: str = "",
    data_da: str = "",
    data_a: str = "",
) -> float:
    """
    Calcola la sommatoria del campo 'valore_totale' dalla tabella 'crediti'
    filtrata per periodo (data_acquisto) e reseller (fornitore).
    """
    tabella_target = "crediti"
    if not _tabella_esiste(cur, tabella_target):
        return 0.0
    col_names = _colonne_tabella(cur, tabella_target)
    cols_set = set(col_names)
    if "valore_totale" not in cols_set:
        return 0.0
    where_clauses = []
    params = []
    col_fornitore = "fornitore" if "fornitore" in cols_set else None
    col_data = "data_acquisto" if "data_acquisto" in cols_set else None
    if col_fornitore and reseller_da.strip():
        where_clauses.append(f"LOWER(COALESCE({col_fornitore}::text, '')) >= LOWER(%s)")
        params.append(reseller_da.strip())
    if col_fornitore and reseller_a.strip():
        where_clauses.append(f"LOWER(COALESCE({col_fornitore}::text, '')) <= LOWER(%s)")
        params.append(reseller_a.strip())
    if col_data and data_da.strip():
        where_clauses.append(f"COALESCE({col_data}::text, '') >= %s")
        params.append(data_da.strip())
    if col_data and data_a.strip():
        where_clauses.append(f"COALESCE({col_data}::text, '') <= %s")
        params.append(data_a.strip())
    where_sql = (" WHERE " + " AND ".join(where_clauses)) if where_clauses else ""
    cur.execute(f"SELECT * FROM {tabella_target}{where_sql};", params)
    rows = cur.fetchall() or []
    totale_pagamenti = 0.0
    for r in rows:
        rd = _riga_to_dict(r, col_names)
        if not _is_acquisto_valido(rd):
            continue
        val_tot = _to_float(rd.get("valore_totale"), 0.0)
        totale_pagamenti += val_tot
    return round(totale_pagamenti, 2)


@router.get("/resoconto.html")
def pagina_resoconto():
    percorso = BASE_DIR / "resoconto.html"
    if not percorso.exists():
        raise HTTPException(status_code=404, detail="resoconto.html non trovato.")
    return FileResponse(percorso)


@router.get("/api/resoconto")
def ottieni_resoconto(
    nominativo_da: Optional[str] = Query(default=""),
    nominativo_a: Optional[str] = Query(default=""),
    reseller_da: Optional[str] = Query(default=""),
    reseller_a: Optional[str] = Query(default=""),
    data_da: Optional[str] = Query(default=""),
    data_a: Optional[str] = Query(default=""),
):
    conn = None
    try:
        conn = _get_pg_conn()
        with conn:
            with conn.cursor() as cur:
                pagamenti_per_acquisti = _calcola_pagamenti_per_acquisti(
                    cur,
                    reseller_da=reseller_da or "",
                    reseller_a=reseller_a or "",
                    data_da=data_da or "",
                    data_a=data_a or "",
                )
                return {
                    "ok": True,
                    "filtri": {
                        "nominativo_da": nominativo_da or "",
                        "nominativo_a": nominativo_a or "",
                        "reseller_da": reseller_da or "",
                        "reseller_a": reseller_a or "",
                        "data_da": data_da or "",
                        "data_a": data_a or "",
                    },
                    "pagamenti_per_acquisti": pagamenti_per_acquisti,
                }
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Errore calcolo resoconto: {exc}",
        ) from exc
    finally:
        if conn is not None:
            conn.close()
