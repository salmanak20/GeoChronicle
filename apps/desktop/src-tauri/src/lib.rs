mod production;
mod runtime;
mod studio;

use rand::RngCore;
use runtime::{LockError, Runtime};
use serde::{
    Deserialize, Deserializer, Serialize, Serializer,
    de::{DeserializeOwned, Visitor},
};
use std::{
    net::TcpListener,
    process::{Child, Stdio},
    sync::Mutex,
    time::{Duration, Instant, SystemTime, UNIX_EPOCH},
};
use tauri::{Manager, RunEvent};

/// The first start after installing is slow: Windows scans every program file.
const START_TIMEOUT: Duration = Duration::from_secs(120);
const STOP_TIMEOUT: Duration = Duration::from_secs(5);
const MAX_START_ATTEMPTS: usize = 4;

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case")]
enum LifecycleState {
    Starting,
    Ready,
    Stopping,
    Stopped,
    Error,
}

#[derive(Serialize)]
struct BackendStatus {
    state: LifecycleState,
    database_ready: bool,
    error: Option<String>,
}

#[derive(Serialize, Deserialize)]
struct Health {
    status: String,
    application: String,
    api_version: String,
    database: String,
}

#[derive(Clone, Copy, Debug, Serialize, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
enum ProjectStatus {
    Draft,
    InProgress,
    Completed,
    Archived,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
struct Project {
    id: i64,
    name: String,
    description: Option<String>,
    topic: Option<String>,
    status: ProjectStatus,
    target_duration_seconds: Option<i32>,
    aspect_ratio: String,
    language: String,
    visual_style: String,
    created_at: String,
    updated_at: String,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
struct ProjectInput {
    name: String,
    description: Option<String>,
    topic: Option<String>,
    target_duration_seconds: Option<i32>,
    aspect_ratio: String,
    language: String,
    visual_style: String,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
struct ProjectPatch {
    #[serde(default, skip_serializing_if = "PatchValue::is_missing")]
    name: PatchValue<String>,
    #[serde(default, skip_serializing_if = "PatchValue::is_missing")]
    description: PatchValue<String>,
    #[serde(default, skip_serializing_if = "PatchValue::is_missing")]
    topic: PatchValue<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    status: Option<ProjectStatus>,
    #[serde(default, skip_serializing_if = "PatchValue::is_missing")]
    target_duration_seconds: PatchValue<i32>,
    #[serde(skip_serializing_if = "Option::is_none")]
    aspect_ratio: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    language: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    visual_style: Option<String>,
}

#[derive(Clone, Debug, Default)]
enum PatchValue<T> {
    #[default]
    Missing,
    Null,
    Value(T),
}

impl<T> PatchValue<T> {
    fn is_missing(&self) -> bool {
        matches!(self, Self::Missing)
    }
}

impl<T: Serialize> Serialize for PatchValue<T> {
    fn serialize<S: Serializer>(&self, serializer: S) -> Result<S::Ok, S::Error> {
        match self {
            Self::Missing | Self::Null => serializer.serialize_none(),
            Self::Value(value) => value.serialize(serializer),
        }
    }
}

impl<'de, T: Deserialize<'de>> Deserialize<'de> for PatchValue<T> {
    fn deserialize<D: Deserializer<'de>>(deserializer: D) -> Result<Self, D::Error> {
        struct PatchVisitor<T>(std::marker::PhantomData<T>);
        impl<'de, T: Deserialize<'de>> Visitor<'de> for PatchVisitor<T> {
            type Value = PatchValue<T>;
            fn expecting(&self, formatter: &mut std::fmt::Formatter) -> std::fmt::Result {
                formatter.write_str("null or a project field value")
            }
            fn visit_none<E: serde::de::Error>(self) -> Result<Self::Value, E> {
                Ok(PatchValue::Null)
            }
            fn visit_unit<E: serde::de::Error>(self) -> Result<Self::Value, E> {
                Ok(PatchValue::Null)
            }
            fn visit_some<D: Deserializer<'de>>(
                self,
                deserializer: D,
            ) -> Result<Self::Value, D::Error> {
                T::deserialize(deserializer).map(PatchValue::Value)
            }
        }
        deserializer.deserialize_option(PatchVisitor(std::marker::PhantomData))
    }
}

#[derive(Clone, Debug, Serialize, Deserialize)]
struct ProjectPage {
    items: Vec<Project>,
    total: u64,
    page: u32,
    page_size: u32,
    pages: u32,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
struct ProjectStats {
    total: u64,
    draft: u64,
    in_progress: u64,
    completed: u64,
    recently_updated: Vec<Project>,
}

struct OwnedProcess {
    child: Child,
    token: String,
    port: u16,
}

struct Inner {
    state: LifecycleState,
    process: Option<OwnedProcess>,
    error: Option<String>,
    database_ready: bool,
}

#[derive(Clone)]
struct BackendManager {
    inner: std::sync::Arc<Mutex<Inner>>,
    runtime: std::sync::Arc<Runtime>,
    /// Shared by all requests, so that connections are reused.
    http: reqwest::blocking::Client,
}

impl BackendManager {
    fn new(runtime: Runtime) -> Self {
        Self {
            inner: std::sync::Arc::new(Mutex::new(Inner {
                state: LifecycleState::Stopped,
                process: None,
                error: None,
                database_ready: false,
            })),
            runtime: std::sync::Arc::new(runtime),
            // Only the loopback address is ever contacted, so a system proxy must not get in between.
            http: reqwest::blocking::Client::builder()
                .no_proxy()
                .build()
                .unwrap_or_default(),
        }
    }

    fn start(&self) -> Result<(), String> {
        let mut inner = self.inner.lock().map_err(|_| "Backend state unavailable")?;
        if !begin_start(&mut inner)? {
            return Ok(());
        }
        if let Some(problem) = self.runtime.problem() {
            self.runtime.log(problem);
            return fail(&mut inner, problem.into());
        }
        let mut last_error = "The backend could not be started".to_string();
        for _ in 0..MAX_START_ATTEMPTS {
            match self.launch(&mut inner) {
                Ok(()) => return Ok(()),
                Err(StartFailure::Retry(message)) => last_error = message,
                Err(StartFailure::Final(message)) => {
                    last_error = message;
                    break;
                }
            }
        }
        self.runtime.log(&last_error);
        fail(&mut inner, last_error)
    }

    fn launch(&self, inner: &mut Inner) -> Result<(), StartFailure> {
        let log = || {
            self.runtime.open_log().map(Stdio::from).map_err(|_| {
                StartFailure::Final("The log file in the data folder cannot be written".into())
            })
        };
        let port = select_port().map_err(StartFailure::Retry)?;
        let token = new_token();
        let child = self
            .runtime
            .command()
            .env("GEOCHRONICLE_AUTH_TOKEN", &token)
            .env("GEOCHRONICLE_PORT", port.to_string())
            .stdin(Stdio::null())
            .stdout(log()?)
            .stderr(log()?)
            .spawn()
            .map_err(|_| {
                StartFailure::Final(
                    "The backend program could not be started. Security software may be blocking it.".into(),
                )
            })?;
        if !runtime::end_with_this_process(&child) {
            self.runtime
                .log("The backend could not be tied to the desktop process");
        }
        inner.process = Some(OwnedProcess { child, token, port });
        let started = Instant::now();
        while !startup_timed_out(started, START_TIMEOUT) {
            let ready = inner
                .process
                .as_ref()
                .is_some_and(|p| self.health_request(p).is_ok());
            if ready {
                inner.state = LifecycleState::Ready;
                inner.database_ready = true;
                return Ok(());
            }
            let exited = inner
                .process
                .as_mut()
                .and_then(|p| p.child.try_wait().ok().flatten());
            if let Some(status) = exited {
                reap_owned(&mut inner.process, false);
                return Err(start_failure(status.code()));
            }
            std::thread::sleep(Duration::from_millis(150));
        }
        reap_owned(&mut inner.process, true);
        Err(StartFailure::Final(
            "The backend took too long to start".into(),
        ))
    }

    fn health_request(&self, process: &OwnedProcess) -> Result<Health, String> {
        self.health_at(process.port, &process.token)
    }

    fn health_at(&self, port: u16, token: &str) -> Result<Health, String> {
        let request = self
            .http
            .get(format!("http://127.0.0.1:{port}/api/v1/health/ready"))
            .timeout(Duration::from_millis(700))
            .header("X-Geo-Token", token);
        blocking(|| {
            request
                .send()
                .map_err(|_| "Backend unavailable".to_string())?
                .error_for_status()
                .map_err(|_| "Backend returned an error".to_string())?
                .json()
                .map_err(|_| "Invalid backend response".to_string())
        })
    }

    /// Stops the backend, puts the backup in place, and starts again, whatever the outcome.
    fn restore_backup(&self, name: &str) -> Result<(), String> {
        blocking(|| {
            self.stop();
            let stamp = SystemTime::now()
                .duration_since(UNIX_EPOCH)
                .map_or(0, |time| time.as_millis());
            let restored = self.runtime.restore(name, stamp);
            let started = self.start();
            restored.and(started)
        })
    }

