'use strict';
// DM dashboard: table map, token control (magnet or map-only), drawing, party, area attacks,
// scenery, media. Text comes from i18n.js via t().

const $ = (id) => document.getElementById(id);

let tableState = null;
let selectedMiniId = null;
let selectedImageId = null;
let moveMode = 'magnet';          // 'magnet' | 'virtual'
let nudgeStep = 'full';           // 'full' = ½ square, 'half' = ¼ square
let pendingMove = null;           // {id, x, y} planned magnet move waiting for confirmation
let tokenDrag = null;             // {id, sx, sy, moved, target}
let imageDrag = null;             // {img, mode, start, lastSent, offX, offY}
let placing = null;               // {kind: 'char'|'preset'|'media'|'scenery', value, label, size, w, h}
let attack = null;                // area attack in progress, see startAttack()
let hover = null;                 // {x, y} in mm
let confirmDelete = null;         // key of the item waiting for a second click

// ---------------------------------------------------------------- settings
function loadPref(key, dflt) { try { return localStorage.getItem(key) ?? dflt; } catch (_) { return dflt; } }
function savePref(key, value) { try { localStorage.setItem(key, value); } catch (_) {} }
let units = loadPref('aks.units', 'ft') === 'm' ? 'm' : 'ft';
let tipsOn = loadPref('aks.tips', '1') === '1';

const SQ_FT = 5, SQ_M = 1.5;
function fmtSq(squares) {
    return units === 'm'
        ? `${fmtNumber(squares * SQ_M)} ${t('unit.m')}`
        : `${fmtNumber(squares * SQ_FT, 0)} ${t('unit.ft')}`;
}
function ftToUnit(ft) { return units === 'm' ? Math.round(ft / SQ_FT * SQ_M * 10) / 10 : ft; }
function unitToFt(v) { return units === 'm' ? Math.round(v / SQ_M * SQ_FT) : Math.round(v); }
function unitToSquares(v) { return units === 'm' ? v / SQ_M : v / SQ_FT; }
function squaresToUnit(sq) { return units === 'm' ? sq * SQ_M : sq * SQ_FT; }

// ---------------------------------------------------------------- canvases & geometry
const mapCanvas = $('map-canvas');
const mapCtx = mapCanvas.getContext('2d');
const drawCanvas = $('draw-canvas');
const drawCtx = drawCanvas.getContext('2d');
const tableArea = $('table-area');
let viewW = 0, viewH = 0, dpr = 1;

function tableMM() {
    const g = tableState?.grid;
    const cols = g?.cols || 24, rows = g?.rows || 16;
    const cw = g?.cell_width_mm || 50, ch = g?.cell_height_mm || 50;
    return { cols, rows, cw, ch, w: cols * cw, h: rows * ch };
}
function mmToPx(x, y) { const tm = tableMM(); return [x / tm.w * viewW, y / tm.h * viewH]; }
function mmLenToPx(mm) { return mm / tableMM().w * viewW; }
function eventMm(e) {
    const r = mapCanvas.getBoundingClientRect(), tm = tableMM();
    return { x: (e.clientX - r.left) / r.width * tm.w, y: (e.clientY - r.top) / r.height * tm.h };
}
function eventPx(e) {
    const r = mapCanvas.getBoundingClientRect();
    return { x: e.clientX - r.left, y: e.clientY - r.top };
}
function colLabel(i) { return i < 26 ? String.fromCharCode(65 + i) : 'A' + String.fromCharCode(39 + i); }
function cellName(x, y) {
    const tm = tableMM();
    const c = Math.max(0, Math.min(tm.cols - 1, Math.floor(x / tm.cw)));
    const r = Math.max(0, Math.min(tm.rows - 1, Math.floor(y / tm.ch)));
    return colLabel(c) + (r + 1);
}
function squaresBetween(ax, ay, bx, by) {
    // 5e grid rule: every square, straight or diagonal, counts once.
    const tm = tableMM();
    return Math.round(Math.max(Math.abs(bx - ax) / tm.cw, Math.abs(by - ay) / tm.ch));
}
function footprintCells(size) { return Math.max(1, Math.round(size || 1)); }
function snapAxis(v, cell, cells, n) {
    // Odd footprints sit on square centres, even ones on grid lines.
    const c = n % 2 ? (Math.floor(v / cell) + 0.5) * cell : Math.round(v / cell) * cell;
    const half = n * cell / 2;
    return Math.max(half, Math.min(cells * cell - half, c));
}
function snapRect(x, y, wSq, hSq) {
    const tm = tableMM();
    return { x: snapAxis(x, tm.cw, tm.cols, wSq), y: snapAxis(y, tm.ch, tm.rows, hSq) };
}
function snapCenter(x, y, size) { const n = footprintCells(size); return snapRect(x, y, n, n); }

function layoutBoard() {
    const wrap = $('board-wrap');
    const tm = tableMM();
    const cs = getComputedStyle(wrap);
    const ruler = parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--ruler')) || 20;
    const availW = wrap.clientWidth - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight) - ruler - 8;
    const availH = wrap.clientHeight - parseFloat(cs.paddingTop) - parseFloat(cs.paddingBottom) - ruler - 8;
    if (availW <= 0 || availH <= 0) return;
    let w = availW, h = w * tm.h / tm.w;
    if (h > availH) { h = availH; w = h * tm.w / tm.h; }
    w = Math.floor(w); h = Math.floor(h);
    const newDpr = window.devicePixelRatio || 1;
    if (w === viewW && h === viewH && newDpr === dpr) return;
    viewW = w; viewH = h; dpr = newDpr;
    tableArea.style.width = w + 'px';
    tableArea.style.height = h + 'px';
    $('ruler-x').style.width = w + 'px';
    $('ruler-y').style.height = h + 'px';
    for (const [c, ctx] of [[mapCanvas, mapCtx], [drawCanvas, drawCtx]]) {
        c.width = Math.round(w * dpr); c.height = Math.round(h * dpr);
        c.style.width = w + 'px'; c.style.height = h + 'px';
        ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    }
    renderMap();
    renderAllStrokes();
}
new ResizeObserver(layoutBoard).observe($('board-wrap'));
window.addEventListener('resize', layoutBoard);

let rulersBuiltFor = '';
function buildRulers() {
    const tm = tableMM();
    const key = tm.cols + 'x' + tm.rows;
    if (key === rulersBuiltFor) return;
    rulersBuiltFor = key;
    $('ruler-x').innerHTML = Array.from({ length: tm.cols }, (_, i) => `<span data-c="${i}">${colLabel(i)}</span>`).join('');
    $('ruler-y').innerHTML = Array.from({ length: tm.rows }, (_, i) => `<span data-r="${i}">${i + 1}</span>`).join('');
    updateTableSize();
    fillRegionSelects();
    layoutBoard();
}
function updateTableSize() {
    const tm = tableMM();
    $('table-size').textContent = t('table.size', { w: fmtNumber(tm.w / 1000), h: fmtNumber(tm.h / 1000) });
}
let hotCol = -1, hotRow = -1;
function markRulers(x, y) {
    const tm = tableMM();
    const c = x == null ? -1 : Math.floor(x / tm.cw), r = y == null ? -1 : Math.floor(y / tm.ch);
    if (c !== hotCol) {
        $('ruler-x').querySelector('.hot')?.classList.remove('hot');
        $('ruler-x').querySelector(`[data-c="${c}"]`)?.classList.add('hot');
        hotCol = c;
    }
    if (r !== hotRow) {
        $('ruler-y').querySelector('.hot')?.classList.remove('hot');
        $('ruler-y').querySelector(`[data-r="${r}"]`)?.classList.add('hot');
        hotRow = r;
    }
}

// ---------------------------------------------------------------- small helpers
function esc(s) {
    return String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
}
function rgb(c, a = 1) { c = Array.isArray(c) ? c : [200, 200, 200]; return `rgba(${c[0]},${c[1]},${c[2]},${a})`; }
function hexToRgb(hex) { return [parseInt(hex.slice(1, 3), 16), parseInt(hex.slice(3, 5), 16), parseInt(hex.slice(5, 7), 16)]; }
function rgbToHex(c) {
    if (!c || c.length < 3) return '#c8c8c8';
    return '#' + c.slice(0, 3).map(v => Math.max(0, Math.min(255, v | 0)).toString(16).padStart(2, '0')).join('');
}
function luminance(c) { return (0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2]) / 255; }
function kindLabel(k) { return t(['pc', 'enemy', 'npc'].includes(k) ? 'kind.' + k : 'kind.unassigned'); }
function sizeKey(s) { return s >= 4 ? 'gargantuan' : s >= 3 ? 'huge' : s >= 2 ? 'large' : s <= 0.5 ? 'small' : 'medium'; }
function sizeLabel(s) { return t('size.' + sizeKey(s)); }
function hpClass(p) { return p > 0.5 ? '' : p > 0.25 ? 'mid' : 'low'; }
function cap(s) { s = String(s || ''); return s.charAt(0).toUpperCase() + s.slice(1); }
function miniName(id) { return tableState?.miniatures?.[id]?.name || tableState?.characters?.[id]?.name || `#${id}`; }
function condLabel(c) { const k = 'cond.' + String(c).toLowerCase(); return I18N.en[k] ? t(k) : cap(c); }

const sigs = {};
function changed(key, value) {
    const s = JSON.stringify(value);
    if (sigs[key] === s) return false;
    sigs[key] = s;
    return true;
}

function log(msg) {
    const list = $('status-log');
    const d = document.createElement('div');
    d.textContent = `${new Date().toLocaleTimeString(LANG)}  ${msg}`;
    list.prepend(d);
    while (list.children.length > 60) list.lastChild.remove();
}
function toast(msg, kind = '') {
    const el = document.createElement('div');
    el.className = 'toast ' + kind;
    el.textContent = msg;
    $('toasts').appendChild(el);
    setTimeout(() => el.remove(), kind === 'error' ? 6000 : 3200);
}

async function apiPost(url, body = {}, quiet = true) {
    try {
        const resp = await fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
        let data = {};
        try { data = await resp.json(); } catch (_) {}
        if (!resp.ok) {
            const msg = data.code && I18N.en['err.' + data.code] ? t('err.' + data.code)
                : data.error || t('toast.rejected', { status: resp.status });
            toast(msg, 'error');
            log(msg);
            return null;
        }
        if (!quiet) log(`${url.replace('/api/', '')}: ${data.status || 'ok'}`);
        setTimeout(fetchState, 30);
        return data;
    } catch (e) {
        toast(t('toast.lost'), 'error');
        return null;
    }
}

// ---------------------------------------------------------------- hover help
const tipEl = $('tip');
let tipTimer = null, tipFor = null, tipIsCard = false;

function showTipFor(el) {
    if (!tipsOn || !el.isConnected) return;
    tipFor = el;
    tipIsCard = false;
    tipEl.className = 'tip';
    tipEl.textContent = t(el.dataset.tip);
    tipEl.hidden = false;
    const r = el.getBoundingClientRect(), tr = tipEl.getBoundingClientRect();
    let left = Math.min(Math.max(8, r.left + r.width / 2 - tr.width / 2), window.innerWidth - tr.width - 8);
    let top = r.bottom + 8;
    if (top + tr.height > window.innerHeight - 8) top = r.top - tr.height - 8;
    tipEl.style.left = left + 'px';
    tipEl.style.top = Math.max(8, top) + 'px';
}
function hideTip() {
    clearTimeout(tipTimer);
    tipTimer = null;
    tipFor = null;
    tipIsCard = false;
    tipEl.hidden = true;
}
function showCard(html, clientX, clientY) {
    if (tipFor) return;
    tipIsCard = true;
    tipEl.className = 'tip card';
    tipEl.innerHTML = html;
    tipEl.hidden = false;
    const r = tipEl.getBoundingClientRect();
    let left = clientX + 18, top = clientY + 18;
    if (left + r.width > window.innerWidth - 8) left = clientX - r.width - 18;
    if (top + r.height > window.innerHeight - 8) top = clientY - r.height - 18;
    tipEl.style.left = Math.max(8, left) + 'px';
    tipEl.style.top = Math.max(8, top) + 'px';
}
function hideCard() { if (tipIsCard) hideTip(); }

document.addEventListener('pointerover', (e) => {
    const el = e.target.closest?.('[data-tip]');
    if (!el || el === tipFor || e.pointerType === 'touch') return;
    clearTimeout(tipTimer);
    tipTimer = setTimeout(() => showTipFor(el), 450);
});
document.addEventListener('pointerout', (e) => {
    const el = e.target.closest?.('[data-tip]');
    if (el && !el.contains(e.relatedTarget)) {
        clearTimeout(tipTimer);
        if (el === tipFor) hideTip();
    }
});
document.addEventListener('pointerdown', (e) => {
    if (!tipIsCard) hideTip();
    // Touch: press and hold a control to read its explanation.
    const el = e.target.closest?.('[data-tip]');
    if (el && e.pointerType === 'touch') {
        tipTimer = setTimeout(() => { showTipFor(el); setTimeout(hideTip, 3000); }, 550);
    }
}, true);
document.addEventListener('pointerup', () => { if (tipTimer && !tipFor) { clearTimeout(tipTimer); tipTimer = null; } }, true);
document.addEventListener('focusin', (e) => {
    const el = e.target.closest?.('[data-tip]');
    if (el && e.target.matches(':focus-visible')) showTipFor(el);
});
document.addEventListener('focusout', () => { if (!tipIsCard) hideTip(); });
window.addEventListener('scroll', hideTip, true);

// ---------------------------------------------------------------- drawing engine
let localStrokes = [];
let localStrokeId = 0;
let currentStrokeServerId = null;
let streamedPointCount = 0;
let lastStreamTime = 0;
let currentStrokeServerPromise = null;
let strokeStartTime = 0;
let fadeHold = false;
let drawWidthScale = null;
let projectorWidth = 1280;
let currentTool = 'select';
let drawColor = '#ff3b30';
let drawWidth = 4;
let drawPattern = 'solid';
let drawFadeDuration = 0;
let isDrawing = false;
let currentStrokePoints = [];

const colors = ['#ff3b30', '#ff9500', '#ffd60a', '#34c759', '#32ade6', '#7d5cff', '#ff2d92', '#ffffff', '#8e8e93'];

function buildSwatches() {
    const wrap = $('swatches');
    wrap.innerHTML = colors.map(c => `<button class="swatch" data-color="${c}" style="background:${c}" aria-label="${c}" aria-pressed="${c === drawColor}"></button>`).join('');
    wrap.addEventListener('click', (e) => {
        const b = e.target.closest('[data-color]');
        if (!b) return;
        drawColor = b.dataset.color;
        wrap.querySelectorAll('.swatch').forEach(s => s.setAttribute('aria-pressed', s === b));
        if (currentTool !== 'draw') setTool('draw');
    });
}

function setTool(tool) {
    currentTool = tool;
    document.querySelectorAll('[data-tool]').forEach(b => b.setAttribute('aria-pressed', b.dataset.tool === tool));
    drawCanvas.classList.toggle('active', tool === 'draw' || tool === 'erase');
    drawCanvas.classList.toggle('erase', tool === 'erase');
    if (tool !== 'select') { pendingMove = null; placing = null; cancelAttack(); updateBanner(); }
}

function updateDrawSettings() {
    drawFadeDuration = $('fade-toggle').checked ? parseInt($('fade-slider').value) : 0;
    $('fade-val').textContent = t('dock.seconds', { n: $('fade-slider').value });
}

async function toggleFadeHold() {
    fadeHold = !fadeHold;
    const now = Date.now() / 1000;
    for (const s of localStrokes) {
        if (!s.fade_duration) continue;
        if (fadeHold && !s.fade_paused) { s.fade_paused = true; s.fade_pause_time = now; }
        else if (!fadeHold && s.fade_paused) {
            s.fade_accum = (s.fade_accum || 0) + (now - (s.fade_pause_time || now));
            s.fade_paused = false; s.fade_pause_time = null;
        }
    }
    await apiPost('/api/fade_hold', { hold: fadeHold });
    updateFadeHoldBtn();
    log(t(fadeHold ? 'log.fade_paused' : 'log.fade_resumed'));
}
function updateFadeHoldBtn() {
    const b = $('fade-hold-btn');
    b.setAttribute('aria-pressed', fadeHold);
    b.textContent = t(fadeHold ? 'dock.resume' : 'dock.pause');
}

function getPointerPos(e) {
    const r = drawCanvas.getBoundingClientRect();
    return [(e.clientX - r.left) / r.width, (e.clientY - r.top) / r.height];
}

drawCanvas.addEventListener('pointerdown', onDrawStart);
drawCanvas.addEventListener('pointermove', onDrawMove);
drawCanvas.addEventListener('pointerup', onDrawEnd);
drawCanvas.addEventListener('pointercancel', onDrawEnd);

function onDrawStart(e) {
    if (currentTool !== 'draw' && currentTool !== 'erase') return;
    e.preventDefault();
    drawCanvas.setPointerCapture(e.pointerId);
    isDrawing = true;
    strokeStartTime = Date.now() / 1000;
    const pt = getPointerPos(e);
    currentStrokePoints = [[pt[0], pt[1], 0]];
    currentStrokeServerId = null;
    streamedPointCount = 0;
    lastStreamTime = 0;
    currentStrokeServerPromise = null;
    if (currentTool === 'draw') beginServerStroke(currentStrokePoints[0]);
}

