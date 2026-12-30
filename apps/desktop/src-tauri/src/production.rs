//! Video production commands (Phases 6 to 8).
//!
//! File paths stay on this side of the IPC boundary: the web view can ask for a file dialog, but it can
//! neither name a file to import nor learn where a file is stored.

use crate::{BackendManager, blocking};
use reqwest::Method;
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use std::{
    fs,
    path::{Path, PathBuf},
    time::Duration,
};
use tauri::http::{Request, Response, StatusCode, header};

const REQUEST_TIMEOUT: Duration = Duration::from_secs(90);
const IMPORT_TIMEOUT: Duration = Duration::from_secs(60 * 60);
/// Media is streamed to the web view in slices so a long video is never held in memory.
const MAX_SLICE: u64 = 4 * 1024 * 1024;
const MAX_CLIPS_PER_TRACK: usize = 2_000;
const MAX_CHAPTERS: usize = 200;
const MEDIA_EXTENSIONS: [&str; 23] = [
    "png", "jpg", "jpeg", "webp", "mp4", "mov", "m4v", "mkv", "webm", "avi", "wmv", "mpg", "mpeg",
    "ts", "mp3", "wav", "aac", "m4a", "flac", "ogg", "opus", "wma", "srt",
];

#[derive(Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlacementInput {
    scale: f64,
    x: f64,
    y: f64,
}

#[derive(Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EffectsInput {
    placement: PlacementInput,
    move_to: Option<PlacementInput>,
    easing: String,
    opacity: f64,
    brightness: i64,
    contrast: i64,
    saturation: i64,
    temperature: i64,
    look: String,
    transition: String,
}

#[derive(Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct HistoryInput {
    start: i64,
    end: i64,
    from_year: i64,
    to_year: i64,
}

#[derive(Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TextStyleInput {
    preset: String,
    font: String,
    size: i64,
    detail_size: i64,
    color: String,
    bold: bool,
    italic: bool,
    align: String,
    anchor: String,
    x: f64,
    y: f64,
    width: i64,
    background: String,
    background_color: String,
    background_opacity: f64,
    history: Option<HistoryInput>,
}

#[derive(Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ClipInput {
    uid: String,
    kind: String,
    asset_id: Option<i64>,
    storyboard_scene_id: Option<i64>,
    geo_scene_id: Option<i64>,
    narration_segment_id: Option<i64>,
    label: String,
    text: String,
    start_ms: i64,
    duration_ms: i64,
    source_in_ms: i64,
    volume: f64,
    muted: bool,
    fade_in_ms: i64,
    fade_out_ms: i64,
    crossfade_ms: i64,
    fit: String,
    effects: EffectsInput,
    text_style: Option<TextStyleInput>,
}

#[derive(Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TrackInput {
    uid: String,
    kind: String,
    name: String,
    hidden: bool,
    muted: bool,
    locked: bool,
    volume: f64,
    role: String,
    duck: bool,
    clips: Vec<ClipInput>,
}

#[derive(Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChapterInput {
    uid: String,
    title: String,
    start_ms: i64,
}

#[derive(Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SubtitleStyleInput {
    font_size: i64,
    color: String,
    background: String,
    background_color: String,
    position: String,
}

#[derive(Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExportSettingsInput {
    resolution: String,
    fps: i64,
    quality: String,
}

#[derive(Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TimelineInput {
    revision: i64,
    name: String,
    subtitle_style: SubtitleStyleInput,
    export_settings: ExportSettingsInput,
    tracks: Vec<TrackInput>,
    chapters: Vec<ChapterInput>,
}

fn timeline_error(timeline: &TimelineInput) -> Option<&'static str> {
    if timeline.name.trim().is_empty() || timeline.name.chars().count() > 200 {
        return Some("Timeline name must be between 1 and 200 characters");
    }
    if timeline
        .tracks
        .iter()
        .any(|track| track.clips.len() > MAX_CLIPS_PER_TRACK)
    {
        return Some("A track can hold at most 2,000 clips");
    }
    if timeline.chapters.len() > MAX_CHAPTERS {
        return Some("A timeline can hold at most 200 chapters");
    }
    if timeline
        .chapters
        .iter()
        .any(|chapter| chapter.start_ms < 0 || chapter.title.trim().is_empty())
    {
        return Some("A chapter needs a title and a position on the timeline");
    }
    if timeline
        .tracks
        .iter()
        .any(|track| !(0.0..=2.0).contains(&track.volume))
    {
        return Some("A track has an invalid volume");
    }
    let bad_timing = |clip: &ClipInput| {
        clip.start_ms < 0
            || clip.duration_ms <= 0
            || clip.source_in_ms < 0
            || !clip.volume.is_finite()
            || !(0.0..=2.0).contains(&clip.volume)
    };
    if timeline
        .tracks
        .iter()
        .flat_map(|track| &track.clips)
        .any(bad_timing)
    {
        return Some("A clip has an invalid position, length, or volume");
    }
    None
}

