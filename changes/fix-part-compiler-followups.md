### Added
- «Одна деталь» on the slice summary of a part sliced with copies or a tower: clears that choice and slices one part again, and the small-part offer comes back.
- `bambu-mcp upload` sends the role map the manifest names (`roles`) as the `roles` part. A missing or oversized sidecar is a warning and the job goes without it, and the service's `role_map_note` is printed on stderr.

### Changed
- Job intake runs in a worker thread for `create_job`, `POST /jobs` and a server model's job from the Mini App, so the role facts pass no longer blocks the event loop. Intakes still never interleave (one lock in `jobs`).
