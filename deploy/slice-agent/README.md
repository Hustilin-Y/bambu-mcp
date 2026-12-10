# slice-agent on the PC

slice-agent slices print jobs for bambu-service with the Bambu Studio CLI on the owner's Windows PC. It runs as the owner's standard user (not elevated), started at logon by a scheduled task, and listens on `0.0.0.0:11436`. A firewall rule lets only the server (`-ServerAddress`, `192.0.2.10` in these examples) reach the port, and every endpoint but `/health` needs the bearer token.

On a Linux server instead of a Windows PC, see [../slicing-options.md](../slicing-options.md).

| What | Where |
| --- | --- |
| Code and venv | this repo checkout, `uv run` from its root |
| Settings (optional) | `%LOCALAPPDATA%\bambu-mcp\slice-agent.toml`, from `slice-agent.example.toml` |
| Pinned Bambu Studio | `%LOCALAPPDATA%\bambu-mcp\studio-<version>\` |
| Flattened presets (AGPL data, never in the repo) | `%LOCALAPPDATA%\bambu-mcp\profiles\` |
| Sliced files | `%USERPROFILE%\bambu-mcp\sliced\` |
| Tokens | user environment variables `SLICE_AGENT_TOKEN`, `PC_AGENT_TOKEN` |
| Task / firewall rule | `bambu-mcp slice-agent` (both) |

Prerequisites: uv, Bambu Studio installed and run once (so `%APPDATA%\BambuStudio\system\BBL` holds the downloaded system presets), and pc-agent from llm-orchestra (slice-agent holds a pc-agent lease during a slice so the PC does not sleep under the slicer).

Run the commands below from the repo root in Windows PowerShell, as the owner, not elevated, unless a step says otherwise.

## 1. Pinned Bambu Studio

The installed Studio updates itself, and a new version can change times and grams. slice-agent therefore runs its own copy, upgraded only on purpose.

1. Close Bambu Studio (a running Studio can hold files open mid-copy).
2. Read the version (or take it from Help > About):

   ```
   (Get-Item "C:\Program Files\Bambu Studio\bambu-studio.exe").VersionInfo.ProductVersion
   ```

3. Copy the install (robocopy exit codes 0 to 7 mean success):

   ```
   $v = "<version>"
   robocopy "C:\Program Files\Bambu Studio" "$env:LOCALAPPDATA\bambu-mcp\studio-$v" /E
   ```

4. Point `studio_exe` and `studio_resources` at the copy in `slice-agent.toml` (section 2) and write the version down next to them.

The copy pins the CLI only. The presets are pinned separately, at the moment you run `slice-agent flatten` (section 3): the slicer reads nothing but the flattened files, while the system presets under `%APPDATA%\BambuStudio` keep changing whenever the installed Studio downloads new ones.

### Upgrading Studio: the golden test

Keep the old `studio-<old version>` folder until the new one passes.

1. Before the upgrade, note the minutes and grams of a slice of `example-bracket` (cad-workshop, `build parts/example-bracket --print-ready`, then `bambu-mcp upload`, then `slice_job`, the numbers are in `job_status`).
2. Copy the new version as in steps 1 to 3 above, switch both paths in `slice-agent.toml`, restart the task (section 6).
3. Re-slice the same job with the same settings (`slice_job` on that job id).
4. Minutes and grams must each be within 3 % of the old result. If not, switch the paths back, restart, and investigate before upgrading.

Re-running `slice-agent flatten` after a preset update is the same kind of change: do it on purpose and repeat the golden test.

## 2. Settings: `%LOCALAPPDATA%\bambu-mcp\slice-agent.toml`

Start from `slice-agent.example.toml`. Without the file every key takes its default. The agent reads it once at start, so restart the task after a change.

| Key | Default | Notes |
| --- | --- | --- |
| `studio_exe` | `C:\Program Files\Bambu Studio\bambu-studio.exe` | set to the pinned copy |
| `studio_resources` | `C:\Program Files\Bambu Studio\resources\profiles\BBL` | set to the pinned copy's `resources\profiles\BBL` |
| `studio_data` | `%APPDATA%\BambuStudio` | where the downloaded system presets live |
| `profiles_dir` | `%LOCALAPPDATA%\bambu-mcp\profiles` | flatten output, slicer input |
| `sliced_dir` | `%USERPROFILE%\bambu-mcp\sliced` | output, plus `.incoming` and `.work-*` scratch folders |
| `models_dir` | none | the cad-workshop folder whose 3D previews (`out/*.preview.bin`) `GET /models` lists for the Mini App's Print tab, e.g. `E:\\Projects\\cad-workshop`. Without it the list is empty |
| `uv_path` | `uv` | the `uv` that runs `cad.py` when the Print tab asks for a build (`POST /models/<id>/build`). The scheduled task's PATH may lack it: then give the full path to `uv.exe` |
| `studio_user_dir` | none | the Studio account folder under `<studio_data>\user\` that `export_presets` writes into. Without it the only numeric folder is used, with two or more the export is refused |
| `listen` | `["0.0.0.0", 11436]` | `[host, port]` |
| `filaments` | `["Generic PETG @BBL P2S"]` | filament presets `slice-agent flatten` writes ahead. Any other preset named with the printer's suffix (` @BBL P2S` on a P2S) is flattened on its first slice and cached |
| `[machine]` | `"0.4" = "Bambu Lab P2S 0.4 nozzle"` | nozzle -> machine preset |
| `[process_sets]` | `standard = "0.20mm Standard @BBL P2S"` | name -> process preset; `"<name>@<nozzle>"` is that set's preset for one nozzle (the A1 profile has `"standard@0.6"`) |

TOML does not expand `%VARIABLES%`: write absolute paths, in single quotes so backslashes stay literal. Unknown keys are ignored without a warning, so check the spelling.

Preset names are looked up in Studio's system presets (`<studio_data>\system\BBL`) first, then in the owner's user presets (`<studio_data>\user\<account>\`), then in `studio_resources`, so a user preset with a system preset's name is never used. A user preset resolves through its `inherits` chain like a system one, but flattening marks the result as inheriting a system preset of its own name, which Studio does not have: slicing with a user preset by name is not checked against the CLI. Keep `[machine]` and `[process_sets]` on system presets, and carry a user filament preset's values over with `studio_presets_scan` and `studio_preset_import` instead.

The service always asks for the `standard` process set: a named set from the conversation travels as overrides of the whitelisted settings, so the PC needs no other entry in `[process_sets]`. The service sends the filament preset recorded on the spool in the chosen AMS slot (`filament_preset` of the spool), or, for a spool linked to a catalogue line, the base of its generated `BMCP ...` preset with the override values (see below). The agent takes a name in `filaments` or any name that ends with the printer's suffix, and refuses others (`unknown filament`). A suffixed name the Studio presets cannot resolve fails the slice with 400 (`unknown filament base`).

## 3. Flatten the presets

```
uv run slice-agent flatten
```

It resolves each preset from `studio_data` and `studio_resources` and writes `machine-<nozzle>.json`, `process-<set>.json` and `filament-<slug>-<hash>.json` into `profiles_dir` (the short hash of the exact preset name keeps names with one slug, such as `Bambu PLA Tough` and `Bambu PLA Tough+`, apart). A configured preset still in an older agent's `filament-<slug>.json` is used from there (renamed on first use) until the next flatten removes the old file. It checks the machine (bed 256 x 256, height 256, nozzle as configured) and prints `assertions OK`. Then one line per filament:

```
filament Generic PETG @BBL P2S: tray_info_idx=<id> nozzle_temp_min=<C> nozzle_temp_max=<C> material=PETG
```

Copy these values into the spool records on the server (`add_spool` or `update_spool`): `load_spool` needs them. A `?` means the preset lacks that key. Run flatten again after changing `machine`, `process_sets` or `filaments`, then restart the task. The output is AGPL data: it stays outside the repo.

## 4. Tokens

slice-agent reads two tokens from its environment, never from the TOML file or the command line:

- `SLICE_AGENT_TOKEN`: the bearer token bambu-service sends. Without it `serve` refuses to start (exit 2). The same value goes into `/srv/bambu/.env` on workshop as `SLICE_AGENT_TOKEN` (deploy/README.md).
- `PC_AGENT_TOKEN`: pc-agent's token, the `token` value in `%LOCALAPPDATA%\pc-agent\config.toml`. Without it the agent still slices but warns that the PC may fall asleep mid-slice.

The scheduled task inherits them from the owner's user environment variables. Set them so that no value lands in argv, the console or the PSReadLine history:

```
$b = New-Object byte[] 32; [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($b); $t = -join ($b | ForEach-Object { $_.ToString("x2") }); [Environment]::SetEnvironmentVariable("SLICE_AGENT_TOKEN", $t, "User"); Set-Clipboard -Value $t; Remove-Variable b, t
```

That generates the token, stores it and puts it on the clipboard: paste it into `nano /srv/bambu/.env` on workshop, then clear the clipboard (`Set-Clipboard -Value " "`) and, if Windows clipboard history is on, delete the entry there (Win+V).

```
$t = (Select-String -Path "$env:LOCALAPPDATA\pc-agent\config.toml" -Pattern '^token\s*=\s*"(.+)"').Matches[0].Groups[1].Value; [Environment]::SetEnvironmentVariable("PC_AGENT_TOKEN", $t, "User"); Remove-Variable t
```

Then sign out and back in, so the task starts with the new environment. Never use `setx NAME value` or a literal token in a command: both put the value in argv and in the history (to clean up after a slip, run `Clear-History` and remove the line from `(Get-PSReadLineOption).HistorySavePath`). User environment variables are readable by every process of the owner's account: that is the accepted trade-off, as for pc-agent's own config file.

Rotating `SLICE_AGENT_TOKEN`: set the new value on both sides, restart the task and the bambu-service unit.

## 5. Install

```
powershell -ExecutionPolicy Bypass -File .\deploy\slice-agent\install.ps1 -ServerAddress <server IP>
```

Run it as the owner, **not** elevated: the task is registered for the user who runs the script. It prints every change and is safe to run again.

1. Checks: the repo root, `uv` on PATH, whether both user variables are set (never their values), whether `slice-agent.toml` exists.
2. Scheduled task `bambu-mcp slice-agent`: at logon of this user, run level Limited, no time limit, restart every minute on failure, one instance. The action is `uvw.exe run slice-agent serve` (uvw is uv without a console window) in the repo root. It holds no token. The task is kept when it already matches, replaced otherwise.
3. Firewall rule `bambu-mcp slice-agent`: inbound TCP 11436 from `-ServerAddress` only, any profile. This needs an administrator: from a normal shell the script leaves the rule alone and prints the exact one-line `Start-Process ... -Verb RunAs ... -FirewallOnly` command to run. It also warns about inbound BLOCK rules for Python (a cancelled "allow access" prompt leaves them, and they win over the allow rule).
4. Starts the task unless it is already running or `SLICE_AGENT_TOKEN` is missing, then polls `http://127.0.0.1:11436/health` for up to about 30 s.

The script re-resolves the uv path each run: run it again after uv moves.

Uninstall: `Unregister-ScheduledTask -TaskName "bambu-mcp slice-agent"`, and elevated `Remove-NetFirewallRule -DisplayName "bambu-mcp slice-agent"`.

## 6. Running it

Waking: bambu-service sends `POST /wake` to orchestra-gateway, then polls slice-agent's `/health` for up to 120 s. The task starts at **logon**: after sleep or hibernation the owner's session is still there and the agent answers. After a reboot or power-on to the sign-in screen nothing runs until the owner signs in, and the slice fails with "the PC did not wake within 2 minutes".

One slice at a time: a second request gets 409 `busy`, and the service retries once. The Studio CLI gets 300 s, then the agent kills its process tree.

Several colours: a multi-colour job sends one filament preset and one colour per filament the 3MF declares (`filaments`, `colors`). The agent writes copies of those presets into the slice's work dir with the slot's colour as `filament_colour` (Studio computes the flush volumes from them), and a copy of the process with `enable_prime_tower` on and `support_filament` / `support_interface_filament` 0, then passes them to `--load-filaments` joined by `;`. Every preset named must be in `filaments` of `slice-agent.toml` or end with the printer's suffix, as for a single filament. An agent older than this refuses the request with "unknown job field", and bambu-service tells the owner to update it.

Filament knowledge base (stage 2): a spool linked to a catalogue line is sliced with a generated `BMCP ...` filament preset. The agent resolves any filament preset named with the printer's suffix (e.g. `Generic PLA @BBL P2S`) from `studio_data` on demand, caches the flattened result in `profiles_dir` until `slice-agent flatten` drops it, and applies the override values of the request (`filament_overrides`, `filament_names`) to a copy in the slice's work dir (on a multi-variant base the value goes to the `Direct Drive Standard` position, the other variants keep the base's values). Such bases need no entry in `filaments`. `GET /filament-bases` lists the bases it can resolve, `GET /studio-presets` the owner's Studio user filament presets, `POST /studio-presets/export` writes a `BMCP *.json` preset into the Studio account folder (never another file, never a deletion, no `.info` file). An agent older than this fails a linked spool with "обнови slice-agent на ПК", unlinked spools still slice.

Copies of a part (a cad-workshop part with `COPIES`): the job carries `"arrange": false`, so the CLI runs with `--arrange 0` and keeps each copy where cad-workshop placed it, and the compiled copy gets an object per copy on plate 1, each with the role paint and modifiers. Studio then labels every copy and lists it in `slice_info.config`, so the printer can skip one. An agent older than this refuses the field with "unknown job field: arrange", and bambu-service tells the owner to update it.

Update to a new version: `git pull` in the repo root, then the restart below. Nothing to flatten unless `filaments`, `[machine]` or `[process_sets]` changed. After a stage 2 update an unauthenticated `GET /filament-bases` answers 401 when the new code serves and 404 when the old process still holds the port.

Output: `<name>-<job id>-p1.gcode.3mf` for a part, `<name>-<job id>-kit.gcode.3mf` for a kit (one file with all plates). Open it in Bambu Studio and print from there. Do **not** rename it: the service matches the print to the job by this name (Studio sends it as the print's subtask name, without `.gcode.3mf`). A re-slice overwrites the file of the same name.

Restart (picks up a new token, config or code):

```
Stop-ScheduledTask -TaskName "bambu-mcp slice-agent"
Get-NetTCPConnection -LocalPort 11436 -State Listen -ErrorAction SilentlyContinue
Start-ScheduledTask -TaskName "bambu-mcp slice-agent"
```

If the second line still shows a listener after the stop, a child process survived (`schtasks /end` does the same: the python child keeps serving the old code on 11436): stop that `OwningProcess` (`Stop-Process -Id <pid>`) before starting the task again (`schtasks /run /tn "bambu-mcp slice-agent"` works too).

Check from workshop. Keep the token out of argv: create a mode-600 header file once, typing the token (`install -m 600 /dev/null /srv/bambu/.curl-slice-auth`, then `nano` it to one line `Authorization: Bearer <SLICE_AGENT_TOKEN>`), and delete it afterwards:

```
curl -s http://<PC address>:11436/health
curl -s -o /dev/null -w '%{http_code}\n' -H @/srv/bambu/.curl-slice-auth http://<PC address>:11436/sliced/x
```

The first answers `{"ok":true}`. The second answers 404 with the right token and 401 without one. A timeout means the firewall rule (or a Python block rule) is in the way.

## Troubleshooting

The task runs without a window and slice-agent logs only to its console, so the task leaves no log file. To watch a slice, stop the task (section 6) and run the agent in a terminal:

```
uv run slice-agent serve
```

Smart App Control can block the unsigned `python.exe` in a uv venv (error 4551), at random. Always start the agent through `uv run` (the task does). If it is blocked anyway, see the PC notes for the workaround.

The agent never returns PC paths to the service: CLI errors are passed through with the Studio, profile, sliced and home folders replaced by placeholders such as `<sliced>`.