fn base(project_id: i64) -> String {
    format!("/api/v1/projects/{project_id}/production")
}

fn get(manager: &BackendManager, project_id: i64, path: &str) -> Result<Value, String> {
    manager.api_request(
        Method::GET,
        &format!("{}{path}", base(project_id)),
        &[],
        None,
    )
}

type Manager<'a> = tauri::State<'a, BackendManager>;

#[tauri::command(async)]
pub fn production_engine_status(manager: Manager, project_id: i64) -> Result<Value, String> {
    get(&manager, project_id, "/engine")
}

#[tauri::command(async)]
pub fn production_fonts(manager: Manager, project_id: i64) -> Result<Value, String> {
    get(&manager, project_id, "/fonts")
}

#[tauri::command(async)]
pub fn production_sources(manager: Manager, project_id: i64) -> Result<Value, String> {
    get(&manager, project_id, "/sources")
}

#[tauri::command(async)]
pub fn list_media_assets(manager: Manager, project_id: i64) -> Result<Value, String> {
    get(&manager, project_id, "/assets")
}

/// Lets the user pick files natively, then imports them one by one.
///
/// `rfd` is used directly because Tauri's dialog plugin replaces `window.confirm` with an asynchronous
/// version, which would silently defeat the app's existing delete confirmations.
#[tauri::command(async)]
pub fn import_media_assets(
    window: tauri::WebviewWindow,
    manager: Manager,
    project_id: i64,
) -> Result<Value, String> {
    let picked = blocking(|| {
        rfd::FileDialog::new()
            .set_title("Import media into this project")
            .add_filter("Supported media", &MEDIA_EXTENSIONS)
            .set_parent(&window)
            .pick_files()
            .unwrap_or_default()
    });
    let mut imported: Vec<Value> = Vec::new();
    let mut failed: Vec<Value> = Vec::new();
    for path in picked {
        let name = display_name(&path);
        let result = manager.api_request_within::<Value>(
            IMPORT_TIMEOUT,
            Method::POST,
            &format!("{}/assets", base(project_id)),
            &[],
            Some(json!({"path": path.to_string_lossy()})),
        );
        match result {
            Ok(asset) => imported.push(asset),
            Err(message) => failed.push(json!({"name": name, "message": message})),
        }
    }
    Ok(json!({"imported": imported, "failed": failed}))
}

fn display_name(path: &Path) -> String {
    path.file_name()
        .map(|name| name.to_string_lossy().into_owned())
        .unwrap_or_else(|| "Selected file".into())
}

#[tauri::command(async)]
pub fn delete_media_asset(
    manager: Manager,
    project_id: i64,
    asset_id: i64,
    force: bool,
) -> Result<(), String> {
    manager.api_request(
        Method::DELETE,
        &format!("{}/assets/{asset_id}", base(project_id)),
        &[("force".into(), force.to_string())],
        None,
    )
}

#[tauri::command(async)]
pub fn media_asset_cues(manager: Manager, project_id: i64, asset_id: i64) -> Result<Value, String> {
    get(&manager, project_id, &format!("/assets/{asset_id}/cues"))
}

#[tauri::command(async)]
pub fn list_production_timelines(manager: Manager, project_id: i64) -> Result<Value, String> {
    get(&manager, project_id, "/timelines")
}

#[tauri::command(async)]
pub fn create_production_timeline(
    manager: Manager,
    project_id: i64,
    name: String,
) -> Result<Value, String> {
    if name.trim().is_empty() || name.chars().count() > 200 {
        return Err("Timeline name must be between 1 and 200 characters".into());
    }
    manager.api_request(
        Method::POST,
        &format!("{}/timelines", base(project_id)),
        &[],
        Some(json!({"name": name})),
    )
}

