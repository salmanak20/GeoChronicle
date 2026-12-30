# Map camera guide

A map can stay still or move: from a continent down to a city, along a trade route, or from one territory to its neighbor. You set the movement in the **Geographic Workspace**, under the map, in **Camera movement**. The exported video follows the same path as the preview.

## The quick way: presets

1. Open a map scene and draw what the preset needs.
2. Under **Start from a preset**, choose a **Movement**, how long it **lasts**, and, where asked, the country, marker, route, or region.
3. Choose **Apply preset**, watch it in the **Camera preview**, and choose **Save camera**.

| Preset | What it does | Needs |
| --- | --- | --- |
| Global Overview | A slow drift across the whole world | – |
| Country Focus | Approaches one country, then holds | A country from the list |
| Regional Focus | Settles on everything drawn on the map | Something on the map |
| City Focus | Flies down to one marker | A marker |
| Border Transition | Moves from one territory to its neighbor | Two regions |
| Territory Expansion | Pulls back from the first territory until all are in view | Two regions |
| Historical Migration Route | Travels along a route, then shows all of it | A route |
| Trade Route Overview | Shows a route, passes along it, and returns | A route |
| Geographic Movement Overview | Flies from marker to marker | Two markers |

A preset fills in keyframes for this map. After that they are ordinary keyframes, which you can change.

## Your own movement: keyframes

A keyframe is a position the camera has at a certain time: a center, a zoom, and a rotation.

1. Move the map to where the camera should start and choose **Add current map view**.
2. Move the map to the next position and add it as well. New keyframes go at the end; change **Time (s)** to move them.
3. For each keyframe after the first, choose how the camera gets there:
   - **Travel – Glide:** a direct move. Best for short distances and plain zooms.
   - **Travel – Fly over:** rises, crosses, and descends. Best between distant places.
   - **Pace:** whether the movement is even, or starts and ends gently.
4. **Show** jumps to a keyframe, **Use map view** replaces its position with the current map view, and **Remove** deletes it.

**Whole move (seconds)** stretches or shortens everything in proportion. To hold a position, add the same view twice at different times.

Movement across the date line takes the short way around. A camera can have up to 50 keyframes and last up to 10 minutes.

## Using a movement again

**Save preset** keeps the current movement under a name, for every project. Applying it copies the movement. With **Move it to this map's center**, the same movement is made around the new place.

## Pictures on the map

**Add a picture** pins an image from the project's media library above a place. It stays with that place while the map moves. Set its width in percent of the frame, and its opacity.

## In a video

In **Create Video**, add the map from the **Maps** tab. The clip is as long as the movement. A shorter clip stops early, a longer one holds the last position, and trimming the start begins later in the movement. Effects, crossfades, and titles work as for any other clip.

Changes to a map appear in every timeline that uses it. A video that is already being exported is not affected.

## Limitations

- Maps are flat (Mercator projection), without tilt. `pitch` is stored but not drawn.
- Borders are simplified (1:110 million). Closer than about zoom 7 they look coarse.
- Animated maps take time to draw: about 0.06 seconds per frame at 1080p on the four-core development computer.
