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
2. **Type** (done 2 December). Rajdhani for headings, names and big figures; Share Tech Mono for
   everything else, small uppercase labels included; Chakra Petch and Barlow gone. The canvas reads
   the same tokens (`symbols.js` `font`). Rajdhani's capitals are 0.65 of its size against the
   others' 0.70, so the body sets `font-size-adjust: cap-height 0.7`; figures are `tabular-nums`.
3. **A panel** (done 2 December). Classes in `app.css`, not a component, so no markup moved:
   `.glass` (over the map, `.glass.strong`), `--accent` its left edge, `.framed` corner brackets,
   `.strip` a header with its code. The twelve copies of the old panel are gone. Brackets only on
   panels that do not scroll (the menu, sign-in): a scrolling panel clips them, and gets them in
   stage 4. The aurora (`lib/Backdrop.svelte`, at 0.16) behind every screen but the map and the
   workshop. Frame time on the map, info panel open, in the container (software WebGL), 10 s each:
   224–227 frames before, 209–216 after, the 95th percentile 50 to 67 ms; a 6 px blur in place of
   18 px changed nothing (201–211). To judge on the owner's machine.
4. **Screen by screen, compacted** (done 2 December). Each screen framed in the panel and cut to say each thing once
   (the audit below), in this order: menu and sign-in; lobby and levels; the map's bar, rail and
   info panel; ship registry; combat profiles; fleets; workshop; settings.
   - *Menu and sign-in* (done): the sign-in's title and the admin note gone (the note is the
     form's tooltip), name and password on two rows, the guest one line naming the preview level
     with its notes as the tooltip; the menu's lines cut to one each, Fleet command's line its
     items' names, the keys as keycaps, the foot gone (the strip has the counts).
   - *Lobby and levels* (done): each list a framed `.menu-rail` that scrolls inside; the strip is the
     way back, the screen's name and who is signed in; a level is one line (its name, then its
     system, the scenario only where its name differs); the host's level choice is the title
     itself. The rules and switches are `.toggle`s with short names, the sentence each one's
     title, both from the server (`astrum/lobby.py` RULES, `astrum/switches.py`: `short`); the
     clock's controls on a row of their own, the warp in one place. The key hints cut to the keys.
   - *The map's bar and rail* (done): the bar is the way out, the level and system once, and the
     findings as a count that opens their list; the clock shows the moment, pause and warp, its
     tick and restart on a row that drops on hover. The left column is one rail with three tabs at
     its foot (they stay put as it grows): her name (the adjutant's calls), the active bullseye
     (the list, and a new one at what is selected), the side played (its choice only where it may
     change, the scenario's switch, the frame). Clicking the open tab folds the rail to its tabs;
     the tab and the fold are kept in the browser.
   - *The info panel* (done): a point's region and dominant body once (under its name), its
     distance and altitude one row (the altitude only where it differs by more than 0.5%); her
     own ship's state once (the line under the bearing: "Stationed", "Flying"), not again as a
     heading; the headings the small label of the rest; the folds as they were, each with its
     summary when shut.
   - *Ship registry* (done; Tactical Glass overhaul 30 December): floating `.glass.framed` roster
     and dossier over the `<Backdrop />` aurora (replacing the opaque sheet, fake barcode,
     chamfered polygons, and vertical icon rail); live roster search (`/`) and lineage filter
     pills; pinned class header with horizontal numbered tabs (`01 Overview` .. `07 Open`);
     single-row 7-KPI overview strip (every headline figure once); Drive's engineering stats split
     into four categorized panels (*Tankage & Stores*, *Burn & Energetics*, *Pulse & Engine Block*,
     *Thermal Balance*); cyan-accented Gunnery Simulator with color-coded system-damage pills.
   - *Combat profiles* (done): the crumb only names the screen; the stance once (its tab: the
     diagram's first box drops the name); the MINERVA note, the profile note and the glossary of
     conditions and actions in one fold, "How to read it", shut.
   - *Fleets* (done): the subtitle is formations and scenarios (the faction and the ship count are
     the tiles'); the symbol hint gone (the symbol has it as a tooltip); the tiles on one row.
   - *Settings* (done): the strip in place of the title; section heads as small mono labels;
     game toggles by their short label, the sentence as a tooltip; the long hints cut to what the
     panel cannot show (the rest as tooltips).
   - *Workshop* (done): the strip in place of the title; section heads as small labels; "Id" with
     the file as its tooltip (the save button names the file); the add hint as the picker's tooltip; the save button and the build check pinned at the foot (the
     bodies scroll), one line a finding's message with its bodies listed.
   - *Warnings* (2 December): pink, the palette's `pink` (`--warn` in `app.css`), not amber.
5. **Motion** (done 2 December). A panel eases up into place as it opens (`.rise` in `app.css`:
   opacity and a 12 px rise on the `translate` property, so a panel's own `transform` stays;
   0.7 s on `--ease`): the menu, sign-in, the lobby and level lists, the registry's, fleets' and
   profiles' panes, settings; the info panel only fades. The menu's items follow each other 60 ms
   apart; its title decrypts once (`lib/scramble.js`, the portfolio's). The tank bars and the
   telegraph's fill settle in 0.5–0.6 s as `transform: scale`, never a width; the fill does not
   ease while it is dragged. On the map nothing moves on its own. Reduced motion: every animation
   and transition is cut to nothing (`app.css`), and the decrypt does not run. Frame time on the
   map, info panel open, 10 s: 200 and 208 frames before, 189 to 220 after (four runs), the
   median 50 ms both: noise.

## Clutter: what is said twice, and what folds

Counted 2 December. 29 dropdowns (`<select>`) across 13 components; the info panel alone has 8
folding sections.

| Screen | Said twice, or more than it needs | To try |
|---|---|---|
| The map's bar (done) | The level's name; Menu, Levels and Settings side by side; tick and restart always shown | The level once, in the bar; the clock's controls on hover |
| The map's left column (done) | The scenario's name again (the box at the bottom), the frame's note in full, the Player choice when the lobby fixed the side; the findings banner always open; the adjutant's log at full height | One rail with three tabs (adjutant, bullseyes, scenario); the Player choice only for MASTER; the frame note as the bullseye's tooltip; findings as a count in the bar |
| The info panel (done) | A point's distance three times (the bullseye line, Distance, Altitude); a ship's "Ship" header twice (seen, and her own); 8 folds, each with a summary when shut | Each figure once; a fixed order of sections, each one line shut, its rows open; the folds remembered as now |
| The lobby (done) | Rules and picture as eight long checkbox sentences; the level's name, system and scenario on three lines | Toggles with short labels, the sentence as a tooltip; one line for the level |
| Ship registry (done) | Thrust, Δv and acceleration in the Simulation cards and again under Movement; the class's line, rate and role in the header, the tags and the list | The cards are the summary, Movement the rest without them; the tags once |
| Combat profiles (done) | The ReadyStance as tabs and again in the diagram's first box; conditions and actions explained under every profile | The stance once (the diagram); the glossary as a fold of its own, shut |
| Fleets (done) | Counts by class in the tiles and again in the order of battle | The tiles are the counts; the tree shows names |

## The portfolio's pieces

| Theirs (`portfolio/src`) | Here |
|---|---|
| `app.css` tokens, `.glass` | `web/src/app.css` (stage 1, 3) |
| `lib/Backdrop.svelte` | behind the menus (stage 3) |
| `lib/NatoSymbol.svelte` | the map's own `lib/symbols.js` stays: it draws from the scenario's data |
| `lib/HudCursor.svelte` | the map's own `lib/HudCursor.svelte` stays: it reads range and bearing |
| `lib/motion.js` `reveal`, `scramble` | `scramble` as `lib/scramble.js` (the menu title); `reveal` as `.rise` in `app.css`, CSS only (a panel opens, it does not scroll in) |
| Codes (`OP-03`, `GRID ...`) | real ones only: a level's id, a hull code, a DTG from the game clock |