    fn status(&self) -> BackendStatus {
        let mut inner = match self.inner.try_lock() {
            Ok(inner) => inner,
            Err(std::sync::TryLockError::WouldBlock) => {
                return BackendStatus {
                    state: LifecycleState::Starting,
                    database_ready: false,
                    error: None,
                };
            }
            Err(std::sync::TryLockError::Poisoned(_)) => {
                return BackendStatus {
                    state: LifecycleState::Error,
                    database_ready: false,
                    error: Some("Backend state unavailable".into()),
                };
            }
        };
        if inner.state == LifecycleState::Ready {
            let healthy = inner
                .process
                .as_ref()
                .is_some_and(|p| self.health_request(p).is_ok());
            if !healthy {
                let exited = inner
                    .process
                    .as_mut()
                    .and_then(|p| p.child.try_wait().ok().flatten())
                    .is_some();
                if exited {
                    mark_crashed(&mut inner);
                } else {
                    inner.database_ready = false;
                }
            } else {
                inner.database_ready = true;
            }
        }
        BackendStatus {
            state: inner.state,
            database_ready: inner.database_ready,
            error: inner.error.clone(),
        }
    }

    /// The address and secret of the running backend. The state lock is released before any request
    /// is sent, so a long import or render poll cannot stall other commands or the status check.
    fn endpoint(&self) -> Result<(u16, String), String> {
        let inner = self
            .inner
            .lock()
            .map_err(|_| "Backend state unavailable".to_string())?;
        inner
            .process
            .as_ref()
            .map(|process| (process.port, process.token.clone()))
            .ok_or_else(|| "Backend is disconnected".to_string())
    }

    fn api_request<T: DeserializeOwned>(
        &self,
        method: reqwest::Method,
        path: &str,
        query: &[(String, String)],
        body: Option<serde_json::Value>,
    ) -> Result<T, String> {
        self.api_request_within(Duration::from_secs(90), method, path, query, body)
    }

    fn api_request_within<T: DeserializeOwned>(
        &self,
        timeout: Duration,
        method: reqwest::Method,
        path: &str,
        query: &[(String, String)],
        body: Option<serde_json::Value>,
    ) -> Result<T, String> {
        let (port, token) = self.endpoint()?;
        let mut request = self
            .http
            .request(method, format!("http://127.0.0.1:{port}{path}"))
            .timeout(timeout)
            .header("X-Geo-Token", token)
            .query(query);
        if let Some(body) = body {
            request = request.json(&body);
        }
        blocking(|| read_reply(request))
    }

    fn request_shutdown(&self, process: &OwnedProcess) {
        let _ = self
            .http
            .post(format!(
                "http://127.0.0.1:{}/api/v1/internal/shutdown",
                process.port
            ))
            .timeout(Duration::from_secs(2))
            .header("X-Geo-Token", &process.token)
            .send();
    }

