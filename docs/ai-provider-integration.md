# AI provider integration

For developers. How image, video, and speech generation works, and how to add a provider. The user's guide is [AI-CONFIGURATION.md](AI-CONFIGURATION.md). Text tasks and the shared Gemini client are described in [Phase 9](PHASE_9_GEMINI_INTEGRATION.md).

## Parts

| File in `services/backend/app/services` | Responsibility |
| --- | --- |
| `generation/providers.py` | One adapter per provider, and each model's capabilities |
| `generation/http.py` | Requests, size limits, polling, safe downloads, error messages |
| `generation/jobs.py` | Job queue, saved status, checking files, retry, recovery |
| `generation/catalog.py` | Enabled providers, key checks, preferred models |
| `credentials.py` | API keys in Windows Credential Manager through `keyring` |
| `../ai/gemini.py`, `../ai/registry.py` | All requests to Gemini, and its models |

The routes are in `api/routes/generation.py`, the tables `generation_jobs` and `generated_files` come from migration `0012`, and the interface is in `apps/desktop/src/features/studio`.

## A job from start to finish

1. The request is checked against the model's `Model` entry. An option the model does not have is refused, never silently dropped.
2. The job is saved as `queued`. An asyncio loop in its own thread runs at most three at a time.
3. The adapter's `generate` sends the request **once**. If the provider returns an ID, `task.remember` saves it at once.
4. Results are written to `media/projects/<id>/generated/work-<job>`.
5. Each file goes through the same FFprobe checks as an import, gets a thumbnail, and is moved to a generated name. File and status are saved together.
6. The work folder is always removed.

Status changes apply only to unfinished jobs, so a cancelled job cannot become completed. At startup, jobs with a remote ID at a provider that keeps results are resumed. Others are marked as interrupted, with a note on whether a charge is possible.

**No picture, video, or recording that may have been billed is repeated automatically.** Status requests, which are free, tolerate failures. A request to Gemini is also repeated, up to three times, when Google plainly did not accept it.

## Security

- React sends typed commands to Rust, which forwards them to the backend. A key travels this way once, when it is saved, and there is no route that returns one.
- Keys, and text shaped like keys, are removed from provider messages before they are stored or shown.
- Requests ignore proxy and `.netrc` settings from the environment and follow no redirects. Downloads accept only public `https` addresses, check each redirect, and send the key only to the provider's own host.
- Responses and downloads have size limits. File types are recognized by content, not by the name or type the provider states.
- Users choose neither endpoints nor file paths.

## Verified references

Read on December 29, 2026:

- **OpenAI:** [image generation](https://developers.openai.com/api/docs/guides/image-generation), [image reference](https://developers.openai.com/api/reference/resources/images/methods/generate/)
- **Google:** [Interactions API](https://aistudio.google.com/docs/interactions) and the image, video, speech, and file pages of the same documentation
- **Runway:** [API reference](https://docs.dev.runwayml.com/api), [models](https://docs.dev.runwayml.com/guides/models/), [inputs](https://docs.dev.runwayml.com/assets/inputs/), [outputs](https://docs.dev.runwayml.com/assets/outputs/), [errors](https://docs.dev.runwayml.com/errors/errors/), [task failures](https://docs.dev.runwayml.com/errors/task-failures/)
- **ElevenLabs:** [text to speech](https://elevenlabs.io/docs/api-reference/text-to-speech/convert), and the model and voice pages

Left out on purpose:

- **OpenAI video and speech.** The video API was shut down on September 24, 2026, and the speech API shuts down on January 6, 2027.
- **Speed for Gemini speech and Eleven v4,** and **negative prompts** other than for Veo. The references describe no such field.

## Adding a provider

1. Subclass `Provider` in `providers.py`: `id`, `name`, `credential`, `key_url`, `docs_url`, `models`, `validate`, and `generate`. Use `http.request`, `http.poll`, and `http.download` so that limits and error messages apply.
2. Give `Model` exactly the documented capabilities. The form is built from them.
3. Add it to `PROVIDERS`, and its credential name to `credentials.NAMES`.
4. If results can be collected later, call `task.remember` and return true from `can_resume`. If work can be stopped, implement `cancel`.
5. Add tests with `httpx.MockTransport` to `tests/test_generation.py`: the exact request, a success, a refusal, a wrong key, and an invalid file.

No route, table, or interface change is needed.

## Testing with real accounts

**Not done: no provider keys were available during development.** The tests check requests and answers against the published references, which does not prove that a provider accepts them. For each provider, check the key, create one inexpensive result, import it, cancel one, and try one with a wrong key. Record the date and result in the development log.

One gap is known: if a job is cancelled while Runway is still answering the first request, there is no ID yet and Runway cannot be told to stop.
