'use strict';
/* Aksarium player app: one phone per player. Live table over a WebSocket (polling fallback),
   own turn: move within your speed and act; any time: plan moves and aim to see ranges and areas.
   Every d20 can be rolled digitally or typed in from the real die. */

const $ = id => document.getElementById(id);
const pref = {
    get(k, d) { try { const v = localStorage.getItem(k); return v === null ? d : JSON.parse(v); } catch (_) { return d; } },
    set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch (_) { /* private mode */ } },
};
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

// The table app is Italian first: without a saved choice, start in Italian.
try { if (!localStorage.getItem('aks.lang')) setLang('it'); } catch (_) { /* ignore */ }
let units = pref.get('aks.units', LANG === 'en' ? 'ft' : 'm');
let soundOn = pref.get('aks.sound', true);
let ME = pref.get('aks.player', null);            // {mid, player}

let S = null;                                      // latest snapshot from the table
let ws = null, pollTimer = null, connected = false;
let tab = 'map';
let mode = 'look';                                 // look | move | aim
let path = [];                                     // planned move: square centres (mm)
let aim = null;                                    // {opt, point, targets:[], slot, versatile}
let activeRes = null;                              // resolution this phone is driving
let shownResultFor = new Set();
let lastTurnKey = '', lastReqIds = '', lastLogId = 0, logSeen = 0;
let modalKind = null;                              // what the modal currently shows
let dicePool = [], diceMod = 0, lastFreeRoll = null;
let lastSheetKey = '';
const imgCache = {};

function fmtDist(sq) {
    if (sq == null) return '';
    return units === 'm' ? `${fmtNumber(sq * 1.5, 1)} m` : `${fmtNumber(sq * 5, 0)} ft`;
}

// ================================================================ network
async function api(path, body = {}) {
    let r;
    try {
        r = await fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ marker_id: ME?.mid, ...body }) });
    } catch (_) { toast(t('err.network')); throw { code: 'network' }; }
    const j = await r.json().catch(() => ({}));
    if (!r.ok) { toast(errMessage(j)); throw j; }
    if (j.game && S) { S.game = j.game; render(); }
    return j;
}

function connect() {
    if (!ME) return;
    try { ws?.close(); } catch (_) { /* already closed */ }
    const proto = location.protocol === 'https:' ? 'wss' : 'ws';
    ws = new WebSocket(`${proto}://${location.host}/ws/table?mid=${ME.mid}`);
    ws.onopen = () => { setConn(true); stopPolling(); };
    ws.onmessage = e => { try { onSnapshot(JSON.parse(e.data)); } catch (err) { console.error(err); } };
    ws.onclose = () => { setConn(false); startPolling(); setTimeout(() => { if (ws?.readyState !== 1) connect(); }, 2500); };
    ws.onerror = () => { try { ws.close(); } catch (_) { /* ignore */ } };
}
function startPolling() { if (!pollTimer) pollTimer = setInterval(poll, 1200); }
function stopPolling() { clearInterval(pollTimer); pollTimer = null; }
async function poll() {
    try {
        const r = await fetch(`/api/table?mid=${ME.mid}`, { cache: 'no-store' });
        if (r.ok) { onSnapshot(await r.json()); setConn(true, true); }
    } catch (_) { setConn(false); }
}
function setConn(ok, viaPoll) {
    connected = ok;
    $('conn').className = 'conn' + (ok ? ' ok' : '');
    $('conn').title = ok ? (viaPoll ? 'HTTP' : 'Live') : t('pl.reconnecting');
}
document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'visible' && ME && ws?.readyState !== 1) connect();
});

// ================================================================ join
let joinTimer = null, joinSig = '';
async function showJoin() {
    $('app').hidden = true;
    $('join').hidden = false;
    $('join-name').value = ME?.player || pref.get('aks.playername', '');
    fillLangSelect($('join-lang'));
    joinSig = '';
    await loadCharacters(false);
    // keep the list fresh while waiting for the DM to create the characters
    clearInterval(joinTimer);
    joinTimer = setInterval(() => {
        if ($('join').hidden) { clearInterval(joinTimer); return; }
        loadCharacters(false);
    }, 3000);
}
async function loadCharacters(manual) {
    const btn = $('join-refresh');
    if (manual) { btn.disabled = true; btn.textContent = t('pl.refreshing'); }
    let data = null;
    try {
        const r = await fetch('/api/play/characters', { cache: 'no-store' });
        if (r.ok) data = await r.json();
    } catch (_) { /* reported below */ }
    if (manual) { btn.disabled = false; btn.textContent = t('pl.refresh'); }
    if (!data) { if (manual) toast(t('err.network')); return; }
    const chars = data.characters || [];
    const sig = JSON.stringify([data, LANG]);
    if (sig !== joinSig) {                // rebuild only on change, so a tap in progress isn't lost
        joinSig = sig;
        const list = $('join-list');
        list.innerHTML = '';
        for (const c of chars) {
            const b = document.createElement('button');
            b.className = 'pc-btn';
            b.innerHTML = `<span class="sw" style="background:rgb(${c.color.join(',')})"></span>
                <span><b>${esc(c.name)}</b><small>${esc(c.class || '')}${c.level ? ' · ' + t('pl.lvl', { n: c.level }) : ''}${c.player ? ' · ' + esc(c.player) : ''}</small></span>
                ${c.online ? `<span class="on">● ${t('pl.online')}</span>` : ''}`;
            b.onclick = () => join(c.marker_id);
            list.appendChild(b);
        }
        const empty = $('join-empty');
        empty.hidden = chars.length > 0;
        empty.innerHTML = `<b>${esc(t('pl.no_chars'))}</b><p>${esc(t('pl.no_chars_how'))}</p>`
            + (data.others ? `<p>${esc(t('pl.only_others', { n: data.others }))}</p>` : '');
    }
    if (manual) toast(chars.length ? t('pl.refreshed', { n: chars.length }) : t('pl.no_chars'), chars.length > 0);
}
async function join(mid) {
    const player = $('join-name').value.trim();
    pref.set('aks.playername', player);
    ME = { mid, player };
    try { await api('/api/play/join', { player }); } catch (_) { return; }
    pref.set('aks.player', ME);
    unlockAudio();
    startApp();
}
function fillLangSelect(sel) {
    sel.innerHTML = LANGS.map(l => `<option value="${l}" ${l === LANG ? 'selected' : ''}>${t('lang.' + l)}</option>`).join('');
    sel.onchange = () => { setLang(sel.value); applyI18n(); render(); if (!$('join').hidden) { joinSig = ''; loadCharacters(false); } };
}

function startApp() {
    $('join').hidden = true;
    $('app').hidden = false;
    applyI18n();
    selectTab(isWide() ? 'actions' : 'map');
    layoutMap();
    connect();
    startPolling();
    poll();
    try { navigator.wakeLock?.request('screen').catch(() => {}); } catch (_) { /* https only */ }
}

// ================================================================ snapshot
function onSnapshot(snap) {
    const first = !S;
    S = snap;
    if (!S.me) { ME = null; pref.set('aks.player', null); showJoin(); return; }
    if (first) setTimeout(() => focusMe(true), 30);
    if (mode === 'aim' && aim) refreshAimTargets();
    notifications();
    render();
}

function me() { return S?.me; }
function myToken() { return S?.tokens.find(x => x.id === ME.mid); }
function combat() { return S?.game?.combat || {}; }
function isMyTurn() { const c = combat(); return c.phase === 'running' && c.current === ME.mid; }
function inFight() { return combat().active && combat().order?.some(o => o.mid === ME.mid); }
function canAct() {
    const c = combat();
    if (!c.active || !inFight()) return true;
    if (c.phase !== 'running') return false;
    return isMyTurn() || S.game.settings?.enforce_turns === false;
}

function notifications() {
    const c = combat();
    const turnKey = c.phase === 'running' ? `${c.round}:${c.current}` : c.phase;
    if (turnKey !== lastTurnKey) {
        if (c.phase === 'running' && c.current === ME.mid && lastTurnKey) {
            banner(t('pl.your_turn'));
            buzz([180, 90, 180]);
            beep(660, 0.12); setTimeout(() => beep(880, 0.16), 140);
        }
        if (c.current !== ME.mid && mode === 'move' && !path.length) setMode('look');
        lastTurnKey = turnKey;
    }
    const reqIds = (S.game.requests || []).map(r => r.id).join(',');
    if (reqIds && reqIds !== lastReqIds) { buzz([120]); beep(520, 0.1); }
    lastReqIds = reqIds;
    const newest = S.game.log?.length ? S.game.log[S.game.log.length - 1].id : 0;
    if (newest > lastLogId) {
        if (tab !== 'log' && lastLogId) $('log-dot').hidden = false;
        lastLogId = newest;
    }
}