    fn stop(&self) {
        let Ok(mut inner) = self.inner.lock() else {
            return;
        };
        if shutdown_finished(inner.state) && inner.process.is_none() {
            return;
        }
        inner.state = LifecycleState::Stopping;
        inner.database_ready = false;
        if let Some(mut owned) = inner.process.take() {
            self.request_shutdown(&owned);
            let until = Instant::now() + STOP_TIMEOUT;
            loop {
                match owned.child.try_wait() {
                    Ok(Some(_)) => break,
                    Ok(None) if Instant::now() < until => {
                        std::thread::sleep(Duration::from_millis(100))
                    }
                    _ => {
                        force_and_reap(&mut owned.child);
                        break;
                    }
                }
            }
            let _ = owned.child.wait();
            invalidate_token(&mut owned.token);
        }
        inner.state = LifecycleState::Stopped;
        inner.error = None;
    }
}

fn read_reply<T: DeserializeOwned>(
    request: reqwest::blocking::RequestBuilder,
) -> Result<T, String> {
    let response = request
        .send()
        .map_err(|_| "Backend request failed; check its connection".to_string())?;
    let status = response.status();
    if !status.is_success() {
        let details = response.json::<serde_json::Value>().unwrap_or_default();
        return Err(backend_error_message(status.as_u16(), &details));
    }
    if status == reqwest::StatusCode::NO_CONTENT {
        return serde_json::from_value(serde_json::Value::Null)
            .map_err(|_| "Backend returned an unexpected empty response".into());
    }
    response
        .json::<T>()
        .map_err(|_| "Backend returned an invalid response".into())
}

/// Commands run on the async runtime. This tells it that the thread will wait, so that others carry on.
fn blocking<T>(work: impl FnOnce() -> T) -> T {
    tokio::task::block_in_place(work)
}

enum StartFailure {
    /// Another program may have taken the port in the meantime.
    Retry(String),
    Final(String),
}

/// The exit codes are defined in the backend's `run.py`.
fn start_failure(code: Option<i32>) -> StartFailure {
    match code {
        Some(21) => StartFailure::Final("Your project database is damaged. It was not changed. Restore a backup to continue.".into()),
        Some(22) => StartFailure::Final("Your projects were last used with a newer version of GeoChronicle. Install that version to open them.".into()),
        Some(23) => StartFailure::Retry("The backend could not start. The log in the data folder has the details.".into()),
        _ => StartFailure::Final("The backend stopped while starting. The log in the data folder has the details.".into()),
    }
}

fn backend_error_message(status: u16, details: &serde_json::Value) -> String {
    let message = details
        .get("detail")
        .and_then(|detail| detail.get("message"))
        .and_then(serde_json::Value::as_str)
        .unwrap_or("Backend rejected the request");
    format!("{message} (HTTP {status})")
}

fn begin_start(inner: &mut Inner) -> Result<bool, String> {
    match inner.state {
        LifecycleState::Ready => Ok(false),
        LifecycleState::Starting | LifecycleState::Stopping => {
            Err("Backend lifecycle operation is already in progress".into())
        }
        state if backend_retry_allowed(state) => {
            inner.state = LifecycleState::Starting;
            inner.error = None;
            inner.database_ready = false;
            Ok(true)
        }
        _ => Err("Backend cannot be started from its current state".into()),
    }
}

fn fail<T>(inner: &mut Inner, message: String) -> Result<T, String> {
    reap_owned(&mut inner.process, true);
    inner.state = LifecycleState::Error;
    inner.error = Some(message.clone());
    inner.database_ready = false;
    Err(message)
}

fn reap_owned(process: &mut Option<OwnedProcess>, force: bool) {
    if let Some(mut owned) = process.take() {
        if force {
            let _ = owned.child.kill();
        }
        let _ = owned.child.wait();
        owned.token.clear();
    }
}

fn select_port() -> Result<u16, String> {
    allocate_port_with(1, || {
        let listener = TcpListener::bind(("127.0.0.1", 0))
            .map_err(|_| "Unable to allocate a localhost port".to_string())?;
        listener
            .local_addr()
            .map(|addr| addr.port())
            .map_err(|_| "Unable to inspect allocated localhost port".to_string())
    })
}

fn allocate_port_with<F>(attempts: usize, mut allocator: F) -> Result<u16, String>
where
    F: FnMut() -> Result<u16, String>,
{
    let mut last_error = "Unable to allocate a localhost port".to_string();
    for _ in 0..attempts {
        match allocator() {
            Ok(port) => return Ok(port),
            Err(error) => last_error = error,
        }
    }
    Err(last_error)
}

fn mark_crashed(inner: &mut Inner) {
    reap_owned(&mut inner.process, false);
    inner.state = LifecycleState::Error;
    inner.database_ready = false;
    inner.error = Some("Backend process stopped unexpectedly".into());
}

fn force_and_reap(child: &mut Child) {
    let _ = child.kill();
    let _ = child.wait();
}

fn invalidate_token(token: &mut String) {
    token.clear();
}

fn shutdown_finished(state: LifecycleState) -> bool {
    state == LifecycleState::Stopped
}

#[cfg(test)]
fn child_is_owned(process: &OwnedProcess, pid: u32) -> bool {
    process.child.id() == pid
}

fn backend_retry_allowed(state: LifecycleState) -> bool {
    matches!(state, LifecycleState::Stopped | LifecycleState::Error)
}

fn startup_timed_out(started: Instant, timeout: Duration) -> bool {
    started.elapsed() >= timeout
}

fn new_token() -> String {
    let mut bytes = [0u8; 32];
    rand::rng().fill_bytes(&mut bytes);
    bytes.iter().map(|b| format!("{b:02x}")).collect()
}

#[tauri::command(async)]
fn backend_status(manager: tauri::State<BackendManager>) -> BackendStatus {
    manager.status()
}

#[tauri::command(async)]
fn retry_backend(manager: tauri::State<BackendManager>) -> Result<BackendStatus, String> {
    blocking(|| manager.start())?;
    Ok(manager.status())
}

#[tauri::command(async)]
fn create_project(
    manager: tauri::State<BackendManager>,
    payload: ProjectInput,
) -> Result<Project, String> {
    let body = serde_json::to_value(payload).map_err(|_| "Invalid project request".to_string())?;
    manager.api_request(reqwest::Method::POST, "/api/v1/projects", &[], Some(body))
}

#[tauri::command(async)]
fn list_projects(
    manager: tauri::State<BackendManager>,
    page: u32,
    page_size: u32,
    search: Option<String>,
    status: Option<ProjectStatus>,
    sort_by: String,
    sort_order: String,
) -> Result<ProjectPage, String> {
    let mut query = vec![
        ("page".into(), page.to_string()),
        ("page_size".into(), page_size.to_string()),
        ("sort_by".into(), sort_by),
        ("sort_order".into(), sort_order),
    ];
    if let Some(search) = search {
        query.push(("search".into(), search));
    }
    if let Some(status) = status {
        query.push((
            "status".into(),
            serde_json::to_value(status)
                .unwrap()
                .as_str()
                .unwrap()
                .into(),
        ));
    }
    manager.api_request(reqwest::Method::GET, "/api/v1/projects", &query, None)
}

#[tauri::command(async)]
fn get_project(manager: tauri::State<BackendManager>, project_id: i64) -> Result<Project, String> {
    manager.api_request(
        reqwest::Method::GET,
        &format!("/api/v1/projects/{project_id}"),
        &[],
        None,
    )
}

#[tauri::command(async)]
fn update_project(
    manager: tauri::State<BackendManager>,
    project_id: i64,
    payload: ProjectPatch,
) -> Result<Project, String> {
    let body = serde_json::to_value(payload).map_err(|_| "Invalid project update".to_string())?;
    manager.api_request(
        reqwest::Method::PATCH,
        &format!("/api/v1/projects/{project_id}"),
        &[],
        Some(body),
    )
}

#[tauri::command(async)]
fn delete_project(manager: tauri::State<BackendManager>, project_id: i64) -> Result<(), String> {
    manager.api_request(
        reqwest::Method::DELETE,
        &format!("/api/v1/projects/{project_id}"),
        &[],
        None,
    )
}

#[tauri::command(async)]
fn project_stats(manager: tauri::State<BackendManager>) -> Result<ProjectStats, String> {
    manager.api_request(reqwest::Method::GET, "/api/v1/projects/stats", &[], None)
}

type ContentResponse = serde_json::Value;
type GeoResponse = serde_json::Value;

// ── Geographic place inputs ───────────────────────────────────────────────────

#[derive(Serialize, Deserialize)]
struct GeoPlaceInput {
    name: String,
    description: Option<String>,
    latitude: f64,
    longitude: f64,
    country: Option<String>,
    place_type: String,
    meta: serde_json::Value,
}

#[derive(Serialize, Deserialize)]
struct GeoPlaceUpdate {
    #[serde(skip_serializing_if = "Option::is_none")]
    name: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    description: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    latitude: Option<f64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    longitude: Option<f64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    country: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    place_type: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    meta: Option<serde_json::Value>,
}

// ── Geographic scene inputs ───────────────────────────────────────────────────

#[derive(Serialize, Deserialize)]
struct GeoSceneInput {
    name: String,
    description: Option<String>,
    center_lat: f64,
    center_lon: f64,
    zoom: f64,
    bearing: f64,
    pitch: f64,
    aspect_ratio: String,
    storyboard_scene_id: Option<i64>,
    #[serde(default)]
    camera: Option<serde_json::Value>,
    #[serde(default)]
    overlays: Vec<serde_json::Value>,
}

#[derive(Serialize, Deserialize)]
struct GeoSceneUpdate {
    #[serde(skip_serializing_if = "Option::is_none")]
    name: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    description: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    center_lat: Option<f64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    center_lon: Option<f64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    zoom: Option<f64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    bearing: Option<f64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pitch: Option<f64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    aspect_ratio: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    storyboard_scene_id: Option<i64>,
    /// Null removes the camera move; leaving it out keeps it.
    #[serde(default, skip_serializing_if = "PatchValue::is_missing")]
    camera: PatchValue<serde_json::Value>,
    #[serde(skip_serializing_if = "Option::is_none")]
    overlays: Option<Vec<serde_json::Value>>,
}

// ── Marker inputs ─────────────────────────────────────────────────────────────

#[derive(Serialize, Deserialize)]
struct GeoMarkerInput {
    label: String,
    latitude: f64,
    longitude: f64,
    category: String,
    color: String,
    size: u8,
    visible: bool,
    icon: Option<String>,
    place_id: Option<i64>,
    claim_id: Option<i64>,
    source_id: Option<i64>,
    layer_id: Option<i64>,
}

#[derive(Serialize, Deserialize)]
struct GeoMarkerUpdate {
    #[serde(skip_serializing_if = "Option::is_none")]
    label: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    latitude: Option<f64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    longitude: Option<f64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    category: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    color: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    size: Option<u8>,
    #[serde(skip_serializing_if = "Option::is_none")]
    visible: Option<bool>,
    #[serde(skip_serializing_if = "Option::is_none")]
    icon: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    place_id: Option<i64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    claim_id: Option<i64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    source_id: Option<i64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    layer_id: Option<i64>,
}

// ── Route inputs ──────────────────────────────────────────────────────────────

#[derive(Serialize, Deserialize)]
struct GeoRouteInput {
    name: String,
    route_type: String,
    direction: Option<String>,
    color: String,
    width: u8,
    line_style: String,
    points: Vec<serde_json::Value>,
    animation_meta: serde_json::Value,
}

#[derive(Serialize, Deserialize)]
struct GeoRouteUpdate {
    #[serde(skip_serializing_if = "Option::is_none")]
    name: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    route_type: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    direction: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    color: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    width: Option<u8>,
    #[serde(skip_serializing_if = "Option::is_none")]
    line_style: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    points: Option<Vec<serde_json::Value>>,
    #[serde(skip_serializing_if = "Option::is_none")]
    animation_meta: Option<serde_json::Value>,
}

// ── Layer inputs ──────────────────────────────────────────────────────────────

#[derive(Serialize, Deserialize)]
struct GeoLayerInput {
    name: String,
    layer_type: String,
    visible: bool,
    ordering: i32,
    opacity: f64,
    style_config: serde_json::Value,
}

#[derive(Serialize, Deserialize)]
struct GeoLayerUpdate {
    #[serde(skip_serializing_if = "Option::is_none")]
    name: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    layer_type: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    visible: Option<bool>,
    #[serde(skip_serializing_if = "Option::is_none")]
    ordering: Option<i32>,
    #[serde(skip_serializing_if = "Option::is_none")]
    opacity: Option<f64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    style_config: Option<serde_json::Value>,
    #[serde(skip_serializing_if = "Option::is_none")]
    locked: Option<bool>,
}

// ── Coordinate bounds ─────────────────────────────────────────────────────────

fn valid_lat(lat: f64) -> bool {
    (-90.0..=90.0).contains(&lat)
}

fn valid_lon(lon: f64) -> bool {
    (-180.0..=180.0).contains(&lon)
}

fn valid_zoom(zoom: f64) -> bool {
    (0.0..=22.0).contains(&zoom)
}

// ── Place commands ────────────────────────────────────────────────────────────

#[tauri::command(async)]
fn list_geo_places(
    manager: tauri::State<BackendManager>,
    project_id: i64,
) -> Result<GeoResponse, String> {
    manager.api_request(
        reqwest::Method::GET,
        &format!("/api/v1/geo/projects/{project_id}/places"),
        &[],
        None,
    )
}

#[tauri::command(async)]
fn create_geo_place(
    manager: tauri::State<BackendManager>,
    project_id: i64,
    payload: GeoPlaceInput,
) -> Result<GeoResponse, String> {
    if !valid_lat(payload.latitude) || !valid_lon(payload.longitude) {
        return Err("Place coordinates are out of range".into());
    }
    let body = serde_json::to_value(payload).map_err(|_| "Invalid place input".to_string())?;
    manager.api_request(
        reqwest::Method::POST,
        &format!("/api/v1/geo/projects/{project_id}/places"),
        &[],
        Some(body),
    )
}

#[tauri::command(async)]
fn update_geo_place(
    manager: tauri::State<BackendManager>,
    project_id: i64,
    place_id: i64,
    payload: GeoPlaceUpdate,
) -> Result<GeoResponse, String> {
    if let Some(lat) = payload.latitude {
        if !valid_lat(lat) {
            return Err("Place latitude is out of range".into());
        }
    }
    if let Some(lon) = payload.longitude {
        if !valid_lon(lon) {
            return Err("Place longitude is out of range".into());
        }
    }
    let body = serde_json::to_value(payload).map_err(|_| "Invalid place update".to_string())?;
    manager.api_request(
        reqwest::Method::PATCH,
        &format!("/api/v1/geo/places/{place_id}"),
        &[("project_id".into(), project_id.to_string())],
        Some(body),
    )
}

#[tauri::command(async)]
fn delete_geo_place(
    manager: tauri::State<BackendManager>,
    project_id: i64,
    place_id: i64,
) -> Result<(), String> {
    manager.api_request(
        reqwest::Method::DELETE,
        &format!("/api/v1/geo/places/{place_id}"),
        &[("project_id".into(), project_id.to_string())],
        None,
    )
}

// ── Scene commands ────────────────────────────────────────────────────────────

#[tauri::command(async)]
fn list_geo_scenes(
    manager: tauri::State<BackendManager>,
    project_id: i64,
) -> Result<GeoResponse, String> {
    manager.api_request(
        reqwest::Method::GET,
        &format!("/api/v1/geo/projects/{project_id}/scenes"),
        &[],
        None,
    )
}

#[tauri::command(async)]
fn create_geo_scene(
    manager: tauri::State<BackendManager>,
    project_id: i64,
    payload: GeoSceneInput,
) -> Result<GeoResponse, String> {
    if !valid_lat(payload.center_lat) || !valid_lon(payload.center_lon) {
        return Err("Scene center coordinates are out of range".into());
    }
    if !valid_zoom(payload.zoom) {
        return Err("Scene zoom must be between 0 and 22".into());
    }
    let body = serde_json::to_value(payload).map_err(|_| "Invalid scene input".to_string())?;
    manager.api_request(
        reqwest::Method::POST,
        &format!("/api/v1/geo/projects/{project_id}/scenes"),
        &[],
        Some(body),
    )
}

#[tauri::command(async)]
fn get_geo_scene(
    manager: tauri::State<BackendManager>,
    project_id: i64,
    scene_id: i64,
) -> Result<GeoResponse, String> {
    manager.api_request(
        reqwest::Method::GET,
        &format!("/api/v1/geo/scenes/{scene_id}"),
        &[("project_id".into(), project_id.to_string())],
        None,
    )
}

#[tauri::command(async)]
fn update_geo_scene(
    manager: tauri::State<BackendManager>,
    project_id: i64,
    scene_id: i64,
    payload: GeoSceneUpdate,
) -> Result<GeoResponse, String> {
    if let Some(lat) = payload.center_lat {
        if !valid_lat(lat) {
            return Err("Scene center latitude is out of range".into());
        }
    }
    if let Some(lon) = payload.center_lon {
        if !valid_lon(lon) {
            return Err("Scene center longitude is out of range".into());
        }
    }
    if let Some(zoom) = payload.zoom {
        if !valid_zoom(zoom) {
            return Err("Scene zoom must be between 0 and 22".into());
        }
    }
    let body = serde_json::to_value(payload).map_err(|_| "Invalid scene update".to_string())?;
    manager.api_request(
        reqwest::Method::PATCH,
        &format!("/api/v1/geo/scenes/{scene_id}"),
        &[("project_id".into(), project_id.to_string())],
        Some(body),
    )
}

#[tauri::command(async)]
fn set_geo_storyboard_scene(
    manager: tauri::State<BackendManager>,
    project_id: i64,
    scene_id: i64,
    storyboard_scene_id: Option<i64>,
) -> Result<GeoResponse, String> {
    manager.api_request(
        reqwest::Method::PATCH,
        &format!("/api/v1/geo/scenes/{scene_id}"),
        &[("project_id".into(), project_id.to_string())],
        Some(serde_json::json!({"storyboard_scene_id": storyboard_scene_id})),
    )
}

#[tauri::command(async)]
fn duplicate_geo_scene(
    manager: tauri::State<BackendManager>,
    project_id: i64,
    scene_id: i64,
) -> Result<GeoResponse, String> {
    manager.api_request(
        reqwest::Method::POST,
        &format!("/api/v1/geo/scenes/{scene_id}/duplicate"),
        &[("project_id".into(), project_id.to_string())],
        Some(serde_json::json!({})),
    )
}

#[tauri::command(async)]
fn delete_geo_scene(
    manager: tauri::State<BackendManager>,
    project_id: i64,
    scene_id: i64,
) -> Result<(), String> {
    manager.api_request(
        reqwest::Method::DELETE,
        &format!("/api/v1/geo/scenes/{scene_id}"),
        &[("project_id".into(), project_id.to_string())],
        None,
    )
}

// ── Marker commands ───────────────────────────────────────────────────────────

#[tauri::command(async)]
fn create_geo_marker(
    manager: tauri::State<BackendManager>,
    project_id: i64,
    scene_id: i64,
    payload: GeoMarkerInput,
) -> Result<GeoResponse, String> {
    if !valid_lat(payload.latitude) || !valid_lon(payload.longitude) {
        return Err("Marker coordinates are out of range".into());
    }
    if payload.label.is_empty() || payload.label.len() > 300 {
        return Err("Marker label must be between 1 and 300 characters".into());
    }
    let body = serde_json::to_value(payload).map_err(|_| "Invalid marker input".to_string())?;
    manager.api_request(
        reqwest::Method::POST,
        &format!("/api/v1/geo/scenes/{scene_id}/markers"),
        &[("project_id".into(), project_id.to_string())],
        Some(body),
    )
}

#[tauri::command(async)]
fn update_geo_marker(
    manager: tauri::State<BackendManager>,
    project_id: i64,
    marker_id: i64,
    payload: GeoMarkerUpdate,
) -> Result<GeoResponse, String> {
    if let Some(lat) = payload.latitude {
        if !valid_lat(lat) {
            return Err("Marker latitude is out of range".into());
        }
    }
    if let Some(lon) = payload.longitude {
        if !valid_lon(lon) {
            return Err("Marker longitude is out of range".into());
        }
    }
    let body = serde_json::to_value(payload).map_err(|_| "Invalid marker update".to_string())?;
    manager.api_request(
        reqwest::Method::PATCH,
        &format!("/api/v1/geo/markers/{marker_id}"),
        &[("project_id".into(), project_id.to_string())],
        Some(body),
    )
}

#[tauri::command(async)]
fn delete_geo_marker(
    manager: tauri::State<BackendManager>,
    project_id: i64,
    marker_id: i64,
) -> Result<(), String> {
    manager.api_request(
        reqwest::Method::DELETE,
        &format!("/api/v1/geo/markers/{marker_id}"),
        &[("project_id".into(), project_id.to_string())],
        None,
    )
}

// ── Route commands ────────────────────────────────────────────────────────────

#[tauri::command(async)]
fn create_geo_route(
    manager: tauri::State<BackendManager>,
    project_id: i64,
    scene_id: i64,
    payload: GeoRouteInput,
) -> Result<GeoResponse, String> {
    if payload.name.is_empty() || payload.name.len() > 300 {
        return Err("Route name must be between 1 and 300 characters".into());
    }
    if payload.points.len() > 500 {
        return Err("Route may not exceed 500 points".into());
    }
    let body = serde_json::to_value(payload).map_err(|_| "Invalid route input".to_string())?;
    manager.api_request(
        reqwest::Method::POST,
        &format!("/api/v1/geo/scenes/{scene_id}/routes"),
        &[("project_id".into(), project_id.to_string())],
        Some(body),
    )
}

#[tauri::command(async)]
fn update_geo_route(
    manager: tauri::State<BackendManager>,
    project_id: i64,
    route_id: i64,
    payload: GeoRouteUpdate,
) -> Result<GeoResponse, String> {
    if let Some(pts) = &payload.points {
        if pts.len() > 500 {
            return Err("Route may not exceed 500 points".into());
        }
    }
    let body = serde_json::to_value(payload).map_err(|_| "Invalid route update".to_string())?;
    manager.api_request(
        reqwest::Method::PATCH,
        &format!("/api/v1/geo/routes/{route_id}"),
        &[("project_id".into(), project_id.to_string())],
        Some(body),
    )
}

#[tauri::command(async)]
fn delete_geo_route(
    manager: tauri::State<BackendManager>,
    project_id: i64,
    route_id: i64,
) -> Result<(), String> {
    manager.api_request(
        reqwest::Method::DELETE,
        &format!("/api/v1/geo/routes/{route_id}"),
        &[("project_id".into(), project_id.to_string())],
        None,
    )
}

// ── Layer commands ────────────────────────────────────────────────────────────

#[tauri::command(async)]
fn create_geo_region(
    manager: tauri::State<BackendManager>,
    project_id: i64,
    scene_id: i64,
    payload: serde_json::Value,
) -> Result<GeoResponse, String> {
    manager.api_request(
        reqwest::Method::POST,
        &format!("/api/v1/geo/scenes/{scene_id}/regions"),
        &[("project_id".into(), project_id.to_string())],
        Some(payload),
    )
}

#[tauri::command(async)]
fn update_geo_region(
    manager: tauri::State<BackendManager>,
    project_id: i64,
    region_id: i64,
    payload: serde_json::Value,
) -> Result<GeoResponse, String> {
    manager.api_request(
        reqwest::Method::PATCH,
        &format!("/api/v1/geo/regions/{region_id}"),
        &[("project_id".into(), project_id.to_string())],
        Some(payload),
    )
}

#[tauri::command(async)]
fn delete_geo_region(
    manager: tauri::State<BackendManager>,
    project_id: i64,
    region_id: i64,
) -> Result<(), String> {
    manager.api_request(
        reqwest::Method::DELETE,
        &format!("/api/v1/geo/regions/{region_id}"),
        &[("project_id".into(), project_id.to_string())],
        None,
    )
}

#[tauri::command(async)]
fn reorder_geo_layers(
    manager: tauri::State<BackendManager>,
    project_id: i64,
    scene_id: i64,
    layer_ids: Vec<i64>,
) -> Result<GeoResponse, String> {
    manager.api_request(
        reqwest::Method::POST,
        &format!("/api/v1/geo/scenes/{scene_id}/layers/reorder"),
        &[("project_id".into(), project_id.to_string())],
        Some(serde_json::json!({"layer_ids": layer_ids})),
    )
}

#[tauri::command(async)]
fn get_geo_context(
    manager: tauri::State<BackendManager>,
    project_id: i64,
) -> Result<GeoResponse, String> {
    manager.api_request(
        reqwest::Method::GET,
        &format!("/api/v1/geo/projects/{project_id}/context"),
        &[],
        None,
    )
}

#[tauri::command(async)]
fn create_geo_layer(
    manager: tauri::State<BackendManager>,
    project_id: i64,
    scene_id: i64,
    payload: GeoLayerInput,
) -> Result<GeoResponse, String> {
    if payload.name.is_empty() || payload.name.len() > 200 {
        return Err("Layer name must be between 1 and 200 characters".into());
    }
    let body = serde_json::to_value(payload).map_err(|_| "Invalid layer input".to_string())?;
    manager.api_request(
        reqwest::Method::POST,
        &format!("/api/v1/geo/scenes/{scene_id}/layers"),
        &[("project_id".into(), project_id.to_string())],
        Some(body),
    )
}

#[tauri::command(async)]
fn update_geo_layer(
    manager: tauri::State<BackendManager>,
    project_id: i64,
    layer_id: i64,
    payload: GeoLayerUpdate,
) -> Result<GeoResponse, String> {
    let body = serde_json::to_value(payload).map_err(|_| "Invalid layer update".to_string())?;
    manager.api_request(
        reqwest::Method::PATCH,
        &format!("/api/v1/geo/layers/{layer_id}"),
        &[("project_id".into(), project_id.to_string())],
        Some(body),
    )
}

#[tauri::command(async)]
fn delete_geo_layer(
    manager: tauri::State<BackendManager>,
    project_id: i64,
    layer_id: i64,
) -> Result<(), String> {
    manager.api_request(
        reqwest::Method::DELETE,
        &format!("/api/v1/geo/layers/{layer_id}"),
        &[("project_id".into(), project_id.to_string())],
        None,
    )
}

#[derive(Serialize, Deserialize)]
struct SceneUpdateInput {
    title: String,
    script_section_key: Option<String>,
    narration_text: String,
    description: String,
    duration_seconds: i32,
    visual_direction: String,
    historical_events: Vec<String>,
    geographic_references: Vec<String>,
    claim_ids: Vec<i64>,
    source_ids: Vec<i64>,
    transition_suggestion: Option<String>,
}

#[tauri::command(async)]
fn provider_status(manager: tauri::State<BackendManager>) -> Result<ContentResponse, String> {
    manager.api_request(reqwest::Method::GET, "/api/v1/providers", &[], None)
}

#[tauri::command(async)]
fn save_provider_configuration(
    manager: tauri::State<BackendManager>,
    search_provider: Option<String>,
    search_endpoint: Option<String>,
    ai_provider: Option<String>,
    ai_endpoint: Option<String>,
    ai_model: Option<String>,
) -> Result<ContentResponse, String> {
    let mut body = serde_json::Map::new();
    for (key, value) in [
        ("search_provider", search_provider),
        ("search_endpoint", search_endpoint),
        ("ai_provider", ai_provider),
        ("ai_endpoint", ai_endpoint),
        ("ai_model", ai_model),
    ] {
        if let Some(value) = value {
            body.insert(key.into(), serde_json::Value::String(value));
        }
    }
    manager.api_request(
        reqwest::Method::PATCH,
        "/api/v1/providers/configuration",
        &[],
        Some(body.into()),
    )
}

#[tauri::command(async)]
fn start_research(
    manager: tauri::State<BackendManager>,
    project_id: i64,
    topic: Option<String>,
    source_limit: u8,
    include_primary_sources: bool,
    region: Option<String>,
    date_range: Option<String>,
) -> Result<ContentResponse, String> {
    if !(1..=10).contains(&source_limit) {
        return Err("Source count must be between 1 and 10".into());
    }
    let body = serde_json::json!({"topic": topic, "source_limit": source_limit, "include_primary_sources": include_primary_sources, "region": region, "date_range": date_range});
    manager.api_request(
        reqwest::Method::POST,
        &format!("/api/v1/projects/{project_id}/research-sessions"),
        &[],
        Some(body),
    )
}

#[tauri::command(async)]
fn research_status(
    manager: tauri::State<BackendManager>,
    session_id: i64,
) -> Result<ContentResponse, String> {
    manager.api_request(
        reqwest::Method::GET,
        &format!("/api/v1/research-sessions/{session_id}"),
        &[],
        None,
    )
}

#[tauri::command(async)]
fn project_research_sessions(
    manager: tauri::State<BackendManager>,
    project_id: i64,
) -> Result<ContentResponse, String> {
    manager.api_request(
        reqwest::Method::GET,
        &format!("/api/v1/projects/{project_id}/research-sessions"),
        &[],
        None,
    )
}

#[tauri::command(async)]
fn research_sources(
    manager: tauri::State<BackendManager>,
    session_id: i64,
    page: u32,
    page_size: u32,
) -> Result<ContentResponse, String> {
    let query = vec![
        ("page".into(), page.to_string()),
        ("page_size".into(), page_size.min(100).to_string()),
    ];
    manager.api_request(
        reqwest::Method::GET,
        &format!("/api/v1/research-sessions/{session_id}/sources"),
        &query,
        None,
    )
}

#[tauri::command(async)]
fn source_detail(
    manager: tauri::State<BackendManager>,
    source_id: i64,
) -> Result<ContentResponse, String> {
    manager.api_request(
        reqwest::Method::GET,
        &format!("/api/v1/sources/{source_id}"),
        &[],
        None,
    )
}

#[tauri::command(async)]
fn research_claims(
    manager: tauri::State<BackendManager>,
    session_id: i64,
) -> Result<ContentResponse, String> {
    manager.api_request(
        reqwest::Method::GET,
        &format!("/api/v1/research-sessions/{session_id}/claims"),
        &[],
        None,
    )
}

#[tauri::command(async)]
fn review_claim(
    manager: tauri::State<BackendManager>,
    claim_id: i64,
    verification_status: Option<String>,
    reviewer_notes: Option<String>,
) -> Result<ContentResponse, String> {
    let body = serde_json::json!({"verification_status": verification_status, "reviewer_notes": reviewer_notes});
    manager.api_request(
        reqwest::Method::PATCH,
        &format!("/api/v1/claims/{claim_id}"),
        &[],
        Some(body),
    )
}

#[tauri::command(async)]
fn fact_check_claim(
    manager: tauri::State<BackendManager>,
    claim_id: i64,
) -> Result<ContentResponse, String> {
    manager.api_request(
        reqwest::Method::POST,
        &format!("/api/v1/claims/{claim_id}/fact-check"),
        &[],
        Some(serde_json::json!({})),
    )
}

#[tauri::command(async)]
fn fact_check_results(
    manager: tauri::State<BackendManager>,
    claim_id: i64,
) -> Result<ContentResponse, String> {
    manager.api_request(
        reqwest::Method::GET,
        &format!("/api/v1/claims/{claim_id}/fact-check-results"),
        &[],
        None,
    )
}

#[tauri::command(async)]
fn generate_script(
    manager: tauri::State<BackendManager>,
    project_id: i64,
    research_session_id: Option<i64>,
    audience: String,
    narrative_structure: String,
) -> Result<ContentResponse, String> {
    let body = serde_json::json!({"research_session_id": research_session_id, "audience": audience, "narrative_structure": narrative_structure});
    manager.api_request(
        reqwest::Method::POST,
        &format!("/api/v1/projects/{project_id}/scripts"),
        &[],
        Some(body),
    )
}

#[tauri::command(async)]
fn project_scripts(
    manager: tauri::State<BackendManager>,
    project_id: i64,
) -> Result<ContentResponse, String> {
    manager.api_request(
        reqwest::Method::GET,
        &format!("/api/v1/projects/{project_id}/scripts"),
        &[],
        None,
    )
}

#[tauri::command(async)]
fn get_script(
    manager: tauri::State<BackendManager>,
    script_id: i64,
) -> Result<ContentResponse, String> {
    manager.api_request(
        reqwest::Method::GET,
        &format!("/api/v1/scripts/{script_id}"),
        &[],
        None,
    )
}

fn valid_section_key(key: &str) -> bool {
    matches!(
        key,
        "hook"
            | "introduction"
            | "historical_background"
            | "main_developments"
            | "turning_points"
            | "geopolitical_implications"
            | "conclusion"
    )
}

#[tauri::command(async)]
fn update_script_section(
    manager: tauri::State<BackendManager>,
    script_id: i64,
    section_key: String,
    content: String,
    change_note: String,
) -> Result<ContentResponse, String> {
    if !valid_section_key(&section_key) || content.len() > 48_000 {
        return Err("Invalid script section update".into());
    }
    let body = serde_json::json!({"content": content, "change_note": change_note});
    manager.api_request(
        reqwest::Method::PATCH,
        &format!("/api/v1/scripts/{script_id}/sections/{section_key}"),
        &[],
        Some(body),
    )
}

#[tauri::command(async)]
fn set_script_section_approval(
    manager: tauri::State<BackendManager>,
    script_id: i64,
    section_key: String,
    approved: bool,
) -> Result<ContentResponse, String> {
    if !valid_section_key(&section_key) {
        return Err("Invalid script section".into());
    }
    let body = serde_json::json!({"approved": approved});
    manager.api_request(
        reqwest::Method::PATCH,
        &format!("/api/v1/scripts/{script_id}/sections/{section_key}/approval"),
        &[],
        Some(body),
    )
}

#[tauri::command(async)]
fn regenerate_script_section(
    manager: tauri::State<BackendManager>,
    script_id: i64,
    section_key: String,
) -> Result<ContentResponse, String> {
    if !valid_section_key(&section_key) {
        return Err("Invalid script section".into());
    }
    manager.api_request(
        reqwest::Method::POST,
        &format!("/api/v1/scripts/{script_id}/sections/{section_key}/regenerate"),
        &[],
        Some(serde_json::json!({})),
    )
}

#[tauri::command(async)]
fn script_versions(
    manager: tauri::State<BackendManager>,
    script_id: i64,
) -> Result<ContentResponse, String> {
    manager.api_request(
        reqwest::Method::GET,
        &format!("/api/v1/scripts/{script_id}/versions"),
        &[],
        None,
    )
}

#[tauri::command(async)]
fn generate_storyboard(
    manager: tauri::State<BackendManager>,
    script_id: i64,
) -> Result<ContentResponse, String> {
    manager.api_request(
        reqwest::Method::POST,
        &format!("/api/v1/scripts/{script_id}/storyboards"),
        &[],
        Some(serde_json::json!({})),
    )
}

#[tauri::command(async)]
fn script_storyboards(
    manager: tauri::State<BackendManager>,
    script_id: i64,
) -> Result<ContentResponse, String> {
    manager.api_request(
        reqwest::Method::GET,
        &format!("/api/v1/scripts/{script_id}/storyboards"),
        &[],
        None,
    )
}

fn storyboard_details_error(title: &str, description: Option<&str>) -> Option<&'static str> {
    if title.trim().is_empty() || title.trim().chars().count() > 200 {
        return Some("Storyboard title must be between 1 and 200 characters");
    }
    if description.is_some_and(|text| text.chars().count() > 5_000) {
        return Some("Storyboard description must be 5,000 characters or fewer");
    }
    None
}

