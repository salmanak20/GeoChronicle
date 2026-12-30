//! Where the program files and the user's data are, and what protects them.
//!
//! A release build uses only the backend and FFmpeg that were installed beside it. A debug build uses the
//! repository's Python environment and the FFmpeg on PATH.

use serde::Serialize;
use std::{
    fs::{self, File, OpenOptions},
    io::Write,
    path::{Path, PathBuf},
    process::{Child, Command},
};

const DATA_FOLDER: &str = "GeoChronicle";
/// Its presence beside the program makes the copy portable: everything stays in the `data` folder next to it.
const PORTABLE_MARKER: &str = "portable.txt";
const DATABASE: &str = "geochronicle.db";
const MAX_LOG_BYTES: u64 = 2 * 1024 * 1024;

#[derive(Clone)]
pub struct Runtime {
    pub data_dir: PathBuf,
    pub portable: bool,
    program: PathBuf,
    arguments: Vec<&'static str>,
    working_dir: PathBuf,
    ffmpeg_dir: Option<PathBuf>,
}

impl Runtime {
    pub fn locate() -> Self {
        let folder = std::env::current_exe()
            .ok()
            .and_then(|file| file.parent().map(Path::to_path_buf))
            .unwrap_or_default();
        let portable = folder.join(PORTABLE_MARKER).is_file();
        let data_dir = data_dir(
            std::env::var_os("GEOCHRONICLE_DATA_DIR").map(PathBuf::from),
            portable.then(|| folder.join("data")),
            std::env::var_os("LOCALAPPDATA").map(PathBuf::from),
        );
        if cfg!(debug_assertions) {
            Self::development(data_dir)
        } else {
            Self::installed(&folder, data_dir, portable)
        }
    }

    fn installed(folder: &Path, data_dir: PathBuf, portable: bool) -> Self {
        let working_dir = folder.join("backend");
        Self {
            data_dir,
            portable,
            program: working_dir.join("geochronicle-backend.exe"),
            arguments: Vec::new(),
            working_dir,
            ffmpeg_dir: Some(folder.join("ffmpeg")),
        }
    }

    fn development(data_dir: PathBuf) -> Self {
        let working_dir = Path::new(env!("CARGO_MANIFEST_DIR")).join("../../../services/backend");
        Self {
            data_dir,
            portable: false,
            program: working_dir.join(".venv/Scripts/python.exe"),
            arguments: vec!["run.py"],
            working_dir,
            ffmpeg_dir: None,
        }
    }