#[tauri::command(async)]
pub fn get_production_timeline(
    manager: Manager,
    project_id: i64,
    timeline_id: i64,
) -> Result<Value, String> {
    get(&manager, project_id, &format!("/timelines/{timeline_id}"))
}

#[tauri::command(async)]
pub fn save_production_timeline(
    manager: Manager,
    project_id: i64,
    timeline_id: i64,
    payload: TimelineInput,
) -> Result<Value, String> {
    if let Some(error) = timeline_error(&payload) {
        return Err(error.into());
    }
    let body = serde_json::to_value(payload).map_err(|_| "Invalid timeline".to_string())?;
    manager.api_request(
        Method::PUT,
        &format!("{}/timelines/{timeline_id}", base(project_id)),
        &[],
        Some(body),
    )
}

#[tauri::command(async)]
pub fn delete_production_timeline(
    manager: Manager,
    project_id: i64,
    timeline_id: i64,
) -> Result<(), String> {
    manager.api_request(
        Method::DELETE,
        &format!("{}/timelines/{timeline_id}", base(project_id)),
        &[],
        None,
    )
}

#[tauri::command(async)]
pub fn start_production_render(
    manager: Manager,
    project_id: i64,
    timeline_id: i64,
    preview: bool,
    start_ms: Option<i64>,
    end_ms: Option<i64>,
) -> Result<Value, String> {
    let start = start_ms.unwrap_or(0);
    if start < 0 || end_ms.is_some_and(|end| end <= start) {
        return Err("The preview range is invalid".into());
    }
    manager.api_request(
        Method::POST,
        &format!("{}/timelines/{timeline_id}/renders", base(project_id)),
        &[],
        Some(json!({"kind": if preview { "preview" } else { "final" }, "start_ms": start, "end_ms": end_ms})),
    )
}

#[tauri::command(async)]
pub fn list_production_renders(manager: Manager, project_id: i64) -> Result<Value, String> {
    get(&manager, project_id, "/renders")
}

#[tauri::command(async)]
pub fn get_production_render(
    manager: Manager,
    project_id: i64,
    job_id: i64,
) -> Result<Value, String> {
    get(&manager, project_id, &format!("/renders/{job_id}"))
}

#[tauri::command(async)]
pub fn cancel_production_render(
    manager: Manager,
    project_id: i64,
    job_id: i64,
) -> Result<Value, String> {
    manager.api_request(
        Method::POST,
        &format!("{}/renders/{job_id}/cancel", base(project_id)),
        &[],
        None,
    )
}

#[tauri::command(async)]
pub fn delete_production_render(
    manager: Manager,
    project_id: i64,
    job_id: i64,
) -> Result<(), String> {
    manager.api_request(
        Method::DELETE,
        &format!("{}/renders/{job_id}", base(project_id)),
        &[],
        None,
    )
}

fn render_location(
    manager: &BackendManager,
    project_id: i64,
    job_id: i64,
) -> Result<String, String> {
    get(manager, project_id, &format!("/renders/{job_id}/location"))?
        .get("path")
        .and_then(Value::as_str)
        .map(str::to_owned)
        .ok_or_else(|| "The rendered video could not be located".into())
}

#[tauri::command(async)]
pub fn reveal_production_render(
    manager: Manager,
    project_id: i64,
    job_id: i64,
) -> Result<(), String> {
    let path = render_location(&manager, project_id, job_id)?;
    reveal(&path)
}

#[cfg(windows)]
fn reveal(path: &str) -> Result<(), String> {
    use std::os::windows::process::CommandExt;
    // Explorer needs the quotes inside this argument. Windows file names cannot contain a quote.
    std::process::Command::new("explorer.exe")
        .raw_arg(format!("/select,\"{path}\""))
        .spawn()
        .map(|_| ())
        .map_err(|_| "The folder could not be opened".into())
}

#[cfg(not(windows))]
fn reveal(_path: &str) -> Result<(), String> {
    Err("Opening the folder is only available on Windows".into())
}

/// Copies a finished video to a place the user picks. Returns false when the dialog is dismissed.
#[tauri::command(async)]
pub fn export_production_render(
    window: tauri::WebviewWindow,
    manager: Manager,
    project_id: i64,
    job_id: i64,
    suggested_name: String,
) -> Result<bool, String> {
    let source = render_location(&manager, project_id, job_id)?;
    let filter = ("MP4 video".to_string(), vec!["mp4".into()]);
    save_copy(&window, &source, &suggested_name, "mp4", filter)
}

