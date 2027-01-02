# Combat and the ship AI

The design we build combat against. What is built is in `docs/SIMULATION.md`; this says where it
is going, and what is the owner's to decide is marked **open**.

Combat is played at the tactical clock: 1 min/s to about 10 min/s, a human's most. The ranges are
too short for faster, missiles included.

## Weapons: two kinds in the physics

| Kind | What it is | In the simulation |
|---|---|---|
| **Energy** | optics (the PANELs), UREB, a warhead's burst | an event, not flown: light-speed, so at engagement ranges it lands the moment it is fired (1,000 km is 3.3 ms). Who, at whom, when, how much |
| **Kinetic** | a projectile with no drive: free fall, no fuel, no g | a new kind of row, flown under gravity like a coasting ship |
| **Propelled** | a projectile with a g and a burn time: a missile | a row flown under thrust until its burn ends, then kinetic |

A projectile may carry an **on-nearby** payload: inside some distance of a target it bursts, and
the burst is an energy event. So the flight gains two kinds of row; everything else is events.

The canon gives the optics' figures (TORMENTA, the PANEL table: PANEL IV puts 6.14 MW into a
0.126 m spot per 1,000 km). **Open:** what energy does on a hit (heat into her thermal store,
dazzling a sensor, damage, by flux); projectiles' figures (mass, g, burn time, payload, burst
radius, seeker), from the canon or marked `est.`; whether point defence sees only what the sweep
sees (a cold kinetic is hard to see).

## The combat book

A row per ship, beside the Classis, and a log:

| What | Changes | Sent to the map |
|---|---|---|
| her class's weapons, ranges, armour, survivability | never: read from the registry | once, with `/api/meta` |
| her combat state: each weapon ready, damaged or disabled; ammunition; her damage; her readiness | rarely | when it changes |
| the log: each shot, hit, projectile launched, and the rows of projectiles in flight | as it happens | to each side, what it could see |

The order book is what was ordered, the inputs; the combat book is what happened, the flight's
outputs. So it is in the checkpoints, and an order flown again forgets it from that moment and
makes it again, as the sweeper's sightings are. **Open:** survivability (hull points, or damage by
system: drive, sensors, weapons, rads, a mast).

## Orders

**WeaponEngageOrder** (`fire`): a ship, a weapon (a battery), the moment, the direction it was
aimed, and its targets if any; at a battle tick longer than its cycle, how many salvos (`salvos`), and for light, how
long it is held (`dwell_s`). It goes into the order book like every other order, so a replay fires
the same shots. The sim resolves it: energy lands then; a projectile is launched (to become a row).
A shot can destroy a ship, so one given into the flight's past flies her and her targets again
from before it, and a re-fly takes with it whoever fought the rows it flies (`CombatBook.partners`):
the shots between them are made again on both.

Engage is drawn red on the map. The book already has orders that follow on from others
(attack-move and patrol fly on after an engagement, queued orders, the braking leg's "then", given
by the fleet itself as `auto` and struck when it is set back).

## The ship AI: the OVERSEER, the CAPTAIN, MINERVA

Each ship's AI is **one automaton, her MINERVA** (`astrum/shipai/minerva.py`). Its entry and exit
are her **ReadyStance**; the middle is her **combat profile**'s engagement. Three parts, each its
own concern:

