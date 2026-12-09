"""Wise Systems adapter.

Endpoints below are from https://api-docs.wisesystems.io/ (checked 2026-12-08). Credentials come
from CAFB's Wise account manager; there is no public sandbox, so this client is untested.
UNCONFIRMED: base URL, webhook event names, rate limits, and the meaning of numeric `status` codes.
"""
import json
import urllib.request


class WiseClient:
    def __init__(self, base_url, username, password):
        self.base = base_url.rstrip("/")
        self.username, self.password = username, password
        self.token = None

    def _req(self, method, path, body=None):
        headers = {"Content-Type": "application/json"}
        if self.token:
            headers["Authorization"] = f"bearer {self.token}"
        req = urllib.request.Request(f"{self.base}/{path}", method=method, headers=headers,
                                     data=json.dumps(body).encode() if body else None)
        with urllib.request.urlopen(req, timeout=15) as r:
            return json.load(r)

    def login(self):
        # Token expires after 1 hour: production code must refresh (refresh_token) before expiry.
        data = self._req("POST", "user/status?action=login",
                         {"username": self.username, "password": self.password})
        self.token = data["access_token"]

    def drivers(self):
        return self._req("GET", "drivers")                 # includes location {lat, lng}

    def driver(self, driver_id):
        return self._req("GET", f"driver/{driver_id}")     # location + schedule [{eta, status, ...}]

    def report(self, driver_id, date):
        return self._req("GET", f"driver/{driver_id}/report/{date}")  # actual stop times -> history


def to_engine_state(driver_json):
    """Map a Wise driver payload to what EtaEngine.predict needs. Field names partly guessed:
    verify against a real payload before relying on this."""
    loc = driver_json.get("location", {})
    return {"position": (loc.get("lat"), loc.get("lng")), "schedule": driver_json.get("schedule", [])}