    /// Explains which program files are missing, or returns None.
    pub fn problem(&self) -> Option<&'static str> {
        if self.program.is_file() {
            return None;
        }
        Some(if cfg!(debug_assertions) {
            "The Python environment for development is missing. Set up services/backend first."
        } else {
            "Program files are missing. Install GeoChronicle again; your projects are kept."
        })
    }

    pub fn command(&self) -> Command {
        let mut command = Command::new(&self.program);
        command
            .args(&self.arguments)
            .current_dir(&self.working_dir)
            .env("GEOCHRONICLE_DATA_DIR", &self.data_dir)
            .env("PYTHONUTF8", "1");
        if let Some(folder) = &self.ffmpeg_dir {
            command.env("GEOCHRONICLE_FFMPEG_DIR", folder);
        }
        hide_window(&mut command);
        command
    }

    pub fn log_path(&self) -> PathBuf {
        self.data_dir.join("logs").join("backend.log")
    }

    /// Opens the log for appending. A large one is set aside first, replacing the one set aside before it.
    pub fn open_log(&self) -> std::io::Result<File> {
        let path = self.log_path();
        fs::create_dir_all(path.parent().unwrap_or(&self.data_dir))?;
        if fs::metadata(&path).is_ok_and(|file| file.len() > MAX_LOG_BYTES) {
            fs::rename(&path, path.with_extension("old.log"))?;
        }
        OpenOptions::new().create(true).append(true).open(path)
    }

    pub fn log(&self, message: &str) {
        if let Ok(mut file) = self.open_log() {
            let _ = writeln!(
                file,
                "{}",
                serde_json::json!({"logger": "desktop", "message": message})
            );
        }
    }

    // ── Backups ──────────────────────────────────────────────────────────────

    pub fn backups_dir(&self) -> PathBuf {
        self.data_dir.join("backups")
    }

    /// Newest first. Read here rather than from the backend, which does not run when the database is damaged.
    pub fn backups(&self) -> Vec<Backup> {
        let mut found: Vec<Backup> = fs::read_dir(self.backups_dir())
            .into_iter()
            .flatten()
            .flatten()
            .filter_map(|entry| {
                let name = entry.file_name().into_string().ok()?;
                let reason = backup_reason(&name)?.to_owned();
                let size_bytes = entry.metadata().ok()?.len();
                Some(Backup {
                    name,
                    reason,
                    size_bytes,
                })
            })
            .collect();
        found.sort_by(|a, b| b.name.cmp(&a.name));
        found
    }

    /// Puts a backup in place of the database. The replaced database is kept beside the backups.
    /// The backend must not be running.
    pub fn restore(&self, name: &str, stamp: u128) -> Result<(), String> {
        const FAILED: &str =
            "The backup could not be restored. Check the free space on this drive.";
        if backup_reason(name).is_none() {
            return Err("This backup was not found".into());
        }
        let source = self.backups_dir().join(name);
        if !source.is_file() {
            return Err("This backup was not found".into());
        }
        let database = self.data_dir.join(DATABASE);
        let incoming = self.data_dir.join("geochronicle.restoring");
        // Copy first: until the last step, the current database stays where it is.
        if fs::copy(&source, &incoming).is_err() {
            let _ = fs::remove_file(&incoming);
            return Err(FAILED.into());
        }
        let replaced = self.backups_dir().join(format!("replaced-{stamp}.db"));
        for suffix in ["-journal", "-wal", "-shm"] {
            let extra = self.data_dir.join(format!("{DATABASE}{suffix}"));
            if extra.exists() {
                let _ = fs::rename(
                    &extra,
                    self.backups_dir()
                        .join(format!("replaced-{stamp}.db{suffix}")),
                );
            }
        }
        if database.exists() && fs::rename(&database, &replaced).is_err() {
            let _ = fs::remove_file(&incoming);
            return Err(FAILED.into());
        }
        if fs::rename(&incoming, &database).is_err() {
            let _ = fs::rename(&replaced, &database);
            let _ = fs::remove_file(&incoming);
            return Err(FAILED.into());
        }
        Ok(())
    }
}

#[derive(Serialize, Debug, PartialEq)]
pub struct Backup {
    pub name: String,
    pub reason: String,
    pub size_bytes: u64,
}

/// `geochronicle-YYYYMMDD-HHMMSSffffff-<reason>.db`, as written by the backend's backup service.
fn backup_reason(name: &str) -> Option<&str> {
    let mut parts = name
        .strip_prefix("geochronicle-")?
        .strip_suffix(".db")?
        .splitn(3, '-');
    let digits =
        |text: &str, length| text.len() == length && text.bytes().all(|c| c.is_ascii_digit());
    (digits(parts.next()?, 8) && digits(parts.next()?, 12)).then_some(())?;
    parts
        .next()
        .filter(|reason| ["manual", "before-update"].contains(reason))
}

fn data_dir(chosen: Option<PathBuf>, portable: Option<PathBuf>, local: Option<PathBuf>) -> PathBuf {
    chosen
        .filter(|path| path.is_absolute())
        .or(portable)
        .unwrap_or_else(|| local.unwrap_or_else(std::env::temp_dir).join(DATA_FOLDER))
}

