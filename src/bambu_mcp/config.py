"""Settings (config.toml) and secrets (.env)."""

from __future__ import annotations

import ipaddress
import tomllib
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Literal, get_args

from bambu_mcp.pause_reason import NEVER_STAGES
from bambu_mcp.plate_check import PlateCheckSettings
from bambu_mcp.prices.settings import PricesSettings
from bambu_profiles import PROFILE_NAMES, PrinterProfile, load_profile

# A finished print is reported ready to take off once the bed is down to this, °C: Bambu's plates
# release PLA and PETG easily at room temperature, ≤ 35 °C.
PLATE_COOL_C = 35.0
TlsMode = Literal["ca", "ca-no-hostname", "pin"]
CameraBackend = Literal["pyav", "jpeg_6000"]
# The camera backend a profile's camera kind uses unless config.toml names one.
_PROFILE_CAMERA = {"rtsps_322": "pyav", "jpeg_6000": "jpeg_6000"}

_CLIENT_PREFIX = "CLIENT_TOKEN_"
_APP_PREFIX = "APP_TOKEN_"  # tokens that reach only /v1/ (the Mini App tab)

# The default timezone of a country (store meta "country"), when config.toml names none.
# One zone per country: countries with several zones set `timezone` in config.toml.
COUNTRY_TIMEZONES = {
    "AT": "Europe/Vienna",
    "BE": "Europe/Brussels",
    "BG": "Europe/Sofia",
    "CH": "Europe/Zurich",
    "CZ": "Europe/Prague",
    "DE": "Europe/Berlin",
    "DK": "Europe/Copenhagen",
    "EE": "Europe/Tallinn",
    "ES": "Europe/Madrid",
    "FI": "Europe/Helsinki",
    "FR": "Europe/Paris",
    "GB": "Europe/London",
    "GE": "Asia/Tbilisi",
    "GR": "Europe/Athens",
    "HU": "Europe/Budapest",
    "IE": "Europe/Dublin",
    "IT": "Europe/Rome",
    "LT": "Europe/Vilnius",
    "LV": "Europe/Riga",
    "MD": "Europe/Chisinau",
    "NL": "Europe/Amsterdam",
    "NO": "Europe/Oslo",
    "PL": "Europe/Warsaw",
    "PT": "Europe/Lisbon",
    "RO": "Europe/Bucharest",
    "SE": "Europe/Stockholm",
    "SK": "Europe/Bratislava",
    "TR": "Europe/Istanbul",
    "UA": "Europe/Kyiv",
}


def _parse_env(path: Path) -> dict[str, str]:
    env: dict[str, str] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        env[key.strip()] = value
    return env


@dataclass(frozen=True)
class Secrets:
    access_code: str
    serial: str
    host: str
    notify_token: str | None = None
    client_tokens: dict[str, str] = field(default_factory=dict)
    app_tokens: dict[str, str] = field(default_factory=dict)  # reach only /v1/, never /mcp or /jobs
    gateway_key: str | None = None  # orchestra-gateway key, to wake the PC
    slice_agent_token: str | None = None  # bearer for slice-agent on the PC

    def __repr__(self) -> str:  # never leak values through repr or tracebacks
        return "Secrets(***)"

    @classmethod
    def load(cls, env_path: Path) -> Secrets:
        env = _parse_env(Path(env_path))
        for name in ("BAMBU_ACCESS_CODE", "BAMBU_SERIAL", "BAMBU_HOST"):
            if not env.get(name):
                raise ValueError(f"missing required variable {name}")
        return cls(
            access_code=env["BAMBU_ACCESS_CODE"],
            serial=env["BAMBU_SERIAL"],
            host=env["BAMBU_HOST"],
            notify_token=env.get("NOTIFY_TOKEN") or None,
            gateway_key=env.get("GATEWAY_KEY") or None,
            slice_agent_token=env.get("SLICE_AGENT_TOKEN") or None,
            client_tokens=_prefixed(env, _CLIENT_PREFIX),
            app_tokens=_prefixed(env, _APP_PREFIX),
        )