function beginServerStroke(pt) {
    currentStrokeServerPromise = (async () => {
        try {
            const resp = await fetch('/api/stroke/add', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    points: [pt], color: drawColor, width: drawWidth, pattern: drawPattern,
                    fade_duration: drawFadeDuration, is_eraser: false, fade_paused: fadeHold,
                }),
            });
            const data = await resp.json();
            currentStrokeServerId = data.stroke_id;
        } catch (e) {
            currentStrokeServerId = null;
        }
    })();
}

function streamStrokeToServer() {
    if (!currentStrokeServerId) return;
    const newPoints = currentStrokePoints.slice(streamedPointCount);
    if (newPoints.length < 1) return;
    const now = Date.now();
    if (now - lastStreamTime < 50) return;
    lastStreamTime = now;
    streamedPointCount = currentStrokePoints.length;
    fetch('/api/stroke/append', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ stroke_id: currentStrokeServerId, points: newPoints }),
    }).catch(() => {});
}

function flushStrokeToServer(serverId, points) {
    if (!serverId || points.length === 0) return;
    fetch('/api/stroke/append', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ stroke_id: serverId, points }),
    }).catch(() => {});
}

function onDrawMove(e) {
    if (!isDrawing) return;
    e.preventDefault();
    const pt = getPointerPos(e);
    currentStrokePoints.push([pt[0], pt[1], Date.now() / 1000 - strokeStartTime]);
    renderLocalStroke();
    if (currentTool === 'draw') streamStrokeToServer();
}

async function onDrawEnd() {
    if (!isDrawing) return;
    isDrawing = false;
    if (currentStrokeServerPromise) await currentStrokeServerPromise;
    if (currentStrokePoints.length < 2) {
        if (currentStrokeServerId) apiPost('/api/stroke/remove', { stroke_id: currentStrokeServerId });
        currentStrokePoints = [];
        return;
    }
    const erasing = currentTool === 'erase';
    const stroke = {
        id: currentStrokeServerId ?? ++localStrokeId,
        points: [...currentStrokePoints],
        color: erasing ? '#000000' : drawColor,
        width: erasing ? drawWidth * 3 : drawWidth,
        pattern: erasing ? 'solid' : drawPattern,
        fade_duration: erasing ? 0 : drawFadeDuration,
        is_eraser: erasing,
        created_time: strokeStartTime,
        fade_paused: fadeHold && drawFadeDuration > 0,
        fade_pause_time: (fadeHold && drawFadeDuration > 0) ? strokeStartTime : null,
        fade_accum: 0,
    };
    if (erasing) eraseAtStroke(stroke);
    else {
        localStrokes.push(stroke);
        flushStrokeToServer(currentStrokeServerId, currentStrokePoints.slice(streamedPointCount));
    }
    currentStrokePoints = [];
    currentStrokeServerId = null;
    streamedPointCount = 0;
}

function strokeElapsed(stroke, now) {
    if (!stroke.fade_duration) return 0;
    if (stroke.fade_paused && stroke.fade_pause_time != null) {
        return Math.max(0, (stroke.fade_pause_time - (stroke.created_time || now)) - (stroke.fade_accum || 0));
    }
    return Math.max(0, now - (stroke.created_time || now) - (stroke.fade_accum || 0));
}
function alphaForPoint(stroke, tt, elapsed) {
    if (!stroke.fade_duration) return 1;
    const frac = Math.min(1, Math.max(0, elapsed - tt) / stroke.fade_duration);
    return Math.max(0, 1 - frac);
}
function effectiveStrokeWidth(stroke) {
    if (drawWidthScale && projectorWidth && viewW > 0) {
        return Math.max(1, stroke.width * drawWidthScale * (viewW / projectorWidth));
    }
    return stroke.width;
}

const FADE_BANDS = 16, DASH_MULT = 6, GAP_MULT = 4, DOT_MULT = 2, HATCH_GAP_MULT = 2.5, HATCH_HALF_MULT = 1.5;

function lerpPt(a, b, f) {
    return [a[0] + f * (b[0] - a[0]), a[1] + f * (b[1] - a[1]), (a[2] || 0) + f * ((b[2] || 0) - (a[2] || 0))];
}
function getStrokeArc(stroke) {
    const w = viewW, h = viewH;
    const key = stroke.points.length + '|' + stroke.pattern + '|' + stroke.width + '|' + w + '|' + h;
    if (stroke._arc && stroke._arc.key === key) return stroke._arc;
    const pts = stroke.points;
    const cum = [0];
    for (let i = 1; i < pts.length; i++) {
        cum.push(cum[i - 1] + Math.hypot((pts[i][0] - pts[i - 1][0]) * w, (pts[i][1] - pts[i - 1][1]) * h));
    }
    const arc = { key, cum, total: cum[cum.length - 1] || 0 };
    stroke._arc = arc;
    return arc;
}
function subpolyline(pts, cum, lo, hi) {
    const out = [];
    const n = pts.length;
    let i = 0;
    while (i < n && cum[i] < lo) i++;
    if (i === 0) out.push(pts[0]);
    else if (i >= n) return out;
    else {
        const segLen = cum[i] - cum[i - 1];
        out.push(lerpPt(pts[i - 1], pts[i], segLen > 0 ? (lo - cum[i - 1]) / segLen : 0));
    }
    while (i < n && cum[i] < hi) { out.push(pts[i]); i++; }
    if (i >= n) { out.push(pts[n - 1]); return out; }
    if (cum[i - 1] <= hi) {
        const segLen = cum[i] - cum[i - 1];
        out.push(lerpPt(pts[i - 1], pts[i], segLen > 0 ? (hi - cum[i - 1]) / segLen : 0));
    }
    return out;
}
function pointAt(pts, cum, dist) {
    const n = pts.length;
    let i = 0;
    while (i + 1 < n && cum[i + 1] < dist) i++;
    if (i + 1 >= n) return [pts[n - 1], n - 2];
    const segLen = cum[i + 1] - cum[i];
    return [lerpPt(pts[i], pts[i + 1], segLen > 0 ? (dist - cum[i]) / segLen : 0), i];
}
function drawSolidStroke(pts, stroke, elapsed, w, h) {
    const alphaOf = i => alphaForPoint(stroke, pts[i][2] || 0, elapsed);
    const bandOf = a => Math.min(FADE_BANDS - 1, Math.round(a * FADE_BANDS));
    drawCtx.strokeStyle = stroke.color;
    drawCtx.lineWidth = effectiveStrokeWidth(stroke);
    if (!stroke.fade_duration) {
        drawCtx.globalAlpha = 1;
        drawCtx.beginPath();
        drawCtx.moveTo(pts[0][0] * w, pts[0][1] * h);
        for (let i = 1; i < pts.length; i++) drawCtx.lineTo(pts[i][0] * w, pts[i][1] * h);
        drawCtx.stroke();
        return;
    }
    let start = 0;
    let curBand = bandOf(alphaOf(0));
    for (let i = 1; i <= pts.length; i++) {
        const band = i < pts.length ? bandOf(alphaOf(i)) : -1;
        if (band === curBand) continue;
        if (i - start >= 2) {
            const a = alphaOf(start);
            if (a > 0) {
                drawCtx.globalAlpha = a;
                drawCtx.beginPath();
                drawCtx.moveTo(pts[start][0] * w, pts[start][1] * h);
                for (let j = start + 1; j < i; j++) drawCtx.lineTo(pts[j][0] * w, pts[j][1] * h);
                drawCtx.stroke();
            }
        }
        start = i;
        curBand = band;
    }
    drawCtx.globalAlpha = 1;
}
function drawDashed(arc, pts, stroke, elapsed, w, h) {
    const width = effectiveStrokeWidth(stroke);
    const dashLen = DASH_MULT * width, gapLen = GAP_MULT * width;
    drawCtx.strokeStyle = stroke.color;
    drawCtx.lineWidth = width;
    let pos = 0;
    while (pos < arc.total) {
        const end = Math.min(pos + dashLen, arc.total);
        const seg = subpolyline(pts, arc.cum, pos, end);
        pos = end + gapLen;
        if (seg.length < 2) continue;
        const alpha = alphaForPoint(stroke, seg[0][2] || 0, elapsed);
        if (alpha <= 0) continue;
        drawCtx.globalAlpha = alpha;
        drawCtx.beginPath();
        drawCtx.moveTo(seg[0][0] * w, seg[0][1] * h);
        for (let i = 1; i < seg.length; i++) drawCtx.lineTo(seg[i][0] * w, seg[i][1] * h);
        drawCtx.stroke();
    }
    drawCtx.globalAlpha = 1;
}
function drawDotted(arc, pts, stroke, elapsed, w, h) {
    const width = effectiveStrokeWidth(stroke);
    const gap = DOT_MULT * width, r = Math.max(1, width / 2);
    drawCtx.fillStyle = stroke.color;
    let pos = 0;
    while (pos < arc.total) {
        const p = pointAt(pts, arc.cum, pos)[0];
        pos += gap;
        const alpha = alphaForPoint(stroke, p[2] || 0, elapsed);
        if (alpha <= 0) continue;
        drawCtx.globalAlpha = alpha;
        drawCtx.beginPath();
        drawCtx.arc(p[0] * w, p[1] * h, r, 0, Math.PI * 2);
        drawCtx.fill();
    }
    drawCtx.globalAlpha = 1;
}
function drawCrosshatch(arc, pts, stroke, elapsed, w, h) {
    const width = effectiveStrokeWidth(stroke);
    const gap = HATCH_GAP_MULT * width, half = HATCH_HALF_MULT * width;
    drawCtx.strokeStyle = stroke.color;
    drawCtx.lineWidth = Math.max(1, width / 2);
    let pos = 0, flip = false;
    while (pos < arc.total) {
        const [p, i] = pointAt(pts, arc.cum, pos);
        pos += gap;
        const dx = (i + 1 < pts.length) ? pts[i + 1][0] - pts[i][0] : 0;
        const dy = (i + 1 < pts.length) ? pts[i + 1][1] - pts[i][1] : 0;
        const tilt = Math.atan2(dy, dx) + (flip ? Math.PI / 4 : -Math.PI / 4);
        flip = !flip;
        const alpha = alphaForPoint(stroke, p[2] || 0, elapsed);
        if (alpha <= 0) continue;
        drawCtx.globalAlpha = alpha;
        drawCtx.beginPath();
        drawCtx.moveTo(p[0] * w - Math.cos(tilt) * half, p[1] * h - Math.sin(tilt) * half);
        drawCtx.lineTo(p[0] * w + Math.cos(tilt) * half, p[1] * h + Math.sin(tilt) * half);
        drawCtx.stroke();
    }
    drawCtx.globalAlpha = 1;
}
function drawStrokeOnCanvas(stroke) {
    if (stroke.is_eraser) return;
    const pts = stroke.points;
    if (!pts || pts.length < 2) return;
    const w = viewW, h = viewH;
    const elapsed = strokeElapsed(stroke, Date.now() / 1000);
    drawCtx.lineCap = 'round';
    drawCtx.lineJoin = 'round';
    drawCtx.setLineDash([]);
    if (stroke.pattern === 'solid') { drawSolidStroke(pts, stroke, elapsed, w, h); return; }
    const arc = getStrokeArc(stroke);
    if (arc.total <= 0) return;
    if (stroke.pattern === 'dashed') drawDashed(arc, pts, stroke, elapsed, w, h);
    else if (stroke.pattern === 'dotted') drawDotted(arc, pts, stroke, elapsed, w, h);
    else if (stroke.pattern === 'crosshatch') drawCrosshatch(arc, pts, stroke, elapsed, w, h);
    drawCtx.globalAlpha = 1;
}
function renderLocalStroke() {
    if (currentStrokePoints.length < 2) return;
    renderAllStrokes();
    if (currentTool === 'erase') {
        drawCtx.strokeStyle = 'rgba(255,80,60,0.35)';
        drawCtx.lineWidth = drawWidth * 3;
        drawCtx.lineCap = 'round';
        drawCtx.lineJoin = 'round';
        drawCtx.beginPath();
        drawCtx.moveTo(currentStrokePoints[0][0] * viewW, currentStrokePoints[0][1] * viewH);
        for (const p of currentStrokePoints.slice(1)) drawCtx.lineTo(p[0] * viewW, p[1] * viewH);
        drawCtx.stroke();
        return;
    }
    drawStrokeOnCanvas({
        points: currentStrokePoints, color: drawColor, width: drawWidth, pattern: drawPattern,
        fade_duration: drawFadeDuration, is_eraser: false, created_time: strokeStartTime,
        fade_paused: fadeHold && drawFadeDuration > 0,
        fade_pause_time: (fadeHold && drawFadeDuration > 0) ? strokeStartTime : null, fade_accum: 0,
    });
}
function renderAllStrokes() {
    drawCtx.clearRect(0, 0, viewW, viewH);
    const all = [...localStrokes];
    for (const s of (tableState?.strokes || [])) if (!all.find(ls => ls.id === s.id)) all.push(s);
    for (const s of all) drawStrokeOnCanvas(s);
}
function eraseAtStroke(eraser) {
    const threshold = eraser.width * 0.003;
    const hits = new Set();
    const all = [...localStrokes, ...(tableState?.strokes || [])];
    for (const stroke of all) {
        outer: for (const ep of eraser.points) {
            for (const sp of stroke.points) {
                if (Math.hypot(ep[0] - sp[0], ep[1] - sp[1]) < threshold) { hits.add(stroke.id); break outer; }
            }
        }
    }
    for (const id of hits) apiPost('/api/stroke/remove', { stroke_id: id });
    localStrokes = localStrokes.filter(s => !hits.has(s.id));
    if (tableState?.strokes) tableState.strokes = tableState.strokes.filter(s => !hits.has(s.id));
    renderAllStrokes();
}
async function undoStroke() {
    const last = localStrokes.pop();
    if (!last) return;
    if (tableState?.strokes) tableState.strokes = tableState.strokes.filter(s => s.id !== last.id);
    await apiPost('/api/stroke/remove', { stroke_id: last.id });
    renderAllStrokes();
}
async function clearAllDrawings() {
    localStrokes = [];
    if (tableState) tableState.strokes = [];
    await apiPost('/api/stroke/clear', {});
    renderAllStrokes();
    log(t('log.lines_cleared'));
}

// ---------------------------------------------------------------- scenery catalog
const SCENERY = [
    { id: 'tree', w: 2, h: 2 }, { id: 'bush', w: 1, h: 1 }, { id: 'rock', w: 1, h: 1 }, { id: 'boulder', w: 2, h: 2 },
    { id: 'house', w: 4, h: 3 }, { id: 'tower', w: 2, h: 2 }, { id: 'wall', w: 4, h: 1 }, { id: 'door', w: 1, h: 1 },
    { id: 'fence', w: 3, h: 1 }, { id: 'pillar', w: 1, h: 1 }, { id: 'pond', w: 3, h: 2 }, { id: 'stairs', w: 2, h: 2 },
    { id: 'tent', w: 2, h: 2 }, { id: 'campfire', w: 1, h: 1 }, { id: 'crate', w: 1, h: 1 }, { id: 'barrel', w: 1, h: 1 },
    { id: 'table', w: 2, h: 1 }, { id: 'chest', w: 1, h: 1 },
];
function sceneryFile(id) { return `scenery/${id}.png`; }
function sceneryOf(filename) { return SCENERY.find(s => sceneryFile(s.id) === filename) || null; }
function objName(img) {
    const sc = sceneryOf(img.filename);
    return sc ? t('sc.' + sc.id) : img.filename.replace(/^media_\d+_/, '');
}
function isQuarterTurned(img) { return Math.round((img.rotation || 0) / 90) % 2 !== 0; }
function imgFootprintSq(img) {
    // Size on the map in squares (after scale and rotation).
    const tm = tableMM();
    let w = Math.max(1, Math.round(img.w * (img.scale || 1) * tm.w / tm.cw));
    let h = Math.max(1, Math.round(img.h * (img.scale || 1) * tm.h / tm.ch));
    if (isQuarterTurned(img)) [w, h] = [h, w];
    return { w, h };
}
function imgBoxPx(img) {
    // On-screen box of a placed image; a quarter turn swaps its width and height.
    const wPx = img.w * viewW * (img.scale || 1), hPx = img.h * viewH * (img.scale || 1);
    const [bw, bh] = isQuarterTurned(img) ? [hPx, wPx] : [wPx, hPx];
    return { cx: img.x * viewW, cy: img.y * viewH, hw: bw / 2, hh: bh / 2 };
}

// ---------------------------------------------------------------- map rendering
let bgImage = null;
let bgLoaded = false;
const mediaImageCache = {};
const RESIZE_HANDLE = 9;

function checkBackground() {
    if (tableState?.has_background && !bgLoaded && !bgImage) {
        bgImage = new Image();
        bgImage.onload = () => { bgLoaded = true; };
        bgImage.onerror = () => { bgImage = null; };
        bgImage.src = '/api/background?' + Date.now();
    } else if (!tableState?.has_background) {
        bgLoaded = false;
        bgImage = null;
    }
}
function mediaImage(filename) {
    if (!mediaImageCache[filename]) {
        const img = new Image();
        img.src = `/api/media/${filename.split('/').map(encodeURIComponent).join('/')}`;
        mediaImageCache[filename] = img;
    }
    return mediaImageCache[filename];
}
function isVirtualFor(id) { return moveMode === 'virtual' || !!tableState?.miniatures?.[id]?.manual; }