/// Holds the data folder for as long as the app runs, so that two copies never work on one database.
pub fn lock_data(folder: &Path) -> Result<File, LockError> {
    fs::create_dir_all(folder).map_err(|_| LockError::Unusable)?;
    let mut options = OpenOptions::new();
    options.create(true).write(true).truncate(false);
    #[cfg(windows)]
    {
        use std::os::windows::fs::OpenOptionsExt;
        const FILE_FLAG_DELETE_ON_CLOSE: u32 = 0x0400_0000;
        options
            .share_mode(0)
            .custom_flags(FILE_FLAG_DELETE_ON_CLOSE);
    }
    options.open(folder.join("in-use.lock")).map_err(|error| {
        const SHARING_VIOLATION: i32 = 32;
        if error.raw_os_error() == Some(SHARING_VIOLATION) {
            LockError::InUse
        } else {
            LockError::Unusable
        }
    })
}

#[derive(Debug, PartialEq)]
pub enum LockError {
    InUse,
    Unusable,
}

#[cfg(windows)]
pub fn hide_window(command: &mut Command) {
    use std::os::windows::process::CommandExt;
    const CREATE_NO_WINDOW: u32 = 0x0800_0000;
    command.creation_flags(CREATE_NO_WINDOW);
}

#[cfg(not(windows))]
pub fn hide_window(_command: &mut Command) {}

/// Ties a child process, and everything it starts, to the life of this one. Even if the app is killed,
/// Windows then ends the backend and any FFmpeg it is running.
#[cfg(windows)]
pub fn end_with_this_process(child: &Child) -> bool {
    use std::{mem::size_of, os::windows::io::AsRawHandle, ptr, sync::OnceLock};
    use windows_sys::Win32::System::JobObjects::{
        AssignProcessToJobObject, CreateJobObjectW, JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE,
        JOBOBJECT_EXTENDED_LIMIT_INFORMATION, JobObjectExtendedLimitInformation,
        SetInformationJobObject,
    };
    // Kept open on purpose: closing the last handle is what ends the processes.
    static JOB: OnceLock<usize> = OnceLock::new();
    let job = *JOB.get_or_init(|| unsafe {
        let job = CreateJobObjectW(ptr::null(), ptr::null());
        let mut limits: JOBOBJECT_EXTENDED_LIMIT_INFORMATION = std::mem::zeroed();
        limits.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
        SetInformationJobObject(
            job,
            JobObjectExtendedLimitInformation,
            (&raw const limits).cast(),
            size_of::<JOBOBJECT_EXTENDED_LIMIT_INFORMATION>() as u32,
        );
        job as usize
    });
    unsafe { AssignProcessToJobObject(job as _, child.as_raw_handle()) != 0 }
}

#[cfg(not(windows))]
pub fn end_with_this_process(_child: &Child) -> bool {
    false
}

/// Brings the window of the copy that is already running to the front.
#[cfg(windows)]
pub fn show_running_window() {
    use windows_sys::Win32::UI::WindowsAndMessaging::{
        FindWindowW, SW_RESTORE, SetForegroundWindow, ShowWindow,
    };
    let title: Vec<u16> = "GeoChronicle\0".encode_utf16().collect();
    unsafe {
        let window = FindWindowW(std::ptr::null(), title.as_ptr());
        if !window.is_null() {
            ShowWindow(window, SW_RESTORE);
            SetForegroundWindow(window);
        }
    }
}

#[cfg(not(windows))]
pub fn show_running_window() {}

#[cfg(test)]
mod tests {
    use super::*;
    use std::process::Stdio;

    struct Scratch(PathBuf);

    impl Scratch {
        fn new(name: &str) -> Self {
            let folder = std::env::temp_dir().join(format!("gc-{name}-{}", std::process::id()));
            fs::create_dir_all(&folder).unwrap();
            Self(folder)
        }
    }

    impl Drop for Scratch {
        fn drop(&mut self) {
            let _ = fs::remove_dir_all(&self.0);
        }
    }

    #[test]
    fn data_goes_to_the_chosen_then_the_portable_then_the_usual_folder() {
        let (chosen, portable, local) = (
            Some(PathBuf::from("D:\\Library")),
            Some(PathBuf::from("E:\\App\\data")),
            Some(PathBuf::from("C:\\Local")),
        );
        assert_eq!(
            data_dir(chosen.clone(), portable.clone(), local.clone()),
            chosen.unwrap()
        );
        assert_eq!(
            data_dir(Some("relative".into()), portable.clone(), local.clone()),
            portable.unwrap()
        );
        assert_eq!(
            data_dir(None, None, local),
            PathBuf::from("C:\\Local\\GeoChronicle")
        );
    }

