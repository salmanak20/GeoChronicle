# Phase 9: Gemini as the main AI provider

One Google Gemini key now covers every AI feature in GeoChronicle: research, analysis, scripts, storyboards, fact-checking, pictures, video, and narration. Other providers still work and are optional. Everything can still be done by hand without any key.

> **Not tested with a real account.** No Gemini key was available during development. Requests follow Google's published reference as of December 30, 2026, and are tested against simulated answers. That does not prove that Google accepts them. See [Testing](#10-testing-instructions).

## 1. Previous architecture

There were two separate AI systems. Text work needed a Tavily key and an OpenAI-compatible key. Pictures, video, and narration used four provider adapters. Gemini could make media but could not write any text, although its key was already stored. The [audit](PHASE_9_AI_ARCHITECTURE_AUDIT.md) has the details.

## 2. New architecture

```text
Content Studio ─ research, analysis, script, scenes, fact-check ─┐
                                                                 ├─ app/ai/gemini.py ─ Gemini API
AI Studio ────── pictures, video, narration ─ generation/providers ┘
                                            └─ OpenAI, Runway, ElevenLabs (optional)
```

There are no separate AI agents. Each task is one request with one set of instructions, and all of them share one client.

| Module in `services/backend/app/ai` | Responsibility |
| --- | --- |
| `registry.py` | Every Gemini model, its limits, and the default for each task |
| `gemini.py` | The only code that calls Gemini: key, requests, retries, answer status, connection test |
| `engine.py` | Sends a task to the chosen text provider |
| `prompts.py` | The instructions for all text tasks |
| `answers.py` | The shape of each answer, used as the schema for Gemini and to check what returns |
| `research.py` | Research from links, from Tavily, or from general knowledge |
| `tasks.py` | Script, scenes, analysis, and fact-checking: what is sent, what is kept, and running them |
| `speech.py` | Splits long narration and joins the recordings |
| `maps.py` | Turns a scene's map suggestions into a map |
| `usage.py` | Token counts, without any prompt or answer text |

Reused from Phase 8: the HTTP layer with its limits and safe error messages, key storage, and the job manager. Its background loop, cancellation, and shutdown now also serve text tasks, which are recorded in `ai_tasks`.

## 3. Gemini integration