function renderMap() {
    const ctx = mapCtx, W = viewW, H = viewH;
    if (!W || !H) return;
    const tm = tableMM();
    const cw = W / tm.cols, ch = H / tm.rows, cell = Math.min(cw, ch);
    const now = performance.now() / 1000;
    const reduce = matchMedia('(prefers-reduced-motion: reduce)').matches;
    const pulse = reduce ? 0.5 : 0.5 + 0.5 * Math.sin(now * 3);

    ctx.clearRect(0, 0, W, H);
    const felt = ctx.createRadialGradient(W / 2, H * 0.45, Math.min(W, H) * 0.1, W / 2, H / 2, Math.max(W, H) * 0.75);
    felt.addColorStop(0, '#264a3c');
    felt.addColorStop(1, '#162c23');
    ctx.fillStyle = felt;
    ctx.fillRect(0, 0, W, H);
    const hasBg = tableState?.has_background && bgLoaded && bgImage;
    if (hasBg) ctx.drawImage(bgImage, 0, 0, W, H);

    renderPlacedImages(ctx, W, H);

    // Grid: every 5th line a little stronger to make counting easier.
    for (let pass = 0; pass < 2; pass++) {
        ctx.strokeStyle = pass === 0
            ? (hasBg ? 'rgba(236,227,204,0.20)' : 'rgba(236,227,204,0.08)')
            : (hasBg ? 'rgba(236,227,204,0.38)' : 'rgba(236,227,204,0.17)');
        ctx.lineWidth = 1;
        ctx.beginPath();
        for (let c = 1; c < tm.cols; c++) {
            if ((c % 5 === 0) !== (pass === 1)) continue;
            const x = Math.round(c * cw) + 0.5;
            ctx.moveTo(x, 0); ctx.lineTo(x, H);
        }
        for (let r = 1; r < tm.rows; r++) {
            if ((r % 5 === 0) !== (pass === 1)) continue;
            const y = Math.round(r * ch) + 0.5;
            ctx.moveTo(0, y); ctx.lineTo(W, y);
        }
        ctx.stroke();
    }

    if (hover && currentTool === 'select' && !tokenDrag && !(attack && attack.phase === 'aim')) {
        const c = Math.floor(hover.x / tm.cw), r = Math.floor(hover.y / tm.ch);
        ctx.fillStyle = 'rgba(236,227,204,0.06)';
        ctx.fillRect(c * cw, r * ch, cw, ch);
    }

    renderPlacingGhost(ctx, cw, ch);
    renderFog(ctx, cw, ch, W, H);
    renderAurasAndEffects(ctx, cell, now, pulse);
    renderAttackPreview(ctx, pulse);
    renderCarriage(ctx, cell, pulse);
    renderTokens(ctx, cw, ch, cell, pulse);
    renderGhost(ctx, cw, ch, cell);
    if (window.dmGame) dmGame.render(ctx, cw, ch, cell, pulse);
}

function renderFog(ctx, cw, ch, W, H) {
    const vr = tableState?.visible_region;
    if (!vr) return;
    const x = vr.col_start * cw, y = vr.row_start * ch;
    const w = (vr.col_end - vr.col_start) * cw, h = (vr.row_end - vr.row_start) * ch;
    ctx.save();
    ctx.fillStyle = 'rgba(6,12,10,0.42)';
    ctx.beginPath();
    ctx.rect(0, 0, W, H);
    ctx.rect(x, y, w, h);
    ctx.fill('evenodd');
    ctx.strokeStyle = 'rgba(212,169,79,0.75)';
    ctx.lineWidth = 1.5;
    ctx.setLineDash([8, 5]);
    ctx.strokeRect(x + 0.5, y + 0.5, w - 1, h - 1);
    ctx.setLineDash([]);
    ctx.fillStyle = 'rgba(212,169,79,0.85)';
    ctx.font = '600 11px "Segoe UI", system-ui, sans-serif';
    ctx.textAlign = 'left';
    ctx.textBaseline = 'bottom';
    if (y > 16) ctx.fillText(t('map.players_area'), x + 4, y - 3);
    ctx.restore();
}

function renderPlacedImages(ctx, W, H) {
    for (const img of (tableState?.placed_images || [])) {
        const el = mediaImage(img.filename);
        const px = img.x * W, py = img.y * H;
        const iw = img.w * W * (img.scale || 1), ih = img.h * H * (img.scale || 1);
        if (el.complete && el.naturalWidth) {
            ctx.save();
            ctx.globalAlpha = img.opacity ?? 1;
            ctx.translate(px, py);
            ctx.rotate((img.rotation || 0) * Math.PI / 180);
            ctx.drawImage(el, -iw / 2, -ih / 2, iw, ih);
            ctx.restore();
        }
        const sel = selectedImageId === img.id;
        const box = imgBoxPx(img);
        ctx.save();
        if (sel || !img.is_visible) {
            ctx.strokeStyle = sel ? '#7fb2ee' : 'rgba(231,184,74,0.6)';
            ctx.lineWidth = sel ? 2 : 1;
            if (!sel) ctx.setLineDash([5, 4]);
            ctx.strokeRect(box.cx - box.hw, box.cy - box.hh, box.hw * 2, box.hh * 2);
            ctx.setLineDash([]);
        }
        if (!img.is_visible) {
            ctx.fillStyle = 'rgba(231,184,74,0.9)';
            ctx.font = '600 10px "Segoe UI", system-ui, sans-serif';
            ctx.textAlign = 'left';
            ctx.textBaseline = 'bottom';
            ctx.fillText(t('map.hidden_img'), box.cx - box.hw, box.cy - box.hh - 3);
        }
        if (sel && !(img.rotation || 0)) {
            for (const [cx, cy] of imageCorners(img, W, H)) {
                ctx.beginPath();
                ctx.arc(cx, cy, RESIZE_HANDLE, 0, Math.PI * 2);
                ctx.fillStyle = '#4f7fb8';
                ctx.fill();
                ctx.strokeStyle = '#fff';
                ctx.lineWidth = 2;
                ctx.stroke();
            }
        }
        ctx.restore();
    }
}
function imageCorners(img, W, H) {
    const px = img.x * W, py = img.y * H;
    const hw = img.w * W * (img.scale || 1) / 2, hh = img.h * H * (img.scale || 1) / 2;
    return [[px - hw, py - hh, 'nw'], [px + hw, py - hh, 'ne'], [px - hw, py + hh, 'sw'], [px + hw, py + hh, 'se']];
}

function renderPlacingGhost(ctx, cw, ch) {
    if (!placing || placing.kind !== 'scenery' || !hover) return;
    const s = snapRect(hover.x, hover.y, placing.w, placing.h);
    const [x, y] = mmToPx(s.x, s.y);
    const el = mediaImage(sceneryFile(placing.value));
    const w = placing.w * cw, h = placing.h * ch;
    ctx.save();
    ctx.globalAlpha = 0.6;
    if (el.complete && el.naturalWidth) ctx.drawImage(el, x - w / 2, y - h / 2, w, h);
    ctx.globalAlpha = 1;
    ctx.strokeStyle = 'rgba(212,169,79,0.9)';
    ctx.setLineDash([5, 4]);
    ctx.strokeRect(x - w / 2, y - h / 2, w, h);
    ctx.restore();
}

function renderAurasAndEffects(ctx, cell, now, pulse) {
    for (const aura of (tableState?.auras || [])) {
        const mini = tableState.miniatures?.[String(aura.mini_id)];
        if (!mini) continue;
        const [x, y] = mmToPx(mini.x_mm, mini.y_mm);
        const radius = (mini.size_cells || 1) * (aura.radius_mult || 2) * cell * (0.96 + 0.04 * pulse);
        const c = aura.color || [255, 215, 90];
        const g = ctx.createRadialGradient(x, y, radius * 0.15, x, y, radius);
        g.addColorStop(0, rgb(c, 0.38));
        g.addColorStop(0.6, rgb(c, 0.12));
        g.addColorStop(1, rgb(c, 0));
        ctx.beginPath(); ctx.fillStyle = g; ctx.arc(x, y, radius, 0, Math.PI * 2); ctx.fill();
        ctx.beginPath(); ctx.strokeStyle = rgb(c, 0.85); ctx.lineWidth = 2;
        if (aura.kind === 'debuff') ctx.setLineDash([6, 5]);
        ctx.arc(x, y, radius, 0, Math.PI * 2); ctx.stroke();
        ctx.setLineDash([]);
    }
    for (const eff of (tableState?.active_effects || [])) {
        const alpha = Math.max(0, Math.min(1, (eff.remaining || 0) / 1.2));
        if (alpha <= 0) continue;
        const p = eff.params || {};
        const shape = { color: p.color || [255, 255, 255], ox: eff.target_x, oy: eff.target_y, theta: (p.source_theta_deg || 0) * Math.PI / 180 };
        if (eff.type === 'cone') Object.assign(shape, { type: 'cone', len: p.length_mm || 200, half: (p.angle_spread_deg || 53.13) * Math.PI / 360 });
        else if (eff.type === 'line') Object.assign(shape, { type: 'line', len: p.length_mm || 300, width: p.width_mm || 50 });
        else Object.assign(shape, { type: 'circle', radius: p.radius_mm || 150 });
        drawAreaShape(ctx, shape, 0.22 * alpha, 0.9 * alpha, false);
    }
}

function drawAreaShape(ctx, s, fillA, strokeA, dashed) {
    const [x, y] = mmToPx(s.ox, s.oy);
    ctx.save();
    ctx.fillStyle = rgb(s.color, fillA);
    ctx.strokeStyle = rgb(s.color, strokeA);
    ctx.lineWidth = 2;
    if (dashed) ctx.setLineDash([7, 5]);
    ctx.beginPath();
    if (s.type === 'cone') {
        ctx.moveTo(x, y);
        ctx.arc(x, y, mmLenToPx(s.len), s.theta - s.half, s.theta + s.half);
        ctx.closePath();
    } else if (s.type === 'line') {
        const w = mmLenToPx(s.width);
        ctx.translate(x, y);
        ctx.rotate(s.theta);
        ctx.rect(0, -w / 2, mmLenToPx(s.len), w);
    } else {
        ctx.arc(x, y, mmLenToPx(s.radius), 0, Math.PI * 2);
    }
    ctx.fill();
    ctx.stroke();
    ctx.restore();
}

function renderCarriage(ctx, cell, pulse) {
    const cnc = tableState?.cnc;
    if (!cnc?.connected || cnc.x_mm == null) return;
    if (cnc.path?.length > 1) {
        ctx.save();
        ctx.strokeStyle = cnc.phase === 'drag' ? 'rgba(224,81,58,0.85)' : 'rgba(236,227,204,0.35)';
        ctx.lineWidth = cnc.phase === 'drag' ? 2.5 : 1.5;
        ctx.setLineDash(cnc.phase === 'drag' ? [7, 5] : [3, 5]);
        ctx.beginPath();
        cnc.path.forEach(([x, y], i) => { const [px, py] = mmToPx(x, y); i ? ctx.lineTo(px, py) : ctx.moveTo(px, py); });
        ctx.stroke();
        ctx.restore();
    }
    const [x, y] = mmToPx(cnc.x_mm, cnc.y_mm);
    const r = cell * 0.36;
    ctx.save();
    if (cnc.engaged) {
        ctx.fillStyle = `rgba(224,81,58,${0.25 + 0.2 * pulse})`;
        ctx.beginPath(); ctx.arc(x, y, r * 1.5, 0, Math.PI * 2); ctx.fill();
    }
    ctx.strokeStyle = cnc.engaged ? '#e0513a' : 'rgba(212,169,79,0.7)';
    ctx.lineWidth = 2;
    if (!cnc.engaged) ctx.setLineDash([4, 3]);
    ctx.beginPath(); ctx.arc(x, y, r, 0, Math.PI * 2); ctx.stroke();
    ctx.setLineDash([]);
    ctx.beginPath();
    ctx.moveTo(x - r * 1.35, y); ctx.lineTo(x - r * 0.55, y);
    ctx.moveTo(x + r * 0.55, y); ctx.lineTo(x + r * 1.35, y);
    ctx.moveTo(x, y - r * 1.35); ctx.lineTo(x, y - r * 0.55);
    ctx.moveTo(x, y + r * 0.55); ctx.lineTo(x, y + r * 1.35);
    ctx.stroke();
    ctx.restore();
}

function drawTokenDisc(ctx, px, py, r, color, name, theta, opts = {}) {
    ctx.save();
    ctx.globalAlpha = opts.alpha ?? 1;
    ctx.shadowColor = 'rgba(0,0,0,0.5)';
    ctx.shadowBlur = 6;
    ctx.shadowOffsetY = 2;
    ctx.beginPath();
    ctx.arc(px, py, r, 0, Math.PI * 2);
    ctx.fillStyle = rgb(color);
    ctx.fill();
    ctx.shadowColor = 'transparent';
    ctx.lineWidth = opts.selected ? 3 : 2;
    ctx.strokeStyle = opts.selected ? '#d4a94f' : 'rgba(236,227,204,0.85)';
    ctx.stroke();
    const a = (theta || 0) * Math.PI / 180;
    ctx.beginPath();
    ctx.moveTo(px + Math.cos(a) * (r + 7), py + Math.sin(a) * (r + 7));
    ctx.lineTo(px + Math.cos(a + 0.35) * (r + 1), py + Math.sin(a + 0.35) * (r + 1));
    ctx.lineTo(px + Math.cos(a - 0.35) * (r + 1), py + Math.sin(a - 0.35) * (r + 1));
    ctx.closePath();
    ctx.fillStyle = opts.selected ? '#d4a94f' : 'rgba(236,227,204,0.9)';
    ctx.fill();
    if (r >= 9 && name) {
        ctx.fillStyle = luminance(color) > 0.6 ? 'rgba(20,20,20,0.85)' : 'rgba(255,255,255,0.92)';
        ctx.font = `600 ${Math.round(r * 0.95)}px "Palatino Linotype", Palatino, Georgia, serif`;
        ctx.textAlign = 'center';
        ctx.textBaseline = 'middle';
        ctx.fillText(name.trim().charAt(0).toUpperCase(), px, py + 1);
    }
    ctx.restore();
}

function renderTokens(ctx, cw, ch, cell, pulse) {
    const minis = Object.entries(tableState?.miniatures || {});
    minis.sort((a, b) => (b[1].size_cells || 1) - (a[1].size_cells || 1));
    const cnc = tableState?.cnc || {};
    const targeted = new Set(attack ? attack.targets.filter(x => x.hit).map(x => x.id) : []);
    for (const [idStr, mini] of minis) {
        const id = parseInt(idStr);
        if (tokenDrag?.moved && tokenDrag.id === id) continue;
        const [px, py] = mmToPx(mini.x_mm, mini.y_mm);
        const size = mini.size_cells || 1;
        const n = footprintCells(size);
        const r = cell * 0.42 * Math.max(0.5, size);
        const selected = id === selectedMiniId;

        if (selected) {
            ctx.fillStyle = 'rgba(212,169,79,0.14)';
            ctx.fillRect(px - n * cw / 2, py - n * ch / 2, n * cw, n * ch);
            ctx.strokeStyle = 'rgba(212,169,79,0.7)';
            ctx.lineWidth = 1.5;
            ctx.strokeRect(px - n * cw / 2 + 0.75, py - n * ch / 2 + 0.75, n * cw - 1.5, n * ch - 1.5);
        }
        if ((cnc.held_mini === id && cnc.engaged) || targeted.has(id)) {
            ctx.beginPath();
            ctx.arc(px, py, r + 5 + 2 * pulse, 0, Math.PI * 2);
            ctx.strokeStyle = `rgba(224,81,58,${0.55 + 0.4 * pulse})`;
            ctx.lineWidth = targeted.has(id) ? 3.5 : 2.5;
            ctx.stroke();
        }
        if (mini.manual) {
            ctx.beginPath();
            ctx.arc(px, py, r + 4, 0, Math.PI * 2);
            ctx.strokeStyle = 'rgba(105,198,207,0.9)';
            ctx.lineWidth = 1.5;
            ctx.setLineDash([3, 3]);
            ctx.stroke();
            ctx.setLineDash([]);
        }
        drawTokenDisc(ctx, px, py, r, mini.color, mini.name, mini.theta_deg, { selected, alpha: mini.hp === 0 ? 0.55 : 1 });

        ctx.font = '600 12px "Palatino Linotype", Palatino, Georgia, serif';
        const label = mini.name || `#${id}`;
        const tw = ctx.measureText(label).width;
        const ly = py - r - 12;
        ctx.fillStyle = 'rgba(16,28,23,0.78)';
        ctx.beginPath();
        ctx.roundRect ? ctx.roundRect(px - tw / 2 - 5, ly - 8, tw + 10, 16, 8) : ctx.rect(px - tw / 2 - 5, ly - 8, tw + 10, 16);
        ctx.fill();
        ctx.fillStyle = selected ? '#f0d58c' : '#ece3cc';
        ctx.textAlign = 'center';
        ctx.textBaseline = 'middle';
        ctx.fillText(label, px, ly + 0.5);

        if (mini.hp != null && mini.max_hp) {
            const pct = Math.max(0, Math.min(1, mini.hp / mini.max_hp));
            const bw = Math.max(24, r * 1.7), by = py + r + 6;
            ctx.fillStyle = 'rgba(16,28,23,0.85)';
            ctx.fillRect(px - bw / 2 - 1, by - 1, bw + 2, 6);
            ctx.fillStyle = pct > 0.5 ? '#7fc98f' : pct > 0.25 ? '#e7b84a' : '#e0513a';
            ctx.fillRect(px - bw / 2, by, bw * pct, 4);
        }
        if (mini.conditions?.length) {
            ctx.fillStyle = '#e7b84a';
            ctx.beginPath();
            ctx.arc(px + r * 0.75, py - r * 0.75, 4, 0, Math.PI * 2);
            ctx.fill();
        }
    }
}

