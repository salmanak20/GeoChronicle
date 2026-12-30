//! AI generation and text tasks, map cameras, timeline templates, and database care (Phases 8 and 9).
//!
//! As elsewhere, file paths stay on this side: files are picked and saved through native dialogs. API keys
//! pass through once on their way to Windows Credential Manager and are never read back.

use crate::{BackendManager, BackendStatus, production};
use reqwest::Method;
use serde_json::{Value, json};
use std::{fs, time::Duration};

type Manager<'a> = tauri::State<'a, BackendManager>;

const API: &str = "/api/v1";
const COPY_TIMEOUT: Duration = Duration::from_secs(10 * 60);
const MAX_TEMPLATE_BYTES: u64 = 5 * 1024 * 1024;

fn call(
    manager: &BackendManager,
    method: Method,
    path: String,
    body: Option<Value>,
) -> Result<Value, String> {
    manager.api_request(method, &format!("{API}{path}"), &[], body)
}

/// Names become part of an address, so only plain ones are let through.
fn plain(name: &str) -> Result<&str, String> {
    let valid = !name.is_empty()
        && name.len() <= 60
        && name
            .bytes()
            .all(|c| c.is_ascii_alphanumeric() || c == b'-' || c == b'_');
    valid
        .then_some(name)
        .ok_or_else(|| "That name is not valid".into())
}

// ── AI providers ─────────────────────────────────────────────────────────────

#[tauri::command(async)]
pub fn ai_providers(manager: Manager) -> Result<Value, String> {
    call(&manager, Method::GET, "/ai/providers".into(), None)
}

#[tauri::command(async)]
pub fn set_ai_provider_enabled(
    manager: Manager,
    provider: String,
    enabled: bool,
) -> Result<Value, String> {
    let path = format!("/ai/providers/{}", plain(&provider)?);
    call(
        &manager,
        Method::PATCH,
        path,
        Some(json!({"enabled": enabled})),
    )
}

#[tauri::command(async)]
pub fn check_ai_provider(manager: Manager, provider: String) -> Result<Value, String> {
    let path = format!("/ai/providers/{}/check", plain(&provider)?);
    call(&manager, Method::POST, path, None)
}

#[tauri::command(async)]
pub fn ai_voices(manager: Manager, provider: String) -> Result<Value, String> {
    let path = format!("/ai/providers/{}/voices", plain(&provider)?);
    call(&manager, Method::GET, path, None)
}

#[tauri::command(async)]
pub fn set_ai_default(
    manager: Manager,
    kind: String,
    choice: Option<Value>,
) -> Result<Value, String> {
    let body = json!({"kind": kind, "choice": choice});
    call(&manager, Method::PUT, "/ai/defaults".into(), Some(body))
}

#[tauri::command(async)]
pub fn save_ai_credential(manager: Manager, name: String, key: String) -> Result<(), String> {
    let path = format!("/ai/credentials/{}", plain(&name)?);
    call(
        &manager,
        Method::PUT,
        path,
        Some(json!({"key": key.trim()})),
    )
    .map(|_| ())
}

#[tauri::command(async)]
pub fn delete_ai_credential(manager: Manager, name: String) -> Result<(), String> {
    let path = format!("/ai/credentials/{}", plain(&name)?);
    call(&manager, Method::DELETE, path, None).map(|_| ())
}

// ── AI engine ────────────────────────────────────────────────────────────────

#[tauri::command(async)]
pub fn set_text_model(
    manager: Manager,
    task: String,
    model: Option<String>,
) -> Result<Value, String> {
    let body = json!({"task": task, "model": model});
    call(&manager, Method::PUT, "/ai/text-models".into(), Some(body))
}

#[tauri::command(async)]
pub fn ai_usage(manager: Manager) -> Result<Value, String> {
    call(&manager, Method::GET, "/ai/usage".into(), None)
}

