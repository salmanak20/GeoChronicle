import { useEffect, useMemo, useRef, useState, type CSSProperties } from "react";
import type { Clip, SubtitleStyle, TimelineContent } from "../../types/production";
import { usePlaying, useTime, type Clock } from "./clock";
import { formatTime, mediaUrl } from "./productionApi";
import { clipEnd, contentDuration, fadeLevel, mediaLimit, visibleAt, type AssetMap } from "./timelineModel";

const LOOKAHEAD_MS = 2000;
const SHAPES: Record<string, string> = { "16:9": "16 / 9", "9:16": "9 / 16", "1:1": "1 / 1", "4:3": "4 / 3" };

/** One media element that follows the clock. */
function SyncedMedia({ clock, clip, src, type, limit, muted, className, style, onProblem }: { clock: Clock; clip: Clip; src: string; type: "video" | "audio"; limit: number; muted: boolean; className?: string; style?: CSSProperties; onProblem: (clip: Clip) => void }) {
  const element = useRef<HTMLVideoElement & HTMLAudioElement>(null);
  useEffect(() => {
    const follow = () => {
      const media = element.current;
      if (!media) return;
      const time = clock.time(), wanted = (clip.source_in_ms + time - clip.start_ms) / 1000, last = limit / 1000 - 0.05;
      const active = time >= clip.start_ms && wanted < last && (type === "video" || time < clipEnd(clip)) && clock.playing();
      media.muted = muted;
      media.volume = Math.min(1, clip.volume * fadeLevel(clip, time));
      const position = Math.max(clip.source_in_ms / 1000, Math.min(wanted, last));
      if (active) {
        if (Math.abs(media.currentTime - position) > 0.25) media.currentTime = position;
        if (media.paused) void media.play()?.catch(() => { /* A pause can interrupt a pending play. */ });
      } else {
        if (!media.paused) media.pause();
        if (Math.abs(media.currentTime - position) > 0.03) media.currentTime = position;
      }
    };
    follow();
    return clock.subscribe(follow);
  }, [clock, clip, limit, muted, type]);
  const shared = { ref: element, src, preload: "auto", onError: () => onProblem(clip) } as const;
  return type === "video" ? <video {...shared} className={className} style={style} playsInline disablePictureInPicture /> : <audio {...shared} />;
}

export function subtitleCss(style: SubtitleStyle): CSSProperties {
  // FFmpeg sizes text by line height, which for Segoe UI is 1.33 times the size CSS uses.
  const size = style.font_size / 10.8 / 1.33;
  return {
    fontSize: `${size}cqmin`, color: style.color,
    background: style.background === "box" ? style.background_color : "transparent", padding: style.background === "box" ? "0.12em 0.3em" : 0,
    WebkitTextStroke: style.background === "outline" ? `0.14em ${style.background_color}` : undefined, paintOrder: "stroke fill",
  };
}

export function PreviewStage({ clock, content, assets, projectId, aspectRatio, version }: { clock: Clock; content: TimelineContent; assets: AssetMap; projectId: number; aspectRatio: string; version: number }) {
  const position = useTime(clock), playing = usePlaying(clock), duration = useMemo(() => contentDuration(content), [content]);
  const time = duration ? Math.min(position, duration - 1) : 0; // At the very end, keep showing the last moment.
  const [problems, setProblems] = useState<Set<string>>(new Set());
  const onProblem = (clip: Clip) => setProblems(current => new Set(current).add(clip.uid));
  const base = content.tracks.find(track => track.kind === "visual" && !track.hidden)?.uid;
  const layers = visibleAt(content, time, LOOKAHEAD_MS);
  const sounds = content.tracks.filter(track => track.kind === "audio" && !track.hidden).flatMap(track => track.clips.filter(clip => clip.asset_id !== null && time >= clip.start_ms - LOOKAHEAD_MS && time < clipEnd(clip)).map(clip => ({ clip, muted: track.muted || clip.muted })));
  const subtitles = content.tracks.filter(track => track.kind === "subtitle" && !track.hidden).flatMap(track => track.clips.filter(clip => time >= clip.start_ms && time < clipEnd(clip)));
  const troubled = [...layers.map(layer => layer.clip), ...sounds.map(sound => sound.clip)].filter(clip => problems.has(clip.uid) && time >= clip.start_ms);

  return <div className="stage-column">
    <div className="stage-frame"><div className="stage" style={{ aspectRatio: SHAPES[aspectRatio] ?? SHAPES["16:9"] }} aria-label="Timeline preview">
      {layers.map(({ clip, track, opacity }) => {
        const asset = clip.asset_id === null ? null : assets.get(clip.asset_id);
        const className = `stage-layer ${clip.fit}${track.uid === base ? " base" : ""}`, style = { opacity };
        if (asset?.kind === "video") return <SyncedMedia key={clip.uid} clock={clock} clip={clip} type="video" src={mediaUrl(projectId, "asset", asset.id)} limit={asset.duration_ms ?? mediaLimit(clip, assets)} muted={track.muted || clip.muted || clip.kind !== "asset"} className={className} style={style} onProblem={onProblem} />;
        const source = asset ? mediaUrl(projectId, "asset", asset.id) : clip.kind === "storyboard_scene" && clip.storyboard_scene_id ? mediaUrl(projectId, "storyboard", clip.storyboard_scene_id, version) : clip.kind === "geo_scene" && clip.geo_scene_id ? mediaUrl(projectId, "geo", clip.geo_scene_id, version) : null;
        return source ? <img key={clip.uid} src={source} alt={clip.label} className={className} style={style} onError={() => onProblem(clip)} /> : <div key={clip.uid} className="stage-layer stage-missing" style={style}>Source removed: {clip.label}</div>;
      })}
      {sounds.map(({ clip, muted }) => <SyncedMedia key={clip.uid} clock={clock} clip={clip} type="audio" src={mediaUrl(projectId, "asset", clip.asset_id!)} limit={mediaLimit(clip, assets)} muted={muted} onProblem={onProblem} />)}
      {subtitles.map(clip => <div key={clip.uid} className={`stage-subtitle ${content.subtitle_style.position}`}><span dir="auto" style={subtitleCss(content.subtitle_style)}>{clip.text}</span></div>)}
      {!duration && <p className="stage-empty">Add media, storyboard scenes, or maps to start your video.</p>}
    </div></div>
    {troubled.length > 0 && <p className="production-note warning" role="status">“{troubled[0].label}” can’t be played live here. Use “Exact preview” to see it.</p>}
    <div className="transport">
      <button className="secondary-button" onClick={() => clock.seek(0)} aria-label="Go to start" title="Go to start">⏮</button>
      <button className="primary-button" onClick={() => playing ? clock.pause() : clock.play()} disabled={!duration}>{playing ? "Pause" : "Play"}</button>
      <output className="timecode" aria-label="Playhead position">{formatTime(position, true)} / {formatTime(duration, true)}</output>
    </div>
  </div>;
}
