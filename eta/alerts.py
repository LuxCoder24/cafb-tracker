"""Alert policy: one heads-up per pantry ~30 min out, plus a correction if the ETA slips.

Fires on the *optimistic* (p20) ETA so volunteers rarely get less warning than promised.
"""


class AlertManager:
    def __init__(self, lead_min=30.0, slip_min=10.0, key="p20"):
        self.lead = lead_min
        self.slip = slip_min
        self.key = key
        self.sent = {}  # stop_id -> {"time", "promised"}
        self.events = []

    def update(self, now, predictions, stop_names):
        new = []
        for sid, p in predictions.items():
            trigger_eta = p.get(self.key, p["p50"])
            told = p["p50"]
            if sid not in self.sent:
                if trigger_eta - now <= self.lead:
                    self.sent[sid] = {"time": now, "promised": told}
                    new.append({"type": "heads_up", "stop_id": sid, "time": now, "eta": told,
                                "range": [p.get("p20", told), p.get("p80", told)],
                                "text": f"CAFB truck for {stop_names[sid]} is about "
                                        f"{max(round(told - now), 1)} min away (ETA {fmt(told)})."})
            elif told - self.sent[sid]["promised"] >= self.slip and told - now > 10:
                self.sent[sid]["promised"] = told
                new.append({"type": "delay", "stop_id": sid, "time": now, "eta": told,
                            "text": f"Update: CAFB truck for {stop_names[sid]} is running late, "
                                    f"now expected around {fmt(told)}."})
        self.events.extend(new)
        return new


def fmt(minutes):
    h, m = divmod(int(round(minutes)), 60)
    suffix = "AM" if h < 12 else "PM"
    return f"{(h - 1) % 12 + 1}:{m:02d} {suffix}"
