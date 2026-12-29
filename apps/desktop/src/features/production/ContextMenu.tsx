import { useEffect, useLayoutEffect, useRef, useState } from "react";

export type MenuItem = { label: string; keys?: string; disabled?: boolean; danger?: boolean; run: () => void } | "divider";
export type MenuState = { x: number; y: number; label: string; items: MenuItem[] };

/** A menu at the pointer. Arrow keys move through it, and Escape or a click elsewhere closes it. */
export function ContextMenu({ menu, onClose }: { menu: MenuState; onClose: () => void }) {
  const element = useRef<HTMLDivElement>(null), [place, setPlace] = useState({ left: menu.x, top: menu.y });
  useLayoutEffect(() => {
    const box = element.current!.getBoundingClientRect(), returnTo = document.activeElement as HTMLElement | null;
    setPlace({ left: Math.max(4, Math.min(menu.x, window.innerWidth - box.width - 4)), top: Math.max(4, Math.min(menu.y, window.innerHeight - box.height - 4)) });
    element.current!.querySelector<HTMLButtonElement>("button:not(:disabled)")?.focus({ preventScroll: true });
    return () => { if (returnTo?.isConnected) returnTo.focus({ preventScroll: true }); };
  }, [menu]);
  useEffect(() => {
    const outside = (event: Event) => { if (!element.current?.contains(event.target as Node)) onClose(); };
    window.addEventListener("pointerdown", outside, true); window.addEventListener("wheel", outside, true); window.addEventListener("blur", onClose);
    return () => { window.removeEventListener("pointerdown", outside, true); window.removeEventListener("wheel", outside, true); window.removeEventListener("blur", onClose); };
  }, [onClose]);
  const onKey = (event: React.KeyboardEvent) => {
    event.stopPropagation();
    if (event.key === "Escape" || event.key === "Tab") { event.preventDefault(); onClose(); return; }
    const step = event.key === "ArrowDown" ? 1 : event.key === "ArrowUp" ? -1 : 0;
    if (!step) return;
    event.preventDefault();
    const buttons = [...element.current!.querySelectorAll<HTMLButtonElement>("button:not(:disabled)")], index = buttons.indexOf(document.activeElement as HTMLButtonElement);
    buttons[(index + step + buttons.length) % buttons.length]?.focus();
  };
  return <div ref={element} className="context-menu" role="menu" aria-label={menu.label} style={place} onKeyDown={onKey} onContextMenu={event => event.preventDefault()}>
    {menu.items.map((item, index) => item === "divider" ? <hr key={index} /> : <button key={item.label} role="menuitem" className={item.danger ? "danger" : ""} disabled={item.disabled} onClick={() => { onClose(); item.run(); }}><span>{item.label}</span>{item.keys && <kbd>{item.keys}</kbd>}</button>)}
  </div>;
}
