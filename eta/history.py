"""Historical model: learns dwell time per stop and how real drive times compare to Maps.

In production the input comes from Wise's GET /driver/{id}/report/{date} (actual arrival /
departure per stop) joined with what Maps predicted for each leg at the time.
"""
import random
import statistics
from collections import defaultdict


class HistoryModel:
    MIN_STOP_SAMPLES = 5  # below this, fall back to all-stops dwell distribution

    def __init__(self):
        self.dwell = defaultdict(list)        # stop_id -> [minutes]
        self.all_dwell = []
        self.ratio_by_hour = defaultdict(list)  # hour -> [actual / maps]
        self.all_ratio = []
        self.route_total = defaultdict(list)   # route_id -> [minutes start->last departure]

    def fit(self, records, route_totals=None):
        """records: dicts with stop_id, dwell_min, maps_drive_min, actual_drive_min, depart_hour."""
        for r in records:
            self.dwell[r["stop_id"]].append(r["dwell_min"])
            self.all_dwell.append(r["dwell_min"])
            ratio = r["actual_drive_min"] / max(r["maps_drive_min"], 1.0)
            self.ratio_by_hour[int(r["depart_hour"])].append(ratio)
            self.all_ratio.append(ratio)
        for route_id, total in (route_totals or []):
            self.route_total[route_id].append(total)
        return self

    # --- sampling (used by the Monte Carlo ETA) ---
    def _dwell_pool(self, stop_id):
        s = self.dwell.get(stop_id, [])
        return s if len(s) >= self.MIN_STOP_SAMPLES else self.all_dwell

    def sample_dwell(self, stop_id, rng, already_min=0.0):
        """Remaining dwell, given the truck has already been at the stop `already_min` minutes."""
        pool = [d for d in self._dwell_pool(stop_id) if d > already_min]
        if not pool:
            return 3.0  # overstaying every past visit: assume it's about to leave
        return rng.choice(pool) - already_min

    def sample_ratio(self, hour, rng):
        pool = self.ratio_by_hour.get(int(hour)) or self.all_ratio
        return rng.choice(pool)

    # --- summaries for the demo ---
    def stop_summary(self, stop_id):
        s = sorted(self._dwell_pool(stop_id))
        return {
            "samples": len(self.dwell.get(stop_id, [])),
            "median_dwell": round(statistics.median(s), 1),
            "p80_dwell": round(s[int(0.8 * (len(s) - 1))], 1),
        }

    def ratio_summary(self):
        return {h: round(statistics.median(v), 2) for h, v in sorted(self.ratio_by_hour.items())}

    def route_summary(self, route_id):
        v = self.route_total.get(route_id)
        return round(statistics.median(v), 0) if v else None