    #[test]
    fn an_installed_copy_uses_only_the_files_beside_it() {
        let scratch = Scratch::new("installed");
        let runtime = Runtime::installed(&scratch.0, scratch.0.join("data"), true);
        assert!(runtime.problem().is_some());
        fs::create_dir_all(scratch.0.join("backend")).unwrap();
        fs::write(scratch.0.join("backend/geochronicle-backend.exe"), "x").unwrap();
        assert_eq!(runtime.problem(), None);
        let command = runtime.command();
        assert!(Path::new(command.get_program()).starts_with(&scratch.0));
        let values: Vec<_> = command
            .get_envs()
            .filter_map(|(key, value)| Some((key.to_str()?, PathBuf::from(value?))))
            .collect();
        assert!(values.contains(&("GEOCHRONICLE_FFMPEG_DIR", scratch.0.join("ffmpeg"))));
        assert!(values.contains(&("GEOCHRONICLE_DATA_DIR", scratch.0.join("data"))));
    }

    #[test]
    fn only_one_copy_can_hold_the_data_folder() {
        let scratch = Scratch::new("lock");
        let held = lock_data(&scratch.0).unwrap();
        assert_eq!(lock_data(&scratch.0).unwrap_err(), LockError::InUse);
        drop(held);
        assert!(lock_data(&scratch.0).is_ok());
    }

    #[test]
    fn a_large_log_is_set_aside_once() {
        let scratch = Scratch::new("log");
        let runtime = Runtime::development(scratch.0.clone());
        runtime.log("first");
        fs::write(runtime.log_path(), vec![b'x'; MAX_LOG_BYTES as usize + 1]).unwrap();
        runtime.log("second");
        let text = fs::read_to_string(runtime.log_path()).unwrap();
        assert!(text.contains("second") && text.len() < 200);
        assert!(scratch.0.join("logs/backend.old.log").is_file());
    }

    #[test]
    fn restoring_a_backup_keeps_the_replaced_database() {
        let scratch = Scratch::new("restore");
        let runtime = Runtime::development(scratch.0.clone());
        let name = "geochronicle-20261230-101500123456-manual.db";
        fs::create_dir_all(runtime.backups_dir()).unwrap();
        fs::write(runtime.backups_dir().join(name), "good").unwrap();
        fs::write(runtime.backups_dir().join("notes.txt"), "mine").unwrap();
        fs::write(scratch.0.join(DATABASE), "damaged").unwrap();
        fs::write(scratch.0.join("geochronicle.db-wal"), "stale").unwrap();
        assert_eq!(runtime.backups().len(), 1);
        for bad in [
            "",
            "notes.txt",
            "../geochronicle.db",
            "geochronicle-20261230-101500123456-manual.db/../../x.db",
            "geochronicle-20261231-101500123456-manual.db",
        ] {
            assert!(runtime.restore(bad, 1).is_err(), "{bad}");
        }
        assert_eq!(fs::read(scratch.0.join(DATABASE)).unwrap(), b"damaged");
        runtime.restore(name, 7).unwrap();
        assert_eq!(fs::read(scratch.0.join(DATABASE)).unwrap(), b"good");
        assert!(!scratch.0.join("geochronicle.db-wal").exists());
        assert_eq!(
            fs::read(runtime.backups_dir().join("replaced-7.db")).unwrap(),
            b"damaged"
        );
        assert!(runtime.backups_dir().join(name).is_file());
    }

    #[cfg(windows)]
    #[test]
    fn a_child_can_be_tied_to_this_process() {
        let mut command = Command::new("cmd.exe");
        command
            .args(["/C", "ping -n 20 127.0.0.1 > nul"])
            .stdin(Stdio::null());
        hide_window(&mut command);
        let mut child = command.spawn().unwrap();
        assert!(end_with_this_process(&child));
        child.kill().unwrap();
        child.wait().unwrap();
    }
}
