"""ETA engine: Maps drive time x learned correction + learned dwell, as a Monte Carlo range.

Times are minutes since midnight (local).
"""
import random


def _q(sorted_vals, q):
    return sorted_vals[int(q * (len(sorted_vals) - 1))]


class EtaEngine:
    def __init__(self, maps, history, n_samples=300, seed=7):
        self.maps = maps
        self.history = history
        self.n = n_samples
        self.rng = random.Random(seed)

    def predict(self, now, position, stops, next_idx, at_stop_since=None):
        """Predict arrival at every stop from next_idx on.

        position: current GPS (lat, lng)
        stops: list of dicts with id, latlng
        next_idx: index of the stop the truck is at (if at_stop_since) or driving to
        Returns {stop_id: {"p20","p50","p80"}} in minutes since midnight.
        """
        # One Maps call per remaining leg (in production: only the GPS->next leg needs refreshing
        # every few minutes; stop->stop legs can be cached for ~15 min).
        legs = []
        if at_stop_since is not None:
            origin, first = stops[next_idx]["latlng"], next_idx + 1
        else:
            origin, first = position, next_idx
        hour = now / 60.0
        for j in range(first, len(stops)):
            legs.append((j, self.maps.drive_minutes(origin, stops[j]["latlng"], hour)))
            origin = stops[j]["latlng"]

        arrivals = {stops[j]["id"]: [] for j, _ in legs}
        for _ in range(self.n):
            t = now
            if at_stop_since is not None:
                t += self.history.sample_dwell(stops[next_idx]["id"], self.rng, now - at_stop_since)
            for j, maps_min in legs:
                t += maps_min * self.history.sample_ratio(t / 60.0, self.rng)
                arrivals[stops[j]["id"]].append(t)
                t += self.history.sample_dwell(stops[j]["id"], self.rng)
        out = {}
        for sid, vals in arrivals.items():
            vals.sort()
            out[sid] = {"p20": _q(vals, 0.2), "p50": _q(vals, 0.5), "p80": _q(vals, 0.8)}
        return out


class BaselineEngine:
    """What you'd get from Maps alone: drive time + a flat planned stop time, no learning."""

    FLAT_STOP_MIN = 15.0

    def __init__(self, maps):
        self.maps = maps

    def predict(self, now, position, stops, next_idx, at_stop_since=None):
        t = now
        if at_stop_since is not None:
            t += max(self.FLAT_STOP_MIN - (now - at_stop_since), 0)
            origin, first = stops[next_idx]["latlng"], next_idx + 1
        else:
            origin, first = position, next_idx
        out = {}
        for j in range(first, len(stops)):
            t += self.maps.drive_minutes(origin, stops[j]["latlng"], t / 60.0)
            out[stops[j]["id"]] = {"p50": t}
            t += self.FLAT_STOP_MIN
            origin = stops[j]["latlng"]
        return out