// ================================================================ render (everything but the map loop)
function render() {
    if (!S || $('app').hidden) return;
    const m = me(), tok = myToken();
    $('me-name').textContent = m.name;
    $('me-dot').style.background = `rgb(${m.color.join(',')})`;
    const pct = m.max_hp ? Math.max(0, Math.min(1, m.hp / m.max_hp)) : 0;
    $('hpfill').style.width = `${pct * 100}%`;
    $('hpfill').classList.toggle('low', pct <= 0.5);
    $('hptemp').style.width = m.temp_hp ? `${Math.min(40, m.temp_hp / Math.max(1, m.max_hp) * 100)}%` : '0';
    $('hptext').textContent = `${m.hp}/${m.max_hp}${m.temp_hp ? ` +${m.temp_hp}` : ''} ${t('g.hp')}`;
    $('ac-badge').textContent = m.ac;
    renderTurnbar();
    if (tab === 'actions' || isWide()) renderActions();
    if (tab === 'sheet') {
        const key = JSON.stringify({ ...me(), budget: null, options: null });
        if (key !== lastSheetKey) { lastSheetKey = key; renderSheet(); }
    }
    if (tab === 'log') renderLog();
    if (tab === 'dice') renderDice();
    renderMapSheet();
    driveModals();
    dirty = true;
    void tok;
}

function renderTurnbar() {
    const c = combat(), bar = $('turnbar');
    let text, cls = '';
    if (!c.active) { text = t('pl.explore'); cls = 'idle'; }
    else if (c.phase === 'initiative') {
        const waiting = c.order.filter(o => o.init == null).map(o => o.name);
        text = waiting.length ? t('pl.waiting_init', { names: waiting.join(', ') }) : t('pl.init_phase');
    } else if (c.current === ME.mid) { text = `${t('pl.your_turn')} · ${t('g.round', { n: c.round })}`; cls = 'mine'; }
    else {
        const cur = c.order.find(o => o.mid === c.current);
        text = `${t('pl.turn_of', { name: cur?.name || '?' })} · ${t('g.round', { n: c.round })}`;
    }
    bar.className = 'turnbar ' + cls;
    $('turn-text').textContent = text;
    const b = me().budget;
    $('turn-move').textContent = isMyTurn() && b ? `⇢ ${fmtDist(b.left)}` : '';
}

// ================================================================ tabs
function isWide() { return window.matchMedia('(min-width: 900px)').matches; }
function selectTab(name) {
    if (isWide() && name === 'map') name = 'actions';
    tab = name;
    document.querySelectorAll('.tabbar button').forEach(b => b.setAttribute('aria-selected', String(b.dataset.tab === name)));
    document.querySelectorAll('.pane').forEach(p => { p.hidden = p.dataset.pane !== name && !(isWide() && p.dataset.pane === 'map'); });
    if (name === 'log') { $('log-dot').hidden = true; }
    lastSheetKey = '';
    if (name === 'map' || isWide()) layoutMap();
    render();
}
document.querySelectorAll('.tabbar button').forEach(b => b.onclick = () => selectTab(b.dataset.tab));
window.addEventListener('resize', () => { selectTab(tab); });

// ================================================================ map
const canvas = $('map');
const ctx = canvas.getContext('2d');
let W = 0, H = 0, DPR = 1;
const cam = { s: 1, x: 0, y: 0 };
let dirty = true;

function grid() {
    const g = S?.grid || { cols: 24, rows: 16, cw: 50, ch: 50 };
    return { ...g, w: g.cols * g.cw, h: g.rows * g.ch };
}
function layoutMap() {
    const r = canvas.getBoundingClientRect();
    if (!r.width) return;
    DPR = Math.min(2.5, window.devicePixelRatio || 1);
    W = r.width; H = r.height;
    canvas.width = Math.round(W * DPR); canvas.height = Math.round(H * DPR);
    dirty = true;
}
function fitMap() {
    const g = grid();
    cam.s = Math.min(W / g.w, H / g.h) * 0.96;
    cam.x = (W - g.w * cam.s) / 2; cam.y = (H - g.h * cam.s) / 2;
    dirty = true;
}
function focusMe(zoom) {
    const tok = myToken(), g = grid();
    if (!tok || !W) { fitMap(); return; }
    if (zoom) cam.s = Math.max(Math.min(W / g.w, H / g.h), Math.min(W, H) / (9 * g.cw));
    cam.x = W / 2 - tok.x * cam.s; cam.y = H / 2 - tok.y * cam.s;
    clampCam();
    dirty = true;
}
function clampCam() {
    const g = grid(), m = 80;
    cam.x = Math.min(W - m, Math.max(m - g.w * cam.s, cam.x));
    cam.y = Math.min(H - m, Math.max(m - g.h * cam.s, cam.y));
}
const sx = x => cam.x + x * cam.s, sy = y => cam.y + y * cam.s;
const wx = px => (px - cam.x) / cam.s, wy = py => (py - cam.y) / cam.s;

function footprint(size) { return Math.max(1, Math.round(size || 1)); }
function snapAxis(v, cell, cells, n) {
    const c = n % 2 ? (Math.floor(v / cell) + 0.5) * cell : Math.round(v / cell) * cell;
    const half = n * cell / 2;
    return Math.max(half, Math.min(cells * cell - half, c));
}
function snapFor(x, y, size) {
    const g = grid(), n = footprint(size);
    return { x: snapAxis(x, g.cw, g.cols, n), y: snapAxis(y, g.ch, g.rows, n) };
}

function mediaImg(src) {
    if (!imgCache[src]) { const im = new Image(); im.onload = () => { dirty = true; }; im.src = src; imgCache[src] = im; }
    return imgCache[src];
}

let lastDraw = 0;
function frame(now) {
    // redraw on change; the turn ring pulses at ~20 fps to spare phone batteries
    const pulse = S && combat().phase === 'running';
    if (dirty || (pulse && now - lastDraw > 50)) { draw(now); dirty = false; lastDraw = now; }
    requestAnimationFrame(frame);
}

function draw(now) {
    if (!S || !W) return;
    const g = grid();
    ctx.setTransform(DPR, 0, 0, DPR, 0, 0);
    ctx.fillStyle = '#0d1813';
    ctx.fillRect(0, 0, W, H);
    // table
    ctx.fillStyle = '#1d3a2d';
    ctx.fillRect(sx(0), sy(0), g.w * cam.s, g.h * cam.s);
    if (S.background) {
        const bg = mediaImg('/api/background');
        if (bg.complete && bg.naturalWidth) ctx.drawImage(bg, sx(0), sy(0), g.w * cam.s, g.h * cam.s);
    }
    for (const im of [...(S.images || [])].sort((a, b) => (a.z || 0) - (b.z || 0))) {
        const el = mediaImg('/api/media/' + encodeURIComponent(im.file));
        if (!(el.complete && el.naturalWidth)) continue;
        const cx = sx(im.x * g.w), cy = sy(im.y * g.h);
        const iw = im.w * g.w * (im.scale || 1) * cam.s, ih = im.h * g.h * (im.scale || 1) * cam.s;
        ctx.save();
        ctx.globalAlpha = im.op ?? 1;
        ctx.translate(cx, cy);
        ctx.rotate((im.rot || 0) * Math.PI / 180);
        ctx.drawImage(el, -iw / 2, -ih / 2, iw, ih);
        ctx.restore();
    }
    // grid
    ctx.lineWidth = 1;
    for (let c = 0; c <= g.cols; c++) {
        ctx.strokeStyle = c % 5 ? 'rgba(236,227,204,0.07)' : 'rgba(236,227,204,0.16)';
        ctx.beginPath(); ctx.moveTo(sx(c * g.cw) + 0.5, sy(0)); ctx.lineTo(sx(c * g.cw) + 0.5, sy(g.h)); ctx.stroke();
    }
    for (let r = 0; r <= g.rows; r++) {
        ctx.strokeStyle = r % 5 ? 'rgba(236,227,204,0.07)' : 'rgba(236,227,204,0.16)';
        ctx.beginPath(); ctx.moveTo(sx(0), sy(r * g.ch) + 0.5); ctx.lineTo(sx(g.w), sy(r * g.ch) + 0.5); ctx.stroke();
    }
    const vr = S.visible_region;
    if (vr) {
        ctx.save();
        ctx.fillStyle = 'rgba(6,12,10,0.45)';
        ctx.beginPath();
        ctx.rect(sx(0), sy(0), g.w * cam.s, g.h * cam.s);
        ctx.rect(sx(vr.c0 * g.cw), sy(vr.r0 * g.ch), (vr.c1 - vr.c0) * g.cw * cam.s, (vr.r1 - vr.r0) * g.ch * cam.s);
        ctx.fill('evenodd');
        ctx.restore();
    }
    drawPlans();
    if (mode === 'aim' && aim) drawAim(now);
    if (mode === 'move' || path.length) drawPath();
    drawTokens(now);
}

function tokenRadius(tok) { return footprint(tok.size) * grid().cw * cam.s / 2 * (tok.size < 1 ? 0.62 : 0.86); }
function rgba(c, a) { return `rgba(${c[0]},${c[1]},${c[2]},${a})`; }