def _prefixed(env: dict[str, str], prefix: str) -> dict[str, str]:
    """``PREFIX_NAME=value`` lines as ``{"name": value}``, empty names and values skipped."""
    return {k[len(prefix):].lower(): v for k, v in env.items() if k.startswith(prefix) and len(k) > len(prefix) and v}


def _listen_entry(item: object) -> tuple[str, int]:
    """``host:port`` (an IPv6 host in brackets, ``[::1]:8765``) as (host without brackets, port).

    A wildcard address is refused: the Host allowlist is built from these addresses, so a client
    would have to send ``Host: 0.0.0.0``, and every real one would be refused.
    """
    text = str(item)
    if text.startswith("["):
        host, sep, port = text[1:].partition("]:")
        if "]" in host or "[" in host:
            sep = ""
    else:
        host, sep, port = text.rpartition(":")
    if not sep or not host or not port.isascii() or not port.isdigit():
        raise ValueError(f"listen entries must look like 'host:port' or '[ipv6]:port', got {item!r}")
    try:
        unspecified = ipaddress.ip_address(host).is_unspecified
    except ValueError:  # a host name
        unspecified = False
    if unspecified:
        raise ValueError(
            f"listen entry {item!r} is a wildcard address: list the real LAN address of the server "
            "(and 127.0.0.1:8765 for local clients), the Host allowlist is built from these entries"
        )
    return host, int(port)


def _default_listen() -> list[tuple[str, int]]:
    # Loopback only: a LAN address is set in config.toml (deploy/README.md).
    return [("127.0.0.1", 8765)]


