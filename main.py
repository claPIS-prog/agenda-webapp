<!DOCTYPE html>
<html lang="it">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no">
<title>Lista Amici</title>
<script src="https://telegram.org/js/telegram-web-app.js"></script>
<style>
:root {
    --tg-theme-bg-color: #ffffff;
    --tg-theme-text-color: #000000;
    --tg-theme-hint-color: #999999;
    --tg-theme-link-color: #2481cc;
    --tg-theme-button-color: #2481cc;
    --tg-theme-button-text-color: #ffffff;
    --tg-theme-secondary-bg-color: #f4f4f5;
}
* { box-sizing: border-box; margin: 0; padding: 0; }
body {
    font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif;
    background-color: var(--tg-theme-secondary-bg-color);
    color: var(--tg-theme-text-color);
    -webkit-tap-highlight-color: transparent;
}
.header {
    background-color: var(--tg-theme-bg-color);
    padding: 14px 15px;
    border-bottom: 1px solid #e0e0e0;
    position: sticky; top: 0; z-index: 100;
    display: flex; justify-content: space-between; align-items: center;
    gap: 8px; flex-wrap: wrap;
}
.header h2 { font-size: 19px; font-weight: 700; }
.header-right { display: flex; align-items: center; gap: 8px; flex-shrink: 0; }
.btn-refresh {
    background: var(--tg-theme-secondary-bg-color);
    color: var(--tg-theme-text-color);
    border: 1px solid #dcdce0;
    border-radius: 10px;
    padding: 6px 10px;
    font-size: 13px;
    font-weight: 600;
    cursor: pointer;
    text-decoration: none;
}
.total-badge {
    background: var(--tg-theme-button-color);
    color: var(--tg-theme-button-text-color);
    padding: 5px 12px;
    border-radius: 14px;
    font-size: 13px;
    font-weight: 600;
}
.toolbar {
    background: var(--tg-theme-bg-color);
    padding: 12px 15px;
    border-bottom: 1px solid #efeff4;
}
.search-input {
    width: 100%;
    padding: 10px 12px;
    border-radius: 8px;
    border: 1px solid #e0e0e0;
    background: var(--tg-theme-secondary-bg-color);
    color: var(--tg-theme-text-color);
    font-size: 15px;
    outline: none;
}
.list-container {
    padding: 12px 15px 28px;
    display: flex;
    flex-direction: column;
    gap: 10px;
}
.friend-card {
    background: var(--tg-theme-bg-color);
    border-radius: 10px;
    padding: 12px 14px;
    border: 1px solid #e8e8ed;
    box-shadow: 0 1px 3px rgba(0,0,0,0.04);
}
.friend-top {
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 8px;
    margin-bottom: 6px;
}
.friend-title-wrap {
    display: flex;
    align-items: center;
    gap: 8px;
    min-width: 0;
}
.record-counter {
    background: var(--tg-theme-secondary-bg-color);
    color: var(--tg-theme-link-color);
    border: 1px solid #d4d4d8;
    border-radius: 8px;
    padding: 2px 7px;
    font-size: 12px;
    font-weight: 700;
    flex-shrink: 0;
}
.friend-name {
    font-size: 16px;
    font-weight: 700;
    overflow: hidden;
    text-overflow: ellipsis;
}
.status-pill {
    font-size: 11px;
    font-weight: 700;
    text-transform: uppercase;
    padding: 3px 8px;
    border-radius: 10px;
    background: #eafaf1;
    color: #1e8449;
    flex-shrink: 0;
}
.status-pill.sospeso { background: #fef5e7; color: #b9770e; }
.status-pill.revocato { background: #fdedec; color: #c0392b; }
.friend-meta {
    font-size: 13px;
    color: var(--tg-theme-hint-color);
    margin-bottom: 10px;
    display: flex;
    flex-wrap: wrap;
    gap: 10px;
}
.card-actions { display: flex; gap: 8px; flex-wrap: wrap; }
.btn-act {
    flex: 1;
    min-width: 100px;
    padding: 8px 10px;
    border: none;
    border-radius: 8px;
    font-size: 12px;
    font-weight: 600;
    cursor: pointer;
    color: #ffffff;
    white-space: nowrap;
}
.btn-note { background: #0088cc; }
.btn-edit { background: #f39c12; }
.btn-del  { background: #e74c3c; }
.empty-state {
    background: var(--tg-theme-bg-color);
    border-radius: 10px;
    padding: 24px 16px;
    text-align: center;
    color: var(--tg-theme-hint-color);
    font-size: 14px;
}
.modal-overlay {
    display: none; position: fixed; inset: 0;
    background: rgba(0,0,0,0.6); z-index: 200;
    align-items: center; justify-content: center;
    padding: 15px;
}
.modal-overlay.active { display: flex; }
.modal {
    background: #ffffff; color: #333333;
    border-radius: 12px; padding: 20px;
    width: 100%; max-width: 560px; max-height: 88vh;
    overflow-y: auto; position: relative;
}
.modal h3 {
    text-align: left;
    border-bottom: 1px solid #e5e7eb;
    padding-bottom: 10px;
    margin-bottom: 14px;
    font-size: 17px;
    font-weight: 700;
    color: #1f2937;
    padding-right: 28px;
}
.close-modal {
    position: absolute; top: 12px; right: 14px;
    background: none; border: none; font-size: 24px;
    color: #888888; cursor: pointer;
}

.detail-box-group { margin-bottom: 10px; }
.detail-box-label {
    font-size: 10.5px; font-weight: 700; color: #6b7280;
    text-transform: uppercase; letter-spacing: 0.4px; margin-bottom: 4px;
}
.detail-field-box {
    width: 100%; padding: 8px 11px; border-radius: 6px;
    border: 1px solid #d1d5db; background: #f3f4f6;
    color: #1f2937; font-size: 13.5px; line-height: 1.4;
    word-break: break-word; min-height: 35px;
    display: flex; align-items: center;
}
.detail-field-box.multiline {
    min-height: 62px; align-items: flex-start; white-space: pre-wrap;
}
.detail-grid-2 {
    display: grid; grid-template-columns: 1fr 1fr; gap: 10px 12px;
}
@media (max-width: 480px) {
    .detail-grid-2 { grid-template-columns: 1fr; }
}
.detail-perm-section {
    margin-top: 12px; padding-top: 10px; border-top: 1px solid #e5e7eb;
}
.detail-perm-head {
    display: flex; justify-content: space-between; align-items: center;
    margin-bottom: 8px;
}
.detail-perm-title {
    font-size: 11px; font-weight: 700; color: #4b5563;
    text-transform: uppercase; letter-spacing: 0.4px;
}
.detail-perm-grid {
    display: grid; grid-template-columns: 1fr 1fr; gap: 6px 10px;
}
@media (max-width: 480px) {
    .detail-perm-grid { grid-template-columns: 1fr; }
}
.detail-perm-box {
    display: flex; justify-content: space-between; align-items: center;
    padding: 6px 10px; border-radius: 6px; border: 1px solid #d1d5db;
    background: #f3f4f6; font-size: 12.5px; font-weight: 600; color: #1f2937;
}
.detail-perm-box.on {
    background: #ecfdf5; border-color: #a7f3d0; color: #065f46;
}
.detail-perm-box.off {
    background: #f3f4f6; border-color: #e5e7eb; color: #6b7280;
}
.perm-badge-state {
    font-size: 10.5px; font-weight: 700; padding: 2px 6px;
    border-radius: 4px; text-transform: uppercase;
}
.detail-perm-box.on .perm-badge-state {
    background: #d1fae5; color: #047857;
}
.detail-perm-box.off .perm-badge-state {
    background: #e5e7eb; color: #6b7280;
}

.form-group { margin-bottom: 12px; }
.form-group label {
    display: block; font-size: 12px; font-weight: 700;
    color: #555555; margin-bottom: 4px; text-transform: uppercase;
}
.grid-2 { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }
@media (max-width: 480px) {
    .grid-2 { grid-template-columns: 1fr; }
}
.modal input, .modal select, .modal textarea {
    width: 100%; padding: 9px 10px; border-radius: 8px;
    border: 1px solid #dcdcdc; background: #f8f8fa;
    color: #222222; font-size: 14px; font-family: inherit;
}
.modal textarea { min-height: 70px; resize: vertical; }
.perm-box {
    border: 1px solid #e2e6ea; border-radius: 10px;
    padding: 10px 12px; background: #f8f9fb; margin-bottom: 12px;
}
.perm-head {
    display: flex; justify-content: space-between; align-items: center;
    gap: 8px; margin-bottom: 8px; flex-wrap: wrap;
}
.perm-title {
    font-size: 12px; font-weight: 700; color: #445566; text-transform: uppercase;
}
.perm-btns { display: flex; gap: 6px; }
.btn-perm-mini {
    padding: 4px 8px; border: none; border-radius: 6px;
    font-size: 11px; font-weight: 700; cursor: pointer; color: #ffffff;
}
.btn-perm-on { background: #27ae60; }
.btn-perm-off { background: #95a5a6; }
.perm-grid {
    display: grid; grid-template-columns: 1fr 1fr; gap: 6px 10px;
    max-height: 220px; overflow-y: auto;
}
@media (max-width: 480px) {
    .perm-grid { grid-template-columns: 1fr; }
}
.perm-item {
    display: flex; align-items: center; gap: 7px; padding: 5px 7px;
    background: #ffffff; border: 1px solid #eceef2; border-radius: 7px;
    font-size: 13px; cursor: pointer;
}
.perm-item input[type="checkbox"] {
    width: 16px; height: 16px; margin: 0; cursor: pointer; flex-shrink: 0;
}
.modal-actions { display: flex; gap: 8px; margin-top: 14px; flex-wrap: wrap; }
.btn-primary {
    flex: 1; padding: 10px; border: none; border-radius: 8px;
    background: #27ae60; color: #ffffff; font-size: 14px; font-weight: 700; cursor: pointer;
}
.btn-secondary {
    padding: 10px 14px; border: none; border-radius: 8px;
    background: #95a5a6; color: #ffffff; font-size: 14px; font-weight: 600; cursor: pointer;
}
.btn-danger-modal {
    padding: 10px 14px; border: none; border-radius: 8px;
    background: #e74c3c; color: #ffffff; font-size: 14px; font-weight: 700; cursor: pointer;
}
#loading {
    position: fixed; inset: 0; background: rgba(255,255,255,0.85);
    display: flex; align-items: center; justify-content: center;
    z-index: 1000; font-weight: 700; color: var(--tg-theme-link-color);
}
</style>
</head>
<body>

<div id="loading">⏳ Caricamento...</div>

<div class="header">
    <h2>📋 Lista Amici</h2>
    <div class="header-right">
        <a href="amici.html" class="btn-refresh">👥 Form Amici</a>
        <button type="button" class="btn-refresh" onclick="caricaLista()">🔄 Aggiorna</button>
        <div class="total-badge" id="total-badge">Totale: 0</div>
    </div>
</div>

<div class="toolbar">
    <input type="search" id="inp-search" class="search-input" placeholder="Cerca per nominativo o ID Telegram..." oninput="renderLista()">
</div>

<div class="list-container" id="list-container"></div>

<div class="modal-overlay" id="detailModal" onclick="chiudiOverlay(event, 'detailModal')">
    <div class="modal">
        <button type="button" class="close-modal" onclick="chiudiModale('detailModal')">×</button>
        <h3>📝 Note / Dettagli</h3>
        <div id="detailContent"></div>
    </div>
</div>

<div class="modal-overlay" id="editModal" onclick="chiudiOverlay(event, 'editModal')">
    <div class="modal">
        <button type="button" class="close-modal" onclick="chiudiModale('editModal')">×</button>
        <h3>✏️ Modifica Amico</h3>
        <form onsubmit="salvaModifica(event)">
            <input type="hidden" id="edit-id">
            <div class="form-group">
                <label for="edit-nome">Nominativo</label>
                <input type="text" id="edit-nome" required>
            </div>
            <div class="grid-2">
                <div class="form-group">
                    <label for="edit-tg">ID Telegram</label>
                    <input type="text" id="edit-tg">
                </div>
                <div class="form-group">
                    <label for="edit-pass">Password</label>
                    <input type="text" id="edit-pass">
                </div>
            </div>
            <div class="grid-2">
                <div class="form-group">
                    <label for="edit-stato">Stato</label>
                    <select id="edit-stato">
                        <option value="Attivo">Attivo</option>
                        <option value="Sospeso">Sospeso</option>
                        <option value="Revocato">Revocato</option>
                    </select>
                </div>
                <div class="form-group">
                    <label for="edit-inizio">Inizio Validità</label>
                    <input type="date" id="edit-inizio">
                </div>
            </div>
            <div class="grid-2">
                <div class="form-group">
                    <label for="edit-revoca">Data Revoca</label>
                    <input type="date" id="edit-revoca">
                </div>
                <div class="form-group">
                    <label for="edit-fine">Fine Validità</label>
                    <input type="date" id="edit-fine">
                </div>
            </div>
            <div class="form-group">
                <label for="edit-note">Note / Dettagli</label>
                <textarea id="edit-note"></textarea>
            </div>
            <div class="perm-box">
                <div class="perm-head">
                    <span class="perm-title" id="edit-perm-count">Permessi moduli: 0 / 19</span>
                    <div class="perm-btns">
                        <button type="button" class="btn-perm-mini btn-perm-on" onclick="setTuttiPermessiModifica(true)">Tutti ON</button>
                        <button type="button" class="btn-perm-mini btn-perm-off" onclick="setTuttiPermessiModifica(false)">Tutti OFF</button>
                    </div>
                </div>
                <div class="perm-grid" id="edit-permessi-grid"></div>
            </div>
            <div class="modal-actions">
                <button type="submit" class="btn-primary">💾 Salva Modifiche</button>
                <button type="button" class="btn-danger-modal" onclick="cancellaDaModaleModifica()">🗑️ Cancella</button>
                <button type="button" class="btn-secondary" onclick="chiudiModale('editModal')">Annulla</button>
            </div>
        </form>
    </div>
</div>

<script>
const tg = (window.Telegram && window.Telegram.WebApp) ? window.Telegram.WebApp : {
    expand: () => {},
    initData: ''
};
tg.expand();

const MODULI = [
    "Nuovo Nominativo", "Lista Contatti", "Scadenze", "Nuovo Rinnovo",
    "Storico Rinnovi", "Saldo Rinnovi", "Calcoli", "Crediti",
    "Resoconto", "Contabilità", "Evasioni", "Nota",
    "Files", "Tabelle", "Sicurezza", "Rinnovi",
    "Lista Rinnovi", "Personale", "Report"
];

let items = [];

function apiHeaders() {
    const h = { 'Content-Type': 'application/json' };
    if (tg && tg.initData) {
        h['X-Telegram-Init-Data'] = tg.initData;
    }
    return h;
}

function nomeVoce(obj) {
    if (!obj || typeof obj !== 'object') return '';
    return obj.nominativo || obj.nome || obj.descrizione || '';
}

function normalizzaStato(val) {
    const s = String(val || 'Attivo').trim().toLowerCase();
    if (s === 'sospeso') return 'Sospeso';
    if (s === 'revocato') return 'Revocato';
    return 'Attivo';
}

function avvisa(titolo, testo) {
    alert(`${titolo}\n${testo}`);
}

function confermaAzione(testo) {
    return confirm(testo);
}

function estraiArray(raw) {
    if (Array.isArray(raw)) return raw;
    if (!raw || typeof raw !== 'object') return [];
    for (const k of ['items', 'data', 'amici', 'nominativi', 'results', 'rows']) {
        if (Array.isArray(raw[k])) return raw[k];
    }
    return [];
}

function estraiCampoTesto(obj, chiavi) {
    if (!obj || typeof obj !== 'object') return '';
    for (const k of chiavi) {
        const val = obj[k];
        if (val !== undefined && val !== null && String(val).trim() !== '') {
            return String(val);
        }
    }
    return '';
}

function estraiMappaPermessi(obj) {
    const mappa = {};
    MODULI.forEach(m => { mappa[m] = false; });
    if (!obj || typeof obj !== 'object') return mappa;

    let rawPerm = obj.permessi;
    if (!rawPerm || typeof rawPerm !== 'object') {
        rawPerm = obj.permessi_json || obj.modules || obj.moduli;
    }
    if (typeof rawPerm === 'string' && rawPerm.trim()) {
        try {
            rawPerm = JSON.parse(rawPerm);
        } catch (_) {
            rawPerm = null;
        }
    }

    if (rawPerm && typeof rawPerm === 'object' && !Array.isArray(rawPerm)) {
        MODULI.forEach(m => {
            if (rawPerm[m] !== undefined) {
                mappa[m] = Boolean(rawPerm[m]);
            }
        });
        return mappa;
    }
    if (Array.isArray(rawPerm)) {
        rawPerm.forEach(m => {
            if (Object.prototype.hasOwnProperty.call(mappa, m)) {
                mappa[m] = true;
            }
        });
        return mappa;
    }

    MODULI.forEach(m => {
        if (typeof obj[m] === 'boolean') {
            mappa[m] = obj[m];
        }
    });
    return mappa;
}

function conteggioPermessiAttivi(obj) {
    if (obj && typeof obj.permessi_attivi === 'number') {
        return obj.permessi_attivi;
    }
    const mappa = estraiMappaPermessi(obj);
    return Object.values(mappa).filter(Boolean).length;
}

function aggiornaContatorePermessiModifica() {
    const boxes = document.querySelectorAll('#edit-permessi-grid input[type="checkbox"]');
    const attivi = Array.from(boxes).filter(cb => cb.checked).length;
    const el = document.getElementById('edit-perm-count');
    if (el) {
        el.textContent = `Permessi moduli: ${attivi} / ${MODULI.length}`;
    }
}

function renderPermessiModifica(mappaPermessi) {
    const grid = document.getElementById('edit-permessi-grid');
    if (!grid) return;
    grid.innerHTML = '';
    MODULI.forEach(modulo => {
        const checked = Boolean(mappaPermessi && mappaPermessi[modulo]);
        const lbl = document.createElement('label');
        lbl.className = 'perm-item';
        const cb = document.createElement('input');
        cb.type = 'checkbox';
        cb.dataset.modulo = modulo;
        cb.checked = checked;
        cb.onchange = aggiornaContatorePermessiModifica;
        const span = document.createElement('span');
        span.textContent = modulo;
        lbl.appendChild(cb);
        lbl.appendChild(span);
        grid.appendChild(lbl);
    });
    aggiornaContatorePermessiModifica();
}

function setTuttiPermessiModifica(attiva) {
    document.querySelectorAll('#edit-permessi-grid input[type="checkbox"]').forEach(cb => {
        cb.checked = Boolean(attiva);
    });
    aggiornaContatorePermessiModifica();
}

function raccogliPermessiModifica() {
    const res = {};
    MODULI.forEach(m => { res[m] = false; });
    document.querySelectorAll('#edit-permessi-grid input[type="checkbox"]').forEach(cb => {
        if (cb.dataset.modulo) {
            res[cb.dataset.modulo] = Boolean(cb.checked);
        }
    });
    return res;
}

function ordinaAlfabetico(lista) {
    return [...lista].sort((a, b) =>
        String(nomeVoce(a) || `ID ${a.id}`).trim()
            .localeCompare(String(nomeVoce(b) || `ID ${b.id}`).trim(), 'it', { sensitivity: 'base' })
    );
}

async function fetchJson(url) {
    const sep = url.includes('?') ? '&' : '?';
    const res = await fetch(`${url}${sep}nocache=${Date.now()}`, { headers: apiHeaders() });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return await res.json();
}

async function caricaLista() {
    document.getElementById('loading').style.display = 'flex';
    try {
        let candidati = [];
        try {
            const rawAmici = await fetchJson('/api/amici');
            candidati = estraiArray(rawAmici);
        } catch (_) {
            candidati = [];
        }

        const validi = [];
        for (const rec of candidati) {
            const nomePulito = String(nomeVoce(rec) || '').trim();
            const tgPulito = String(rec?.telegram_id || rec?.user_id || '').trim();
            if (!nomePulito && !tgPulito) continue;
            const permMap = estraiMappaPermessi(rec);
            const nPerm = Object.values(permMap).filter(Boolean).length;
            validi.push({
                ...rec,
                nome: nomePulito || `TG ${tgPulito}`,
                nominativo: nomePulito || `TG ${tgPulito}`,
                permessi: permMap,
                _permessiCount: nPerm
            });
        }

        items = ordinaAlfabetico(validi);
        renderLista();
    } finally {
        document.getElementById('loading').style.display = 'none';
    }
}

function renderLista() {
    const q = (document.getElementById('inp-search').value || '').trim().toLowerCase();
    const filtrati = q
        ? items.filter(it =>
            nomeVoce(it).toLowerCase().includes(q) ||
            String(it.id || '').toLowerCase().includes(q) ||
            String(it.telegram_id || it.user_id || '').toLowerCase().includes(q)
          )
        : items;

    document.getElementById('total-badge').textContent = `Totale: ${filtrati.length}`;
    const container = document.getElementById('list-container');

    if (filtrati.length === 0) {
        container.innerHTML = '<div class="empty-state">Nessun amico presente.</div>';
        return;
    }

    container.innerHTML = '';
    filtrati.forEach((it, idx) => {
        const numeroProgressivo = idx + 1;
        const idVal = it.id ?? idx;
        const nomeVal = nomeVoce(it) || `ID ${idVal}`;
        const statoNorm = normalizzaStato(it.stato);
        const statoCss = statoNorm.toLowerCase();
        const tgId = it.telegram_id || it.user_id || '-';
        const permCount = it._permessiCount ?? conteggioPermessiAttivi(it);

        const card = document.createElement('div');
        card.className = 'friend-card';
        card.innerHTML = `
            <div class="friend-top">
                <div class="friend-title-wrap">
                    <span class="record-counter">#${numeroProgressivo}</span>
                    <div class="friend-name">${escapeHtml(nomeVal)}</div>
                </div>
                <span class="status-pill ${escapeHtml(statoCss)}">${escapeHtml(statoNorm)}</span>
            </div>
            <div class="friend-meta">
                <span>ID Record: <strong>${escapeHtml(idVal)}</strong></span>
                <span>ID Telegram: <strong>${escapeHtml(tgId)}</strong></span>
                <span>Permessi: <strong>${permCount}</strong></span>
            </div>
            <div class="card-actions">
                <button type="button" class="btn-act btn-note" onclick="apriDettagli('${encodeURIComponent(String(idVal))}')">📝 Note/Dettagli</button>
                <button type="button" class="btn-act btn-edit" onclick="apriModifica('${encodeURIComponent(String(idVal))}')">✏️ Modifica</button>
                <button type="button" class="btn-act btn-del" onclick="eliminaElemento('${encodeURIComponent(String(idVal))}')">🗑️ Cancella</button>
            </div>
        `;
        container.appendChild(card);
    });
}

function trovaElemento(idEncoded) {
    const idStr = decodeURIComponent(idEncoded);
    return items.find((it, idx) => String(it.id ?? idx) === idStr);
}

function escapeHtml(val) {
    return String(val)
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;');
}

function campoDettaglio(etichetta, valore, multiline = false) {
    const testo = (valore !== undefined && valore !== null && String(valore).trim() !== '')
        ? escapeHtml(valore)
        : '-';
    const clsExtra = multiline ? ' multiline' : '';
    return `
        <div class="detail-box-group">
            <div class="detail-box-label">${escapeHtml(etichetta)}</div>
            <div class="detail-field-box${clsExtra}">${testo}</div>
        </div>
    `;
}

function apriDettagli(idEncoded) {
    const it = trovaElemento(idEncoded);
    if (!it) return;
    const dInizio = estraiCampoTesto(it, ['data_inizio', 'data_inizio_validita']).slice(0, 10);
    const dRevoca = estraiCampoTesto(it, ['data_revoca']).slice(0, 10);
    const dFine = estraiCampoTesto(it, ['data_fine', 'data_fine_validita']).slice(0, 10);
    const tgVal = estraiCampoTesto(it, ['telegram_id', 'user_id']);
    const passVal = estraiCampoTesto(it, ['password']);
    const statoVal = normalizzaStato(estraiCampoTesto(it, ['stato']));
    const noteVal = estraiCampoTesto(it, ['note', 'informazioni']);
    const mappaPerm = estraiMappaPermessi(it);
    const permCount = it._permessiCount ?? Object.values(mappaPerm).filter(Boolean).length;

    const permBoxesHtml = MODULI.map(m => {
        const attivo = Boolean(mappaPerm[m]);
        const cls = attivo ? 'on' : 'off';
        const statoTxt = attivo ? 'ON' : 'OFF';
        return `
            <div class="detail-perm-box ${cls}">
                <span>${escapeHtml(m)}</span>
                <span class="perm-badge-state">${statoTxt}</span>
            </div>
        `;
    }).join('');

    document.getElementById('detailContent').innerHTML = `
        ${campoDettaglio('Nominativo', nomeVoce(it))}
        <div class="detail-grid-2">
            ${campoDettaglio('ID Record', it.id)}
            ${campoDettaglio('ID Telegram', tgVal)}
        </div>
        <div class="detail-grid-2">
            ${campoDettaglio('Password', passVal)}
            ${campoDettaglio('Stato', statoVal)}
        </div>
        <div class="detail-grid-2">
            ${campoDettaglio('Inizio Validità', dInizio)}
            ${campoDettaglio('Data Revoca', dRevoca)}
        </div>
        <div class="detail-grid-2">
            ${campoDettaglio('Fine Validità', dFine)}
            ${campoDettaglio('Permessi Attivi', `${permCount} / ${MODULI.length}`)}
        </div>
        ${campoDettaglio('Note / Dettagli', noteVal, true)}
        <div class="detail-perm-section">
            <div class="detail-perm-head">
                <span class="detail-perm-title">Permessi Moduli (${permCount} / ${MODULI.length})</span>
            </div>
            <div class="detail-perm-grid">${permBoxesHtml}</div>
        </div>
    `;
    document.getElementById('detailModal').classList.add('active');
}

function apriModifica(idEncoded) {
    const it = trovaElemento(idEncoded);
    if (!it) return;
    document.getElementById('edit-id').value = it.id ?? '';
    document.getElementById('edit-nome').value = nomeVoce(it);
    document.getElementById('edit-tg').value = estraiCampoTesto(it, ['telegram_id', 'user_id']);
    document.getElementById('edit-pass').value = estraiCampoTesto(it, ['password']);
    document.getElementById('edit-stato').value = normalizzaStato(estraiCampoTesto(it, ['stato']));
    document.getElementById('edit-inizio').value = estraiCampoTesto(it, ['data_inizio', 'data_inizio_validita']).slice(0, 10);
    document.getElementById('edit-revoca').value = estraiCampoTesto(it, ['data_revoca']).slice(0, 10);
    document.getElementById('edit-fine').value = estraiCampoTesto(it, ['data_fine', 'data_fine_validita']).slice(0, 10);
    document.getElementById('edit-note').value = estraiCampoTesto(it, ['note', 'informazioni']);
    renderPermessiModifica(estraiMappaPermessi(it));
    document.getElementById('editModal').classList.add('active');
}

function normalizzaPerSalvataggio(originale, formDati) {
    const base = (originale && typeof originale === 'object') ? { ...originale } : {};
    delete base._permessiCount;

    const tgClean = String(formDati.telegram_id || '').trim();
    const nomeClean = String(formDati.nominativo || formDati.nome || '').trim();

    const payload = {
        ...base,
        id: formDati.id,
        user_id: tgClean,
        telegram_id: tgClean,
        password: String(formDati.password || ''),
        nome: nomeClean,
        nominativo: nomeClean,
        stato: normalizzaStato(formDati.stato),
        data_inizio: String(formDati.data_inizio || ''),
        data_inizio_validita: String(formDati.data_inizio || ''),
        data_revoca: String(formDati.data_revoca || ''),
        data_fine: String(formDati.data_fine || ''),
        data_fine_validita: String(formDati.data_fine || ''),
        note: String(formDati.note || ''),
        informazioni: String(formDati.note || ''),
        permessi: formDati.permessi
    };

    MODULI.forEach(m => {
        if (Object.prototype.hasOwnProperty.call(payload, m)) {
            payload[m] = Boolean(formDati.permessi[m]);
        }
    });

    return payload;
}

async function tentaRichiestaSalvataggio(url, method, payload) {
    const res = await fetch(url, {
        method,
        headers: apiHeaders(),
        body: JSON.stringify({ dati: payload, ...payload })
    });

    const errTxt = await res.text().catch(() => '');
    let json = null;
    try { json = errTxt ? JSON.parse(errTxt) : null; } catch (_) {}

    return { res, errTxt, json };
}

async function inviaSalvataggio(payload) {
    const tentativi = [
        { url: '/api/amici', method: 'POST' }
    ];
    if (payload && payload.id !== undefined && payload.id !== null && String(payload.id).trim() !== '') {
        const idPath = encodeURIComponent(String(payload.id).trim());
        tentativi.push({ url: `/api/amici/${idPath}`, method: 'PUT' });
        tentativi.push({ url: `/api/amici/${idPath}`, method: 'PATCH' });
    }

    let post405 = false;
    const dettagliTentativi = [];

    for (const t of tentativi) {
        const { res, errTxt, json } = await tentaRichiestaSalvataggio(t.url, t.method, payload);

        if (res.status === 405) {
            if (t.method === 'POST' && t.url === '/api/amici') {
                post405 = true;
            }
            dettagliTentativi.push(`${t.method} ${t.url} -> 405 Method Not Allowed`);
            continue;
        }

        if (res.status === 404 && post405) {
            dettagliTentativi.push(`${t.method} ${t.url} -> 404 Not Found`);
            continue;
        }

        if (!res.ok) {
            throw new Error(
                json?.detail || json?.error ||
                `${t.method} ${t.url} -> HTTP ${res.status}${errTxt ? ': ' + errTxt.slice(0, 140) : ''}`
            );
        }

        if (!json || typeof json !== 'object' || json.ok === false || json.success === false || json.error) {
            throw new Error(json?.detail || json?.error || json?.message || 'Salvataggio non confermato dal server');
        }

        return json;
    }

    if (post405) {
        throw new Error(
            `Il server non accetta POST su /api/amici (405 Method Not Allowed). (${dettagliTentativi.join(' | ')})`
        );
    }

    throw new Error(dettagliTentativi.join(' | ') || 'Salvataggio non riuscito');
}

async function salvaModifica(event) {
    event.preventDefault();
    const idRaw = document.getElementById('edit-id').value;
    const idNum = (idRaw !== '' && idRaw !== null && idRaw !== undefined) ? (Number.isNaN(Number(idRaw)) ? idRaw : Number(idRaw)) : null;
    const originale = items.find((it, idx) => String(it.id ?? idx) === String(idRaw)) || null;

    const tgVal = document.getElementById('edit-tg').value.trim();
    const nomeVal = document.getElementById('edit-nome').value.trim();
    const permessiAggiornati = raccogliPermessiModifica();

    const formDati = {
        id: idNum,
        telegram_id: tgVal,
        password: document.getElementById('edit-pass').value,
        nome: nomeVal,
        nominativo: nomeVal,
        stato: document.getElementById('edit-stato').value,
        data_inizio: document.getElementById('edit-inizio').value || '',
        data_revoca: document.getElementById('edit-revoca').value || '',
        data_fine: document.getElementById('edit-fine').value || '',
        note: document.getElementById('edit-note').value,
        permessi: permessiAggiornati
    };

    const payload = normalizzaPerSalvataggio(originale, formDati);

    try {
        await inviaSalvataggio(payload);
        chiudiModale('editModal');
        await caricaLista();
        avvisa('✅ Aggiornato', 'Modifiche salvate su database.');
    } catch (e) {
        avvisa('❌ Errore', e && e.message ? e.message : 'Salvataggio non riuscito');
    }
}

async function eseguiEliminazioneRecord(it) {
    if (!it) return;
    const idVal = it.id;
    if (idVal === undefined || idVal === null || String(idVal).trim() === '') {
        throw new Error('ID record mancante');
    }
    let r = await fetch(`/api/amici/${encodeURIComponent(String(idVal))}`, {
        method: 'DELETE',
        headers: apiHeaders()
    });
    if (r.status === 405) {
        r = await fetch('/api/amici/delete', {
            method: 'POST',
            headers: apiHeaders(),
            body: JSON.stringify({ id: idVal })
        });
    }
    if (!r.ok) {
        const errTxt = await r.text().catch(() => '');
        throw new Error(`HTTP ${r.status}${errTxt ? ': ' + errTxt.slice(0, 140) : ''}`);
    }
    await caricaLista();
}

async function eliminaElemento(idEncoded) {
    const it = trovaElemento(idEncoded);
    if (!it) return;
    const etichetta = nomeVoce(it) || it.id || 'record';
    if (!confermaAzione(`Eliminare "${etichetta}"?`)) return;
    try {
        await eseguiEliminazioneRecord(it);
        avvisa('✅ Eliminato', 'Record cancellato dal database.');
    } catch (e) {
        avvisa('❌ Errore', e.message);
    }
}

async function cancellaDaModaleModifica() {
    const idRaw = document.getElementById('edit-id').value;
    const it = trovaElemento(idRaw);
    if (!it) return;
    const etichetta = nomeVoce(it) || it.id || 'record';
    if (!confermaAzione(`Cancellare definitivamente "${etichetta}"?`)) return;
    try {
        await eseguiEliminazioneRecord(it);
        chiudiModale('editModal');
        avvisa('✅ Eliminato', 'Record cancellato dal database.');
    } catch (e) {
        avvisa('❌ Errore', e.message);
    }
}

function chiudiModale(id) {
    document.getElementById(id).classList.remove('active');
}

function chiudiOverlay(event, id) {
    if (event.target && event.target.id === id) chiudiModale(id);
}

caricaLista();
</script>
</body>
</html>
