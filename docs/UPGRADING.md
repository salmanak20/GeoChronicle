# Upgrading GeoChronicle

1. Finish or cancel running exports, and close GeoChronicle.
2. Optional but sensible before any upgrade: make a backup under **Settings → Your data**, and copy the data folder to another drive.
3. Run the new installer. It finds the existing installation and suggests the same folder. If it asks, both choices are safe for your projects: uninstalling the old version first does not touch them.
4. Start GeoChronicle.

**Portable copy:** unpack the new version into a new folder, then move the `data` folder from the old one into it.

## What happens to your projects

The program and your projects are in separate folders, and the installer only replaces the program. When a new version needs to change the database, GeoChronicle first checks the database, saves a verified copy in the `backups` folder, and only then changes it. The five most recent of these automatic backups are kept; backups you make yourself are never deleted automatically.

If the check fails, nothing is changed and GeoChronicle offers to restore a backup.

## Coming from a development build (Phases 1–7)

Development builds used the same data folder, so existing projects open directly. Version 1.0.0 updates the database from `0011_advanced_editing` to `0012_ai_cameras_templates`, after making a backup.

## From 1.0.0 to 1.1.0

Version 1.1.0, like the Phase 9 development builds before it, updates the database from `0012_ai_cameras_templates` to `0013_ai_engine`, after making a backup. The update only adds tables and columns. Saved API keys and provider choices stay as they are.

## Going back

The installer does not replace a newer version with an older one, and an older version refuses a database that a newer one has changed. To go back anyway:

1. Uninstall GeoChronicle and install the older version.
2. Close it, rename `geochronicle.db` in the data folder, and copy the `…-before-update.db` file from `backups` there under the name `geochronicle.db`.

Work done after that backup is not in it.