| | | |
|---|---|---|
| **OVERSEER** (`shipai/overseer.py`) | one a fleet | the stepping, tick to tick: keeps the lists (engaged, and when each is due; ready ships that look once a block; fired on; on a move of their own; readiness not yet ordered) and visits only those; what each stands in (stance, profile, reach); a side's ready ships looking all at once |
| **CAPTAIN** (`shipai/captain.py`) | one a ship, made when first visited | holds her MINERVA and moves it on: into combat, a step (which conditions hold, the way out, what the node does), out of it, her readiness; each as orders to the book |
| **MINERVA** (`shipai/minerva.py`) | data, and her machine | the ReadyStances and profiles; where she stands and since when, and her shots, kept apart (a tick's shots are no new place) |

```
 READYSTANCE (data/minerva.toml)       ENGAGEMENT (her profile, data/profiles.toml)            AFTER
 readiness, what enters combat ──enter──> close ─in-envelope─> fire ─always─> await ─alive─> hold ──┐
        ^                                   │  lost                          ^   (fire)            │
        │                                   v                               └─────alive───────────┘
        │                                 lost: hold, wait 10 min ─always─> exit ──> resume / post / hold
        └──────────────────────────────── back to her ReadyStance ───────────────────────────────┘
```

| ReadyStance | Readiness | Enters combat on | After |
|---|---|---|---|
| Aggressive | I | a target seen within her sensor reach | resume the attack-move or patrol, else hold station |
| Guard | I | a target seen within half of it | back to her post |
| Hold ground (the default) | II | a target seen within her dazzle range | hold where she is; she never moves (her moves are her hull turned) |
| Return fire | II | a ship engaging her, within her dazzle range | back to her post |
| Hold fire | III | never | hold |

Readiness I is general quarters: her sensors ping, to find cold targets, and every passive sensor
sees her doing it. A ReadyStance is ordered to a ship or a formation and passed down its chain. An
attack-move is Aggressive the whole way, a patrol Guard. Aimed, K chooses which of the two profiles
an attack-move flies. Keeping station, the usual: Standing orders (she closes to the battery and
holds, turning to fire). Passing on by: Ballistic orders, one burn and no braking. Which two is `data/minerva.toml`'s
(attack_keep, attack_pass); the CAPTAIN reads it off her move, as her stance, and nothing is written
into the book: once the move is over she is on her own profile again. On that profile her class decides
the shot. Her focus a stack: she keeps the heading, and the stack fires only already inside its trim.
Her focus anything else: she fires it, and once in reach falls back to the spine, facing it only when
she is not burning. Aggressive itself is still that station-keeping when she keeps station.

A **profile** is what she does in combat: its nodes (each with what she does entering it: station,
hold, face, fire, pass, correct, and with fire spine, hold-heading, turn-to-fire and answer-fire (a
ship engaging her nearer than her target becomes her target); the battery it reads; what a node does
is its do, never its name), the conditions between them (far, in-envelope, lost, gone, alive,
disarmed, disabled, destroyed, passed, fired-on, always), whom she engages (targets), how her side's
ships entering together pick their targets (pick: spread, one to a target before two, counting
those its engaged ships hold; or nearest) and, if it says, its own ranges and after. A target left
disarmed (silenced: every battery she had out, though her drive or masts still work) goes on her
side's list of non-targets, which the OVERSEER keeps: none of its ships takes her again (a set-back
takes off what was put on from then). Disabled is out of the fight (her drive and every battery out,
or blind with no radiators); destroyed, her hit points gone. Standing orders, Reckless Ahead,
Artillery, Hold the line and Ballistic orders leave a disarmed target; Pursuit and Search and
Destroy keep on until she is destroyed. **Destroy orders** (scuttle: what her side passed over and
the wrecks are targets too; station and fire, each till destroyed) is the third an attack-move
flies, K's (data/minerva.toml attack_destroy): the fight over, it finishes what was left. A node's ways out are taken from the next tick on, the
first whose condition holds; a node may wait first. A commander's profile flies a shared one's
map with its own targets and ranges. Shared: **Standing orders** (the root: close to station at her
spinal battery's envelope, fire it once a cycle, hold; target lost, hold and wait, then exit; with
turn-to-fire: a stack off her bow while she burns slews onto the target for the shot without
dropping her course), **Reckless Ahead** (Standing orders without
turn-to-fire: off the bow under burn, the stack is held), **Artillery orders** (close, and hold off as
soon as she is within her spine's farthest rated reach, firing it, turning to fire, with her light
where it reaches: an AESHNA's or PHALAENA's 49,800 km, a PAPILION's 100,000; past where it opens a
hull, a channel still takes out what it lands on), **Hold the line**, **Pursuit** (on until the target is out of the picture), **Search and Destroy**
(a pass through her, firing as she passes, then on: after = coast), **Ballistic orders** (an
attack-move passing on by: close, then keep the heading if her focus is a stack (fire, spine,
hold-heading), else coast for the shot (fire, spine): her focus first and the spine if that was not
it; after = coast).

