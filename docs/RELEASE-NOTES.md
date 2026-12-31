# GeoChronicle 1.1.0

One Google Gemini key now covers every AI feature. Everything can still be done by hand without a key.

## New

- **Gemini for all AI:** research, analysis, scripts, storyboards, fact-checking, pictures, video, and narration with one key. OpenAI, Runway, ElevenLabs, and Tavily are optional. See the [AI guide](AI-CONFIGURATION.md).
- **Sourced research:** Gemini reads the public pages you name. Claims point back to them and stay unverified until you review them.
- **Content Studio:** a chronology, a geopolitical analysis, a check of the whole script, script styles, and maps made from a scene's suggestion. Tasks run in the background and can be cancelled.
- **Settings:** a model for each kind of text, a connection test, and this month's token use.

## Improved

- Long narration is recorded in parts and joined. A recording that was cut off is refused.

## Before you update

- The first start updates the database, after making a backup. **Version 1.0.0 cannot open it afterwards.** See [Upgrading](UPGRADING.md).
- Projects, saved keys, and provider choices are kept.

## Good to know

- **The AI connections have not been tested with real accounts**, only with simulated answers. Start with one small request, and look at the [limitations](AI-CONFIGURATION.md#limitations).
- With a free Gemini account, Google may use what you send to improve its products, and people may read it. Do not send private material.
- The installer is not signed, so Windows shows a warning. Compare the checksum first; see [Installation](INSTALLATION.md).

Included software and licenses: `THIRD-PARTY-NOTICES.txt` in the program folder. The program includes FFmpeg 9.0.2 (full build from gyan.dev) under the GNU GPL, version 3. Its source code is at [FFmpeg commit 946fcce07b](https://github.com/FFmpeg/FFmpeg/commit/946fcce07b), and the build's libraries are listed in `ffmpeg\README.txt`.

# GeoChronicle 1.0.0

The first version with an installer. It needs no separate Python or FFmpeg.

## New

- **AI Studio:** pictures, video, and narration from OpenAI, Google Gemini, Runway, and ElevenLabs, using your own accounts. Results are checked, shown in a gallery, and imported when you choose. Narration can go straight onto the narration track. See the [AI guide](AI-CONFIGURATION.md).
- **Moving maps:** the camera flies, glides, zooms, and turns between positions you set, or follows one of nine presets. The exported video uses the same path as the preview. Pictures can be pinned to places. See the [map camera guide](MAP-CAMERA.md).
- **Templates:** eight starting points for documentaries, plus your own, which can be exported and shared. See the [template guide](TIMELINE-TEMPLATES.md).
- **Backups:** made automatically before an update changes the database, or when you choose, and restored from Settings.
- **Installer and portable copy** for Windows. See [Installation](INSTALLATION.md).

## Improved

- A light and a dark theme for every page, larger small text, and visible keyboard focus.
- Clear messages when the local service, the database, or FFmpeg has a problem.
- Pages load when opened, which makes the program start faster.
- Only one copy of GeoChronicle can use a data folder at a time, and nothing keeps running after it closes.

## Good to know

- The installer is not signed, so Windows shows a warning. Compare the checksum first.
- AI features need your own API keys, and providers charge for them. They were tested against simulated providers; see the limitations in the [AI guide](AI-CONFIGURATION.md#limitations).
- Maps use simplified country borders at a scale of 1:110 million. They suit continents and countries, not city streets.
- Export is limited to 1080p at 24, 25, or 30 frames per second.
- The interface is in English. Titles and subtitles can be in any language your fonts support.

Upgrading from a development build: [Upgrading](UPGRADING.md). Included software and licenses: `THIRD-PARTY-NOTICES.txt` in the program folder.

The program includes FFmpeg 9.0.2 (full build from gyan.dev) under the GNU GPL, version 3. Its source code is at [FFmpeg commit 946fcce07b](https://github.com/FFmpeg/FFmpeg/commit/946fcce07b), and the build's libraries are listed in `ffmpeg\README.txt`.
