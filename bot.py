from datetime import datetime
from urllib.parse import urlencode
from urllib.request import urlopen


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
        return f"Ciao {nom}, bentornato! Il tuo ultimo ingresso/visita è del {data_fmt} delle h.{ora_fmt}"
    return f"Ciao {nom}, bentornato!"