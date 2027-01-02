# Anatomy

The parts of Invictus: Astrum and how they join. The code is written to be read by its names; this
is the map that says where each name lives and what it answers to. How the simulation behaves is
`docs/SIMULATION.md`; combat and the ship AI `docs/COMBAT.md`; what is left `docs/ROADMAP.md`.

## Two processes and a browser

```mermaid
flowchart LR
  B["Browser<br/>web/src: draws what it is sent"]
  subgraph W["Web process (astrum/app.py)"]
    A[accounts · lobby · gate]
    WD[World: data, read-only copy]
  end
  subgraph S["Sim process (astrum/simhost.py)"]
    H[SimHost: clocks, pictures, orders]
    F[Fleet: the flight]
    AI[ship AI]
    SW[sweep]
    C[combat · damage]
  end
  B -- "HTTP, /ws pictures, /ws/lobby" --> W
  W -- "pipe: frame, order, level" --> H
  H --> F
  F -- "front edge" --> AI
  F -- "every minute" --> SW
  AI -- "orders, through the book" --> F
  F -- "shots" --> C
```

- **The browser** holds no game logic. It asks for pictures and sends orders; everything it shows
  was computed on the server for its side.
- **The web process** knows users. It signs them in (`accounts`), seats them in lobbies (`lobby`),
  binds every request to what the lobby grants (`app.bound`: level, side, player), throttles orders
  (`gate`) and pushes pictures. It never flies anything.
- **The sim process** knows no users. It holds the levels' clocks, flies the fleets, sweeps,
  runs the ship AI and combat, and answers picture and order requests (`SimHost.call`). It never
  touches the network: it reads a pipe (`ProcessSim`), or runs inline for tests and tools
  (`InlineSim`).

## A request's path

**A picture.** The map opens `/ws` and says what it watches. The web process binds the request to
the user's side and passes it down the pipe. `SimHost.frame` reads the fleet's timeline at the
level's moment (nothing is flown for a picture unless the run-ahead lags), applies the side's
functions of the truth (`picture.view`: detection, relay, light delay, private figures hidden),
encodes only what changed for that connection (`encode.ShipEncoder`) and returns it: binary for the
map (`encode.pack`, read back by `web/src/lib/picture.js`: a JSON head, the contacts' places, the
ships' figures, headings and orders' standing as columns, ids only when they change), JSON for the tools and tests. One picture
per side and moment is made and shared by every map on that side.

**An order.** `POST /api/order` → `gate.OrderGate` (once per id, a flood refused) → `simhost.give_order`
→ `Fleet.command` puts it in the order book; if the fleet has already flown past its moment, only
the rows it touches fly again (`Fleet._refly`).

**A level's clock.** `level.Clock` lives in the sim process. The host starts it from a lobby; the
run-ahead (`simhost.RunAhead`) keeps every running level's fleets flown a few wall seconds ahead of
it, so the timeline is there before a picture asks.

## The blocks

Each block has one way in and one way out, so any can move to a process of its own.

| Block | Modules | In | Out |
|---|---|---|---|
| **Data** | `config` `sources` `loader` `builder` `model` `orbits` `frames` `timescale` `constants` `ephemeris` `fields` `zones` `bullseye` `placement` `fleets` `formations` `factions` `level` `profiles` `ships` `armoury` `drives` `entity` `world` | files in `data/`, `config.toml`, `style.toml` | `world.World`: systems, scenarios, fleets, levels, the ship registry, findings |
| **Flight** | `sim` (`Fleet`), `classis`, `kernels`, `timeline`, `orders` | a scenario and its orders (`Fleet.command`) | the timeline (`Fleet.picture`, `Timeline.at`) |
| **Sensing** | `signature`, `detect` (`Sweeper`), `relay` | the timeline's minute samples | each side's sightings, as they reach its flagship |
| **Pictures** | `picture`, `pictures` (`SidePicture`), `encode`, `switches` | the timeline and a side's sightings | a side's picture: for the map (JSON), for the AI (arrays) |
| **Ship AI** | `ai`, `shipai/overseer`, `shipai/captain`, `shipai/minerva`, `shipai/view` | a side's picture at the flight's front edge | orders, through the order book (source `ai`) |
| **Combat** | `combat` (`CombatBook`), `salvo`, `optics`, `damage`, `systems`, `shape`, `crew`, `known` | fire orders at their moment | the log of shots; each ship's systems by state; wrecks |
| **Server** | `app`, `accounts`, `lobby`, `gate`, `simhost`, `display`, `workshop` | HTTP and sockets | pictures, answers |

