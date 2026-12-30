"""Phase 5 geographic visualization endpoints."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.api.routes.health import authorize
from app.db.session import get_session
from app.models import (
    CameraPreset,
    GeoLayer,
    GeoMarker,
    GeoPlace,
    GeoRegion,
    GeoRoute,
    GeoScene,
)
from app.schemas.geo import (
    Camera,
    GeoLayerCreate,
    GeoLayerReorder,
    GeoLayerUpdate,
    GeoMarkerCreate,
    GeoMarkerUpdate,
    GeoPlaceCreate,
    GeoPlaceUpdate,
    GeoRegionCreate,
    GeoRegionUpdate,
    GeoRouteCreate,
    GeoRouteUpdate,
    GeoSceneCreate,
    GeoSceneUpdate,
    PresetRequest,
    SavedPresetApply,
    SavedPresetCreate,
)
from app.services import camera, graphics
from app.services.geo import (
    MAX_LAYERS_PER_SCENE,
    MAX_MARKERS_PER_SCENE,
    MAX_PLACES_PER_PROJECT,
    MAX_REGIONS_PER_SCENE,
    MAX_ROUTES_PER_SCENE,
    MAX_SCENES_PER_PROJECT,
    apply_patch,
    ensure_marker_unlocked,
    create_scene_with_defaults,
    duplicate_geo_scene,
    layer_out,
    missing_error,
    marker_out,
    place_out,
    project_geo_context,
    validate_scene_layer,
    region_out,
    reorder_scene_layers,
    require_layer,
    require_marker,
    require_place,
    require_project,
    require_region,
    require_route,
    require_scene,
    route_out,
    scene_out,
    validate_feature_links,
    validate_pictures,
    validate_storyboard_scene_link,
)
from app.services.render import output_size

router = APIRouter(prefix="/geo", tags=["geographic visualization"], dependencies=[Depends(authorize)])


# ── Project Context (Storyboard / Claims / Sources) ───────────────────────────

@router.get("/projects/{project_id}/context")
def get_geo_project_context(project_id: int, db: Session = Depends(get_session)) -> dict:
    return project_geo_context(project_id, db)


# ── Geographic Places ─────────────────────────────────────────────────────────

@router.get("/projects/{project_id}/places")
def list_places(project_id: int, db: Session = Depends(get_session)) -> list[dict]:
    require_project(project_id, db)
    places = (
        db.scalars(
            select(GeoPlace)
            .options(selectinload(GeoPlace.claim), selectinload(GeoPlace.source))
            .where(GeoPlace.project_id == project_id)
            .order_by(GeoPlace.name)
            .limit(MAX_PLACES_PER_PROJECT)
        )
        .all()
    )
    return [place_out(p) for p in places]


@router.post("/projects/{project_id}/places", status_code=201)
def create_place(project_id: int, payload: GeoPlaceCreate, db: Session = Depends(get_session)) -> dict:
    require_project(project_id, db)
    validate_feature_links(project_id, db, claim_id=payload.claim_id, source_id=payload.source_id)
    count = db.query(GeoPlace).filter(GeoPlace.project_id == project_id).count()
    if count >= MAX_PLACES_PER_PROJECT:
        raise HTTPException(
            422,
            {"code": "places_limit", "message": f"Project may not exceed {MAX_PLACES_PER_PROJECT} geographic places"},
        )
    place = GeoPlace(project_id=project_id, **payload.model_dump())
    db.add(place)
    db.commit()
    return place_out(require_place(place.id, project_id, db))


@router.get("/places/{place_id}")
def get_place(place_id: int, project_id: int = Query(..., ge=1), db: Session = Depends(get_session)) -> dict:
    return place_out(require_place(place_id, project_id, db))


@router.patch("/places/{place_id}")
def update_place(
    place_id: int,
    payload: GeoPlaceUpdate,
    project_id: int = Query(..., ge=1),
    db: Session = Depends(get_session),
) -> dict:
    place = require_place(place_id, project_id, db)
    fields = payload.model_fields_set
    validate_feature_links(
        project_id,
        db,
        claim_id=payload.claim_id if "claim_id" in fields else None,
        source_id=payload.source_id if "source_id" in fields else None,
    )
    apply_patch(place, payload, {"name", "latitude", "longitude", "place_type", "meta"})
    db.commit()
    return place_out(require_place(place_id, project_id, db))


@router.delete("/places/{place_id}", status_code=204)
def delete_place(place_id: int, project_id: int = Query(..., ge=1), db: Session = Depends(get_session)) -> None:
    place = require_place(place_id, project_id, db)
    db.delete(place)
    db.commit()


# ── Geographic Scenes ─────────────────────────────────────────────────────────

@router.get("/projects/{project_id}/scenes")
def list_scenes(project_id: int, db: Session = Depends(get_session)) -> list[dict]:
    require_project(project_id, db)
    scenes = (
        db.scalars(
            select(GeoScene)
            .options(
                selectinload(GeoScene.storyboard_scene),
                selectinload(GeoScene.markers).selectinload(GeoMarker.claim),
                selectinload(GeoScene.markers).selectinload(GeoMarker.source),
                selectinload(GeoScene.routes).selectinload(GeoRoute.claim),
                selectinload(GeoScene.routes).selectinload(GeoRoute.source),
                selectinload(GeoScene.regions).selectinload(GeoRegion.claim),
                selectinload(GeoScene.regions).selectinload(GeoRegion.source),
                selectinload(GeoScene.layers),
            )
            .where(GeoScene.project_id == project_id)
            .order_by(GeoScene.updated_at.desc(), GeoScene.id.desc())
            .limit(MAX_SCENES_PER_PROJECT)
        )
        .all()
    )
    return [scene_out(s) for s in scenes]


@router.post("/projects/{project_id}/scenes", status_code=201)
def create_scene(project_id: int, payload: GeoSceneCreate, db: Session = Depends(get_session)) -> dict:
    validate_pictures(payload.overlays, project_id, db)
    return create_scene_with_defaults(project_id, payload.model_dump(), db)


@router.get("/scenes/{scene_id}")
def get_scene(scene_id: int, project_id: int = Query(..., ge=1), db: Session = Depends(get_session)) -> dict:
    return scene_out(require_scene(scene_id, project_id, db, load_children=True))


@router.patch("/scenes/{scene_id}")
def update_scene(
    scene_id: int,
    payload: GeoSceneUpdate,
    project_id: int = Query(..., ge=1),
    db: Session = Depends(get_session),
) -> dict:
    scene = require_scene(scene_id, project_id, db)
    if "storyboard_scene_id" in payload.model_fields_set:
        validate_storyboard_scene_link(payload.storyboard_scene_id, project_id, db)
    validate_pictures(payload.overlays, project_id, db)
    apply_patch(
        scene,
        payload,
        {"name", "center_lat", "center_lon", "zoom", "bearing", "pitch", "aspect_ratio"},
    )
    db.commit()
    return scene_out(require_scene(scene_id, project_id, db, load_children=True))


@router.post("/scenes/{scene_id}/duplicate", status_code=201)
def duplicate_scene(scene_id: int, project_id: int = Query(..., ge=1), db: Session = Depends(get_session)) -> dict:
    return duplicate_geo_scene(scene_id, project_id, db)


@router.delete("/scenes/{scene_id}", status_code=204)
def delete_scene(scene_id: int, project_id: int = Query(..., ge=1), db: Session = Depends(get_session)) -> None:
    scene = require_scene(scene_id, project_id, db)
    db.delete(scene)
    db.commit()


# ── Cameras ───────────────────────────────────────────────────────────────────

MAX_SAVED_PRESETS = 200


def _saved_out(row: CameraPreset) -> dict:
    return {"id": row.id, "name": row.name, "camera": row.camera, "duration_ms": camera.duration_ms(row.camera)}


def _require_saved(preset_id: int, db: Session) -> CameraPreset:
    row = db.get(CameraPreset, preset_id)
    if row is None:
        raise missing_error("camera_preset")
    return row


@router.get("/camera/presets")
def camera_presets(db: Session = Depends(get_session)) -> dict:
    return {
        "built_in": camera.PRESETS,
        "saved": [_saved_out(row) for row in db.scalars(select(CameraPreset).order_by(CameraPreset.name)).all()],
        "countries": sorted(graphics.countries()),
    }


@router.post("/camera/presets", status_code=201)
def save_camera_preset(payload: SavedPresetCreate, db: Session = Depends(get_session)) -> dict:
    """Keep a camera move for other maps. Saving under an existing name replaces that preset."""
    row = db.scalar(select(CameraPreset).where(CameraPreset.name == payload.name))
    if row is None:
        if db.query(CameraPreset).count() >= MAX_SAVED_PRESETS:
            raise HTTPException(422, {"code": "presets_limit", "message": f"At most {MAX_SAVED_PRESETS} camera presets can be saved"})
        row = CameraPreset(name=payload.name)
        db.add(row)
    row.camera = payload.camera.model_dump()
    db.commit()
    return _saved_out(row)


@router.delete("/camera/presets/{preset_id}", status_code=204)
def delete_camera_preset(preset_id: int, db: Session = Depends(get_session)) -> None:
    db.delete(_require_saved(preset_id, db))
    db.commit()


@router.post("/scenes/{scene_id}/camera/preset")
def build_camera(scene_id: int, payload: PresetRequest, project_id: int = Query(..., ge=1), db: Session = Depends(get_session)) -> dict:
    """Keyframes for a built-in preset, fitted to this map. Nothing is saved until the user saves the scene."""
    scene = require_scene(scene_id, project_id, db, load_children=True)

    def chosen_first(rows: list, wanted: int | None) -> list:
        if wanted is not None and all(row.id != wanted for row in rows):
            raise HTTPException(404, {"code": "feature_not_found", "message": "The chosen item is not on this map"})
        return sorted(rows, key=lambda row: row.id != wanted) if wanted else rows

    country = None
    if payload.country:
        country = graphics.countries().get(payload.country)
        if country is None:
            raise missing_error("country")
    try:
        keyframes = camera.build_preset(
            payload.preset, frame=output_size(require_project(project_id, db).aspect_ratio, 1080), duration=payload.duration_ms, country=country,
            regions=[points for region in chosen_first([row for row in scene.regions if row.visible], payload.region_id) if (points := graphics.region_points(region.geojson))],
            routes=[[camera.unit(point[0], point[1]) for point in route.points] for route in chosen_first(list(scene.routes), payload.route_id)],
            markers=[camera.unit(marker.longitude, marker.latitude) for marker in chosen_first([row for row in scene.markers if row.visible], payload.marker_id)],
        )
    except camera.PresetError as exc:
        raise HTTPException(422, {"code": "preset_not_possible", "message": str(exc)}) from exc
    return Camera(keyframes=keyframes).model_dump()


@router.post("/scenes/{scene_id}/camera/saved/{preset_id}")
def apply_saved_camera(scene_id: int, preset_id: int, payload: SavedPresetApply, project_id: int = Query(..., ge=1), db: Session = Depends(get_session)) -> dict:
    scene, keyframes = require_scene(scene_id, project_id, db), _require_saved(preset_id, db).camera["keyframes"]
    if payload.recentre:
        keyframes = camera.recentre(keyframes, scene.center_lat, scene.center_lon)
    return Camera(keyframes=keyframes).model_dump()


# ── Markers ───────────────────────────────────────────────────────────────────

@router.post("/scenes/{scene_id}/markers", status_code=201)
def create_marker(
    scene_id: int,
    payload: GeoMarkerCreate,
    project_id: int = Query(..., ge=1),
    db: Session = Depends(get_session),
) -> dict:
    require_scene(scene_id, project_id, db)
    validate_feature_links(
        project_id,
        db,
        place_id=payload.place_id,
        claim_id=payload.claim_id,
        source_id=payload.source_id,
    )
    validate_scene_layer(scene_id, payload.layer_id, db)
    count = db.query(GeoMarker).filter(GeoMarker.scene_id == scene_id).count()
    if count >= MAX_MARKERS_PER_SCENE:
        raise HTTPException(
            422,
            {"code": "markers_limit", "message": f"Scene may not exceed {MAX_MARKERS_PER_SCENE} markers"},
        )
    marker = GeoMarker(scene_id=scene_id, **payload.model_dump())
    db.add(marker)
    db.commit()
    return marker_out(require_marker(marker.id, project_id, db))


@router.patch("/markers/{marker_id}")
def update_marker(
    marker_id: int,
    payload: GeoMarkerUpdate,
    project_id: int = Query(..., ge=1),
    db: Session = Depends(get_session),
) -> dict:
    marker = require_marker(marker_id, project_id, db)
    ensure_marker_unlocked(marker, db)
    fields = payload.model_fields_set
    validate_feature_links(
        project_id,
        db,
        place_id=payload.place_id if "place_id" in fields else None,
        claim_id=payload.claim_id if "claim_id" in fields else None,
        source_id=payload.source_id if "source_id" in fields else None,
    )
    if "layer_id" in fields:
        validate_scene_layer(marker.scene_id, payload.layer_id, db)
    apply_patch(marker, payload, {"label", "latitude", "longitude", "category", "color", "size", "visible", "layer_id"})
    db.commit()
    return marker_out(require_marker(marker_id, project_id, db))


@router.delete("/markers/{marker_id}", status_code=204)
def delete_marker(marker_id: int, project_id: int = Query(..., ge=1), db: Session = Depends(get_session)) -> None:
    marker = require_marker(marker_id, project_id, db)
    ensure_marker_unlocked(marker, db)
    db.delete(marker)
    db.commit()


# ── Routes ────────────────────────────────────────────────────────────────────

@router.post("/scenes/{scene_id}/routes", status_code=201)
def create_route(
    scene_id: int,
    payload: GeoRouteCreate,
    project_id: int = Query(..., ge=1),
    db: Session = Depends(get_session),
) -> dict:
    require_scene(scene_id, project_id, db)
    validate_feature_links(project_id, db, claim_id=payload.claim_id, source_id=payload.source_id)
    count = db.query(GeoRoute).filter(GeoRoute.scene_id == scene_id).count()
    if count >= MAX_ROUTES_PER_SCENE:
        raise HTTPException(
            422,
            {"code": "routes_limit", "message": f"Scene may not exceed {MAX_ROUTES_PER_SCENE} routes"},
        )
    route = GeoRoute(scene_id=scene_id, **payload.model_dump())
    db.add(route)
    db.commit()
    return route_out(require_route(route.id, project_id, db))


@router.patch("/routes/{route_id}")
def update_route(
    route_id: int,
    payload: GeoRouteUpdate,
    project_id: int = Query(..., ge=1),
    db: Session = Depends(get_session),
) -> dict:
    route = require_route(route_id, project_id, db)
    fields = payload.model_fields_set
    validate_feature_links(
        project_id,
        db,
        claim_id=payload.claim_id if "claim_id" in fields else None,
        source_id=payload.source_id if "source_id" in fields else None,
    )
    apply_patch(route, payload, {"name", "route_type", "color", "width", "line_style", "points", "animation_meta"})
    db.commit()
    return route_out(require_route(route_id, project_id, db))


@router.delete("/routes/{route_id}", status_code=204)
def delete_route(route_id: int, project_id: int = Query(..., ge=1), db: Session = Depends(get_session)) -> None:
    route = require_route(route_id, project_id, db)
    db.delete(route)
    db.commit()


# ── Regions ───────────────────────────────────────────────────────────────────

@router.post("/scenes/{scene_id}/regions", status_code=201)
def create_region(
    scene_id: int,
    payload: GeoRegionCreate,
    project_id: int = Query(..., ge=1),
    db: Session = Depends(get_session),
) -> dict:
    require_scene(scene_id, project_id, db)
    validate_feature_links(
        project_id,
        db,
        place_id=payload.place_id,
        claim_id=payload.claim_id,
        source_id=payload.source_id,
    )
    count = db.query(GeoRegion).filter(GeoRegion.scene_id == scene_id).count()
    if count >= MAX_REGIONS_PER_SCENE:
        raise HTTPException(
            422,
            {"code": "regions_limit", "message": f"Scene may not exceed {MAX_REGIONS_PER_SCENE} regions"},
        )
    region = GeoRegion(scene_id=scene_id, **payload.model_dump())
    db.add(region)
    db.commit()
    return region_out(require_region(region.id, project_id, db))


@router.patch("/regions/{region_id}")
def update_region(
    region_id: int,
    payload: GeoRegionUpdate,
    project_id: int = Query(..., ge=1),
    db: Session = Depends(get_session),
) -> dict:
    region = require_region(region_id, project_id, db)
    fields = payload.model_fields_set
    validate_feature_links(
        project_id,
        db,
        place_id=payload.place_id if "place_id" in fields else None,
        claim_id=payload.claim_id if "claim_id" in fields else None,
        source_id=payload.source_id if "source_id" in fields else None,
    )
    apply_patch(
        region,
        payload,
        {"name", "region_type", "boundary_status", "geojson", "fill_color", "fill_opacity", "stroke_color", "stroke_width", "visible"},
    )
    db.commit()
    return region_out(require_region(region_id, project_id, db))


@router.delete("/regions/{region_id}", status_code=204)
def delete_region(region_id: int, project_id: int = Query(..., ge=1), db: Session = Depends(get_session)) -> None:
    region = require_region(region_id, project_id, db)
    db.delete(region)
    db.commit()


# ── Layers ────────────────────────────────────────────────────────────────────

@router.post("/scenes/{scene_id}/layers", status_code=201)
def create_layer(
    scene_id: int,
    payload: GeoLayerCreate,
    project_id: int = Query(..., ge=1),
    db: Session = Depends(get_session),
) -> dict:
    require_scene(scene_id, project_id, db)
    count = db.query(GeoLayer).filter(GeoLayer.scene_id == scene_id).count()
    if count >= MAX_LAYERS_PER_SCENE:
        raise HTTPException(
            422,
            {"code": "layers_limit", "message": f"Scene may not exceed {MAX_LAYERS_PER_SCENE} layers"},
        )
    layer = GeoLayer(scene_id=scene_id, **payload.model_dump())
    db.add(layer)
    db.commit()
    db.refresh(layer)
    return layer_out(layer)


@router.patch("/layers/{layer_id}")
def update_layer(
    layer_id: int,
    payload: GeoLayerUpdate,
    project_id: int = Query(..., ge=1),
    db: Session = Depends(get_session),
) -> dict:
    layer = require_layer(layer_id, project_id, db)
    fields = payload.model_fields_set
    if layer.locked and fields != {"locked"}:
        raise HTTPException(409, {"code": "layer_locked", "message": "Unlock this layer before editing its properties"})
    apply_patch(layer, payload, {"name", "layer_type", "visible", "ordering", "opacity", "style_config", "locked"})
    db.commit()
    db.refresh(layer)
    return layer_out(layer)


@router.post("/scenes/{scene_id}/layers/reorder")
def reorder_layers(
    scene_id: int,
    payload: GeoLayerReorder,
    project_id: int = Query(..., ge=1),
    db: Session = Depends(get_session),
) -> list[dict]:
    return reorder_scene_layers(scene_id, project_id, payload.layer_ids, db)


@router.delete("/layers/{layer_id}", status_code=204)
def delete_layer(layer_id: int, project_id: int = Query(..., ge=1), db: Session = Depends(get_session)) -> None:
    layer = require_layer(layer_id, project_id, db)
    if layer.locked:
        raise HTTPException(409, {"code": "layer_locked", "message": "Unlock this layer before deleting it"})
    db.delete(layer)
    db.commit()
