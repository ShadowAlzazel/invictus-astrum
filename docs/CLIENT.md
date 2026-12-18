# The client: the next three

A plan for the map's next three items in `docs/ROADMAP.md` ("Pictures and the map"), in the order
they were built: **P4**, then **P3**, then **P1 → P2** (all on 17 December; what was built, and
where it parted from the plan, under each). Each is
checked with `python tools/verify.py` before it is committed, and the browser seen through
`python serve.py --dev` (as a guest for P4: `serve.py` without `--dev`, the preview on).

Measured 17 December (container, `tools/bench_tactical.py`, sol-demo at 10 min/s, 60 pictures a
second): a frame 4.0 ms (p99 5.0), of which the picture off the timeline 0.5 ms and the ships'
columns 0.6 ms; the rest (placement, bodies, encoding, JSON) about 2.9 ms. A picture 155 KiB first,
37 KiB after. In a delta picture of sol-demo before any order, the ships are 15 of 28 KiB and the
contacts 9 KiB, sent whole every picture.

## P4. A guest sees no order buttons (S, ~30 lines)

The server already refuses every order of a guest (`app.no_guest`, 403) and the keys say so
(`App.svelte`, the guest's keydown). The panel still draws what a guest cannot use.

1. `InfoPanel.svelte` gets `export let readOnly = false`; `App.svelte` passes `readOnly={guest}`.
2. Under `{#if !readOnly}`: Stop, Decelerate, Run cold / Spread wings, Ping / Go quiet, take station
   / go free, the stance and profile choice, withdraw, dismiss an old track. The telegraph is drawn
   as its figure (`g` and cruise), not a slider.
3. What stays: everything that only looks (watch her sensors, the relay, focus, pick, the folds).
4. `startOrder` returns at once for a guest, so no mouse path opens the order tool either (the keys
   already stop there).
5. Checked: `tests/test_lobby.py::test_a_guest_looks_at_the_preview_and_gives_nothing` stays green
   (the server's refusal); the browser as a guest, one cropped screenshot of the panel on one of
   ours and on a track.

Built (`dd1226d`): `readOnly` on the panel, every control in the list above hidden, the stance and
profile choices disabled, `startOrder` refusing a guest. Parted from the plan: the telegraph is
hidden, not drawn as a figure, since the order's line already says `at 0.30 g`. Not yet seen in the
browser with a ship selected: the preview's ships orbit at 300× and a guest cannot pause, so a
click did not land on one; the map builds, and the server's refusal is the test above.

## P3. The map's clustering on a grid (S, ~25 lines)

`Overlay.svelte` `clusters()` joins marks nearer than `r` px by a flood fill that scans every mark
for each mark taken: n² a frame, run per formation (`fold`), per side and for loose tracks. At
236 contacts it is small; at thousands it is the frame.

1. Bucket the marks by `floor(x / r), floor(y / r)` in a `Map`; a mark's neighbours are the 3 × 3
   cells around it. Same groups, the same order of marks within a group (the flood fill keeps its
   queue), so what is drawn does not move.
2. `height()` and `leaves()` are walked again for every `fold`; kept in one `Map` a frame if the
   measure says they matter, not before.
3. A node test (`web/tests/clusters.test.mjs`): the grid's groups equal the old flood fill's on
   random marks (a thousand, several radii), and on marks exactly `r` apart. `clusters` moves to
   `lib/clusters.js` so node can import it.
4. Measured: a frame's overlay time at sol-demo and at a fleet of 2,000 marks (made in the test),
   before and after.

Built (`c405349`): `lib/clusters.js`, its node test against every pair compared (1,000 marks, four
radii, with and without a rule keeping marks apart, marks exactly r apart). 3,000 marks at r 24 px:
300 → 7 ms. `height()` and `leaves()` left as they were: nothing measured them dear.

## P1 → P2. The encoder, then binary pictures (M + M)

**Built: P1 and P2 as one.** The JSON picture is unchanged, for the tools and tests. A request
with `binary: true` (the map's, always) is answered by `encode.pack`: a JSON head (everything else,
as before), then the contacts' places (`float64`, km) and each ship figure of `encode.FIGURES` as
two columns, the changed rows (`int32`) and their values (`float32`, read back to six figures, as
the JSON sends them). The ships' and contacts' ids come only when they change; the map keeps the
last (`StateStream.ids`) and hands them to the adjutant's worker with each picture. Checked by
`tests/test_wire.py`: twelve frames, an order and a change of view among them, each binary frame
read in node is its JSON frame, value for value.

| sol-demo, four orders, 240 frames | JSON | binary |
|---|---|---|
| a picture after the first | 26.3 KiB | 14.5 KiB |
| the first (everything) | 86.8 KiB | 61.9 KiB |
| the server's frame | 4.01 ms | 3.75 ms |
| the browser's read (node) | 0.12 ms | 0.17–0.23 ms |

The browser reads a binary picture a little slower than `JSON.parse` (the six-figure rounding),
0.1 ms more a picture, 6 ms a second at 60. Undo: drop `binary: true` in `StateStream` (api.js);
the server answers JSON again. What P1 named and was left, done 18 December: her heading (`dir`) and how her order stands
(`goal.g`, `eta_s`, `range_km`, `closing_kms`, `aim_km` in `float64`, `eta_flown` as a byte) are
columns too, so a steady picture's ships carry no dict at all; a row is a dict only when her flags,
mode or order changed. The same run, before and after:

| sol-demo, four orders, binary | before | after |
|---|---|---|
| a picture after the first | 14.5 KiB (15.9 in a second run) | 13.0 KiB (14.4) |
| the encoder a frame | 0.40 ms | 0.35 ms |
| the server's frame | 2.57 ms | 2.47 ms |

A heading is all or nothing: one unknown part and the map is sent none (`null`), as in JSON.

**P1, the encoder, the rest (the plan).** Before any change, split the 2.9 ms by part (placement,
`side.place`, bodies, `ShipEncoder.encode`, `json.dumps`) in `bench_tactical.py`, as its own rows;
the rest is chosen from those figures.

1. `ShipEncoder.encode` builds a dict per changed row in Python. Columns that changed go out as
   columns: `{ids: [...], mass_t: [...], ...}` over only the changed rows, made with numpy
   indexing, not per-row dicts. The browser's `state.ships` is filled from that in one loop
   (`StateStream` in `lib/api.js`), so nothing downstream changes.
2. The contacts (9 KiB of a 28 KiB delta) get the same treatment as the ships: sent when changed,
   per connection, through the encoder's `prev`.
3. The same answers: a test that a stream of column deltas, applied in order, gives the same
   `state.ships` as full pictures at each moment (Python side: decode as the browser does).

**P2, binary pictures.** Only once P1's columns are in place (they are what goes binary).

1. A picture becomes two parts in one websocket message: a short JSON head (time, clock, the
   column names, dtypes and lengths) and one `ArrayBuffer` of the columns end to end (`float32`
   for figures shown to six significant figures, `float64` for positions in km, `uint8` for the
   flags, `int32` for ids by index). `send_bytes` in `app.py`; `binaryType = 'arraybuffer'` and
   `Float32Array` views in the browser, no parse.
2. JSON stays for the tools and the tests (`SimHost.frame` as now); the map's `/ws` request asks for
   binary by a field, so an old tab still works.
3. Measured: bytes a picture (first and after), a frame's server ms, the browser's decode ms at
   60 a second, sol-demo and 2,000 ships.
4. A figure's precision is a decision to state: `float32` keeps about seven digits, more than the
   six the map is sent now; positions stay `float64` (a km at 5 AU needs nine).

## Checks for the client, from the factory guide

What was taken now (17 December, `tools/verify.py`): one command for done, the data, the map's
build and the tests in order, stopping at the first failure, `RESULT: PASS` or `FAIL`; `--quick`
leaves out the battles (tests marked `slow`). Each step was broken on purpose and seen to fail (a
class file that does not parse, a Svelte file that does not compile, a node test that throws).

Left for the owner to choose, each its own task:

| | What | Why not now |
|---|---|---|
| A browser smoke test | Headless Chromium opens `serve.py --dev`, fails on console errors, 404s or a blank map | A new dependency (Playwright) for the owner's machine |
| A pre-commit hook | `tools/verify.py --quick` before each commit (`git config core.hooksPath tools/hooks`) | Every commit then waits ~30 s; the owner's call |
| CI | GitHub Actions running `tools/verify.py` on every push to `main` | Numba and node in CI, a few minutes a push |
| Bundle size | The map's build is one 500 kB+ chunk (vite warns); a budget that fails | Splitting three.js out first |
