# Open items

What waits on the owner's answer, and what has been answered. An item leaves "Waiting" for
"Answered" with its date and the answer, in the same commit as whatever the answer changes.
Ours to build is in `docs/ROADMAP.md`, each item with the answers it waits on.

## Waiting on the owner

| # | Question | As it is today | Where |
|---|---|---|---|
| 1 | **The spine against light.** Light blinds (dazzle, a heated window, both while held) and burns radiators; a mount is lost only to a cracked window (~234 km) or the spine. With each ship going on to the next target at once, LF-1 takes all ten raiders and loses none to four of eleven; TF-2 two to five of 44 (six starts; the dial: COMBAT.md, 3b). Is that the balance wanted? | The wreck rule (blind and no radiators is out) stands. | `astrum/damage.py`, COMBAT.md (the Venus action) |
| 4 | **Salvage, the tender, the tug** (COMBAT.md, After the fight). The tug's class (name, thrust, TAIYOMI's exhaust velocity: ~380 km/s est. from 100 km/s on 1,500 of 6,500 t); the tender's swap rate and ELYTRA stock; a wreck brought back in the field, or only at a base; what a towed ship's own drive may do. | Her crew repairs what her class says; destroyed, and a wreck's, stays out. COCCINELLA's figures in her class file, the blanks hers. | COMBAT.md, data/ships/classes/coccinella.toml, docs/canon/TUG_AND_FUEL.md |
| 5 | **The drive's tiers at her rear.** She tanks more there. | Damaged 25, disabled 82.7, destroyed 165.4 MJ/m² (est., twice a hull's). | `data/ships/rules.toml` [damage.systems] |
| 6 | **How hard she burns into a pass,** as a profile's setting ("the pass is expensive", 24 October). | Half the way at her cruise g. | `data/profiles.toml`, COMBAT.md |
| 7 | **The lost node's wait.** | `wait_s = 600`, TESTING (root and Ballistic orders). | `data/profiles.toml` |
| 8 | **Projectiles' figures.** Mass, g, burn time, payload, burst radius, seeker; whether point defence sees only what the sweep sees. | Launched and logged, not flown. | COMBAT.md, ROADMAP C2 |
| 9 | **A battery with no cycle in its data.** | `cycle_s = 60`, TEMPORARY. | `data/minerva.toml` |
| 10 | **The heat figures.** What a ship sheds with her wings folded; how fast her store empties spread. | `cold_share = 0.01`, `recover = 4`, TEMPORARY. | `data/ships/rules.toml` |
| 11 | **Old Forest and SALTICIDAE figures** not yet stated: aim (YGGDRASIL, HOLZWEIBER, DRYAD), quiet load (those and SALTICIDAE), whether a DRYAD has wings. | Marked `est`, TEMPORARY, each with a note. | `data/ships/classes/` |
| 12 | **The salvo's estimates,** to check against the canon when it gives them. | `size_k` 0.479 (TELVM §1.3.4's three sizes), `muzzle_share` 0.25 (gives TORMENTA §4.8's table), `station_share` 0.9. | `data/ships/rules.toml` [salvo], `data/minerva.toml` |
| 13 | **TF-2's callsigns.** `tools/formation_tf2.py` writes over them. | Not to be run again before the owner's names are in. | `tools/formation_tf2.py` |
| 14 | **A SimLogBook.** The level's warp, battle tick and combat changes kept as the orders are, so a flight flown again from a checkpoint before a change flies it as it was (combat likely locked once a level runs). | Each is the clock's as it stands; a re-fly reads it as it is now. | `astrum/level.py`, `astrum/simhost.py` |
| 15 | **Formation spacing.** The presets' distance between neighbours. | 1,000 km, est. (TEMPORARY): tight enough that every spine bears on one target (an envelope is 1,550 to 3,600 km). LF-1 at Half, line abreast: 0–7 of ours out or silenced in 8 runs (as they stand: 2–9). | `data/formations.toml` spacing_km |

## Answered

| Date | Question | Answer |
|---|---|---|
| 2 January | The damage figures (was item 3). | Hit points 15,000 / 5,000 / 3,000 / 2,000 MJ, citadel 2x. A citadel hit takes the people in its streak (strength 1.0 at first; then "crew should be much more important, but the numbers should not be that skewed": 0.04, about half of all losses; then line ships 0.02, as bigger ships are tougher, and her MINERVA half of her crew's worth, at the core of the citadel in her own soup, reached a third as often, est.; strength doubled for that, line 0.04, others 0.08, to be confirmed), over 30 minutes; out at half. Surrender at 60 / 75 / 85 / 95% out, exceptional never: she stops firing and is left alone but for a destroy order. Detection 1.25 / 1 / 0.9 / 0.8 / 0.7. Electronics: aim a quarter worse for 60 s. All in `data/ships/battle.toml`. Crews escaping wait for salvage. |
| 2 January | Where a hit lands (was item 2). | Basic shapes from each class's layout; stations the canon does not give are estimated, for the owner to correct; the Incapacitator keeps four times on drives; all of it easy to tweak: `data/ships/shapes.toml`, seen with `tools/where_hits.py`. Crew and prompt upset go with C8. |
| 29 October | One flotilla's fight swung on a disarmed target (`tools/bench_swing.py`: the whole flotilla on a raider silenced but not out). | A disarmed target is left and goes on her side's non-targets (the OVERSEER's); conditions disarmed, disabled and destroyed (Pursuit and Search and Destroy keep on till destroyed); answer-fire: one engaging her nearer than her target becomes it; pick spread: one ship to a target before two. LF-1 at Half, 8 runs: 0–3 of ours out (was 11 in 7 of 8). |
| 29 October | TF-2 at full g lost every ship: her spines were off the bow under burn, held. | Standing orders turn to fire (`turn-to-fire`: the drive cut for the shot, burning on the next tick); the old map kept as Reckless Ahead. |
| 28 October | A dazzled sensor. | An aim debuff for now: her aim a quarter worse while light is held on a sensor of hers (`dazzle_aim` 1.25, TORMENTA §6.7.4); her side's picture still holds the target. Light blinds, it no longer de-masts. |
| 28 October | Hold fire's readiness: the data had III, the 25 October note said I. | III (the note was a typo). The data stands. |
| 28 October | The battle tick by default. | 30 s, among 10, 30, 60, 300, 600 (`data/minerva.toml`). |
| 28 October | Does a map burn over a go-to clear it? | Yes: clearer to the player (`3103c80`). |
| 27 October | Merged salvos at longer ticks: one draw or many? | A tick's cycles at once, each salvo its own draw; canon figures are bases, as close as can be. |
| 27 October | Damage. | By system, in lists by state: OPERATIONAL, then DAMAGED, DISABLED, DESTROYED; only what is operational is read. |
| 25 October | Stance against profile. | One automaton, MINERVA: ReadyStances are its entry and exit, the profile its engagement; the CAPTAIN runs it. Hold ground the default; TF-2 on return fire. |
