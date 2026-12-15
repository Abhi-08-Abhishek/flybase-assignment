"""The property plan: zone names and where the map draws them. These are not GPS positions of a drone."""
from __future__ import annotations

from pydantic import BaseModel


class Zone(BaseModel):
    id: str
    label: str
    lat: float
    lon: float


ZONES: dict[str, Zone] = {z.id: z for z in [
    Zone(id="main_gate", label="Main gate", lat=18.5196, lon=73.8567),
    Zone(id="garage", label="Garage", lat=18.5203, lon=73.8560),
    Zone(id="car_park", label="Car park", lat=18.5202, lon=73.8573),
    Zone(id="loading_bay", label="Loading bay", lat=18.5209, lon=73.8562),
    Zone(id="east_fence", label="East fence", lat=18.5206, lon=73.8580),
    Zone(id="perimeter_north", label="North perimeter", lat=18.5213, lon=73.8570),
]}
