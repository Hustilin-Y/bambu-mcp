### Fixed
- Shop prices: a crossed-out old price (`<del>`, `<s>`, `<strike>`) inside a page's price element is left out. «749 549» was read as 749549 UAH.
- The price drop note names a 30-day low only when the price is under it, else the price paid.
- A broken ready 3MF (an index out of range, a damaged archive, JSON nested too deep) is refused with a clear reason instead of a Python error.

### Removed
- `Store.adjust_spool`, which nothing called.

### Changed
- `deploy/README.md`: the list of things not yet checked on the printer is gone (all in daily use), and the start's hard stops cover multi-colour plates. `result.json` of a manual Studio run is git-ignored.
