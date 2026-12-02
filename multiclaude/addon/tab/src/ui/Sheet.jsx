import { useContext, useEffect } from "preact/hooks";
import { Tab } from "../tab.js";

/* A bottom sheet over the tab (v3): a handle, the title centred with a close button, the content. A tap on the
 * scrim, the close button or Telegram's back button closes it (onClose). */
export function Sheet({ open, title, onClose, children }) {
  const { host } = useContext(Tab) || {};
  useEffect(() => {
    if (!open || !host?.back) return undefined;
    host.back(() => onClose?.());
    return () => host.back(null);
  }, [open]);
  if (!open) return null;
  return (
    <div class="bt-sheet-back" onClick={() => onClose?.()}>
      <div class="bt-sheet" role="dialog" aria-modal="true" aria-label={title} onClick={(event) => event.stopPropagation()}>
        <div class="bt-handle" aria-hidden="true" />
        <div class="bt-sheet-head">
          <span />
          <span class="bt-sheet-title">{title}</span>
          <button type="button" class="bt-close" aria-label="Закрыть" onClick={() => onClose?.()}>
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true">
              <path d="M6 6l12 12M18 6L6 18" />
            </svg>
          </button>
        </div>
        {children}
      </div>
    </div>
  );
}
