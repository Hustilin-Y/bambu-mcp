"""`bambu-mcp upload <manifest>`: send a CAD Workshop job to the service.

Reads the manifest and the 3MF next to it, checks the sha256 locally, posts both
to ``<url>/jobs`` and prints the new job id. When the manifest names a role map
(``roles``), the sidecar next to it goes along as the ``roles`` part: a missing or
oversized one is a warning on stderr and the job is sent without it, and the service's
``role_map_note`` (why it did not keep a role map) is printed on stderr. The bearer token comes only from the
environment variable named by ``--token-env`` (never from argv). ``--url``
defaults to ``service_url`` in the config file named by ``BAMBU_CONFIG``.
On any error: one English line on stderr and exit status 1.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import NoReturn

import httpx

from bambu_mcp.config import Settings
from bambu_mcp.jobs import MAX_FILE_BYTES, JobError, ready_job_parts
from bambu_mcp.manifest import (
    MAX_MANIFEST_BYTES,
    ManifestError,
    load_manifest,
    parse_manifest,
    verify_file,
)
from bambu_mcp.rolemap import SIDECAR_MAX_BYTES

DEFAULT_TOKEN_ENV = "BAMBU_MCP_TOKEN"
TIMEOUT_S = 120.0
_DETAIL_MAX = 200
_ENV_NAME = re.compile(r"[A-Z][A-Z0-9_]{0,63}")
_BAD_URL = "the service URL must look like http://<host>:<port>"
# "argument command: invalid choice: '<value>' ..." -> keep the part before the value
_INVALID = re.compile(r"(argument [^:]+: invalid [a-z ]+?)(?::|$)")


class CliError(Exception):
    """A one-line message for stderr."""


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        # Never echo argument values: one could be a token typed by mistake.
        if message.startswith("unrecognized arguments"):
            message = "unrecognized arguments (the token is read only from the environment, see --help)"
        elif match := _INVALID.match(message):
            message = f"{match.group(1)} (see --help)"
        elif "'" in message or '"' in message:
            message = "invalid arguments (see --help)"
        raise CliError(message)


def _parser() -> argparse.ArgumentParser:
    # No abbreviations: `--token <value>` must not silently become `--token-env <value>`.
    parser = _Parser(prog="bambu-mcp", description="bambu-mcp client commands", allow_abbrev=False)
    sub = parser.add_subparsers(dest="command", required=True, parser_class=_Parser)
    up = sub.add_parser(
        "upload", help="send a print manifest and its 3MF to the service", allow_abbrev=False
    )
    what = up.add_mutually_exclusive_group(required=True)
    what.add_argument("manifest", type=Path, nargs="?", help="the <name>.print.json written by CAD Workshop")
    what.add_argument(
        "--3mf", dest="ready", type=Path, help="a ready 3MF (MakerWorld etc.): cleaned and described here"
    )
    up.add_argument("--name", help="job name for --3mf (default: the file name)")
    up.add_argument("--url", help="service base URL, e.g. http://192.0.2.10:8765")
    up.add_argument(
        "--token-env",
        default=DEFAULT_TOKEN_ENV,
        help=f"environment variable holding the bearer token (default {DEFAULT_TOKEN_ENV})",
    )
    return parser


def _ready_reason(exc: JobError) -> str:
    """The English cause of a refused ready 3MF (the CLI speaks English), from its Russian text."""
    cause = exc.__cause__ or exc.__context__
    return f"the 3MF cannot become a job: {cause}" if cause is not None else f"the 3MF cannot become a job: {exc}"


def _configured_url() -> str | None:
    path = os.environ.get("BAMBU_CONFIG")
    if not path or not Path(path).is_file():
        return None
    try:
        return Settings.load(Path(path)).service_url
    except (OSError, ValueError) as exc:
        raise CliError(f"cannot read the config file: {exc}") from None


def _read(path: Path, cap: int) -> bytes:
    try:
        with path.open("rb") as fh:
            data = fh.read(cap + 1)
    except OSError as exc:
        raise CliError(f"cannot read {path.name}: {exc.strerror or type(exc).__name__}") from None
    if len(data) > cap:
        raise CliError(f"{path.name} is too large")
    return data


def _warn(kind: str, text: str) -> None:
    print(f"bambu-mcp: {kind}: {' '.join(text.split())}", file=sys.stderr)


def _role_map(manifest_path: Path, name: str) -> bytes | None:
    """The role map sidecar ``name`` next to the manifest, None (with a warning) when it cannot go."""
    path = manifest_path.parent / name
    try:
        with path.open("rb") as fh:
            data = fh.read(SIDECAR_MAX_BYTES + 1)
    except FileNotFoundError:
        _warn("warning", f"{name} not found, the job stays without part roles")
        return None
    except OSError as exc:
        _warn("warning", f"cannot read {name} ({exc.strerror or type(exc).__name__}), the job stays without part roles")
        return None
    if len(data) > SIDECAR_MAX_BYTES:
        _warn("warning", f"{name} is too large, the job stays without part roles")
        return None
    return data


def _check_url(url: str) -> None:
    """Refuse a malformed URL with one line instead of an httpx traceback later."""
    try:
        parsed = httpx.URL(url)
    except httpx.InvalidURL:
        raise CliError(_BAD_URL) from None
    if parsed.scheme not in ("http", "https") or not parsed.host:
        raise CliError(_BAD_URL)
    if parsed.port is not None and not 0 < parsed.port < 65536:
        raise CliError(_BAD_URL)


def _detail(response: httpx.Response) -> str:
    try:
        body = response.json()
        text = str(body.get("detail") or body.get("error") or "")
    except (ValueError, AttributeError):
        text = ""
    text = " ".join(text.split())[:_DETAIL_MAX]
    return f"HTTP {response.status_code}" + (f": {text}" if text else "")


def _upload(args: argparse.Namespace, transport: httpx.BaseTransport | None) -> int:
    token = os.environ.get(args.token_env, "").strip()
    if not token:
        # Echo the name only when it looks like one, in case a token was passed by mistake.
        name = args.token_env if _ENV_NAME.fullmatch(args.token_env) else "named by --token-env"
        raise CliError(f"set the service token in the environment variable {name}")
    url = args.url or _configured_url()
    if not url:
        raise CliError("--url is required (no service_url in the config named by BAMBU_CONFIG)")
    _check_url(url)

    roles: bytes | None = None
    if args.ready is not None:
        try:
            manifest_bytes, file_bytes = ready_job_parts(
                _read(args.ready, MAX_FILE_BYTES), args.ready.name, args.name
            )
        except JobError as exc:
            raise CliError(_ready_reason(exc)) from None
        manifest = parse_manifest(json.loads(manifest_bytes))
    else:
        try:
            manifest = load_manifest(args.manifest)
        except ManifestError as exc:
            raise CliError(str(exc)) from None
        manifest_bytes = _read(args.manifest, MAX_MANIFEST_BYTES)
        file_bytes = _read(args.manifest.parent / manifest.file, MAX_FILE_BYTES)
        try:
            verify_file(manifest, file_bytes)
        except ManifestError as exc:
            raise CliError(str(exc)) from None
        if manifest.roles is not None:
            roles = _role_map(args.manifest, manifest.roles)

    files = {
        "manifest": ("manifest.json", manifest_bytes, "application/json"),
        "file": (manifest.file, file_bytes, "application/octet-stream"),
    }
    if roles is not None:
        assert manifest.roles is not None
        files["roles"] = (manifest.roles, roles, "application/json")
    try:
        with httpx.Client(transport=transport, timeout=TIMEOUT_S) as client:
            response = client.post(
                url.rstrip("/") + "/jobs",
                files=files,
                headers={"Authorization": f"Bearer {token}"},
            )
    except httpx.InvalidURL:  # not an HTTPError; e.g. a port out of range
        raise CliError(_BAD_URL) from None
    except httpx.HTTPError as exc:
        raise CliError(f"cannot reach the service: {type(exc).__name__}") from None
    if response.status_code != 201:
        raise CliError(f"the service refused the job: {_detail(response)}")
    try:
        body = response.json()
        job_id = body["job_id"]
    except (ValueError, KeyError, TypeError):
        raise CliError("the service answered without a job id") from None
    if not isinstance(job_id, int) or isinstance(job_id, bool):
        raise CliError("the service answered without a job id")
    note = body.get("role_map_note")
    if isinstance(note, str) and note.strip():
        _warn("note", note[:_DETAIL_MAX])
    print(job_id)
    return 0


def main(argv: Sequence[str] | None = None, *, transport: httpx.BaseTransport | None = None) -> int:
    try:
        args = _parser().parse_args(argv)
        return _upload(args, transport)
    except CliError as exc:
        print(f"bambu-mcp: error: {' '.join(str(exc).split())}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
