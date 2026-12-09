"""Generate simulated CAFB routes + history, replay a delivery day, and export demo data.

Everything here is FAKE: pantry names, locations, dwell times and traffic are invented so the
pipeline can be shown end to end without Wise credentials or a Google API key.

    python3 simulate.py            # writes demo/data.js and prints accuracy stats
"""
import json
import math
import os
import random
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from eta.alerts import AlertManager, fmt
from eta.engine import BaselineEngine, EtaEngine
from eta.geo import haversine_km, interpolate
from eta.history import HistoryModel
from eta.maps import MockRoutesClient

HERE = os.path.dirname(os.path.abspath(__file__))
WAREHOUSE = {"id": "WH", "name": "CAFB warehouse (NE DC)", "latlng": (38.9213, -76.9934)}
START_MIN = 7 * 60  # trucks leave 7:00 AM

# Fictional pantries placed in real neighborhoods. median_dwell is the hidden "truth" the model must learn.
ROUTES = {
    "R1": {"driver": "Truck 12", "color": "#257de0", "stops": [
        ("P101", "Anacostia Community Pantry", (38.8623, -76.9853), 18),
        ("P102", "Congress Heights Food Share", (38.8437, -76.9969), 26),
        ("P103", "Oxon Hill Family Pantry", (38.8034, -76.9897), 14),
        ("P104", "Temple Hills Church Pantry", (38.8140, -76.9450), 35),
        ("P105", "Suitland Neighbors Pantry", (38.8487, -76.9239), 20),
        ("P106", "Capitol Heights Pantry", (38.8851, -76.9158), 16)]},
    "R2": {"driver": "Truck 7", "color": "#f47230", "stops": [
        ("P201", "Columbia Heights Pantry", (38.9283, -77.0323), 22),
        ("P202", "Petworth Community Table", (38.9415, -77.0246), 15),
        ("P203", "Takoma Park Food Closet", (38.9779, -77.0075), 30),
        ("P204", "Silver Spring Pantry", (38.9907, -77.0261), 19),
        ("P205", "Wheaton Family Pantry", (39.0398, -77.0552), 24),
        ("P206", "Langley Park Pantry", (38.9884, -76.9817), 28)]},
    "R3": {"driver": "Truck 3", "color": "#00b894", "stops": [
        ("P301", "Arlington Mutual Aid Pantry", (38.8816, -77.0910), 17),
        ("P302", "Columbia Pike Pantry", (38.8620, -77.0870), 21),
        ("P303", "Bailey's Crossroads Pantry", (38.8504, -77.1291), 33),
        ("P304", "Alexandria West End Pantry", (38.8190, -77.1290), 15),
        ("P305", "Del Ray Community Pantry", (38.8268, -77.0592), 20),
        ("P306", "Huntington Pantry", (38.7929, -77.0747), 25)]},
}

TRUCK_FACTOR = 1.17  # box trucks + parking are slower than Maps' car estimate (hidden truth)


def stop_list(route):
    return [{"id": s[0], "name": s[1], "latlng": s[2], "true_dwell": s[3]} for s in route["stops"]]


def true_dwell(stop, rng):
    return stop["true_dwell"] * math.exp(rng.gauss(0, 0.30))


def true_drive(maps_min, rng, incident=0.0):
    extra = rng.uniform(8, 22) if rng.random() < 0.05 else 0.0
    return maps_min * TRUCK_FACTOR * math.exp(rng.gauss(0, 0.12)) + extra + incident


def simulate_day(route, maps, rng, incidents=None):
    """Return the ground-truth timeline: list of legs with depart/arrive/leave times."""
    incidents = incidents or {}
    t, pos, legs = START_MIN, WAREHOUSE["latlng"], []
    for s in stop_list(route):
        maps_min = maps.drive_minutes(pos, s["latlng"], t / 60.0)
        drive = true_drive(maps_min, rng, incidents.get(("drive", s["id"]), 0.0))
        arrive = t + drive
        dwell = true_dwell(s, rng) + incidents.get(("dwell", s["id"]), 0.0)
        legs.append({"stop": s, "from": pos, "depart": t, "arrive": arrive, "leave": arrive + dwell,
                     "maps_min": maps_min, "drive": drive, "dwell": dwell})
        t, pos = arrive + dwell, s["latlng"]
    return legs


def build_history(maps, days=60, seed=1):
    rng = random.Random(seed)
    records, totals = [], []
    for _ in range(days):
        for rid, route in ROUTES.items():
            legs = simulate_day(route, maps, rng)
            for lg in legs:
                records.append({"stop_id": lg["stop"]["id"], "dwell_min": lg["dwell"],
                                "maps_drive_min": lg["maps_min"], "actual_drive_min": lg["drive"],
                                "depart_hour": lg["depart"] / 60.0})
            totals.append((rid, legs[-1]["leave"] - START_MIN))
    return HistoryModel().fit(records, totals)


def truck_state(legs, now):
    """Where is the truck at `now`? Returns (position, next_idx, at_stop_since, done)."""
    for i, lg in enumerate(legs):
        if now < lg["arrive"]:
            frac = (now - lg["depart"]) / max(lg["arrive"] - lg["depart"], 1e-6)
            return interpolate(lg["from"], lg["stop"]["latlng"], frac), i, None, False
        if now < lg["leave"]:
            return lg["stop"]["latlng"], i, lg["arrive"], False
    return legs[-1]["stop"]["latlng"], len(legs), None, True