type Filter = (String, Vec<String>);

pub fn pick_file(
    window: &tauri::WebviewWindow,
    title: &str,
    kind: &str,
    extensions: &[&str],
) -> Option<PathBuf> {
    blocking(|| {
        rfd::FileDialog::new()
            .set_title(title)
            .add_filter(kind, extensions)
            .set_parent(window)
            .pick_file()
    })
}

pub fn save_copy(
    window: &tauri::WebviewWindow,
    source: &str,
    name: &str,
    extension: &str,
    filter: Filter,
) -> Result<bool, String> {
    save_dialog(window, name, extension, filter, |target| {
        fs::copy(source, target).map(|_| ())
    })
}

/// Asks where to save, then writes. Returns false when the dialog is dismissed.
pub fn save_dialog(
    window: &tauri::WebviewWindow,
    name: &str,
    extension: &str,
    (kind, extensions): Filter,
    write: impl FnOnce(&Path) -> std::io::Result<()>,
) -> Result<bool, String> {
    blocking(|| {
        let Some(target) = rfd::FileDialog::new()
            .set_title("Save as")
            .set_file_name(safe_file_name(name, extension))
            .add_filter(kind, &extensions)
            .set_parent(window)
            .save_file()
        else {
            return Ok(false);
        };
        write_whole(&target, write).map(|()| true)
    })
}

/// An existing file is only replaced once the whole new one has been written.
fn write_whole(
    target: &Path,
    write: impl FnOnce(&Path) -> std::io::Result<()>,
) -> Result<(), String> {
    let mut partial = target.as_os_str().to_owned();
    partial.push(".partial");
    let partial = PathBuf::from(partial);
    write(&partial)
        .and_then(|()| fs::rename(&partial, target))
        .map_err(|_| {
            let _ = fs::remove_file(&partial);
            "The file could not be saved there. Check the free space and permissions.".into()
        })
}

fn safe_file_name(name: &str, extension: &str) -> String {
    let cleaned: String = name
        .chars()
        .map(|c| {
            if c.is_control() || r#"<>:"/\|?*"#.contains(c) {
                '-'
            } else {
                c
            }
        })
        .take(120)
        .collect();
    let cleaned = cleaned.trim_matches([' ', '.', '-']);
    format!(
        "{}.{extension}",
        if cleaned.is_empty() {
            "GeoChronicle"
        } else {
            cleaned
        }
    )
}

// ── gcmedia:// ───────────────────────────────────────────────────────────────

/// Maps `/{project}/{kind}/{id}` to the matching backend route. Anything else is refused.
fn media_route(path: &str) -> Option<String> {
    let mut parts = path.trim_start_matches('/').split('/');
    let number = |text: &str| text.parse::<i64>().ok().filter(|value| *value > 0);
    let project = number(parts.next()?)?;
    let kind = parts.next()?;
    let id = number(parts.next()?)?;
    if parts.next().is_some() {
        return None;
    }
    if let Some(part) = match kind {
        "generated" => Some("content"),
        "generated-thumbnail" => Some("thumbnail"),
        _ => None,
    } {
        return Some(format!(
            "/api/v1/projects/{project}/generation/files/{id}/{part}"
        ));
    }
    let route = match kind {
        "asset" => format!("/assets/{id}/content"),
        "thumbnail" => format!("/assets/{id}/thumbnail"),
        "geo" | "storyboard" => format!("/stills/{kind}/{id}"),
        "render" => format!("/renders/{id}/content"),
        _ => return None,
    };
    Some(format!("{}{route}", base(project)))
}

/// Limits a requested byte range to one slice; the media element then asks for the next one.
fn bounded_range(range: &str) -> Option<String> {
    let (start, end) = range.trim().strip_prefix("bytes=")?.split_once('-')?;
    if start.is_empty() {
        let suffix = end.parse::<u64>().ok()?.min(MAX_SLICE);
        return Some(format!("bytes=-{suffix}"));
    }
    let start = start.parse::<u64>().ok()?;
    let limit = start.checked_add(MAX_SLICE - 1)?;
    let end = if end.is_empty() {
        limit
    } else {
        end.parse::<u64>().ok()?.min(limit)
    };
    (end >= start).then(|| format!("bytes={start}-{end}"))
}