#[tauri::command(async)]
pub fn list_ai_tasks(manager: Manager, project_id: i64) -> Result<Value, String> {
    let path = format!("/projects/{project_id}/ai/tasks");
    call(&manager, Method::GET, path, None)
}

/// Returns at once. The answer is written in the backend, which may take longer than a request waits.
#[tauri::command(async)]
pub fn start_ai_task(manager: Manager, project_id: i64, payload: Value) -> Result<Value, String> {
    let path = format!("/projects/{project_id}/ai/tasks");
    call(&manager, Method::POST, path, Some(payload))
}

#[tauri::command(async)]
pub fn cancel_ai_task(manager: Manager, project_id: i64, task_id: i64) -> Result<Value, String> {
    let path = format!("/projects/{project_id}/ai/tasks/{task_id}/cancel");
    call(&manager, Method::POST, path, None)
}

#[tauri::command(async)]
pub fn delete_ai_task(manager: Manager, project_id: i64, task_id: i64) -> Result<(), String> {
    let path = format!("/projects/{project_id}/ai/tasks/{task_id}");
    call(&manager, Method::DELETE, path, None).map(|_| ())
}

#[tauri::command(async)]
pub fn create_scene_map(manager: Manager, project_id: i64, scene_id: i64) -> Result<Value, String> {
    let path = format!("/projects/{project_id}/storyboard-scenes/{scene_id}/map");
    call(&manager, Method::POST, path, None)
}

// ── Generation ───────────────────────────────────────────────────────────────

fn generation(project_id: i64, rest: &str) -> String {
    format!("/projects/{project_id}/generation/{rest}")
}

#[tauri::command(async)]
pub fn list_generations(manager: Manager, project_id: i64) -> Result<Value, String> {
    call(&manager, Method::GET, generation(project_id, "jobs"), None)
}

#[tauri::command(async)]
pub fn create_generation(
    manager: Manager,
    project_id: i64,
    payload: Value,
) -> Result<Value, String> {
    let path = generation(project_id, "jobs");
    call(&manager, Method::POST, path, Some(payload))
}

#[tauri::command(async)]
pub fn cancel_generation(manager: Manager, project_id: i64, job_id: i64) -> Result<Value, String> {
    let path = generation(project_id, &format!("jobs/{job_id}/cancel"));
    call(&manager, Method::POST, path, None)
}

#[tauri::command(async)]
pub fn retry_generation(manager: Manager, project_id: i64, job_id: i64) -> Result<Value, String> {
    let path = generation(project_id, &format!("jobs/{job_id}/retry"));
    call(&manager, Method::POST, path, None)
}

#[tauri::command(async)]
pub fn delete_generation(manager: Manager, project_id: i64, job_id: i64) -> Result<(), String> {
    let path = generation(project_id, &format!("jobs/{job_id}"));
    call(&manager, Method::DELETE, path, None).map(|_| ())
}

#[tauri::command(async)]
pub fn import_generated_file(
    manager: Manager,
    project_id: i64,
    file_id: i64,
) -> Result<Value, String> {
    let path = format!(
        "{API}{}",
        generation(project_id, &format!("files/{file_id}/import"))
    );
    manager.api_request_within(COPY_TIMEOUT, Method::POST, &path, &[], None)
}

/// Saves a copy of a generated file where the user chooses. Returns false when the dialog is dismissed.
#[tauri::command(async)]
pub fn export_generated_file(
    window: tauri::WebviewWindow,
    manager: Manager,
    project_id: i64,
    file_id: i64,
    suggested_name: String,
) -> Result<bool, String> {
    let path = generation(project_id, &format!("files/{file_id}/location"));
    let reply = call(&manager, Method::GET, path, None)?;
    let source = reply
        .get("path")
        .and_then(Value::as_str)
        .ok_or("The generated file could not be located")?;
    let extension = source.rsplit_once('.').map_or("bin", |(_, end)| end);
    let filter = (
        extension.to_uppercase() + " file",
        [extension.to_owned()].to_vec(),
    );
    production::save_copy(&window, source, &suggested_name, extension, filter)
}