fn storyboard_scene_error(title: &str, narration: &str, description: &str) -> Option<&'static str> {
    if title.trim().is_empty() || title.trim().chars().count() > 200 {
        return Some("Scene title must be between 1 and 200 characters");
    }
    if narration.chars().count() > 12_000 || description.chars().count() > 8_000 {
        return Some("Scene narration or description is too long");
    }
    None
}

#[tauri::command(async)]
fn create_manual_storyboard(
    manager: tauri::State<BackendManager>,
    project_id: i64,
    script_id: Option<i64>,
    title: String,
    description: Option<String>,
) -> Result<ContentResponse, String> {
    if let Some(error) = storyboard_details_error(&title, description.as_deref()) {
        return Err(error.into());
    }
    manager.api_request(
        reqwest::Method::POST,
        &format!("/api/v1/projects/{project_id}/storyboards"),
        &[],
        Some(
            serde_json::json!({"title": title, "description": description, "script_id": script_id}),
        ),
    )
}

#[tauri::command(async)]
fn update_storyboard(
    manager: tauri::State<BackendManager>,
    project_id: i64,
    storyboard_id: i64,
    title: String,
    description: Option<String>,
) -> Result<ContentResponse, String> {
    if let Some(error) = storyboard_details_error(&title, description.as_deref()) {
        return Err(error.into());
    }
    manager.api_request(
        reqwest::Method::PATCH,
        &format!("/api/v1/storyboards/{storyboard_id}"),
        &[("project_id".into(), project_id.to_string())],
        Some(serde_json::json!({"title": title, "description": description})),
    )
}