**Ticks.** A ship at her ReadyStance looks for combat once a block (`block_s`), or at once when
fired on; and she looks only if her side's sweep holds a live sighting within her reach (and a
tenth more, `NEAR_SLACK`): the sweep's newest, a bound on what the relay tree has brought her
flagship, which the look itself reads off her side's picture. A side with a ship on return fire is
pictured (without tracks) only while a ship of another side flies an engage on one of its ships. A ship in combat is on the OVERSEER's **engaged** list: looked at every battle tick
(the level's, below; `engaged_s`, 30 s, by default) once near the farthest envelope her engagement acts at, and short of it a quarter of the
time she takes to close on it (at most a block); while any is, her side is pictured that often.
Her target out (or lost, once its wait is over), she looks at once in the same picture, and the
nearest she would enter on takes her on to it, with the move she was on and her post to come back
to; only with none in sight does she leave combat as her stance says. Before, she went back to her
ReadyStance and waited for the next block: up to 10 minutes idle a kill.

## Control

| | |
|---|---|
| **CAPTAIN** | runs her MINERVA; every move between nodes is orders |
| **Semi-direct** | the commander puts her in a node ("fire main battery", "evasive burn"): the CAPTAIN carries on from it |
| **Direct** | the CAPTAIN switched off for her; every order is the commander's |

A commander's order and the CAPTAIN's are the same order; only the source differs (`map`, `ai`).
A plain go-to of the map's takes her out of combat, and the CAPTAIN leaves her to it. Out of combat,
she goes back to a formation's move as her own order (to her slot in it), so a battle makes no
formation leads.

## Where it runs

The ship AI is its own module and can be turned off (`[sim] ai`). A lobby turns combat off for
its level (its rule `combat`, the level's clock's `combat`): the OVERSEER enters no ship into an
engagement and takes out any in one; readiness and the rest stand. It runs at the flight's front
edge (`Fleet.front`, `astrum/ai.py`): after each step the fleet flies, at the moments the OVERSEER
asked for, it is handed the fleet as it stands; each side it wants is pictured there by the picture
processor's own functions, and its orders are given at that moment, the flight's own, so nothing
flies again for them. The flight stops at those moments: every engaged ship's next look, on one
grid of ticks from the scenario's start, else the next block, when ready ships look. A replay from
a checkpoint does not ask it again: its orders are the book's.

**The battle tick** is the level's, set by its host as the clock is (`ticks`: 10, 30, 60, 300 or 600 s;
`engaged_s`, 30 s, by default; the run-ahead hands it to the AI). A longer tick fires a tick's
cycles at once; what it loses is the automaton's and the admiral's, not the simulation's. Only the
engaged are ticked (`Overseer.ticked`: the engaged, whom they engage, and whatever their flight bears
on: formations, chasers, a flying target): a piece the AI is due inside is split, the rest of the
fleet flown the whole piece first in its ten-minute block, its station ships placed through it
(unless one holds station on a ticked row), all read off the timeline by the AI, the ticked rows a
tick at a time (`Fleet._split`); an order the AI gives one of the rest lands at the piece's end.
Station ships pay for their places up to an order first only when it is given to one of them. While ships are engaged the run-ahead keeps the front edge near the clock
(`simhost.front_of`: half a second of the clock's wall time, at least a tick, on the tick's grid,
against three seconds and at least a block): at 1 min/s, 30 s ahead against 10 to 20 min. A map's
order behind the front flies its ships again and strikes the CAPTAIN's later orders to them and to
whoever they fight (who fired at them or was fired at from then on, or is engaged with them, both
sides); their MINERVA is set back, and it decides for them again at its next moment, the front. Slate 1c's own process is
still to come: it runs in the sim's, in the run-ahead's thread, which waits on it. What it reads of
the fleet is one view, made at each front edge (`astrum/shipai/view.py`: the rows' columns, the
operational batteries, the wrecks, who pings, the order book, what each side's sweep holds, the bodies
and bullseyes); the process will be handed a copy of it with the same names.

## As built

**1a** the combat book (`astrum/combat.py`): weapons by kind and mount from her class, her combat
state as columns of the Classis, the log, the damage function and the combat step (both empty);
`fire` and `quarters` orders; an engage held (she flies it on, burning to keep with her target);
engage red.

**1b, MINERVA** (`astrum/shipai`, `data/minerva.toml`, `data/profiles.toml`): the five ReadyStances
and the four shared profiles above; the CAPTAIN gives readiness orders when it changes (quarters,
ping) and each node's actions; each target passed is left (Search and Destroy). The side's picture
carries each track's age, so a target is aimed at where the side reckons she is now. The map shows
her readiness in the frame (`quarters`), and in her Combat section her ReadyStance, profile and
where her MINERVA stands; Fleet command, Combat profiles draws each profile as the MINERVA it
makes, at each ReadyStance.

| In sol-demo | |
|---|---|
| TF-3 escort, Aggressive, Standing orders (bogeys too), GHOST 1 sent at her | closes for 40 h, station at 1,395 km (0.9 of her spinal battery's 1,550 km at a rated crew), fires it every 10 s (her PICKET stacks' cycle), her optics with it; GHOST 1 destroyed after 5 salvos, and she leaves combat |
| the same, flown | 44 h in 1.4 s at the front edge (13.8 s stepped by pictures before it) |
| Search and Destroy | passes GHOST 1 at 708 km after 32.6 h, one correction (her reach 40,000 km) |
| a day of the map's clock (the sweep caught up, as the map's own pictures have it), 1b / MINERVA / now | hunting 7.78 / 1.08 / 0.77 ms a picture; quiet 7.49 / 1.09 / 0.25 ms |