// ── Map cameras ──────────────────────────────────────────────────────────────

#[tauri::command(async)]
pub fn list_camera_presets(manager: Manager) -> Result<Value, String> {
    call(&manager, Method::GET, "/geo/camera/presets".into(), None)
}

#[tauri::command(async)]
pub fn save_camera_preset(manager: Manager, name: String, camera: Value) -> Result<Value, String> {
    let body = json!({"name": name, "camera": camera});
    call(
        &manager,
        Method::POST,
        "/geo/camera/presets".into(),
        Some(body),
    )
}

#[tauri::command(async)]
pub fn delete_camera_preset(manager: Manager, preset_id: i64) -> Result<(), String> {
    let path = format!("/geo/camera/presets/{preset_id}");
    call(&manager, Method::DELETE, path, None).map(|_| ())
}

/// Keyframes of a built-in preset, fitted to a map. The map is not changed until it is saved.
#[tauri::command(async)]
pub fn build_camera(
    manager: Manager,
    project_id: i64,
    scene_id: i64,
    payload: Value,
) -> Result<Value, String> {
    let path = format!("/geo/scenes/{scene_id}/camera/preset?project_id={project_id}");
    call(&manager, Method::POST, path, Some(payload))
}

#[tauri::command(async)]
pub fn build_saved_camera(
    manager: Manager,
    project_id: i64,
    scene_id: i64,
    preset_id: i64,
    recentre: bool,
) -> Result<Value, String> {
    let path = format!("/geo/scenes/{scene_id}/camera/saved/{preset_id}?project_id={project_id}");
    call(
        &manager,
        Method::POST,
        path,
        Some(json!({"recentre": recentre})),
    )
}

// ── Templates ────────────────────────────────────────────────────────────────

fn template(id: &str, rest: &str) -> Result<String, String> {
    Ok(format!("/templates/{}{rest}", plain(id)?))
}

#[tauri::command(async)]
pub fn list_templates(manager: Manager) -> Result<Value, String> {
    call(&manager, Method::GET, "/templates".into(), None)
}

#[tauri::command(async)]
pub fn get_template(manager: Manager, template_id: String) -> Result<Value, String> {
    call(&manager, Method::GET, template(&template_id, "")?, None)
}

#[tauri::command(async)]
pub fn update_template(
    manager: Manager,
    template_id: String,
    payload: Value,
) -> Result<Value, String> {
    call(
        &manager,
        Method::PUT,
        template(&template_id, "")?,
        Some(payload),
    )
}

#[tauri::command(async)]
pub fn delete_template(manager: Manager, template_id: String) -> Result<(), String> {
    call(&manager, Method::DELETE, template(&template_id, "")?, None).map(|_| ())
}

#[tauri::command(async)]
pub fn duplicate_template(manager: Manager, template_id: String) -> Result<Value, String> {
    call(
        &manager,
        Method::POST,
        template(&template_id, "/duplicate")?,
        None,
    )
}

#[tauri::command(async)]
pub fn create_project_from_template(
    manager: Manager,
    template_id: String,
    payload: Value,
) -> Result<Value, String> {
    let path = template(&template_id, "/projects")?;
    call(&manager, Method::POST, path, Some(payload))
}

#[tauri::command(async)]
pub fn add_timeline_from_template(
    manager: Manager,
    project_id: i64,
    template_id: String,
) -> Result<Value, String> {
    let path = format!(
        "/projects/{project_id}/production/timelines/from-template/{}",
        plain(&template_id)?
    );
    call(&manager, Method::POST, path, None)
}

#[tauri::command(async)]
pub fn save_timeline_as_template(manager: Manager, payload: Value) -> Result<Value, String> {
    call(
        &manager,
        Method::POST,
        "/templates/from-timeline".into(),
        Some(payload),
    )
}