function drawTokens(now) {
    const c = combat();
    const targets = new Set(aim?.preview || aim?.targets || []);
    for (const tok of [...S.tokens].sort((a, b) => (a.id === ME.mid) - (b.id === ME.mid))) {
        const x = sx(tok.x), y = sy(tok.y), r = tokenRadius(tok);
        const dead = tok.hp_state === 'dead';
        ctx.save();
        if (c.phase === 'running' && c.current === tok.id) {
            const p = 0.5 + 0.5 * Math.sin(now / 260);
            ctx.beginPath(); ctx.arc(x, y, r + 5 + p * 4, 0, Math.PI * 2);
            ctx.strokeStyle = `rgba(212,169,79,${0.55 + 0.4 * p})`; ctx.lineWidth = 3; ctx.stroke();
        }
        if (targets.has(tok.id)) {
            ctx.beginPath(); ctx.arc(x, y, r + 4, 0, Math.PI * 2);
            ctx.strokeStyle = '#ff6a4d'; ctx.lineWidth = 3; ctx.setLineDash([5, 3]); ctx.stroke(); ctx.setLineDash([]);
        }
        ctx.beginPath(); ctx.arc(x, y, r, 0, Math.PI * 2);
        ctx.fillStyle = dead ? '#3a3a3a' : rgba(tok.color, 1);
        ctx.fill();
        ctx.lineWidth = tok.id === ME.mid ? 3 : 2;
        ctx.strokeStyle = tok.id === ME.mid ? '#f3d488' : (tok.type === 'enemy' ? '#e0513a' : 'rgba(255,255,255,0.75)');
        ctx.stroke();
        // facing notch
        const th = (tok.theta || 0) * Math.PI / 180;
        ctx.beginPath(); ctx.arc(x + Math.cos(th) * r * 0.78, y + Math.sin(th) * r * 0.78, Math.max(2, r * 0.12), 0, Math.PI * 2);
        ctx.fillStyle = 'rgba(255,255,255,0.8)'; ctx.fill();
        // HP ring: exact for allies, state for enemies
        if (tok.max_hp) {
            const f = Math.max(0, tok.hp / tok.max_hp);
            ctx.beginPath(); ctx.arc(x, y, r + 2.5, -Math.PI / 2, -Math.PI / 2 + f * Math.PI * 2);
            ctx.strokeStyle = f > 0.5 ? '#7fc98f' : (f > 0 ? '#e7b84a' : '#e0513a'); ctx.lineWidth = 2.5; ctx.stroke();
        } else if (tok.hp_state === 'bloodied') {
            ctx.beginPath(); ctx.arc(x, y, r + 2.5, 0, Math.PI * 2);
            ctx.strokeStyle = '#e0513a'; ctx.setLineDash([4, 3]); ctx.lineWidth = 2; ctx.stroke(); ctx.setLineDash([]);
        }
        const fs = Math.max(9, Math.min(18, r * 0.8));
        ctx.font = `700 ${fs}px system-ui, sans-serif`;
        ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
        ctx.fillStyle = dead ? '#bbb' : (lum(tok.color) > 150 ? '#111' : '#fff');
        ctx.fillText(dead ? '✕' : initials(tok.name), x, y + 1);
        if (r > 14 || tok.id === ME.mid) {
            ctx.font = `600 ${Math.max(10, Math.min(13, r * 0.5))}px system-ui, sans-serif`;
            ctx.fillStyle = 'rgba(236,227,204,0.92)';
            ctx.strokeStyle = 'rgba(0,0,0,0.7)'; ctx.lineWidth = 3;
            ctx.strokeText(tok.name, x, y + r + 11); ctx.fillText(tok.name, x, y + r + 11);
        }
        if (tok.conditions?.length) {
            tok.conditions.filter(k => k !== 'dead').slice(0, 5).forEach((k, i) => {
                ctx.beginPath(); ctx.arc(x - r * 0.7 + i * 7, y - r * 0.85, 3.2, 0, Math.PI * 2);
                ctx.fillStyle = '#c99be8'; ctx.fill();
            });
        }
        ctx.restore();
    }
}
function initials(name) { return (name || '?').split(/\s+/).map(w => w[0]).join('').slice(0, 2).toUpperCase(); }
function lum(c) { return 0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2]; }

function pathSteps(pts) {
    const g = grid();
    let n = 0;
    for (let i = 1; i < pts.length; i++) {
        n += Math.max(Math.round(Math.abs(pts[i].x - pts[i - 1].x) / g.cw), Math.round(Math.abs(pts[i].y - pts[i - 1].y) / g.ch));
    }
    return n;
}
function drawPath() {
    const tok = myToken();
    if (!tok || !path.length) return;
    const pts = [{ x: tok.x, y: tok.y }, ...path];
    const b = me().budget, steps = pathSteps(pts);
    const over = b && inFight() && steps > b.left;
    ctx.save();
    ctx.strokeStyle = over ? '#e0513a' : (canMoveNow() ? '#f3d488' : '#69c6cf');
    ctx.lineWidth = 3; ctx.setLineDash(canMoveNow() ? [] : [7, 5]);
    ctx.beginPath();
    pts.forEach((p, i) => i ? ctx.lineTo(sx(p.x), sy(p.y)) : ctx.moveTo(sx(p.x), sy(p.y)));
    ctx.stroke(); ctx.setLineDash([]);
    for (const p of path) { ctx.beginPath(); ctx.arc(sx(p.x), sy(p.y), 3.5, 0, Math.PI * 2); ctx.fillStyle = ctx.strokeStyle; ctx.fill(); }
    const end = pts[pts.length - 1];
    ctx.globalAlpha = 0.45;
    ctx.beginPath(); ctx.arc(sx(end.x), sy(end.y), tokenRadius(tok), 0, Math.PI * 2);
    ctx.fillStyle = rgba(tok.color, 1); ctx.fill();
    ctx.globalAlpha = 1;
    ctx.font = '700 14px system-ui, sans-serif'; ctx.textAlign = 'center';
    ctx.lineWidth = 4; ctx.strokeStyle = 'rgba(0,0,0,.75)';
    const label = fmtDist(steps);
    ctx.strokeText(label, sx(end.x), sy(end.y) - tokenRadius(tok) - 8);
    ctx.fillStyle = over ? '#ff8a73' : '#fff';
    ctx.fillText(label, sx(end.x), sy(end.y) - tokenRadius(tok) - 8);
    ctx.restore();
}

function drawPlans() {
    for (const [mid, plan] of Object.entries(S.game.plans || {})) {
        if (+mid === ME.mid) continue;
        const tok = S.tokens.find(x => x.id === +mid);
        if (!tok) continue;
        ctx.save();
        ctx.strokeStyle = rgba(tok.color, 0.9); ctx.fillStyle = rgba(tok.color, 0.16);
        ctx.lineWidth = 2; ctx.setLineDash([6, 5]);
        if (plan.kind === 'move' && plan.path?.length) {
            ctx.beginPath(); ctx.moveTo(sx(tok.x), sy(tok.y));
            for (const p of plan.path) ctx.lineTo(sx(p[0]), sy(p[1]));
            ctx.stroke();
        } else if (plan.kind === 'aim' && plan.shape) {
            shapePath(plan.shape); ctx.fill(); ctx.stroke();
        }
        ctx.restore();
    }
}

// ---------------------------------------------------------------- areas (shared geometry: rules_geo.js)
const spellRangeSq = spellRangeSquares;
function casterCtx() { const m = me(); return { spell_dc: m.spell_dc, spell_attack: m.spell_attack, level: m.level }; }
function optRange(o) {
    const a = o.auto || {};
    if (o.kind === 'spell') { const r = spellRangeSq(o); return { normal: r, long: null }; }
    if (a.attack?.range_sq) return { normal: a.attack.range_sq[0], long: a.attack.range_sq[1], reach: a.attack.reach_sq };
    if (a.attack) return { normal: a.attack.reach_sq || 1, long: null };
    return { normal: null, long: null };
}
function areaShape(area, origin, originSize, pt, selfRange) {
    return RulesGeo.areaShape(area, origin, originSize, pt, selfRange, grid().cw);
}
function tokenInShape(sh, tok) { return RulesGeo.creatureInShape(sh, tok.x, tok.y, tok.size, grid().cw); }
function shapePath(s) { RulesGeo.tracePath(ctx, s, sx, sy, cam.s); }
function currentAimShape() {
    if (!aim?.opt?.auto?.area) return null;
    const tok = myToken();
    if (!tok) return null;
    const selfRange = aim.opt.kind !== 'spell' || spellRangeSq(aim.opt) === 0;
    return areaShape(aim.opt.auto.area, { x: tok.x, y: tok.y }, tok.size, aim.point, selfRange);
}
function drawAim() {
    const tok = myToken();
    if (!tok) return;
    const rng = optRange(aim.opt), g = grid();
    const rad = n => (n + footprint(tok.size) / 2) * g.cw * cam.s;
    ctx.save();
    if (rng.normal) {
        ctx.setLineDash([8, 6]); ctx.lineWidth = 2; ctx.strokeStyle = 'rgba(105,198,207,0.9)';
        ctx.beginPath(); ctx.arc(sx(tok.x), sy(tok.y), rad(rng.normal), 0, Math.PI * 2); ctx.stroke();
        if (rng.long) {
            ctx.strokeStyle = 'rgba(105,198,207,0.4)';
            ctx.beginPath(); ctx.arc(sx(tok.x), sy(tok.y), rad(rng.long), 0, Math.PI * 2); ctx.stroke();
        }
        ctx.setLineDash([]);
    }
    const sh = currentAimShape();
    if (sh) {
        shapePath(sh);
        ctx.fillStyle = 'rgba(224,81,58,0.24)'; ctx.fill();
        ctx.strokeStyle = 'rgba(255,140,110,0.95)'; ctx.lineWidth = 2; ctx.stroke();
    }
    if (aim.point && !sh) {
        ctx.beginPath(); ctx.arc(sx(aim.point.x), sy(aim.point.y), 6, 0, Math.PI * 2);
        ctx.fillStyle = '#ff6a4d'; ctx.fill();
    }
    ctx.restore();
}

