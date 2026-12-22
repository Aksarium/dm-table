'use strict';
// Game texts shared by the DM dashboard and the player app: rules terms, errors, requests and the combat log.
// Loaded after i18n.js; merges into I18N. Italian terms follow the official Italian SRD 5.2.1.

(function () {
    const it = {
        'g.ab.str': 'Forza', 'g.ab.dex': 'Destrezza', 'g.ab.con': 'Costituzione',
        'g.ab.int': 'Intelligenza', 'g.ab.wis': 'Saggezza', 'g.ab.cha': 'Carisma',
        'g.abs.str': 'FOR', 'g.abs.dex': 'DES', 'g.abs.con': 'COS', 'g.abs.int': 'INT', 'g.abs.wis': 'SAG', 'g.abs.cha': 'CAR',
        'g.dmg.acid': 'da acido', 'g.dmg.bludgeoning': 'contundenti', 'g.dmg.cold': 'da freddo', 'g.dmg.fire': 'da fuoco',
        'g.dmg.force': 'da forza', 'g.dmg.lightning': 'da fulmine', 'g.dmg.necrotic': 'necrotici', 'g.dmg.piercing': 'perforanti',
        'g.dmg.poison': 'da veleno', 'g.dmg.psychic': 'psichici', 'g.dmg.radiant': 'radiosi', 'g.dmg.slashing': 'taglienti',
        'g.dmg.thunder': 'da tuono',
        'g.shape.cone': 'cono', 'g.shape.sphere': 'sfera', 'g.shape.cylinder': 'cilindro', 'g.shape.cube': 'cubo',
        'g.shape.line': 'linea', 'g.shape.emanation': 'emanazione',
        'g.damage': '{n} danni {type}', 'g.dmg_short': '{dice} {type}',
        'g.to_hit': '{b} a colpire', 'g.save_dc': 'TS {ab} CD {dc}', 'g.reach': 'portata {d}', 'g.range': 'gittata {d}',
        'g.area': '{shape} di {d}', 'g.auto_hit': 'colpisce sempre', 'g.heal': 'cura {dice}', 'g.half': 'metà se supera',
        'g.cantrip': 'Trucchetto', 'g.level_n': '{n}° livello', 'g.conc': 'concentrazione', 'g.ritual': 'rituale',
        'g.hp': 'PF', 'g.ac': 'CA', 'g.init': 'Iniziativa', 'g.speed': 'Velocità', 'g.prof': 'Competenza',
        'g.round': 'Round {n}', 'g.dm': 'Master',
        'g.hp.ok': 'in forma', 'g.hp.bloodied': 'sanguinante', 'g.hp.down': 'a terra', 'g.hp.dead': 'morto',
        'cond.dead': 'Morto', 'cond.stable': 'Stabile',

        'err.not_your_turn': 'Non è il tuo turno.', 'err.too_far': 'Troppo lontano: ti restano {left} quadretti.',
        'err.occupied': 'Quella casella è occupata da {by}.', 'err.out_of_range': 'Fuori gittata.',
        'err.out_of_reach': '{target} è fuori portata.', 'err.no_slot': 'Nessuno slot di {level}° livello libero.',
        'err.recharging': 'Questa capacità si sta ancora ricaricando.', 'err.action_used': 'Hai già usato la tua azione.',
        'err.need_dice': 'Inserisci il risultato dei dadi.', 'err.bad_die': 'Numero del dado non valido.',
        'err.request_gone': 'Richiesta già risolta.', 'err.not_your_request': 'Questo tiro spetta a un altro giocatore.',
        'err.not_in_combat': 'Non sei nel combattimento.', 'err.combat_not_running': 'Nessun combattimento in corso.',
        'err.wait_for_initiative': 'Aspetta: si sta tirando l\'iniziativa.', 'err.unknown_creature': 'Creatura sconosciuta.',
        'err.unknown_option': 'Azione non disponibile.', 'err.resolution_gone': 'Azione già conclusa.',
        'err.not_your_action': 'Non è una tua azione.', 'err.bad_path': 'Percorso non valido.',
        'err.bad_dice': 'Espressione dei dadi non valida.', 'err.is_dead': 'È morto.',
        'err.no_combatants': 'Nessuna creatura sul tavolo.', 'err.no_compendium': 'Compendio non trovato.',
        'err.not_found': 'Non trovato.', 'err.network': 'Connessione persa con il tavolo.',

        'req.initiative': 'Tira l\'iniziativa!', 'req.save': 'Tiro salvezza su {ab}',
        'req.death_save': 'Tiro salvezza contro la morte', 'req.concentration': 'Mantieni la concentrazione',
        'req.check': 'Prova di {ab}', 'req.dc': 'CD {dc}', 'req.bonus': 'Bonus {b}', 'req.total': 'Totale {n}',
        'req.adv': 'Vantaggio: tira 2d20 e inserisci il più alto.', 'req.dis': 'Svantaggio: tira 2d20 e inserisci il più basso.',
        'req.death_hint': '10 o più: successo. 20: ti rialzi con 1 PF. 1: due fallimenti.',
        'req.conc_hint': 'Hai subito danni: se fallisci, l\'incantesimo termina.',
        'req.pick_die': 'Tocca il numero uscito sul d20', 'req.digital': 'Tira per me', 'req.send': 'Invia',
        'req.waiting': 'In attesa dei giocatori: {names}',

        'log.combat_start': '⚔ Inizia il combattimento: tirate l\'iniziativa!',
        'log.combat_end': 'Fine del combattimento ({n} round).',
        'log.initiative': '{name}: iniziativa {total}', 'log.round': '— Round {n} —', 'log.turn': '▶ Turno di {name}',
        'log.turn_end': '{name} termina il turno.', 'log.action': '{name} usa {action}', 'log.action_on': '{name} usa {action} su {targets}',
        'log.attack_hit': '{name} → {target}: {total} — colpito!', 'log.attack_crit': '{name} → {target}: 20 naturale — CRITICO!',
        'log.attack_miss': '{name} → {target}: {total} — mancato.', 'log.vs_ac': ' (CA {ac})',
        'log.damage': '{name} subisce {n} danni → {hp} PF', 'log.damage_nohp': '{name} subisce {n} danni',
        'log.heal_nohp': '{name} recupera {n} PF', 'log.damage_zero': '{name} non subisce danni',
        'log.half': ' (metà)', 'log.immune': ' (immune)', 'log.resistant': ' (resistente)', 'log.vulnerable': ' (vulnerabile)',
        'log.save_ok': '{name}: TS {ab} {total} contro CD {dc} — superato', 'log.save_fail': '{name}: TS {ab} {total} contro CD {dc} — fallito',
        'log.save_auto': '{name}: TS {ab} fallito automaticamente', 'log.save_nodc': '{name}: TS {ab} {total}',
        'log.check': '{name}: prova di {ab} {total}', 'log.check_dc': '{name}: prova di {ab} {total} contro CD {dc} — {res}',
        'log.ok': 'riuscita', 'log.fail': 'fallita',
        'log.heal': '{name} recupera {n} PF → {hp}', 'log.down': '{name} crolla a 0 PF, privo di sensi!',
        'log.dead': '☠ {name} è morto.', 'log.death_fail': '{name} subisce danni a 0 PF: {n} fallimenti.',
        'log.ds.success': '{name}: TS contro la morte {nat} — successo', 'log.ds.failure': '{name}: TS contro la morte {nat} — fallimento',
        'log.ds.stable': '{name} è stabile.', 'log.ds.revive': '{name}: 20 naturale — si rialza con 1 PF!',
        'log.ds.dead': '☠ {name} muore.',
        'log.conc_ok': '{name} mantiene la concentrazione ({total} contro CD {dc})',
        'log.conc_fail': '{name} perde la concentrazione ({total} contro CD {dc})', 'log.conc_end': '{name} non è più concentrato.',
        'log.recharge_ok': '{name}: {action} si ricarica ({roll})', 'log.recharge_no': '{name}: {action} non si ricarica ({roll})',
        'log.move': '{name} si muove di {d}', 'log.dash': '{name} usa Scatto.', 'log.roll': '{name} tira {expr}: {total}',
        'log.real': ' (dadi veri)', 'log.join': '{name} è al tavolo ({player}).', 'log.long_rest': 'Riposo lungo: PF e slot ripristinati.',
        'log.cancel': 'Azione annullata: {action}', 'log.leave': '{name} esce dal combattimento.',
        'log.manual': ' 🎲', 'log.secret': ' (segreto)',
    };

    const en = {
        'g.ab.str': 'Strength', 'g.ab.dex': 'Dexterity', 'g.ab.con': 'Constitution',
        'g.ab.int': 'Intelligence', 'g.ab.wis': 'Wisdom', 'g.ab.cha': 'Charisma',
        'g.abs.str': 'STR', 'g.abs.dex': 'DEX', 'g.abs.con': 'CON', 'g.abs.int': 'INT', 'g.abs.wis': 'WIS', 'g.abs.cha': 'CHA',
        'g.dmg.acid': 'acid', 'g.dmg.bludgeoning': 'bludgeoning', 'g.dmg.cold': 'cold', 'g.dmg.fire': 'fire', 'g.dmg.force': 'force',
        'g.dmg.lightning': 'lightning', 'g.dmg.necrotic': 'necrotic', 'g.dmg.piercing': 'piercing', 'g.dmg.poison': 'poison',
        'g.dmg.psychic': 'psychic', 'g.dmg.radiant': 'radiant', 'g.dmg.slashing': 'slashing', 'g.dmg.thunder': 'thunder',
        'g.shape.cone': 'cone', 'g.shape.sphere': 'sphere', 'g.shape.cylinder': 'cylinder', 'g.shape.cube': 'cube',
        'g.shape.line': 'line', 'g.shape.emanation': 'emanation',
        'g.damage': '{n} {type} damage', 'g.dmg_short': '{dice} {type}',
        'g.to_hit': '{b} to hit', 'g.save_dc': '{ab} save DC {dc}', 'g.reach': 'reach {d}', 'g.range': 'range {d}',
        'g.area': '{d} {shape}', 'g.auto_hit': 'always hits', 'g.heal': 'heals {dice}', 'g.half': 'half on a save',
        'g.cantrip': 'Cantrip', 'g.level_n': 'Level {n}', 'g.conc': 'concentration', 'g.ritual': 'ritual',
        'g.hp': 'HP', 'g.ac': 'AC', 'g.init': 'Initiative', 'g.speed': 'Speed', 'g.prof': 'Proficiency',
        'g.round': 'Round {n}', 'g.dm': 'DM',
        'g.hp.ok': 'healthy', 'g.hp.bloodied': 'bloodied', 'g.hp.down': 'down', 'g.hp.dead': 'dead',
        'cond.dead': 'Dead', 'cond.stable': 'Stable',

        'err.not_your_turn': 'It\'s not your turn.', 'err.too_far': 'Too far: you have {left} squares left.',
        'err.occupied': 'That square is taken by {by}.', 'err.out_of_range': 'Out of range.',
        'err.out_of_reach': '{target} is out of reach.', 'err.no_slot': 'No level {level} spell slot left.',
        'err.recharging': 'That ability hasn\'t recharged yet.', 'err.action_used': 'You already used your action.',
        'err.need_dice': 'Enter the dice result.', 'err.bad_die': 'That die value isn\'t possible.',
        'err.request_gone': 'That roll was already resolved.', 'err.not_your_request': 'That roll belongs to another player.',
        'err.not_in_combat': 'You\'re not in the fight.', 'err.combat_not_running': 'No fight is running.',
        'err.wait_for_initiative': 'Wait: initiative is being rolled.', 'err.unknown_creature': 'Unknown creature.',
        'err.unknown_option': 'That action isn\'t available.', 'err.resolution_gone': 'That action is already over.',
        'err.not_your_action': 'That isn\'t your action.', 'err.bad_path': 'Invalid path.',
        'err.bad_dice': 'Invalid dice expression.', 'err.is_dead': 'They\'re dead.',
        'err.no_combatants': 'No creatures on the table.', 'err.no_compendium': 'Compendium not found.',
        'err.not_found': 'Not found.', 'err.network': 'Lost the connection to the table.',

        'req.initiative': 'Roll initiative!', 'req.save': '{ab} saving throw',
        'req.death_save': 'Death saving throw', 'req.concentration': 'Keep your concentration',
        'req.check': '{ab} check', 'req.dc': 'DC {dc}', 'req.bonus': 'Bonus {b}', 'req.total': 'Total {n}',
        'req.adv': 'Advantage: roll 2d20 and enter the higher.', 'req.dis': 'Disadvantage: roll 2d20 and enter the lower.',
        'req.death_hint': '10 or more: success. 20: back up with 1 HP. 1: two failures.',
        'req.conc_hint': 'You took damage: if you fail, the spell ends.',
        'req.pick_die': 'Tap the number showing on your d20', 'req.digital': 'Roll for me', 'req.send': 'Send',
        'req.waiting': 'Waiting for players: {names}',

        'log.combat_start': '⚔ Combat starts: roll initiative!', 'log.combat_end': 'Combat over ({n} rounds).',
        'log.initiative': '{name}: initiative {total}', 'log.round': '— Round {n} —', 'log.turn': '▶ {name}\'s turn',
        'log.turn_end': '{name} ends the turn.', 'log.action': '{name} uses {action}', 'log.action_on': '{name} uses {action} on {targets}',
        'log.attack_hit': '{name} → {target}: {total} — hit!', 'log.attack_crit': '{name} → {target}: natural 20 — CRITICAL!',
        'log.attack_miss': '{name} → {target}: {total} — miss.', 'log.vs_ac': ' (AC {ac})',
        'log.damage': '{name} takes {n} damage → {hp} HP', 'log.damage_nohp': '{name} takes {n} damage',
        'log.heal_nohp': '{name} regains {n} HP', 'log.damage_zero': '{name} takes no damage',
        'log.half': ' (half)', 'log.immune': ' (immune)', 'log.resistant': ' (resistant)', 'log.vulnerable': ' (vulnerable)',
        'log.save_ok': '{name}: {ab} save {total} vs DC {dc} — success', 'log.save_fail': '{name}: {ab} save {total} vs DC {dc} — failed',
        'log.save_auto': '{name}: {ab} save fails automatically', 'log.save_nodc': '{name}: {ab} save {total}',
        'log.check': '{name}: {ab} check {total}', 'log.check_dc': '{name}: {ab} check {total} vs DC {dc} — {res}',
        'log.ok': 'success', 'log.fail': 'failure',
        'log.heal': '{name} regains {n} HP → {hp}', 'log.down': '{name} drops to 0 HP, unconscious!',
        'log.dead': '☠ {name} is dead.', 'log.death_fail': '{name} takes damage at 0 HP: {n} failures.',
        'log.ds.success': '{name}: death save {nat} — success', 'log.ds.failure': '{name}: death save {nat} — failure',
        'log.ds.stable': '{name} is stable.', 'log.ds.revive': '{name}: natural 20 — back up with 1 HP!',
        'log.ds.dead': '☠ {name} dies.',
        'log.conc_ok': '{name} keeps concentrating ({total} vs DC {dc})',
        'log.conc_fail': '{name} loses concentration ({total} vs DC {dc})', 'log.conc_end': '{name} is no longer concentrating.',
        'log.recharge_ok': '{name}: {action} recharges ({roll})', 'log.recharge_no': '{name}: {action} doesn\'t recharge ({roll})',
        'log.move': '{name} moves {d}', 'log.dash': '{name} takes the Dash action.', 'log.roll': '{name} rolls {expr}: {total}',
        'log.real': ' (real dice)', 'log.join': '{name} joined ({player}).', 'log.long_rest': 'Long rest: HP and slots restored.',
        'log.cancel': 'Action cancelled: {action}', 'log.leave': '{name} leaves the fight.',
        'log.manual': ' 🎲', 'log.secret': ' (secret)',
    };

    const ru = {
        'g.ab.str': 'Сила', 'g.ab.dex': 'Ловкость', 'g.ab.con': 'Телосложение',
        'g.ab.int': 'Интеллект', 'g.ab.wis': 'Мудрость', 'g.ab.cha': 'Харизма',
        'g.abs.str': 'СИЛ', 'g.abs.dex': 'ЛОВ', 'g.abs.con': 'ТЕЛ', 'g.abs.int': 'ИНТ', 'g.abs.wis': 'МДР', 'g.abs.cha': 'ХАР',
        'g.dmg.acid': 'кислотой', 'g.dmg.bludgeoning': 'дробящего', 'g.dmg.cold': 'холодом', 'g.dmg.fire': 'огнём',
        'g.dmg.force': 'силовым полем', 'g.dmg.lightning': 'молнией', 'g.dmg.necrotic': 'некротического',
        'g.dmg.piercing': 'колющего', 'g.dmg.poison': 'ядом', 'g.dmg.psychic': 'психического', 'g.dmg.radiant': 'излучением',
        'g.dmg.slashing': 'рубящего', 'g.dmg.thunder': 'звуком',
        'g.shape.cone': 'конус', 'g.shape.sphere': 'сфера', 'g.shape.cylinder': 'цилиндр', 'g.shape.cube': 'куб',
        'g.shape.line': 'линия', 'g.shape.emanation': 'эманация',
        'g.damage': '{n} урона ({type})', 'g.dmg_short': '{dice} ({type})',
        'g.to_hit': '{b} к попаданию', 'g.save_dc': 'спасбросок {ab} СЛ {dc}', 'g.reach': 'досягаемость {d}', 'g.range': 'дистанция {d}',
        'g.area': '{shape} {d}', 'g.auto_hit': 'всегда попадает', 'g.heal': 'лечит {dice}', 'g.half': 'половина при успехе',
        'g.cantrip': 'Заговор', 'g.level_n': '{n} уровень', 'g.conc': 'концентрация', 'g.ritual': 'ритуал',
        'g.hp': 'ХП', 'g.ac': 'КД', 'g.init': 'Инициатива', 'g.speed': 'Скорость', 'g.prof': 'Бонус мастерства',
        'g.round': 'Раунд {n}', 'g.dm': 'Мастер',
        'g.hp.ok': 'в порядке', 'g.hp.bloodied': 'ранен', 'g.hp.down': 'без сознания', 'g.hp.dead': 'мёртв',
        'cond.dead': 'Мёртв', 'cond.stable': 'Стабилен',

        'err.not_your_turn': 'Сейчас не ваш ход.', 'err.too_far': 'Слишком далеко: осталось {left} клеток.',
        'err.occupied': 'Клетку занимает {by}.', 'err.out_of_range': 'Вне дистанции.',
        'err.out_of_reach': '{target} вне досягаемости.', 'err.no_slot': 'Нет свободных ячеек {level} уровня.',
        'err.recharging': 'Способность ещё не перезарядилась.', 'err.action_used': 'Вы уже использовали действие.',
        'err.need_dice': 'Введите результат броска.', 'err.bad_die': 'Такого значения на кубике нет.',
        'err.request_gone': 'Этот бросок уже учтён.', 'err.not_your_request': 'Этот бросок делает другой игрок.',
        'err.not_in_combat': 'Вы не участвуете в бою.', 'err.combat_not_running': 'Бой не идёт.',
        'err.wait_for_initiative': 'Подождите: бросают инициативу.', 'err.unknown_creature': 'Неизвестное существо.',
        'err.unknown_option': 'Действие недоступно.', 'err.resolution_gone': 'Действие уже завершено.',
        'err.not_your_action': 'Это не ваше действие.', 'err.bad_path': 'Неверный путь.',
        'err.bad_dice': 'Неверная запись кубиков.', 'err.is_dead': 'Он мёртв.',
        'err.no_combatants': 'На столе нет существ.', 'err.no_compendium': 'Справочник не найден.',
        'err.not_found': 'Не найдено.', 'err.network': 'Связь со столом потеряна.',

        'req.initiative': 'Бросьте инициативу!', 'req.save': 'Спасбросок: {ab}',
        'req.death_save': 'Спасбросок от смерти', 'req.concentration': 'Удержите концентрацию',
        'req.check': 'Проверка: {ab}', 'req.dc': 'СЛ {dc}', 'req.bonus': 'Бонус {b}', 'req.total': 'Итого {n}',
        'req.adv': 'Преимущество: бросьте 2d20 и введите большее.', 'req.dis': 'Помеха: бросьте 2d20 и введите меньшее.',
        'req.death_hint': '10 и выше — успех. 20 — встаёте с 1 ХП. 1 — два провала.',
        'req.conc_hint': 'Вы получили урон: при провале заклинание закончится.',
        'req.pick_die': 'Нажмите число, выпавшее на d20', 'req.digital': 'Бросить за меня', 'req.send': 'Отправить',
        'req.waiting': 'Ждём игроков: {names}',

        'log.combat_start': '⚔ Бой начинается: бросайте инициативу!', 'log.combat_end': 'Бой окончен ({n} раундов).',
        'log.initiative': '{name}: инициатива {total}', 'log.round': '— Раунд {n} —', 'log.turn': '▶ Ход: {name}',
        'log.turn_end': '{name} заканчивает ход.', 'log.action': '{name}: {action}', 'log.action_on': '{name}: {action} → {targets}',
        'log.attack_hit': '{name} → {target}: {total} — попадание!', 'log.attack_crit': '{name} → {target}: натуральная 20 — КРИТ!',
        'log.attack_miss': '{name} → {target}: {total} — промах.', 'log.vs_ac': ' (КД {ac})',
        'log.damage': '{name} получает {n} урона → {hp} ХП', 'log.damage_nohp': '{name} получает {n} урона',
        'log.heal_nohp': '{name} восстанавливает {n} ХП', 'log.damage_zero': '{name} не получает урона',
        'log.half': ' (половина)', 'log.immune': ' (иммунитет)', 'log.resistant': ' (сопротивление)', 'log.vulnerable': ' (уязвимость)',
        'log.save_ok': '{name}: спасбросок {ab} {total} против СЛ {dc} — успех', 'log.save_fail': '{name}: спасбросок {ab} {total} против СЛ {dc} — провал',
        'log.save_auto': '{name}: спасбросок {ab} автоматически провален', 'log.save_nodc': '{name}: спасбросок {ab} {total}',
        'log.check': '{name}: проверка {ab} {total}', 'log.check_dc': '{name}: проверка {ab} {total} против СЛ {dc} — {res}',
        'log.ok': 'успех', 'log.fail': 'провал',
        'log.heal': '{name} восстанавливает {n} ХП → {hp}', 'log.down': '{name} падает без сознания (0 ХП)!',
        'log.dead': '☠ {name} мёртв.', 'log.death_fail': '{name} получает урон при 0 ХП: {n} провала.',
        'log.ds.success': '{name}: спасбросок от смерти {nat} — успех', 'log.ds.failure': '{name}: спасбросок от смерти {nat} — провал',
        'log.ds.stable': '{name} стабилизирован.', 'log.ds.revive': '{name}: натуральная 20 — встаёт с 1 ХП!',
        'log.ds.dead': '☠ {name} умирает.',
        'log.conc_ok': '{name} сохраняет концентрацию ({total} против СЛ {dc})',
        'log.conc_fail': '{name} теряет концентрацию ({total} против СЛ {dc})', 'log.conc_end': '{name} больше не концентрируется.',
        'log.recharge_ok': '{name}: {action} перезарядилось ({roll})', 'log.recharge_no': '{name}: {action} не перезарядилось ({roll})',
        'log.move': '{name} перемещается на {d}', 'log.dash': '{name} совершает рывок.', 'log.roll': '{name} бросает {expr}: {total}',
        'log.real': ' (настоящие кубики)', 'log.join': '{name} за столом ({player}).', 'log.long_rest': 'Долгий отдых: ХП и ячейки восстановлены.',
        'log.cancel': 'Действие отменено: {action}', 'log.leave': '{name} выходит из боя.',
        'log.manual': ' 🎲', 'log.secret': ' (тайно)',
    };

    Object.assign(I18N.it, it);
    Object.assign(I18N.en, en);
    Object.assign(I18N.ru, ru);
})();