@dataclass
class Settings:
    printer: str = "p2s"  # a bambu_profiles name
    data_dir: Path = Path("data")
    listen: list[tuple[str, int]] = field(default_factory=_default_listen)
    tls_mode: TlsMode = "ca"
    ca_file: Path | None = None
    cert_sha256: str | None = None
    notify_url: str | None = None
    camera_backend: CameraBackend = "pyav"
    power_w: dict[str, float] = field(default_factory=lambda: {"PLA": 200.0})
    heatup_kwh: float = 0.05
    plate_cool_c: float = PLATE_COOL_C
    drift_warn_g: float = 15.0  # a weighing off the book by more than this (or drift_warn_pct) warns
    drift_warn_pct: float = 5.0
    timezone: str = "Europe/Kyiv"
    jobs_root_allowed: Path | None = None  # None: create_job from a path is off
    models_root: Path | None = None  # the 3D catalog's cad-workshop folder, None: jobs_root_allowed
    ready_3mf_root: Path | None = None  # None: create_job_from_3mf is off
    scans_root: Path | None = None  # None: attach_scan is off
    gateway_url: str | None = None
    slice_agent_url: str | None = None
    service_url: str | None = None  # default --url of `bambu-mcp upload`
    halfway_message: bool = True  # one Telegram message with a camera frame at 50% of a print
    halfway_min_left: int = 15  # ...unless fewer minutes than this are left then (a short print)
    # after a finished print, ask «Как села деталь» with fit buttons: "fits" (default) only for a part whose
    # role map has mating or thread faces or whose goal is fit, true for every print, false never
    # (owner 2026-12-05: off, it came after every coupon; 2026-12-09: back for parts with fits)
    ask_fit: bool | str = "fits"
    roles_default: bool = False  # part compiler roles on for a cad-workshop part with no choice made (off until the gate)
    dry_remind_days_high: int = 7  # daily drying reminder: days since drying for a high-hygroscopic spool
    dry_remind_days_medium: int = 21  # ...and for a medium one
    dry_remind_hour: int = 10  # local hour (owner's timezone) at which the reminder may go out
    ams_humidity_warn_pct: float = 40.0  # warn about a hygroscopic spool when its AMS unit reads above this humidity
    effect_warn_factor: float = 0.85  # warn when an effect's strength factor is below this and the part must be strong
    plate_check: PlateCheckSettings = field(default_factory=PlateCheckSettings)  # [plate_check]
    prices: PricesSettings = field(default_factory=PricesSettings)  # [prices]
    low_stock_g: int = 150  # one Telegram notice when a spool's remaining falls to this many grams, 0 = off
    # Resume a pause that is neither the owner's nor an emergency at once, and tell the owner (2026-12-10).
    # Only the stg_cur codes listed resume: the P2S power-loss pause is not known yet (deploy/README.md).
    auto_resume: bool = True
    auto_resume_stages: tuple[int, ...] = ()
    # True when config.toml names the timezone: the country's default then does not apply.
    timezone_explicit: bool = field(default=False, compare=False, repr=False)

    @property
    def profile(self) -> PrinterProfile:
        """The printer model's profile (``load_profile`` caches it)."""
        return load_profile(self.printer)

    @classmethod
    def load(cls, toml_path: Path) -> Settings:
        toml_path = Path(toml_path)
        raw: dict[str, Any] = (
            tomllib.loads(toml_path.read_text(encoding="utf-8")) if toml_path.exists() else {}
        )
        defaults = cls()
        unknown = set(raw) - (set(cls.__dataclass_fields__) - {"timezone_explicit"})
        if unknown:
            raise ValueError(f"unknown settings keys: {', '.join(sorted(unknown))}")

        printer = raw.get("printer", defaults.printer)
        if printer not in PROFILE_NAMES:
            raise ValueError(f"unknown printer {printer!r}, known: {', '.join(PROFILE_NAMES)}")
        profile = load_profile(printer)

        tls_mode = raw.get("tls_mode", defaults.tls_mode)
        if tls_mode not in get_args(TlsMode):
            raise ValueError(f"tls_mode must be one of {get_args(TlsMode)}, got {tls_mode!r}")
        backend = raw.get("camera_backend", _PROFILE_CAMERA[profile.camera])
        if backend not in get_args(CameraBackend):
            raise ValueError(
                f"camera_backend must be one of {get_args(CameraBackend)}, got {backend!r}"
            )

        listen = defaults.listen
        if "listen" in raw:
            listen = [_listen_entry(item) for item in raw["listen"]]

        power_w = {k: float(v) for k, v in raw.get("power_w", profile.power_w).items()}
        if "PLA" not in power_w:
            raise ValueError("power_w must have a PLA entry (the fallback for other materials)")

        urls = {key: _url(raw, key) for key in ("gateway_url", "slice_agent_url", "service_url")}
        jobs_root = raw.get("jobs_root_allowed")
        if jobs_root is not None and (not isinstance(jobs_root, str) or not jobs_root):
            raise ValueError("jobs_root_allowed must be a non-empty path string")
        if jobs_root is not None and not Path(jobs_root).is_absolute():
            raise ValueError("jobs_root_allowed must be an absolute path")

        ready_root = raw.get("ready_3mf_root")
        if ready_root is not None and (not isinstance(ready_root, str) or not Path(ready_root).is_absolute()):
            raise ValueError("ready_3mf_root must be an absolute path")

        scans_root = raw.get("scans_root")
        if scans_root is not None and (not isinstance(scans_root, str) or not Path(scans_root).is_absolute()):
            raise ValueError("scans_root must be an absolute path")

        models_root = raw.get("models_root")
        if models_root is not None and (not isinstance(models_root, str) or not Path(models_root).is_absolute()):
            raise ValueError("models_root must be an absolute path")

        halfway_message = raw.get("halfway_message", defaults.halfway_message)
        if not isinstance(halfway_message, bool):
            raise ValueError("halfway_message must be true or false")
        ask_fit = raw.get("ask_fit", defaults.ask_fit)
        if not isinstance(ask_fit, bool) and ask_fit != "fits":
            raise ValueError('ask_fit must be true, false or "fits"')
        roles_default = raw.get("roles_default", defaults.roles_default)
        if not isinstance(roles_default, bool):
            raise ValueError("roles_default must be true or false")  # noqa: TRY004 -- a bad config.toml value, as its neighbours
        auto_resume = raw.get("auto_resume", defaults.auto_resume)
        if not isinstance(auto_resume, bool):
            raise ValueError("auto_resume must be true or false")  # noqa: TRY004 -- a bad config.toml value, as its neighbours
        auto_resume_stages = _auto_resume_stages(raw.get("auto_resume_stages", list(defaults.auto_resume_stages)))
        halfway_min_left = raw.get("halfway_min_left", defaults.halfway_min_left)
        if isinstance(halfway_min_left, bool) or not isinstance(halfway_min_left, int) or halfway_min_left < 0:
            raise ValueError("halfway_min_left must be a whole number of minutes, 0 or more")

        remind = {}
        limits = (("dry_remind_days_high", None), ("dry_remind_days_medium", None), ("dry_remind_hour", 23),
                  ("low_stock_g", None))
        for key, top in limits:
            value = raw.get(key, getattr(defaults, key))
            if isinstance(value, bool) or not isinstance(value, int) or value < 0 or (top is not None and value > top):
                limit = "0 to 23" if top is not None else "0 or more"
                raise ValueError(f"{key} must be a whole number, {limit}")
            remind[key] = value

        factors = {}
        for key, top in (("ams_humidity_warn_pct", 100.0), ("effect_warn_factor", 1.0)):
            value = raw.get(key, getattr(defaults, key))
            if isinstance(value, bool) or not isinstance(value, int | float) or not 0 < value <= top:
                raise ValueError(f"{key} must be a number above 0, up to {top:g}")
            factors[key] = float(value)

        ca_file = raw.get("ca_file")
        return cls(
            plate_check=_plate_check(raw.get("plate_check", {})),
            prices=_prices(raw.get("prices", {})),
            printer=printer,
            data_dir=Path(raw.get("data_dir", defaults.data_dir)),
            listen=listen,
            tls_mode=tls_mode,
            ca_file=Path(ca_file) if ca_file else None,
            cert_sha256=raw.get("cert_sha256"),
            notify_url=raw.get("notify_url"),
            camera_backend=backend,
            power_w=power_w,
            heatup_kwh=float(raw.get("heatup_kwh", profile.heatup_kwh)),
            plate_cool_c=float(raw.get("plate_cool_c", defaults.plate_cool_c)),
            drift_warn_g=float(raw.get("drift_warn_g", defaults.drift_warn_g)),
            drift_warn_pct=float(raw.get("drift_warn_pct", defaults.drift_warn_pct)),
            timezone=raw.get("timezone", defaults.timezone),
            timezone_explicit="timezone" in raw,
            jobs_root_allowed=Path(jobs_root) if jobs_root else None,
            models_root=Path(models_root) if models_root else None,
            ready_3mf_root=Path(ready_root) if ready_root else None,
            scans_root=Path(scans_root) if scans_root else None,
            halfway_message=halfway_message,
            ask_fit=ask_fit,
            roles_default=roles_default,
            halfway_min_left=halfway_min_left,
            auto_resume=auto_resume,
            auto_resume_stages=auto_resume_stages,
            **remind,
            **factors,
            **urls,
        )