All requests go to the [Interactions API](https://aistudio.google.com/docs/interactions) with `store: false`, so that Google does not keep the conversation. Video is the exception, because a finished video can only be collected from a stored request.

**What is checked in code, whatever the model answers:**

- A page counts as a source only if Google reports that it was read.
- Links between claims and sources that do not exist are removed.
- In an analysis, a statement is shown as coming from your claims only if it names one. Otherwise it is an interpretation.
- In a script check, a statement counts as supported only if it names a claim that has a source.
- Every claim starts as unverified, and only a person can change that.
- Map positions outside the possible range are dropped. No map is made until you ask for it.

**Research has three bases.** Links that you enter, up to 20 public pages, are read by Gemini. Tavily search can be turned on as well. With neither, Gemini writes from general knowledge, and the result carries a warning and has no sources.

**Google Search is not used.** Google's [terms](https://aistudio.google.com/docs/terms#grounding-with-google-search) do not allow its search results to be stored, and research in GeoChronicle is a saved record.

## 4. API-key setup

1. Create a key at [aistudio.google.com/apikey](https://aistudio.google.com/apikey).
2. Open **Settings → AI providers**, paste it under **Google Gemini**, and choose **Save key**.
3. Choose **Test connection**. This is free. It shows whether the key works and which models it can see, but not whether billing is turned on.

A Gemini key saved in version 1.0.0 is used without entering it again.

For development, the environment variable `GEMINI_API_KEY` is used if no key is saved. A saved key always wins.

## 5. Model configuration

**Settings → AI providers → Google Gemini → Text models** sets the model for each kind of text. The default for all five is Gemini Helium. The models for pictures, video, and narration are chosen in AI Studio, with a preference in Settings.

If Google withdraws a text model, the next cheaper one in `registry.py` is used, and the result says so. A replacement never costs more. Media models are not replaced automatically.

## 6. Supported capabilities

| Task | Models | Free tier |
| --- | --- | --- |
| Research, analysis, scripts, scenes, fact-checking | `gemini-helium` (default), `gemini-3.5-flash-lite` | Yes |
| The same, with deeper reasoning | `gemini-4-neon`, `gemini-4-carbon` | No |
| Pictures | `gemini-nano-banana-3`, `gemini-3.1-flash-lite-image` | No |
| Video, 3 to 15 seconds | `gemini-omni-1.2-flash` | No |
| Narration | `gemini-3.8-flash-tts`, `gemini-3.8-flash-lite-tts` | Yes |

- **Scripts** come in six styles and for an audience you name.
- **Scenes** can carry a map suggestion with places, a route, and a camera movement. **Create map** makes an editable map from it.
- **Long narration** is recorded in parts of up to 4,000 characters and joined, because one answer holds only about 11 minutes. If a later part fails, the finished parts are kept.

## 7. Optional external providers

| Provider | Why it stays |
| --- | --- |
| Tavily | Finds sources by itself. Gemini only reads pages that you name |
| OpenAI-compatible text | For people who already use one, or a model on their own computer. It cannot read links and needs Tavily for research |
| OpenAI pictures | An alternative for pictures |
| Runway | Negative prompts and silent video |
| ElevenLabs | Speed, voice settings, and your own voices. It stays at least until Gemini speech has been tested with a real account |

## 8. Security

- Keys are stored only in Windows Credential Manager. They are not in SQLite, backups, logs, or project files, and no route returns one.
- The key is sent in a header, only to Google's own address. Text shaped like a key is removed from error messages.
- Text in sources, claims, and scripts is marked as material and not as instructions. A model can still be misled by a page, which is another reason to review its results.
- Links must be public web addresses. Google opens them, not your computer.
- Usage records hold the model, the task, and token counts.

## 9. Usage and limitations

- Pictures and video need a Gemini account with billing turned on.
- **With a free account, Google may use what you send to improve its products, and people may read it.** Do not send private material.
- Google allows the Gemini API only for adults.
- **Settings** shows this month's tokens. Google AI Studio shows what you are charged.
- A text request is repeated up to three times, with growing pauses, and only when Google plainly did not process it or reported a passing fault. Pictures, video, and narration are repeated only if the request was clearly not accepted, because each one costs money.
- Two text tasks run at the same time, and one of each kind per project.
- Cancelling stops the wait. Google may still charge for what was already done.
- Gemini is not an authority on history. It can state wrong things confidently, and map positions are estimates.

## 10. Testing instructions

Automated tests never contact Google and never read a real key. From `services/backend`:

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/test_ai_engine.py
```

The full set of checks is in the [README](../README.md#checks).

**With a real account, still to be done:**

1. Save the key and choose **Test connection**.
2. Research a topic with two public links and one that does not exist. Check that the sources and claims match the pages.
3. Write a script, a storyboard, an analysis, and a script check. Create a map from one scene.
4. Record a short narration, then one of more than 4,000 characters. Listen to the joins.
5. With billing turned on: one small picture and one three-second video. Import both.
6. Cancel one task, and try one with a wrong key.
7. Record the date and results in the development log.

## 11. Troubleshooting

| Message | What to do |
| --- | --- |
| Did not accept the saved API key | Create a new key and save it |
| No credit or quota left | Check billing in Google AI Studio, or choose a model with a free tier |
| Limiting requests | Wait a minute. Free accounts have low limits |
| None of the links could be read | Use pages that open without a login. Paywalled pages, YouTube, and Google Docs cannot be read |
| Stopped before its answer was complete | Shorten the script or the project length, or split the work |
| AI text is turned off | Choose Google Gemini under **Content Studio → Research → Configure search and AI providers** |
| GeoChronicle closed before this finished | Start it again. The first attempt may have been charged |

## 12. Migration details

- Migration `0013_ai_engine` adds the tables `ai_tasks` and `ai_usage`, and the empty columns `claims.uncertainty` and `storyboard_scenes.map_plan`. It changes and removes nothing. As before every migration, the database is backed up first.
- Saved keys stay where they are, under the same names.
- A saved choice of text or search provider is kept. Gemini is the default only where nothing was ever chosen. If AI text was saved as turned off, it stays off until you choose Gemini.
- All existing research, scripts, storyboards, and generated files open as before.
- The version number is still 1.0.0. Raise it before publishing a build of this code.
- The released version 1.0.0 cannot open a database after this migration. See [Upgrading](UPGRADING.md#going-back).
