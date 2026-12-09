"""Drive-time providers.

MockRoutesClient stands in for Google's Routes API so the prototype runs with no key.
GoogleRoutesClient shows what the real call looks like; it is NOT exercised by the demo.
"""
import json
import urllib.request

from .geo import haversine_km


class MockRoutesClient:
    """Pretends to be Google's traffic-aware estimate.

    Road distance ~= 1.35 x straight line; city speed ~32 km/h with a rush-hour slowdown.
    Like the real API, it is a good but imperfect guess: it does not know about loading
    docks, double parking, box trucks being slower than cars, etc. The history model learns that gap.
    """

    ROAD_FACTOR = 1.35
    BASE_KMH = 32.0

    def traffic_multiplier(self, hour):
        if 7 <= hour < 9.5 or 16 <= hour < 18.5:
            return 1.35
        if 11.5 <= hour < 13.5:
            return 1.12
        return 1.0

    def drive_minutes(self, origin, dest, depart_hour):
        km = haversine_km(origin, dest) * self.ROAD_FACTOR
        return km / self.BASE_KMH * 60.0 * self.traffic_multiplier(depart_hour) + 2.0  # +2 min to get rolling

    def calls_made(self):
        return 0


class GoogleRoutesClient:
    """Real Routes API call (computeRoutes, traffic aware). Requires an API key with billing.

    Cost note: billed per request; TRAFFIC_AWARE is a higher SKU than basic. Check current
    pricing at https://developers.google.com/maps/documentation/routes/usage-and-billing
    before estimating. Plan: only call for active trucks, only for the next few legs, every few minutes.
    """

    URL = "https://routes.googleapis.com/directions/v2:computeRoutes"

    def __init__(self, api_key):
        self.api_key = api_key
        self._calls = 0

    def drive_minutes(self, origin, dest, depart_hour=None):
        body = {
            "origin": {"location": {"latLng": {"latitude": origin[0], "longitude": origin[1]}}},
            "destination": {"location": {"latLng": {"latitude": dest[0], "longitude": dest[1]}}},
            "travelMode": "DRIVE",
            "routingPreference": "TRAFFIC_AWARE",
        }
        req = urllib.request.Request(
            self.URL,
            data=json.dumps(body).encode(),
            headers={
                "Content-Type": "application/json",
                "X-Goog-Api-Key": self.api_key,
                "X-Goog-FieldMask": "routes.duration,routes.distanceMeters",
            },
        )
        with urllib.request.urlopen(req, timeout=10) as r:
            data = json.load(r)
        self._calls += 1
        return float(data["routes"][0]["duration"].rstrip("s")) / 60.0

    def calls_made(self):
        return self._calls
