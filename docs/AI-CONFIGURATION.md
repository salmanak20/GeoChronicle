# AI guide

One Google Gemini key is enough for every AI feature: research, scripts, storyboards, and fact-checking in **Content Studio**, and pictures, video, and narration in **AI Studio**. Nothing is sent until you start a task, and providers may charge your account for it. GeoChronicle works fully without AI.

## Setting up a provider

1. Create a Gemini key at [aistudio.google.com/apikey](https://aistudio.google.com/apikey). The other providers are optional; **Settings → AI providers** names the right page for each.
2. Paste it there and choose **Save key**, then **Test connection**. The test uses a free request. It cannot tell whether billing is turned on, which pictures and video need.
3. Optional: under **Preferred models**, choose which model AI Studio offers first.

| Provider | Pictures | Video | Speech |
| --- | --- | --- | --- |
| **Google Gemini** | Nano Banana 3, Nano Banana 2 Lite | Gemini Omni 1.2 Flash (3–15 s, with sound) | Gemini 3.8 Flash TTS, Flash-Lite TTS |
| OpenAI | GPT Image 2.6 Flare, 2.6 Sunburst | – | – |
| Runway | – | Gen-4.5 (2–10 s, silent), Veo 3.1, Veo 3.1 Fast (4, 6, or 8 s) | – |
| ElevenLabs | – | – | Multilingual v2, Eleven v4, Flash v2.5 |

OpenAI is offered for pictures only, because it has ended its video API and ends its speech API on January 6, 2027. The same OpenAI key also serves the optional OpenAI-compatible text provider in Content Studio. **Tavily** is optional and finds sources for research.

**With a free Gemini account, Google may use what you send to improve its products, and people may read it.** Do not send private material. Google allows the Gemini API only for adults.

**Use this provider** switches a provider off without removing its key. **Remove key** deletes the key from this computer; to make it useless everywhere, revoke it at the provider as well.

### How keys are kept

Keys are stored by Windows Credential Manager for your Windows account. They are not in the database, backups, log, or project files, and the interface can never read a saved key back. Each key is sent only to its own provider.

## Research, scripts, and storyboards

These are in **Content Studio**. They run in the background, so you can keep working or close the page.

- **Research:** enter links to public pages, one per line. Gemini reads them and extracts claims that point back to them. Without links or Tavily, it writes from general knowledge; such claims have no sources, and you must check each one.
- **Analysis:** a report that keeps what your claims say apart from interpretation.
- **Fact-check → Check script:** compares the script with your claims and lists statements to look at. It changes nothing.
- **Script:** choose a style and an audience.
- **Storyboard:** scenes can bring a map suggestion. **Create map** makes a map you can edit. Check every position, because the AI only estimates them.

The model for each kind of text is chosen under **Settings → AI providers → Text models**.

## Pictures, video, and narration

Open a project in **AI Studio** and choose pictures, video, or narration. The form shows only what the chosen model supports.

- **Pictures:** describe the subject, period, light, and viewpoint. Up to four at a time.
- **Video:** from text alone, or from a picture in the media library as the first frame. A **negative prompt** is offered for Veo models only; for others, say in the description what should be missing.
- **Narration:** write text, or choose a sentence from the storyboard's narration. Pick a voice, and then either a description of how to say it (Gemini) or voice settings and speed (ElevenLabs). Gemini records long text in parts and joins them.

Work continues while you use other pages. Progress is shown in percent only when the provider reports it.

**Cancel** stops waiting. Runway is also told to stop; the other providers cannot be stopped once they have begun, and may still charge.

**Try again** after a lost connection first tries to collect the finished result, so you do not pay twice. Otherwise it sends a new request.

## Using results

Every result is checked with FFprobe before it is shown. Results stay in AI Studio until you delete them.

- **Import** copies one into the project's media library. From there it can be used on the timeline and, for pictures, on maps.
- **Add to narration track** puts a recording on the narration track, where it lowers the music like any recording. Recordings you made yourself are not changed.
- **Save a copy…** saves the file wherever you like.

Deleting a result does not remove what you imported.

## Before publishing

- Generated pictures and videos can look like real historical photographs. Consider saying in your video that they are generated. Google marks its results with an invisible SynthID watermark.
- Check each provider's terms for what you may do with results.
- Generated narration can mispronounce names. Listen to all of it.

## When something fails

| Message | Meaning |
| --- | --- |
| Did not accept the saved API key | The key is wrong, expired, or revoked. Save a new one |
| No credit or quota left | Check billing at the provider. Some models need a paid account |
| Not allowed to do that | The key lacks a permission, or the model is not offered in your region |
| Limiting requests | Wait a moment, then try again |
| Refused this request under its content rules | Change the wording or the picture |
| Closed before this finished | GeoChronicle was closed. Look at your account before sending it again |

## Limitations

- **The connections have not been tested with real accounts.** They follow each provider's published reference as of December 30, 2026, and are tested against simulated answers. Your first request is therefore a real test: start with one small picture.
- Prices are not shown. Look them up at the provider.
- Models are a fixed list, and new ones need an update of GeoChronicle.
- At most five requests for pictures, video, or narration can be waiting or running in a project, three of them at the same time. Text tasks are counted separately, two at a time.
- AI is not an authority on history. Review every claim before you publish it.