**3, groundwork: the salvo** (`astrum/salvo.py`, `[salvo]` in `data/ships/rules.toml`). A fire
order of a stack battery is resolved where it is fired: out of arc if her spine is more than the
stack's trim (2°) off the aim; else the pattern lands about the aim point by her crew's aim
(σ = θR/√8 a side, drawn once a salvo, so that P = 1 − e^−(s/θR)², TELVM §1.3.3), each channel
about the pattern by the stack rating (0.3 µrad), and the light time's lead on the relative motion
moves the point aimed at off her. A channel hits if it lands on her presented silhouette, an
ellipse of her length and beam (wings spread or folded) foreshortened by her aspect and scaled to
the canon's size (`size_k` 0.479, est., from TELVM §1.3.4), and the citadel's likewise. The event
carries channels, hits, citadel hits, range, miss, one channel's spot and fluence; the damage
function is handed it and does nothing. The draw is seeded by the shot, so a re-fly lands it the
same. A battery fires again once cycled: stacks together, their cycle; alternating, the cycle over
their count. The CAPTAIN turns her spine on the target before she fires; while she burns off it,
she holds her fire, or with turn-to-fire slews onto the target for the shot without dropping her course. A salvo costs 54 µs; at a longer battle tick a fire order fires the tick's cycles (six
for a PAPILION's alternating stacks in a minute), each salvo its own aim error, in one draw.

The ship registry's Armament tab reads this table off the server for any class's stack against any
class, broadside or bow on, at any crew tier and hit points (`combat.gunnery`: the mean of 4,000 of
the simulation's salvos, `salvo.fire` and the damage model's `salvo_lost`), with what one channel
still takes out at each range.

| PAPILION's battery (8 channels a salvo, 6.5 µrad) on a PHALAENA, broadside (66 m, wall 10,211 km) | 1,000 km | 5,000 | 10,000 | 20,000 |
|---|---|---|---|---|
| canon P (TELVM §1.3.3) | 100% | 98.5% | 64.7% | 22.9% |
| hits a channel, as built | 100% | 90.0% | 56.1% | 21.6% |
| citadel hits a salvo | 8.0 | 5.5 | 2.5 | 0.8 |
| spot (TORMENTA §4.8: 0.17 m, 46×6.7 m) | 0.20×0.17 m | 3.1×1.3 | 11.8×3.0 | 46.0×6.7 |
| fluence, MJ/m² | 833 | 7.1 | 0.83 | 0.094 |