function renderGhost(ctx, cw, ch, cell) {
    let g = null;
    if (tokenDrag?.moved && tokenDrag.target) g = { id: tokenDrag.id, ...tokenDrag.target };
    else if (pendingMove) g = pendingMove;
    if (!g) return;
    const mini = tableState?.miniatures?.[g.id];
    if (!mini) return;
    const virtual = isVirtualFor(g.id);
    const tint = virtual ? '105,198,207' : '212,169,79';
    const [sx, sy] = mmToPx(mini.x_mm, mini.y_mm);
    const [tx, ty] = mmToPx(g.x, g.y);
    const size = mini.size_cells || 1;
    const n = footprintCells(size);
    ctx.save();
    ctx.strokeStyle = `rgba(${tint},0.9)`;
    ctx.lineWidth = 2;
    ctx.setLineDash([6, 5]);
    ctx.beginPath(); ctx.moveTo(sx, sy); ctx.lineTo(tx, ty); ctx.stroke();
    ctx.setLineDash([]);
    ctx.fillStyle = `rgba(${tint},0.14)`;
    ctx.fillRect(tx - n * cw / 2, ty - n * ch / 2, n * cw, n * ch);
    ctx.restore();
    if (tokenDrag?.moved) drawTokenDisc(ctx, sx, sy, cell * 0.42 * Math.max(0.5, size), mini.color, mini.name, mini.theta_deg, { alpha: 0.3 });
    drawTokenDisc(ctx, tx, ty, cell * 0.42 * Math.max(0.5, size), mini.color, mini.name, mini.theta_deg, { alpha: 0.6, selected: true });
    const text = fmtSq(squaresBetween(mini.x_mm, mini.y_mm, g.x, g.y));
    ctx.save();
    ctx.font = '700 12px "Segoe UI", system-ui, sans-serif';
    const w = ctx.measureText(text).width + 12;
    const lx = (sx + tx) / 2, ly = (sy + ty) / 2;
    ctx.fillStyle = 'rgba(16,28,23,0.9)';
    ctx.fillRect(lx - w / 2, ly - 10, w, 20);
    ctx.fillStyle = `rgb(${tint})`;
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.fillText(text, lx, ly + 0.5);
    ctx.restore();
}

// ---------------------------------------------------------------- map interaction
function hitToken(p) {
    const tm = tableMM();
    let best = null, bestSize = Infinity;
    for (const [idStr, m] of Object.entries(tableState?.miniatures || {})) {
        const n = footprintCells(m.size_cells);
        if (Math.abs(p.x - m.x_mm) <= n * tm.cw / 2 && Math.abs(p.y - m.y_mm) <= n * tm.ch / 2) {
            const s = (m.size_cells || 1) - (parseInt(idStr) === selectedMiniId ? 0.01 : 0);
            if (s < bestSize) { best = parseInt(idStr); bestSize = s; }
        }
    }
    return best;
}
function hitImage(px) {
    const imgs = [...(tableState?.placed_images || [])].reverse();
    for (const img of imgs) {
        const b = imgBoxPx(img);
        if (Math.abs(px.x - b.cx) <= b.hw && Math.abs(px.y - b.cy) <= b.hh) return img;
    }
    return null;
}
function hitImageHandle(px, touch) {
    if (selectedImageId === null) return null;
    const img = (tableState?.placed_images || []).find(i => i.id === selectedImageId);
    if (!img || img.rotation) return null;
    const reach = touch ? 22 : RESIZE_HANDLE + 4;
    for (const [cx, cy, corner] of imageCorners(img, viewW, viewH)) {
        if (Math.hypot(px.x - cx, px.y - cy) <= reach) return { img, corner };
    }
    return null;
}

function selectToken(id) {
    if (selectedMiniId !== id) {
        selectedMiniId = id;
        pendingMove = null;
        updateBanner();
        updateUI(true);
    }
}

mapCanvas.addEventListener('pointerdown', (e) => {
    if (currentTool !== 'select' || !tableState) return;
    const p = eventMm(e), px = eventPx(e);
    mapCanvas.setPointerCapture(e.pointerId);
    hideCard();

    if (window.dmGame && dmGame.pointerDown(p, e)) return;   // combat targeting / placing monsters (dm_game.js)
    if (attack && attack.phase === 'aim') { aimAttack(p); return; }
    if (placing) { placeAt(p); return; }

    const handle = hitImageHandle(px, e.pointerType === 'touch');
    if (handle) {
        imageDrag = { img: handle.img, mode: handle.corner, start: { ...handle.img }, lastSent: 0 };
        return;
    }
    const tok = hitToken(p);
    if (tok !== null) {
        selectedImageId = null;
        selectToken(tok);
        tokenDrag = { id: tok, sx: e.clientX, sy: e.clientY, moved: false, target: null };
        return;
    }
    const img = hitImage(px);
    if (img) {
        selectedImageId = img.id;
        imageDrag = { img, mode: 'move', offX: img.x - px.x / viewW, offY: img.y - px.y / viewH, lastSent: 0 };
        sigs.placed = null;
        return;
    }
    if (selectedImageId !== null) { selectedImageId = null; sigs.placed = null; }

    const mini = selectedMiniId !== null ? tableState.miniatures?.[selectedMiniId] : null;
    if (!mini) return;
    const target = snapCenter(p.x, p.y, mini.size_cells);
    if (isVirtualFor(selectedMiniId)) {
        moveToken(selectedMiniId, target);
    } else if (pendingMove && pendingMove.id === selectedMiniId &&
               Math.abs(pendingMove.x - target.x) < 1 && Math.abs(pendingMove.y - target.y) < 1) {
        confirmPending();
    } else {
        pendingMove = { id: selectedMiniId, ...target };
        updateBanner();
    }
});

mapCanvas.addEventListener('pointermove', (e) => {
    if (!tableState) return;
    const p = eventMm(e), px = eventPx(e);
    hover = p;
    markRulers(p.x, p.y);
    if (window.dmGame && dmGame.pointerMove(p)) { updateReadout(); return; }
    if (attack && attack.phase === 'aim') {
        attack.aim = p;
        computeTargets();
        hideCard();
        updateReadout();
        return;
    }
    if (tokenDrag) {
        if (!tokenDrag.moved && Math.hypot(e.clientX - tokenDrag.sx, e.clientY - tokenDrag.sy) > 6) {
            tokenDrag.moved = true;
            pendingMove = null;
            updateBanner();
            hideCard();
        }
        if (tokenDrag.moved) {
            const mini = tableState.miniatures?.[tokenDrag.id];
            tokenDrag.target = snapCenter(p.x, p.y, mini?.size_cells);
        }
    } else if (imageDrag) {
        dragImage(px);
    } else if (currentTool === 'select') {
        const tok = hitToken(p);
        const img = tok === null ? hitImage(px) : null;
        mapCanvas.style.cursor = hitImageHandle(px) ? 'nwse-resize'
            : (tok !== null || img) ? 'grab' : (selectedMiniId !== null || placing) ? 'crosshair' : 'default';
        if (tipsOn && !placing && e.pointerType !== 'touch') {
            if (tok !== null) showCard(tokenCardHtml(tok), e.clientX, e.clientY);
            else if (img) showCard(imageCardHtml(img), e.clientX, e.clientY);
            else hideCard();
        }
    }
    updateReadout();
});

mapCanvas.addEventListener('pointerleave', () => { hover = null; markRulers(null, null); updateReadout(); hideCard(); });

function endPointer() {
    if (tokenDrag) {
        const d = tokenDrag;
        tokenDrag = null;
        if (d.moved && d.target) {
            const m = tableState?.miniatures?.[d.id];
            if (m && (Math.abs(m.x_mm - d.target.x) > 1 || Math.abs(m.y_mm - d.target.y) > 1)) moveToken(d.id, d.target);
        }
    }
    if (imageDrag) {
        const d = imageDrag;
        imageDrag = null;
        const img = d.img;
        apiPost('/api/image/update', { image_id: img.id, x: img.x, y: img.y, w: img.w, h: img.h });
    }
}
mapCanvas.addEventListener('pointerup', endPointer);
mapCanvas.addEventListener('pointercancel', () => { tokenDrag = null; imageDrag = null; });

function dragImage(px) {
    const d = imageDrag, img = d.img;
    const mx = px.x / viewW, my = px.y / viewH;
    if (d.mode === 'move') {
        img.x = mx + d.offX;
        img.y = my + d.offY;
        if (sceneryOf(img.filename)) {
            // Scenery stays on the grid.
            const tm = tableMM(), fp = imgFootprintSq(img);
            const s = snapRect(img.x * tm.w, img.y * tm.h, fp.w, fp.h);
            img.x = s.x / tm.w; img.y = s.y / tm.h;
        }
    } else {
        const s = d.start, sc = s.scale || 1;
        // Opposite corner stays put; sizes are stored unscaled.
        const ox = d.mode.includes('w') ? s.x + s.w * sc / 2 : s.x - s.w * sc / 2;
        const oy = d.mode.includes('n') ? s.y + s.h * sc / 2 : s.y - s.h * sc / 2;
        const w = Math.max(0.02, Math.abs(mx - ox)), h = Math.max(0.02, Math.abs(my - oy));
        img.w = w / sc; img.h = h / sc;
        img.x = (mx + ox) / 2; img.y = (my + oy) / 2;
    }
    const now = Date.now();
    if (now - d.lastSent > 70) {
        d.lastSent = now;
        apiPost('/api/image/update', { image_id: img.id, x: img.x, y: img.y, w: img.w, h: img.h });
    }
}

function updateReadout() {
    const el = $('readout');
    if (!hover || currentTool !== 'select') { el.hidden = true; return; }
    let text = cellName(hover.x, hover.y);
    const mini = selectedMiniId !== null ? tableState?.miniatures?.[selectedMiniId] : null;
    if (mini && !tokenDrag && !(attack && attack.phase === 'aim')) {
        const tgt = snapCenter(hover.x, hover.y, mini.size_cells);
        text = t('readout.from', { cell: text, dist: fmtSq(squaresBetween(mini.x_mm, mini.y_mm, tgt.x, tgt.y)), name: mini.name });
    }
    el.textContent = text;
    el.hidden = false;
}

function tokenCardHtml(id) {
    const m = tableState.miniatures?.[id];
    const ch = tableState.characters?.[id];
    if (!m) return '';
    let html = `<div class="tt-title"><span class="tt-dot" style="background:${rgb(m.color)}"></span>${esc(m.name)}</div>`;
    html += `<div class="tt-row"><span>${kindLabel(ch?.char_type)}${ch ? ', ' + esc(sizeLabel(ch.size_cells).toLowerCase()) : ''}</span><span>#${id}</span></div>`;
    if (ch) {
        const pct = ch.max_hp ? ch.hp / ch.max_hp : 1;
        html += `<div class="tt-row"><span>${t('card.hp')}</span><b>${ch.hp} / ${ch.max_hp}${ch.temp_hp ? ` +${ch.temp_hp}` : ''}</b></div>`;
        html += `<div class="tt-bar"><i class="${hpClass(pct)}" style="width:${Math.max(0, pct * 100)}%"></i></div>`;
        html += `<div class="tt-row"><span>${t('card.ac')} <b>${ch.ac}</b></span><span>${t('card.speed')} <b>${fmtNumber(ftToUnit(ch.speed_ft))} ${t('unit.' + units)}</b></span></div>`;
        if (ch.conditions?.length) html += `<div class="tt-row"><span style="color:#f3d9a0">${ch.conditions.map(c => esc(condLabel(c))).join(', ')}</span></div>`;
    } else {
        html += `<div class="tt-row"><span>${t('hover.no_sheet')}</span></div>`;
    }
    const where = m.manual ? t('card.fixed') : m.seen ? t('card.on_camera') : t('card.not_seen');
    html += `<div class="tt-row"><span>${t('card.square')} <b>${cellName(m.x_mm, m.y_mm)}</b></span></div>`;
    html += `<div class="tt-hint">${esc(where)}<br>${t('hover.token_hint')}</div>`;
    return html;
}
function imageCardHtml(img) {
    const fp = imgFootprintSq(img), tm = tableMM();
    return `<div class="tt-title">${esc(objName(img))}</div>
        <div class="tt-row"><span>${t('obj.footprint', { w: fp.w, h: fp.h })}</span><span>${cellName(img.x * tm.w, img.y * tm.h)}</span></div>
        <div class="tt-row"><span>${img.is_visible ? t('obj.visible') : t('obj.hidden')}</span></div>
        <div class="tt-hint">${t('obj.drag_hint')}</div>`;
}

// Drops from the roster, presets, scenery and media library
tableArea.addEventListener('dragover', (e) => { e.preventDefault(); e.dataTransfer.dropEffect = 'copy'; });
tableArea.addEventListener('drop', (e) => {
    e.preventDefault();
    const payload = e.dataTransfer.getData('text/plain');
    if (!payload || !tableState) return;
    const p = eventMm(e);
    const i = payload.indexOf(':');
    const kind = payload.slice(0, i), value = payload.slice(i + 1);
    placing = { kind, value, ...placeMeta(kind, value) };
    placeAt(p);
});
function placeMeta(kind, value) {
    if (kind === 'char') {
        const ch = tableState?.characters?.[value];
        return { label: ch?.name || `#${value}`, size: ch?.size_cells || 1 };
    }
    if (kind === 'preset') {
        const pr = (tableState?.presets || []).find(x => x.name === value);
        return { label: value, size: pr?.size_cells || 1 };
    }
    if (kind === 'scenery') {
        const sc = SCENERY.find(s => s.id === value);
        return { label: t('sc.' + value), w: sc?.w || 1, h: sc?.h || 1 };
    }
    return { label: value.replace(/^media_\d+_/, ''), size: 1 };
}
function inPlayerArea(x, y) {
    const vr = tableState?.visible_region, tm = tableMM();
    if (!vr) return true;
    const c = Math.floor(x / tm.cw), r = Math.floor(y / tm.ch);
    return vr.col_start <= c && c < vr.col_end && vr.row_start <= r && r < vr.row_end;
}
async function placeAt(p) {
    const pl = placing;
    placing = null;
    updateBanner();
    sigs.scenery = null;
    if (!pl) return;
    const tm = tableMM();
    if (pl.kind === 'media' || pl.kind === 'scenery') {
        let x = p.x, y = p.y, w = 0.08, h = 0.08 * tm.w / tm.h, file = pl.value;
        if (pl.kind === 'scenery') {
            const s = snapRect(p.x, p.y, pl.w, pl.h);
            x = s.x; y = s.y;
            w = pl.w * tm.cw / tm.w; h = pl.h * tm.ch / tm.h;
            file = sceneryFile(pl.value);
        }
        const visible = inPlayerArea(x, y);
        await apiPost('/api/image/place', { filename: file, x: x / tm.w, y: y / tm.h, w, h, is_visible: visible });
        log(t('log.placed_image', { name: pl.label }) + (visible ? '' : t('log.hidden_suffix')));
        armedMedia = null;
        sigs.media = null;
        return;
    }
    const s = snapCenter(p.x, p.y, pl.size);
    if (pl.kind === 'char') {
        await apiPost('/api/mini/place', { marker_id: parseInt(pl.value), x_mm: s.x, y_mm: s.y });
        selectToken(parseInt(pl.value));
        log(t('log.placed', { name: pl.label, cell: cellName(s.x, s.y) }));
    } else if (pl.kind === 'preset') {
        const r = await apiPost('/api/presets/load', { name: pl.value, x_mm: s.x, y_mm: s.y });
        if (r) { selectToken(r.marker_id); log(t('log.added', { name: pl.label, id: r.marker_id })); }
    }
}
function startPlacing(kind, value) {
    pendingMove = null;
    cancelAttack();
    setTool('select');
    placing = { kind, value, ...placeMeta(kind, value) };
    closeDrawers();
    updateBanner();
}

// ---------------------------------------------------------------- movement commands
// Token commands go out one at a time so a quick move-then-nudge arrives in that order.
let commandChain = Promise.resolve();
function inOrder(fn) {
    commandChain = commandChain.then(fn, fn);
    return commandChain;
}

function moveToken(id, target) { return inOrder(() => sendMove(id, target)); }
async function sendMove(id, target) {
    const mini = tableState?.miniatures?.[id];
    if (!mini) return;
    pendingMove = null;
    updateBanner();
    const where = cellName(target.x, target.y);
    if (isVirtualFor(id)) {
        mini.x_mm = target.x; mini.y_mm = target.y; mini.manual = true;
        await apiPost('/api/mini/move_virtual', { marker_id: id, x_mm: target.x, y_mm: target.y });
        log(t('log.moved_virtual', { name: mini.name, cell: where }));
    } else {
        const r = await apiPost('/api/move', { mini_id: id, x_mm: target.x, y_mm: target.y });
        if (r) log(t('log.queued', { name: mini.name, cell: where }));
    }
}
function confirmPending() {
    if (!pendingMove) return;
    moveToken(pendingMove.id, pendingMove);
}
function cancelPending() { pendingMove = null; updateBanner(); }

