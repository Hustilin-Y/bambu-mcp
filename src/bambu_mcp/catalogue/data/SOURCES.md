# Catalogue data sources

## SpoolmanDB

`sunlu.toml` and `elegoo.toml` start from [SpoolmanDB](https://github.com/Donkie/SpoolmanDB)
`filaments/sunlu.json` and `filaments/elegoo.json` at commit
`8e391c16be4bfde29dfc184e2f0b9a8d154ab550` (main, 2026-11-18), converted by
`scripts/import_spoolmandb.py`:

```
uv run python scripts/import_spoolmandb.py --brand sunlu --ref 8e391c16be4bfde29dfc184e2f0b9a8d154ab550
uv run python scripts/import_spoolmandb.py --brand elegoo --ref 8e391c16be4bfde29dfc184e2f0b9a8d154ab550
```

Materials outside the AMS tray types map to their family plus tags (`PLA+` is `PLA` tagged
`plus`, `PA6-CF` is `PA` tagged `cf`, `pa6`). SUNLU PP 2.0, PC+ABS and PEEK have no AMS tray
type and are listed in a comment at the top of `sunlu.toml` instead of as lines.

SpoolmanDB is under the MIT License:

```
MIT License

Copyright (c) 2024 Donkie

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## Researched lines

Lines with `researched = true` were rewritten by hand. Each value comes from a URL in the
line's `sources`: maker product pages and wikis (temperatures, density, drying, maker tares,
`tare_source = "maker"`) and community weighings (`tare_source = "community"`). Drying keeps the
maker's lower temperature and longer time when the maker gives ranges.

`base_preset` and `tray_info_idx` name a Bambu Studio system preset and its `filament_id`, read
from an installed Bambu Studio (`resources/profiles/BBL/filament`). Only the name and id are
recorded, no preset content. Studio ships SUNLU vendor presets (A1, A1 mini, P1P, X1, X1C, none
for the P2S) and no ELEGOO presets, so ELEGOO and the other SUNLU lines use a Generic base.

`verified` stays false until the owner or a calibration confirms the values.