// ---------------------------------------------------------------- touch: pan, pinch, tap, drag
const pointers = new Map();
let gesture = null;
canvas.addEventListener('pointerdown', e => {
    canvas.setPointerCapture(e.pointerId);
    pointers.set(e.pointerId, { x: e.offsetX, y: e.offsetY });
    if (pointers.size === 2) { gesture = pinchStart(); return; }
    const w = { x: wx(e.offsetX), y: wy(e.offsetY) };
    const onMe = hitToken(w)?.id === ME.mid;
    const end = path.length ? path[path.length - 1] : null;
    const onPathEnd = end && Math.hypot(end.x - w.x, end.y - w.y) < grid().cw * 0.7;
    if (mode === 'move' && (onMe || onPathEnd)) gesture = { kind: 'path', x0: e.offsetX, y0: e.offsetY, moved: true };
    else if (mode === 'aim' && aim?.opt?.auto?.area) { gesture = { kind: 'aim', x0: e.offsetX, y0: e.offsetY }; setAimPoint(w); }
    else gesture = { kind: 'pan', x0: e.offsetX, y0: e.offsetY, cx: cam.x, cy: cam.y, t: performance.now(), moved: false };
});
canvas.addEventListener('pointermove', e => {
    if (!pointers.has(e.pointerId)) { hoverPop(e); return; }
    pointers.set(e.pointerId, { x: e.offsetX, y: e.offsetY });
    if (gesture?.kind === 'pinch' && pointers.size >= 2) { pinchMove(); return; }
    if (!gesture) return;
    const w = { x: wx(e.offsetX), y: wy(e.offsetY) };
    if (gesture.kind === 'path') extendPath(w);
    else if (gesture.kind === 'aim') setAimPoint(w);
    else if (gesture.kind === 'pan') {
        const dx = e.offsetX - gesture.x0, dy = e.offsetY - gesture.y0;
        if (Math.hypot(dx, dy) > 6) gesture.moved = true;
        if (gesture.moved) { cam.x = gesture.cx + dx; cam.y = gesture.cy + dy; clampCam(); dirty = true; }
    }
});
function endPointer(e) {
    const g = gesture;
    pointers.delete(e.pointerId);
    if (g?.kind === 'pinch') { if (pointers.size < 2) gesture = null; return; }
    gesture = null;
    if (g?.kind === 'pan' && !g.moved) tap({ x: wx(e.offsetX), y: wy(e.offsetY) });
    if (g?.kind === 'aim') renderMapSheet();
}
canvas.addEventListener('pointerup', endPointer);
canvas.addEventListener('pointercancel', e => { pointers.delete(e.pointerId); gesture = null; });
canvas.addEventListener('wheel', e => {
    e.preventDefault();
    zoomAt(e.offsetX, e.offsetY, Math.exp(-e.deltaY * 0.0015));
}, { passive: false });

function pinchStart() {
    const [a, b] = [...pointers.values()];
    return { kind: 'pinch', d0: Math.hypot(a.x - b.x, a.y - b.y), s0: cam.s, mx: (a.x + b.x) / 2, my: (a.y + b.y) / 2,
        wx: wx((a.x + b.x) / 2), wy: wy((a.y + b.y) / 2) };
}
function pinchMove() {
    const [a, b] = [...pointers.values()];
    const g = grid(), minS = Math.min(W / g.w, H / g.h) * 0.6, maxS = Math.min(W, H) / (2.5 * g.cw);
    cam.s = Math.max(minS, Math.min(maxS, gesture.s0 * Math.hypot(a.x - b.x, a.y - b.y) / Math.max(1, gesture.d0)));
    const mx = (a.x + b.x) / 2, my = (a.y + b.y) / 2;
    cam.x = mx - gesture.wx * cam.s; cam.y = my - gesture.wy * cam.s;
    clampCam(); dirty = true;
}
function zoomAt(px, py, f) {
    const g = grid(), minS = Math.min(W / g.w, H / g.h) * 0.6, maxS = Math.min(W, H) / (2.5 * g.cw);
    const x = wx(px), y = wy(py);
    cam.s = Math.max(minS, Math.min(maxS, cam.s * f));
    cam.x = px - x * cam.s; cam.y = py - y * cam.s;
    clampCam(); dirty = true;
}
function hitToken(w) {
    let best = null, bd = Infinity;
    for (const tok of S?.tokens || []) {
        const d = Math.hypot(tok.x - w.x, tok.y - w.y);
        const r = footprint(tok.size) * grid().cw / 2;
        if (d <= Math.max(r, grid().cw * 0.55) && d < bd) { best = tok; bd = d; }
    }
    return best;
}
let popTimer = null;
function showTokenPop(tok) {
    const el = $('token-pop');
    const hp = tok.max_hp ? `${tok.hp}/${tok.max_hp} ${t('g.hp')}` : t('g.hp.' + tok.hp_state);
    const ac = tok.ac != null ? ` · ${t('g.ac')} ${tok.ac}` : '';
    const conds = (tok.conditions || []).map(c => t('cond.' + c)).join(', ');
    const tk = myToken();
    const dist = tk && tok.id !== ME.mid ? ` · ${fmtDist(distSq(tk, tok))}` : '';
    el.innerHTML = `<b>${esc(tok.name)}</b><br>${esc(hp)}${ac}${dist}${conds ? '<br>' + esc(conds) : ''}`;
    el.hidden = false;
    clearTimeout(popTimer);
    popTimer = setTimeout(() => { el.hidden = true; }, 2600);
}
function hoverPop(e) {
    if (e.pointerType !== 'mouse' || !S) return;
    const tok = hitToken({ x: wx(e.offsetX), y: wy(e.offsetY) });
    if (tok) showTokenPop(tok);
}
function distSq(a, b) { return RulesGeo.distSq(a.x, a.y, a.size, b.x, b.y, b.size, grid().cw); }

function tap(w) {
    const tok = hitToken(w);
    if (mode === 'move') { extendPath(w); return; }
    if (mode === 'aim' && aim) {
        if (aim.opt.auto?.area) { setAimPoint(w); renderMapSheet(); return; }
        if (tok) {
            const i = aim.targets.indexOf(tok.id);
            if (i >= 0) aim.targets.splice(i, 1);
            else if (aim.opt.kind === 'spell' || aim.opt.auto?.darts) aim.targets.push(tok.id);
            else aim.targets = [tok.id];
            renderMapSheet(); dirty = true;
        }
        return;
    }
    if (tok) showTokenPop(tok);
}

// ---------------------------------------------------------------- moving
function canMoveNow() {
    const c = combat();
    if (!c.active) return S.game.settings?.free_move !== false;
    if (!inFight()) return true;
    return c.phase === 'running' && (isMyTurn() || S.game.settings?.enforce_turns === false);
}
function extendPath(w) {
    const tok = myToken();
    if (!tok) return;
    const target = snapFor(w.x, w.y, tok.size);
    const start = snapFor(tok.x, tok.y, tok.size);
    const last = path.length ? path[path.length - 1] : start;
    const g = grid();
    if (Math.abs(last.x - target.x) < 1 && Math.abs(last.y - target.y) < 1) return;
    // step one square at a time (diagonal first), so the route is visible and counted exactly
    let px = last.x, py = last.y;
    let guard = 0;
    while ((Math.abs(px - target.x) > 1 || Math.abs(py - target.y) > 1) && guard++ < 60) {
        px += Math.sign(target.x - px) * (Math.abs(target.x - px) > 1 ? g.cw : 0);
        py += Math.sign(target.y - py) * (Math.abs(target.y - py) > 1 ? g.ch : 0);
        const back = path.length >= 2 && Math.abs(path[path.length - 2].x - px) < 1 && Math.abs(path[path.length - 2].y - py) < 1;
        if (back) path.pop();                       // dragging back over the path shortens it
        else if (path.length === 1 && Math.abs(start.x - px) < 1 && Math.abs(start.y - py) < 1) path.pop();
        else path.push({ x: px, y: py });
    }
    dirty = true;
    renderMapSheet();
}
async function confirmMove() {
    if (!path.length) return;
    try {
        await api('/api/play/move', { path: path.map(p => [p.x, p.y]) });
        path = [];
        setMode('look');
    } catch (_) { /* toast shown */ }
}
async function sharePlan() {
    let plan = null;
    if (mode === 'move' && path.length) plan = { kind: 'move', path: path.map(p => [p.x, p.y]) };
    else if (mode === 'aim' && aim) plan = { kind: 'aim', option: aim.opt.name, shape: currentAimShape(), targets: aim.targets };
    await api('/api/play/plan', { plan });
    toast(t(plan ? 'pl.plan_shared' : 'pl.plan_cleared'), true);
}