function doNudge(dir) {
    if (selectedMiniId === null) return needSelection();
    const body = { mini_id: selectedMiniId, direction: dir, step: nudgeStep };
    const url = isVirtualFor(selectedMiniId) ? '/api/mini/nudge_virtual' : '/api/nudge';
    return inOrder(() => apiPost(url, body));
}
function doRotate(dir) {
    if (selectedMiniId === null) return needSelection();
    const degrees = parseInt($('rot-degrees').value) || 45;
    const body = { mini_id: selectedMiniId, direction: dir, degrees };
    const url = isVirtualFor(selectedMiniId) ? '/api/mini/rotate_virtual' : '/api/rotate';
    return inOrder(() => apiPost(url, body));
}
async function doFaceTarget() {
    if (selectedMiniId === null) return needSelection();
    const tid = $('face-target').value;
    if (!tid) { toast(t('toast.pick_face')); return; }
    await apiPost('/api/face_target', { mini_id: selectedMiniId, target_mini_id: parseInt(tid), virtual: isVirtualFor(selectedMiniId) });
    log(t('log.face', { a: miniName(selectedMiniId), b: miniName(tid) }));
}
function needSelection(msgKey = 'toast.select_first') {
    toast(t(msgKey));
    const card = $('token-card');
    card.animate?.([{ background: 'rgba(212,169,79,0.18)' }, { background: 'transparent' }], { duration: 700 });
}
function setMoveMode(mode) {
    moveMode = mode;
    document.querySelectorAll('[data-mode]').forEach(b => b.setAttribute('aria-pressed', b.dataset.mode === mode));
    pendingMove = null;
    updateBanner();
    updateModeHint();
    log(t(mode === 'virtual' ? 'log.mode_virtual' : 'log.mode_magnet'));
}
function updateModeHint() {
    const cnc = tableState?.cnc;
    $('mode-hint').textContent = t(moveMode === 'virtual' ? 'move.hint_virtual' : cnc?.connected ? 'move.hint_magnet' : 'move.hint_offline');
}
async function resumeTracking() {
    if (selectedMiniId === null) return;
    await apiPost('/api/mini/tracking', { mini_id: selectedMiniId, enabled: true });
    log(t('log.follow', { name: miniName(selectedMiniId) }));
}

function updateBanner() {
    const el = $('banner');
    if (attack && attack.phase === 'aim') {
        const key = attack.spell.shape === 'circle' ? 'banner.aim_point' : 'banner.aim';
        el.className = 'banner';
        el.innerHTML = `<span>${esc(t(key, { spell: spellName(attack.spell) }))}</span><button class="btn sm" data-banner="cancel-attack">${t('banner.cancel')}</button>`;
        el.hidden = false;
        return;
    }
    if (placing) {
        el.className = 'banner';
        el.innerHTML = `<span>${esc(t('banner.place', { name: placing.label }))}</span><button class="btn sm" data-banner="cancel-place">${t('banner.cancel')}</button>`;
        el.hidden = false;
        return;
    }
    if (pendingMove) {
        const mini = tableState?.miniatures?.[pendingMove.id];
        if (!mini) { pendingMove = null; el.hidden = true; return; }
        const offline = !tableState?.cnc?.connected;
        const dist = fmtSq(squaresBetween(mini.x_mm, mini.y_mm, pendingMove.x, pendingMove.y));
        el.className = 'banner';
        el.innerHTML = `<span><strong>${esc(t('banner.move', { name: mini.name, cell: cellName(pendingMove.x, pendingMove.y) }))}</strong> <span class="muted">${esc(t('banner.with_magnet', { dist }))}</span></span>
            ${offline ? `<span class="small" style="color:#f5c2b7">${t('banner.offline')}</span><button class="btn sm" data-banner="map-only">${t('banner.map_only')}</button>` : ''}
            <button class="btn sm primary" data-banner="go" ${offline ? 'disabled' : ''}>${t('banner.go')}</button>
            <button class="btn sm ghost" data-banner="cancel">${t('banner.cancel')}</button>`;
        el.hidden = false;
        return;
    }
    el.hidden = true;
}
$('banner').addEventListener('click', (e) => {
    const a = e.target.closest('[data-banner]')?.dataset.banner;
    if (a === 'go') confirmPending();
    else if (a === 'cancel') cancelPending();
    else if (a === 'cancel-place') { placing = null; sigs.scenery = null; sigs.media = null; updateBanner(); }
    else if (a === 'cancel-attack') cancelAttack();
    else if (a === 'map-only') { const p = pendingMove; setMoveMode('virtual'); if (p) moveToken(p.id, p); }
});

// ---------------------------------------------------------------- area attacks
const CONE_HALF = Math.atan(0.5);   // a 5e cone is as wide as it is long
const SPELLS = [
    { id: 'dragon_breath', shape: 'cone', size: 6, dice: '16d6', dmg: 'fire', save: 'DEX', color: [255, 110, 20] },
    { id: 'burning_hands', shape: 'cone', size: 3, dice: '3d6', dmg: 'fire', save: 'DEX', color: [255, 150, 40] },
    { id: 'cone_of_cold', shape: 'cone', size: 12, dice: '8d8', dmg: 'cold', save: 'CON', color: [190, 225, 255] },
    { id: 'fireball', shape: 'circle', size: 4, dice: '8d6', dmg: 'fire', save: 'DEX', color: [255, 80, 20] },
    { id: 'shatter', shape: 'circle', size: 2, dice: '3d8', dmg: 'thunder', save: 'CON', color: [170, 150, 255] },
    { id: 'lightning_bolt', shape: 'line', size: 20, width: 1, dice: '8d6', dmg: 'lightning', save: 'DEX', color: [120, 170, 255] },
    { id: 'spirit_guardians', shape: 'self', size: 3, dice: '3d8', dmg: 'radiant', save: 'WIS', color: [235, 220, 140] },
];
function spellName(spell) { return t('spell.' + spell.id); }
function spellShapeText(spell) {
    const d = fmtSq(spell.size);
    return t({ cone: 'area.cone', circle: 'area.radius', line: 'area.line', self: 'area.self' }[spell.shape], { d });
}
function spellDamageText(spell) {
    const type = spell.dmg && spell.dmg !== 'none' ? ' ' + t('dmg.' + spell.dmg) : '';
    return `${spell.dice}${type}`;
}
function buildSpells() {
    $('spells').innerHTML = SPELLS.map((s, i) =>
        `<button class="spell" data-spell="${i}" data-tip="tip.spell"><b><i style="background:${rgb(s.color)}"></i>${esc(spellName(s))}</b>
            <span>${esc(spellShapeText(s))}, ${esc(spellDamageText(s))}</span>
            <span class="meta">${s.save ? esc(t('area.save_half', { ab: t('ab.' + s.save) })) : ''}</span></button>`).join('');
    $('ca-size-label').textContent = t('area.size', { unit: t('unit.' + units) });
}
$('spells').addEventListener('click', (e) => {
    const b = e.target.closest('[data-spell]');
    if (b) startAttack(SPELLS[parseInt(b.dataset.spell)]);
});
$('ca-aim').addEventListener('click', () => {
    const size = Math.max(0.5, unitToSquares(parseFloat($('ca-size').value) || 0));
    startAttack({
        id: 'custom', shape: $('ca-shape').value, size, width: 1, dice: $('ca-damage').value.trim() || '0',
        dmg: 'none', save: $('ca-save').value, color: hexToRgb($('ca-color').value),
    });
});

function startAttack(spell) {
    if (selectedMiniId === null || !tableState?.miniatures?.[selectedMiniId]) return needSelection('atk.need_caster');
    pendingMove = null;
    placing = null;
    if (currentTool !== 'select') setTool('select');
    attack = { spell, casterId: selectedMiniId, phase: spell.shape === 'self' ? 'resolve' : 'aim', aim: null, targets: [], dice: spell.dice, roll: null };
    closeDrawers();
    if (attack.phase === 'resolve') enterResolve();
    updateBanner();
}
function cancelAttack() {
    if (!attack) return;
    attack = null;
    $('attack').hidden = true;
    updateBanner();
}
function aimAttack(p) {
    attack.aim = p;
    enterResolve();
}
function enterResolve() {
    attack.phase = 'resolve';
    computeTargets();
    rollAttack();
    updateBanner();
    renderAttackPanel();
}

function attackShape() {
    if (!attack) return null;
    const tm = tableMM();
    const caster = tableState?.miniatures?.[attack.casterId];
    if (!caster) return null;
    const s = attack.spell, color = s.color;
    if (s.shape === 'self') {
        const n = footprintCells(caster.size_cells);
        return { type: 'circle', color, ox: caster.x_mm, oy: caster.y_mm, radius: s.size * tm.cw + n * tm.cw / 2 };
    }
    if (!attack.aim) return null;
    if (s.shape === 'circle') {
        // Spell points of origin sit on grid intersections.
        const cx = Math.round(attack.aim.x / tm.cw) * tm.cw, cy = Math.round(attack.aim.y / tm.ch) * tm.ch;
        return { type: 'circle', color, ox: cx, oy: cy, radius: s.size * tm.cw };
    }
    const theta = Math.atan2(attack.aim.y - caster.y_mm, attack.aim.x - caster.x_mm);
    if (s.shape === 'cone') return { type: 'cone', color, ox: caster.x_mm, oy: caster.y_mm, theta, len: s.size * tm.cw, half: CONE_HALF };
    return { type: 'line', color, ox: caster.x_mm, oy: caster.y_mm, theta, len: s.size * tm.cw, width: (s.width || 1) * tm.cw };
}
function pointInShape(sh, x, y) {
    const dx = x - sh.ox, dy = y - sh.oy;
    if (sh.type === 'circle') return Math.hypot(dx, dy) <= sh.radius + 0.01;
    const along = dx * Math.cos(sh.theta) + dy * Math.sin(sh.theta);
    const across = -dx * Math.sin(sh.theta) + dy * Math.cos(sh.theta);
    if (sh.type === 'line') return along >= 0 && along <= sh.len && Math.abs(across) <= sh.width / 2;
    const dist = Math.hypot(dx, dy);
    if (dist > sh.len || along <= 0) return false;
    return Math.abs(Math.atan2(across, along)) <= sh.half + 0.001;
}
function tokenInShape(sh, mini) {
    // A creature is caught if any part of its space is in the area: test points across its footprint.
    const tm = tableMM();
    const n = footprintCells(mini.size_cells);
    const hx = n * tm.cw / 2 * 0.9, hy = n * tm.ch / 2 * 0.9;
    for (const fx of [-1, 0, 1]) for (const fy of [-1, 0, 1]) {
        if (pointInShape(sh, mini.x_mm + fx * hx, mini.y_mm + fy * hy)) return true;
    }
    return false;
}
function computeTargets() {
    const sh = attackShape();
    const prev = new Map((attack.targets || []).map(x => [x.id, x]));
    const out = [];
    if (sh) {
        for (const [idStr, m] of Object.entries(tableState?.miniatures || {})) {
            const id = parseInt(idStr);
            if (id === attack.casterId && attack.spell.shape !== 'circle') continue;
            if (tokenInShape(sh, m)) out.push(prev.get(id) || { id, hit: true, saved: false });
        }
    }
    attack.targets = out;
}
function parseDice(expr) {
    const s = String(expr).replace(/\s+/g, '').toLowerCase();
    if (/^\d+$/.test(s)) return { flat: parseInt(s) };
    const m = s.match(/^(\d*)d(\d+)([+-]\d+)?$/);
    if (!m) return null;
    return { count: parseInt(m[1] || '1'), sides: parseInt(m[2]), mod: parseInt(m[3] || '0') };
}
function rollAttack() {
    const d = parseDice(attack.dice);
    if (!d) { attack.roll = null; return false; }
    if (d.flat !== undefined) { attack.roll = { total: d.flat, detail: String(d.flat) }; return true; }
    const rolls = Array.from({ length: Math.min(d.count, 100) }, () => 1 + Math.floor(Math.random() * d.sides));
    const total = Math.max(0, rolls.reduce((a, b) => a + b, 0) + d.mod);
    attack.roll = { total, detail: `${attack.dice} = ${rolls.join('+')}${d.mod ? (d.mod > 0 ? '+' : '') + d.mod : ''} = ${total}` };
    return true;
}
function renderAttackPanel() {
    const el = $('attack');
    if (!attack || attack.phase !== 'resolve') { el.hidden = true; return; }
    const s = attack.spell, name = spellName(s);
    const total = attack.roll?.total ?? 0;
    const half = Math.floor(total / 2);
    const chars = tableState?.characters || {};
    const rows = attack.targets.map(x => {
        const m = tableState.miniatures?.[x.id];
        const chs = chars[x.id];
        const dmg = x.hit ? (x.saved && s.save ? half : total) : 0;
        return `<li class="${x.hit ? '' : 'off'}">
            <span class="dot" style="background:${rgb(m?.color)}"></span>
            <span><span class="nm">${esc(m?.name || '#' + x.id)}</span> <span class="muted">${chs ? `${chs.hp}/${chs.max_hp}` : esc(t('atk.no_sheet'))}</span>
                ${chs && x.hit ? `<span class="dmg">−${dmg}</span>` : ''}</span>
            <label><input type="checkbox" data-atk-hit="${x.id}" ${x.hit ? 'checked' : ''}> ${t('atk.hit')}</label>
            ${s.save ? `<label><input type="checkbox" data-atk-saved="${x.id}" ${x.saved ? 'checked' : ''} ${x.hit ? '' : 'disabled'}> ${t('atk.saved')}</label>` : '<span></span>'}
        </li>`;
    }).join('');
    el.innerHTML = `
        <div><h3>${esc(t('atk.title', { spell: name, n: attack.targets.length }))}</h3>
            <div class="sub">${esc(spellShapeText(s))}${s.save ? ', ' + esc(t('area.save_half', { ab: t('ab.' + s.save) })) : ''}</div></div>
        <div class="dice" data-tip="tip.dice">
            <span class="muted small">${t('atk.damage')}</span>
            <input class="input" id="atk-dice" value="${esc(attack.dice)}">
            <button class="btn sm" data-atk="roll">${t('atk.roll')}</button>
            <b class="num">${attack.roll ? total : '–'}</b>
            <span class="small muted">${attack.roll ? esc(t('atk.rolled', { detail: attack.roll.detail })) : esc(t('atk.bad_dice'))}</span>
        </div>
        ${attack.targets.length ? `<ul class="targets">${rows}</ul>` : `<p class="muted small" style="margin:0">${t('atk.none')}</p>`}
        <div class="row wrap">
            <button class="btn primary" data-atk="apply" ${attack.targets.some(x => x.hit) && attack.roll ? '' : 'disabled'}>${t('atk.apply')}</button>
            <button class="btn" data-atk="show">${t('atk.show_only')}</button>
            ${s.shape !== 'self' ? `<button class="btn" data-atk="reaim">${t('atk.reaim')}</button>` : ''}
            <span class="grow"></span>
            <button class="btn ghost" data-atk="cancel">${t('atk.cancel')}</button>
        </div>`;
    el.hidden = false;
}
$('attack').addEventListener('click', (e) => {
    const a = e.target.closest('[data-atk]')?.dataset.atk;
    if (!a || !attack) return;
    if (a === 'roll') { attack.dice = $('atk-dice').value; rollAttack(); renderAttackPanel(); }
    else if (a === 'apply') applyAttack(true);
    else if (a === 'show') applyAttack(false);
    else if (a === 'reaim') { attack.phase = 'aim'; $('attack').hidden = true; updateBanner(); }
    else if (a === 'cancel') cancelAttack();
});
$('attack').addEventListener('change', (e) => {
    if (!attack) return;
    const hitId = e.target.dataset.atkHit, savedId = e.target.dataset.atkSaved;
    const x = attack.targets.find(tt => String(tt.id) === (hitId || savedId));
    if (!x) return;
    if (hitId) x.hit = e.target.checked;
    if (savedId) x.saved = e.target.checked;
    renderAttackPanel();
});
$('attack').addEventListener('keydown', (e) => {
    if (e.target.id === 'atk-dice' && e.key === 'Enter') {
        e.preventDefault();
        attack.dice = e.target.value;
        rollAttack();
        renderAttackPanel();
    }
});
async function applyAttack(withDamage) {
    const s = attack.spell, sh = attackShape(), name = spellName(s);
    if (!sh) return;
    const params = { color: s.color, spell: s.id };
    const body = { source_mini_id: attack.casterId, effect_type: sh.type, origin_x_mm: sh.ox, origin_y_mm: sh.oy, duration: 3.0, params };
    if (sh.type === 'cone') Object.assign(params, { length_mm: sh.len, angle_spread_deg: sh.half * 360 / Math.PI });
    else if (sh.type === 'line') Object.assign(params, { length_mm: sh.len, width_mm: sh.width });
    else Object.assign(params, { radius_mm: sh.radius });
    if (sh.theta !== undefined) body.theta_deg = sh.theta * 180 / Math.PI;
    await apiPost('/api/effect', body);
    if (withDamage && attack.roll) {
        const total = attack.roll.total, half = Math.floor(total / 2);
        const hits = attack.targets.filter(x => x.hit && tableState.characters?.[x.id])
            .map(x => ({ marker_id: x.id, amount: x.saved && s.save ? half : total }));
        if (hits.length) {
            await apiPost('/api/character/damage', { hits });
            const msg = t('atk.applied', { spell: name, n: hits.length, dmg: total });
            toast(msg, 'ok');
            log(msg);
        }
    } else {
        log(t('atk.shown', { spell: name }));
    }
    cancelAttack();
}
function renderAttackPreview(ctx, pulse) {
    if (!attack) return;
    const sh = attackShape();
    if (!sh) return;
    drawAreaShape(ctx, sh, 0.18 + 0.06 * pulse, 0.95, attack.phase === 'aim');
}

