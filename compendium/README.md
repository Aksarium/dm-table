# Compendium: the rules in Italian

`data/compendium.json` is the rulebook the app uses: monsters, spells, magic items, weapons, armor, classes, species, backgrounds, feats, the glossary and the rules chapters. The text is in **Italian**, with English names alongside so you can look things up in either language.

## Where it comes from (legal sources only)

| Source | What it gives | License |
|---|---|---|
| `sources/IT_SRD_CC_v5.2.1.pdf`, the official Italian *System Reference Document 5.2.1* published by Wizards of the Coast ([D&D Beyond SRD page](https://www.dndbeyond.com/srd)) | All the Italian text | CC-BY-4.0 |
| `sources/en/*.json`, the 2024 English data of [5e-bits/5e-database](https://github.com/5e-bits/5e-database) | Machine-readable rules: attack bonuses, save DCs, areas, damage types, slots | MIT (code); the SRD content itself is CC-BY-4.0 |

The SRD is the free core of the 2024 rules. It is not the full *Player's Handbook*, *Monster Manual* or *Dungeon Master's Guide*, so some monsters, subclasses and items from those books are missing. Using the SRD requires the credit line below, which the app shows in the *Manuale* tab and on the players' sheet:

> Quest'opera include materiale tratto dal System Reference Document 5.2.1 ("SRD 5.2.1") di Wizards of the Coast LLC, disponibile all'indirizzo https://www.dndbeyond.com/srd. Il SRD 5.2.1 è concesso in licenza ai sensi della licenza di attribuzione 4.0 Internazionale di Creative Commons, disponibile all'indirizzo https://creativecommons.org/licenses/by/4.0/legalcode.

## How it is built

```bash
python compendium/build_compendium.py
```

The PDF and the English JSON files aren't in this repository, because the app only needs `data/compendium.json`. To rebuild the data, download the PDF into `sources/` and the JSON files into `sources/en/` from the links above.

Rebuilding takes about a minute and prints a report: counts, and which Italian entries found no English twin.

1. `pdf_reader.py` reads the PDF by layout: two columns, full-width tables, table cells that wrap onto two lines, run-in bold labels, and words hyphenated across lines.
2. `build_compendium.py` parses each section (stat blocks, spells, items, weapon and armor tables, classes, glossary, chapters). It then pairs every Italian entry with its English twin by **content**: numbers, dice, DCs, ranges, rarity, and a small Italian-to-English word list for item names. The two books sort alphabetically in different languages, so matching by position or by name would fail.
3. The English entry supplies the automation (`auto`): attack bonus and reach, save ability + DC + half/none, area shape and size in squares (1 square = 5 ft = 1.5 m), damage dice and types, recharge, and cantrip and upcast scaling (read from the rules text, because the dataset only stores the base dice).

## Known gaps

- 16 magic items (for example *Pozione di longevità* and *Scudo sentinella*) and the Octopus have no English twin in the dataset. Their Italian text is complete; only the automation is missing.
- Class progression tables have two-line column titles in the PDF; the app shows them as a caption above the table.
- Loot (`game/loot.py`) is a **house rule**, not an SRD table: coins by Challenge Rating, the monster's own gear, and a chance of a magic item whose rarity fits the CR.