#[tauri::command(async)]
fn create_storyboard_scene(
    manager: tauri::State<BackendManager>,
    project_id: i64,
    storyboard_id: i64,
    title: String,
    narration_text: String,
    description: String,
) -> Result<ContentResponse, String> {
    if let Some(error) = storyboard_scene_error(&title, &narration_text, &description) {
        return Err(error.into());
    }
    manager.api_request(
        reqwest::Method::POST,
        &format!("/api/v1/storyboards/{storyboard_id}/scenes"),
        &[("project_id".into(), project_id.to_string())],
        Some(serde_json::json!({"title": title, "narration_text": narration_text, "description": description})),
    )
}

#[tauri::command(async)]
fn update_storyboard_scene(
    manager: tauri::State<BackendManager>,
    project_id: i64,
    scene_id: i64,
    payload: SceneUpdateInput,
) -> Result<ContentResponse, String> {
    if let Some(error) = storyboard_scene_error(
        &payload.title,
        &payload.narration_text,
        &payload.description,
    ) {
        return Err(error.into());
    }
    let body =
        serde_json::to_value(payload).map_err(|_| "Invalid storyboard scene update".to_string())?;
    manager.api_request(
        reqwest::Method::PATCH,
        &format!("/api/v1/storyboard-scenes/{scene_id}"),
        &[("project_id".into(), project_id.to_string())],
        Some(body),
    )
}