pub fn media_response(manager: &BackendManager, request: &Request<Vec<u8>>) -> Response<Vec<u8>> {
    fetch_media(manager, request).unwrap_or_else(|status| {
        let mut response = Response::new(Vec::new());
        *response.status_mut() = status;
        response
    })
}

fn fetch_media(
    manager: &BackendManager,
    request: &Request<Vec<u8>>,
) -> Result<Response<Vec<u8>>, StatusCode> {
    let route = media_route(request.uri().path()).ok_or(StatusCode::NOT_FOUND)?;
    let (port, token) = manager
        .endpoint()
        .map_err(|_| StatusCode::SERVICE_UNAVAILABLE)?;
    let mut upstream = manager
        .http
        .get(format!("http://127.0.0.1:{port}{route}"))
        .timeout(REQUEST_TIMEOUT)
        .header("X-Geo-Token", token);
    if let Some(range) = request.headers().get(header::RANGE) {
        let range = range
            .to_str()
            .ok()
            .and_then(bounded_range)
            .ok_or(StatusCode::RANGE_NOT_SATISFIABLE)?;
        upstream = upstream.header(header::RANGE, range);
    }
    let reply = upstream.send().map_err(|_| StatusCode::BAD_GATEWAY)?;
    let mut response = Response::builder()
        .status(reply.status())
        .header(header::CACHE_CONTROL, "no-cache")
        .header(header::X_CONTENT_TYPE_OPTIONS, "nosniff");
    for name in [
        header::CONTENT_TYPE,
        header::CONTENT_RANGE,
        header::ACCEPT_RANGES,
    ] {
        if let Some(value) = reply.headers().get(&name) {
            response = response.header(name, value);
        }
    }
    let body = reply.bytes().map_err(|_| StatusCode::BAD_GATEWAY)?.to_vec();
    response.body(body).map_err(|_| StatusCode::BAD_GATEWAY)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn media_urls_reach_only_known_project_routes() {
        assert_eq!(
            media_route("/7/asset/3").as_deref(),
            Some("/api/v1/projects/7/production/assets/3/content")
        );
        assert_eq!(
            media_route("/7/geo/3").as_deref(),
            Some("/api/v1/projects/7/production/stills/geo/3")
        );
        assert_eq!(
            media_route("/7/generated/3").as_deref(),
            Some("/api/v1/projects/7/generation/files/3/content")
        );
        for path in [
            "/",
            "/7/asset",
            "/7/asset/3/extra",
            "/7/location/3",
            "/7/asset/../3",
            "/7/asset/-3",
            "/x/asset/3",
            "/0/asset/3",
            "/7/asset/3%2Fcues",
            "//7/asset/3?x",
        ] {
            assert_eq!(media_route(path), None, "{path}");
        }
    }

    #[test]
    fn byte_ranges_are_bounded_and_validated() {
        assert_eq!(
            bounded_range("bytes=0-").as_deref(),
            Some("bytes=0-4194303")
        );
        assert_eq!(
            bounded_range("bytes=100-199").as_deref(),
            Some("bytes=100-199")
        );
        assert_eq!(
            bounded_range("bytes=5-99999999").as_deref(),
            Some("bytes=5-4194308")
        );
        assert_eq!(bounded_range("bytes=-500").as_deref(), Some("bytes=-500"));
        for range in [
            "bytes=9-3",
            "items=0-1",
            "bytes=a-b",
            "bytes=0-1,4-5",
            "bytes=18446744073709551615-",
        ] {
            assert_eq!(bounded_range(range), None, "{range}");
        }
    }

    #[test]
    fn a_failed_save_leaves_the_existing_file_alone() {
        let target = std::env::temp_dir().join(format!("gc-save-{}.json", std::process::id()));
        write_whole(&target, |path| fs::write(path, "first")).unwrap();
        let failed = write_whole(&target, |path| {
            fs::write(path, "half")?;
            Err(std::io::Error::other("disk full"))
        });
        assert!(failed.is_err());
        assert_eq!(fs::read_to_string(&target).unwrap(), "first");
        assert!(!PathBuf::from(format!("{}.partial", target.display())).exists());
        fs::remove_file(target).unwrap();
    }

    #[test]
    fn exported_names_are_valid_windows_file_names() {
        assert_eq!(
            safe_file_name("Partition: 1947/48?", "mp4"),
            "Partition- 1947-48.mp4"
        );
        assert_eq!(safe_file_name("..\\..\\", "json"), "GeoChronicle.json");
        assert_eq!(safe_file_name("تقسیم", "mp4"), "تقسیم.mp4");
    }

    fn timeline(clip: Value) -> Result<TimelineInput, serde_json::Error> {
        serde_json::from_value(json!({
            "revision": 1, "name": "Main",
            "subtitle_style": {"font_size": 48, "color": "#ffffff", "background": "box", "background_color": "#000000", "position": "bottom"},
            "export_settings": {"resolution": "720p", "fps": 25, "quality": "draft"},
            "tracks": [{"uid": "visual-main", "kind": "visual", "name": "V1", "hidden": false, "muted": false, "locked": true, "volume": 0.5, "role": "standard", "duck": false, "clips": [clip]}],
            "chapters": [{"uid": "chapter-1", "title": "Origins", "start_ms": 0}]
        }))
    }

    fn clip() -> Value {
        json!({"uid": "clip-0001", "kind": "asset", "asset_id": 1, "storyboard_scene_id": null, "geo_scene_id": null, "narration_segment_id": null, "label": "", "text": "",
            "start_ms": 0, "duration_ms": 100, "source_in_ms": 0, "volume": 1.0, "muted": false, "fade_in_ms": 0, "fade_out_ms": 0, "crossfade_ms": 0, "fit": "contain",
            "effects": {"placement": {"scale": 1.5, "x": 0.0, "y": -10.0}, "move_to": {"scale": 1.0, "x": 0.0, "y": 0.0}, "easing": "smooth", "opacity": 1.0,
                "brightness": 0, "contrast": 0, "saturation": 0, "temperature": 0, "look": "none", "transition": "crossfade"},
            "text_style": null})
    }

    #[test]
    fn timelines_are_checked_before_reaching_the_backend() {
        let valid = timeline(clip()).unwrap();
        assert_eq!(timeline_error(&valid), None);
        assert_eq!(
            serde_json::to_value(&valid).unwrap()["tracks"][0]["clips"][0],
            clip()
        );
        for (field, value) in [
            ("start_ms", json!(-1)),
            ("duration_ms", json!(0)),
            ("volume", json!(9.0)),
        ] {
            let mut bad = clip();
            bad[field] = value;
            assert!(timeline_error(&timeline(bad).unwrap()).is_some(), "{field}");
        }
        let mut unknown = clip();
        unknown["path"] = json!("C:/secret");
        assert!(timeline(unknown).is_err());
        let mut hidden = clip();
        hidden["effects"]["filter"] = json!("movie=C:/secret");
        assert!(timeline(hidden).is_err());
    }

    #[test]
    fn titles_chapters_and_track_volumes_are_checked() {
        let mut title = clip();
        title["kind"] = json!("text");
        title["text_style"] = json!({"preset": "history", "font": "Georgia", "size": 48, "detail_size": 60, "color": "#ffffff", "bold": false, "italic": true, "align": "center",
            "anchor": "bottom", "x": 50.0, "y": 80.0, "width": 80, "background": "none", "background_color": "#c4a568", "background_opacity": 0.7,
            "history": {"start": -500, "end": 500, "from_year": -44, "to_year": 14}});
        let mut valid = timeline(title.clone()).unwrap();
        assert_eq!(timeline_error(&valid), None);
        assert_eq!(
            serde_json::to_value(&valid).unwrap()["tracks"][0]["clips"][0],
            title
        );
        valid.tracks[0].volume = f64::NAN;
        assert!(timeline_error(&valid).is_some());
        valid.tracks[0].volume = 1.0;
        valid.chapters[0].title = " ".into();
        assert!(timeline_error(&valid).is_some());
    }

    #[test]
    fn media_requests_report_a_disconnected_backend() {
        let manager = BackendManager::new(crate::Runtime::locate());
        let request = Request::builder()
            .uri("http://gcmedia.localhost/1/asset/1")
            .body(Vec::new())
            .unwrap();
        assert_eq!(
            media_response(&manager, &request).status(),
            StatusCode::SERVICE_UNAVAILABLE
        );
    }
}