End on (38 m, wall 5,895 km) a channel hits 75.5 / 30.5 / 8.3% at 5,000 / 10,000 / 20,000 km
(canon 75.1 / 29.4 / 8.3%). In the fight above every salvo lands all 36 channels (0.22 walls).
**3, light** (`astrum/optics.py`, `[optics]` in `data/ships/rules.toml`). An optical battery is its
apertures (a strip's panels, each its own; a dome phased whole, each dome one), combined
incoherently: powers add, each keeps its spot d = 2.44 λR/D (TORMENTA §6.1). Held on a target for
the tick (a fire order's `dwell_s`): on her hull open loop, its power spread over max(d, θR) by her
aim error (§6.5); on hot structure or a sensor looking at her, closed loop, over d. The dwell says
its irradiance and fluence each way, the energy put on her, and what the canon's thresholds say it
reaches: a mane (0.8 MJ/m²), a radiator (1.2), a mast (2.91), a thermal-infrared window heated blind
(1 W/cm²), dazzle within the battery's dazzle range (40,000 km). The CAPTAIN holds every optical
battery of hers that reaches the target on it whenever a node fires, once a tick: light retargets in
microseconds and needs no arc. Lasers blind, beams destroy (§6.5.3): light no longer takes a mast
out. A sensor looking back at it is dazzled for the dwell (§6.7.4: the shutter closes in
microseconds, dazzle recovers in seconds): her aim is a quarter worse while it lasts (`dazzle_aim`
1.25), salvo and light alike, though her side's picture still holds the target. A thermal-infrared
window is out of band, unshuttered, so it is heated blind by her hull's open-loop irradiance (1
W/cm², about 7,400 km for twelve PANEL III), likewise while it is held: germanium clears as it
cools. The mount is lost only when its window cracks (1 kW/cm², about 234 km open loop). Light on
her radiators adds up while it is held on, tick after tick, so a 10 s tick ruins them as a minute's
does; it starts again after a gap, or on the next radiator.

| Light, as built against TORMENTA | as built | canon |
|---|---|---|
| twelve PANEL III open a woven hull at 1,000 km, 6.5 µrad (§6.5) | 150 s | about two and a half minutes |
| one PANEL III ruins a radiator, held 10 s (§6.7) | 1.2 MJ/m² at 16,100 km | 16,100 km |
| one PANEL III ruins a mane, held 100 s (§6.7) | 0.8 MJ/m² at 62,200 km | 62,200 km |

**3, damage** (`astrum/damage.py`, `[damage]` in `data/ships/rules.toml`): its own module, so the
model can grow without the rest changing. Two things. Her hit points: the hull-opening energy she
takes before she is destroyed, by her rate (line 15,000 MJ, frigate 5,000: `data/ships/battle.toml`); a hit takes
off the energy it put on her at the share of what opens a woven hull (82.7 MJ/m², §8) its fluence
reaches, a citadel hit twice, light its energy on her hull at its open-loop fluence.
And her systems (`astrum/systems.py`): her batteries, her sensor mounts, her drive, her radiators
(two, est.). Each channel on her lands on one of her parts, or on none, by how much of her that part shows
to the shooter (3a, below); the battery there, or one of that kind, drawn, goes to the
state its fluence reaches (`[damage.systems]`: a battery or her drive damaged at 0.075 MJ/m², where
electronics are ruined, disabled at 25, destroyed at 82.7; her drive, at her rear, damaged at 25,
disabled at 82.7, destroyed at 165.4, est.; a mast destroyed at 2.91, damaged at 0.075; a radiator
destroyed at 1.2). Light held on her: a sensor looking back dazzled, an infrared window heated
blind while held, a window cracked (damaged), above; else, her wings spread, a radiator at 1.2
closed loop, held on.

The states are lists, not flags. What runs reads only what is operational: her batteries are the
combat book's list of hers (one out cannot be ordered or fired), her sensors the cones the sweep
is handed (a mount out sweeps no more from the minute after it was hit: the sweep is cut there,
each stretch with the mounts operational then), her drive her thrust (`fmax`), her radiators the
share that shed (`shed`). A system out leaves them for the list of its state (damaged, disabled,
destroyed), which only holds it: what it was, since when, by what. With her drive and every
battery out she is disabled, and so with every sensor mast and radiator out (blind, and nothing
to shed the heat of firing: light can do no more to her); at her hit points destroyed. Either way
every system of hers still operational goes out with her, so a wreck neither burns, fires, nor
sweeps, at no cost to anyone, and no one fights her on. The map is sent her harm as her side sees
her (0 whole, 1 damaged: a system out, 2 disabled, 3 destroyed) and draws it on her frame: a slash,
a crab's cross, a faded hollow cross (`style.toml` [status]); tenders and tugs will want it.
Every change is a dated record, so a re-fly from a moment sets them back and makes them again: the
lists come back in their order, the AI's moments are kept as facts (when it ran, when it is next
due, which rows it held fine) and a station ship's samples are drawn per grid step, so a replay
cuts and draws the same.

**3a, where a hit lands** (`astrum/shape.py`, `data/ships/shapes.toml`): her parts are boxes, each with
its stations from the bow and its size. What a box shows to a shooter, over the area the salvo sees
of her hull or citadel, is its share of the channels there; her roll is not flown, so a box is taken
as seen from every side about her axis alike. Bow on she hides her drive, astern she bares it.
Folded wings are not hit. The shooter's own aim leans on top: an Incapacitator's channels find a
drive four times as often (`[rules.damage.spread]`, est.). Stations are the canon's where a class
gives them and est. where not; a class with no shape of its own takes the rules', drawn out to her
length. `python tools/where_hits.py ID` prints the shares.

| PHALAENA, % of the channels | before, any bearing | ahead | abeam | astern |
|---|---|---|---|---|
| on her citadel: drive | 20 | 0 | 0 | 52 |
| on her citadel: batteries | 20 | 1 | 29 | 0 |
| on her hull: drive | 0 | 0 | 9 | 0 |
| on her hull: radiators | 15 | 0 | 17 | 1 |
| on her hull: sensors | 8 | 1 | 8 | 1 |

| Venus, 72 h, mean of six starts | ours out, before | after | raiders out, before | after |
|---|---|---|---|---|
| LF-1 (11) | 1.2 | 0.3 | 9.7 | 10.0 |
| TF-2 (44) | 3.5 | 3.0 | 9.2 | 9.0 |

