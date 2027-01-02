# Roadmap

What is left, in tracks. The tracks run side by side; an arrow is "needs". A diamond waits on the
owner's answer (its number in `docs/OPEN-ITEMS.md`); everything else is ours to build. Sizes: **S**
a sitting, **M** a few, **L** a stage of its own. Measured figures come from `docs/REFACTORS.md`,
which keeps the log of what was done.

```mermaid
flowchart LR
  subgraph Flight["Flight and speed"]
    F1[AI in its own process]
    F2[Run-ahead in its own process]
    F4[Readings for the map's pictures]
    F5[Time to target, the kernel]
    F6[Station keeping off the rates]
    F7[Sweep targets by formation]
    F8[A grid under the groups]
  end
  subgraph Pictures["Pictures and the map"]
    P1[Encoder, the rest]
    P2[Binary pictures]
    P3[Map clustering on a grid]
    P4[Guests see no order buttons]
  end
  subgraph Combat
    C1[Shots in a batch]
    C2[Projectiles as rows]
    C3[Where a hit lands]
    C4[A wreck known by sight]
    C5[Holding on a unit, flown]
    C6[Wings folded when lit]
    C7[Degraded sensor reach]
    C8[Crew points, morale, detection]
  end
  subgraph Logistics["After the fight"]
    L1[The tender]
    L2[The tug]
    L3[Salvage]
    L4[Civil supply]
  end
  subgraph Game["The game and its state"]
    G1[SimLogBook]
    G2[Old-track removals kept]
    G3[Saving and resuming]
    G4[Fleets spawned into a scenario]
    G5[Formation rotate, Turn, macros]
  end
  subgraph Net["Networking"]
    N1[A level of several systems]
    N2[The CORONA]
    N3[Real accounts]
    N4[HTTPS, public]
  end
  Q2{{2}} --> C3
  Q3{{3}} --> C8
  Q4{{4}} --> L1 & L2
  Q8{{8}} --> C2
  Q14{{14}} --> G1
  F1 -. same hand-off .- F2
  F7 --> F8
  C1 --> C2
  C3 --> C8
  C4 --> L3
  L2 --> L3
  L2 --> L4
  G1 --> G3
  G2 --> G3
  G3 --> N2
  G4 --> N2
  N1 --> N2
  N3 --> N4
```

## Now: the simulation first

In order of what the owner's share lines (`tools/bench_flight.py`, `tools/bench_tactical.py`) say
the run spends. Each keeps the same answers unless it says.

| | Item | Needs | Size | What it buys |
|---|---|---|---|---|
| F3 | **The fleet's picture at the AI's moments** (done 2 December, with F9): 13.5% of LF-1's battle to 6%. | | S | |
| F4 | **Readings for the map's pictures** (done 18 December): the map's own `picture.Readings` beside the AI's (`SideSweep.reads`). sol-demo as ARCVS at 10 min/s: the timeline read 3,472 → 604 rows in 240 pictures, 0.13 → 0.02 ms a picture. | | S | |
| F1 | **The ship AI in its own process** (18, plan D): the view handed across each tick, orders back at the same moment, lockstepped at the front edge. | | L | The run-ahead no longer waits on the AI: ~60% of LF-1's battle at 10 s. |
| F2 | **The run-ahead in its own process** (2): pictures read snapshots, never fly the fleet (in-process snapshot reads, instant `RunAhead.wake()`, and narrowed `fleet.lock` done 30 December; separate process remains). | the hand-off F1 builds | L | Steadier fast warps (≥ 12 h/s). |
| F5 | **Time to target, the kernel** (16): ~7 ms an answer for 20 days at 2-min steps. | owner, if steps change (answers move) | M | What is left of it. |
| F6 | **Station keeping off the rates** (17): velocities from the Hermite derivative and the frames' rates, one moment a grid point. | | M | ~a third of station keeping; the last bits change. |
| F7 | **Sweep targets by formation / branch** (done 30 December): target-branch bounding spheres plus revisit-aware per-minute sensor thresholds; TF-3 toward Sun `catch_up` `241 → 107 ms`, the same sightings. | | M | |
| F8 | **A grid under the groups** (done 30 December): adaptive 3D cell grid (16×16×4 ecliptic / 8×8×8 3D) over observer groups inside `kernels.sweep` with exact fallback for system-spanning plumes and deterministic closest-radar tie-breaking; 2,000 ships (1,000×1,000, 60 min) `796 → 17.9 ms` (44.4×), bit-exact against brute force. | F7 | M | |
| F9 | **`Versions` as arrays** (done 2 December): the version before each, no lists to rebuild. | | M | |

## Pictures and the map

P4, P3, P1 and P2 done 17 December (`docs/CLIENT.md`).

| | Item | Needs | Size | |
|---|---|---|---|---|
| P1 | **The encoder, the rest** (done 18 December): the figures, her heading and her order's standing as columns; a dict only for a row whose flags, mode or order changed. | | M | |
| P2 | **Binary pictures** (done 17 December): typed arrays for the map, JSON kept for tools. 26.3 → 14.5 KiB a picture. | | M | |
| P3 | **The map's clustering on a grid** (done 17 December): 3,000 marks 300 → 7 ms. | | S | |
| P4 | **A guest sees no order buttons** (done 17 December). | | S | |