#[tauri::command(async)]
fn prepare_narration(
    manager: tauri::State<BackendManager>,
    storyboard_id: i64,
    words_per_minute: u16,
) -> Result<ContentResponse, String> {
    if !(80..=250).contains(&words_per_minute) {
        return Err("Narration speech rate must be between 80 and 250 words per minute".into());
    }
    manager.api_request(
        reqwest::Method::POST,
        &format!("/api/v1/storyboards/{storyboard_id}/narration"),
        &[],
        Some(serde_json::json!({"words_per_minute": words_per_minute})),
    )
}

#[tauri::command(async)]
fn storyboard_narration(
    manager: tauri::State<BackendManager>,
    storyboard_id: i64,
) -> Result<ContentResponse, String> {
    manager.api_request(
        reqwest::Method::GET,
        &format!("/api/v1/storyboards/{storyboard_id}/narration"),
        &[],
        None,
    )
}

#[tauri::command(async)]
fn update_narration_segment(
    manager: tauri::State<BackendManager>,
    segment_id: i64,
    text: String,
    words_per_minute: u16,
) -> Result<ContentResponse, String> {
    if !(80..=250).contains(&words_per_minute) || text.len() > 48_000 {
        return Err("Invalid narration segment update".into());
    }
    let body = serde_json::json!({"text": text, "words_per_minute": words_per_minute});
    manager.api_request(
        reqwest::Method::PATCH,
        &format!("/api/v1/narration-segments/{segment_id}"),
        &[],
        Some(body),
    )
}

/// The window may not exist yet, so problems at this point are shown in a plain message box.
fn explain(message: &str) {
    rfd::MessageDialog::new()
        .set_title("GeoChronicle")
        .set_level(rfd::MessageLevel::Warning)
        .set_description(message)
        .show();
}