/// Returns null when the dialog is dismissed.
#[tauri::command(async)]
pub fn import_template(
    window: tauri::WebviewWindow,
    manager: Manager,
) -> Result<Option<Value>, String> {
    let Some(file) = production::pick_file(
        &window,
        "Import a template",
        "GeoChronicle template",
        &["json"],
    ) else {
        return Ok(None);
    };
    const UNREADABLE: &str = "This file is not a GeoChronicle template";
    let size = fs::metadata(&file).map_err(|_| UNREADABLE)?.len();
    if size > MAX_TEMPLATE_BYTES {
        return Err(UNREADABLE.into());
    }
    let content: Value = fs::read(&file)
        .ok()
        .and_then(|bytes| {
            serde_json::from_slice(bytes.strip_prefix(b"\xEF\xBB\xBF").unwrap_or(&bytes)).ok()
        })
        .ok_or(UNREADABLE)?;
    if content.get("format").and_then(Value::as_str) != Some("geochronicle-template") {
        return Err(UNREADABLE.into());
    }
    call(
        &manager,
        Method::POST,
        "/templates/import".into(),
        Some(content),
    )
    .map(Some)
}

#[tauri::command(async)]
pub fn export_template(
    window: tauri::WebviewWindow,
    manager: Manager,
    template_id: String,
) -> Result<bool, String> {
    let file = call(
        &manager,
        Method::GET,
        template(&template_id, "/file")?,
        None,
    )?;
    let name = file
        .get("name")
        .and_then(Value::as_str)
        .unwrap_or("Template");
    let text = serde_json::to_vec_pretty(&file)
        .map_err(|_| "The template could not be saved".to_string())?;
    let filter = ("GeoChronicle template".to_string(), vec!["json".into()]);
    production::save_dialog(&window, name, "json", filter, |target| {
        fs::write(target, &text)
    })
}

// ── Application and database ─────────────────────────────────────────────────

#[tauri::command(async)]
pub fn app_info(manager: Manager) -> Value {
    json!({"version": env!("CARGO_PKG_VERSION"), "portable": manager.runtime.portable})
}

#[tauri::command(async)]
pub fn database_status(manager: Manager) -> Result<Value, String> {
    call(&manager, Method::GET, "/system/database".into(), None)
}

#[tauri::command(async)]
pub fn create_backup(manager: Manager) -> Result<Value, String> {
    let path = format!("{API}/system/backups");
    manager.api_request_within(COPY_TIMEOUT, Method::POST, &path, &[], None)
}

/// Works without the backend, so a damaged database can be replaced.
#[tauri::command(async)]
pub fn list_backups(manager: Manager) -> Vec<crate::runtime::Backup> {
    manager.runtime.backups()
}

#[tauri::command(async)]
pub fn restore_backup(manager: Manager, name: String) -> Result<BackendStatus, String> {
    manager.restore_backup(&name)?;
    Ok(manager.status())
}

#[tauri::command(async)]
pub fn open_folder(manager: Manager, kind: String) -> Result<(), String> {
    let folder = match kind.as_str() {
        "data" => manager.runtime.data_dir.clone(),
        "backups" => manager.runtime.backups_dir(),
        "logs" => manager.runtime.data_dir.join("logs"),
        _ => return Err("Unknown folder".into()),
    };
    fs::create_dir_all(&folder).map_err(|_| "The folder could not be opened".to_string())?;
    std::process::Command::new("explorer.exe")
        .arg(folder)
        .spawn()
        .map(|_| ())
        .map_err(|_| "The folder could not be opened".into())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_plain_names_become_part_of_an_address() {
        for name in ["openai", "border-changes", "42"] {
            assert_eq!(plain(name).unwrap(), name);
        }
        for name in [
            "",
            "../projects/1",
            "a/b",
            "a?b=c",
            "a b",
            "%2e",
            &"x".repeat(61),
        ] {
            assert!(plain(name).is_err(), "{name}");
        }
        assert_eq!(
            template("country-profile", "/projects").unwrap(),
            "/templates/country-profile/projects"
        );
    }
}