**3b, her crew, their nerve, their eyes** (`astrum/crew.py`, `data/ships/battle.toml`; the owner's figures,
2 January). Each channel on her citadel takes the people inside its streak: the streak's share of the
citadel as the shooter sees it, if its fluence is the ~50 Gy that incapacitates (§8). They drop out
evenly over 30 minutes. Her MINERVA, the one who wears the ship, is half of what the crew is worth to
her (`minerva`; the owner: at least 50%), the rest of them the other half; her repairs slow as it
drops, and with half of it down she is out of the fight, her hull perhaps whole: by her MINERVA alone,
or by all the others. She lies at the core of the citadel in her own soup, which shields her as best
it can (the owner): a streak that would take one of the others takes her a third as often
(`minerva_reached` 0.33, est.). A metre of soup taken as water, 2.8 radiation lengths, leaves e^(-7/9 x
2.8), a ninth, of gammas with no shower behind them, and does nothing to a 19 GeV shower at its height
(TORMENTA §4.9: nothing a ship carries stops one); a third is between. She drops somewhere in the same
30 minutes. With so much of her systems (or crew) out that her crew's tier gives up
(green 60%, rated 75, experienced 85, veteran 95, exceptional never), she surrenders: no more shots,
her drive cut; the other side knows it as her light arrives, and only a destroy order fires on her.
Her tier sets the signal her sensors need, too (`detect_k`). Any channel on her at ~1 Gy scrambles her
electronics (§8.5): her aim a quarter worse for a minute, as dazzle, not on top of it.

`strength` is the dial, by rate: 1 is the canon's, where nearly every ship lost (98%) is a crew lost.
For balance it stands at 0.08, and 0.04 for a line ship (the owner, 2 January: crew much more
important, not that skewed; bigger ships are tougher, as many hits are no crew kill). Venus, 72 h,
mean of six starts, out of the fight (by crew or MINERVA):

| | LF-1's 11 | raiders, of 10 | TF-2's 44 | raiders, of 10 | crew's share of all losses |
|---|---|---|---|---|---|
| no crew losses | 0.7 (0) | 9.2 (0) | 2.5 (0) | 9.5 (0) | 0% |
| 0.04 for all, out at half the crew | 3.3 (3.0) | 9.3 (5.2) | 3.3 (1.8) | 10.0 (2.3) | 47% |
| 0.04 for all, the MINERVA half | 2.0 (1.8) | 9.8 (5.5) | 3.8 (3.0) | 9.8 (4.3) | 57% |
| line 0.02, others 0.04, the MINERVA half | 1.5 (1.3) | 10.0 (5.3) | 2.2 (1.5) | 10.0 (3.0) | 47% |
| the same, the MINERVA in her soup, reached 0.33 | 1.0 (0.5) | 9.8 (1.8) | 2.8 (1.2) | 9.8 (0.8) | 18% |
| ... reached 0.15 | 0.7 (0.2) | 9.8 (1.5) | 3.2 (0.7) | 9.8 (0.3) | 11% |
| **... reached 0.33, strength doubled: line 0.04, others 0.08 (as it stands)** | **1.0 (0.8)** | **9.8 (3.7)** | **2.5 (1.0)** | **9.7 (1.5)** | **30%** |
| ... reached 0.33, strength trebled (0.06, 0.12) | 1.7 (1.3) | 9.8 (5.2) | 2.2 (1.3) | 9.8 (3.2) | 47% |

All of them went by their MINERVA: the others would have to be down to the last.

**The spine's reach.** A stack fires out to its farthest rated reach (TELVM §3.7: a LINE stack
100,000 km, a PICKET 49,800), where a few channels in a hundred still land and ruin what they land
on far beyond where they open a hull. The root's map closes firing (`close`: station, fire; again
each tick within reach, `in-reach`), and `destroyed` holds for a target out of the fight.

**A fleet action** (`tests/test_battle.py`): Line Flotilla 1 of Task Force 2 (four PAPILION, seven
PHALAENA), aggressive on the root's map, bogeys too, attack-moved from Earth at the Venus Raiders
(ten hostile PHALAENA on guard, a ring 30,000 km out from Venus, `data/scenarios/sol-demo.toml`).

