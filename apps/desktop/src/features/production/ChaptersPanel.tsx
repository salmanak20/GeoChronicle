import { useEffect, useState } from "react";
import type { Chapter, TimelineContent } from "../../types/production";
import type { Clock } from "./clock";
import { SecondsField } from "./controls";
import { addChapter, addText, chaptersFromTimeline, removeChapter, updateChapter } from "./editModel";
import { formatTime } from "./productionApi";
import { contentDuration } from "./timelineModel";

export function ChaptersPanel({ clock, content, onCommit, onSelectClip }: { clock: Clock; content: TimelineContent; onCommit: (content: TimelineContent) => void; onSelectClip: (uid: string) => void }) {
  const duration = contentDuration(content), found = chaptersFromTimeline(content).chapters.length - content.chapters.length;
  const heading = (chapter: Chapter) => { const result = addText(content, "heading", chapter.start_ms, chapter.title); onCommit(result.content); onSelectClip(result.uid); };
  return <div className="chapter-panel"><button className="primary-button wide" onClick={() => onCommit(addChapter(content, clock.time()).content)}>Add chapter at playhead</button>
    {found > 0 && <button className="secondary-button wide" onClick={() => onCommit(chaptersFromTimeline(content))}>Add {found} from scenes and headings</button>}
    {!content.chapters.length && <p className="field-hint">Chapters divide the documentary into parts. They appear above the timeline and in the finished video, where players can list them.</p>}
    <ol className="cue-list" aria-label="Chapters">{content.chapters.map((chapter, index) => {
      const end = content.chapters[index + 1]?.start_ms ?? duration;
      return <li key={chapter.uid}><ChapterTitle chapter={chapter} onSave={title => onCommit(updateChapter(content, chapter.uid, { title }))} />
        <div className="cue-times"><SecondsField label="Starts at" value={chapter.start_ms} onChange={start_ms => onCommit(updateChapter(content, chapter.uid, { start_ms }))} /><p className="field-hint">{end > chapter.start_ms ? `Lasts ${formatTime(end - chapter.start_ms, true)}` : "After the last clip, so it is left out of the video"}</p>
          <button className="text-button" onClick={() => clock.seek(chapter.start_ms)}>Show</button><button className="text-button" aria-label={`Add heading for ${chapter.title}`} onClick={() => heading(chapter)}>Add heading</button><button className="text-button" aria-label={`Remove chapter ${chapter.title}`} onClick={() => onCommit(removeChapter(content, chapter.uid))}>Remove</button></div></li>;
    })}</ol></div>;
}

function ChapterTitle({ chapter, onSave }: { chapter: Chapter; onSave: (title: string) => void }) {
  const [title, setTitle] = useState(chapter.title);
  useEffect(() => setTitle(chapter.title), [chapter.title]);
  const apply = () => { const next = title.trim(); if (!next) setTitle(chapter.title); else if (next !== chapter.title) onSave(next); };
  return <label className="form-field"><span>Title</span><input dir="auto" value={title} maxLength={200} onChange={event => setTitle(event.target.value)} onBlur={apply} onKeyDown={event => { if (event.key === "Enter") event.currentTarget.blur(); }} /></label>;
}