The flight waits on nothing added after it. The AI runs *as* a step of the flight (the front
edge: `Fleet.front`), so its orders land at the flight's own moment and nothing flies again for
them.

## The modules

### Data

| Module | What it is |
|---|---|
| `config` | `config.toml` and `style.toml`, strict: unknown keys are errors, every problem at once. |
| `sources` | Every figure in the canon's data carries a source tag (`data/sources.toml`); `tools/check.py` lists those that do not. |
| `constants` | Physical constants, SI. Everything past the loader is SI; authored units are converted once. |
| `timescale` | The clock: TDB seconds since J2000 as a float. UTC only at the edge, for people. |
| `frames` | Rotations as 3×3 matrices whose columns are the frame's axes; spherical and AER coordinates. |
| `orbits` | Keplerian orbits with linear secular rates. |
| `model` | The `StellarSystem`: an immutable tree of `Body`, root at the star or the main pair's barycentre. |
| `builder` | `SystemBuilder`, the only way a system is made: units to SI, derived elements, every problem listed. |
| `loader` | Systems, players and their bullseyes, scenarios and their contacts. |
| `ephemeris` | Where every body is at t: composed down the tree (`Ephemeris`), or tabled ahead and interpolated (`Tabled`), or JPL DE (`JplDe`). |
| `fields` | Gravity (point masses and J2) and magnetism (tilted, offset dipoles) at a point. |
| `zones` | Each body's interior, orbis, well (SOI), Hill sphere; habitable zone, snow line, magnetopause. |
| `bullseye` | A player's reference for bearing, elevation and range: an origin, 000 and Eve. |
| `placement` | Where a scenario's contacts stand, as one plan: matrix products per bullseye, sums per body. |
| `fleets` | Fleet files: units and formations, apart from where a scenario puts them; `edit` writes in place. |
| `formations` | Presets: the shape a formation's ships take on a move (`data/formations.toml`). |
| `factions` | Who a unit belongs to, its head and owner, and what classes its side can make out. |
| `level` | A level (a clock and its systems) and its `Clock`. |
| `profiles` | Combat profiles: the shared ones and each commander's own. |
| `ships` | The ship registry: class files laid over `prototype.toml`, `battle.toml` and `shapes.toml`, quantities, derived figures, findings. |
| `armoury` | What an assembly does, from its parts (TORMENTA's parts, TELVM's assemblies). |
| `drives` | From a drive pattern to the four figures the flight reads. |
| `entity` | `ShipSpec` (what the flight reads of a class), `Ship` and the rocket's arithmetic. |

### Flight

| Module | What it is |
|---|---|
| `sim` | `Fleet`: a scenario's ships flown forward, its order book, checkpoints, re-flies, station keeping, heat. |
| `classis` | The fleet as columns: a row per hull and per formation lead flying an order. |
| `kernels` | The hot loops, compiled with Numba when present: gravity, flight, prediction, the sweep, the relay. |
| `timeline` | Every row's state a minute apart (`Timeline`), and every change to what she was given (`Versions`). |
| `orders` | The order book: each order as given once, an event for each ship it goes to, in time order. |

### Sensing and pictures

| Module | What it is |
|---|---|
| `signature` | What a ship gives off: plume by aspect, radiators by heat. |
| `detect` | Sensors as cones; `Sweeper` sweeps every side every minute off the timeline, culled by branch and formation spheres. |
| `relay` | How a sighting reaches the flagship: up the formation leaders, at the relay's speeds. |
| `picture` | What a side is shown: functions of the truth, each a switch. |
| `switches` | The picture's switches, one table: defaults, types, labels. |
| `pictures` | `SidePicture`: one side's picture as arrays, for the ship AI. |
| `known` | What a side takes each ship it has struck for: silenced, a wreck, destroyed. |
| `encode` | The map's ship figures, column by column, only what changed sent; `pack` the binary picture. |

