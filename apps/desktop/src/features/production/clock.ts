import { useSyncExternalStore } from "react";

/** The playhead. Kept outside React state so playback redraws only what follows it. */
export type Clock = ReturnType<typeof createClock>;

export function createClock() {
  let time = 0, playing = false, duration = 0, frame = 0, startedAt = 0, startedFrom = 0;
  const listeners = new Set<() => void>();
  const notify = () => listeners.forEach(listener => listener());
  const tick = () => {
    time = Math.min(duration, startedFrom + performance.now() - startedAt);
    if (time >= duration) playing = false; else frame = requestAnimationFrame(tick);
    notify();
  };
  const pause = () => { cancelAnimationFrame(frame); if (playing) { playing = false; notify(); } };
  return {
    subscribe: (listener: () => void) => { listeners.add(listener); return () => { listeners.delete(listener); }; },
    time: () => time,
    playing: () => playing,
    setDuration: (value: number) => { duration = value; if (time > value) { time = value; notify(); } },
    seek: (value: number) => { time = Math.max(0, Math.min(duration, value)); startedFrom = time; startedAt = performance.now(); notify(); },
    play: () => {
      if (playing || !duration) return;
      if (time >= duration) time = 0;
      startedFrom = time; startedAt = performance.now(); playing = true; frame = requestAnimationFrame(tick); notify();
    },
    pause,
  };
}

export const useTime = (clock: Clock) => useSyncExternalStore(clock.subscribe, clock.time);
export const usePlaying = (clock: Clock) => useSyncExternalStore(clock.subscribe, clock.playing);