def _auto_resume_stages(raw: Any) -> tuple[int, ...]:
    """``auto_resume_stages``: stg_cur codes, never one of the owner's pauses or an emergency."""
    if not isinstance(raw, list) or any(isinstance(v, bool) or not isinstance(v, int) for v in raw):
        raise ValueError("auto_resume_stages must be a list of whole numbers (stg_cur codes)")
    never = sorted(set(raw) & NEVER_STAGES)
    if never:
        raise ValueError(
            f"auto_resume_stages must not list {', '.join(map(str, never))}: the owner's own pauses "
            "and the emergencies are never resumed automatically"
        )
    return tuple(raw)


def _plate_check(raw: Any) -> PlateCheckSettings:
    """The ``[plate_check]`` table. Every key is optional, an unknown or odd one is an error."""
    if not isinstance(raw, dict):
        raise ValueError("plate_check must be a table")
    defaults = PlateCheckSettings()
    unknown = set(raw) - set(PlateCheckSettings.__dataclass_fields__)
    if unknown:
        raise ValueError(f"unknown plate_check keys: {', '.join(sorted(unknown))}")
    values: dict[str, Any] = {}
    enabled = raw.get("enabled", defaults.enabled)
    if not isinstance(enabled, bool):
        raise ValueError("plate_check.enabled must be true or false")
    values["enabled"] = enabled
    for key in ("empty_max", "occupied_min", "floor_max", "dark_mean", "gain_min", "gain_max", "timeout_s"):
        value = raw.get(key, getattr(defaults, key))
        if isinstance(value, bool) or not isinstance(value, int | float) or value <= 0:
            raise ValueError(f"plate_check.{key} must be a number above 0")
        values[key] = float(value)
    if values["empty_max"] >= values["occupied_min"]:
        raise ValueError("plate_check.empty_max must be below plate_check.occupied_min")
    if not values["gain_min"] < 1 < values["gain_max"]:
        raise ValueError("plate_check.gain_min must be below 1 and plate_check.gain_max above 1")
    roi = raw.get("roi", defaults.roi)
    points = []
    ok = isinstance(roi, list | tuple) and 3 <= len(roi) <= 16
    for point in roi if ok else ():
        if (not isinstance(point, list | tuple) or len(point) != 2
                or not all(isinstance(v, int | float) and not isinstance(v, bool) and 0 <= v <= 1 for v in point)):
            ok = False
            break
        points.append((float(point[0]), float(point[1])))
    if not ok:
        raise ValueError("plate_check.roi must be 3 to 16 [x, y] points, each from 0 to 1")
    values["roi"] = tuple(points)
    return PlateCheckSettings(**values)