### Ship AI

| Module | What it is |
|---|---|
| `ai` | Standing orders (stance and profile, as ordered or written), and the AI's attachment to each fleet. |
| `shipai/overseer` | One fleet's AI, stepped tick to tick; keeps the lists (engaged, ready, fired on, on a move) and the passed-over. |
| `shipai/captain` | One ship's: reads the picture, moves her MINERVA on, gives orders. |
| `shipai/minerva` | MINERVA as data (ReadyStances, engagements) and as it runs for one ship (`Machine`). |
| `shipai/view` | What a CAPTAIN may read of the fleet, made at the front edge. |

### Combat

| Module | What it is |
|---|---|
| `combat` | The combat book: each ship's weapons, the log of shots, fire resolved by mount (`RESOLVE`), repair as the fleet flies (`mend`). |
| `salvo` | A stack's salvo: each channel's spot (TORMENTA §4.7), the pattern about her aim (TELVM §1.3), hits on the presented silhouette. |
| `optics` | An optical battery's dwell (TORMENTA §6): spot, dilution on a hull, closed loop on hot structure, dazzle. |
| `shape` | Her parts as boxes, and the share of the channels each takes from where the shooter stands. |
| `crew` | Who of her crew is down, and whether her MINERVA is, by when, under the beams that struck her citadel. |
| `damage` | What a hit does: hit points, the citadel's factor, which system a channel lands on and to what state. |
| `systems` | A ship's systems in lists by state; care by kind (hits, degrades, repair); every change a dated record a re-fly undoes. |

### Server

| Module | What it is |
|---|---|
| `world` | `World` (loaded data, reloaded on change, fleet cache) and pure map/unit serializers; no web framework imports. |
| `app` | The web process: HTTP routes, `/ws` picture pump, `/ws/lobby`; binds each request to the user's lobby. |
| `accounts` | Users (`data/users.toml`), sessions, guests. |
| `lobby` | Who plays which level, as which side; the host's rules and picture switches. |
| `gate` | Orders once per id; a user's flood refused. |
| `simhost` | The sim process: `SimHost` (clocks, pictures, orders), `RunAhead`, `Arrivals`, `ProcessSim`, `InlineSim`. |
| `display` | Display rules and settings, readable by any client. |
| `workshop` | Build, check and save stellar systems from the map. |

## The arithmetic

What the code computes from the canon, in one place.

- **The rocket** (`entity`): constant thrust F, m₁ = m₀ − F·dt / vₑ; constant acceleration a,
  m₁ = m₀ · exp(−a·dt / vₑ). Δv = vₑ ln(wet / dry); jet power ½ F vₑ.
- **A drive** (`drives`): k = φ·η; the mix's yield X = f·(1 − confinement·f²)·(1 + capture·n·(1 − f));
  vₑ = ceiling·√(k·X); pulse rate = Σ banks·per_bank·hz. Fitted to DRIVE_TEST_AND_BENCH within 0.3%.
- **An assembly** (`armoury`): a round ½mv²; a turret drivers × guns; a stack's channel energy =
  gradient × length, pulse charge = current × width; a strip or dome panels × emitters × 12 kW,
  draw ÷ 0.45, spot d = 2.44 λR / D.
- **A go-to** (`sim`): flip-and-burn, steering toward what she can still brake from,
  √(2·(0.9·a − pull)·d), closed loop. Station keeping charges |Δv_place − g·dt| every 5 minutes.
- **A salvo** (`salvo`): space charge r'' = K/r with K = 2I/(I_A·γ³); bend streak δ/√3 of the
  sagitta; aim error σ = θR/√8 a salvo; hit chance on size s, 1 − exp(−(s/θR)²); presented size
  s = k·√(L·W) by aspect.
- **Light** (`optics`): powers add, each spot its own; on a hull the beam wanders over θR, so its
  power spreads over max(d, θR); on hot structure or a sensor looking back, the loop closes.
