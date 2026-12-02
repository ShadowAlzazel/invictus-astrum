# The UI: Tactical Glass

The browser's panels, menus and screens, redone in the owner's portfolio look ("Tactical Glass",
`AESTHETIC.md` in the `portfolio` repository): NATO symbols, codes and frames on frosted glass,
calm and easy to read. The map's render (the system, the marks, the paths) is its own plan; here
it changes only where a UI element sits on it.

## Decided (2 December)

- **Dark only.** No light theme.
- **The affiliation colours stay** (friend, hostile, unknown, civil: `style.toml`). They carry
  meaning on the map, as the portfolio's instrument cyan does on its screens.
- **The aurora** goes behind the menus and the non-map screens, very faint. Over the map, the map is
  what the glass blurs.
- **One source of colour:** `style.toml [palette]`. The map's canvas reads it, and the app writes
  each key as a CSS variable (`--violet`, `--ink`, ...); `web/src/app.css` derives the rest
  (lines, panels, tints) from those with `color-mix`. No colour is written anywhere else.
- **Say it once.** A figure, a name or a choice appears in one place on a screen. Fewer folds and
  dropdowns: what is short to choose is buttons; what is long to read is a line that opens.

## Stages

Each stage builds, keeps the node tests green, is screenshotted on every screen before and after,
and is committed on its own.

1. **Tokens** (done 2 December). The portfolio's dark hues in `style.toml`, the derived tokens in `app.css`, every
   hard-coded colour in the components (about 195) on a token. The layout unchanged; the hues
   shift.
2. **Type.** Rajdhani for headings and titles, Share Tech Mono for everything else; Chakra Petch,
   Barlow and Barlow Condensed go. Figures that change use `tabular-nums`.
3. **A panel.** One component: glass, a header strip with its code label, corner brackets. The
   aurora backdrop behind the non-map screens. Frame time on the map measured before and after (the
   blur is over a canvas drawn every frame).
4. **Screen by screen, compacted.** Each screen framed in the panel and cut to say each thing once
   (the audit below), in this order: menu and sign-in; lobby and levels; the map's bar, rail and
   info panel; ship registry; combat profiles; fleets; workshop; settings.
5. **Motion.** Reveals on the menus, needles that settle, nothing that moves for its own sake on
   the map; `prefers-reduced-motion` honoured everywhere.

## Clutter: what is said twice, and what folds

Counted 2 December. 29 dropdowns (`<select>`) across 13 components; the info panel alone has 8
folding sections.

| Screen | Said twice, or more than it needs | To try |
|---|---|---|
| The map's bar | The level's name; Menu, Levels and Settings side by side; tick and restart always shown | The level once, in the bar; the clock's controls on hover |
| The map's left column | The scenario's name again (the box at the bottom), the frame's note in full, the Player choice when the lobby fixed the side; the findings banner always open; the adjutant's log at full height | One rail with three tabs (adjutant, bullseyes, scenario); the Player choice only for MASTER; the frame note as the bullseye's tooltip; findings as a count in the bar |
| The info panel | A point's distance three times (the bullseye line, Distance, Altitude); a ship's "Ship" header twice (seen, and her own); 8 folds, each with a summary when shut | Each figure once; a fixed order of sections, each one line shut, its rows open; the folds remembered as now |
| The lobby | Rules and picture as eight long checkbox sentences; the level's name, system and scenario on three lines | Toggles with short labels, the sentence as a tooltip; one line for the level |
| Ship registry | Thrust, Δv and acceleration in the Simulation cards and again under Movement; the class's line, rate and role in the header, the tags and the list | The cards are the summary, Movement the rest without them; the tags once |
| Combat profiles | The ReadyStance as tabs and again in the diagram's first box; conditions and actions explained under every profile | The stance once (the diagram); the glossary as a fold of its own, shut |
| Fleets | Counts by class in the tiles and again in the order of battle | The tiles are the counts; the tree shows names |

## The portfolio's pieces

| Theirs (`portfolio/src`) | Here |
|---|---|
| `app.css` tokens, `.glass` | `web/src/app.css` (stage 1, 3) |
| `lib/Backdrop.svelte` | behind the menus (stage 3) |
| `lib/NatoSymbol.svelte` | the map's own `lib/symbols.js` stays: it draws from the scenario's data |
| `lib/HudCursor.svelte` | the map's own `lib/HudCursor.svelte` stays: it reads range and bearing |
| `lib/motion.js` `reveal`, `scramble` | menus only (stage 5) |
| Codes (`OP-03`, `GRID ...`) | real ones only: a level's id, a hull code, a DTG from the game clock |