| Venus, 28 October, 72 h | 10 s tick | 30 s (the default) | 60 s | TF-2 (44), 30 s |
|---|---|---|---|---|
| raiders out | 10, within 0.36 h | 10, within 0.38 h | 10, within 0.43 h | 10 (2 destroyed), within 2.13 h |
| ours out | 0 | 0 | 0 | 6 |
| spinal salvo orders (ours) | 169 | 67 | 47 | 60 |
| shots | 3,486 | 1,177 | 668 | 6,710 |
| 72 h flown, battle and all | 4.7 s | 3.4 s | 3.0 s | 7.9 s |
| flown again from a checkpoint | the same shots, the same systems out, the same ships | | | |

Light blinds and burns radiators; the spine takes masts, batteries and drives. With each ship going
on to the next raider at once, the fight is over in under half an hour at any tick: the swing by
tick before (eight raiders for seven of ours at 10 s, seven for nine at 40 s) was the wait to the
block after each kill, while the raiders closed. All eleven take the same raider, the nearest: focus
fire, as the look has it. The raiders' spines are held by her burn, not her reach: holding a guard
ring in Venus's well they burn throughout, their spine off the bow 874 times of 877 (bench_combat,
before this change), and she holds her fire while she burns off it.
The AI at the front edge,
on a day of sol-demo: quiet 15 ms a game hour against 8 without it; TF-3 hunting, 40 against 5.

A pass is dear: half the way at her cruise g is about 367 km/s against GHOST 1 from 27 Gm. Kept
for now; how hard she burns into a pass is to be a setting of her profile's.

**4a, a wreck known by sight** (`astrum/known.py`, its figures `[detection]` in
`data/ships/rules.toml`, est.). A side takes a ship it fights for what it sees of her, as old as her
light; its own map's picture waits on the relay besides, a CAPTAIN goes by what the ships there see.

| Taken for | When | Until |
|---|---|---|
| silenced | she fired, was struck within her own reach, and has not fired for `silent_s` (120 s) | she fires, or `silent_for_s` (30 min) after she was last struck |
| a wreck | struck, then `dark_s` (120 s) with no plume, no ping, no shot and her wings cold | any of them is seen |
| destroyed | a ship of the side within `flash_km` (100,000 km) saw the flash of her end | |

A wreck's wings shed nothing, so she goes as cold as one folded. What it does not know it gets
wrong: one holding her fire after a hit is passed over, one coasting cold and quiet passes for a
wreck, and one silenced before she ever fired is fought on, since she may only be waiting to. Read
off the log, the timeline and the systems' dates, it keeps nothing of its own, so a re-fly sees the
same. `by_sight = false`: every side knows at once, as before, to the shot.

| The Venus Raiders (10), 30 s tick, 72 h, six starts 30 min apart | ours out | raiders out |
|---|---|---|
| LF-1 (11), knowing at once | 0.0 (0 in all) | 9.2 |
| LF-1, by sight | 1.2 (0 to 5) | 9.7 |
| TF-2 (44), knowing at once | 2.8 (0 to 7) | 6.7 |
| TF-2, by sight | 3.5 (1 to 6) | 9.2 |

## After the fight: repair, the tender, salvage, the tug (to come)

What a ship's own crew does is built (damage control, `astrum/systems.py`): what her class says is
repairable comes back in its time; destroyed, and anything of a wreck's, does not. The rest is the
design, from CLASS COCCINELLA MOLLITRIX (first pattern) and TUG AND FUEL (docs/canon):

| | Damaged | Disabled | Destroyed | A wreck |
|---|---|---|---|---|
| Her crew (built) | repaired, or degraded meanwhile | repaired where her class says (ARCVS radiators) | no | no |
| A tender | her ELYTRA swapped, her store taken | her ELYTRA swapped | radiators: new ELYTRA from the tender's stock | heat taken, radiators replaced; the rest to a base |
| Salvage (a tug) | | | | towed to a tender or a base |

**The tender** (COCCINELLA): a *tend* order latches her on top of a ship that is not fighting; the
two fly as one (her drive carries both; the tended ship's dorsal batteries and wings are covered).
While latched: the tended ship's thermal store drains at what the tender radiates (23 GW fully
expanded, grade III), out of the tender's cold stock (76 TJ, est.: lithium at 397 t a TJ); her
radiators out (destroyed or disabled) are swapped for the tender's cold ELYTRA, as many an hour as
she can swap (not yet stated), from her stock (not yet stated). Tending and fighting are exclusive:
a latched ship's batteries hold.

**The tug** (civilian, TAIYOMI drives: ~15.5 t of propellant a km/s against the APD's ~5.77; ~5,000 t
dry, ~1,500 t of fuel, ~100 km/s): a *tow* order takes a ship short of propellant, or a wreck, in
tow, on a tether (long tensile spindles) or pushing from her bow's notches (the skeleton laced
through her). The two fly as one: the tug's thrust on both masses, her drives angled 0 to 30° off
the payload (the thrust along the line, times the cosine).