// ---------------------------------------------------------------- polling & panels
let fetching = false;
async function fetchState() {
    if (fetching) return;
    fetching = true;
    try {
        const resp = await fetch('/api/state');
        tableState = await resp.json();
        if (tableState.draw_scale) drawWidthScale = tableState.draw_scale;
        if (tableState.projector_width) projectorWidth = tableState.projector_width;
        if (tableState.fade_hold !== undefined && tableState.fade_hold !== fadeHold) {
            fadeHold = tableState.fade_hold;
            updateFadeHoldBtn();
        }
        if (selectedMiniId !== null && !tableState.miniatures?.[selectedMiniId]) selectedMiniId = null;
        if (selectedImageId !== null && !(tableState.placed_images || []).some(i => i.id === selectedImageId)) selectedImageId = null;
        if (attack && !tableState.miniatures?.[attack.casterId]) cancelAttack();
        buildRulers();
        updateUI();
        online(true);
    } catch (e) {
        online(false);
    } finally {
        fetching = false;
    }
}
let wasOnline = true;
function online(ok) {
    if (ok === wasOnline) return;
    wasOnline = ok;
    toast(t(ok ? 'toast.reconnected' : 'toast.lost'), ok ? 'ok' : 'error');
}

function updateUI(force = false) {
    if (!tableState) return;
    if (force) for (const k of Object.keys(sigs)) sigs[k] = null;
    checkBackground();
    updateTopbar();
    updateTokenCard();
    updateMagnetSection();
    updateFaceTargets();
    updateRoster();
    updatePresets();
    updateAuraList();
    updateEffectsList();
    updateScenery();
    updateMedia();
    updatePlacedList();
    updateRegionInputs();
    updateDevices();
    updateCamera();
    if (pendingMove) updateBanner();
    if (attack && attack.phase === 'resolve' && changed('attackHp', attack.targets.map(x => tableState.characters?.[x.id]?.hp))) renderAttackPanel();
    if (window.dmGame) dmGame.update(force);
}

function phaseText(c) {
    if (!c?.connected) return t('phase.offline');
    const id = c.current_job?.mini_id ?? c.held_mini;
    const name = id != null ? miniName(id) : t('phase.token');
    if (c.phase === 'holding') return c.hold_left ? t('phase.holding_s', { name, s: fmtNumber(c.hold_left) }) : t('phase.holding', { name });
    const key = 'phase.' + (c.phase || 'idle');
    return I18N.en[key] ? t(key, { name }) : (c.phase || '');
}

function updateTopbar() {
    const c = tableState.cnc || {};
    const line = $('magnet-line');
    line.classList.toggle('busy', !!c.connected && !['idle', 'offline', 'stopped'].includes(c.phase));
    line.classList.toggle('engaged', !!c.engaged);
    $('magnet-line-text').textContent = phaseText(c) + (c.queue?.length > 1 ? t('phase.waiting', { n: c.queue.length - 1 }) : '');
    const devs = tableState.devices || {};
    const chips = [
        ['magnet', devs.cnc?.connected, c.simulated],
        ['camera', devs.camera?.connected],
        ['projector', devs.projector?.connected],
    ];
    if (changed('chips', [chips, LANG])) {
        $('device-chips').innerHTML = chips.map(([k, on, sim]) =>
            `<span class="chip ${on ? 'on' : ''} ${sim ? 'sim' : ''}" data-tip="tip.chip_${k}"><span class="dot"></span>${t('chip.' + k)}${sim ? ' ' + t('chip.sim') : ''}</span>`).join('');
    }
}

const CONDITIONS = ['blinded', 'charmed', 'concentrating', 'deafened', 'exhaustion', 'frightened', 'grappled', 'incapacitated',
    'invisible', 'paralyzed', 'petrified', 'poisoned', 'prone', 'restrained', 'stunned', 'unconscious'];

function updateTokenCard() {
    const mini = selectedMiniId !== null ? tableState.miniatures?.[selectedMiniId] : null;
    const ch = selectedMiniId !== null ? tableState.characters?.[selectedMiniId] : null;
    const count = Object.keys(tableState.miniatures || {}).length;
    const sig = mini ? [selectedMiniId, mini.name, mini.color, Math.round(mini.x_mm), Math.round(mini.y_mm), Math.round(mini.theta_deg),
        mini.seen, mini.manual, ch?.hp, ch?.max_hp, ch?.temp_hp, ch?.ac, ch?.speed_ft, ch?.conditions, ch?.char_type, ch?.size_cells, LANG, units] : ['none', count, LANG];
    if (!changed('card', sig)) return;
    const card = $('token-card');
    if (!mini) {
        card.innerHTML = `<h2 class="section-title">${t('card.none_title')}</h2>
            <p class="empty">${count ? esc(t('card.none_body', { n: count })) : esc(t('card.empty'))}</p>`;
        return;
    }
    const kind = ch?.char_type || 'unassigned';
    const pct = ch && ch.max_hp ? ch.hp / ch.max_hp : 1;
    const facing = Math.round(((mini.theta_deg % 360) + 360) % 360);
    const camera = mini.manual
        ? `<div class="tracking-note">${esc(t('card.fixed'))}
             <button class="btn sm wide" data-card="track" data-tip="tip.follow">${t('card.follow')}</button></div>`
        : `<p class="hint">${mini.seen ? `<span class="seen-dot"></span>${t('card.on_camera')}` : t('card.not_seen')}</p>`;
    const have = new Set((ch?.conditions || []).map(c => c.toLowerCase()));
    card.innerHTML = `
        <div class="token-head">
            <span class="token-disc" style="background:${rgb(mini.color)}"></span>
            <div class="grow">
                <h2 class="token-name truncate">${esc(mini.name)}</h2>
                <div class="token-sub"><span class="kind-${kind}">${kindLabel(kind)}</span>, ${esc(t('card.marker', { id: selectedMiniId }))}${ch ? `, ${esc(sizeLabel(ch.size_cells).toLowerCase())}` : ''}</div>
            </div>
        </div>
        <div class="token-facts">
            <div><b>${cellName(mini.x_mm, mini.y_mm)}</b><span>${t('card.square')}</span></div>
            <div><b class="num">${facing}°</b><span>${t('card.facing')}</span></div>
            <div><b class="num">${ch ? ch.ac : '–'}</b><span>${t('card.ac')}</span></div>
        </div>
        ${ch ? `
        <div class="hp">
            <div class="hp-row"><span class="muted small">${t('card.hp')}${ch.temp_hp ? esc(t('card.temp', { n: ch.temp_hp })) : ''}</span><b class="num">${ch.hp} / ${ch.max_hp}</b></div>
            <div class="hp-bar"><i class="${hpClass(pct)}" style="width:${Math.max(0, Math.min(100, pct * 100))}%"></i></div>
            <div class="hp-buttons">
                <button class="btn dmg" data-hp="-5" data-tip="tip.hp_minus">−5</button><button class="btn dmg" data-hp="-1" data-tip="tip.hp_minus">−1</button>
                <button class="btn heal" data-hp="1" data-tip="tip.hp_plus">+1</button><button class="btn heal" data-hp="5" data-tip="tip.hp_plus">+5</button>
            </div>
        </div>
        <div class="conditions">
            ${(ch.conditions || []).map(c => `<span class="cond">${esc(condLabel(c))}<button data-cond-remove="${esc(c)}" aria-label="×">×</button></span>`).join('')}
            <select class="cond-add" data-cond-add data-tip="tip.cond_add"><option value="">${t('card.cond_add')}</option>
                ${CONDITIONS.filter(c => !have.has(c)).map(c => `<option value="${c}">${esc(t('cond.' + c))}</option>`).join('')}
            </select>
        </div>` : ''}
        ${camera}
        <div class="actions" style="margin-top:12px">
            ${ch ? `<button class="btn sm" data-card="edit">${t('card.edit')}</button><button class="btn sm" data-card="preset" data-tip="tip.new_preset">${t('card.save_preset')}</button>`
                 : `<button class="btn sm primary" data-card="create">${t('card.create')}</button>`}
            <button class="btn sm ghost" data-card="deselect">${t('card.deselect')}</button>
        </div>`;
}
$('token-card').addEventListener('click', (e) => {
    const b = e.target.closest('button');
    if (!b) return;
    if (b.dataset.hp) adjustHp(parseInt(b.dataset.hp));
    else if (b.dataset.condRemove) setConditions((cur) => cur.filter(c => c !== b.dataset.condRemove));
    else if (b.dataset.card === 'track') resumeTracking();
    else if (b.dataset.card === 'edit') openSheet('edit', selectedMiniId);
    else if (b.dataset.card === 'create') openSheet('add', null, { marker_id: selectedMiniId });
    else if (b.dataset.card === 'preset') saveCharAsPreset(selectedMiniId);
    else if (b.dataset.card === 'deselect') { selectedMiniId = null; pendingMove = null; cancelAttack(); updateBanner(); updateUI(true); }
});
$('token-card').addEventListener('change', (e) => {
    if (e.target.matches('[data-cond-add]') && e.target.value) {
        const v = e.target.value;
        setConditions((cur) => [...cur, v]);
    }
});
async function adjustHp(delta) {
    const ch = tableState?.characters?.[selectedMiniId];
    if (!ch) return;
    const hp = Math.max(0, Math.min(ch.max_hp, ch.hp + delta));
    ch.hp = hp;
    const m = tableState.miniatures?.[selectedMiniId];
    if (m) m.hp = hp;
    updateUI(true);
    await apiPost('/api/character/update', { marker_id: selectedMiniId, hp });
    log(t('log.hp', { name: ch.name, hp, max: ch.max_hp }));
}
async function setConditions(fn) {
    const ch = tableState?.characters?.[selectedMiniId];
    if (!ch) return;
    ch.conditions = fn(ch.conditions || []);
    updateUI(true);
    await apiPost('/api/character/update', { marker_id: selectedMiniId, conditions: ch.conditions });
}

const JOB_KEYS = { move: 'job.move', nudge: 'job.nudge', rotate: 'job.rotate', face: 'job.face', home: 'job.home', 'magnet up': 'job.engage', release: 'job.release' };
function updateMagnetSection() {
    const c = tableState.cnc || {};
    const sig = [c.connected, c.simulated, c.phase, c.held_mini, c.engaged, c.queue, c.warning, c.current_job,
        c.phase === 'holding' ? Math.ceil(c.hold_left || 0) : 0, LANG];
    if (!changed('magnet', sig)) return;
    updateModeHint();
    const body = $('magnet-body');
    if (!c.connected) {
        body.innerHTML = `<p class="muted" style="margin:0">${t('mag.offline')}</p>
            <div class="btn-grid"><button class="btn" data-cnc="connect" data-tip="tip.connect">${t('mag.connect')}</button><button class="btn" data-cnc="sim" data-tip="tip.sim">${t('mag.sim')}</button></div>
            <p class="hint">${t('mag.sim_hint')}</p>`;
        return;
    }
    const q = c.queue || [];
    body.innerHTML = `
        <div class="phase"><span class="pip" style="${c.engaged ? 'background:var(--ember);border-color:var(--ember)' : ''}"></span>${esc(cap(phaseText(c)))}</div>
        ${c.simulated ? `<p class="hint">${t('mag.sim_note')}</p>` : ''}
        ${q.length ? `<ul class="queue">${q.map(j => `<li class="${j.running ? 'running' : ''}"><span>${esc(j.mini_id != null ? miniName(j.mini_id) : t('mag.gantry'))}: ${esc(t(JOB_KEYS[j.kind] || 'job.move'))}</span><span class="muted">${t(j.running ? 'mag.now' : 'mag.waiting')}</span></li>`).join('')}</ul>
            ${q.some(j => !j.running) ? `<button class="btn sm" data-cnc="cancel" style="margin-top:6px" data-tip="tip.clear_queue">${t('mag.clear')}</button>` : ''}` : ''}
        ${c.warning ? `<div class="warning">${esc(c.warning)}</div>` : ''}
        <div class="btn-grid">
            <button class="btn" data-cnc="release" data-tip="tip.release" ${c.engaged || c.held_mini != null ? '' : 'disabled'}>${t('mag.release')}</button>
            <button class="btn" data-cnc="home" data-tip="tip.home">${t('mag.home')}</button>
            <button class="btn sm" data-cnc="up" data-tip="tip.test_lift">${t('mag.test_lift')}</button>
            <button class="btn sm" data-cnc="down" data-tip="tip.test_drop">${t('mag.test_drop')}</button>
        </div>`;
}
$('magnet-body').addEventListener('click', async (e) => {
    const a = e.target.closest('[data-cnc]')?.dataset.cnc;
    if (!a) return;
    if (a === 'connect') {
        const r = await apiPost('/api/device/reconnect', { device: 'cnc' });
        toast(t(r?.status === 'connected' ? 'mag.connected' : 'mag.no_arduino'), r?.status === 'connected' ? 'ok' : 'error');
    } else if (a === 'sim') {
        await apiPost('/api/device/reconnect', { device: 'cnc_sim' });
        toast(t('mag.sim_started'), 'ok');
    } else if (a === 'cancel') await apiPost('/api/cnc/cancel', {});
    else if (a === 'release') await apiPost('/api/cnc/disengage', {});
    else if (a === 'home') await apiPost('/api/cnc/home', {});
    else if (a === 'up') await apiPost('/api/cnc/engage', {});
    else if (a === 'down') await apiPost('/api/cnc/disengage', {});
});

function updateFaceTargets() {
    const opts = Object.entries(tableState.miniatures || {}).filter(([id]) => parseInt(id) !== selectedMiniId).map(([id, m]) => [id, m.name]);
    if (!changed('face', [opts, LANG])) return;
    const sel = $('face-target');
    const cur = sel.value;
    sel.innerHTML = `<option value="">${esc(t('move.face_ph'))}</option>` + opts.map(([id, n]) => `<option value="${id}">${esc(n)}</option>`).join('');
    if (opts.some(([id]) => id === cur)) sel.value = cur;
}

function updateRoster() {
    const chars = Object.values(tableState.characters || {});
    const order = { pc: 0, npc: 1, enemy: 2 };
    chars.sort((a, b) => (order[a.char_type] ?? 3) - (order[b.char_type] ?? 3) || a.name.localeCompare(b.name));
    const minis = tableState.miniatures || {};
    const sig = [chars.map(c => [c.marker_id, c.name, c.color, c.char_type, c.hp, c.max_hp, c.ac, !!minis[c.marker_id], minis[c.marker_id]?.seen]), selectedMiniId, confirmDelete, LANG];
    if (!changed('roster', sig)) return;
    const list = $('roster');
    if (!chars.length) {
        list.innerHTML = `<li class="list-empty">${t('party.empty')}</li>`;
        return;
    }
    list.innerHTML = chars.map(c => {
        const onMap = !!minis[c.marker_id];
        const pct = c.max_hp ? c.hp / c.max_hp : 1;
        const sel = c.marker_id === selectedMiniId;
        const delKey = 'char:' + c.marker_id;
        const where = onMap ? (minis[c.marker_id]?.seen ? `<span class="seen-dot"></span>${t('party.on_camera')}` : t('party.on_map')) : t('party.not_placed');
        return `<li class="${sel ? 'selected' : ''}">
            <div class="roster-row" draggable="true" data-drag="char:${c.marker_id}" data-select="${c.marker_id}">
                <span class="dot" style="background:${rgb(c.color)}"></span>
                <span class="name truncate">${esc(c.name)}</span>
                <span class="small kind-${c.char_type}">${kindLabel(c.char_type)}</span>
                <span class="meta">
                    <span><span class="mini-hp"><i class="${hpClass(pct)}" style="width:${Math.max(0, pct * 100)}%"></i></span> <span class="num">${c.hp}/${c.max_hp}</span></span>
                    <span>${t('party.ac', { n: c.ac })}</span><span>#${c.marker_id}</span><span>${where}</span>
                </span>
            </div>
            ${sel || !onMap ? `<div class="roster-actions">
                <button class="btn sm" data-edit="${c.marker_id}">${t('party.edit')}</button>
                <button class="btn sm" data-place="${c.marker_id}" data-tip="tip.place">${t(onMap ? 'party.place_again' : 'party.place')}</button>
                <span class="grow"></span>
                <button class="btn sm danger" data-remove="${c.marker_id}">${t(confirmDelete === delKey ? 'party.confirm' : 'party.remove')}</button>
            </div>` : ''}
        </li>`;
    }).join('');
}
$('roster').addEventListener('click', (e) => {
    const b = e.target.closest('button');
    if (b?.dataset.edit) return openSheet('edit', parseInt(b.dataset.edit));
    if (b?.dataset.place) return startPlacing('char', b.dataset.place);
    if (b?.dataset.remove) return removeChar(parseInt(b.dataset.remove));
    const row = e.target.closest('[data-select]');
    if (row) {
        const id = parseInt(row.dataset.select);
        if (tableState.miniatures?.[id]) selectToken(id);
        else { selectedMiniId = null; updateUI(true); }
    }
});
document.addEventListener('dragstart', (e) => {
    const src = e.target.closest?.('[data-drag]');
    if (!src) return;
    hideTip();
    e.dataTransfer.setData('text/plain', src.dataset.drag);
    e.dataTransfer.effectAllowed = 'copy';
});
async function removeChar(mid) {
    const key = 'char:' + mid;
    if (confirmDelete !== key) { confirmDelete = key; updateRoster(); setTimeout(() => { if (confirmDelete === key) { confirmDelete = null; updateRoster(); } }, 3000); return; }
    confirmDelete = null;
    const name = tableState.characters?.[mid]?.name || `#${mid}`;
    if (selectedMiniId === mid) selectedMiniId = null;
    if (tableState?.characters) delete tableState.characters[mid];
    updateUI(true);
    await apiPost('/api/character/remove', { marker_id: mid });
    log(t('log.removed', { name }));
}

