"""Map suggestions for a storyboard scene, and the map made from them.

A language model knows roughly where places are, not exactly. So a suggestion never touches a map by itself:
the user creates the map, and its description asks them to check each position.
"""
import math
from typing import Any

from sqlalchemy.orm import Session

from app.models import GeoMarker, GeoRoute, Project, StoryboardScene
from app.services import camera, graphics
from app.services.geo import create_scene_with_defaults, require_scene, scene_out
from app.services.media import MediaError
from app.services.render import output_size

MAX_PLACES = 12
# The presets that work without regions, because a model cannot supply borders.
CAMERAS = ("global_overview", "country_focus", "regional_focus", "city_focus", "migration_route", "trade_route", "movement_overview")


def plan(scene: dict[str, Any]) -> dict[str, Any] | None:
    """The usable part of a scene's map suggestions, or None if there are none."""
    places = []
    for place in scene.get("map_places") if isinstance(scene.get("map_places"), list) else []:
        if not isinstance(place, dict) or not str(place.get("name") or "").strip():
            continue
        latitude, longitude = place.get("latitude"), place.get("longitude")
        if all(isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) for value in (latitude, longitude)) and abs(latitude) <= 85 and abs(longitude) <= 180:
            places.append({"name": str(place["name"]).strip()[:300], "latitude": round(latitude, 5), "longitude": round(longitude, 5), "note": str(place.get("note") or "")[:500]})
    places = places[:MAX_PLACES]
    instructions, move = str(scene.get("map_instructions") or "").strip()[:2000], scene.get("camera")
    if not places and not instructions:
        return None
    return {"places": places, "route": scene.get("map_route") is True and len(places) > 1, "instructions": instructions, "camera": move if move in CAMERAS else None}


def _camera(suggested: dict[str, Any], scene: StoryboardScene, project: Project) -> dict[str, Any] | None:
    if not suggested["camera"]:
        return None
    markers = [camera.unit(place["longitude"], place["latitude"]) for place in suggested["places"]]
    names = {name.casefold(): name for name in graphics.countries()}
    country = next((names[reference.casefold()] for reference in scene.geographic_references if reference.casefold() in names), None)
    try:
        keyframes = camera.build_preset(
            suggested["camera"], frame=output_size(project.aspect_ratio, 1080), duration=min(60, max(3, scene.duration_seconds)) * 1000, regions=[], markers=markers,
            routes=[markers] if suggested["route"] else [], country=graphics.countries()[country] if country else None,
        )
    except camera.PresetError:
        return None  # The suggestion needs something that this scene does not have.
    return {"keyframes": keyframes}


def create(project: Project, scene: StoryboardScene, db: Session) -> dict[str, Any]:
    """A new map with the suggested places, route, and camera, linked to the storyboard scene."""
    suggested = scene.map_plan
    if not suggested or not suggested["places"]:
        raise MediaError("no_map_suggestion", "This scene has no places to put on a map.", 409)
    places, move = suggested["places"], _camera(suggested, scene, project)
    view = camera.view_of(move["keyframes"][-1]) if move else camera.fit([camera.unit(place["longitude"], place["latitude"]) for place in places], output_size(project.aspect_ratio, 800))
    longitude, latitude = camera.lonlat(view.x, view.y)
    notes = "\n".join(f"{place['name']}: {place['note']}" for place in places if place["note"])
    description = "\n\n".join(part for part in ("Suggested by AI. Check the position of every place before you use this map.", suggested["instructions"], notes) if part)[:8000]
    created = create_scene_with_defaults(project.id, {
        "name": scene.title, "description": description, "center_lat": round(latitude, 5), "center_lon": round(longitude, 5), "zoom": round(view.zoom, 3), "aspect_ratio": project.aspect_ratio,
        "storyboard_scene_id": scene.id, "camera": move,
    }, db)
    db.add_all(GeoMarker(scene_id=created["id"], label=place["name"], latitude=place["latitude"], longitude=place["longitude"], category="route_point" if suggested["route"] else "other") for place in places)
    if suggested["route"]:
        db.add(GeoRoute(scene_id=created["id"], name=f"{places[0]['name']} to {places[-1]['name']}"[:300], route_type="historical", points=[[place["longitude"], place["latitude"]] for place in places]))
    db.commit()
    db.expire_all()
    return scene_out(require_scene(created["id"], project.id, db, load_children=True))