// ---------------------------------------------------------------- aiming
function startAim(opt) {
    aim = { opt, point: null, targets: [], slot: opt.level || null, versatile: false, preview: [] };
    setMode('aim');
    if (!isWide()) selectTab('map');
    const tok = myToken();
    if (opt.auto?.area?.shape === 'emanation' || (opt.kind === 'spell' && spellRangeSq(opt) === 0 &&
        ['sphere', 'cylinder'].includes(opt.auto?.area?.shape))) refreshAimTargets();
    if (tok) focusMe(false);
    renderMapSheet();
}
function setAimPoint(w) {
    aim.point = w;
    refreshAimTargets();
    dirty = true;
}
function refreshAimTargets() {
    const sh = currentAimShape();
    if (!sh) { aim.preview = aim.targets; return; }
    const selfArea = aim.opt.auto.area.shape;
    aim.preview = S.tokens.filter(tk => tk.hp_state !== 'dead' && tokenInShape(sh, tk) &&
        !(tk.id === ME.mid && (sh.type !== 'circle' || selfArea === 'emanation'))).map(tk => tk.id);
    renderMapSheet();
}
function setMode(m) {
    mode = m;
    if (m !== 'aim') aim = null;
    if (m !== 'move') path = [];
    dirty = true;
    renderMapSheet();
}

function slotChoices(opt) {
    if (!opt.level) return [];
    const slots = me().slots || [], used = me().slots_used || [];
    const out = [];
    for (let lv = opt.level; lv <= 9; lv++) if ((slots[lv - 1] || 0) - (used[lv - 1] || 0) > 0) out.push(lv);
    return out;
}

function renderMapSheet() {
    const el = $('map-sheet');
    if (!S) return;
    if (mode === 'move') {
        const tok = myToken();
        const steps = tok ? pathSteps([{ x: tok.x, y: tok.y }, ...path]) : 0;
        const b = me().budget, can = canMoveNow();
        const over = b && inFight() && steps > b.left;
        el.innerHTML = `<h3>${t(can ? 'pl.move' : 'pl.plan_move')}</h3>
            <div class="sum">${path.length ? t('pl.path', { d: fmtDist(steps) }) : t('pl.move_hint')}
            ${b && inFight() ? ` · ${t('pl.left', { d: fmtDist(Math.max(0, b.left - steps)) })}` : ''}
            ${over ? `<br><b style="color:#ff8a73">${t('pl.over')}</b>` : ''}${can ? '' : `<br>${t('pl.plan_hint')}`}</div>
            <div class="row">
                ${can ? `<button class="btn primary" id="ms-go" ${!path.length || over ? 'disabled' : ''}>${t('pl.confirm_move')}</button>`
                      : `<button class="btn" id="ms-share" ${!path.length ? 'disabled' : ''}>${t('pl.share_plan')}</button>`}
                <button class="btn" id="ms-undo" ${!path.length ? 'disabled' : ''}>${t('pl.undo')}</button>
                <button class="btn ghost" id="ms-cancel">${t('pl.cancel')}</button>
            </div>`;
        el.hidden = false;
        $('ms-go')?.addEventListener('click', confirmMove);
        $('ms-share')?.addEventListener('click', sharePlan);
        $('ms-undo').onclick = () => { path.pop(); dirty = true; renderMapSheet(); };
        $('ms-cancel').onclick = () => setMode('look');
        return;
    }
    if (mode === 'aim' && aim) {
        const o = aim.opt, a = o.auto || {};
        const ids = a.area ? (aim.preview || []) : aim.targets;
        const names = ids.map(id => S.tokens.find(x => x.id === id)).filter(Boolean)
            .map(tk => `<span class="chip ${tk.type === 'enemy' ? 'enemy' : ''}">${esc(tk.name)}${tk.id !== ME.mid ? ' · ' + fmtDist(distSq(myToken(), tk)) : ''}</span>`).join('');
        const slots = slotChoices(o);
        const can = canAct();
        const noSlot = o.level > 0 && !slots.length && me().class_id;
        const ready = ids.length || (a.area && aim.point) || (!a.attack && !a.save && !a.area && !a.auto_hit);
        el.innerHTML = `<h3>${esc(nm(o.name))}</h3>
            <div class="sum">${esc(optionSummary(o, fmtDist, casterCtx()))}</div>
            <div class="sum">${a.area ? t('pl.drag_aim') : t('pl.tap_targets')}</div>
            <div class="targets">${names || `<span class="chip">${t('pl.nobody')}</span>`}</div>
            ${o.level > 0 ? `<div class="sum">${t('pl.slot')}</div><div class="seg" id="ms-slots">${slots.map(lv =>
                `<button aria-pressed="${aim.slot === lv}" data-lv="${lv}">${lv}°</button>`).join('') ||
                `<span class="chip warn">${t('pl.no_slots')}</span>`}</div>` : ''}
            ${a.versatile ? `<label class="row"><input type="checkbox" id="ms-vers" ${aim.versatile ? 'checked' : ''}> ${t('pl.versatile', { dice: a.versatile })}</label>` : ''}
            ${!can ? `<p class="hint">${t('pl.plan_hint')}</p>` : ''}
            <div class="row">
                ${can ? `<button class="btn primary" id="ms-real" ${!ready || noSlot ? 'disabled' : ''}>${t('pl.real_dice')}</button>
                         <button class="btn" id="ms-digital" ${!ready || noSlot ? 'disabled' : ''}>${t('pl.digital_dice')}</button>`
                      : `<button class="btn" id="ms-share">${t('pl.share_plan')}</button>`}
                <button class="btn ghost" id="ms-cancel">${t('pl.cancel')}</button>
            </div>`;
        el.hidden = false;
        el.querySelectorAll('#ms-slots button').forEach(b => b.onclick = () => { aim.slot = +b.dataset.lv; renderMapSheet(); });
        $('ms-vers')?.addEventListener('change', e => { aim.versatile = e.target.checked; });
        $('ms-real')?.addEventListener('click', () => execute('manual'));
        $('ms-digital')?.addEventListener('click', () => execute('auto'));
        $('ms-share')?.addEventListener('click', sharePlan);
        $('ms-cancel').onclick = () => setMode('look');
        return;
    }
    // quick bar
    const c = combat();
    const mine = isMyTurn();
    const plan = S.game.plans?.[ME.mid];
    el.innerHTML = `<div class="row">
        <button class="btn ${mine || !c.active ? 'primary' : ''}" id="qb-move">${t(canMoveNow() ? 'pl.move' : 'pl.plan_move')}</button>
        ${mine ? `<button class="btn" id="qb-dash" ${c.order.find(o => o.mid === ME.mid)?.action ? 'disabled' : ''}>${t('pl.dash')}</button>
                  <button class="btn danger" id="qb-end">${t('pl.end_turn')}</button>` : ''}
        ${plan ? `<button class="btn ghost" id="qb-unplan">${t('pl.clear_plan')}</button>` : ''}
        </div>`;
    el.hidden = false;
    $('qb-move').onclick = () => { setMode('move'); focusMe(false); };
    $('qb-dash')?.addEventListener('click', () => api('/api/play/dash').catch(() => {}));
    $('qb-end')?.addEventListener('click', endTurn);
    $('qb-unplan')?.addEventListener('click', () => api('/api/play/plan', { plan: null }).catch(() => {}));
}

async function endTurn() {
    if (!confirm(t('pl.end_turn_q'))) return;
    await api('/api/play/end_turn').catch(() => {});
}

async function execute(source) {
    const o = aim.opt, a = o.auto || {};
    const body = { option_id: o.id, source, versatile: aim.versatile };
    if (a.area) {
        if (aim.point) body.aim = { x_mm: aim.point.x, y_mm: aim.point.y };
    } else body.targets = aim.targets;
    if (o.level > 0) body.slot_level = aim.slot || o.level;
    try {
        const j = await api('/api/play/act', body);
        activeRes = j.result.id;
        setMode('look');
        driveModals();
    } catch (_) { /* toast shown */ }
}

// ================================================================ modals: requests, dice entry, results
function openModal(kind, title, html) {
    modalKind = kind;
    $('modal-title').textContent = title;
    $('modal-body').innerHTML = html;
    $('modal').hidden = false;
}
function closeModal() { modalKind = null; $('modal').hidden = true; }

function driveModals() {
    if (!S) return;
    const req = (S.game.requests || []).find(r => r.mid === ME.mid);
    if (req) { if (modalKind !== 'req:' + req.id) showRequest(req); return; }
    if (modalKind?.startsWith('req:')) closeModal();
    const res = activeRes && (S.game.resolutions || []).find(r => r.id === activeRes);
    if (res) {
        const key = `res:${res.id}:${res.stage}`;
        if (modalKind === key && res.stage !== 'saves') return;
        if (res.stage === 'attack' && res.source === 'manual') showAttackEntry(res);
        else if (res.stage === 'damage' && res.source === 'manual' && !res.damage_manual && !res.damage_auto) showDamageEntry(res);
        else if (res.stage === 'saves') showWaitingSaves(res);
        else if (res.stage === 'done' && !shownResultFor.has(res.id)) { shownResultFor.add(res.id); showResult(res); }
        return;
    }
    if (activeRes && !(S.game.resolutions || []).some(r => r.id === activeRes)) activeRes = null;
}

