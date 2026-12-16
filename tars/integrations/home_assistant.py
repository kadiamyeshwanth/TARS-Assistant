"""Home Assistant over its REST API (https://developers.home-assistant.io/docs/api/rest/).

Home Assistant is free, open source and runs on the user's own hardware, so
it's the one smart-home hub that covers most brands without cloud accounts.
Set TARS_HA_URL (e.g. http://homeassistant.local:8123) and TARS_HA_TOKEN (a
long-lived access token from your HA profile page).
"""
from __future__ import annotations

import os

import requests

# Actions on these can let someone in or cost money: always ask first.
SENSITIVE_DOMAINS = frozenset({"lock", "alarm_control_panel", "cover", "garage_door", "valve", "siren"})
SERVICES = {"turn_on", "turn_off", "toggle", "lock", "unlock", "open_cover", "close_cover", "stop_cover",
            "set_temperature", "media_play", "media_pause", "volume_set", "alarm_arm_away", "alarm_arm_home",
            "alarm_disarm", "press", "set_value", "select_option"}


class HomeError(RuntimeError):
    pass


class HomeAssistant:
    def __init__(self, url: str | None = None, token: str | None = None, timeout: float = 10.0) -> None:
        self.url = (os.environ.get("TARS_HA_URL", "") if url is None else url).strip().rstrip("/")
        self._token = (os.environ.get("TARS_HA_TOKEN", "") if token is None else token).strip()
        self.timeout = timeout

    @property
    def configured(self) -> bool:
        return bool(self.url and self._token)

    def _request(self, method: str, path: str, body: dict | None = None):
        if not self.configured:
            raise HomeError("Home Assistant isn't set up (TARS_HA_URL and TARS_HA_TOKEN).")
        try:
            resp = requests.request(method, f"{self.url}/api/{path}", json=body, timeout=self.timeout,
                                    headers={"Authorization": f"Bearer {self._token}"})
        except requests.RequestException as exc:
            raise HomeError(f"Couldn't reach Home Assistant at {self.url}: {type(exc).__name__}") from exc
        if resp.status_code == 401:
            raise HomeError("Home Assistant rejected the token.")
        if resp.status_code >= 400:
            raise HomeError(f"Home Assistant said HTTP {resp.status_code}: {resp.text[:200]}")
        return resp.json() if resp.content else None

    def states(self, search: str = "") -> list[dict]:
        items = self._request("GET", "states") or []
        words = search.lower().split()
        out = []
        for s in items:
            name = s.get("attributes", {}).get("friendly_name", "")
            hay = f"{s.get('entity_id', '')} {name}".lower()
            if all(w in hay for w in words):
                out.append({"entity_id": s.get("entity_id"), "name": name, "state": s.get("state"),
                            "unit": s.get("attributes", {}).get("unit_of_measurement", "")})
        return out

    def call(self, entity_id: str, service: str, data: dict | None = None) -> list:
        domain = entity_id.split(".", 1)[0]
        if "." not in entity_id or not domain.replace("_", "").isalnum():
            raise HomeError(f"'{entity_id}' isn't an entity id (like light.kitchen).")
        if service not in SERVICES:
            raise HomeError(f"Unsupported action '{service}'.")
        svc_domain = "homeassistant" if service in ("turn_on", "turn_off", "toggle") and domain not in (
            "light", "switch", "fan", "climate", "media_player") else domain
        return self._request("POST", f"services/{svc_domain}/{service}", {"entity_id": entity_id, **(data or {})}) or []

    @staticmethod
    def sensitive(entity_id: str, service: str) -> bool:
        return entity_id.split(".", 1)[0] in SENSITIVE_DOMAINS or service in {"unlock", "open_cover", "alarm_disarm"}
