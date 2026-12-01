# Multi-colour golden test (P2S)

The check that turns `multi_filament` from unverified to verified in the P2S profile.

## Model

The dog-paw Christmas ornament with a name (a MakerWorld 3MF painted in two colours), made into a job
with `create_job_from_3mf`: filament 1 (white top: rim, snowflakes, name) and filament 3 (dark red base);
filaments 2 and 4 are declared but unused.

## Steps

1. slice-agent on the PC updated (deploy/slice-agent/README.md, "Update to a new version").
2. `propose_job(slots={"3": 4, "1": 3})`, then `slice_job`.
3. The slice result has grams for filaments 1 and 3, the plate picture shows the name in the top colour,
   and the G-code has a prime tower. If only one filament has grams, the CLI dropped the paint: stop.
4. `prepare_print`: the confirmation lists both colours with their slots and the unverified warning.
5. The owner presses «Стол чистый, печатать» and watches the first layers: base from slot 4, top from
   slot 3, unused filaments never loaded.

## Results

- Slice (step 3): passed 2026-12-01, checked by the owner.
- Print (step 5): passed 2026-12-01, checked by the owner. Print 27 (`chuki-15-p1`), finished in 35 min: filament 1 took 3.69 g from spool 5 (древесный), filament 3 took 6.42 g from spool 8 (ruby red).