// Name objects from the compendium are {it, en}; Russian falls back to English, then Italian.
function nm(o) {
    if (!o) return '';
    if (typeof o === 'string') return o;
    return o[LANG] || (LANG === 'ru' ? o.en : '') || o.it || o.en || '';
}
function abName(ab) { return t('g.ab.' + ab); }
function dmgType(type) { return type ? t('g.dmg.' + type) : ''; }
function signed(n) { return (n >= 0 ? '+' : '') + n; }

function errMessage(j) {
    if (!j) return t('err.network');
    const key = 'err.' + (j.code || j.error);
    const s = t(key, j);
    return s === key ? (j.error || t('err.network')) : s;
}

// One combat-log entry in the current language. forDm adds the AC comparison.
function fmtLog(e, forDm, fmtDist) {
    const name = e.name || '';
    const act = nm(e.action);
    const ab = e.ability ? abName(e.ability) : '';
    const manual = e.manual ? t('log.manual') : '';
    switch (e.type) {
        case 'combat_start': return t('log.combat_start');
        case 'combat_end': return t('log.combat_end', { n: e.rounds });
        case 'initiative': return t('log.initiative', { name, total: e.total }) + manual;
        case 'round': return t('log.round', { n: e.round });
        case 'turn': return t('log.turn', { name });
        case 'turn_end': return t('log.turn_end', { name });
        case 'action': return e.targets?.length ? t('log.action_on', { name, action: act, targets: e.targets.join(', ') })
            : t('log.action', { name, action: act });
        case 'attack': {
            const key = e.crit ? 'log.attack_crit' : (e.hit ? 'log.attack_hit' : 'log.attack_miss');
            return t(key, { name, target: e.target_name, total: e.total }) + (forDm && e.ac != null ? t('log.vs_ac', { ac: e.ac }) : '') + manual;
        }
        case 'damage': {
            if (!e.amount) return t('log.damage_zero', { name });
            let s = t(e.hp == null ? 'log.damage_nohp' : 'log.damage', { name, n: e.amount, hp: e.hp });
            if (e.outcome === 'half') s += t('log.half');
            for (const note of (e.notes || [])) {
                const kind = note.split(':').pop();
                if (kind.includes('immune')) s += t('log.immune');
                else if (kind.includes('resistant')) s += t('log.resistant');
                if (kind.includes('vulnerable')) s += t('log.vulnerable');
            }
            return s;
        }
        case 'save':
            if (e.auto_fail) return t('log.save_auto', { name, ab });
            if (e.dc == null) return t('log.save_nodc', { name, ab, total: e.total }) + manual;
            return t(e.success ? 'log.save_ok' : 'log.save_fail', { name, ab, total: e.total, dc: e.dc }) + manual;
        case 'check':
            return (e.dc == null ? t('log.check', { name, ab, total: e.total })
                : t('log.check_dc', { name, ab, total: e.total, dc: e.dc, res: t(e.success ? 'log.ok' : 'log.fail') })) + manual;
        case 'heal': return t(e.hp == null ? 'log.heal_nohp' : 'log.heal', { name, n: e.amount, hp: e.hp });
        case 'down': return t('log.down', { name });
        case 'dead': return t('log.dead', { name });
        case 'death_fail': return t('log.death_fail', { name, n: e.failures });
        case 'death_save': return t('log.ds.' + e.outcome, { name, nat: e.nat }) + manual;
        case 'concentration': return t(e.success ? 'log.conc_ok' : 'log.conc_fail', { name, total: e.total, dc: e.dc }) + manual;
        case 'concentration_end': return t('log.conc_end', { name });
        case 'recharge': return t(e.success ? 'log.recharge_ok' : 'log.recharge_no', { name, action: act, roll: e.roll });
        case 'move': return t('log.move', { name, d: fmtDist ? fmtDist(e.squares) : e.squares });
        case 'dash': return t('log.dash', { name });
        case 'roll': return t('log.roll', { name: name || t('g.dm'), expr: e.expr, total: e.total })
            + (e.manual ? t('log.real') : '') + (e.secret ? t('log.secret') : '');
        case 'join': return t('log.join', { name, player: e.player || '?' });
        case 'long_rest': return t('log.long_rest');
        case 'cancel': return t('log.cancel', { action: act });
        case 'combat_leave': return t('log.leave', { name });
        default: return '';
    }
}