function d20Picker(onPick) {
    return `<div class="d20-grid">${Array.from({ length: 20 }, (_, i) => i + 1)
        .map(n => `<button data-n="${n}" class="${n === 1 ? 'nat1' : n === 20 ? 'nat20' : ''}">${n}</button>`).join('')}</div>`;
}

function showRequest(req) {
    const m = me();
    let title, sub = '', bonus = 0, hint = '';
    if (req.kind === 'initiative') { title = t('req.initiative'); bonus = m.initiative; }
    else if (req.kind === 'save') { title = t('req.save', { ab: abName(req.ability) }); bonus = m.saves[req.ability]; }
    else if (req.kind === 'concentration') { title = t('req.concentration'); bonus = m.saves.con; hint = t('req.conc_hint'); }
    else if (req.kind === 'check') { title = t('req.check', { ab: abName(req.ability) }); bonus = m.mods[req.ability] + (req.extra || 0); }
    else if (req.kind === 'death_save') { title = t('req.death_save'); hint = t('req.death_hint'); }
    if (req.dc != null) sub += t('req.dc', { dc: req.dc }) + ' · ';
    if (req.kind !== 'death_save') sub += t('req.bonus', { b: signed(bonus) });
    const label = req.label && !['initiative', 'death_save', 'concentration'].includes(req.label) ? nm(req.label) : '';
    const modeHint = req.mode === 'advantage' ? t('req.adv') : req.mode === 'disadvantage' ? t('req.dis') : '';
    openModal('req:' + req.id, title, `
        <div class="sub">${esc(sub)}${label ? `<br>${esc(label)}` : ''}</div>
        ${hint ? `<p class="hint">${esc(hint)}</p>` : ''}
        ${modeHint ? `<p class="hint" style="color:var(--warn)">${esc(modeHint)}</p>` : ''}
        <p class="hint">${t('req.pick_die')}</p>
        ${d20Picker()}
        <div class="total-line" id="rq-total"></div>
        <div class="row">
            <button class="btn primary" id="rq-send" disabled>${t('req.send')}</button>
            <button class="btn" id="rq-auto">${t('req.digital')}</button>
        </div>`);
    let nat = null;
    $('modal-body').querySelectorAll('.d20-grid button').forEach(b => b.onclick = () => {
        nat = +b.dataset.n;
        $('modal-body').querySelectorAll('.d20-grid button').forEach(x => x.setAttribute('aria-pressed', String(x === b)));
        $('rq-total').textContent = req.kind === 'death_save' ? '' : t('req.total', { n: nat + bonus });
        $('rq-send').disabled = false;
    });
    const send = async body => {
        try {
            const j = await api('/api/play/answer', { request_id: req.id, ...body });
            const r = j.result;
            closeModal();
            toast(`${title}: ${r.naturals?.length ? r.naturals.join(' / ') + ' → ' : ''}${r.total}`, true);
        } catch (_) { /* toast shown */ }
    };
    $('rq-send').onclick = () => send({ nat });
    $('rq-auto').onclick = () => send({});
}

function showAttackEntry(res) {
    const rows = res.targets.map(tg => {
        const modeHint = tg.mode === 'advantage' ? `<small style="color:var(--warn)">${t('req.adv')}</small>`
            : tg.mode === 'disadvantage' ? `<small style="color:var(--warn)">${t('req.dis')}</small>` : '';
        return `<div class="field"><span>${esc(tg.name)} · ${fmtDist(tg.dist)}</span>${modeHint}
            <input class="numpad-input" inputmode="numeric" pattern="[0-9]*" min="1" max="20" data-mid="${tg.mid}" placeholder="d20"></div>`;
    }).join('');
    openModal(`res:${res.id}:attack`, t('pl.attack_roll'), `
        <div class="sub">${esc(nm(res.name))} · ${t('g.to_hit', { b: signed(res.attack_bonus) })}</div>
        <p class="hint">${t('pl.attack_hint')}</p>${rows}
        <div class="row">
            <button class="btn primary" id="at-send">${t('req.send')}</button>
            <button class="btn" id="at-auto">${t('req.digital')}</button>
            <button class="btn ghost" id="at-cancel">${t('pl.cancel')}</button>
        </div>`);
    $('at-send').onclick = async () => {
        const nats = {};
        for (const inp of $('modal-body').querySelectorAll('input[data-mid]')) {
            const v = parseInt(inp.value, 10);
            if (!(v >= 1 && v <= 20)) { toast(t('err.bad_die')); inp.focus(); return; }
            nats[inp.dataset.mid] = v;
        }
        await api('/api/play/submit', { resolution_id: res.id, attack_nats: nats }).catch(() => {});
    };
    $('at-auto').onclick = () => api('/api/play/submit', { resolution_id: res.id, attack_nats: 'auto' }).catch(() => {});
    $('at-cancel').onclick = () => { api('/api/play/cancel', { resolution_id: res.id }).catch(() => {}); activeRes = null; closeModal(); };
}

function damageDiceText(res, tg) {
    const parts = (res.damage_parts || []).filter(p => !p.conditional || (tg?.mode === 'advantage' && /advantage/i.test(p.conditional)));
    if (res.heal) return res.heal;
    const crit = tg?.crit;
    return parts.map(p => {
        let d = p.dice;
        if (crit) d = d.replace(/(\d*)d(\d+)/g, (_, n, s) => `${(+n || 1) * 2}d${s}`);
        return `${d} ${dmgType(p.type)}`;
    }).join(' + ');
}
function showDamageEntry(res) {
    const hits = res.targets.filter(tg => tg.hit !== false);
    const shared = 'save_dc' in res || res.heal || hits.length <= 1;
    const head = hits.map(tg => `<li class="${tg.crit ? 'crit' : 'hit'}">${esc(tg.name)}: ${tg.crit ? t('pl.res.crit') : (tg.hit ? t('pl.res.hit') : '')}${tg.total != null ? ` (${tg.total})` : ''}</li>`).join('');
    const inputs = shared
        ? `<div class="field"><span>${esc(damageDiceText(res, hits[0]))}</span>
             <input class="numpad-input" inputmode="numeric" pattern="[0-9]*" id="dm-total" placeholder="${t('pl.damage_total')}"></div>`
        : hits.map(tg => `<div class="field"><span>${esc(tg.name)}: ${esc(damageDiceText(res, tg))}</span>
             <input class="numpad-input" inputmode="numeric" pattern="[0-9]*" data-mid="${tg.mid}"></div>`).join('');
    const crit = hits.some(tg => tg.crit);
    openModal(`res:${res.id}:damage`, res.heal ? t('pl.heal_roll') : t('pl.damage_roll'), `
        <div class="sub">${esc(nm(res.name))}</div>
        ${'save_dc' in res ? '' : `<ul class="result-list">${head}</ul>`}
        ${crit ? `<p class="hint" style="color:var(--brass)">${t('pl.crit_hint')}</p>` : ''}
        <p class="hint">${t('pl.damage_hint')}</p>${inputs}
        <div class="row">
            <button class="btn primary" id="dm-send">${t('req.send')}</button>
            <button class="btn" id="dm-auto">${t('req.digital')}</button>
        </div>`);
    $('dm-send').onclick = async () => {
        let damage;
        if (shared) {
            damage = parseInt($('dm-total').value, 10);
            if (!(damage >= 0)) { toast(t('err.need_dice')); return; }
        } else {
            damage = {};
            for (const inp of $('modal-body').querySelectorAll('input[data-mid]')) {
                const v = parseInt(inp.value, 10);
                if (!(v >= 0)) { toast(t('err.need_dice')); return; }
                damage[inp.dataset.mid] = v;
            }
        }
        await api('/api/play/submit', { resolution_id: res.id, damage }).catch(() => {});
    };
    $('dm-auto').onclick = () => api('/api/play/submit', { resolution_id: res.id, damage: 'auto' }).catch(() => {});
}
function showWaitingSaves(res) {
    const waiting = (S.game.requests || []).length ? res.targets.filter(tg => !tg.save).map(tg => tg.name) : [];
    const key = `res:${res.id}:saves:${waiting.join(',')}`;
    if (modalKind === key) return;
    const done = res.targets.filter(tg => tg.save).map(tg => `<li class="${tg.save.success ? 'miss' : 'hit'}">${esc(tg.name)}: ${tg.save.total ?? '—'} ${t(tg.save.success ? 'pl.res.save_ok' : 'pl.res.save_fail')}</li>`).join('');
    openModal(key, nm(res.name), `
        <ul class="result-list">${done}</ul>
        <p class="hint">${t('req.waiting', { names: res.targets.filter(tg => !tg.save).map(tg => tg.name).join(', ') || '…' })}</p>
        <div class="row"><button class="btn ghost" id="ws-close">${t('pl.close')}</button></div>`);
    $('ws-close').onclick = () => { closeModal(); modalKind = key; $('modal').hidden = true; };
}
function showResult(res) {
    const rows = res.targets.map(tg => {
        let cls = 'hit', txt = '';
        if (tg.heal) txt = t('pl.res.heal', { n: tg.heal });
        else {
            if ('save_dc' in res) {
                txt = tg.save ? `${t(tg.save.success ? 'pl.res.save_ok' : 'pl.res.save_fail')}` : '';
                cls = tg.save?.success ? 'miss' : 'hit';
            } else if (tg.hit === false) { txt = t('pl.res.miss') + (tg.total != null ? ` (${tg.total})` : ''); cls = 'miss'; }
            else { txt = (tg.crit ? t('pl.res.crit') : t('pl.res.hit')) + (tg.total != null ? ` (${tg.total})` : ''); cls = tg.crit ? 'crit' : 'hit'; }
            if (tg.final != null) txt += ' · ' + t('pl.res.dmg', { n: tg.final });
        }
        return `<li class="${cls}"><b>${esc(tg.name)}</b> — ${esc(txt)}</li>`;
    }).join('') || `<li>${t('pl.nobody')}</li>`;
    openModal(`res:${res.id}:done`, nm(res.name), `<ul class="result-list">${rows}</ul>
        <div class="row"><button class="btn primary" id="rs-ok">${t('pl.ok')}</button></div>`);
    $('rs-ok').onclick = () => { activeRes = null; closeModal(); driveModals(); };
}

