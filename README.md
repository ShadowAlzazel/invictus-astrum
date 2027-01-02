# Invictus: Astrum

**Live: [invictus-astrum.online](https://invictus-astrum.online)**: look around as a guest, no account needed.

**Also: [arcvs-galmap.online](https://arcvs-galmap.online)**: a HYG Gaia model of the neighborhood around the solar system.

A true-scale simulation of a star system, read through a tactical map.

Every distance is real: planets, moons and stars sit where their orbits put them, in kilometres,
from the Sun out to Proxima Centauri 13,000 AU away. Only the marks are sized for legibility, the
way a military map draws a division as a symbol rather than as ten thousand dots. Zoom in and
folded symbols resolve into their parts: a moon out of its planet, a flight out of its task force.

## Running it

```
pip install -r requirements.txt
cd web && npm install && npm run build && cd ..
python serve.py                       # http://127.0.0.1:8010 (the simulation runs in a second process)
python serve.py --dev                 # the same, no sign-in: straight onto config.toml [dev] level as its side
python serve.py --dev cislunar --side jadf   # (a level's id, a scenario's or a system's; any side of it)
python tools/check.py                 # the data loads, sol-demo builds and flies a day: ~5 s, no server
python -m pytest -q tests             # 243 tests (the map's math too, in node)
```

Working on it: `docs/DEVOPS.md` (what to run after which change, the tools, the tests);
`CLAUDE.md` (the project's goals and how we work on it).

The map asks you to **sign in**: the users are `data/users.toml` (Halsey, Nimitz, Fabian and
Scipio, every password `1234`: test accounts for a local network; add one with
`python -m astrum.accounts NAME PASSWORD`). To play from other machines on the network, set
`host = "0.0.0.0"` under `[server]` in `config.toml`, let port 8010 through the firewall, and open
`http://<this machine>:8010` there: each machine renders the map itself, and only pictures and
orders cross the network. `auth = false` under `[server]` turns signing in off (one host, as
before: Play lists the levels and starts them).

Anyone may also **look around as a guest**, without an account: the server starts the `preview`
level as it starts (a few ships of Luna Classis I on orbits about Earth and the Moon, combat off),
and a guest watches it as ARCVS sees it, with the menus, the registry and the fleets to look
through. A guest gives nothing: orders, the clock, lobbies and edits are refused on the server.
`config.toml [preview]` sets the level, the side, where the map opens, and how long it runs before
it starts again; `on = false` turns it off.

`serve.py` says at start whether the simulation's hot loops are compiled (`kernels compiled
(Numba …)`). If not, it says why: Numba could not be imported for this Python (often a Python too
new for the Numba release), and the flight runs as plain Python, some 100× slower; the map's clock
reads "flight not compiled". `python -m pip install numba` for the Python that runs the server.

The clock is a level's, and it runs on the server: started from Play, a level ticks there whoever
watches, until it is stopped, and the map is told its moment with every picture. The simulation
keeps every running level's fleets flown a little ahead of its clock in a worker thread;
`run_ahead = false` under `[sim]` in `config.toml` turns it off (each picture then flies the fleet
there itself; everything else works the same). What a player is shown is made from the
simulation's truth by functions, each a switch under `[picture]` (in a lobby, its host's to set,
on the Lobby screen or in Settings, Game, and every member is shown by them; signing in off, each
map's own):
other factions' ships shown only once the side's sensors see them, as their light left them
(`detection`, else `light_delay`), and once the report has come up to its fleet flagship
(`relay`), and what only they know kept back (`hide_private`); all off shows everything. The map's
Player picks the side: one of the scenario's factions (ARCVS, JADF, Bandits, GHOST), or MASTER
(everything, every order). The browser is sent that side's table and nothing more: its own units,
and the others' ships it has seen as tracks, by ids that say nothing of who they are, bogeys until
known.

Frontend work: `python serve.py` in one terminal, `cd web && npm run dev` in another (live
reload on :5173, proxied to the server).

## The main menu

The map opens on the main menu, over a system standing still:

1. **Simulation**: choose a level and start it.
2. **System workshop**: build a system, or copy one and change it.
3. **Fleet command**, a menu of its own (Esc back):
   1. **Fleets**: every fleet (`data/fleets`), its ships by class and its order of battle, as a
      chart in the NATO manner (the map's own symbols, each unit under the one above it, a
      formation's symbol making it the chart's top; ships shown or tallied by class) or as a
      table. An admin (`role = "admin"` in `data/users.toml`: Fabian, and the `--dev` user)
      renames its units, changes a ship's hull number or class, any unit's veterancy (else
      handed down from above), and the ship that leads a formation (the top formation's leader
      is the fleet flagship; each ship says whom she leads); the edit is written into the
      fleet's file. A level plays a copy of its scenarios and fleets as they stood when it
      started: an edit is played from the next start (or a restart), never in a game already
      running.
   2. **Ship registry**: the classes of the fleet.
   3. **Combat profiles**: each profile drawn as the MINERVA it makes (each ship's AI, one
      automaton): her **ReadyStance** (picked above the map: her readiness, what takes her into
      combat; `data/minerva.toml`), the profile's engagement in the middle (its nodes and the
      conditions between them; `data/profiles.toml`), and what she does after, back to her
      ReadyStance. The stance is where she stands out of combat, ordered on the map; the profile
      is what she does in it. Commanders' own profiles are made in Settings, Combat.
   4. **Ship builder**: next.
4. **Settings** (also `,` anywhere), kept in this browser: Display (text and icon sizes, folding,
   what a selection shows), Hotkeys (every key below, rebound by clicking it and pressing another),
   Game (the picture's switches: in a lobby, its host's), Combat (your combat profiles, kept on the server).

## Levels and the workshop

**Simulation**, signed in, opens the **lobbies**. A lobby is made for a level by its **host**;
others join it, and each member chooses the side they play (any of the level's factions, or
MASTER). The host starts, restarts and stops the level, chooses another while it does not run,
and sets the lobby's **rules**: whether anyone may pause it and set its warp (else the host
alone: a member's clock bar is locked), whether anyone may switch sides while it runs, whether
a side may be played by several (else one member each: a side taken shows whose it is), and
**combat**: off, no ship enters an engagement (one in it leaves), the rest flies as ever, to work
on the flight with combat set apart; on again, they engage from there. Once it
runs, everyone in it takes the map, and the server sends each map 20 pictures a second unasked
(`[server] picture_hz`); `pictures = "ask"` has each map ask for its next as each lands instead, up
to 60 a second (smoothest on one machine or a LAN, with less delay: the map does not draw a tenth
of a second behind). On the server,
every picture and order of a member is made as the lobby grants: its level, their side and that
side's player, whatever the map asked; a GHOST member cannot order an ARCVS ship, nor see one GHOST
has not seen. The host leaving, the next member is host; the last one leaving closes the lobby
and stops its level. One user, one lobby; one level, one lobby. Every order goes with an id of
its own: the server gives it once (a retry, or the same order again straight after, is answered
as the first) and refuses more than `orders_limit` from one user in `orders_span_s` (100 in 10 s).
`/api/health` says whether the server and its simulation answer, who is on, the levels running
and the pictures and orders sent; the web process logs who connects, signs in, acts in a lobby and
gives an order (refused or not) to the console and `logs/web.log`. With signing in off:

**Simulation** opens the **level selector**. A **level** is a game (`data/levels/*.toml`): its
clock, and the systems it is played in, each with the scenario loaded into it (each system its own
bullseyes, fleet and order book, all on the level's one clock; a level of several systems has a
system picker in the top bar). Every system in `data/systems/` is also listed alone, with no
scenario. Choose one to preview its first system behind the list, standing still (nothing ticks,
nothing is flown); **Start** (Enter, or double-click) starts its clock on the server at the level's
start and takes the map; L brings you back, and the level runs on: the list shows it running, at
what warp and moment, with **Resume**, **Restart** (its clock back to its start, its fleets as their
scenarios have them) and **Stop** (no clock, no fleets; each asked twice).

The **workshop** builds systems. From the menu's System workshop, start from "+ New system", or
copy any level into it. Add bodies
from presets (`data/presets.toml`: star classes, planets, moons), set masses, radii and orbits in
whatever units you like, and the map shows the system as you edit it: every change is built and
checked by the server, with errors and warnings listed under the form. Save writes
`data/systems/<id>.toml`, and it is a level at once. Hand-written files are never overwritten from
the map; copies are saved under a new id.

## The ship registry

Every class in `data/ships/classes/`: the Garden's fleet and auxiliaries, its shore-war classes,
and the Old Forest. Each shows what she is called (her rate and her terms, in one line), who builds
her, rate and command,
particulars, batteries, point defence and endurance, and reach by crew tier: pick green, rated,
experienced, veteran or exceptional and the table shows how far each effect reaches and whether the beam or
the aim sets it (DE COLLINEATIONE). Its Armament tab sets her stack against a hull, by range:
pick the target class, broadside or bow on, and her hit points (her rate's by default), and the
server fires the simulation's own salvos for each range: a channel's fluence, the share of a hull
opened it counts, what a salvo takes off her, how many salvos and how long to her hit points, and
what one channel still takes out. Its Sensors tab shows the suite as the simulation fits it
(each sensor part, what it is mounted as, its cones and sweep, how far it sees a cold, warm and
burning ship; an active scan's reach and what each ping gives off), what she gives off herself,
and the rules a track is made out by. Figures the canon has not stated yet are listed as *left for
the author*. The format is in `data/ships/README.md`.

## Using the map

| Input | Does |
|---|---|
| Middle-drag / right-drag / wheel | pan / rotate / zoom (in toward the cursor; out about the centre; never inside a body) |
| Left-drag | a selection box: our units inside it (a formation's mark as the formation) become the selection, several as a group; Shift-drag adds them to it. Settings, Mouse, Left drag: "pan" puts the pan back on the left button and the box on Shift-drag |
| Right click | a move of the selection to the point (as M, then a click), ending ballistic; Settings, Mouse, Right click: ending on station, free, or off |
| Click | select a body or unit; on empty space, probe the point (zone, gravity, field) |
| Click a formation | the units that answer to it are drawn over the folds, highlighted and joined to it; the formation it answers to is marked; the rest dims. The folds stay where they were |
| A ship's marks | her crew's stars above her frame (one silver rated, two experienced, three veteran, three gold exceptional); a pennant at her top-right corner if she leads a formation (hollow), filled for the fleet flagship. Her panel's Chain of command says whom she leads and whom she reports to |
| N | the relay: green dotted lines from each ship to her next hop up the chain, to the fleet flagship, as her reports go (on or off; also her panel's Show relay, and Settings, Display, Layers) |
| Shift-click a unit | a group, ordered as one: a unit under the selected formation (on the map, or in its panel's Under its command) picks it, and only those picked take the formation's orders, the rest at 30% (Display, Selection); any other unit joins the selection (again: leaves it). Every order, stance and switch then goes to the group; a click starts over |
| Hold R | detection ranges: a ring for each of a ship's sensors, how far it sees a ship giving off 30 MW (warm; Settings, Display, Detection ranges: 0.3 MW cold to 30,000 MW burning); sensors that leave most of the sphere unseen (the infrared telescopes, the strip optics) as their cones along her hull. Rings of one kind that all but share a centre on screen (a formation from far off) are drawn as one about them all |
| Others' ships | drawn as tracks; tracks close together on screen collapse into one symbol by count: a flight (up to 5), a group (up to 20), a task force (more), the map's own reading, set in Settings, Display, Folding. Click one to pull that track out; zoom in to resolve |
| Our formations together | our own formations that orders have brought near each other (a ballistic run, a free coast) collapse the same way, by their count of ships, labelled by how many units. A click selects them all as a group, as Shift-click would pick them one by one; Shift-click adds them to the group. Off in Settings, Display, Folding. A unit never groups with its own formation, nor with another side's |
| U | up the chain of command: select the formation the selected unit answers to |
| 1 – 9 | down it: the selected formation's first, second… unit (a ship: her formation's) |
| M | move: aim an order for the selection (a ship, or every ship under a formation); a click gives it. Onto another side's track it is an engage: she holds at her focus battery's range |
| A | attack-move: as M, aggressive the whole way; after each engagement she flies on, and once there she is on her own stance and profile again. K while aiming, cycled: Standing orders (keep station, the usual), Ballistic orders (pass on by, no braking), or Destroy orders (finish them: the silenced her side passed over and the wrecks too, each till destroyed) |
| P | patrol: to the point and back to where it stands now, over and over, on guard |
| T | turn: point the selection's hulls at the cursor, a unit or a body; nothing flown (a ship flying an order drops it, her drive cut) |
| L | ruler: click where to measure from, then where to; it reads the length, the light time, and the bearing and elevation in the active bullseye's axes (on a unit or a body, from it). L again or a right click puts it away |
| Shift-click | (aiming) queue the order after what the selection flies; aiming goes on |
| W / S | the telegraph: Full, Cruise (the doctrine band), Cruise floor, Half, Slow, Dead slow, Stop (Shift: 0.01 g). Aiming, the g it will hold; a ship flying an order, hers; a formation's order block in its panel, that order for all its ships |
| E / Q | (aiming at a point) tilt it toward Eve or Haid in 5° steps, as seen from her |
| B | (aiming) Eve and Haid from the chosen bullseye's plane instead of hers; it stays until switched back |
| Hold G | weapon ranges: a dotted ring for each kind (de-mast, dazzle, guns) of every armed ship, where it is at least 14 px across (display.toml `[ranges]`) |
| Z | STOP the selection: its order dropped, the drive cut; it flies on as it goes, under gravity |
| V | active sensors: ping, or go quiet (an active scan sees any hull in reach and makes out its class; every ping shows the pinger far beyond); a formation: every ship under it |
| O | aiming a move, an attack-move or a patrol of a formation: the shape its ships take on the way, cycled (`data/formations.toml`: line abreast right, the default; left; file; rows of five; as they stand). Kept for the next order |
| K | station or free: a ship (or every ship under a formation) holding station goes free, onto an orbit of the body whose well she is in (paying only the burn onto it), else coasting; a free one takes station (decelerate, as X). Aiming a move, how it ends, cycled: holding station there, free there (at a body, an orbit of it), or ballistic (no braking: half the way burning, then on through it). Aiming an attack-move, Standing orders, Ballistic orders or Destroy orders |
| Y | trajectories: the free ships' paths on the map, on or off (Display, Free paths; the fuchsia estimates are Free path estimates). An orbit far larger than the view about her is drawn as an arc about her, and every path is cut at the screen's edge |
| C | show sensors: the selection's drawn on the map always (a formation: every ship under it); again: hide |
| X | DECELERATE the selection: a new order to turn and burn to rest on the active bullseye (on the star centre: by the body that pulls hardest) and hold there |
| `,` | settings |
| Double-click, or F | centre on the selection and ride with it |
| H | frame the whole system |
| Space, `[` `]` | pause, slower, faster (1 s/s up to 1 yr/s): in a level, its clock on the server, for everyone in it. The clock bar's restart (clicked twice) restarts the level |
| clock bar's **tick** | in a level, its battle tick (10 s, 30 s by default, 1, 5 or 10 min): how often an engaged ship's CAPTAIN looks, a longer tick firing its cycles at once. Whoever may set the warp may set it |
| Esc | clear the selection |

Every key but Esc and Shift can be rebound in Settings, Hotkeys.

A unit's **Engagement** (in its panel, folded until opened) sets its stance and combat profile and
lists its last three orders, the one it flies marked: aggressive (engages what it sees in range and
follows it), guard (engages, then back to its post), hold ground (faces, never moves), return fire
(the default: answers an engage order on it) or hold fire. A formation's stance goes to every ship
under it. Settings, Combat, keeps your profiles on the server: the ranges each stance reads (her
sensors' reach, half of it, her dazzle range, her weapons' or a number of km) and whom it engages
(identified hostiles; bogeys too). The root profile is everyone's start and is not changed there.
No weapon is fired yet: an engagement is where she goes and what she faces.

**Station or free.** A ship on **station** holds her place (her scenario's, or where an order
left her) and pays for it every five minutes, whatever of following it is not free fall: hovering
20,000 km off Mars costs her some 9 km/s a day. **Free**, she holds nothing: in a body's well, on a
circular orbit of it at her height (the burn onto it paid once, nothing after; the orbit is worked
out by Kepler, as cheaply as a station), else coasting as she goes. The top of her panel says
which, with her orbit's height and period; the map draws every free ship's path (Display, Free
paths): her conic about the body whose well she is in, read off the picture, one for a formation
drawn folded into its mark. Dotted fuchsia, what K would give: for the selection's ships on
station, the orbit they would go onto (or their coast, out of every well); aiming a move given free
once there: at a body, or a point in a well, the orbit she would be on; a point out of every well,
her coast from it; aiming a move ballistic, her whole way (the burn's line, then her coast about the
body whose well she is in when it ends), notched where she is 1 min, 10 min, 1 h, 1 day and 1 week
on. Beside station or free, her speed off the active bullseye (a formation's: its ships' mean),
worked out by the map from its own pictures. **Bingo:** a ship flying an order with less Δv left than
she closes on its target at can no longer stop there; she drops it and goes free, keeping the rest
(the findings say so).

A ship's **Show sensors** (in her panel, under Sensors; C) draws her sensors on the map always, R held
or not, and a formation's does so for every ship under it (its panel's Fleet: its lowest tanks and
the ship they are hers, how many ping, Ping and Show sensors for all of them): each one's reach, and the narrow ones (the VIGIL's telescopes) as cones along her hull, so
you see where she looks as she turns. Kept in this browser, by scenario.

The **Adjutant** (bottom left, over the bullseyes) reads the side's picture as the map is sent it,
in a worker of her own in the browser, and calls what changes: the picture when she takes over, a
new track or group (bullseye, azimuth and range, Eve or Haid, where it seems to head: "Commander,
Eva. Single group, Burn Bullseye, zero-niner-zero for three-hundred thousand. Eve zero-six-zero.
Track east. Bogey."), a track identified, a track lost, a ship or a whole formation at 10% fuel or
less. Her heading estimates are positions as seen, differenced off the active bullseye, drawn to
scale on each track shown alone, in its affiliation's colour: notched where it would be in 10 min,
1 h and 1 day, a chevron past the last (Settings, Adjutant: how opaque, or off). Click her title for
her whole log; *voice* says her calls aloud; the chevron at the right folds her panel away. Settings, Adjutant, turns her or any call off and rewrites each call's template
(`[role]`, `[name]`, `[contact-type]`, `[bullseye]`, `[azimuth]`, `[range]`, `[eve]`, `[elevation]`,
`[direction]`, `[declare]`, `[track]`, `[class]`, `[unit]`, `[fuel]`, …); kept in this browser. She
knows nothing the map was not sent, and asks the server for nothing.

Under each unit's name: its faction's designation (AVC, AAG, JADF), or, for one without a prefix
or not yet known, what its frame says (HOSTILE, UNKNOWN, CIVIL); then Pry and brevity.

The cursor reads bearing, range, Eve/Haid and light time from the **active bullseye**: one of the
player's, at the bottom left (with a scenario on the map, the player is its side's). **+ New** there makes a bullseye of your own
at what is selected (a body, a unit's place, a point picked on the map); ✕ deletes one of your own
(orders already given off it keep flying). The star centre is always there. The switch under the
list (B while aiming an order) aims orders level with the chosen bullseye's plane: a formation
above it comes down to it.

## What is where

| Path | Holds |
|---|---|
| `data/users.toml` | who may sign in: a name and its password's hash (test accounts, every password `1234`) |
| `data/levels/*.toml` | the levels: each a game's clock (its start and warp) and the systems it is played in, with the scenario loaded into each; the format is in `data/levels/cislunar.toml` |
| `data/systems/*.toml` | stellar systems, each also a level of its own (no scenario); see `data/systems/README.md` for the format |
| `data/presets.toml` | the workshop's starting bodies; add your own |
| `data/ships/` | ship classes, their components, and the rules they are read against |
| `data/players.toml` | players and their bullseyes |
| `bullseyes.toml` | bullseyes commanders made on the map (written by the map; not committed) |
| `data/formations.toml` | the formation presets a move lays a formation's ships out in: rows across, the side the rest stand on, the spacing (est.), and the default |
| `data/profiles.toml` | the shared combat profiles: the root, every unit's fallback, states each stance's range |
| `profiles.toml` | combat profiles commanders made on the map (written by the map; not committed) |
| `data/factions.toml` | factions: a name, the prefix a ship's name reads with, and whose branch (AVC, AAG of ARCVS) or member world's force (JADF) it is; units take theirs from the formation above |
| `web/src/lib/adjutant.js` | the adjutant: her calls, their templates, her heading estimates (run in `adjutant.worker.js`) |
| `data/fleets/*.toml` | fleets: what each unit is (`[[unit]]`: its formation tree and ships, faction, crew, stance and profile); see `data/fleets/README.md` |
| `data/scenarios/*.toml` | a system; the fleets it loads (`[[fleet]] id`) and where their units start (`[[contact]]` fleet, unit, position, mode, status; the rest undeployed); its own contacts (GHOST, the local picture); its orders. No weapon is simulated yet |
| `style.toml` | colours, affiliation frames, echelon marks, formation roles (built from blocks, each an APP-6 mark: battle, line, picket, supply, forward, point defence, escort, signal), body display sizes by role |
| `display.toml` | display rules, and every setting's default and range: text, icons, folding, selection, layers, cursor |
| `settings.toml` | display settings over `display.toml`, if you keep one (the map keeps yours in the browser); not committed |
| `config.toml` | paths, port, clock start, orbit sampling, the run-ahead, the AI, and what a player is shown ([picture]) |
| `astrum/` | the web process's signing in (`accounts.py`) and lobbies (`lobby.py`); the simulation: the levels and their clocks (`level.py`), builder, orbits, ephemeris, frames, zones, fields, bullseyes, workshop, ships, server; the fleet (`classis.py`, `sim.py`), its order book (`orders.py`), timeline (`timeline.py`), standing orders and the AI (`ai.py`, `profiles.py`), a subscriber of each side's picture (`pictures.py`) |
| `web/` | the map (Svelte + Three.js) |
| `tools/formation_tf2.py` | lays out the demo's Task Force 2 wedge; edit its numbers and rerun |
| `tools/formation_tf3.py` | lays out Task Force 3, docked tight around Mars, and the Luna Strike Squadron behind Jupiter |
| `tools/where_hits.py` | the share of a hit each part of a class takes, from ahead, abeam and astern (`data/ships/shapes.toml`) |
| `tools/bench_tactical.py` | the tactical layer at 10 min/s by function calls: flight and its parts as shares, pictures, each kind of order |
| `tools/fetch_horizons.py` | fills in the major moons' real orbital phases from JPL Horizons |

Edits to `data/` and `style.toml` show on the map within a couple of seconds. See `OVERVIEW.md`
for how it fits together and the rulings behind it.
