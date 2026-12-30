# Phase 9: AI architecture audit

Written on December 30, 2026, before any Phase 9 code was changed. It describes the code at commit `5e90711`, which contains the Phase 8 commit `5c537d6`.

At that point `main` matched `origin/main` and the working tree was clean. The Phase 9 brief expected `main` to be three commits ahead of GitHub; those commits had been pushed in the meantime at the owner's request.

**Every AI provider integration described here has only been tested against simulated answers.** No request has been sent to a real Google, OpenAI, Runway, ElevenLabs, or Tavily account.

## 1. Current architecture

GeoChronicle has two separate AI systems, built in different phases.

| | Text (Phase 4) | Media (Phase 8) |
|---|---|---|
| Used for | Research, claim checks, scripts, storyboards | Pictures, video, narration |
| Code | `services/providers.py`, `services/content.py`, prompts inside `api/routes/content.py` | `services/generation/` |
| Providers | Tavily for search, one OpenAI-compatible endpoint for text | Google Gemini, OpenAI, Runway, ElevenLabs |
| Runs as | A request the app waits for; research runs in its own small thread pool | Background jobs with status, cancellation, and recovery |
| Answer checking | JSON is parsed, then cleaned by hand in each route | Files are probed and decoded before they are kept |
| Errors | One message type, `provider_unavailable` | Specific codes with advice |
| Model choice | One model name for everything | A default per kind of media |
| Usage records | None | None |

What already works well and should be reused:

- **Keys** are stored only in Windows Credential Manager (`services/credentials.py`). They can be saved and deleted but never read back through the API.
- **HTTP layer** (`services/generation/http.py`) limits answer sizes, removes keys from messages, ignores proxy variables, and gives errors a user can act on.
- **Job manager** (`services/generation/jobs.py`) has one background loop, durable status, real cancellation, and recovery after a restart.
- **Gemini adapter** already creates pictures, video, and speech through Google's Interactions API.
- **Research records** keep sources, claims, and the links between them, and leave every claim unverified until a person reviews it.

## 2. Provider dependencies and API requirements

| Provider | Needed for today | Can Gemini replace it? |
|---|---|---|
| Tavily | All research. Without it, research does not start | Partly, see section 3 |
| OpenAI-compatible text | Research, claim checks, scripts, storyboards | Yes |
| OpenAI pictures | Optional pictures | Yes for ordinary use. Kept for people who prefer it |
| Runway | Optional video | Mostly. Runway adds a negative prompt and a sound switch, so it is kept |
| ElevenLabs | Optional narration | Not proven. It adds speed, voice settings, and the user's own voices. It must stay until Gemini speech has been tested with a real key |

A user who wants every feature today needs a Tavily key, an OpenAI key, and at least one media key. **The main gap is that Gemini cannot do any text work, although its key is already stored.**

### Gemini models, from Google's documentation on December 30, 2026

| Use | Model | Free tier |
|---|---|---|
| Text, default | `gemini-helium` | Yes |
| Text, stronger | `gemini-4-neon`, `gemini-4-carbon` | No, paid only |
| Text, cheapest | `gemini-3.5-flash-lite` | Yes |
| Pictures | `gemini-nano-banana-3`, `gemini-3.1-flash-lite-image` | No, paid only |
| Video | `gemini-omni-1.2-flash`, 3 to 15 seconds | No, paid only |
| Speech | `gemini-3.8-flash-tts`, `gemini-3.8-flash-lite-tts` | Yes |

None of these has an announced shutdown date. The media models that Phase 8 chose are still current.

## 3. Findings

1. **Google Search results may not be saved.** Google's [terms](https://aistudio.google.com/docs/terms#grounding-with-google-search) forbid storing search-grounded answers and links, or collecting links by automated means, apart from narrow exceptions. They must also be shown together with Google's search suggestions. GeoChronicle's research is a saved database of sources, so building it on Google Search would break those terms. This rules out the obvious one-key replacement for Tavily.
2. **Gemini can read web pages that the user chooses.** The URL context tool takes up to 20 addresses in a request and reports which ones it could read. The search restrictions do not cover it. This gives sourced research with one key, but the user supplies the links.
3. **Long text work can outlast the desktop app's patience.** The native shell stops waiting for a backend answer after 90 seconds. A model that reasons before writing a full script can take longer, and the result would be paid for and lost. Such work must run in the background.
4. **Long narration can be cut off without notice.** Gemini speech returns at most 16,384 tokens at 25 tokens per second, about 11 minutes. The app accepts 10,000 characters, which can be longer than that, and it ignores the `incomplete` status that would reveal it.
5. **The Gemini connection test proves little.** It lists one model. Google states that this only shows that the key exists, not that the project may use a model or has billing.
6. **Prompts are scattered.** They are written inside the web routes, so they cannot be reviewed, versioned, or tested on their own.
7. **Requests are stored by Google unless told otherwise.** The Interactions API keeps them for 55 days on the paid tier and 1 day on the free tier. `store: false` prevents this. On the free tier, Google may also use the content to improve its products.
8. **`generation_jobs` cannot hold text work.** A database rule allows only `image`, `video`, and `speech`. SQLite can only change such a rule by rebuilding the table, and dropping the old table would cascade into `generated_files`.

## 4. Migration risks

| Risk | How it is handled |
|---|---|
| Losing saved keys | The Gemini key keeps its stored name, `google`. No key is moved or deleted |
| Changing someone's working setup | A saved choice of search or text provider stays as it is. Gemini is the default only where nothing was chosen |
| Damaging the database | One migration, `0013`, that only adds tables and empty columns. The existing backup before each migration still runs |
| Paying twice | A request is repeated only when Google plainly refused it or it was never sent. Pictures, video, and speech are not repeated after an unclear failure |
| Invented facts or sources | Links between claims and sources are checked in code. A page that could not be read never counts as a source. Claims stay unverified until a person decides |
| A model being withdrawn | Models are listed in one file. If a text model is missing, a cheaper listed model is used and the app says so |
| Breaking manual work | Nothing in the manual workflow calls the new code |

## 5. Proposed implementation

A new package, `services/backend/app/ai/`, holds what is specific to Gemini and to text tasks. It uses the existing HTTP layer, key storage, and job manager.

| Module | Purpose |
|---|---|
| `registry.py` | Every Gemini model, its limits, and the default for each task |
| `gemini.py` | The only code that talks to Gemini: requests, retries, answer status, usage |
| `prompts.py` | All instructions for text tasks |
| `answers.py` | The expected shape of each answer, used both as the schema sent to Gemini and to check what comes back |
| `tasks.py` | One handler each for research, analysis, script, scenes, and fact-checking |
| `usage.py` | Token counts, without any prompt or answer text |

Changes to existing code:

- The Phase 8 Gemini media adapter uses the same client.
- The job manager also runs text tasks. Its loop, cancellation, and shutdown are shared, and text tasks are recorded in a new table, `ai_tasks`.
- Research works in three ways: with links from the user, with Tavily, or from the model's general knowledge. The last is clearly labelled and its claims have no sources.
- Settings shows Gemini first and marks the other providers as optional.

**What was built** follows this plan. Four parts got a module of their own: `engine.py` (sending a task to the chosen provider), `research.py`, `speech.py`, and `maps.py`. The result is described in [Phase 9: Gemini as the main AI provider](PHASE_9_GEMINI_INTEGRATION.md).

### Not planned

- **Removing any provider.** That needs proof from a real account.
- **Google Search.** See finding 1.
- **Separate AI agents.** Each task is one request with one instruction.