// ================================================================ actions pane
function renderActions() {
    const m = me(), c = combat();
    const mine = c.order?.find(o => o.mid === ME.mid);
    const b = m.budget;
    const opts = m.options || [];
    const bySection = { weapon: [], actions: [], bonus_actions: [], reactions: [], legendary_actions: [] };
    const spells = {};
    for (const o of opts) {
        if (o.kind === 'spell') (spells[o.level] = spells[o.level] || []).push(o);
        else if (o.kind === 'weapon') bySection.weapon.push(o);
        else (bySection[o.section] || bySection.actions).push(o);
    }
    const card = o => {
        const slotsLeft = o.level > 0 ? slotChoices(o).length : 1;
        return `<button class="opt ${slotsLeft ? '' : 'off'}" data-opt="${esc(o.id)}"><b>${esc(nm(o.name))}</b>
            <small>${esc(optionSummary(o, fmtDist, casterCtx())) || '&nbsp;'}</small></button>`;
    };
    let html = '';
    if (inFight() && c.phase === 'running') {
        html += `<div class="econ">
            <span class="${mine?.action ? 'used' : ''}">${t('pl.econ.action')}</span>
            <span class="${mine?.bonus_action ? 'used' : ''}">${t('pl.econ.bonus')}</span>
            <span class="${mine?.reaction ? 'used' : ''}">${t('pl.econ.reaction')}</span>
            ${b ? `<span>${t('pl.econ.move', { d: fmtDist(b.left) })}</span>` : ''}</div>`;
        if (isMyTurn()) html += `<div class="row" style="margin-bottom:10px">
            <button class="btn primary" id="ac-move">${t('pl.move')}</button>
            <button class="btn" id="ac-dash" ${mine?.action ? 'disabled' : ''}>${t('pl.dash')}</button>
            <button class="btn danger" id="ac-end">${t('pl.end_turn')}</button></div>`;
    }
    if (!canAct()) html += `<p class="hint">${t('pl.plan_hint')}</p>`;
    const sect = (title, list) => list.length ? `<div class="sect"><h3>${title}</h3></div>${list.map(card).join('')}` : '';
    html += sect(t('pl.attacks'), bySection.weapon);
    html += sect(t('pl.actions'), bySection.actions);
    html += sect(t('pl.bonus_actions'), bySection.bonus_actions);
    html += sect(t('pl.reactions'), bySection.reactions);
    const levels = Object.keys(spells).map(Number).sort((x, y) => x - y);
    for (const lv of levels) {
        const total = (m.slots || [])[lv - 1] || 0, used = (m.slots_used || [])[lv - 1] || 0;
        const pips = lv > 0 && total ? `<span class="pips">${Array.from({ length: total }, (_, i) =>
            `<i class="pip ${i < total - used ? 'full' : ''}"></i>`).join('')}</span>` : '';
        html += `<div class="sect"><h3>${lv === 0 ? t('pl.cantrips') : t('g.level_n', { n: lv })}</h3>${pips}</div>`;
        html += spells[lv].map(card).join('');
    }
    if (!opts.length) html += `<p class="hint">${t('pl.no_options')}</p>`;
    const root = $('actions');
    root.innerHTML = html;
    root.querySelectorAll('[data-opt]').forEach(btn => btn.onclick = () => {
        const o = opts.find(x => x.id === btn.dataset.opt);
        if (o) startAim(o);
    });
    $('ac-move')?.addEventListener('click', () => { setMode('move'); if (!isWide()) selectTab('map'); focusMe(false); });
    $('ac-dash')?.addEventListener('click', () => api('/api/play/dash').catch(() => {}));
    $('ac-end')?.addEventListener('click', endTurn);
}

// ================================================================ dice pane
const DICE = [4, 6, 8, 10, 12, 20, 100];
function diceExpr() {
    const counts = {};
    for (const d of dicePool) counts[d] = (counts[d] || 0) + 1;
    let s = Object.keys(counts).map(Number).sort((a, b) => b - a).map(d => `${counts[d]}d${d}`).join('+');
    if (diceMod) s += (s ? (diceMod > 0 ? '+' : '') : '') + diceMod;
    return s;
}
function renderDice() {
    const counts = {};
    for (const d of dicePool) counts[d] = (counts[d] || 0) + 1;
    const expr = diceExpr();
    $('dice').innerHTML = `
        <div class="dice-grid">${DICE.map(d => `<button class="die" data-d="${d}">d${d}${counts[d] ? `<span class="n">×${counts[d]}</span>` : ''}</button>`).join('')}
            <button class="die" id="dc-clear">${t('pl.dice.clear')}</button></div>
        <div class="stepper"><button class="btn small" id="dc-minus">−</button><b>${signed(diceMod)}</b>
            <button class="btn small" id="dc-plus">+</button><span class="hint">${t('pl.dice.mod')}</span></div>
        <div class="expr">${esc(expr) || `<span class="hint">${t('pl.dice.empty')}</span>`}</div>
        <div class="row">
            <button class="btn primary" id="dc-roll" ${expr ? '' : 'disabled'}>${t('pl.dice.roll')}</button>
            <button class="btn" id="dc-real" ${expr ? '' : 'disabled'}>${t('pl.dice.real')}</button>
        </div>
        ${lastFreeRoll ? `<div class="big-result">${lastFreeRoll.total}</div>
            <div class="detail">${esc(lastFreeRoll.expr)}${lastFreeRoll.dice?.length ? ' · [' + lastFreeRoll.dice.join(', ') + ']' : ''}</div>` : ''}`;
    $('dice').querySelectorAll('[data-d]').forEach(b => b.onclick = () => { dicePool.push(+b.dataset.d); renderDice(); });
    $('dc-clear').onclick = () => { dicePool = []; diceMod = 0; lastFreeRoll = null; renderDice(); };
    $('dc-minus').onclick = () => { diceMod--; renderDice(); };
    $('dc-plus').onclick = () => { diceMod++; renderDice(); };
    $('dc-roll').onclick = async () => {
        const j = await api('/api/play/roll', { expr }).catch(() => null);
        if (j) { lastFreeRoll = j.result; buzz([40]); renderDice(); }
    };
    $('dc-real').onclick = () => {
        openModal('dice', t('pl.dice.real'), `<div class="sub">${esc(expr)}</div>
            <input class="numpad-input" inputmode="numeric" id="dc-total" placeholder="${t('pl.dice.enter')}">
            <div class="row" style="margin-top:12px"><button class="btn primary" id="dc-send">${t('req.send')}</button>
            <button class="btn ghost" id="dc-x">${t('pl.cancel')}</button></div>`);
        $('dc-total').focus();
        $('dc-x').onclick = closeModal;
        $('dc-send').onclick = async () => {
            const v = parseInt($('dc-total').value, 10);
            if (Number.isNaN(v)) { toast(t('err.need_dice')); return; }
            const j = await api('/api/play/roll', { expr, total: v }).catch(() => null);
            if (j) { lastFreeRoll = j.result; closeModal(); renderDice(); }
        };
    };
}