Open: the tug's class (name, thrust, her drive's exhaust velocity: 100 km/s on 1,500 of 6,500 t
gives ~380 km/s, est.), the tender's swap rate and stock, whether a wreck can be brought back in
the field or only at a base, and what a towed ship's own drive may do.

## Open

The owner's to give (each also in `docs/OPEN-ITEMS.md`, with the answers given):

- Light on her radiators by her angle; crews escaping (with salvage). The est. stations and sizes
  (`data/ships/shapes.toml`) are TEMPORARY; radiators are her class's ([damage.systems.radiator] count).
- What a hit does is her class's (data/ships/README.md, `[damage]`), read by the simulation: her
  hit points and citadel factor; per kind of system, the fluence each state is reached at, how many
  channels take it (hits), whether damaged is out or degraded (her drive at half thrust, a radiator
  shedding its share; a degraded sensor still sweeps at full reach for now: its reach is to come),
  and what her damage control repairs and in how long (her class's repair_s, times her crew's
  repair_k: a rated PHALAENA's battery 30 min, a green crew's 45). ARCVS radiators (liquid lithium,
  fractal copper fins) take eight hits, and their crews bring them back even from disabled.
  Destroyed is not hers to repair, nor anything of a wreck's: salvage and a tender's, to come. A
  silenced ship her side passed over is a target again once her crew has a battery back.
- The wreck rule (blind and no radiators is out) with a heated window counting as blind.
- An attack-move flies one of two profiles. Standing orders (keep station): turn-to-fire, slewing
  onto the target for a shot off the aim without dropping her course (Reckless Ahead: the stack held
  while she burns off it). Ballistic orders (pass on by): her focus
  battery decides. A stack, she keeps the heading and fires it only inside its trim. Anything else,
  she fires that, and falls back to the spine, facing it only when she is not burning. A node says it
  by its actions (spine, hold-heading, turn-to-fire), not its name. Light ignores the bow.
- At a longer battle tick each salvo is its own draw, at the tick's first moment's geometry.
- Between a map's order mid-battle and the front edge, whom she fights holds (its CAPTAIN orders
  struck, decided again at the front): half a second of the clock (30 min at 1 h/s).
- Projectiles: mass, g, burn time, payload, burst radius, seeker; whether point defence sees only
  what the sweep sees.
- How hard she burns into a pass (a profile's setting).
- `wait_s = 600` on the root's lost node is TESTING.

Estimates in the data, to be checked against the canon when it gives them: `size_k` 0.479 (from
TELVM §1.3.4's three sizes), `muzzle_share` 0.25 (gives TORMENTA §4.8's table), `engaged_s`,
`block_s`, `station_share`, `cycle_s` 60 for a battery with no cycle (TEMPORARY).

Ours to build:

- **1c, the ship AI (the OVERSEER) in its own process.** It is at the flight's front edge now, in the sim's
  process, and the run-ahead waits on it.
- Projectiles: a kinetic round as a coasting row, a missile as a row with its own seeker and burn
  (`CombatBook.launch` logs them launched, nothing more).
- A fire order of the map's into the flight's past reads her heading off the timeline, sampled
  every 60 s: up to a minute old.
- The salvo's simplifications: her aim's error drawn afresh each salvo (no walk-in from one to
  the next); her roll unknown, so her silhouette's width is her beam; the light time's lead on
  the relative motion, Galilean; the citadel an ellipse at her centre.
- A ship whose radiators are lit folds her wings and goes onto her store (TORMENTA §6.7.1):
  `Damage.hit` marks radiator-threatening optical dwells (`Systems.mark_lit`), and `Captain.wings`
  folds wings onto the thermal store while room remains (<85% full) and unfolds them once safe or
  exiting combat (without overriding a commander's manual `cold` stealth order).
- `tools/formation_tf2.py` writes over the fleet's callsigns: it needs the owner's names before
  it is run again.

## Slates

1. **Structure, nothing fired:** the combat book; the WeaponEngageOrder; MINERVA (ReadyStances,
   profiles as engagement maps) and the CAPTAIN; the readiness orders, general quarters pinging;
   the four shared profiles; engage drawn red; the combat step, doing nothing. **1c:** the CAPTAIN
   in its own process at the flight's front edge.
2. **The map editable** on Combat profiles; semi-direct and direct control.
3. **Energy weapons:** optics and UREB as events; what a hit does (`destroyed` can then hold).
4. **Projectiles:** kinetic and propelled rows, on-nearby bursts, point defence.
