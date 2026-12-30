import { invoke } from "@tauri-apps/api/core";
import type { Backup, BackendStatus, DatabaseStatus } from "../../types/studio";

export const settingsApi = {
  info: () => invoke<{ version: string; portable: boolean }>("app_info"),
  database: () => invoke<DatabaseStatus>("database_status"),
  backups: () => invoke<Backup[]>("list_backups"),
  createBackup: () => invoke<void>("create_backup"),
  restore: (name: string) => invoke<BackendStatus>("restore_backup", { name }),
  openFolder: (kind: "data" | "backups" | "logs") => invoke<void>("open_folder", { kind }),
};

/** `geochronicle-YYYYMMDD-HHMMSS…-reason.db`, in UTC. */
export function backupDate(name: string): Date | null {
  const match = /^geochronicle-(\d{4})(\d\d)(\d\d)-(\d\d)(\d\d)(\d\d)/.exec(name);
  if (!match) return null;
  const [year, month, day, hour, minute, second] = match.slice(1).map(Number);
  return new Date(Date.UTC(year, month - 1, day, hour, minute, second));
}
