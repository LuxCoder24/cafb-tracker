# CAFB pantry delivery alerts: prototype (simulated data)

**Live demo:** https://luxcoder24.github.io/cafb-tracker/

Gives pantry volunteers an accurate ~30-minute heads-up before a CAFB truck arrives.
**Everything runs on fake data.** No Wise Systems credentials or Google API key are needed.

## Show the demo
Open `index.html` (or the GitHub Pages site) in a browser (Chrome/Edge/Safari). Press **Play** (60× = one minute of day per second).
The map tiles need internet. Everything else works offline.

- **Operations map:** three simulated trucks. Each pantry shows a smart ETA with a range, the Maps-only ETA for comparison, and when the alert fired.
- **Pantry Hub:** what a pantry coordinator sees. It shows a live ETA for their delivery and lets them add or pause volunteer phone numbers (with opt-in). It also lists the texts that went out.
- **How accurate is it?:** a test on 25 fresh simulated days. It compares the history-aware ETA with Maps-only.
- **How it works:** the pipeline and what's still unconfirmed.

Demo story: Truck 7 hits a crash before Silver Spring, so that pantry gets a delay update. Truck 12 has a long unload at Temple Hills.

## Regenerate
```
python3 simulate.py      # builds history, runs the accuracy test, writes demo/data.js
python3 build_demo.py    # inlines everything into cafb_eta_demo.html (copy it to index.html for Pages)
```
Python 3.9+ and only the standard library are needed.

## Code map
| File | Role | Real-world counterpart |
|---|---|---|
| `eta/wise.py` | Wise API client (login, drivers, reports). Untested. | `api-docs.wisesystems.io` |
| `eta/maps.py` | `MockRoutesClient` (used) and `GoogleRoutesClient` (real call, unused) | Google Routes API `computeRoutes`, TRAFFIC_AWARE |
| `eta/history.py` | Learns per-pantry dwell time and the truck-vs-Maps slowdown by hour | Wise `driver/{id}/report/{date}` history |
| `eta/engine.py` | Monte Carlo ETA (likely time + range) and the Maps-only baseline | n/a |
| `eta/alerts.py` | One heads-up when the optimistic ETA is ≤30 min away, plus an update if it slips 10+ min | SMS provider (e.g. Twilio) |
| `simulate.py` | Fake pantries, fake history, demo day, accuracy test | n/a |

## Known gaps / open questions
- Wise: base URL, webhook event names, rate limits, status codes, and the pantry-to-stop-ID mapping are all unconfirmed.
- The first stop on a route is often less than 30 min from the warehouse, so it can't get a full 30-min warning. Option: send a "truck just left the warehouse" text instead.
- Accuracy numbers come from made-up variability. Real numbers need a few weeks of Wise history.
- Texting needs carrier registration (A2P 10DLC), opt-in records, and STOP handling.
- The alert trigger (optimistic 20th-percentile ETA) is a tunable trade-off between "too early" and "too late".