## The UI

The browser's look and layout, in five stages (`docs/UI.md`): tokens, type, a panel, each screen
compacted, motion. Nothing of the simulation moves; it runs beside the tracks above.

| | Item | Needs | Size |
|---|---|---|---|
| U1 | **Tokens** (done): one source of colour, `style.toml [palette]`. | | M |
| U2 | **Type** (done): Rajdhani and Share Tech Mono. | U1 | S |
| U3 | **A panel** (done): glass, a header strip, corner brackets; the aurora behind the menus. | U2 | M |
| U4 | **Each screen compacted**: each thing said once. Done 2 December: every screen. | U3 | L |
| U5 | **Motion** (done), reduced motion honoured. | U3 | S |

## Combat

| | Item | Needs | Size | |
|---|---|---|---|---|
| C1 | **Shots in a batch** (done 30 December): same-moment `FIRE` orders resolved in one kinematics pass (`CombatBook.fire_batch`) with CDF `searchsorted` system rolls (`Damage._lands`). | | M | |
| C2 | **Projectiles as rows** (23): a round coasting, a missile under burn and seeker; then point defence. | C1; owner 8 (figures) | L | Slate 4. |
| C3 | **Where a hit lands** (24, done 2 January, `astrum/shape.py`, `data/ships/shapes.toml`): her parts as boxes, by where the shooter stands; the shooter's spread read. Light on radiators by angle is left. | | M | |
| C4 | **A wreck known by sight** (done 2 January, `astrum/known.py`): silenced, a wreck or destroyed, by what the side sees of her. | | M | Salvage needs it. |
| C5 | **Holding on a unit, flown** (done 30 December): `kernels._track` / `_steer_flyer` feed forward target thrust acceleration when holding near standoff and propagate quadratically across step mismatches. | | M | |
| C6 | **Wings folded when lit** (done 30 December, TORMENTA §6.7.1): CAPTAIN folds wings onto thermal store when optical fire threatens radiators (`Systems.mark_lit` / `Captain.wings`), unfolds when safe or exiting, and respects manual `cold` orders. | | S | |
| C7 | **A degraded sensor's reach.** It sweeps at full reach now. | owner (the figure) | S | |
| C8 | **Crew, morale, detection** (done 2 January, `astrum/crew.py`, `data/ships/battle.toml`): a beam wears a crew down, she surrenders by her crew's tier, detect_k read, electronics scrambled. | | M | |
| | The salvo's simplifications: aim walk-in, her roll, a Galilean lead, the citadel an ellipse. A map's fire order into the past reads a heading up to a minute old. | | S each | Taken when a fight shows them. |

## After the fight

Her own crew's repairs are built (`astrum/systems.py`); the rest is the design in COMBAT.md.

| | Item | Needs | Size |
|---|---|---|---|
| L1 | **The tender** (COCCINELLA): a *tend* order latches her on; the store drained, ELYTRA swapped. | owner 4 (swap rate, stock) | L |
| L2 | **The tug**: a *tow* order, the two flown as one, thrust off the line by the cosine. | owner 4 (the class) | L |
| L3 | **Salvage**: a wreck towed to a tender or a base. | L2, C4 | M |
| L4 | **Civil supply**: stores and propellant brought (the `refuel` order is there). | L2 | M |

## The game and its state

| | Item | Needs | Size |
|---|---|---|---|
| G1 | **A SimLogBook**: warp, tick and combat changes kept as orders are, so a re-fly flies them as they were. | owner 14 | M |
| G2 | **Old-track removals kept** (10), per player, beside `bullseyes.toml`. | | S |
| G3 | **Saving and resuming.** | G1, G2 | L |
| G4 | **Fleets spawned into a scenario** (NOTES, "Steel Division"): fleets kept apart, deployment zones, arrival at a set time. | | L |
| G5 | **Formation rotate, a Turn order, formation macros** (NOTES). | | S each |

## Networking

| | Item | Needs | Size |
|---|---|---|---|
| N1 | **A level of several systems** on one clock (a `Level` already lists its systems). | | M |
| N2 | **The CORONA**: two systems joined, each with its own bullseyes and orders. | N1, G3, G4 | L |
| N3 | **Real accounts**: the provider is the owner's to choose. | owner | M |
| N4 | **HTTPS, before anything is public.** The users in `data/users.toml` are for a local network. | N3 | S |

## Waiting on the owner

The gates above, from `docs/OPEN-ITEMS.md`: **2** where a hit lands (C3), **3** the damage
figures (C8), **4** tender and tug (L1, L2), **8** projectiles (C2), **14** a SimLogBook (G1). The
rest are figures to confirm, and none blocks a build: 1 the spine against light, 5 the drive's
tiers, 6 how hard into a pass, 7 the lost node's wait, 9 a battery with no cycle, 10 heat, 11 Old
Forest and SALTICIDAE, 12 the salvo's estimates, 13 TF-2's callsigns, 15 formation spacing.