// ---------------------------------------------------------------- presets
const STARTER_MONSTERS = [
    { key: 'goblin', type: 'enemy', size: 0.5, hp: 7, ac: 15, speed: 30, ab: [8, 14, 10, 10, 8, 8], color: [110, 170, 90] },
    { key: 'orc', type: 'enemy', size: 1, hp: 15, ac: 13, speed: 30, ab: [16, 12, 16, 7, 11, 10], color: [120, 140, 70] },
    { key: 'skeleton', type: 'enemy', size: 1, hp: 13, ac: 13, speed: 30, ab: [10, 14, 15, 6, 8, 5], color: [220, 214, 196] },
    { key: 'zombie', type: 'enemy', size: 1, hp: 22, ac: 8, speed: 20, ab: [13, 6, 16, 3, 6, 5], color: [120, 150, 110] },
    { key: 'wolf', type: 'enemy', size: 1, hp: 11, ac: 13, speed: 40, ab: [12, 15, 12, 3, 12, 6], color: [140, 130, 120] },
    { key: 'bandit', type: 'enemy', size: 1, hp: 11, ac: 12, speed: 30, ab: [11, 12, 12, 10, 10, 10], color: [150, 90, 60] },
    { key: 'ogre', type: 'enemy', size: 2, hp: 59, ac: 11, speed: 40, ab: [19, 8, 16, 5, 7, 7], color: [160, 120, 80] },
    { key: 'owlbear', type: 'enemy', size: 2, hp: 59, ac: 13, speed: 40, ab: [20, 12, 17, 3, 12, 7], color: [130, 90, 60] },
    { key: 'young_red_dragon', type: 'enemy', size: 2, hp: 178, ac: 18, speed: 40, ab: [23, 10, 21, 14, 11, 19], color: [200, 40, 40] },
];
async function addStarterMonsters() {
    const have = new Set((tableState?.presets || []).map(p => p.name));
    let added = 0;
    for (const m of STARTER_MONSTERS) {
        const name = t('mon.' + m.key);
        if (have.has(name)) continue;
        const [str, dex, con, int, wis, cha] = m.ab;
        const sheet = { name, char_type: m.type, size_cells: m.size, hp: m.hp, max_hp: m.hp, ac: m.ac, speed_ft: m.speed,
            strength: str, dexterity: dex, constitution: con, intelligence: int, wisdom: wis, charisma: cha, color: m.color };
        if (await apiPost('/api/presets/save', { name, category: m.type, sheet })) added++;
    }
    toast(added ? t('pre.starter_added', { n: added }) : t('pre.starter_none'), 'ok');
}
async function saveCharAsPreset(mid) {
    const ch = tableState?.characters?.[mid];
    if (!ch) return;
    const { marker_id, grid_col, grid_row, ...sheet } = ch;
    const r = await apiPost('/api/presets/save', { name: ch.name, category: ch.char_type, sheet });
    if (r) toast(t('pre.saved', { name: ch.name }), 'ok');
}
function updatePresets() {
    const presets = tableState.presets || [];
    if (!changed('presets', [presets.map(p => [p.name, p.category, p.hp, p.ac, p.size_cells, p.color, p.char_class]), confirmDelete, LANG])) return;
    const list = $('presets');
    if (!presets.length) {
        list.innerHTML = `<li class="list-empty" style="cursor:default;border:0;background:none;padding:0">${t('pre.empty')}</li>`;
        return;
    }
    list.innerHTML = presets.map(p => {
        const key = 'preset:' + p.name;
        return `<li draggable="true" data-drag="preset:${esc(p.name)}">
            <div class="top"><span class="dot" style="width:10px;height:10px;border-radius:50%;background:${rgb(p.color)}"></span>
                <b class="truncate">${esc(p.name)}</b><span class="small kind-${p.category}">${kindLabel(p.category)}</span></div>
            <div class="small muted">${esc(t('pre.stats', { size: sizeLabel(p.size_cells), hp: p.hp, ac: p.ac }))}${p.char_class ? ', ' + esc(p.char_class) : ''}</div>
            <div class="acts">
                <button class="btn sm" data-preset-place="${esc(p.name)}" data-tip="tip.place">${t('pre.place')}</button>
                <button class="btn sm" data-preset-edit="${esc(p.name)}">${t('pre.edit')}</button>
                <span class="grow"></span>
                <button class="btn sm danger" data-preset-del="${esc(p.name)}">${t(confirmDelete === key ? 'pre.confirm' : 'pre.delete')}</button>
            </div></li>`;
    }).join('');
}
$('presets').addEventListener('click', async (e) => {
    const b = e.target.closest('button');
    if (!b) return;
    if (b.dataset.presetPlace) startPlacing('preset', b.dataset.presetPlace);
    else if (b.dataset.presetEdit) {
        const p = (tableState.presets || []).find(x => x.name === b.dataset.presetEdit);
        if (p) openSheet('preset', null, { ...(p.sheet || {}), name: p.name, char_type: p.category }, p.name);
    } else if (b.dataset.presetDel) {
        const key = 'preset:' + b.dataset.presetDel;
        if (confirmDelete !== key) { confirmDelete = key; updatePresets(); setTimeout(() => { if (confirmDelete === key) { confirmDelete = null; updatePresets(); } }, 3000); return; }
        confirmDelete = null;
        await apiPost('/api/presets/delete', { name: b.dataset.presetDel });
        log(t('log.deleted_preset', { name: b.dataset.presetDel }));
    }
});
$('new-preset-btn').addEventListener('click', () => openSheet('preset', null, { char_type: 'enemy', color: [180, 60, 60] }));
$('starter-btn').addEventListener('click', addStarterMonsters);

// ---------------------------------------------------------------- auras & effects list
let auraKind = 'buff';
function buildAuraSizes() {
    const sel = $('aura-size'), cur = sel.value || '2';
    sel.innerHTML = [1, 2, 3, 4].map(n => `<option value="${n}">${esc(t('aura.size', { n }))}</option>`).join('');
    sel.value = cur;
}
$('aura-kind').addEventListener('click', (e) => {
    const b = e.target.closest('[data-kind]');
    if (!b) return;
    auraKind = b.dataset.kind;
    $('aura-kind').querySelectorAll('button').forEach(x => x.setAttribute('aria-pressed', x === b));
    $('aura-color').value = auraKind === 'buff' ? '#ffd75a' : '#b43cff';
});
$('aura-add').addEventListener('click', async () => {
    if (selectedMiniId === null) return needSelection();
    await apiPost('/api/aura', { mini_id: selectedMiniId, kind: auraKind, color: hexToRgb($('aura-color').value), radius_mult: parseFloat($('aura-size').value) });
    log(t('log.aura', { kind: t('aura.' + auraKind), name: miniName(selectedMiniId) }));
});
function updateAuraList() {
    const auras = tableState.auras || [];
    if (!changed('auras', [auras, auras.map(a => miniName(a.mini_id)), LANG])) return;
    $('aura-list').innerHTML = auras.length ? auras.map(a => `<li>
        <span style="width:10px;height:10px;border-radius:50%;background:${rgb(a.color)}"></span>
        <span class="grow truncate">${esc(t('aura.row', { name: miniName(a.mini_id), n: a.radius_mult }))}</span>
        <span class="${a.kind === 'buff' ? 'kind-npc' : 'kind-enemy'}">${t(a.kind === 'buff' ? 'aura.buff' : 'aura.debuff')}</span>
        <button class="btn sm ghost" data-aura-remove="${a.id}">${t('aura.remove')}</button></li>`).join('')
        : `<li class="muted">${t('aura.empty')}</li>`;
}
$('aura-list').addEventListener('click', (e) => {
    const id = e.target.closest('[data-aura-remove]')?.dataset.auraRemove;
    if (id) apiPost('/api/aura/remove', { aura_id: parseInt(id) });
});
function updateEffectsList() {
    const effs = tableState.active_effects || [];
    if (!changed('effects', [effs.map(e => [e.type, e.source, e.params?.spell, Math.ceil(e.remaining)]), LANG])) return;
    $('effect-list').innerHTML = effs.map(e => {
        const type = e.params?.spell && I18N.en['spell.' + e.params.spell] ? t('spell.' + e.params.spell) : t('shape.' + (e.type === 'aura' ? 'circle' : e.type));
        return `<li><span class="grow">${esc(t('eff.row', { type, name: miniName(e.source) }))}</span><span class="muted num">${Math.ceil(e.remaining)} s</span></li>`;
    }).join('');
}

// ---------------------------------------------------------------- scenery, media & placed objects
let armedMedia = null;
function updateScenery() {
    const armed = placing?.kind === 'scenery' ? placing.value : null;
    if (!changed('scenery', [armed, LANG])) return;
    $('scenery-grid').innerHTML = SCENERY.map(s =>
        `<button draggable="true" data-drag="scenery:${s.id}" data-scenery="${s.id}" aria-pressed="${armed === s.id}">
            <img src="/api/media/scenery/${s.id}.png" alt="" draggable="false" loading="lazy">
            <b>${esc(t('sc.' + s.id))}</b><span>${s.w} × ${s.h}</span></button>`).join('');
}
$('scenery-grid').addEventListener('click', (e) => {
    const b = e.target.closest('[data-scenery]');
    if (b) startPlacing('scenery', b.dataset.scenery);
});
function updateMedia() {
    const files = tableState.media_files || [];
    if (!changed('media', [files, armedMedia, LANG])) return;
    $('media-grid').innerHTML = files.length ? files.map(f =>
        `<button draggable="true" data-drag="media:${esc(f)}" data-media="${esc(f)}" aria-pressed="${armedMedia === f}" title="${esc(f.replace(/^media_\d+_/, ''))}">
            <img src="/api/media/${encodeURIComponent(f)}" alt="" loading="lazy" draggable="false"></button>`).join('')
        : `<p class="muted small" style="grid-column:1/-1;margin:0">${t('obj.none_images')}</p>`;
}
$('media-grid').addEventListener('click', (e) => {
    const b = e.target.closest('[data-media]');
    if (!b) return;
    armedMedia = b.dataset.media;
    startPlacing('media', armedMedia);
    sigs.media = null;
});
$('media-upload').addEventListener('change', async (e) => {
    for (const file of Array.from(e.target.files)) {
        const fd = new FormData();
        fd.append('file', file);
        try { await fetch('/api/media/upload', { method: 'POST', body: fd }); log(t('log.uploaded', { name: file.name })); }
        catch (err) { toast(t('toast.upload_failed', { name: file.name }), 'error'); }
    }
    e.target.value = '';
    fetchState();
});
function updatePlacedList() {
    const placed = tableState.placed_images || [];
    if (!changed('placed', [placed.map(i => [i.id, i.filename, i.is_visible, i.z_order, i.rotation]), selectedImageId, LANG])) return;
    $('placed-list').innerHTML = placed.length ? placed.map(img => `
        <div class="placed-item ${selectedImageId === img.id ? 'selected' : ''}" data-img="${img.id}">
            <div class="row"><span class="grow truncate">${esc(objName(img))}</span>
                <button class="btn sm ${img.is_visible ? 'vis-on' : 'vis-off'}" data-img-vis="${img.id}" data-tip="tip.visibility">${t(img.is_visible ? 'obj.visible' : 'obj.hidden')}</button>
                <button class="btn sm ghost" data-img-del="${img.id}">${t('obj.remove')}</button></div>
            <div class="row"><label>${t('obj.scale')}</label><input type="range" min="0.1" max="5" step="0.1" value="${img.scale}" data-img-field="scale" data-id="${img.id}"></div>
            <div class="row"><label>${t('obj.opacity')}</label><input type="range" min="0" max="1" step="0.05" value="${img.opacity}" data-img-field="opacity" data-id="${img.id}"></div>
            <div class="row wrap"><label>${t('obj.layer')}</label>
                <button class="btn sm" data-img-z="-1" data-id="${img.id}">${t('obj.back')}</button>
                <button class="btn sm" data-img-z="1" data-id="${img.id}">${t('obj.forward')}</button>
                <button class="btn sm" data-img-z="0" data-id="${img.id}">${t('obj.top')}</button>
                <button class="btn sm" data-img-turn="${img.id}" data-tip="tip.turn_obj">${t('obj.turn')}</button></div>
        </div>`).join('') : `<p class="muted small" style="margin:0">${t('obj.nothing')}</p>`;
}
let layerDebounce = null;
$('placed-list').addEventListener('input', (e) => {
    const f = e.target.dataset.imgField;
    if (!f) return;
    const id = parseInt(e.target.dataset.id), v = parseFloat(e.target.value);
    const img = (tableState.placed_images || []).find(i => i.id === id);
    if (img) img[f] = v;
    clearTimeout(layerDebounce);
    layerDebounce = setTimeout(() => apiPost('/api/image/update', { image_id: id, [f]: v }), 150);
});
$('placed-list').addEventListener('click', async (e) => {
    const b = e.target.closest('button');
    const item = e.target.closest('[data-img]');
    if (b?.dataset.imgVis) {
        const img = tableState.placed_images.find(i => i.id === parseInt(b.dataset.imgVis));
        await apiPost('/api/image/update', { image_id: img.id, is_visible: !img.is_visible });
    } else if (b?.dataset.imgDel) {
        await apiPost('/api/image/remove', { image_id: parseInt(b.dataset.imgDel) });
    } else if (b?.dataset.imgZ) {
        const id = parseInt(b.dataset.id), dir = parseInt(b.dataset.imgZ);
        const img = tableState.placed_images.find(i => i.id === id);
        const z = dir === 0 ? Math.max(0, ...tableState.placed_images.map(i => i.z_order)) + 1 : img.z_order + dir;
        await apiPost('/api/image/update', { image_id: id, z_order: z });
    } else if (b?.dataset.imgTurn) {
        await turnImage(parseInt(b.dataset.imgTurn));
    } else if (item && !e.target.closest('input')) {
        selectedImageId = parseInt(item.dataset.img);
        sigs.placed = null;
    }
});
async function turnImage(id) {
    const img = (tableState?.placed_images || []).find(i => i.id === id);
    if (!img) return;
    img.rotation = ((img.rotation || 0) + 90) % 360;
    let body = { image_id: id, rotation: img.rotation };
    if (sceneryOf(img.filename)) {
        // Turning a 4×1 wall makes it 1×4: re-snap so it still lines up with the grid.
        const tm = tableMM(), fp = imgFootprintSq(img);
        const s = snapRect(img.x * tm.w, img.y * tm.h, fp.w, fp.h);
        img.x = s.x / tm.w; img.y = s.y / tm.h;
        body = { ...body, x: img.x, y: img.y };
    }
    await apiPost('/api/image/update', body);
}
$('clear-images-btn').addEventListener('click', async () => {
    for (const img of (tableState?.placed_images || [])) await apiPost('/api/image/remove', { image_id: img.id });
    log(t('obj.removed_all'));
});

// ---------------------------------------------------------------- map tab
function fillRegionSelects() {
    const tm = tableMM();
    const cols = Array.from({ length: tm.cols }, (_, i) => `<option value="${i}">${colLabel(i)}</option>`).join('');
    const rows = Array.from({ length: tm.rows }, (_, i) => `<option value="${i}">${i + 1}</option>`).join('');
    $('vr-col-start').innerHTML = cols; $('vr-col-end').innerHTML = cols;
    $('vr-row-start').innerHTML = rows; $('vr-row-end').innerHTML = rows;
    sigs.region = null;
}
function updateRegionInputs() {
    const vr = tableState.visible_region;
    if (!vr || !changed('region', vr)) return;
    if ([...document.querySelectorAll('[id^="vr-"]')].includes(document.activeElement)) return;
    $('vr-col-start').value = vr.col_start;
    $('vr-row-start').value = vr.row_start;
    $('vr-col-end').value = vr.col_end - 1;
    $('vr-row-end').value = vr.row_end - 1;
}
$('vr-apply').addEventListener('click', async () => {
    let c0 = +$('vr-col-start').value, c1 = +$('vr-col-end').value, r0 = +$('vr-row-start').value, r1 = +$('vr-row-end').value;
    if (c1 < c0) [c0, c1] = [c1, c0];
    if (r1 < r0) [r0, r1] = [r1, r0];
    await apiPost('/api/visible_region', { col_start: c0, row_start: r0, col_end: c1 + 1, row_end: r1 + 1 });
    toast(t('mapt.applied', { a: colLabel(c0) + (r0 + 1), b: colLabel(c1) + (r1 + 1) }), 'ok');
    sigs.region = null;
});
$('vr-all').addEventListener('click', async () => {
    const tm = tableMM();
    await apiPost('/api/visible_region', { col_start: 0, row_start: 0, col_end: tm.cols, row_end: tm.rows });
    toast(t('mapt.applied_all'), 'ok');
    sigs.region = null;
});
$('bg-upload').addEventListener('change', async (e) => {
    const file = e.target.files[0];
    if (!file) return;
    const fd = new FormData();
    fd.append('file', file);
    try {
        await fetch('/api/background/upload', { method: 'POST', body: fd });
        bgLoaded = false; bgImage = null;
        log(t('log.map_set', { name: file.name }));
    } catch (err) { toast(t('toast.map_upload_failed'), 'error'); }
    e.target.value = '';
});
$('bg-clear').addEventListener('click', async () => {
    await apiPost('/api/background/clear', {});
    bgLoaded = false; bgImage = null;
});
function updateDevices() {
    const devs = tableState.devices || {};
    const sim = tableState.cnc?.simulated;
    if (!changed('devices', [devs, sim, LANG])) return;
    $('device-list').innerHTML = Object.entries(devs).map(([k, d]) => `<li>
        <span class="grow">${esc(I18N.en['dev.' + k] ? t('dev.' + k) : d.name)}${k === 'cnc' && sim ? ' ' + t('dev.simulated') : ''}</span>
        <span class="${d.connected ? 'kind-npc' : 'muted'}">${t(d.connected ? 'dev.connected' : 'dev.not')}</span>
        ${k === 'cnc' && !d.connected ? `<button class="btn sm" data-dev="cnc" data-tip="tip.connect">${t('dev.connect')}</button><button class="btn sm" data-dev="cnc_sim" data-tip="tip.sim">${t('dev.simulate')}</button>` : ''}
    </li>`).join('');
}
$('device-list').addEventListener('click', async (e) => {
    const d = e.target.closest('[data-dev]')?.dataset.dev;
    if (!d) return;
    const r = await apiPost('/api/device/reconnect', { device: d });
    if (d === 'cnc' && r?.status !== 'connected') toast(t('mag.no_arduino'), 'error');
});

