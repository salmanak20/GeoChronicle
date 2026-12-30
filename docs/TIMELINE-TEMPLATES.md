# Timeline templates

A template is a working start for a video: tracks, titles with a style, maps with camera movement, chapters, and settings. It contains **no pictures, video, or sound**. Where footage belongs, you add your own.

## Included templates

| Template | For |
| --- | --- |
| Historical Documentary | A classic long-form structure with serif titles, warm pictures, and slow dissolves. Opens on a map and leaves room for footage in every section. |
| Geopolitical Analysis | A structured argument: the question, the players, their interests, and what may happen next. Clean type and restrained, cooler pictures. |
| Country Profile | Introduces one country: where it lies, its past, its people, and its economy. Each map flies in from the wider region. |
| Historical Timeline | Moves through dated events in order. Every section has its date and a highlighted position on a bar of years. |
| Border Changes | Map after map of the same area with slow dissolves, so that changing borders can be compared. Draw each period's borders on its map. |
| Conflict History | Causes, escalation, main phases, and aftermath of a conflict. Muted pictures and firm cuts keep the tone sober. |
| Geographic Explainer | Short and map-led: poses a question, shows the place from several distances, and answers it. Suits channels that explain the world with maps. |
| News Analysis | Vertical and brisk for phones: what happened, the background, and why it matters, in about a minute and a half. Large boxed subtitles. |

Section titles, dates, and places are examples to replace. Maps show a region without markers or borders, because those depend on your subject.

## Using a template

**For a new project:** under **Templates**, choose one, look at its preview, and choose **Create a project from this**. The project's name and topic appear in the opening title.

**In an existing project:** in **Create Video**, choose a new timeline from a template. Existing timelines stay as they are.

Either way you get an ordinary timeline with ordinary maps, and later changes to the template do not affect it. While you edit it, the template's defaults still apply: new titles have its style, and new pictures its length, look, and transition.

## Your own templates

- **From a timeline:** in **Create Video**, choose **Save as template**. Tracks, titles, maps, chapters, and settings are kept. Media, narration, subtitles, and markers, routes, and regions on maps are left out.
- **From another template:** choose **Duplicate**. Included templates cannot be changed, but copies can.
- **Edit** changes the name, description, category, format, export settings, and defaults. To change clips, create a project, edit its timeline, and save that as a template.
- **Delete** does not affect projects made from it.

**Export…** writes a file that can be imported on another computer with **Import template…**. An imported file is checked as strictly as a timeline, and a file from a newer version of GeoChronicle is refused with a message.

## File format

JSON, up to 5 MB. The full rules are in `services/backend/app/schemas/template.py`.

```json
{
  "format": "geochronicle-template",
  "version": 1,
  "name": "My format",
  "description": "",
  "category": "Custom",
  "document": {
    "settings": {"aspect_ratio": "16:9", "visual_style": "hybrid", "export": {"resolution": "1080p", "fps": 30, "quality": "standard"}, "subtitles": {}},
    "maps": [{"key": "opening", "name": "Opening map", "center_lat": 45, "center_lon": 10, "zoom": 4, "camera": null}],
    "tracks": [{"kind": "visual", "name": "Footage and maps", "clips": [{"kind": "map", "map": "opening", "start_ms": 0, "duration_ms": 8000}]}],
    "chapters": [{"title": "Opening", "start_ms": 0}],
    "defaults": {}
  }
}
```

`{project}` and `{topic}` in a title are replaced when the template is used.
