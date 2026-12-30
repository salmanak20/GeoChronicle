"""Service-layer helpers for Phase 5 geographic visualization."""
from __future__ import annotations

import json
import math
import re
from datetime import UTC, datetime
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models import (
    Claim,
    GeoLayer,
    GeoMarker,
    GeoPlace,
    GeoRegion,
    GeoRoute,
    GeoScene,
    MediaAsset,
    Project,
    ResearchSession,
    ResearchSource,
    ScriptDocument,
    Storyboard,
    StoryboardScene,
)

MAX_SCENES_PER_PROJECT = 100
MAX_MARKERS_PER_SCENE = 200
MAX_ROUTES_PER_SCENE = 50
MAX_REGIONS_PER_SCENE = 100
MAX_LAYERS_PER_SCENE = 20
MAX_PLACES_PER_PROJECT = 500
MAX_POINTS_PER_ROUTE = 500
MAX_GEOJSON_COORDINATES = 10_000
MAX_GEOJSON_BYTES = 256_000

HEX_COLOR_RE = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")

DEFAULT_LAYERS = [
    ("Base Map", "base", {"tile_mode": "offline_vector"}),
    ("Regions", "regions", {}),
    ("Routes", "routes", {}),
    ("Markers", "markers", {}),
]


def missing_error(kind: str) -> HTTPException:
    return HTTPException(
        404,
        {"code": f"{kind}_not_found", "message": f"{kind.replace('_', ' ').title()} was not found"},
    )