// Short rules summary of an action/spell option for cards and buttons.
// ctx: the caster's {spell_dc, spell_attack, level} so spells show real numbers.
function spellRangeSquares(o) {
    const r = (o.range && (o.range.en || '')) || '';
    let m = r.match(/(\d+) feet/); if (m) return Math.floor(+m[1] / 5);
    if (/^Touch/.test(r)) return 1;
    if (/^Self/.test(r)) return 0;
    m = r.match(/(\d+) miles?/); if (m) return +m[1] * 1056;
    return null;
}
function pickScaled(table, level) {
    const keys = Object.keys(table).map(Number).sort((x, y) => x - y);
    let best = keys[0];
    for (const k of keys) if (k <= level) best = k;
    return table[String(best)];
}
function optionSummary(o, fmtDist, ctx = {}) {
    const a = o.auto || {};
    const bits = [];
    const isSpell = o.kind === 'spell';
    if (a.attack && !a.auto_hit) {
        const bonus = isSpell ? ctx.spell_attack : a.attack.bonus;
        if (bonus != null) bits.push(t('g.to_hit', { b: signed(bonus) }));
        if (!isSpell) {
            if (a.attack.kind !== 'ranged' && a.attack.reach_sq) bits.push(t('g.reach', { d: fmtDist(a.attack.reach_sq) }));
            if (a.attack.range_sq) bits.push(t('g.range', { d: `${fmtDist(a.attack.range_sq[0])}/${fmtDist(a.attack.range_sq[1])}` }));
        }
    }
    if (isSpell) {
        const r = spellRangeSquares(o);
        if (r) bits.push(t(r === 1 ? 'g.reach' : 'g.range', { d: fmtDist(r) }));
    }
    if (a.auto_hit) bits.push(t('g.auto_hit'));
    if (a.save) bits.push(t('g.save_dc', { ab: t('g.abs.' + a.save.ability), dc: a.save.dc ?? (isSpell ? ctx.spell_dc : null) ?? '—' })
        + (a.save.on_success === 'half' ? ` (${t('g.half')})` : ''));
    if (a.area) bits.push(t('g.area', { shape: t('g.shape.' + a.area.shape), d: fmtDist(a.area.size_sq) }));
    for (const d of (a.damage || [])) if (!d.conditional) bits.push(t('g.dmg_short', { dice: d.dice, type: dmgType(d.type) }));
    if (a.damage_by_slot) bits.push(t('g.dmg_short', { dice: pickScaled(a.damage_by_slot, o.level || 1), type: dmgType(a.damage_type) }));
    else if (a.damage_by_char_level) bits.push(t('g.dmg_short', { dice: pickScaled(a.damage_by_char_level, ctx.level || 1), type: dmgType(a.damage_type) }));
    if (a.darts) bits.push(`${a.darts}× ${a.dart_dice} ${dmgType(a.damage_type)}`);
    if (a.heal) bits.push(t('g.heal', { dice: a.heal }));
    return bits.join(' · ');
}
