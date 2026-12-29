import type { CSSProperties, ReactNode } from "react";
import type { Clip } from "../../types/production";
import { colorMatrix, placementAt, placementCss, svgMatrix } from "./effects";
import { historyLayout, textCss, textLines } from "./titles";

const filterId = (clip: Clip) => `grade-${clip.uid}`;

/** One picture or title with its placement, movement, and colors at a moment. */
export function EffectLayer({ clip, time, opacity, className, children }: { clip: Clip; time: number; opacity: number; className: string; children: (style: CSSProperties | undefined) => ReactNode }) {
  const { effects } = clip, matrix = colorMatrix(effects);
  return <div className={`stage-layer ${className}`} style={{ opacity: opacity * effects.opacity, transform: placementCss(placementAt(effects, (time - clip.start_ms) / clip.duration_ms)) }}>
    {matrix && <svg className="stage-filter" aria-hidden="true"><filter id={filterId(clip)} colorInterpolationFilters="sRGB" x="0" y="0" width="1" height="1"><feColorMatrix type="matrix" values={svgMatrix(matrix)} /></filter></svg>}
    {children(matrix ? { filter: `url(#${filterId(clip)})` } : undefined)}
  </div>;
}

export function TitleText({ clip, lineHeight, style }: { clip: Clip; lineHeight: number; style?: CSSProperties }) {
  const text = clip.text_style!, css = textCss(text, lineHeight), [first, rest] = textLines(clip.text), history = text.history && historyLayout(text, text.history, lineHeight);
  return <div className="stage-title" style={style}>
    <div className="title-block" style={css.block} dir="auto">{css.box && <i style={css.box} />}<span>{first}</span>{rest && <span style={css.detail}>{rest}</span>}</div>
    {history && <div className="history-bar" style={history.bar}><i style={history.marker} />{history.labels.map(label => <span key={label.text} style={{ ...history.letters, ...label.style }}>{label.text}</span>)}</div>}
  </div>;
}
