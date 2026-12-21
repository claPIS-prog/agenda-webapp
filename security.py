"""Controllo accessi centrale per tutte le API.

Si attiva con install_security(app, base_dir) in main.py. Fa tre cose:

1. Protegge ogni percorso /api/* (tranne il webhook di Telegram):
   - nessun initData valido  -> 401
   - utente non autorizzato  -> 403
   - percorso solo admin e utente non admin -> 403
   Cosa succede lo decide AUTH_MODE: off (nessun controllo), log (scrive nei log cosa
   BLOCCHEREBBE ma lascia passare: e' il default), enforce (blocca davvero).
2. Verifica il segreto del webhook di Telegram se WEBHOOK_SECRET e' impostata.
3. Serve /auth.js (prima dava 404) e lo inserisce in tutte le pagine HTML che non lo
   includono, cosi' ogni chiamata fetch porta l'initData di Telegram.
"""
import hmac
import os
import re
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse, Response

from auth import MOTIVO_NON_AUTORIZZATO, auth_mode, is_admin_only, utente_da_request

WEBHOOK_PATHS = {"/webhook/telegram", "/api/telegram/webhook"}
_TAG_AUTH_JS = '<script src="/auth.js"></script>'
_RE_HEAD = re.compile(r"<head[^>]*>", re.IGNORECASE)

_conteggio_log: dict[tuple[str, str, str], int] = {}


def _log(modalita: str, metodo: str, path: str, motivo: str, utente_id=None) -> None:
    """Una riga per problema; per non riempire i log si stampano le prime 3 occorrenze
    di ogni (percorso, motivo) e poi una ogni 100. Non scrive mai initData o token."""
    chiave = (metodo, path, motivo)
    n = _conteggio_log.get(chiave, 0) + 1
    _conteggio_log[chiave] = n
    if n <= 3 or n % 100 == 0:
        azione = "BLOCCATA" if modalita == "enforce" else "BLOCCHEREBBE"
        chi = f" utente={utente_id}" if utente_id else ""
        print(f"[AUTH] {azione} {metodo} {path} motivo={motivo}{chi} (#{n})", flush=True)


def inietta_auth_js(html: str) -> str:
    if "auth.js" in html:
        return html
    m = _RE_HEAD.search(html)
    if m:
        return html[: m.end()] + _TAG_AUTH_JS + html[m.end():]
    return _TAG_AUTH_JS + html


def install_security(app: FastAPI, base_dir: Path) -> None:
    auth_js = Path(base_dir) / "auth.js"

    @app.get("/auth.js", include_in_schema=False)
    def serve_auth_js():
        if not auth_js.is_file():
            return Response(status_code=404)
        return FileResponse(
            auth_js,
            media_type="application/javascript",
            headers={"Cache-Control": "no-cache"},
        )

    @app.middleware("http")
    async def controllo_accessi(request: Request, call_next):
        path = request.url.path
        metodo = request.method

        # Webhook di Telegram: niente initData, ma se c'e' il segreto lo verifichiamo.
        if path in WEBHOOK_PATHS:
            segreto = (os.getenv("WEBHOOK_SECRET") or "").strip()
            if segreto:
                ricevuto = request.headers.get("x-telegram-bot-api-secret-token", "")
                if not hmac.compare_digest(ricevuto.encode(), segreto.encode()):
                    _log("enforce", metodo, path, "webhook-segreto-errato")
                    return JSONResponse({"detail": "Webhook non autorizzato"}, status_code=403)
            return await call_next(request)

        if path.startswith("/api/") and metodo != "OPTIONS":
            modalita = auth_mode()
            if modalita != "off":
                utente, motivo = await run_in_threadpool(utente_da_request, request)
                stato = None
                if utente is None:
                    stato = 403 if motivo == MOTIVO_NON_AUTORIZZATO else 401
                elif is_admin_only(path) and not utente["is_admin"]:
                    stato, motivo = 403, "solo-admin"
                if stato is not None:
                    _log(modalita, metodo, path, motivo, utente["id"] if utente else None)
                    if modalita == "enforce":
                        testo = "Autenticazione richiesta" if stato == 401 else "Accesso non consentito"
                        return JSONResponse({"detail": testo}, status_code=stato)
            return await call_next(request)

        response = await call_next(request)

        # Pagine HTML: inserisce auth.js se manca.
        tipo = response.headers.get("content-type", "")
        if metodo == "GET" and "text/html" in tipo and response.status_code == 200:
            corpo = b"".join([blocco async for blocco in response.body_iterator])
            html = corpo.decode("utf-8", errors="replace")
            nuovo = inietta_auth_js(html)
            if nuovo == html:
                return Response(content=corpo, status_code=response.status_code,
                                headers=_senza_lunghezza(response), media_type="text/html")
            return Response(content=nuovo.encode("utf-8"), status_code=response.status_code,
                            headers=_senza_lunghezza(response), media_type="text/html")
        return response


def _senza_lunghezza(response) -> dict[str, str]:
    escluse = {"content-length", "content-type", "etag", "last-modified"}
    return {k: v for k, v in response.headers.items() if k.lower() not in escluse}
