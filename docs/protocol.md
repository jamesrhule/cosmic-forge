# The visualizer's protocol

How a run's timeline gets from the engine to a page. The shapes are in [schema_reference.md](schema_reference.md), what the numbers mean in
[accuracy_contract.md](accuracy_contract.md). `backend/tests/viz/test_viz_docs.py` holds this page to the code: its routes, message types and
numbers.

## Routes

| Route                                                                  | What it gives                                                                                    |
| ---------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------ |
| `GET /api/qcompass/domains/{domain}/runs/{run_id}/visualization`       | The baked timeline as JSON frames; without one, `status: "not-baked"` and the reason             |
| `GET /api/qcompass/domains/{domain}/runs/{run_id}/visualization/store` | The same as a Zarr v3 store in one zip, which the page reads                                     |
| `WS /ws/qcompass/domains/{domain}/runs/{run_id}/visualization`         | The stream described below                                                                       |
| `GET /api/runs/compare`                                                | `?ids=A,B`: two cosmology runs, their numbers and which frame of B stands beside each frame of A |
| `GET /api/detector_sensitivity`                                        | The published detector curves there are, with source and conventions                             |
| `GET /api/detector_sensitivity/{detector}.csv`                         | One of them                                                                                      |

Each needs the `read` scope, and shows a caller only the runs of its own tenant: another tenant's run is 404, and the WebSocket closes with 1008.

## Signing in on a WebSocket

A browser can't set headers on a WebSocket. It offers subprotocols instead, and the server answers with the first of them only:

```
Sec-WebSocket-Protocol: qcompass.v1, qcompass.bearer.<token>, qcompass.tenant.<tenant>
```

A client that can set headers sends `Authorization` and `X-QCompass-Tenant` as on every other route; they win over the subprotocols. The token
is in no URL.

## Messages

Every message from the server is one binary frame: msgpack, or JSON in UTF-8 (it then starts with `{`).

```
{"type": …, "seq": …, "tau": …, "payload": {…}}
```

| `type`   | When                                                      | `payload`                                                                                                                                                                  |
| -------- | --------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `header` | First, and again when more is known                       | What the JSON route gives, without the frames. `status` is `not-baked` (nothing yet; `detail` says why), `live` (frames of a run that is being computed follow) or `baked` |
| `frame`  | Any number of times                                       | One frame, as the domain's schema has it                                                                                                                                   |
| `stats`  | At most once a second, when this viewer has missed frames | `frames_sent` and `frames_dropped` over the connection                                                                                                                     |
| `end`    | Last                                                      | `status` and `detail` of the timeline as it is now, and the same two counts                                                                                                |
| `error`  | Instead of `end`, when the stream was cut                 | `message`; the client may connect again                                                                                                                                    |

A `frame` of a run that is being computed also has `frame`, its place in the timeline, and `at`, the worker's clock in Unix seconds when it
was computed. `seq` counts everything one attempt at the run sends, from 1 and without gaps.

A run that only waits for a worker is followed as long as every other stream of the API (`QCOMPASS_STREAM_IDLE_SECONDS`), then the stream ends with
`error` and the client connects again.

After `end` the server leaves the socket open for the client to close, for 30 seconds.

## A run that is being computed

A UCGLE-F1 run spends most of its time in M4, after its modes are solved. It sends:

1. when M3 is done: a `header` with the timeline's manifest and all its frames, with the couplings and the expansion. `refusals.eta_B` says that
   M4 and M5 are still at work;
2. while the export integrates the modes along τ: each frame of M3's window again, now with its modes, as soon as all of them have reached it;
3. when the run is over: a new `header`, and the frames that gained the spectrum, the anomaly's integrand or a published lepton number.

A later message of a place replaces the earlier one. Whoever keeps the newest of each place holds the baked timeline at the end, number for
number. Until then the modes are provisional: the export compares their end point with the run's own and publishes nothing that differs.

**What "live" is not.** It is not a view into each step of a solver. The modes are M3's equation integrated once more, with the run's own grid and
tolerances, because M3 keeps only their end point; a `fast` run's come within a second. The other domains' kernels say nothing until they are
done: their stream waits, then replays the frames that were baked.

## Nobody waits for a viewer

- **In the run.** The job's process hands its messages to a thread of its own, which keeps the newest of each place. A slow database makes
  frames skip, never the run wait. If anything in the live view fails, the run is computed, stored and baked all the same.
- **In the database.** `public.viz_live_frames` has one row per place, so a run never has more rows than its timeline has frames, plus two. They go
  when the timeline is baked, when another attempt starts, and an hour after they were written at the latest. The table is not logged.
- **In the API.** One reader per run looks for new rows every 0.025 s, however many watch. It keeps at most 512 messages, one copy for all
  viewers, and each viewer is a place in that list. A viewer that comes back late finds the newest message of each place; what was replaced or
  fell out in between was dropped for it, and the gaps in `seq` say how many.
- **On the way to the page.** A socket holds megabytes before a send waits, and a browser any amount, so the page says what it has read, as text:

  ```
  {"type": "read", "frames": 96}
  ```

  `frames` counts over the connection. The server keeps at most 128 frames on their way to a viewer that reports (more
  only while the first burst is under way and it has not reported yet). One that never reports is sent
  everything as fast as its socket takes it.

- **A socket nobody drains,** as of a laptop that fell asleep, is given up after 60 seconds in which it took nothing, whether its run is being
  computed or was baked long ago.
- **In the page.** What it has not read yet is bounded too (512 frames), and it draws at a rate that leaves its thread free.

## What a timeline may cost

A timeline is made after its run is over, so the tenant's plan does not count the work, and the API unpacks it for every request. Both have a
bound that no input of a run moves:

- **Time.** A job has 120 seconds for the export once the run is completed, and as many for the bake. Then it is stopped, the run stays as it is, and
  `detail` says so. The exports are written to stay far below: an OTOC run of any length is drawn at 128 times, the sparse solvers stop after
  500 restarts, a Monte Carlo history is one pass over the draws, and a molecule's FCI is run again up to ten orbitals.
- **Size.** A store holds at most 8 MiB unpacked. The worker bakes no larger one and the API opens none; a run whose timeline would be larger gets the
  reason. The largest known ones have 1.4 MB (a spectrum of 1,024 levels in 64 frames) and 0.2 MB (a cosmology run).
- **`max_frames`.** Only the frames asked for are unpacked into objects.

`GET /metrics` counts `qcompass_viz_frames_sent_total` and `qcompass_viz_frames_dropped_total` per domain.

## Two runs side by side

`GET /api/runs/compare?ids=A,B` pairs the frames in Python (`cosmic_forge_viz.alignment`), and the page looks them up:

- `by_phase`: the start and the end of every phase both runs have stand beside one another, and in between the same fraction of the phase has
  passed on the axis. A phase only one run has counts as part of the one before it.
- `by_axis`: the same value on the axis, null where B has none.

Both name a frame B has. Nothing is interpolated.