def _prices(raw: Any) -> PricesSettings:
    """The ``[prices]`` table. Every key is optional, an unknown or odd one is an error."""
    if not isinstance(raw, dict):
        raise ValueError("prices must be a table")
    defaults = PricesSettings()
    unknown = set(raw) - set(PricesSettings.__dataclass_fields__)
    if unknown:
        raise ValueError(f"unknown prices keys: {', '.join(sorted(unknown))}")
    enabled = raw.get("enabled", defaults.enabled)
    if not isinstance(enabled, bool):
        raise ValueError("prices.enabled must be true or false")
    ints = {}
    for key, low, high in (("hour", 0, 23), ("max_bytes", 10_000, 10_000_000), ("drop_alert_pct", 0, 90)):
        value = raw.get(key, getattr(defaults, key))
        if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
            raise ValueError(f"prices.{key} must be a whole number, {low} to {high}")
        ints[key] = value
    floats = {}
    # spacing_s is the politeness pause between two shops: never 0.
    for key, low, high in (("spacing_s", 1.0, 600.0), ("timeout_s", 1.0, 120.0)):
        value = raw.get(key, getattr(defaults, key))
        if isinstance(value, bool) or not isinstance(value, int | float) or not low <= value <= high:
            raise ValueError(f"prices.{key} must be a number, {low:g} to {high:g}")
        floats[key] = float(value)
    agent = raw.get("user_agent", defaults.user_agent)
    if (not isinstance(agent, str) or not agent.strip() or len(agent) > 200 or not agent.isprintable()
            or not agent.isascii()):  # an HTTP header value: httpx refuses anything else
        raise ValueError("prices.user_agent must be a printable ASCII string of 1 to 200 characters")
    return PricesSettings(enabled=enabled, user_agent=agent, **ints, **floats)


def _url(raw: dict[str, Any], key: str) -> str | None:
    value = raw.get(key)
    if value is None:
        return None
    if not isinstance(value, str) or not value.startswith(("http://", "https://")):
        raise ValueError(f"{key} must be an http:// or https:// URL")
    return value


def country_timezone(country: str) -> str | None:
    """The country's default timezone, None for a country not in the table."""
    return COUNTRY_TIMEZONES.get(country)


def with_country(settings: Settings, country: str) -> Settings:
    """Settings with the country's default timezone, unless config.toml names one."""
    tz = country_timezone(country)
    if settings.timezone_explicit or tz is None:
        return settings
    return replace(settings, timezone=tz)