// ---------------------------------------------------------------- camera
function updateCamera() {
    const on = !!tableState.devices?.camera?.connected;
    const seen = tableState.visible_markers || [];
    const chars = tableState.characters || {};
    if (!changed('camera', [on, seen, Object.keys(chars), LANG])) return;
    $('camera-pip').style.cssText = on ? 'background:var(--life);border-color:var(--life)' : '';
    $('camera-aside').textContent = on ? (seen.length ? t('cam.seen', { n: seen.length }) : t('cam.none')) : t('cam.offline');
    $('camera-img').hidden = !on;
    $('camera-empty').hidden = on;
    $('camera-markers').innerHTML = !on ? '' : seen.length
        ? seen.map(id => `<button class="marker ${chars[id] ? 'known' : 'unknown'}" data-marker="${id}" title="${esc(chars[id] ? t('cam.tip_known', { name: chars[id].name }) : t('cam.tip_unknown'))}">#${id}${chars[id] ? ' ' + esc(chars[id].name) : ''}</button>`).join('')
        : `<span class="muted small">${t('cam.place_hint')}</span>`;
}
$('camera-markers').addEventListener('click', (e) => {
    const id = e.target.closest('[data-marker]')?.dataset.marker;
    if (id == null) return;
    if (tableState.characters?.[id]) { if (tableState.miniatures?.[id]) selectToken(parseInt(id)); }
    else openSheet('add', null, { marker_id: parseInt(id) });
});
setInterval(() => {
    if (!tableState?.devices?.camera?.connected || !$('camera').open || document.hidden) return;
    const img = $('camera-img');
    const next = new Image();
    next.onload = () => { img.src = next.src; };
    next.src = '/api/camera_frame?t=' + Date.now();
}, 400);

// ---------------------------------------------------------------- character sheet dialog
const sheet = $('sheet');
let sheetMode = 'add';          // 'add' | 'edit' | 'preset'
let sheetId = null;
let sheetPresetName = null;     // original name of a preset being edited
let sheetInventory = [];
const F = (k) => $('f-' + k);

function openSheet(mode, markerId, prefill = {}, presetName = null) {
    sheetMode = mode;
    sheetId = markerId;
    sheetPresetName = presetName;
    const ch = mode === 'edit' ? tableState?.characters?.[markerId] : null;
    const d = { ...(ch || {}), ...prefill };
    const tm = tableMM();
    $('sheet-title').textContent = mode === 'edit' ? t('sheet.edit', { name: ch?.name || '' })
        : mode === 'preset' ? (presetName ? t('sheet.edit_preset', { name: presetName }) : t('sheet.new_preset')) : t('sheet.new');
    $('sheet-save').textContent = t(mode === 'edit' ? 'sheet.save' : mode === 'preset' ? 'sheet.save_preset' : 'sheet.add');
    $('sheet-delete').hidden = mode !== 'edit';
    $('sheet-delete').textContent = t('sheet.remove');
    document.querySelectorAll('[data-add-only]').forEach(el => { el.hidden = mode !== 'add'; });
    document.querySelectorAll('[data-no-preset]').forEach(el => { el.hidden = mode === 'preset'; });
    $('f-speed-label').textContent = t('f.speed', { unit: t('unit.' + units) });
    F('name').value = d.name || '';
    F('marker').value = d.marker_id ?? (mode === 'add' ? nextFreeMarker() : '');
    F('marker').disabled = mode === 'edit';
    F('type').value = d.char_type || 'pc';
    F('size').value = String(d.size_cells ?? 1);
    F('color').value = rgbToHex(d.color || [220, 50, 50]);
    F('class').value = d.char_class || '';
    F('race').value = d.race || '';
    F('level').value = d.level || 1;
    F('hp').value = d.hp ?? 10;
    F('maxhp').value = d.max_hp ?? d.hp ?? 10;
    F('temphp').value = d.temp_hp || 0;
    F('ac').value = d.ac ?? 10;
    F('speed').value = ftToUnit(d.speed_ft ?? 30);
    F('align').value = d.alignment || '';
    const m = markerId != null ? tableState?.miniatures?.[markerId] : null;
    F('col').value = m ? Math.floor(m.x_mm / tm.cw) : (d.grid_col ?? Math.floor(tm.cols / 2));
    F('row').value = m ? Math.floor(m.y_mm / tm.ch) : (d.grid_row ?? Math.floor(tm.rows / 2));
    F('str').value = d.strength ?? 10; F('dex').value = d.dexterity ?? 10; F('con').value = d.constitution ?? 10;
    F('int').value = d.intelligence ?? 10; F('wis').value = d.wisdom ?? 10; F('cha').value = d.charisma ?? 10;
    F('conditions').value = (d.conditions || []).map(condLabel).join(', ');
    F('notes').value = d.notes || '';
    F('preset-name').value = '';
    sheetInventory = [...(d.inventory || [])];
    renderInventory();
    hideTip();
    sheet.showModal();
    setTimeout(() => (mode !== 'edit' && !d.name ? F('name') : F('hp')).focus(), 30);
}
function nextFreeMarker() {
    const taken = new Set(Object.keys(tableState?.characters || {}).map(Number));
    for (let i = 0; i < 50; i++) if (!taken.has(i)) return i;
    return '';
}
function conditionIdFromText(s) {
    // Typed conditions in any language are stored by their English id when we recognise them.
    const low = s.trim().toLowerCase();
    for (const id of CONDITIONS) {
        if (id === low || LANGS.some(l => (I18N[l]['cond.' + id] || '').toLowerCase() === low)) return id;
    }
    return s.trim();
}
function collectSheet() {
    const n = (k, dflt) => { const v = parseInt(F(k).value); return isNaN(v) ? dflt : v; };
    const speed = parseFloat(F('speed').value);
    return {
        name: F('name').value.trim(),
        char_type: F('type').value,
        size_cells: parseFloat(F('size').value) || 1,
        color: hexToRgb(F('color').value),
        char_class: F('class').value, race: F('race').value, level: n('level', 1),
        hp: n('hp', 10), max_hp: n('maxhp', 10), temp_hp: n('temphp', 0), ac: n('ac', 10),
        speed_ft: isNaN(speed) ? 30 : unitToFt(speed),
        alignment: F('align').value,
        grid_col: n('col', 0), grid_row: n('row', 0),
        strength: n('str', 10), dexterity: n('dex', 10), constitution: n('con', 10),
        intelligence: n('int', 10), wisdom: n('wis', 10), charisma: n('cha', 10),
        conditions: F('conditions').value.split(',').map(s => s.trim()).filter(Boolean).map(conditionIdFromText),
        notes: F('notes').value,
        inventory: sheetInventory,
    };
}
function renderInventory() {
    $('f-inventory').innerHTML = sheetInventory.map((it, i) =>
        `<li><span class="grow">${esc(it.name)}</span><span class="muted">×${it.quantity}</span><button type="button" class="btn sm ghost" data-inv="${i}">${t('inv.remove')}</button></li>`).join('')
        || `<li class="muted">${t('inv.empty')}</li>`;
}
$('f-inventory').addEventListener('click', (e) => {
    const i = e.target.closest('[data-inv]')?.dataset.inv;
    if (i != null) { sheetInventory.splice(parseInt(i), 1); renderInventory(); }
});
$('f-item-add').addEventListener('click', () => {
    const name = F('item-name').value.trim();
    if (!name) return;
    sheetInventory.push({ name, quantity: parseInt(F('item-qty').value) || 1, weight_lb: 0, description: '', equipped: false });
    F('item-name').value = '';
    F('item-qty').value = '1';
    renderInventory();
});
async function savePreset(name, data) {
    const r = await apiPost('/api/presets/save', { name, category: data.char_type, sheet: { ...data, name } });
    if (r) toast(t('pre.saved', { name }), 'ok');
    return r;
}
$('f-preset-save').addEventListener('click', async () => {
    const data = collectSheet();
    const name = F('preset-name').value.trim() || data.name;
    if (!name) { toast(t('pre.name_needed')); return; }
    await savePreset(name, data);
});
$('sheet-delete').addEventListener('click', async () => {
    const b = $('sheet-delete');
    if (b.dataset.armed !== '1') {
        b.dataset.armed = '1';
        b.textContent = t('sheet.remove_confirm');
        setTimeout(() => { b.dataset.armed = ''; b.textContent = t('sheet.remove'); }, 3000);
        return;
    }
    b.dataset.armed = '';
    sheet.close();
    confirmDelete = 'char:' + sheetId;
    await removeChar(sheetId);
});
$('sheet-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    if (e.submitter?.value === 'cancel') { sheet.close(); return; }
    const data = collectSheet();
    if (!data.name && sheetMode !== 'add') { toast(t('sheet.name_needed')); F('name').focus(); return; }
    if (sheetMode === 'preset') {
        const ok = await savePreset(data.name, data);
        if (ok && sheetPresetName && sheetPresetName !== data.name) await apiPost('/api/presets/delete', { name: sheetPresetName });
        if (ok) sheet.close();
        return;
    }
    if (sheetMode === 'edit') {
        await apiPost('/api/character/update', { marker_id: sheetId, ...data });
        log(t('log.updated', { name: data.name }));
    } else {
        const mid = parseInt(F('marker').value);
        if (isNaN(mid)) { toast(t('sheet.marker_needed')); F('marker').focus(); return; }
        if (!data.name) data.name = `#${mid}`;
        const existing = tableState?.miniatures?.[mid];
        await apiPost('/api/character/add', { marker_id: mid, ...data });
        if (!existing) {
            const tm = tableMM();
            const s = snapCenter((data.grid_col + 0.5) * tm.cw, (data.grid_row + 0.5) * tm.ch, data.size_cells);
            await apiPost('/api/mini/place', { marker_id: mid, x_mm: s.x, y_mm: s.y });
        }
        selectedMiniId = mid;
        log(t('log.added', { name: data.name, id: mid }));
    }
    sheet.close();
    updateUI(true);
});
$('add-char-btn').addEventListener('click', () => openSheet('add', null));

// ---------------------------------------------------------------- settings & language
const settingsBtn = $('settings-btn'), settingsPop = $('settings');
function toggleSettings(open) {
    const show = open ?? settingsPop.hidden;
    settingsPop.hidden = !show;
    settingsBtn.setAttribute('aria-expanded', show);
    if (show) hideTip();
}
settingsBtn.addEventListener('click', (e) => { e.stopPropagation(); toggleSettings(); });
document.addEventListener('click', (e) => { if (!settingsPop.hidden && !e.target.closest('.settings-wrap')) toggleSettings(false); });
$('lang-select').addEventListener('change', (e) => { setLang(e.target.value); refreshLanguage(); });
$('units-seg').addEventListener('click', (e) => {
    const b = e.target.closest('[data-units]');
    if (!b || b.dataset.units === units) return;
    // Keep the custom area size meaning the same distance.
    const v = parseFloat($('ca-size').value);
    const sq = isNaN(v) ? null : unitToSquares(v);
    units = b.dataset.units;
    savePref('aks.units', units);
    if (sq !== null) $('ca-size').value = Math.round(squaresToUnit(sq) * 10) / 10;
    refreshLanguage();
});
$('tips-toggle').addEventListener('change', (e) => {
    tipsOn = e.target.checked;
    savePref('aks.tips', tipsOn ? '1' : '0');
    if (!tipsOn) hideTip();
});
function refreshSettingsUi() {
    $('lang-select').value = LANG;
    $('units-seg').querySelectorAll('[data-units]').forEach(b => b.setAttribute('aria-pressed', b.dataset.units === units));
    $('tips-toggle').checked = tipsOn;
}
function refreshLanguage() {
    applyI18n();
    refreshSettingsUi();
    updateTableSize();
    buildSpells();
    buildAuraSizes();
    updateModeHint();
    updateFadeHoldBtn();
    updateDrawSettings();
    $('step-btn').textContent = t(nudgeStep === 'full' ? 'move.step_full' : 'move.step_half');
    updateBanner();
    renderAttackPanel();
    updateUI(true);
}

// ---------------------------------------------------------------- controls wiring
document.querySelectorAll('[data-tool]').forEach(b => b.addEventListener('click', () => setTool(b.dataset.tool)));
document.querySelectorAll('[data-mode]').forEach(b => b.addEventListener('click', () => setMoveMode(b.dataset.mode)));
document.querySelectorAll('[data-nudge]').forEach(b => b.addEventListener('click', () => doNudge(b.dataset.nudge)));
document.querySelectorAll('[data-rotate]').forEach(b => b.addEventListener('click', () => doRotate(b.dataset.rotate)));
$('step-btn').addEventListener('click', () => {
    nudgeStep = nudgeStep === 'full' ? 'half' : 'full';
    $('step-btn').textContent = t(nudgeStep === 'full' ? 'move.step_full' : 'move.step_half');
});
$('face-btn').addEventListener('click', doFaceTarget);
$('brush').addEventListener('change', (e) => { drawWidth = parseInt(e.target.value); });
$('pattern').addEventListener('change', (e) => { drawPattern = e.target.value; });
$('fade-toggle').addEventListener('change', updateDrawSettings);
$('fade-slider').addEventListener('input', () => { $('fade-toggle').checked = true; updateDrawSettings(); });
$('fade-hold-btn').addEventListener('click', toggleFadeHold);
$('undo-btn').addEventListener('click', undoStroke);
$('clear-btn').addEventListener('click', clearAllDrawings);
$('stop-btn').addEventListener('click', async () => {
    pendingMove = null;
    updateBanner();
    await apiPost('/api/cnc/estop', {});
    toast(t('toast.stopped'), 'error');
    log(t('log.estop'));
});

document.querySelectorAll('.tabs [data-tab]').forEach(b => b.addEventListener('click', () => {
    document.querySelectorAll('.tabs [data-tab]').forEach(x => x.setAttribute('aria-selected', x === b));
    document.querySelectorAll('[data-panel]').forEach(p => { p.hidden = p.dataset.panel !== b.dataset.tab; });
}));

function closeDrawers() { document.body.classList.remove('show-left', 'show-right'); }
document.querySelectorAll('.drawer-btn').forEach(b => b.addEventListener('click', () => {
    const cls = 'show-' + b.dataset.drawer;
    const open = document.body.classList.contains(cls);
    closeDrawers();
    if (!open) document.body.classList.add(cls);
}));
$('scrim').addEventListener('click', closeDrawers);

document.addEventListener('keydown', (e) => {
    if (sheet.open) return;
    const tag = e.target.tagName;
    if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return;
    const k = e.key;
    if (k === 'Escape') {
        hideTip();
        if (!settingsPop.hidden) toggleSettings(false);
        else if (attack) cancelAttack();
        else if (placing) { placing = null; sigs.scenery = null; updateBanner(); }
        else if (pendingMove) cancelPending();
        else if (selectedImageId !== null) { selectedImageId = null; sigs.placed = null; }
        else if (selectedMiniId !== null) { selectedMiniId = null; updateUI(true); }
        closeDrawers();
        return;
    }
    if (k === 'Enter' && pendingMove) { e.preventDefault(); confirmPending(); return; }
    if ((k === 'Delete' || k === 'Backspace') && selectedImageId !== null) {
        e.preventDefault();
        apiPost('/api/image/remove', { image_id: selectedImageId });
        selectedImageId = null;
        return;
    }
    const arrows = { ArrowUp: 'up', ArrowDown: 'down', ArrowLeft: 'left', ArrowRight: 'right' };
    if (arrows[k] && selectedMiniId !== null) {
        e.preventDefault();
        const prev = nudgeStep;
        if (e.shiftKey) nudgeStep = 'half';
        doNudge(arrows[k]);
        nudgeStep = prev;
        return;
    }
    if (k === 'q' || k === 'Q') doRotate('left');
    else if (k === 'e' || k === 'E') doRotate('right');
    else if (k === 'm' || k === 'M') setMoveMode(moveMode === 'magnet' ? 'virtual' : 'magnet');
    else if (k === 's' || k === 'S') setTool('select');
    else if (k === 'd' || k === 'D') setTool('draw');
});

// ---------------------------------------------------------------- start
buildSwatches();
refreshLanguage();
setTool('select');
layoutBoard();
fetchState();
setInterval(fetchState, 200);

let lastFrame = 0;
function frame(ts) {
    if (ts - lastFrame > 33) {
        lastFrame = ts;
        renderMap();
        if (!isDrawing) renderAllStrokes();
    }
    requestAnimationFrame(frame);
}
requestAnimationFrame(frame);

if ('serviceWorker' in navigator) navigator.serviceWorker.register('/static/sw.js').catch(() => {});
