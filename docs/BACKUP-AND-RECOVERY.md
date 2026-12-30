# Backup and recovery

Everything you make is in one folder, `%LOCALAPPDATA%\GeoChronicle`, or `data` beside a portable copy. **Settings → Open data folder** opens it.

| Item | Contents |
| --- | --- |
| `geochronicle.db` | Projects, research, scripts, maps, timelines, templates, and settings |
| `media\projects\<number>` | Imported media, generated files, and exported videos |
| `backups` | Copies of the database |
| `logs` | The program log |

API keys are in neither the folder nor the backups. Windows keeps them for your account.

## Backups GeoChronicle makes

- **Before an update** changes the database. The newest five are kept.
- **When you choose** *Back up now* under **Settings → Your data**. These are kept until you delete them.

Each copy is read back and checked before it counts as a backup. **Backups contain the database only, not media files.** They protect against a damaged database, not against a lost drive.

## A complete copy

Close GeoChronicle, then copy the whole data folder to another drive:

```powershell
robocopy "$env:LOCALAPPDATA\GeoChronicle" "E:\GeoChronicle backup" /E
```

To move to another computer, install GeoChronicle there, close it, and copy the folder back to the same place. Enter your API keys again.

## Restoring a backup

Under **Settings → Your data**, choose **Restore…** beside a backup. GeoChronicle stops its local service, puts the backup in place, and starts again. The replaced database is kept as `backups\replaced-<number>.db`, so a restore can be undone by hand.

Media files are not changed. Media imported after the backup is still on disk but unknown to the restored database, and media deleted since then is shown as missing.

## If GeoChronicle does not start

GeoChronicle checks the database before it changes it. If it is damaged, or was used with a newer version, the program leaves it untouched and shows a message. Choose **Backups and status** there to restore a backup.

By hand, with GeoChronicle closed:

1. Rename `geochronicle.db`. Do the same with `geochronicle.db-journal`, `-wal`, and `-shm` if they exist.
2. Copy the newest file from `backups` into the data folder and name it `geochronicle.db`.
3. Start GeoChronicle.

If there is no backup, keep the damaged file: SQLite's `.recover` command can often save much of it.

## After a crash or power cut

Interrupted exports are marked as failed; render again. Interrupted AI jobs are collected from the provider where it still holds the result, and otherwise say whether they may have been charged. Edits are saved as you work, so at most the last moment is lost.
