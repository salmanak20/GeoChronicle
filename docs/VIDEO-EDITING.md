# Video editing guide

How to use the editing tools in **Create Video**. The design behind them is in [Architecture](../ARCHITECTURE.md#phase-7-advanced-editing).

## Timeline

**Tracks.** Add as many video, audio, and subtitle tracks as you need, up to 24. Video tracks are layers: the one listed first covers those below it. The buttons beside a track's name hide it, mute it, lock it, open its menu, and remove it. The menu also moves the track up or down.

A **locked** track cannot be edited in any way until you unlock it. It still plays and is still exported.

**Clips.**

| To | Do this |
| --- | --- |
| Add material | Use the buttons in the panels, or drag an item onto a suitable track. A video with sound dropped on an audio track adds only its sound |
| Move | Drag the clip, also to another track of the same kind |
| Trim | Drag an edge, press `[` or `]` to trim to the playhead, or type seconds under **Clip** |
| Split | Select the clip, place the playhead, and press `S` |
| Duplicate | `Ctrl + D`; the copy goes into the next free space |
| Reorder | Right-click and choose **Move before previous clip** or **Move after next clip** |
| Remove | `Delete`, or `Shift + Delete` to close the gap on that track as well |
| Use a video's sound separately | Right-click and choose **Separate sound from picture** |

**Snapping.** Dragged clips and the playhead snap to clip edges, chapters, and the playhead. Choose a grid (frames, or 0.5 to 10 seconds) to snap to it as well. `N` turns snapping off and on.

**Moving around.** `←` and `→` step one frame, with `Shift` one second. `↑` and `↓` jump between cuts and chapters. `Ctrl` with the mouse wheel zooms around the pointer. **Keyboard shortcuts** below the timeline lists everything.

Edits are saved automatically. The last 100 can be undone until you leave the workspace or open another timeline.

## Transitions and effects

Transitions are under **Clip**. **Crossfade** blends two clips evenly, and **Dissolve** reveals the second one grain by grain. Both need the clip to start exactly where the previous one ends, and can last as long as the shorter of the two allows. **Fade in** and **Fade out** work anywhere.

The **Effects** tab applies to pictures, videos, maps, and titles:

- **Movement:** slow zooms and pans, or your own size and position for the start and the end.
- **Size, position, and opacity.** Position is in percent of the frame. To place a picture inside another, put it on a higher track and reduce its size.
- **Color:** brightness, contrast, saturation, temperature, and five looks. **Use these colors on every picture** gives the whole timeline the same treatment.

Double-click a slider to reset it. Effects can be copied from one clip to another.

## Titles

The **Titles** tab has opening titles, section headings, lower thirds, location labels, historical dates, captions, and a historical timeline. Each is added at the playhead, on a track above the pictures, and is an ordinary clip that can be moved, trimmed, faded, and given effects.

The first line of the text is the main one; further lines are smaller. Every font installed in Windows can be used. If a project is opened where a font is missing, the timeline says so and another font is used.

The **historical timeline** draws a bar of years with one period highlighted. Use negative numbers for years BCE.

## Sound

The **Audio** tab sets the volume of each track and what it is used for:

- **Narration** tracks are where prepared narration is placed.
- **Music** tracks are lowered automatically while narration is heard, to a quarter of their level (12 dB), with a short ramp on either side. This can be switched off, or on for any other audio track.

A clip's own volume, mute, fades, and trimming are under **Clip**. Volumes multiply: a clip at 50% on a track at 50% plays at 25%. A clip without a recording counts as silent and does not lower the music.

## Maps and chapters

The **Maps** tab uses scenes from the Geographic Workspace; maps are edited there. **Add maps as a sequence** places them one after another with a slow zoom, blending each into the next and, if you like, labelling each with its name. **Label a place** adds a location label for one of the map's markers.

**Chapters** divide the documentary into parts. Add them at the playhead with `M`, or create them from storyboard scenes and section headings already on the timeline. They are written into the exported MP4, so players that support chapters can list them.

## What the previews show

| | Live preview | Exact preview |
| --- | --- | --- |
| Made by | The editor, while you work | FFmpeg, like the final video |
| Position, zoom, pan, opacity, color, titles, fades, crossfades | Yes | Yes |
| Dissolve | Shown as a fade of the same strength, with a note | Real grain |
| Track volumes and lowering music for narration | Yes, up to 100% | Yes |
| Volume above 100% and the final limiter | No | Yes |
| Every media format | Only those Windows WebView can play | Yes |

Text may wrap at a slightly different word, and colors may differ for videos that do not state their color space, because players guess differently. When in doubt, use **Exact preview**, which renders the next 10 seconds.