- **Damage** (`damage`): a hit takes off the energy it put on her at the share of what opens a
  woven hull (82.7 MJ/m²) its fluence reaches; a channel lands on a part by what it shows of
  itself to the shooter (`shape`: boxes, `data/ships/shapes.toml`), to the state its fluence reaches (`[damage.systems]`).
- **The relay** (`relay`): between leaders, and from a Vigil to the flagship, at `fast`·c; any
  other ship to her leader at `slow`·c, or through the nearest Vigil if sooner.

## Words

| Word | Meaning |
|---|---|
| row | One hull or one formation lead in the fleet's arrays (`Classis`). |
| block | A stretch of flight flown in one compiled call per group of units (600 s). |
| front edge | Where the flight has got to: the AI runs there, as a step of the flight. |
| checkpoint | A copy of the arrays every block, kept 36 h behind; an order in the past flies again from one. |
| re-fly | Flying again from a checkpoint the rows an order touches; logs and records after it are forgotten and made again. |
| timeline | Minute samples of every row, and versions of what each was given: pictures are read off it. |
| side, view | A faction of the scenario as it sees (its picture), or MASTER (everything). |
| track | A ship not one's own as seen: detected, tracked, classified, identified; lost; old. |
| ReadyStance | MINERVA out of combat: readiness, what takes her in, what she does after. |
| profile | MINERVA in combat: an engagement's nodes and the ways between them. |
| OVERSEER, CAPTAIN | The fleet's AI, and one ship's. |
| wreck | Disabled or destroyed: she neither burns, fires nor sweeps. Another side knows it by sight (`known`). |

## Files

```
serve.py              starts the two processes (python serve.py [--dev])
config.toml           how the tools run (paths, server, [dev], [preview], [sim], [picture])
style.toml            how the map looks
display.toml          display rules and settings' defaults
astrum/               the server: everything above
  shipai/             the ship AI
web/src/              the browser
  App.svelte          the screens (sign-in, menu, levels and lobbies, the map, workshop) and the map's keys
  lib/SystemMap.js    the three.js scene at true scale (1 unit = 1 km)
  lib/Overlay.svelte  the marks over it, the cursor's targets
  lib/symbols.js      tactical symbols (APP-6 frames)
  lib/api.js          every request, the picture stream
  lib/picture.js      a binary picture read back into its JSON shape (the map and the adjutant's worker)
  lib/clusters.js     near marks folded into groups, through a grid of cells
  lib/*.svelte        one panel each: InfoPanel, Orders, Telegraph, Paths, Ruler, Bullseyes, Adjutant,
                      Settings, ShipRegistry, FleetManager, CombatProfiles, Lobby, LevelList, Workshop...
  lib/*.js            the map's own arithmetic: kepler (free paths), orders, motion, clock, format, keys
  app.css             the palette's tokens and the shared look: .glass, .framed, .strip, .toggle,
                      .menu-rail, .rise (docs/UI.md); lib/Backdrop.svelte and lib/scramble.js the menus'
data/
  systems/            stellar systems (README)
  ships/              rules, parts, assemblies, drives, prototype.toml, battle.toml (what a fight does to her), shapes.toml (where her parts lie), classes/ (README)
  fleets/             fleets and their units (README)
  scenarios/          a system, its fleets placed, its orders
  levels/             a clock and its systems; preview.toml is the guests'
  minerva.toml        ReadyStances, ticks, the AI's figures
  profiles.toml       shared combat profiles
  formations.toml     formation presets
  factions.toml       factions
  players.toml        players and their bullseyes
  users.toml          who may sign in (local network only)
docs/                 SIMULATION, COMBAT, ANATOMY, ROADMAP, OPEN-ITEMS, REFACTORS, DEVOPS, NOTES, canon/
tools/                check.py (the first check), where_hits.py (each part's share), bench_flight, bench_tactical, bench_combat, bench_swing,
                      drive_bench, fetch_horizons, fleet_maker and formation_tf2/tf3 (fleet generators)
tests/                pytest, one file a part; web/tests: node tests of the map's arithmetic
```
