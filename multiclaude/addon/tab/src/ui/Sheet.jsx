/* A bottom sheet over the tab: a tap outside or onClose closes it. */
export function Sheet({ open, title, onClose, children }) {
  if (!open) return null;
  return (
    <div class="bt-sheet-back" onClick={() => onClose?.()}>
      <div class="bt-sheet" role="dialog" aria-modal="true" aria-label={title} onClick={(event) => event.stopPropagation()}>
        {title ? <div class="bt-sheet-title">{title}</div> : null}
        {children}
      </div>
    </div>
  );
}
