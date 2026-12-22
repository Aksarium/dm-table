// Checks that every translation key used by the player app and the game texts exists in it/en/ru.
// Run from the project folder:  node tests/check_i18n.js
const fs = require('fs');
global.localStorage = { getItem: () => null, setItem() {} };
global.navigator = { language: 'it' };
global.document = { documentElement: {}, querySelectorAll: () => [] };
global.window = {};
const src = ['dashboard/static/i18n.js', 'dashboard/static/i18n_game.js', 'dashboard/static/i18n_player.js',
    'dashboard/static/i18n_dm.js']
    .map(f => fs.readFileSync(f, 'utf8')).join(';\n');
const I18N = new Function(src + ';\nreturn I18N;')();

const used = new Set();
const files = ['dashboard/static/player.js', 'dashboard/templates/player.html', 'dashboard/static/i18n_game.js',
    'dashboard/static/dm_game.js', 'dashboard/templates/dashboard.html',
    ...process.argv.slice(2)];
for (const f of files) {
    const s = fs.readFileSync(f, 'utf8');
    for (const m of s.matchAll(/['"]((?:pl|err|req|log|g|cmb|bk)\.[a-z0-9_.]+)['"]/g)) if (!m[1].endsWith('.')) used.add(m[1]);
}
let missing = 0;
for (const l of ['it', 'en', 'ru']) {
    const miss = [...used].filter(k => !(k in I18N[l]));
    missing += miss.length;
    console.log(`${l}: ${miss.length ? 'MISSING ' + miss.join(' ') : 'all ' + used.size + ' keys present'}`);
}
process.exit(missing ? 1 : 0);