def run_day(route, legs, engine, baseline, step=2, record=False, errs=None):
    stops = stop_list(route)
    names = {s["id"]: s["name"] for s in stops}
    alerts, base_alerts = AlertManager(), AlertManager(key="p50")
    frames, now = [], START_MIN
    end = legs[-1]["leave"] + 5
    while now <= end:
        pos, idx, since, done = truck_state(legs, now)
        pred = base = {}
        if not done:
            pred = engine.predict(now, pos, stops, idx, since)
            base = baseline.predict(now, pos, stops, idx, since)
            alerts.update(now, pred, names)
            base_alerts.update(now, base, names)
            if errs is not None:  # ETA error when the pantry is 20-60 min away (the window that matters)
                for lg in legs:
                    sid, togo = lg["stop"]["id"], lg["arrive"] - now
                    if 20 <= togo <= 60 and sid in pred:
                        errs["blended"].append(abs(pred[sid]["p50"] - lg["arrive"]))
                        errs["baseline"].append(abs(base[sid]["p50"] - lg["arrive"]))
        if record:
            frames.append({"t": round(now, 1), "pos": [round(pos[0], 5), round(pos[1], 5)],
                           "status": "done" if done else ("at_stop" if since else "driving"),
                           "idx": idx,
                           "pred": {k: [round(v["p20"], 1), round(v["p50"], 1), round(v["p80"], 1)]
                                    for k, v in pred.items()},
                           "base": {k: round(v["p50"], 1) for k, v in base.items()}})
        now += step
    return frames, alerts, base_alerts


def lead_times(legs, mgr):
    arrive = {lg["stop"]["id"]: lg["arrive"] for lg in legs}
    return [arrive[e["stop_id"]] - e["time"] for e in mgr.events if e["type"] == "heads_up"]


def summarize(leads):
    leads = sorted(leads)
    ok = sum(1 for x in leads if 25 <= x <= 40)
    late = sum(1 for x in leads if x < 25)
    early = sum(1 for x in leads if x > 45)
    return {"n": len(leads), "median": round(statistics.median(leads), 1),
            "p10": round(leads[int(0.1 * (len(leads) - 1))], 1),
            "p90": round(leads[int(0.9 * (len(leads) - 1))], 1),
            "pct_25_40": round(100 * ok / len(leads)), "pct_under_25": round(100 * late / len(leads)),
            "pct_over_45": round(100 * early / len(leads)),
            "values": [round(x, 1) for x in leads]}


def window(planned_min):
    """CAFB-style 2-hour delivery window around the planned arrival (start on the half hour)."""
    start = max(START_MIN, math.floor((planned_min - 30) / 30) * 30)
    return fmt(start) + " – " + fmt(start + 120)


def main():
    maps = MockRoutesClient()
    history = build_history(maps)
    engine = EtaEngine(maps, history, n_samples=200)
    baseline = BaselineEngine(maps)

    # Accuracy test on 25 fresh simulated days (not part of history).
    rng = random.Random(99)
    smart, base = [], []
    errs = {"blended": [], "baseline": []}
    for _ in range(25):
        for route in ROUTES.values():
            legs = simulate_day(route, maps, rng)
            _, a, b = run_day(route, legs, engine, baseline, step=2, errs=errs)
            smart += lead_times(legs, a)
            base += lead_times(legs, b)
    acc = {"blended": summarize(smart), "baseline": summarize(base)}
    for k in acc:
        e = sorted(errs[k])
        acc[k]["eta_mae"] = round(statistics.mean(e), 1)
        acc[k]["eta_p90_err"] = round(e[int(0.9 * (len(e) - 1))], 1)

    # The demo day: R2 hits a crash on one leg, R1 has a slow unload at Temple Hills.
    rng = random.Random(2026)
    incidents = {"R1": {("dwell", "P104"): 25.0}, "R2": {("drive", "P204"): 22.0}, "R3": {}}
    demo = {"routes": [], "warehouse": {"name": WAREHOUSE["name"], "latlng": WAREHOUSE["latlng"]},
            "accuracy": acc, "ratio_by_hour": history.ratio_summary(),
            "scenario": "Simulated weekday. Truck 7 hits a crash before Silver Spring; "
                        "Truck 12 has a long unload at Temple Hills."}
    for rid, route in ROUTES.items():
        legs = simulate_day(route, maps, rng, incidents[rid])
        frames, a, b = run_day(route, legs, engine, baseline, step=1, record=True)
        planned = baseline.predict(START_MIN, WAREHOUSE["latlng"], stop_list(route), 0)
        demo["routes"].append({
            "id": rid, "driver": route["driver"], "color": route["color"],
            "typical_minutes": history.route_summary(rid),
            "stops": [dict(id=s["id"], name=s["name"], latlng=s["latlng"], **history.stop_summary(s["id"]),
                           window=window(planned[s["id"]]["p50"]),
                           planned=round(planned[s["id"]]["p50"], 1),
                           actual_arrive=round(lg["arrive"], 1), actual_leave=round(lg["leave"], 1))
                      for s, lg in zip(stop_list(route), legs)],
            "frames": frames,
            "alerts": a.events,
            "baseline_alerts": b.events,
        })
    os.makedirs(os.path.join(HERE, "demo"), exist_ok=True)
    with open(os.path.join(HERE, "demo", "data.js"), "w") as f:
        f.write("window.SIM = " + json.dumps(demo, separators=(",", ":")) + ";\n")

    print("Learned drive-time correction by hour (actual / Maps):", history.ratio_summary())
    for k, v in acc.items():
        print(f"{k:9s} alerts={v['n']} median lead={v['median']} min  p10={v['p10']}  p90={v['p90']}  "
              f"in 25-40: {v['pct_25_40']}%  <25: {v['pct_under_25']}%  >45: {v['pct_over_45']}%  "
              f"ETA error 20-60 min out: avg {v['eta_mae']} min, p90 {v['eta_p90_err']} min")
    print("Demo data written to demo/data.js")


if __name__ == "__main__":
    main()