def format_date(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


# ── Geometry and scalar validation ────────────────────────────────────────────

def validate_lat(value: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError("Latitude must be a finite number")
    if not -90.0 <= value <= 90.0:
        raise ValueError("Latitude must be between -90 and 90")
    return float(value)


def validate_lon(value: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError("Longitude must be a finite number")
    if not -180.0 <= value <= 180.0:
        raise ValueError("Longitude must be between -180 and 180")
    return float(value)


def validate_hex_color(value: str) -> str:
    if not isinstance(value, str) or not HEX_COLOR_RE.match(value):
        raise ValueError("Color must be a valid hex value (#RGB or #RRGGBB)")
    return value


def validate_route_points(points: list[Any]) -> list[list[float]]:
    if not isinstance(points, list):
        raise ValueError("Route points must be a list of [longitude, latitude] coordinates")
    if len(points) < 2:
        raise ValueError("Route must contain at least 2 coordinate points")
    if len(points) > MAX_POINTS_PER_ROUTE:
        raise ValueError(f"Route may not exceed {MAX_POINTS_PER_ROUTE} points")
    cleaned: list[list[float]] = []
    for idx, pt in enumerate(points):
        if not isinstance(pt, (list, tuple)) or len(pt) < 2:
            raise ValueError(f"Route point {idx} must be [longitude, latitude]")
        lon, lat = pt[0], pt[1]
        try:
            clean_lon = validate_lon(lon)
            clean_lat = validate_lat(lat)
        except ValueError as exc:
            raise ValueError(f"Route point {idx}: {exc}") from exc
        cleaned.append([clean_lon, clean_lat])
    return cleaned


def _validate_ring(ring: Any, ring_index: int) -> tuple[list[list[float]], int]:
    if not isinstance(ring, list) or len(ring) < 4:
        raise ValueError(f"Polygon ring {ring_index} must have at least 4 coordinates")
    cleaned: list[list[float]] = []
    for pt_idx, pt in enumerate(ring):
        if not isinstance(pt, (list, tuple)) or len(pt) < 2:
            raise ValueError(f"Ring {ring_index} point {pt_idx} must be [longitude, latitude]")
        clean_lon = validate_lon(pt[0])
        clean_lat = validate_lat(pt[1])
        cleaned.append([clean_lon, clean_lat])
    if cleaned[0][0] != cleaned[-1][0] or cleaned[0][1] != cleaned[-1][1]:
        raise ValueError(f"Polygon ring {ring_index} must be closed (first and last coordinate must match)")
    return cleaned, len(cleaned)


def validate_geojson_geometry(geojson: Any) -> dict[str, Any]:
    """Validate and normalize GeoJSON Polygon or MultiPolygon geometry with size caps."""
    if not isinstance(geojson, dict):
        raise ValueError("GeoJSON geometry must be an object")
    if geojson.get("type") == "Feature" and isinstance(geojson.get("geometry"), dict):
        geojson = geojson["geometry"]
    geom_type = geojson.get("type")
    if geom_type not in {"Polygon", "MultiPolygon"}:
        raise ValueError("GeoJSON geometry type must be Polygon or MultiPolygon")
    coords = geojson.get("coordinates")
    if not isinstance(coords, list) or not coords:
        raise ValueError("GeoJSON geometry must include non-empty coordinates")

    serialized_size = len(json.dumps(geojson, separators=(",", ":")))
    if serialized_size > MAX_GEOJSON_BYTES:
        raise ValueError(f"GeoJSON geometry exceeds maximum size of {MAX_GEOJSON_BYTES} bytes")

    total_coords = 0
    if geom_type == "Polygon":
        cleaned_rings: list[list[list[float]]] = []
        for idx, ring in enumerate(coords):
            clean_ring, count = _validate_ring(ring, idx)
            total_coords += count
            if total_coords > MAX_GEOJSON_COORDINATES:
                raise ValueError(f"GeoJSON geometry exceeds {MAX_GEOJSON_COORDINATES} total coordinates")
            cleaned_rings.append(clean_ring)
        return {"type": "Polygon", "coordinates": cleaned_rings}

    cleaned_polys: list[list[list[list[float]]]] = []
    for poly_idx, poly in enumerate(coords):
        if not isinstance(poly, list) or not poly:
            raise ValueError(f"MultiPolygon part {poly_idx} must be a non-empty list of rings")
        cleaned_rings = []
        for ring_idx, ring in enumerate(poly):
            clean_ring, count = _validate_ring(ring, ring_idx)
            total_coords += count
            if total_coords > MAX_GEOJSON_COORDINATES:
                raise ValueError(f"GeoJSON geometry exceeds {MAX_GEOJSON_COORDINATES} total coordinates")
            cleaned_rings.append(clean_ring)
        cleaned_polys.append(cleaned_rings)
    return {"type": "MultiPolygon", "coordinates": cleaned_polys}


# ── Ownership and relationship validation ─────────────────────────────────────

def require_project(project_id: int, db: Session) -> Project:
    project = db.get(Project, project_id)
    if project is None:
        raise missing_error("project")
    return project


def require_place(place_id: int, project_id: int, db: Session) -> GeoPlace:
    place = db.scalar(
        select(GeoPlace)
        .options(selectinload(GeoPlace.claim), selectinload(GeoPlace.source))
        .where(GeoPlace.id == place_id, GeoPlace.project_id == project_id)
    )
    if place is None:
        raise missing_error("geo_place")
    return place


def require_scene(scene_id: int, project_id: int, db: Session, *, load_children: bool = False) -> GeoScene:
    stmt = select(GeoScene).where(GeoScene.id == scene_id, GeoScene.project_id == project_id)
    if load_children:
        stmt = stmt.options(
            selectinload(GeoScene.storyboard_scene),
            selectinload(GeoScene.markers).selectinload(GeoMarker.claim),
            selectinload(GeoScene.markers).selectinload(GeoMarker.source),
            selectinload(GeoScene.routes).selectinload(GeoRoute.claim),
            selectinload(GeoScene.routes).selectinload(GeoRoute.source),
            selectinload(GeoScene.regions).selectinload(GeoRegion.claim),
            selectinload(GeoScene.regions).selectinload(GeoRegion.source),
            selectinload(GeoScene.layers),
        )
    scene = db.scalar(stmt)
    if scene is None:
        raise missing_error("geo_scene")
    return scene


def require_marker(marker_id: int, project_id: int, db: Session) -> GeoMarker:
    marker = db.scalar(
        select(GeoMarker)
        .join(GeoScene, GeoMarker.scene_id == GeoScene.id)
        .options(selectinload(GeoMarker.claim), selectinload(GeoMarker.source))
        .where(GeoMarker.id == marker_id, GeoScene.project_id == project_id)
    )
    if marker is None:
        raise missing_error("geo_marker")
    return marker


def require_route(route_id: int, project_id: int, db: Session) -> GeoRoute:
    route = db.scalar(
        select(GeoRoute)
        .join(GeoScene, GeoRoute.scene_id == GeoScene.id)
        .options(selectinload(GeoRoute.claim), selectinload(GeoRoute.source))
        .where(GeoRoute.id == route_id, GeoScene.project_id == project_id)
    )
    if route is None:
        raise missing_error("geo_route")
    return route


def require_region(region_id: int, project_id: int, db: Session) -> GeoRegion:
    region = db.scalar(
        select(GeoRegion)
        .join(GeoScene, GeoRegion.scene_id == GeoScene.id)
        .options(selectinload(GeoRegion.claim), selectinload(GeoRegion.source))
        .where(GeoRegion.id == region_id, GeoScene.project_id == project_id)
    )
    if region is None:
        raise missing_error("geo_region")
    return region


def require_layer(layer_id: int, project_id: int, db: Session) -> GeoLayer:
    layer = db.scalar(
        select(GeoLayer)
        .join(GeoScene, GeoLayer.scene_id == GeoScene.id)
        .where(GeoLayer.id == layer_id, GeoScene.project_id == project_id)
    )
    if layer is None:
        raise missing_error("geo_layer")
    return layer


def validate_storyboard_scene_link(storyboard_scene_id: int | None, project_id: int, db: Session) -> None:
    if storyboard_scene_id is None:
        return
    row = db.scalar(
        select(StoryboardScene)
        .join(Storyboard, StoryboardScene.storyboard_id == Storyboard.id)
        .join(ScriptDocument, Storyboard.script_id == ScriptDocument.id)
        .where(StoryboardScene.id == storyboard_scene_id, ScriptDocument.project_id == project_id)
    )
    if row is None:
        raise HTTPException(
            422,
            {"code": "storyboard_scene_not_found", "message": "Storyboard scene not found in this project"},
        )


def validate_pictures(overlays: list[Any] | None, project_id: int, db: Session) -> None:
    """Pictures on a map must be images from the same project."""
    if not overlays:
        return
    if len({row.uid for row in overlays}) != len(overlays):
        raise HTTPException(422, {"code": "duplicate_ids", "message": "Pictures on a map need unique IDs"})
    wanted = {row.asset_id for row in overlays}
    found = set(db.scalars(select(MediaAsset.id).where(MediaAsset.id.in_(wanted), MediaAsset.project_id == project_id, MediaAsset.kind == "image")).all())
    if wanted - found:
        raise HTTPException(404, {"code": "picture_not_found", "message": "A picture on this map was not found in the project's media"})


def validate_feature_links(
    project_id: int,
    db: Session,
    *,
    place_id: int | None = None,
    claim_id: int | None = None,
    source_id: int | None = None,
) -> None:
    if place_id is not None:
        place = db.scalar(select(GeoPlace).where(GeoPlace.id == place_id, GeoPlace.project_id == project_id))
        if place is None:
            raise HTTPException(422, {"code": "place_not_found", "message": "Geographic place not found in this project"})
    if claim_id is not None:
        claim = db.scalar(
            select(Claim)
            .join(ResearchSession, Claim.session_id == ResearchSession.id)
            .where(Claim.id == claim_id, ResearchSession.project_id == project_id)
        )
        if claim is None:
            raise HTTPException(422, {"code": "claim_not_found", "message": "Claim not found in this project"})
    if source_id is not None:
        source = db.scalar(
            select(ResearchSource)
            .join(ResearchSession, ResearchSource.session_id == ResearchSession.id)
            .where(ResearchSource.id == source_id, ResearchSession.project_id == project_id)
        )
        if source is None:
            raise HTTPException(422, {"code": "source_not_found", "message": "Research source not found in this project"})


def validate_scene_layer(scene_id: int, layer_id: int | None, db: Session, *, allow_locked: bool = False) -> GeoLayer | None:
    if layer_id is None:
        return None
    layer = db.get(GeoLayer, layer_id)
    if layer is None or layer.scene_id != scene_id:
        raise HTTPException(422, {"code": "layer_scene_mismatch", "message": "Layer must belong to this geographic scene"})
    if layer.locked and not allow_locked:
        raise HTTPException(409, {"code": "layer_locked", "message": "Unlock this layer before changing its markers"})
    return layer


def ensure_marker_unlocked(marker: GeoMarker, db: Session) -> None:
    validate_scene_layer(marker.scene_id, marker.layer_id, db)


# ── Serializers ───────────────────────────────────────────────────────────────

def _claim_summary(claim: Claim | None) -> dict[str, Any] | None:
    if claim is None:
        return None
    return {
        "id": claim.id,
        "text": claim.text,
        "category": claim.category,
        "verification_status": claim.verification_status,
    }


def _source_summary(source: ResearchSource | None) -> dict[str, Any] | None:
    if source is None:
        return None
    return {
        "id": source.id,
        "title": source.title,
        "url": source.url,
        "publisher": source.publisher,
    }


def place_out(p: GeoPlace) -> dict[str, Any]:
    return {
        "id": p.id,
        "project_id": p.project_id,
        "claim_id": p.claim_id,
        "source_id": p.source_id,
        "name": p.name,
        "description": p.description,
        "latitude": p.latitude,
        "longitude": p.longitude,
        "country": p.country,
        "place_type": p.place_type,
        "meta": p.meta,
        "claim_info": _claim_summary(p.claim),
        "source_info": _source_summary(p.source),
        "created_at": format_date(p.created_at),
        "updated_at": format_date(p.updated_at),
    }


def marker_out(m: GeoMarker) -> dict[str, Any]:
    return {
        "id": m.id,
        "scene_id": m.scene_id,
        "layer_id": m.layer_id,
        "place_id": m.place_id,
        "claim_id": m.claim_id,
        "source_id": m.source_id,
        "label": m.label,
        "latitude": m.latitude,
        "longitude": m.longitude,
        "category": m.category,
        "color": m.color,
        "size": m.size,
        "visible": m.visible,
        "icon": m.icon,
        "claim_info": _claim_summary(m.claim),
        "source_info": _source_summary(m.source),
    }


def route_out(r: GeoRoute) -> dict[str, Any]:
    return {
        "id": r.id,
        "scene_id": r.scene_id,
        "claim_id": r.claim_id,
        "source_id": r.source_id,
        "name": r.name,
        "route_type": r.route_type,
        "direction": r.direction,
        "color": r.color,
        "width": r.width,
        "line_style": r.line_style,
        "points": r.points,
        "animation_meta": r.animation_meta,
        "claim_info": _claim_summary(r.claim),
        "source_info": _source_summary(r.source),
    }


def region_out(reg: GeoRegion) -> dict[str, Any]:
    return {
        "id": reg.id,
        "scene_id": reg.scene_id,
        "place_id": reg.place_id,
        "claim_id": reg.claim_id,
        "source_id": reg.source_id,
        "name": reg.name,
        "region_type": reg.region_type,
        "boundary_status": reg.boundary_status,
        "description": reg.description,
        "geojson": reg.geojson,
        "fill_color": reg.fill_color,
        "fill_opacity": reg.fill_opacity,
        "stroke_color": reg.stroke_color,
        "stroke_width": reg.stroke_width,
        "visible": reg.visible,
        "claim_info": _claim_summary(reg.claim),
        "source_info": _source_summary(reg.source),
        "created_at": format_date(reg.created_at),
        "updated_at": format_date(reg.updated_at),
    }


def layer_out(la: GeoLayer) -> dict[str, Any]:
    return {
        "id": la.id,
        "scene_id": la.scene_id,
        "name": la.name,
        "layer_type": la.layer_type,
        "visible": la.visible,
        "locked": la.locked,
        "ordering": la.ordering,
        "opacity": la.opacity,
        "style_config": la.style_config,
    }


def scene_out(s: GeoScene, *, include_children: bool = True) -> dict[str, Any]:
    storyboard_info = None
    if s.storyboard_scene is not None:
        ss = s.storyboard_scene
        storyboard_info = {
            "id": ss.id,
            "scene_number": ss.scene_number,
            "title": ss.title,
            "script_section_key": ss.script_section_key,
            "narration_text": ss.narration_text,
            "description": ss.description,
            "duration_seconds": ss.duration_seconds,
            "geographic_references": ss.geographic_references,
            "claim_ids": ss.claim_ids,
            "source_ids": ss.source_ids,
        }
    result: dict[str, Any] = {
        "id": s.id,
        "project_id": s.project_id,
        "storyboard_scene_id": s.storyboard_scene_id,
        "storyboard_scene_info": storyboard_info,
        "name": s.name,
        "description": s.description,
        "center_lat": s.center_lat,
        "center_lon": s.center_lon,
        "zoom": s.zoom,
        "bearing": s.bearing,
        "pitch": s.pitch,
        "aspect_ratio": s.aspect_ratio,
        "schema_version": s.schema_version,
        "camera": s.camera,
        "overlays": s.overlays or [],
        "created_at": format_date(s.created_at),
        "updated_at": format_date(s.updated_at),
    }
    if include_children:
        result["markers"] = [marker_out(m) for m in s.markers]
        result["routes"] = [route_out(r) for r in s.routes]
        result["regions"] = [region_out(reg) for reg in s.regions]
        result["layers"] = [layer_out(la) for la in s.layers]
    return result


# ── Service operations ────────────────────────────────────────────────────────

def create_scene_with_defaults(project_id: int, data: dict[str, Any], db: Session) -> dict[str, Any]:
    require_project(project_id, db)
    validate_storyboard_scene_link(data.get("storyboard_scene_id"), project_id, db)
    count = db.query(GeoScene).filter(GeoScene.project_id == project_id).count()
    if count >= MAX_SCENES_PER_PROJECT:
        raise HTTPException(
            422,
            {"code": "scenes_limit", "message": f"Project may not exceed {MAX_SCENES_PER_PROJECT} geographic scenes"},
        )
    scene = GeoScene(project_id=project_id, **data)
    db.add(scene)
    db.flush()
    for ordering, (name, layer_type, style_config) in enumerate(DEFAULT_LAYERS):
        db.add(
            GeoLayer(
                scene_id=scene.id,
                name=name,
                layer_type=layer_type,
                ordering=ordering,
                style_config=style_config,
            )
        )
    db.commit()
    return scene_out(require_scene(scene.id, project_id, db, load_children=True))


def apply_patch(instance: Any, payload: Any, non_nullable: set[str]) -> None:
    """Apply validated partial updates, rejecting explicit nulls for required columns."""
    data = payload.model_dump(exclude_unset=True)
    for field, value in data.items():
        if value is None and field in non_nullable:
            raise HTTPException(
                422,
                {"code": "invalid_null_field", "message": f"Field '{field}' cannot be null"},
            )
        setattr(instance, field, value)


def duplicate_geo_scene(scene_id: int, project_id: int, db: Session) -> dict[str, Any]:
    original = require_scene(scene_id, project_id, db, load_children=True)
    count = db.query(GeoScene).filter(GeoScene.project_id == project_id).count()
    if count >= MAX_SCENES_PER_PROJECT:
        raise HTTPException(
            422,
            {"code": "scenes_limit", "message": f"Project may not exceed {MAX_SCENES_PER_PROJECT} geographic scenes"},
        )
    copy = GeoScene(
        project_id=original.project_id,
        name=f"{original.name} (copy)"[:300],
        description=original.description,
        center_lat=original.center_lat,
        center_lon=original.center_lon,
        zoom=original.zoom,
        bearing=original.bearing,
        pitch=original.pitch,
        aspect_ratio=original.aspect_ratio,
        schema_version=original.schema_version,
        storyboard_scene_id=original.storyboard_scene_id,
        camera=original.camera,
        overlays=original.overlays,
    )
    db.add(copy)
    db.flush()
    for m in original.markers:
        db.add(
            GeoMarker(
                scene_id=copy.id,
                place_id=m.place_id,
                claim_id=m.claim_id,
                source_id=m.source_id,
                label=m.label,
                latitude=m.latitude,
                longitude=m.longitude,
                category=m.category,
                color=m.color,
                size=m.size,
                visible=m.visible,
                icon=m.icon,
            )
        )
    for r in original.routes:
        db.add(
            GeoRoute(
                scene_id=copy.id,
                claim_id=r.claim_id,
                source_id=r.source_id,
                name=r.name,
                route_type=r.route_type,
                direction=r.direction,
                color=r.color,
                width=r.width,
                line_style=r.line_style,
                points=r.points,
                animation_meta=r.animation_meta,
            )
        )
    for reg in original.regions:
        db.add(
            GeoRegion(
                scene_id=copy.id,
                place_id=reg.place_id,
                claim_id=reg.claim_id,
                source_id=reg.source_id,
                name=reg.name,
                region_type=reg.region_type,
                boundary_status=reg.boundary_status,
                description=reg.description,
                geojson=reg.geojson,
                fill_color=reg.fill_color,
                fill_opacity=reg.fill_opacity,
                stroke_color=reg.stroke_color,
                stroke_width=reg.stroke_width,
                visible=reg.visible,
            )
        )
    for la in original.layers:
        db.add(
            GeoLayer(
                scene_id=copy.id,
                name=la.name,
                layer_type=la.layer_type,
                visible=la.visible,
                ordering=la.ordering,
                opacity=la.opacity,
                style_config=la.style_config,
            )
        )
    db.commit()
    return scene_out(require_scene(copy.id, project_id, db, load_children=True))


def reorder_scene_layers(scene_id: int, project_id: int, layer_ids: list[int], db: Session) -> list[dict[str, Any]]:
    scene = require_scene(scene_id, project_id, db, load_children=True)
    by_id = {layer.id: layer for layer in scene.layers}
    if len(layer_ids) != len(by_id) or set(layer_ids) != set(by_id.keys()):
        raise HTTPException(
            422,
            {"code": "invalid_layer_order", "message": "Layer reorder list must include every layer in the scene exactly once"},
        )
    current_ids = [layer.id for layer in sorted(scene.layers, key=lambda row: (row.ordering, row.id))]
    if any(layer.locked for layer in scene.layers) and layer_ids != current_ids:
        raise HTTPException(409, {"code": "layer_locked", "message": "Unlock all locked layers before reordering"})
    for ordering, layer_id in enumerate(layer_ids):
        by_id[layer_id].ordering = ordering
    db.commit()
    updated = require_scene(scene_id, project_id, db, load_children=True)
    # The relationship collection may already be loaded in this Session with its
    # pre-update ordering. Sort explicitly so the response reflects persisted order.
    return [layer_out(la) for la in sorted(updated.layers, key=lambda layer: (layer.ordering, layer.id))]


def project_geo_context(project_id: int, db: Session) -> dict[str, Any]:
    """Return project-scoped storyboard scenes, claims, and sources for linking in Geographic Workspace."""
    require_project(project_id, db)
    storyboard_rows = db.scalars(
        select(StoryboardScene)
        .options(selectinload(StoryboardScene.storyboard))
        .join(Storyboard, StoryboardScene.storyboard_id == Storyboard.id)
        .join(ScriptDocument, Storyboard.script_id == ScriptDocument.id)
        .where(ScriptDocument.project_id == project_id)
        .order_by(Storyboard.id.desc(), StoryboardScene.scene_number.asc())
        .limit(200)
    ).all()
    claim_rows = db.scalars(
        select(Claim)
        .join(ResearchSession, Claim.session_id == ResearchSession.id)
        .where(ResearchSession.project_id == project_id)
        .order_by(Claim.id.desc())
        .limit(200)
    ).all()
    source_rows = db.scalars(
        select(ResearchSource)
        .join(ResearchSession, ResearchSource.session_id == ResearchSession.id)
        .where(ResearchSession.project_id == project_id)
        .order_by(ResearchSource.id.desc())
        .limit(200)
    ).all()
    return {
        "storyboard_scenes": [
            {
                "id": ss.id,
                "storyboard_id": ss.storyboard_id,
                "storyboard_title": ss.storyboard.title,
                "scene_number": ss.scene_number,
                "title": ss.title,
                "script_section_key": ss.script_section_key,
                "narration_text": ss.narration_text,
                "description": ss.description,
                "duration_seconds": ss.duration_seconds,
                "geographic_references": ss.geographic_references,
                "claim_ids": ss.claim_ids,
                "source_ids": ss.source_ids,
            }
            for ss in storyboard_rows
        ],
        "claims": [
            {
                "id": c.id,
                "session_id": c.session_id,
                "text": c.text,
                "category": c.category,
                "verification_status": c.verification_status,
            }
            for c in claim_rows
        ],
        "sources": [
            {
                "id": s.id,
                "session_id": s.session_id,
                "title": s.title,
                "url": s.url,
                "publisher": s.publisher,
                "source_type": s.source_type,
            }
            for s in source_rows
        ],
    }
