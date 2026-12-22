'use strict';
// DM game tools on the dashboard: combat tracker, actions resolved by the rules engine (AC, saving throws,
// half/none damage, resistances), the Italian compendium ("Manuale") with stat blocks you can put on the
// table, loot, and the QR code players scan to open the phone app. Loaded after dashboard.js.

const dmGame = (() => {
    const S = {
        aim: null,            // {mid, opt, targets:[], point, fixed, slot, mode, preview:[]}
        opts: null, optsFor: null, optsKey: '', optsLoading: false,
        placing: null,        // {monster, count, rollHp}
        comp: null, compPromise: null, cache: {},
        bk: { kind: 'monsters', q: '', cr: '', level: '', cls: '' },
        excluded: new Set(),  // tokens left out of the next combat
        lastKey: '',
    };
    const game = () => tableState?.game;
    const chars = () => tableState?.characters || {};
    const minis = () => tableState?.miniatures || {};
    const cellMm = () => tableMM().cw;
    const nameOf = mid => chars()[mid]?.name || miniName(mid);
    const fold = s => String(s || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();
    const post = (url, body) => apiPost(url, body);

    // ============================================================ combat tab
    function charSig(mid) {
        const c = chars()[mid];
        return c ? [c.hp, c.max_hp, c.conditions, c.inventory?.length, c.spell_ids, c.actions?.length, c.level, c.slots_used] : null;
    }
    function panelKey() {
        const gm = game();
        const hp = Object.values(chars()).map(c => [c.marker_id, c.hp, c.conditions.length, c.name]);
        return JSON.stringify([gm?.version, selectedMiniId, S.aim && [S.aim.opt.id, S.aim.targets, S.aim.slot, S.aim.mode,
            S.aim.preview, S.aim.fixed], S.optsKey, LANG, units, hp, [...S.excluded], Object.keys(minis()).length]);
    }

    function update(force) {
        const gm = game();
        if (!gm) return;
        const pending = (gm.requests || []).length;
        const tabBtn = document.querySelector('.tabs [data-tab="combat"]');
        if (tabBtn) {
            tabBtn.textContent = t('tab.combat') + (pending ? ` ${pending}` : '');
            tabBtn.classList.toggle('live', !!gm.combat.active);
        }
        const el = $('cmb');
        if (!el) return;
        const typing = document.activeElement && el.contains(document.activeElement) && document.activeElement.matches('input, select, textarea');
        const key = panelKey();
        if (!force && (key === S.lastKey || typing)) return;
        S.lastKey = key;
        ensureOptions();
        el.innerHTML = combatHtml(gm);
        bindCombat(el, gm);
    }

    function actorMid(gm) {
        if (selectedMiniId !== null && chars()[selectedMiniId]) return selectedMiniId;
        return gm.combat.current ?? null;
    }

    function ensureOptions() {
        const gm = game();
        const mid = actorMid(gm);
        if (mid == null) { S.opts = null; S.optsFor = null; return; }
        const key = JSON.stringify([mid, charSig(mid), gm.version]);
        if (S.optsFor === mid && S.optsKey === key) return;
        if (S.optsLoading) return;
        S.optsLoading = true;
        fetch('/api/combat/options?marker_id=' + mid).then(r => r.ok ? r.json() : null).then(j => {
            S.optsLoading = false;
            S.opts = j; S.optsFor = mid; S.optsKey = key;
            update(true);
        }).catch(() => { S.optsLoading = false; });
    }

    function hpBar(c) {
        if (!c) return '';
        const p = c.max_hp ? Math.max(0, c.hp / c.max_hp) : 0;
        return `<span class="cmb-hpwrap"><span class="cmb-hp" title="${c.hp}/${c.max_hp}"><i class="${hpClass(p)}" style="width:${p * 100}%"></i></span>
            <small>${c.hp}/${c.max_hp}</small></span>`;
    }

    function reqText(r) {
        if (r.kind === 'initiative') return t('cmb.req.initiative');
        if (r.kind === 'save') return t('cmb.req.save', { ab: t('g.abs.' + r.ability), dc: r.dc ?? '—' });
        if (r.kind === 'death_save') return t('cmb.req.death_save');
        if (r.kind === 'concentration') return t('cmb.req.concentration', { dc: r.dc });
        if (r.kind === 'check') return t('cmb.req.check', { ab: abName(r.ability) }) + (r.dc != null ? ` CD ${r.dc}` : '');
        return r.kind;
    }

    function combatHtml(gm) {
        const c = gm.combat;
        let h = '';
        const online = Object.entries(gm.players || {}).filter(([, p]) => p.online).map(([mid]) => nameOf(+mid));
        h += `<p class="small muted cmb-online">${online.length ? esc(t('cmb.online', { names: online.join(', ') })) : t('cmb.nobody_online')}</p>`;

        if (!c.active) {
            const onMap = Object.keys(minis()).map(Number).filter(mid => chars()[mid]);
            h += `<p class="hint">${t('cmb.none')}</p><div class="subhead"><h3>${t('cmb.pick')}</h3></div><ul class="cmb-list">`;
            for (const mid of onMap) {
                const ch = chars()[mid];
                h += `<li class="cmb-row"><label class="row"><input type="checkbox" data-pick="${mid}" ${S.excluded.has(mid) ? '' : 'checked'}>
                    <span class="sw" style="background:${rgb(ch.color)}"></span>${esc(ch.name)} <small class="muted">${kindLabel(ch.char_type)}</small></label></li>`;
            }
            h += `</ul><div class="actions" style="padding:8px 14px"><button class="btn primary wide" id="cmb-start" ${onMap.length ? '' : 'disabled'}>${t('cmb.start')}</button></div>`;
        } else {
            const cur = c.current;
            if (c.phase === 'initiative') {
                const waiting = c.order.filter(o => o.init == null).map(o => o.name);
                h += `<div class="cmb-head"><b>${t('cmb.phase_init')}</b><span class="small muted">${waiting.length ? esc(t('cmb.waiting', { names: waiting.join(', ') })) : ''}</span></div>`;
            } else {
                h += `<div class="cmb-head"><b>${t('cmb.round', { n: c.round })}</b>
                    <span class="actions"><button class="btn sm" id="cmb-prev">${t('cmb.prev')}</button>
                    <button class="btn sm primary" id="cmb-next">${t('cmb.next')}</button></span></div>`;
            }
            h += '<ol class="cmb-list">';
            for (const o of c.order) {
                const ch = chars()[o.mid];
                const dead = o.dead || ch?.conditions?.includes('dead');
                const isEnemy = ch?.char_type === 'enemy';
                h += `<li class="cmb-row ${o.mid === cur ? 'cur' : ''} ${dead ? 'dead' : ''}" data-sel="${o.mid}">
                    <span class="cmb-init">${o.init ?? `<input class="cmb-init-in" data-init="${o.mid}" inputmode="numeric" placeholder="—">`}</span>
                    <span class="cmb-name"><span class="sw" style="background:${rgb(ch?.color)}"></span>${esc(o.name)}
                        ${o.mid === cur && c.budget ? `<small class="muted"> · ${esc(t('cmb.budget', { d: fmtSq(c.budget.left) }))}</small>` : ''}
                        ${ch?.conditions?.length ? `<small class="cmb-conds">${ch.conditions.filter(x => x !== 'dead').map(condLabel).join(', ')}</small>` : ''}</span>
                    ${hpBar(ch)}
                    <span class="cmb-btns">${dead && isEnemy && ch?.monster_id ? `<button class="btn sm" data-loot="${o.mid}">${t('cmb.loot')}</button>` : ''}
                    <button class="btn sm ghost" data-rm="${o.mid}" title="${esc(t('cmb.remove'))}" aria-label="${esc(t('cmb.remove'))}">✕</button></span>
                </li>`;
            }
            h += '</ol><div class="actions" style="padding:6px 14px">';
            if (c.phase === 'initiative') h += `<button class="btn primary" id="cmb-begin">${t('cmb.begin')}</button>`;
            if (selectedMiniId !== null && chars()[selectedMiniId] && !c.order.some(o => o.mid === selectedMiniId)) {
                h += `<button class="btn sm" id="cmb-add">${t('cmb.add_selected')}</button>`;
            }
            h += `<button class="btn sm danger" id="cmb-end">${t('cmb.end')}</button></div>`;
        }

        h += requestsHtml(gm) + manualResHtml(gm) + actorHtml(gm) + resultsHtml(gm) + toolsHtml(gm) + logHtml(gm);
        return h;
    }

    function requestsHtml(gm) {
        const reqs = gm.requests || [];
        if (!reqs.length) return '';
        let h = `<div class="subhead"><h3>${t('cmb.pending')}</h3><button class="btn sm" id="cmb-roll-all">${t('cmb.roll_all')}</button></div><ul class="cmb-list">`;
        for (const r of reqs) {
            h += `<li class="cmb-row req"><span class="cmb-name">${esc(r.name)}: <small>${esc(reqText(r))}</small></span>
                <input class="cmb-die" data-req="${r.id}" inputmode="numeric" placeholder="d20">
                <button class="btn sm" data-req-ok="${r.id}">${t('cmb.ok')}</button>
                <button class="btn sm" data-req-auto="${r.id}">🎲</button></li>`;
        }
        return h + '</ul>';
    }

    function manualResHtml(gm) {
        const list = (gm.resolutions || []).filter(r => !r.by_player && r.source === 'manual' &&
            (r.stage === 'attack' || (r.stage === 'damage' && !r.damage_manual && !r.damage_auto)));
        let h = '';
        for (const r of list) {
            h += `<div class="section cmb-res"><b>${esc(r.actor_name)} · ${esc(nm(r.name))}</b>`;
            if (r.stage === 'attack') {
                h += `<p class="small muted">${t('cmb.attack_dice')}</p>`;
                for (const tg of r.targets) {
                    const mode = tg.mode !== 'normal' ? ` <small class="warn">(${t('cmb.mode.' + tg.mode)})</small>` : '';
                    h += `<label class="row small">${esc(tg.name)} · ${t('g.ac')} ${tg.ac}${mode}
                        <input class="cmb-die" data-atk="${r.id}" data-mid="${tg.mid}" inputmode="numeric" placeholder="d20"></label>`;
                }
                h += `<div class="actions"><button class="btn sm primary" data-atk-send="${r.id}">${t('cmb.send')}</button>
                    <button class="btn sm" data-atk-auto="${r.id}">🎲</button><button class="btn sm ghost" data-res-cancel="${r.id}">${t('cmb.cancel')}</button></div>`;
            } else {
                const parts = (r.damage_parts || []).map(p => `${p.dice} ${dmgType(p.type)}`).join(' + ') || r.heal || '';
                const crit = r.targets.some(tg => tg.crit);
                h += `<p class="small muted">${esc(t('cmb.damage_dice', { dice: parts }))}${crit ? ' — ' + t('pl.crit_hint') : ''}</p>
                    <div class="actions"><input class="cmb-die" data-dmg="${r.id}" inputmode="numeric" placeholder="∑">
                    <button class="btn sm primary" data-dmg-send="${r.id}">${t('cmb.send')}</button>
                    <button class="btn sm" data-dmg-auto="${r.id}">🎲</button></div>`;
            }
            h += '</div>';
        }
        return h;
    }

    function actorHtml(gm) {
        const mid = actorMid(gm);
        if (mid == null) return `<p class="hint" style="padding:0 14px">${t('cmb.select_hint')}</p>`;
        const ch = chars()[mid];
        let h = `<div class="subhead"><h3>${esc(t('cmb.actions_of', { name: ch?.name || '' }))}</h3></div>`;
        if (S.aim && S.aim.mid === mid) return h + aimHtml();
        const o = S.optsFor === mid ? S.opts : null;
        if (!o) return h + `<p class="hint" style="padding:0 14px">…</p>`;
        const ctx = { spell_dc: o.spell_dc, spell_attack: o.spell_attack, level: o.level };
        const opts = o.options || [];
        if (!opts.length) return h + `<p class="hint" style="padding:0 14px">${t('cmb.no_options')}</p>`;
        const groups = {};
        for (const op of opts) {
            const g = op.kind === 'spell' ? (op.level ? t('g.level_n', { n: op.level }) : t('g.cantrip'))
                : op.kind === 'weapon' ? t('pl.attacks') : t('pl.' + (op.section || 'actions'));
            (groups[g] = groups[g] || []).push(op);
        }
        h += '<div class="cmb-opts">';
        for (const [g, list] of Object.entries(groups)) {
            h += `<div class="small muted cmb-group">${esc(g)}</div>`;
            for (const op of list) {
                const recharging = gm.combat.order?.find(x => x.mid === mid)?.recharging?.includes(op.id);
                h += `<button class="cmb-opt ${recharging ? 'off' : ''}" data-opt="${esc(op.id)}"><b>${esc(nm(op.name))}</b>
                    <small>${esc(optionSummary(op, fmtSq, ctx))}</small></button>`;
            }
        }
        return h + '</div>';
    }

    function aimHtml() {
        const a = S.aim, o = a.opt, auto = o.auto || {};
        const ids = auto.area ? a.preview : a.targets;
        const chips = ids.map(id => `<span class="chip ${chars()[id]?.char_type === 'enemy' ? 'enemy' : ''}" data-untarget="${id}">${esc(nameOf(id))} ✕</span>`).join('')
            || `<span class="small muted">${t('pl.nobody')}</span>`;
        const ctx = S.opts ? { spell_dc: S.opts.spell_dc, spell_attack: S.opts.spell_attack, level: S.opts.level } : {};
        let slots = '';
        if (o.level > 0) {
            const lv = [];
            for (let l = o.level; l <= 9; l++) lv.push(l);
            slots = `<div class="seg" id="cmb-slot">${lv.map(l => `<button data-slot="${l}" aria-pressed="${a.slot === l}">${l}°</button>`).join('')}</div>`;
        }
        const modes = auto.attack ? `<div class="seg" id="cmb-mode">${['normal', 'advantage', 'disadvantage'].map(m =>
            `<button data-mode="${m}" aria-pressed="${a.mode === m}">${t('cmb.mode.' + m)}</button>`).join('')}</div>` : '';
        const ready = ids.length || (!auto.attack && !auto.save && !auto.area && !auto.auto_hit && !auto.heal && !auto.damage);
        return `<div class="section cmb-aim"><b>${esc(nm(o.name))}</b>
            <p class="small">${esc(optionSummary(o, fmtSq, ctx))}</p>
            <p class="small muted">${auto.area ? t('cmb.aim_area') : t('cmb.pick_targets')}</p>
            <div class="chips">${chips}</div>${slots}${modes}
            <div class="actions"><button class="btn primary" id="cmb-go-auto" ${ready ? '' : 'disabled'}>${t('cmb.roll_auto')}</button>
            <button class="btn" id="cmb-go-manual" ${ready ? '' : 'disabled'}>${t('cmb.roll_manual')}</button>
            <button class="btn ghost" id="cmb-aim-cancel">${t('cmb.cancel')}</button></div></div>`;
    }

    function resultsHtml(gm) {
        const done = (gm.resolutions || []).filter(r => r.stage === 'done').sort((a, b) => b.id - a.id).slice(0, 3);
        if (!done.length) return '';
        let h = `<div class="subhead"><h3>${t('cmb.results')}</h3></div><ul class="cmb-results">`;
        for (const r of done) {
            const lines = r.targets.map(tg => {
                let s = esc(tg.name) + ': ';
                if (tg.heal) s += t('pl.res.heal', { n: tg.heal });
                else {
                    if ('save_dc' in r) s += tg.save ? t(tg.save.success ? 'pl.res.save_ok' : 'pl.res.save_fail') + (tg.save.total != null ? ` (${tg.save.total})` : '') : '…';
                    else s += tg.hit === false ? t('pl.res.miss') : (tg.crit ? t('pl.res.crit') : t('pl.res.hit'));
                    if (tg.total != null && !('save_dc' in r)) s += ` (${tg.total} ${t('log.vs_ac', { ac: tg.ac }).trim()})`;
                    if (tg.final != null) s += ' · ' + t('pl.res.dmg', { n: tg.final }) + (tg.outcome === 'half' ? t('log.half') : '');
                }
                return s;
            }).join('<br>') || t('pl.nobody');
            h += `<li><b>${esc(r.actor_name)} · ${esc(nm(r.name))}</b><br><small>${lines}</small></li>`;
        }
        return h + '</ul>';
    }

    function toolsHtml(gm) {
        const pcs = Object.values(chars()).filter(c => c.char_type === 'pc');
        const st = gm.settings || {};
        const abs = ['str', 'dex', 'con', 'int', 'wis', 'cha'];
        return `<details class="cmb-tools"><summary>${t('cmb.tools')}</summary>
            <div class="stack" style="padding:8px 14px">
                <b class="small">${t('cmb.ask_roll')}</b>
                <div class="row wrap">
                    <select id="cmb-rq-who">${pcs.map(c => `<option value="${c.marker_id}">${esc(c.name)}</option>`).join('')}</select>
                    <select id="cmb-rq-kind"><option value="save">${t('cmb.ask_save')}</option><option value="check">${t('cmb.ask_check')}</option></select>
                    <select id="cmb-rq-ab">${abs.map(a => `<option value="${a}">${abName(a)}</option>`).join('')}</select>
                    <input id="cmb-rq-dc" inputmode="numeric" placeholder="${t('cmb.dc')}" style="width:64px">
                    <button class="btn sm primary" id="cmb-rq-send" ${pcs.length ? '' : 'disabled'}>${t('cmb.send_req')}</button>
                </div>
                <b class="small">${t('cmb.dm_roll')}</b>
                <div class="row wrap"><input id="cmb-roll-expr" value="1d20" style="width:110px">
                    <label class="row small"><input type="checkbox" id="cmb-roll-secret"> ${t('cmb.secret')}</label>
                    <button class="btn sm" id="cmb-roll-go">${t('cmb.roll')}</button></div>
                <button class="btn sm" id="cmb-long-rest">${t('cmb.long_rest')}</button>
            </div></details>
            <details class="cmb-tools"><summary>${t('cmb.settings')}</summary><div class="stack" style="padding:8px 14px">
                ${['enforce_turns', 'free_move', 'reveal_monster_hp', 'auto_player_saves', 'magnet_moves'].map(k =>
                    `<label class="row small"><input type="checkbox" data-setting="${k}" ${st[k] ? 'checked' : ''}> ${t('cmb.set.' + k)}</label>`).join('')}
            </div></details>`;
    }

    function logHtml(gm) {
        const items = [...(gm.log || [])].reverse().slice(0, 60).map(e => {
            const txt = fmtLog(e, true, fmtSq);
            return txt ? `<li class="${e.type}">${esc(txt)}</li>` : '';
        }).join('');
        return `<details class="cmb-tools" open><summary>${t('cmb.log')}</summary><ol class="cmb-log">${items}</ol></details>`;
    }

    function bindCombat(el, gm) {
        const q = sel => el.querySelector(sel);
        el.querySelectorAll('[data-pick]').forEach(cb => cb.onchange = () => {
            const mid = +cb.dataset.pick;
            if (cb.checked) S.excluded.delete(mid); else S.excluded.add(mid);
        });
        q('#cmb-start')?.addEventListener('click', () => {
            const mids = Object.keys(minis()).map(Number).filter(mid => chars()[mid] && !S.excluded.has(mid));
            post('/api/combat/start', { marker_ids: mids });
        });
        q('#cmb-begin')?.addEventListener('click', () => post('/api/combat/begin'));
        q('#cmb-next')?.addEventListener('click', () => { S.aim = null; post('/api/combat/next').then(() => selectToken(null)); });
        q('#cmb-prev')?.addEventListener('click', () => post('/api/combat/prev'));
        q('#cmb-end')?.addEventListener('click', () => { if (confirm(t('cmb.end_q'))) post('/api/combat/end'); });
        q('#cmb-add')?.addEventListener('click', () => post('/api/combat/add', { marker_id: selectedMiniId }));
        el.querySelectorAll('[data-sel]').forEach(li => li.addEventListener('click', e => {
            if (e.target.closest('button, input')) return;
            selectToken(+li.dataset.sel);
        }));
        el.querySelectorAll('[data-rm]').forEach(b => b.onclick = () => post('/api/combat/remove', { marker_id: +b.dataset.rm }));
        el.querySelectorAll('[data-loot]').forEach(b => b.onclick = () => openLoot(+b.dataset.loot));
        el.querySelectorAll('[data-init]').forEach(inp => inp.onkeydown = e => {
            if (e.key === 'Enter' && inp.value.trim()) post('/api/combat/initiative', { marker_id: +inp.dataset.init, total: parseInt(inp.value, 10) });
        });
        // pending requests
        q('#cmb-roll-all')?.addEventListener('click', () => post('/api/combat/auto_answer', {}));
        el.querySelectorAll('[data-req-ok]').forEach(b => b.onclick = () => {
            const v = parseInt(el.querySelector(`[data-req="${b.dataset.reqOk}"]`).value, 10);
            if (!(v >= 1 && v <= 20)) { toast(t('err.bad_die'), 'error'); return; }
            post('/api/combat/answer', { request_id: +b.dataset.reqOk, nat: v });
        });
        el.querySelectorAll('[data-req-auto]').forEach(b => b.onclick = () => post('/api/combat/answer', { request_id: +b.dataset.reqAuto }));
        // DM real dice
        el.querySelectorAll('[data-atk-send]').forEach(b => b.onclick = () => {
            const nats = {};
            for (const inp of el.querySelectorAll(`[data-atk="${b.dataset.atkSend}"]`)) {
                const v = parseInt(inp.value, 10);
                if (!(v >= 1 && v <= 20)) { toast(t('err.bad_die'), 'error'); return; }
                nats[inp.dataset.mid] = v;
            }
            post('/api/combat/submit', { resolution_id: +b.dataset.atkSend, attack_nats: nats });
        });
        el.querySelectorAll('[data-atk-auto]').forEach(b => b.onclick = () => post('/api/combat/submit', { resolution_id: +b.dataset.atkAuto, attack_nats: 'auto' }));
        el.querySelectorAll('[data-dmg-send]').forEach(b => b.onclick = () => {
            const v = parseInt(el.querySelector(`[data-dmg="${b.dataset.dmgSend}"]`).value, 10);
            if (!(v >= 0)) { toast(t('err.need_dice'), 'error'); return; }
            post('/api/combat/submit', { resolution_id: +b.dataset.dmgSend, damage: v });
        });
        el.querySelectorAll('[data-dmg-auto]').forEach(b => b.onclick = () => post('/api/combat/submit', { resolution_id: +b.dataset.dmgAuto, damage: 'auto' }));
        el.querySelectorAll('[data-res-cancel]').forEach(b => b.onclick = () => post('/api/combat/cancel', { resolution_id: +b.dataset.resCancel }));
        // actions
        el.querySelectorAll('[data-opt]').forEach(b => b.onclick = () => startAim(b.dataset.opt));
        el.querySelectorAll('[data-untarget]').forEach(ch => ch.onclick = () => {
            const id = +ch.dataset.untarget;
            if (S.aim.opt.auto?.area) S.aim.preview = S.aim.preview.filter(x => x !== id);
            S.aim.targets = S.aim.targets.filter(x => x !== id);
            S.aim.excludedPreview = [...(S.aim.excludedPreview || []), id];
            update(true);
        });
        el.querySelectorAll('#cmb-slot [data-slot]').forEach(b => b.onclick = () => { S.aim.slot = +b.dataset.slot; update(true); });
        el.querySelectorAll('#cmb-mode [data-mode]').forEach(b => b.onclick = () => { S.aim.mode = b.dataset.mode; update(true); });
        q('#cmb-go-auto')?.addEventListener('click', () => execute('auto'));
        q('#cmb-go-manual')?.addEventListener('click', () => execute('manual'));
        q('#cmb-aim-cancel')?.addEventListener('click', cancelAim);
        // tools
        q('#cmb-rq-send')?.addEventListener('click', () => {
            const dc = parseInt($('cmb-rq-dc').value, 10);
            post('/api/combat/request_roll', { marker_id: +$('cmb-rq-who').value, kind: $('cmb-rq-kind').value,
                ability: $('cmb-rq-ab').value, dc: Number.isNaN(dc) ? null : dc });
        });
        q('#cmb-roll-go')?.addEventListener('click', async () => {
            const j = await post('/api/roll', { expr: $('cmb-roll-expr').value, secret: $('cmb-roll-secret').checked });
            if (j) toast(`${$('cmb-roll-expr').value} = ${j.result.total}${j.result.dice?.length ? ` [${j.result.dice.join(', ')}]` : ''}`, 'ok');
        });
        q('#cmb-long-rest')?.addEventListener('click', () => post('/api/combat/long_rest', {}));
        el.querySelectorAll('[data-setting]').forEach(cb => cb.onchange = () => post('/api/combat/settings', { [cb.dataset.setting]: cb.checked }));
    }

    // ============================================================ aiming on the map
    function startAim(optId) {
        const gm = game();
        const mid = actorMid(gm);
        const opt = (S.opts?.options || []).find(o => o.id === optId);
        if (mid == null || !opt) return;
        S.aim = { mid, opt, targets: [], point: null, fixed: false, slot: opt.level || null, mode: 'normal', preview: [], excludedPreview: [] };
        const a = opt.auto?.area;
        if (a && (a.shape === 'emanation' || (opt.kind === 'spell' && spellRangeSquares(opt) === 0 && ['sphere', 'cylinder'].includes(a.shape)))) {
            S.aim.fixed = true;
            refreshPreview();
        }
        update(true);
    }
    function cancelAim() { S.aim = null; update(true); }

    function aimShape() {
        const a = S.aim;
        if (!a?.opt.auto?.area) return null;
        const m = minis()[a.mid];
        if (!m) return null;
        const selfRange = a.opt.kind !== 'spell' || spellRangeSquares(a.opt) === 0;
        return RulesGeo.areaShape(a.opt.auto.area, { x: m.x_mm, y: m.y_mm }, m.size_cells, a.point, selfRange, cellMm());
    }
    function refreshPreview() {
        const sh = aimShape();
        if (!sh) { S.aim.preview = []; return; }
        const area = S.aim.opt.auto.area;
        S.aim.preview = Object.entries(minis()).map(([id, m]) => [+id, m]).filter(([id, m]) => {
            const ch = chars()[id];
            if (!ch || ch.conditions?.includes('dead')) return false;
            if (id === S.aim.mid && (sh.type !== 'circle' || area.shape === 'emanation')) return false;
            if (S.aim.excludedPreview.includes(id)) return false;
            return RulesGeo.creatureInShape(sh, m.x_mm, m.y_mm, m.size_cells, cellMm());
        }).map(([id]) => id);
    }

    async function execute(source) {
        const a = S.aim, auto = a.opt.auto || {};
        const body = { actor: a.mid, option_id: a.opt.id, source, mode: a.mode === 'normal' ? null : a.mode };
        if (auto.area) {
            body.targets = a.preview;          // what the DM sees (after unticking allies) is what gets hit
            if (a.point) body.aim = { x_mm: a.point.x, y_mm: a.point.y };
        } else body.targets = a.targets;
        if (a.opt.level > 0) body.slot_level = a.slot || a.opt.level;
        const j = await post('/api/combat/act', body);
        if (j) { S.aim = null; update(true); }
    }

    function pointerDown(p) {
        if (S.placing) { placeMonster(p); return true; }
        if (!S.aim) return false;
        if (S.aim.opt.auto?.area) {
            S.aim.point = { x: p.x, y: p.y };
            S.aim.fixed = true;
            refreshPreview();
            update(true);
            return true;
        }
        const tok = hitToken(p);
        if (tok !== null) {
            const i = S.aim.targets.indexOf(tok);
            if (i >= 0) S.aim.targets.splice(i, 1);
            else S.aim.targets.push(tok);
            update(true);
        }
        return true;
    }
    function pointerMove(p) {
        if (S.aim?.opt.auto?.area && !S.aim.fixed) {
            S.aim.point = { x: p.x, y: p.y };
            refreshPreview();
            update();
            return true;
        }
        return false;
    }
    document.addEventListener('keydown', e => {
        if (e.key !== 'Escape') return;
        if (S.aim) { cancelAim(); }
        if (S.placing) { S.placing = null; toast(t('cmb.cancel')); }
    });

    // ============================================================ map overlay
    function render(ctx, cw, ch, cell, pulse) {
        const gm = game();
        if (!gm) return;
        const tm = tableMM();
        const k = viewW / tm.w;                       // px per mm
        const X = x => x * k, Y = y => y * (viewH / tm.h);
        // current turn: a brass ring that breathes
        const cur = gm.combat?.current != null ? minis()[gm.combat.current] : null;
        if (cur) {
            const r = RulesGeo.footprint(cur.size_cells) * cell / 2 + 6 + pulse * 4;
            ctx.save(); ctx.beginPath(); ctx.arc(X(cur.x_mm), Y(cur.y_mm), r, 0, Math.PI * 2);
            ctx.strokeStyle = `rgba(212,169,79,${0.55 + 0.4 * pulse})`; ctx.lineWidth = 3; ctx.stroke(); ctx.restore();
        }
        // plans the players shared from their phones
        for (const [mid, plan] of Object.entries(gm.plans || {})) {
            const m = minis()[mid], c = chars()[mid];
            if (!m) continue;
            ctx.save(); ctx.setLineDash([6, 5]); ctx.lineWidth = 2;
            ctx.strokeStyle = rgb(c?.color, 0.9); ctx.fillStyle = rgb(c?.color, 0.15);
            if (plan.kind === 'move' && plan.path?.length) {
                ctx.beginPath(); ctx.moveTo(X(m.x_mm), Y(m.y_mm));
                for (const pt of plan.path) ctx.lineTo(X(pt[0]), Y(pt[1]));
                ctx.stroke();
            } else if (plan.kind === 'aim' && plan.shape) {
                RulesGeo.tracePath(ctx, plan.shape, X, Y, k); ctx.fill(); ctx.stroke();
            }
            ctx.restore();
        }
        // a die over tokens that owe a roll
        for (const r of gm.requests || []) {
            const m = minis()[r.mid];
            if (!m) continue;
            const x = X(m.x_mm), y = Y(m.y_mm) - RulesGeo.footprint(m.size_cells) * cell / 2 - 10;
            ctx.save(); ctx.fillStyle = '#d4a94f'; ctx.beginPath(); ctx.arc(x, y, 9, 0, Math.PI * 2); ctx.fill();
            ctx.fillStyle = '#1b1406'; ctx.font = '700 11px system-ui'; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
            ctx.fillText('?', x, y + 0.5); ctx.restore();
        }
        if (!S.aim) return;
        const a = S.aim, m = minis()[a.mid];
        if (!m) return;
        // range ring(s)
        const o = a.opt, auto = o.auto || {};
        let normal = null, long = null;
        if (o.kind === 'spell') normal = spellRangeSquares(o);
        else if (auto.attack?.range_sq) [normal, long] = auto.attack.range_sq;
        else if (auto.attack) normal = auto.attack.reach_sq || 1;
        const rad = n => (n + RulesGeo.footprint(m.size_cells) / 2) * tm.cw * k;
        ctx.save(); ctx.setLineDash([8, 6]); ctx.lineWidth = 2;
        if (normal) { ctx.strokeStyle = 'rgba(105,198,207,0.9)'; ctx.beginPath(); ctx.arc(X(m.x_mm), Y(m.y_mm), rad(normal), 0, Math.PI * 2); ctx.stroke(); }
        if (long) { ctx.strokeStyle = 'rgba(105,198,207,0.4)'; ctx.beginPath(); ctx.arc(X(m.x_mm), Y(m.y_mm), rad(long), 0, Math.PI * 2); ctx.stroke(); }
        ctx.restore();
        const sh = aimShape();
        if (sh) {
            ctx.save();
            RulesGeo.tracePath(ctx, sh, X, Y, k);
            ctx.fillStyle = 'rgba(224,81,58,0.24)'; ctx.fill();
            ctx.strokeStyle = 'rgba(255,140,110,0.95)'; ctx.lineWidth = 2; ctx.stroke();
            ctx.restore();
        }
        for (const id of (auto.area ? a.preview : a.targets)) {
            const tmn = minis()[id];
            if (!tmn) continue;
            ctx.save(); ctx.setLineDash([5, 3]); ctx.lineWidth = 3; ctx.strokeStyle = '#ff6a4d';
            ctx.beginPath(); ctx.arc(X(tmn.x_mm), Y(tmn.y_mm), RulesGeo.footprint(tmn.size_cells) * cell / 2 + 4, 0, Math.PI * 2); ctx.stroke();
            ctx.restore();
        }
    }

    // ============================================================ compendium ("Manuale")
    const KINDS = ['monsters', 'spells', 'magic_items', 'weapons', 'armor', 'classes', 'glossary', 'feats', 'species', 'manual'];
    function loadComp() {
        if (S.comp) return Promise.resolve(S.comp);
        if (!S.compPromise) {
            S.compPromise = fetch('/api/compendium/index').then(r => r.ok ? r.json() : Promise.reject(r))
                .then(j => { S.comp = j; return j; })
                .catch(() => { S.compPromise = null; toast(t('err.no_compendium'), 'error'); return null; });
        }
        return S.compPromise;
    }
    async function entry(kind, id) {
        const key = kind + '/' + id;
        if (!S.cache[key]) {
            const r = await fetch(`/api/compendium/${kind}/${encodeURIComponent(id)}`);
            if (!r.ok) throw new Error('not found');
            S.cache[key] = await r.json();
        }
        return S.cache[key];
    }

    async function renderBook() {
        const el = $('bk');
        if (!el) return;
        if (!S.comp) {
            el.innerHTML = `<p class="hint" style="padding:14px">${t('bk.loading')}</p>`;
            await loadComp();
            if (!S.comp) return;
        }
        const b = S.bk;
        const classes = S.comp.classes || [];
        el.innerHTML = `<div class="bk-bar">
                <select id="bk-kind">${KINDS.map(k => `<option value="${k}" ${k === b.kind ? 'selected' : ''}>${t('bk.kind.' + k)}</option>`).join('')}</select>
                <input id="bk-q" type="search" value="${esc(b.q)}" placeholder="${esc(t('bk.search'))}">
            </div>
            <div class="bk-filters" id="bk-filters">
                ${b.kind === 'monsters' ? `<label class="small">${t('bk.cr')} <select id="bk-cr"><option value="">${t('bk.any')}</option>
                    ${['0-1', '2-4', '5-10', '11-16', '17-30'].map(r => `<option ${b.cr === r ? 'selected' : ''}>${r}</option>`).join('')}</select></label>` : ''}
                ${b.kind === 'spells' ? `<label class="small">${t('bk.level')} <select id="bk-level"><option value="">${t('bk.any')}</option>
                    ${[0, 1, 2, 3, 4, 5, 6, 7, 8, 9].map(l => `<option value="${l}" ${b.level === String(l) ? 'selected' : ''}>${l === 0 ? t('g.cantrip') : l}</option>`).join('')}</select></label>
                    <label class="small">${t('bk.class')} <select id="bk-cls"><option value="">${t('bk.any')}</option>
                    ${classes.map(c => `<option value="${c.id}" ${b.cls === c.id ? 'selected' : ''}>${esc(nm(c.name))}</option>`).join('')}</select></label>` : ''}
            </div>
            <ul class="bk-list" id="bk-list"></ul>
            <p class="small muted bk-attr">${esc(S.comp.meta?.attribution?.[LANG === 'it' ? 'it' : 'en'] || '')}</p>`;
        $('bk-kind').onchange = e => { b.kind = e.target.value; b.q = ''; renderBook(); };
        $('bk-q').oninput = e => { b.q = e.target.value; renderList(); };
        $('bk-cr')?.addEventListener('change', e => { b.cr = e.target.value; renderList(); });
        $('bk-level')?.addEventListener('change', e => { b.level = e.target.value; renderList(); });
        $('bk-cls')?.addEventListener('change', e => { b.cls = e.target.value; renderList(); });
        renderList();
    }

    function titleOf(kind, e) {
        if (e.name) return e.name;
        if (e.term) return { it: e.term + (e.tag ? ` [${e.tag}]` : '') };
        return { it: e.title || '' };
    }
    function metaOf(kind, e) {
        switch (kind) {
            case 'monsters': return `${t('bk.cr')} ${e.cr} · ${nm(e.type)}`;
            case 'spells': return `${e.level ? t('g.level_n', { n: e.level }) : t('g.cantrip')} · ${t('g.school.' + e.school)}${e.concentration ? ' · ' + t('g.conc') : ''}${e.ritual ? ' · ' + t('g.ritual') : ''}`;
            case 'magic_items': return `${t('bk.rarity.' + e.rarity)}${e.attunement ? ' · ' + t('bk.attune') : ''}`;
            case 'weapons': return `${e.damage.dice} ${dmgType(e.damage.type)} · ${nm(e.mastery)} · ${e.cost?.it || ''}`;
            case 'armor': return `${nm(e.ac_text)} · ${e.cost?.it || ''}`;
            case 'classes': return e.hit_die ? t('bk.class.hd', { n: e.hit_die }) : '';
            case 'manual': return `p. ${e.pages[0]}–${e.pages[1]}`;
            default: return '';
        }
    }
    function renderList() {
        const b = S.bk, list = S.comp?.[b.kind] || [];
        const q = fold(b.q);
        let items = list.filter(e => {
            const tt = titleOf(b.kind, e);
            if (q && !fold(tt.it + ' ' + (tt.en || '')).includes(q)) return false;
            if (b.kind === 'monsters' && b.cr) {
                const [lo, hi] = b.cr.split('-').map(Number);
                if (e.cr_num < lo || e.cr_num > hi) return false;
            }
            if (b.kind === 'spells') {
                if (b.level !== '' && e.level !== +b.level) return false;
                if (b.cls && !e.classes.includes(b.cls)) return false;
            }
            return true;
        });
        if (!['manual', 'classes'].includes(b.kind)) items = items.sort((x, y) => fold(nm(titleOf(b.kind, x))).localeCompare(fold(nm(titleOf(b.kind, y)))));
        const shown = items.slice(0, 250);
        $('bk-list').innerHTML = `<li class="small muted bk-count">${t('bk.results', { n: items.length })}</li>` + shown.map(e => {
            const tt = titleOf(b.kind, e);
            const sub = tt.en && LANG === 'it' ? ` <small class="muted">${esc(tt.en)}</small>` : '';
            return `<li><button class="bk-item" data-id="${esc(e.id)}"><b>${esc(nm(tt))}</b>${sub}<small>${esc(metaOf(b.kind, e))}</small></button></li>`;
        }).join('');
        $('bk-list').querySelectorAll('[data-id]').forEach(btn => btn.onclick = () => openEntry(b.kind, btn.dataset.id));
    }

    // ---- rich text (the builder writes "**Label** text", "• item", "| a | b", "## heading")
    function rich(text) {
        const lines = String(text || '').split('\n');
        let html = '', inList = false, inTable = false;
        const close = () => { if (inList) { html += '</ul>'; inList = false; } if (inTable) { html += '</table>'; inTable = false; } };
        for (const raw of lines) {
            const line = raw.trim();
            if (!line) continue;
            const inline = s => esc(s).replace(/\*\*(.+?)\*\*/g, '<b>$1</b>');
            if (line.startsWith('• ')) { if (inTable) { html += '</table>'; inTable = false; } if (!inList) { html += '<ul>'; inList = true; } html += `<li>${inline(line.slice(2))}</li>`; continue; }
            if (line.startsWith('| ')) { if (inList) { html += '</ul>'; inList = false; } if (!inTable) { html += '<table class="bk-table">'; inTable = true; } html += `<tr>${line.slice(2).split(' | ').map(c => `<td>${inline(c)}</td>`).join('')}</tr>`; continue; }
            close();
            if (line.startsWith('## ')) html += `<h4>${inline(line.slice(3))}</h4>`;
            else html += `<p>${inline(line)}</p>`;
        }
        close();
        return html;
    }
    function blocksHtml(blocks) {
        let html = '', rows = [];
        const flush = () => { if (rows.length) { html += `<table class="bk-table">${rows.join('')}</table>`; rows = []; } };
        for (const b of blocks) {
            const [kind, text, label] = b;
            if (kind === 'row') { rows.push(`<tr>${(Array.isArray(text) ? text : [text]).map(c => `<td>${esc(c)}</td>`).join('')}</tr>`); continue; }
            flush();
            if (/^h[1-4]$/.test(kind)) html += `<${kind === 'h1' ? 'h2' : kind === 'h2' ? 'h3' : 'h4'}>${esc(text)}</${kind === 'h1' ? 'h2' : kind === 'h2' ? 'h3' : 'h4'}>`;
            else if (kind === 'li') html += `<ul><li>${label ? `<b>${esc(label)}</b> ` : ''}${esc(text)}</li></ul>`;
            else html += `<p>${label ? `<b>${esc(label)}</b> ` : ''}${esc(text)}</p>`;
        }
        flush();
        return html.replace(/<\/ul><ul>/g, '');
    }

    function charOptions(filter = () => true) {
        return Object.values(chars()).filter(filter).sort((a, b) => a.name.localeCompare(b.name))
            .map(c => `<option value="${c.marker_id}">${esc(c.name)}</option>`).join('');
    }

    async function openEntry(kind, id) {
        let e;
        try { e = await entry(kind, id); } catch (_) { toast(t('err.not_found'), 'error'); return; }
        let h = '';
        const tt = titleOf(kind, e);
        h += `<h2>${esc(nm(tt))}${tt.en && LANG === 'it' ? ` <small class="muted">${esc(tt.en)}</small>` : ''}</h2>`;
        if (kind === 'monsters') h += monsterHtml(e);
        else if (kind === 'spells') {
            h += `<p class="bk-sub">${esc(nm(e.school_line) || metaOf('spells', e))}</p>
                <p><b>${t('pl.sp.time')}:</b> ${esc(nm(e.casting_time))}<br><b>${t('pl.sp.range')}:</b> ${esc(nm(e.range))}<br>
                <b>${t('pl.sp.comp')}:</b> ${esc(nm(e.components))}<br><b>${t('pl.sp.dur')}:</b> ${esc(nm(e.duration))}</p>
                ${rich(nm(e.text))}${nm(e.higher) ? `<p><i>${esc(nm(e.higher))}</i></p>` : ''}
                <div class="bk-actions"><label>${t('bk.teach')} <select id="bk-who">${charOptions(c => c.char_type !== 'enemy')}</select></label>
                <button class="btn primary" id="bk-teach">${t('bk.teach')}</button></div>`;
        } else if (kind === 'magic_items') {
            h += `<p class="bk-sub">${esc(nm(e.sub))}</p>${rich(nm(e.text))}` + giveHtml();
        } else if (kind === 'weapons') {
            h += `<table class="bk-table"><tr><td>${t('bk.w.damage')}</td><td>${esc(e.damage.dice)} ${esc(dmgType(e.damage.type))}</td></tr>
                <tr><td>${t('bk.w.props')}</td><td>${esc(nm(e.properties) || '—')}</td></tr><tr><td>${t('bk.w.mastery')}</td><td>${esc(nm(e.mastery))}</td></tr>
                <tr><td>${t('bk.w.weight')}</td><td>${esc(nm(e.weight))}</td></tr><tr><td>${t('bk.w.cost')}</td><td>${esc(e.cost.it)}</td></tr></table>
                <p class="small muted">${esc(nm(e.category))}</p>` + giveHtml();
        } else if (kind === 'armor') {
            h += `<table class="bk-table"><tr><td>${t('bk.a.ac')}</td><td>${esc(nm(e.ac_text))}</td></tr>
                ${e.str_minimum ? `<tr><td>${t('bk.a.str')}</td><td>${e.str_minimum}</td></tr>` : ''}
                ${e.stealth_disadvantage ? `<tr><td colspan="2">${t('bk.a.stealth')}</td></tr>` : ''}
                <tr><td>${t('bk.w.weight')}</td><td>${esc(nm(e.weight))}</td></tr><tr><td>${t('bk.w.cost')}</td><td>${esc(e.cost.it)}</td></tr></table>` + giveHtml();
        } else if (kind === 'classes') h += classHtml(e);
        else if (kind === 'manual') h += blocksHtml(e.blocks);
        else h += rich(e.text) + (e.en?.text && LANG !== 'it' ? `<hr>${rich(e.en.text)}` : '');
        showOverlay(h);
        bindEntry(kind, e);
    }
    function giveHtml() {
        return `<div class="bk-actions"><label>${t('bk.give')} <select id="bk-who">${charOptions(c => c.char_type !== 'enemy')}</select></label>
            <button class="btn primary" id="bk-give">${t('bk.give')}</button></div>`;
    }
    function monsterHtml(m) {
        const abs = ['str', 'dex', 'con', 'int', 'wis', 'cha'];
        const mod = v => signed(Math.floor((v - 10) / 2));
        const line = (label, val) => val ? `<div><b>${label}</b> ${esc(val)}</div>` : '';
        let h = `<p class="bk-sub">${esc(nm(m.type))}</p><div class="sb">
            <div><b>${t('bk.sb.ac')}</b> ${m.ac} &nbsp; <b>${t('bk.sb.init')}</b> ${signed(m.init_mod)}</div>
            <div><b>${t('bk.sb.hp')}</b> ${m.hp} (${esc(m.hp_roll || '')})</div>
            ${line(t('bk.sb.speed'), nm(m.speed))}
            <table class="sb-abil"><tr>${abs.map(a => `<th>${t('g.abs.' + a)}</th>`).join('')}</tr>
                <tr>${abs.map(a => `<td><b>${m.scores[a]}</b><br><small>${mod(m.scores[a])} · ${t('bk.sb.save')} ${signed(m.saves[a])}</small></td>`).join('')}</tr></table>
            ${line(t('bk.sb.skills'), m.skills_it)}${line(t('bk.sb.resist'), m.resistances_it)}${line(t('bk.sb.vuln'), m.vulnerabilities_it)}
            ${line(t('bk.sb.immune'), m.immunities_it)}${line(t('bk.sb.senses'), m.senses_it)}${line(t('bk.sb.languages'), m.languages_it)}
            <div><b>${t('bk.sb.cr')}</b> ${esc(m.cr)} (${t('bk.sb.xp', { xp: fmtNumber(m.xp, 0) })})</div></div>`;
        for (const sec of ['traits', 'actions', 'bonus_actions', 'reactions', 'legendary_actions']) {
            const list = m[sec] || [];
            if (!list.length) continue;
            h += `<h3>${t('bk.sb.' + sec)}</h3>`;
            for (const a of list) {
                const title = nm(a.name);
                h += `<p>${title ? `<b><i>${esc(title)}.</i></b> ` : ''}${esc(nm(a.text))}</p>`;
            }
        }
        h += `<div class="bk-actions">
            <label>${t('bk.count')} <input id="bk-count" type="number" min="1" max="20" value="1" style="width:64px"></label>
            <label class="row small"><input type="checkbox" id="bk-rollhp"> ${t('bk.roll_hp')}</label>
            <button class="btn primary" id="bk-place">${t('bk.place')}</button>
            <button class="btn" id="bk-loot">${t('cmb.loot')}</button></div>`;
        return h;
    }
    function classHtml(c) {
        let h = `<p class="bk-sub">${c.hit_die ? t('bk.class.hd', { n: c.hit_die }) : ''}</p><h3>${t('bk.class.traits')}</h3><table class="bk-table">`;
        h += (c.traits_it || []).map(([k, v]) => `<tr><td><b>${esc(k)}</b></td><td>${esc(v)}</td></tr>`).join('') + '</table>';
        if (c.table_it?.length) {
            h += `<h3>${t('bk.class.table')}</h3><div class="bk-scroll"><table class="bk-table small">`;
            // the PDF's two-line column titles don't split cleanly into cells: show them as a caption
            if (c.table_head_it?.length) h += `<caption class="small muted">${esc(c.table_head_it.join(' · '))}</caption>`;
            h += c.table_it.map(r => `<tr>${r.map(x => `<td>${esc(x)}</td>`).join('')}</tr>`).join('') + '</table></div>';
        }
        h += `<h3>${t('bk.class.features')}</h3>`;
        for (const f of c.features || []) h += `<details><summary>${f.level}. ${esc(nm(f.name))}</summary>${rich(nm(f.text))}</details>`;
        if (c.subclass?.features?.length) {
            h += `<h3>${esc(t('bk.class.sub', { name: nm(c.subclass.name) }))}</h3>`;
            for (const f of c.subclass.features) h += `<details><summary>${f.level}. ${esc(nm(f.name))}</summary>${rich(nm(f.text))}</details>`;
        }
        h += `<div class="bk-actions"><label>${t('bk.apply_class')} <select id="bk-who">${charOptions(ch => ch.char_type === 'pc')}</select></label>
            <label>${t('bk.at_level')} <input id="bk-lvl" type="number" min="1" max="20" value="1" style="width:64px"></label>
            <button class="btn primary" id="bk-class">${t('bk.apply_class')}</button></div>`;
        return h;
    }
    function bindEntry(kind, e) {
        const who = () => +$('bk-who')?.value;
        $('bk-teach')?.addEventListener('click', async () => { if (await post('/api/character/learn', { marker_id: who(), spell_id: e.id })) toast(t('bk.done'), 'ok'); });
        $('bk-give')?.addEventListener('click', async () => {
            const k = { magic_items: 'item', weapons: 'weapon', armor: 'armor' }[kind];
            if (await post('/api/character/give', { marker_id: who(), kind: k, id: e.id, lang: LANG })) toast(t('bk.done'), 'ok');
        });
        $('bk-class')?.addEventListener('click', async () => {
            if (await post('/api/character/class', { marker_id: who(), class_id: e.id, level: +$('bk-lvl').value || 1, lang: LANG })) toast(t('bk.done'), 'ok');
        });
        $('bk-place')?.addEventListener('click', () => {
            S.placing = { monster: e, count: Math.max(1, Math.min(20, +$('bk-count').value || 1)), rollHp: $('bk-rollhp').checked, n: 0 };
            hideOverlay();
            toast(t('bk.click_map', { name: nm(e.name), n: S.placing.count }));
        });
        $('bk-loot')?.addEventListener('click', () => openLoot(null, e.id, nm(e.name)));
    }

    async function placeMonster(p) {
        const pl = S.placing;
        const size = pl.monster.size_cells || 1;
        const at = snapCenter(p.x, p.y, size);
        pl.n += 1;
        const name = pl.count > 1 ? `${nm(pl.monster.name)} ${pl.n}` : nm(pl.monster.name);
        const j = await post('/api/compendium/spawn', { monster_id: pl.monster.id, x_mm: at.x, y_mm: at.y, name,
            roll_hp: pl.rollHp, lang: LANG === 'ru' ? 'en' : LANG });
        if (j) toast(t('bk.placed', { name: j.name }), 'ok');
        if (pl.n >= pl.count) S.placing = null;
        else toast(t('bk.click_map', { name: nm(pl.monster.name), n: pl.count - pl.n }));
    }

    async function openLoot(markerId, monsterId, label) {
        const url = markerId != null ? `/api/compendium/loot?marker_id=${markerId}` : `/api/compendium/loot?monster_id=${encodeURIComponent(monsterId)}`;
        const r = await fetch(url);
        if (!r.ok) { toast(t('err.not_found'), 'error'); return; }
        const loot = await r.json();
        const name = label || nameOf(markerId);
        const opts = charOptions(c => c.char_type !== 'enemy');
        let h = `<h2>${esc(t('bk.loot.title', { name }))}</h2><p class="small muted">${t('bk.loot.house')}</p><ul class="bk-loot">`;
        h += `<li><b>${t('bk.loot.coins', { n: fmtNumber(loot.coins_gp, 0) })}</b> <select data-who>${opts}</select>
            <button class="btn sm" data-give-coins="${loot.coins_gp}">${t('bk.loot.give')}</button></li>`;
        if (loot.gear.length) h += `<li class="small muted">${t('bk.loot.gear')}</li>`;
        loot.gear.forEach((g, i) => {
            h += `<li>${esc(nm(g.name))}${g.quantity > 1 ? ' ×' + g.quantity : ''}
                ${g.id ? `<select data-who>${opts}</select><button class="btn sm" data-give="${i}">${t('bk.loot.give')}</button>` : ''}</li>`;
        });
        h += `<li class="small muted">${t('bk.loot.magic')}</li>`;
        h += loot.magic_item ? `<li><b>${esc(nm(loot.magic_item.name))}</b> <small>(${t('bk.rarity.' + loot.magic_item.rarity)})</small>
            <select data-who>${opts}</select><button class="btn sm" data-give-magic>${t('bk.loot.give')}</button></li>`
            : `<li class="small">${t('bk.loot.none')}</li>`;
        h += `</ul><div class="bk-actions"><button class="btn" id="bk-reroll">${t('bk.loot.reroll')}</button></div>`;
        showOverlay(h);
        const ov = $('bk-overlay-body');
        const whoOf = btn => +btn.parentElement.querySelector('[data-who]').value;
        ov.querySelector('[data-give-coins]')?.addEventListener('click', async ev => {
            if (await post('/api/character/coins', { marker_id: whoOf(ev.target), gp: loot.coins_gp, label: t('bk.loot.coins_label') })) { ev.target.disabled = true; toast(t('bk.done'), 'ok'); }
        });
        ov.querySelectorAll('[data-give]').forEach(b => b.onclick = async () => {
            const g = loot.gear[+b.dataset.give];
            if (await post('/api/character/give', { marker_id: whoOf(b), kind: g.kind, id: g.id, quantity: g.quantity, lang: LANG, equip: false })) { b.disabled = true; toast(t('bk.done'), 'ok'); }
        });
        ov.querySelector('[data-give-magic]')?.addEventListener('click', async ev => {
            if (await post('/api/character/give', { marker_id: whoOf(ev.target), kind: 'item', id: loot.magic_item.id, lang: LANG })) { ev.target.disabled = true; toast(t('bk.done'), 'ok'); }
        });
        $('bk-reroll').onclick = () => openLoot(markerId, monsterId, label);
    }

    function showOverlay(html) {
        $('bk-overlay-body').innerHTML = html;
        $('bk-overlay').hidden = false;
        $('bk-overlay-body').scrollTop = 0;
    }
    function hideOverlay() { $('bk-overlay').hidden = true; }

    // ============================================================ QR code for the players
    async function openQr() {
        let info = { player_url: location.origin + '/player', dm_url: location.origin + '/' };
        try { info = await (await fetch('/api/net/info')).json(); } catch (_) { /* keep the local address */ }
        showOverlay(`<h2>${t('qr.title')}</h2>
            <div class="qr-wrap"><img src="/api/qr.svg?text=${encodeURIComponent(info.player_url)}" alt="QR" width="260" height="260">
            <p class="qr-url">${esc(info.player_url)}</p></div>
            <p>${t('qr.hint')}</p><p class="small muted">${t('qr.install')}</p>
            <p class="small">${t('qr.dm')} <b>${esc(info.dm_url)}</b></p>`);
    }

    // ============================================================ wiring
    function init() {
        document.querySelectorAll('.tabs [data-tab="book"]').forEach(b => b.addEventListener('click', () => renderBook()));
        document.querySelectorAll('.tabs [data-tab="combat"]').forEach(b => b.addEventListener('click', () => update(true)));
        $('bk-overlay-close')?.addEventListener('click', hideOverlay);
        $('bk-overlay')?.addEventListener('click', e => { if (e.target.id === 'bk-overlay') hideOverlay(); });
        $('qr-btn')?.addEventListener('click', openQr);
        $('lang-select')?.addEventListener('change', () => { setTimeout(() => { update(true); if (!$('bk').closest('[data-panel]').hidden) renderBook(); }, 0); });
    }
    init();

    return { pointerDown, pointerMove, render, update, openEntry, openQr };
})();

window.dmGame = dmGame;   // the dashboard calls the hooks through window.dmGame
