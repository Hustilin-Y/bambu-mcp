/* A labelled input: the rest of the props go to the <input>. */
export function Field({ label, hint, ...input }) {
  return (
    <label class="bt-field">
      <span class="bt-field-label">{label}</span>
      <input class="bt-input" {...input} />
      {hint ? <span class="bt-field-hint">{hint}</span> : null}
    </label>
  );
}