// ================================================================ sheet pane
const spellCache = {};
function renderSheet() {
    const m = me();
    const ABS = ['str', 'dex', 'con', 'int', 'wis', 'cha'];
    const saveProf = ab => (m.saving_throws || {})[ab.toUpperCase()];
    const conds = (m.conditions || []).map(c => `<span class="chip">${esc(t('cond.' + c))}</span>`).join(' ') || t('pl.sheet.none');
    const ds = m.hp <= 0 && !(m.conditions || []).includes('dead')
        ? `<div class="sect"><h3>${t('pl.sheet.death')}</h3></div><div class="kv"><span>✓</span><b>${m.death_saves?.s || 0}/3</b><span>✗</span><b>${m.death_saves?.f || 0}/3</b></div>` : '';
    $('sheet').innerHTML = `
        <h2 style="font-size:24px">${esc(m.name)}</h2>
        <p class="hint">${esc([m.race, m.char_class, m.level ? t('pl.lvl', { n: m.level }) : ''].filter(Boolean).join(' · '))}</p>
        <div class="stats">${ABS.map(ab => `<div class="stat"><small>${t('g.abs.' + ab)}</small><b>${signed(m.mods[ab])}</b><i>${m[{ str: 'strength', dex: 'dexterity', con: 'constitution', int: 'intelligence', wis: 'wisdom', cha: 'charisma' }[ab]]}</i></div>`).join('')}</div>
        <div class="sect"><h3>${t('pl.sheet.combat')}</h3></div>
        <div class="kv">
            <span>${t('g.ac')}</span><b>${m.ac}</b>
            <span>${t('g.hp')}</span><b>${m.hp}/${m.max_hp}${m.temp_hp ? ` (+${m.temp_hp})` : ''}</b>
            <span>${t('g.speed')}</span><b>${fmtDist(m.speed_ft / 5)}</b>
            <span>${t('g.init')}</span><b>${signed(m.initiative)}</b>
            <span>${t('g.prof')}</span><b>${signed(m.proficiency_bonus)}</b>
            ${m.spell_dc ? `<span>${t('pl.sheet.spell_dc')}</span><b>${m.spell_dc}</b><span>${t('pl.sheet.spell_atk')}</span><b>${signed(m.spell_attack)}</b>` : ''}
        </div>
        ${m.concentration ? `<p class="hint" style="color:var(--arcane)">${t('pl.sheet.conc', { spell: esc(m.concentration) })}</p>` : ''}
        ${ds}
        <div class="sect"><h3>${t('pl.sheet.saves')}</h3></div>
        <div class="kv">${ABS.map(ab => `<span>${abName(ab)}</span><b class="${saveProf(ab) ? 'prof' : ''}">${signed(m.saves[ab])}</b>`).join('')}</div>
        <div class="sect"><h3>${t('pl.sheet.conditions')}</h3></div><div>${conds}</div>
        <div class="sect"><h3>${t('pl.sheet.inventory')}</h3></div>
        <ul class="list">${(m.inventory || []).map(i => `<li>${esc(i.name)}${i.quantity > 1 ? ' ×' + i.quantity : ''}${i.equipped ? ' ✓' : ''}</li>`).join('') || `<li class="hint">${t('pl.sheet.none')}</li>`}</ul>
        <div class="sect"><h3>${t('pl.sheet.spells')}</h3></div>
        <ul class="list" id="sh-spells">${(m.spell_ids || []).map(id => `<li data-sp="${esc(id)}">${esc(nm((m.options || []).find(o => o.spell_id === id)?.name) || id)}</li>`).join('') || `<li class="hint">${t('pl.sheet.none')}</li>`}</ul>
        ${(m.abilities || []).length ? `<div class="sect"><h3>${t('pl.sheet.features')}</h3></div><ul class="list">${m.abilities.map(a => `<li>${esc(a)}</li>`).join('')}</ul>` : ''}
        ${m.notes ? `<div class="sect"><h3>${t('pl.sheet.notes')}</h3></div><div class="spell-card">${esc(m.notes)}</div>` : ''}
        <p class="hint" style="margin-top:22px">${esc(t('pl.attribution'))}</p>`;
    $('sheet').querySelectorAll('[data-sp]').forEach(li => li.onclick = () => toggleSpell(li));
}
async function toggleSpell(li) {
    const next = li.nextElementSibling;
    if (next?.classList.contains('spell-card')) { next.remove(); return; }
    const id = li.dataset.sp;
    if (!spellCache[id]) {
        try { spellCache[id] = await (await fetch('/api/compendium/spells/' + encodeURIComponent(id))).json(); } catch (_) { return; }
    }
    const sp = spellCache[id];
    const card = document.createElement('li');
    card.className = 'spell-card';
    card.textContent = [nm(sp.school_line), `${t('pl.sp.time')}: ${nm(sp.casting_time)}`, `${t('pl.sp.range')}: ${nm(sp.range)}`,
        `${t('pl.sp.comp')}: ${nm(sp.components)}`, `${t('pl.sp.dur')}: ${nm(sp.duration)}`, '', nm(sp.text), nm(sp.higher)].filter(x => x != null).join('\n');
    li.after(card);
}

// ================================================================ log pane
function renderLog() {
    const entries = [...(S.game.log || [])].reverse();
    $('log').innerHTML = entries.map(e => {
        const txt = fmtLog(e, false, fmtDist);
        if (!txt) return '';
        let cls = e.type === 'round' ? 'round' : e.type === 'turn' ? 'turn' : '';
        if (['dead', 'down', 'death_fail'].includes(e.type) || (e.type === 'attack' && e.hit && e.target === ME.mid)) cls += ' bad';
        if (e.type === 'heal' || (e.type === 'attack' && e.hit && e.mid === ME.mid)) cls += ' good';
        if (e.mid === ME.mid || e.target === ME.mid) cls += ' mine';
        return `<li class="${cls}">${esc(txt)}</li>`;
    }).join('');
}

// ================================================================ settings menu
$('me-chip').onclick = () => {
    openModal('menu', t('pl.menu.title'), `
        <label class="field"><span>${t('pl.menu.lang')}</span><select id="mn-lang"></select></label>
        <div class="field"><span>${t('pl.menu.units')}</span><div class="seg">
            <button data-u="m" aria-pressed="${units === 'm'}">${t('pl.units.m')}</button>
            <button data-u="ft" aria-pressed="${units === 'ft'}">${t('pl.units.ft')}</button></div></div>
        <label class="row" style="margin:10px 0"><input type="checkbox" id="mn-sound" ${soundOn ? 'checked' : ''}> ${t('pl.menu.sound')}</label>
        <p class="hint">${t('pl.menu.install')}<br>• ${t('pl.menu.install_ios')}<br>• ${t('pl.menu.install_android')}</p>
        <div class="row">
            <button class="btn" id="mn-change">${t('pl.menu.change')}</button>
            <button class="btn primary" id="mn-close">${t('pl.close')}</button>
        </div>`);
    fillLangSelect($('mn-lang'));
    $('mn-lang').addEventListener('change', () => { applyI18n(); openModalRefresh(); });
    $('modal-body').querySelectorAll('[data-u]').forEach(b => b.onclick = () => {
        units = b.dataset.u; pref.set('aks.units', units);
        $('modal-body').querySelectorAll('[data-u]').forEach(x => x.setAttribute('aria-pressed', String(x === b)));
        render();
    });
    $('mn-sound').onchange = e => { soundOn = e.target.checked; pref.set('aks.sound', soundOn); if (soundOn) unlockAudio(); };
    $('mn-change').onclick = () => { closeModal(); try { ws?.close(); } catch (_) { /* ignore */ } stopPolling(); ME = null; pref.set('aks.player', null); S = null; showJoin(); };
    $('mn-close').onclick = closeModal;
};
function openModalRefresh() { closeModal(); render(); }

// ================================================================ feedback: banner, toast, sound, vibration
let bannerTimer = null, toastTimer = null;
function banner(text) {
    const el = $('banner');
    el.textContent = text; el.hidden = false;
    clearTimeout(bannerTimer);
    bannerTimer = setTimeout(() => { el.hidden = true; }, 3200);
    document.title = '● ' + text;
    setTimeout(() => { document.title = 'Aksarium'; }, 6000);
}
function toast(text, ok) {
    const el = $('toast');
    el.textContent = text; el.className = 'toast' + (ok ? ' ok' : ''); el.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { el.hidden = true; }, 3200);
}
let audioCtx = null;
function unlockAudio() {
    try { audioCtx = audioCtx || new (window.AudioContext || window.webkitAudioContext)(); audioCtx.resume(); } catch (_) { /* no audio */ }
}
function beep(freq, dur) {
    if (!soundOn || !audioCtx) return;
    try {
        const o = audioCtx.createOscillator(), g = audioCtx.createGain();
        o.frequency.value = freq; o.type = 'triangle';
        g.gain.setValueAtTime(0.0001, audioCtx.currentTime);
        g.gain.exponentialRampToValueAtTime(0.25, audioCtx.currentTime + 0.02);
        g.gain.exponentialRampToValueAtTime(0.0001, audioCtx.currentTime + dur);
        o.connect(g).connect(audioCtx.destination);
        o.start(); o.stop(audioCtx.currentTime + dur + 0.02);
    } catch (_) { /* ignore */ }
}
function buzz(pattern) { if (soundOn) try { navigator.vibrate?.(pattern); } catch (_) { /* iOS has no vibration API */ } }
document.addEventListener('pointerdown', unlockAudio, { once: true });

$('btn-center').onclick = () => focusMe(true);
$('btn-fit').onclick = fitMap;
$('join-refresh').onclick = () => loadCharacters(true);
new ResizeObserver(() => { const had = W; layoutMap(); if (!had) focusMe(true); }).observe(canvas);

// ================================================================ boot
applyI18n();
requestAnimationFrame(frame);
if (ME) { startApp(); } else { showJoin(); }