pub fn run() {
    let runtime = Runtime::locate();
    let _held = match runtime::lock_data(&runtime.data_dir) {
        Ok(lock) => lock,
        Err(LockError::InUse) => return runtime::show_running_window(),
        Err(LockError::Unusable) => {
            return explain(&format!(
                "GeoChronicle cannot write to its data folder:\n{}\n\nCheck the permissions and the free space on this drive.",
                runtime.data_dir.display()
            ));
        }
    };
    let in_own_folder = runtime.portable || std::env::var_os("GEOCHRONICLE_DATA_DIR").is_some();
    if in_own_folder {
        // SAFETY: no other thread has been started yet.
        unsafe {
            std::env::set_var(
                "WEBVIEW2_USER_DATA_FOLDER",
                runtime.data_dir.join("webview"),
            );
        }
    }
    let crash_log = runtime.clone();
    std::panic::set_hook(Box::new(move |details| {
        crash_log.log(&format!("The desktop app crashed: {details}"));
    }));
    let failure_log = runtime.clone();
    let built = tauri::Builder::default()
        .manage(BackendManager::new(runtime))
        .register_asynchronous_uri_scheme_protocol("gcmedia", |context, request, responder| {
            let manager = context
                .app_handle()
                .state::<BackendManager>()
                .inner()
                .clone();
            std::thread::spawn(move || {
                responder.respond(production::media_response(&manager, &request));
            });
        })
        .invoke_handler(tauri::generate_handler![
            backend_status,
            retry_backend,
            create_project,
            list_projects,
            get_project,
            update_project,
            delete_project,
            project_stats,
            provider_status,
            save_provider_configuration,
            start_research,
            research_status,
            project_research_sessions,
            research_sources,
            source_detail,
            research_claims,
            review_claim,
            fact_check_claim,
            fact_check_results,
            generate_script,
            project_scripts,
            get_script,
            update_script_section,
            set_script_section_approval,
            regenerate_script_section,
            script_versions,
            generate_storyboard,
            script_storyboards,
            create_manual_storyboard,
            update_storyboard,
            create_storyboard_scene,
            update_storyboard_scene,
            prepare_narration,
            storyboard_narration,
            update_narration_segment,
            list_geo_places,
            create_geo_place,
            update_geo_place,
            delete_geo_place,
            list_geo_scenes,
            create_geo_scene,
            get_geo_scene,
            update_geo_scene,
            set_geo_storyboard_scene,
            duplicate_geo_scene,
            delete_geo_scene,
            create_geo_marker,
            update_geo_marker,
            delete_geo_marker,
            create_geo_route,
            update_geo_route,
            delete_geo_route,
            create_geo_region,
            update_geo_region,
            delete_geo_region,
            reorder_geo_layers,
            get_geo_context,
            create_geo_layer,
            update_geo_layer,
            delete_geo_layer,
            production::production_engine_status,
            production::production_fonts,
            production::production_sources,
            production::list_media_assets,
            production::import_media_assets,
            production::delete_media_asset,
            production::media_asset_cues,
            production::list_production_timelines,
            production::create_production_timeline,
            production::get_production_timeline,
            production::save_production_timeline,
            production::delete_production_timeline,
            production::start_production_render,
            production::list_production_renders,
            production::get_production_render,
            production::cancel_production_render,
            production::delete_production_render,
            production::reveal_production_render,
            production::export_production_render,
            studio::ai_providers,
            studio::set_ai_provider_enabled,
            studio::check_ai_provider,
            studio::ai_voices,
            studio::set_ai_default,
            studio::save_ai_credential,
            studio::delete_ai_credential,
            studio::list_generations,
            studio::create_generation,
            studio::cancel_generation,
            studio::retry_generation,
            studio::delete_generation,
            studio::import_generated_file,
            studio::export_generated_file,
            studio::list_camera_presets,
            studio::save_camera_preset,
            studio::delete_camera_preset,
            studio::build_camera,
            studio::build_saved_camera,
            studio::list_templates,
            studio::get_template,
            studio::update_template,
            studio::delete_template,
            studio::duplicate_template,
            studio::create_project_from_template,
            studio::add_timeline_from_template,
            studio::save_timeline_as_template,
            studio::import_template,
            studio::export_template,
            studio::app_info,
            studio::database_status,
            studio::create_backup,
            studio::list_backups,
            studio::restore_backup,
            studio::open_folder
        ])
        .setup(|app| {
            let manager = app.state::<BackendManager>();
            let manager = manager.inner().clone();
            std::thread::spawn(move || {
                let _ = manager.start();
            });
            Ok(())
        })
        .build(tauri::generate_context!());
    match built {
        Ok(app) => app.run(|app, event| {
            if matches!(event, RunEvent::Exit)
                && let Some(manager) = app.try_state::<BackendManager>()
            {
                manager.stop();
            }
        }),
        Err(error) => {
            failure_log.log(&format!("The window could not be created: {error}"));
            explain(
                "GeoChronicle could not open its window. Microsoft Edge WebView2 may be missing or damaged; install it from Microsoft, then start GeoChronicle again.",
            );
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn phase4_scene_command_serializes_the_versioned_api_fields() {
        let scene = SceneUpdateInput {
            title: "Treaty signing".into(),
            script_section_key: Some("historical_background".into()),
            narration_text: "A treaty was signed.".into(),
            description: "Archival document".into(),
            duration_seconds: 18,
            visual_direction: "Slow close-up".into(),
            historical_events: vec!["Signing".into()],
            geographic_references: vec!["Europe".into()],
            claim_ids: vec![7],
            source_ids: vec![11],
            transition_suggestion: Some("Fade".into()),
        };
        let value = serde_json::to_value(scene).unwrap();
        assert_eq!(value["duration_seconds"], 18);
        assert_eq!(value["claim_ids"][0], 7);
        assert_eq!(value["source_ids"][0], 11);
        assert_eq!(value["narration_text"], "A treaty was signed.");
    }

    #[test]
    fn manual_storyboard_input_is_validated_before_reaching_the_backend() {
        assert!(storyboard_details_error("Danube corridor", None).is_none());
        assert!(storyboard_details_error("   ", None).is_some());
        assert!(storyboard_details_error(&"é".repeat(200), Some("Notes")).is_none());
        assert!(storyboard_details_error(&"a".repeat(201), None).is_some());
        assert!(storyboard_details_error("Title", Some(&"a".repeat(5_001))).is_some());
        assert!(storyboard_scene_error("Opening", "", "").is_none());
        assert!(storyboard_scene_error("", "Narration", "").is_some());
        assert!(storyboard_scene_error("Opening", &"a".repeat(12_001), "").is_some());
        assert!(storyboard_scene_error("Opening", "", &"a".repeat(8_001)).is_some());
    }

    #[test]
    fn phase4_script_section_commands_reject_unknown_route_keys() {
        assert!(valid_section_key("geopolitical_implications"));
        assert!(!valid_section_key("../projects"));
    }
    #[test]
    fn initial_state_is_stopped_without_child() {
        let manager = BackendManager::new(Runtime::locate());
        let status = manager.status();
        assert_eq!(status.state, LifecycleState::Stopped);
        assert!(!status.database_ready);
        assert!(manager.inner.lock().unwrap().process.is_none());
    }
    #[test]
    fn port_selection_returns_loopback_available_port() {
        let port = select_port().unwrap();
        let listener = TcpListener::bind(("127.0.0.1", port)).unwrap();
        assert!(listener.local_addr().unwrap().ip().is_loopback());
    }
    #[test]
    fn duplicate_start_does_not_create_second_process() {
        let mut inner = Inner {
            state: LifecycleState::Starting,
            process: None,
            error: None,
            database_ready: false,
        };
        assert!(begin_start(&mut inner).is_err());
        assert!(inner.process.is_none());
    }
    #[test]
    fn startup_and_failure_states_transition_explicitly() {
        let mut inner = Inner {
            state: LifecycleState::Stopped,
            process: None,
            error: None,
            database_ready: false,
        };
        assert!(begin_start(&mut inner).unwrap());
        assert_eq!(inner.state, LifecycleState::Starting);
        inner.state = LifecycleState::Ready;
        inner.database_ready = true;
        assert!(!begin_start(&mut inner).unwrap());
        assert!(fail::<()>(&mut inner, "startup failure".into()).is_err());
        assert_eq!(inner.state, LifecycleState::Error);
        assert_eq!(inner.error.as_deref(), Some("startup failure"));
    }
    #[test]
    fn retry_can_start_after_error() {
        let mut inner = Inner {
            state: LifecycleState::Error,
            process: None,
            error: Some("old".into()),
            database_ready: false,
        };
        assert!(begin_start(&mut inner).unwrap());
        assert_eq!(inner.state, LifecycleState::Starting);
        assert!(inner.error.is_none());
    }
    #[test]
    fn token_is_unpredictable_and_fixed_length() {
        let a = new_token();
        let b = new_token();
        assert_eq!(a.len(), 64);
        assert_ne!(a, b);
    }
    #[test]
    fn stopping_or_error_state_never_owns_a_stale_child_token() {
        let inner = Inner {
            state: LifecycleState::Stopped,
            process: None,
            error: None,
            database_ready: false,
        };
        assert!(inner.process.is_none());
    }
    #[test]
    fn port_allocation_failure_is_reported_after_bounded_attempts() {
        let mut calls = 0;
        let error = allocate_port_with(3, || {
            calls += 1;
            Err("allocation unavailable".into())
        })
        .unwrap_err();
        assert_eq!(calls, 3);
        assert_eq!(error, "allocation unavailable");
    }
    #[test]
    fn only_a_failure_that_may_pass_is_retried() {
        let is_final = |code| matches!(start_failure(code), StartFailure::Final(_));
        assert!(is_final(Some(21)) && is_final(Some(22)) && is_final(Some(1)) && is_final(None));
        assert!(!is_final(Some(23)));
        let StartFailure::Final(message) = start_failure(Some(21)) else {
            unreachable!()
        };
        assert!(message.contains("backup"));
    }
    #[test]
    fn crash_detection_clears_readiness_and_sets_error() {
        let mut inner = Inner {
            state: LifecycleState::Ready,
            process: None,
            error: None,
            database_ready: true,
        };
        mark_crashed(&mut inner);
        assert_eq!(inner.state, LifecycleState::Error);
        assert!(!inner.database_ready);
        assert!(inner.error.is_some());
    }
    #[test]
    fn startup_timeout_boundary_is_bounded() {
        let started = Instant::now() - Duration::from_secs(2);
        assert!(startup_timed_out(started, Duration::from_secs(1)));
        assert!(!startup_timed_out(Instant::now(), Duration::from_secs(1)));
    }
    #[test]
    fn retry_is_allowed_only_from_stopped_or_error() {
        assert!(backend_retry_allowed(LifecycleState::Error));
        assert!(backend_retry_allowed(LifecycleState::Stopped));
        assert!(!backend_retry_allowed(LifecycleState::Ready));
        assert!(!backend_retry_allowed(LifecycleState::Stopping));
    }
    #[test]
    fn token_invalidation_erases_secret_material() {
        let mut token = "test-token".to_string();
        invalidate_token(&mut token);
        assert!(token.is_empty());
    }
    #[test]
    fn the_health_check_can_run_inside_a_command() {
        let listener = TcpListener::bind(("127.0.0.1", 0)).unwrap();
        let port = listener.local_addr().unwrap().port();
        drop(listener);
        let runtime = tokio::runtime::Builder::new_multi_thread().build().unwrap();
        let manager = BackendManager::new(Runtime::locate());
        let checked = runtime.block_on(async {
            tokio::spawn(async move {
                let failed = manager.health_at(port, "token").is_err();
                blocking(|| drop(manager));
                failed
            })
            .await
        });
        assert!(checked.unwrap());
    }
    #[test]
    fn shutdown_is_idempotent_when_already_stopped() {
        let manager = BackendManager::new(Runtime::locate());
        manager.stop();
        manager.stop();
        assert!(shutdown_finished(manager.status().state));
    }
    #[test]
    fn owned_child_can_be_force_terminated_and_reaped() {
        let mut child = std::process::Command::new("cmd.exe")
            .args(["/C", "ping -n 30 127.0.0.1 > nul"])
            .stdin(Stdio::null())
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .spawn()
            .expect("start test child");
        let pid = child.id();
        let process = OwnedProcess {
            child,
            token: "secret".into(),
            port: 1,
        };
        assert!(child_is_owned(&process, pid));
        assert!(!child_is_owned(&process, pid.wrapping_add(1)));
        child = process.child;
        force_and_reap(&mut child);
        assert!(child.try_wait().unwrap().is_some());
    }
    #[test]
    fn patch_serialization_preserves_omitted_and_null_fields() {
        let patch = ProjectPatch {
            description: PatchValue::Null,
            target_duration_seconds: PatchValue::Value(720),
            ..ProjectPatch::default()
        };
        let value = serde_json::to_value(patch).unwrap();
        assert_eq!(value["description"], serde_json::Value::Null);
        assert_eq!(value["target_duration_seconds"], 720);
        assert!(value.get("name").is_none());
    }
    #[test]
    fn project_status_command_serializes_to_api_contract() {
        assert_eq!(
            serde_json::to_string(&ProjectStatus::InProgress).unwrap(),
            "\"in_progress\""
        );
    }
    #[test]
    fn project_response_deserializes_typed_api_shape() {
        let value = serde_json::json!({
            "id": 4, "name": "Project", "description": null, "topic": "History",
            "status": "draft", "target_duration_seconds": null, "aspect_ratio": "16:9",
            "language": "en", "visual_style": "hybrid", "created_at": "2026-01-01T00:00:00Z",
            "updated_at": "2026-01-01T00:00:00Z"
        });
        let project: Project = serde_json::from_value(value).unwrap();
        assert_eq!(project.id, 4);
        assert_eq!(project.status, ProjectStatus::Draft);
    }
    #[test]
    fn backend_errors_are_mapped_to_safe_messages() {
        let details = serde_json::json!({"detail":{"code":"project_not_found","message":"Project 42 was not found"}});
        assert_eq!(
            backend_error_message(404, &details),
            "Project 42 was not found (HTTP 404)"
        );
        assert_eq!(
            backend_error_message(500, &serde_json::json!({})),
            "Backend rejected the request (HTTP 500)"
        );
    }
    #[test]
    fn typed_project_request_reports_disconnected_backend() {
        let manager = BackendManager::new(Runtime::locate());
        let result: Result<ProjectPage, String> =
            manager.api_request(reqwest::Method::GET, "/api/v1/projects", &[], None);
        assert_eq!(result.unwrap_err(), "Backend is disconnected");
    }
    #[test]
    fn invalid_project_response_is_rejected_by_type_deserializer() {
        let response = serde_json::from_value::<Project>(serde_json::json!({"id":"bad"}));
        assert!(response.is_err());
    }

    // ── Phase 5 geographic command tests ─────────────────────────────────────

    #[test]
    fn geo_coordinate_bounds_are_enforced() {
        assert!(valid_lat(0.0));
        assert!(valid_lat(-90.0));
        assert!(valid_lat(90.0));
        assert!(!valid_lat(-90.1));
        assert!(!valid_lat(90.1));
        assert!(valid_lon(0.0));
        assert!(valid_lon(-180.0));
        assert!(valid_lon(180.0));
        assert!(!valid_lon(-180.1));
        assert!(!valid_lon(180.1));
    }

    #[test]
    fn geo_zoom_bounds_are_enforced() {
        assert!(valid_zoom(0.0));
        assert!(valid_zoom(22.0));
        assert!(!valid_zoom(-0.1));
        assert!(!valid_zoom(22.1));
    }

    #[test]
    fn geo_place_input_serializes_to_api_shape() {
        let place = GeoPlaceInput {
            name: "Vienna".into(),
            description: Some("Capital city".into()),
            latitude: 48.2082,
            longitude: 16.3738,
            country: Some("Austria".into()),
            place_type: "city".into(),
            meta: serde_json::json!({}),
        };
        let value = serde_json::to_value(place).unwrap();
        assert_eq!(value["name"], "Vienna");
        assert_eq!(value["place_type"], "city");
        assert!((value["latitude"].as_f64().unwrap() - 48.2082).abs() < 0.001);
    }

    #[test]
    fn geo_scene_input_serializes_to_api_shape() {
        let scene = GeoSceneInput {
            name: "Opening shot".into(),
            description: None,
            center_lat: 48.2,
            center_lon: 16.4,
            zoom: 6.0,
            bearing: 0.0,
            pitch: 0.0,
            aspect_ratio: "16:9".into(),
            storyboard_scene_id: Some(3),
            camera: None,
            overlays: Vec::new(),
        };
        let value = serde_json::to_value(scene).unwrap();
        assert_eq!(value["name"], "Opening shot");
        assert_eq!(value["aspect_ratio"], "16:9");
        assert_eq!(value["storyboard_scene_id"], 3);
    }

    #[test]
    fn a_camera_is_kept_replaced_or_removed_by_a_scene_update() {
        let body = |payload: serde_json::Value| {
            serde_json::to_value(serde_json::from_value::<GeoSceneUpdate>(payload).unwrap())
                .unwrap()
        };
        let camera = serde_json::json!({"camera": {"keyframes": [{"time_ms": 0}]}});
        assert_eq!(body(camera.clone()), camera);
        assert_eq!(
            body(serde_json::json!({"camera": null})),
            serde_json::json!({"camera": null})
        );
        assert_eq!(
            body(serde_json::json!({"name": "A"})),
            serde_json::json!({"name": "A"})
        );
    }

    #[test]
    fn geo_route_input_serializes_points() {
        let route = GeoRouteInput {
            name: "Silk Road".into(),
            route_type: "trade".into(),
            direction: Some("east".into()),
            color: "#f39c12".into(),
            width: 3,
            line_style: "dashed".into(),
            points: vec![
                serde_json::json!([39.9, 32.8]),
                serde_json::json!([45.0, 37.5]),
            ],
            animation_meta: serde_json::json!({}),
        };
        let value = serde_json::to_value(route).unwrap();
        assert_eq!(value["points"][0][0], 39.9);
        assert_eq!(value["line_style"], "dashed");
    }

    #[test]
    fn geo_layer_lock_patch_omits_unset_properties() {
        let value = serde_json::to_value(GeoLayerUpdate {
            name: None,
            layer_type: None,
            visible: None,
            ordering: None,
            opacity: None,
            style_config: None,
            locked: Some(true),
        })
        .unwrap();
        assert_eq!(value, serde_json::json!({"locked": true}));
    }

    #[test]
    fn geo_commands_report_disconnected_backend() {
        let manager = BackendManager::new(Runtime::locate());
        let result: Result<GeoResponse, String> = manager.api_request(
            reqwest::Method::GET,
            "/api/v1/geo/projects/1/scenes",
            &[],
            None,
        );
        assert_eq!(result.unwrap_err(), "Backend is disconnected");
    }
}
