# Installing GeoChronicle on Windows

For Windows 10 (version 1803 or later) and Windows 11, 64-bit. Python and FFmpeg are included; nothing else has to be installed first. The program needs about 500 MB, and videos need room of their own.

## Installer

1. Run `GeoChronicle-1.1.0-setup.exe`. No administrator rights are needed.
2. The installer is not signed, so Windows may show **Windows protected your PC**. Compare the file with `SHA256SUMS.txt`, then choose **More info → Run anyway**. To see a file's checksum:

   ```powershell
   Get-FileHash .\GeoChronicle-1.1.0-setup.exe -Algorithm SHA256
   ```

3. Choose the program folder. The default is `%LOCALAPPDATA%\Programs\GeoChronicle`. The installer refuses `%LOCALAPPDATA%\GeoChronicle`, because that folder holds your projects.
4. On the last page, choose whether you want a desktop shortcut. GeoChronicle is always added to the Start menu.

GeoChronicle displays its interface with Microsoft Edge WebView2, which is part of Windows 11. If it is missing, the installer sets it up, and that step needs an internet connection.

### Unattended installation

| Option | Effect |
| --- | --- |
| `/S` | No windows |
| `/P` | Progress only |
| `/NS` | No shortcuts |
| `/D=C:\Path` | Program folder. Must be the last option, without quotation marks |

## Portable copy

Unpack `GeoChronicle-1.1.0-portable.zip` to a folder you can write to and start `GeoChronicle.exe`. Projects, backups, and settings stay in the `data` folder beside the program, so the whole folder can be moved. Keep `portable.txt`: without it, the program uses the normal data folder.

Two things do not travel with the folder: API keys, which Windows keeps for your account on this computer, and WebView2, which must be installed on each computer.

## Where things are

| What | Where |
| --- | --- |
| Program | `%LOCALAPPDATA%\Programs\GeoChronicle`, or the folder you chose |
| Projects, media, exported videos, backups, log | `%LOCALAPPDATA%\GeoChronicle` |
| API keys | Windows Credential Manager, under `GeoChronicle` |
| Window settings and web cache | `%LOCALAPPDATA%\com.geochronicle.desktop` |

To keep projects on another drive, set the environment variable `GEOCHRONICLE_DATA_DIR` to a full path before starting GeoChronicle, and move the contents of the old folder there yourself.

## Removing GeoChronicle

Use **Settings → Apps → Installed apps** in Windows. **Your projects are always kept**, whatever you choose in the uninstaller. To remove them as well, delete `%LOCALAPPDATA%\GeoChronicle` afterwards. The installer remembers the program folder, and a later installation suggests it again. Remove API keys in GeoChronicle's settings before uninstalling, or later in Windows Credential Manager.

## If something goes wrong

| Message | What to do |
| --- | --- |
| Program files are missing | Install GeoChronicle again. Projects are kept |
| FFmpeg was not found, or could not be started | Install GeoChronicle again. A virus scanner may have removed the file |
| The database is damaged | See [Backup and recovery](BACKUP-AND-RECOVERY.md) |
| The library was used with a newer version | Install the newer version again |
| GeoChronicle is already open | Two copies cannot use one data folder. Switch to the open window |

The log is under **Settings → Open the log folder**. It contains no API keys.
