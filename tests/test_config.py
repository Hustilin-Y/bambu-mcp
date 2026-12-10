import re
from pathlib import Path

import pytest

from bambu_mcp.config import PlateCheckSettings, PricesSettings, Secrets, Settings


def test_secrets_load_requires_access_code_and_serial(tmp_path):
    env = tmp_path / ".env"
    env.write_text("BAMBU_SERIAL=SER\nBAMBU_HOST=10.0.0.2\n")
    with pytest.raises(ValueError) as exc:
        Secrets.load(env)
    assert "BAMBU_ACCESS_CODE" in str(exc.value)

    env.write_text("BAMBU_ACCESS_CODE=12345678\nBAMBU_HOST=10.0.0.2\n")
    with pytest.raises(ValueError) as exc:
        Secrets.load(env)
    assert "BAMBU_SERIAL" in str(exc.value)
    assert "12345678" not in str(exc.value)


def test_secrets_load_full(tmp_path):
    env = tmp_path / ".env"
    env.write_text(
        "# comment\n"
        "BAMBU_ACCESS_CODE=12345678\n"
        'BAMBU_SERIAL="SER1"\n'
        "BAMBU_HOST=10.0.0.2\n"
        "NOTIFY_TOKEN=ntok\n"
        "CLIENT_TOKEN_PC=tok-pc\n"
        "CLIENT_TOKEN_ASSISTANT=tok-as\n"
    )
    s = Secrets.load(env)
    assert s.access_code == "12345678"
    assert s.serial == "SER1"
    assert s.host == "10.0.0.2"
    assert s.notify_token == "ntok"
    assert s.client_tokens == {"pc": "tok-pc", "assistant": "tok-as"}


def test_secrets_optional_fields(tmp_path):
    env = tmp_path / ".env"
    env.write_text("BAMBU_ACCESS_CODE=1\nBAMBU_SERIAL=S\nBAMBU_HOST=h\n")
    s = Secrets.load(env)
    assert s.notify_token is None
    assert s.client_tokens == {}
    assert s.gateway_key is None
    assert s.slice_agent_token is None


def test_secrets_phase2_tokens(tmp_path):
    env = tmp_path / ".env"
    env.write_text(
        "BAMBU_ACCESS_CODE=1\nBAMBU_SERIAL=S\nBAMBU_HOST=h\n"
        "GATEWAY_KEY=gw-key-1\nSLICE_AGENT_TOKEN=slice-tok-2\n"
    )
    s = Secrets.load(env)
    assert s.gateway_key == "gw-key-1"
    assert s.slice_agent_token == "slice-tok-2"
    assert "gw-key-1" not in repr(s) and "slice-tok-2" not in repr(s)


def test_settings_defaults(tmp_path):
    toml = tmp_path / "config.toml"
    toml.write_text("")
    s = Settings.load(toml)
    assert s.power_w == {"PLA": 200.0}
    assert s.heatup_kwh == 0.05
    assert s.plate_cool_c == 35.0
    assert s.timezone == "Europe/Kyiv"
    assert s.tls_mode == "ca"
    assert s.ca_file is None
    assert s.cert_sha256 is None
    assert s.notify_url is None
    assert s.camera_backend == "pyav"
    assert s.data_dir == Path("data")
    assert ("127.0.0.1", 8765) in s.listen
    assert s.jobs_root_allowed is None
    assert s.gateway_url is None
    assert s.slice_agent_url is None
    assert s.service_url is None


def test_settings_phase2_keys(tmp_path):
    toml = tmp_path / "config.toml"
    root = (tmp_path / "cad" / "out").as_posix()  # absolute on every OS
    toml.write_text(
        f'jobs_root_allowed = "{root}"\n'
        'gateway_url = "http://127.0.0.1:8800"\n'
        'slice_agent_url = "http://192.0.2.10:11436"\n'
        'service_url = "http://192.0.2.10:8765"\n'
    )
    s = Settings.load(toml)
    assert s.jobs_root_allowed == Path(root)
    assert s.gateway_url == "http://127.0.0.1:8800"
    assert s.slice_agent_url == "http://192.0.2.10:11436"
    assert s.service_url == "http://192.0.2.10:8765"


@pytest.mark.parametrize("value", ["cad/out", "./out", "out"])
def test_settings_jobs_root_must_be_absolute(tmp_path, value):
    toml = tmp_path / "config.toml"
    toml.write_text(f'jobs_root_allowed = "{value}"\n')
    with pytest.raises(ValueError, match="jobs_root_allowed must be an absolute path"):
        Settings.load(toml)


def test_settings_overrides(tmp_path):
    toml = tmp_path / "config.toml"
    toml.write_text(
        'data_dir = "/var/lib/bambu"\n'
        'listen = ["127.0.0.1:9000"]\n'
        'tls_mode = "pin"\n'
        'cert_sha256 = "ab"\n'
        'ca_file = "/etc/ca.pem"\n'
        "plate_cool_c = 40\n"
        "[power_w]\nPLA = 180\nPETG = 220.5\n"
    )
    s = Settings.load(toml)
    assert s.data_dir == Path("/var/lib/bambu")
    assert s.listen == [("127.0.0.1", 9000)]
    assert s.tls_mode == "pin"
    assert s.ca_file == Path("/etc/ca.pem")
    assert s.power_w == {"PLA": 180.0, "PETG": 220.5}
    assert s.plate_cool_c == 40.0


@pytest.mark.parametrize(
    "line",
    [
        'tls_mode = "none"',
        'camera_backend = "ffmpeg"',
        "bogus_key = 1",
        'gateway_url = "ftp://x"',
        "slice_agent_url = 5",
        'service_url = ""',
        "jobs_root_allowed = 3",
    ],
)
def test_settings_rejects_bad_values(tmp_path, line):
    toml = tmp_path / "config.toml"
    toml.write_text(line + "\n")
    with pytest.raises(ValueError):
        Settings.load(toml)


def test_example_config_matches_defaults(tmp_path):
    example = Path(__file__).parent.parent / "config.example.toml"
    empty = tmp_path / "empty.toml"
    empty.write_text("")
    assert Settings.load(example) == Settings.load(empty)


def test_example_config_names_every_key():
    """Every key Settings accepts is shown in config.example.toml, set or commented out."""
    text = (Path(__file__).parent.parent / "config.example.toml").read_text(encoding="utf-8")

    def shown(key: str, body: str) -> bool:
        return re.search(rf"^(# )?{key} =", body, re.MULTILINE) is not None

    def table(name: str) -> str:
        match = re.search(rf"^(# )?\[{name}\]\n(.*?)(?=^(# )?\[|\Z)", text, re.MULTILINE | re.DOTALL)
        assert match, f"[{name}] is not in the example"
        return match.group(2)

    tables = {"plate_check": PlateCheckSettings, "prices": PricesSettings, "power_w": None}
    top = set(Settings.__dataclass_fields__) - {"timezone_explicit", *tables}
    assert not [key for key in sorted(top) if not shown(key, text)]
    for name, fields in tables.items():
        body = table(name)
        assert not [key for key in sorted(fields.__dataclass_fields__ if fields else ()) if not shown(key, body)], name


def test_secrets_load_requires_host(tmp_path):
    env = tmp_path / ".env"
    env.write_text("BAMBU_ACCESS_CODE=12345678\nBAMBU_SERIAL=SER\n")
    with pytest.raises(ValueError) as exc:
        Secrets.load(env)
    assert "BAMBU_HOST" in str(exc.value)
    assert "12345678" not in str(exc.value) and "SER" not in str(exc.value).replace("BAMBU_", "")
    env.write_text("BAMBU_ACCESS_CODE=12345678\nBAMBU_SERIAL=SER\nBAMBU_HOST=\n")
    with pytest.raises(ValueError, match="BAMBU_HOST"):
        Secrets.load(env)


def test_settings_power_w_must_have_pla(tmp_path):
    toml = tmp_path / "config.toml"
    toml.write_text("[power_w]\nPETG = 220\n")
    with pytest.raises(ValueError, match="PLA"):
        Settings.load(toml)


def test_country_sets_the_default_timezone_only(tmp_path):
    from bambu_mcp.config import country_timezone, with_country

    empty = tmp_path / "empty.toml"
    empty.write_text("")
    explicit = tmp_path / "tz.toml"
    explicit.write_text('timezone = "Europe/Kyiv"\n')
    assert country_timezone("PL") == "Europe/Warsaw"
    assert country_timezone("UA") == "Europe/Kyiv"
    assert country_timezone("ZZ") is None
    assert with_country(Settings.load(empty), "PL").timezone == "Europe/Warsaw"
    assert with_country(Settings.load(empty), "ZZ").timezone == "Europe/Kyiv"  # unknown: kept
    assert with_country(Settings.load(explicit), "PL").timezone == "Europe/Kyiv"  # the config wins


# -- printer profile ---------------------------------------------------------------


def test_printer_defaults_to_p2s(tmp_path):
    s = Settings.load(tmp_path / "missing.toml")
    assert s.printer == "p2s"
    assert s.profile.name == "p2s"
    assert s.power_w == {"PLA": 200.0}
    assert s.heatup_kwh == 0.05
    assert s.camera_backend == "pyav"


def test_printer_a1_defaults(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text('printer = "a1"\n')
    s = Settings.load(path)
    assert s.profile.model_name == "Bambu Lab A1"
    assert s.camera_backend == "jpeg_6000"


def test_unknown_printer_rejected(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text('printer = "x1c"\n')
    with pytest.raises(ValueError, match="a1, p2s"):
        Settings.load(path)


def test_power_w_config_overrides_profile(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text('printer = "a1"\nheatup_kwh = 0.02\n[power_w]\nPLA = 95.0\n')
    s = Settings.load(path)
    assert s.power_w == {"PLA": 95.0}
    assert s.heatup_kwh == 0.02


def test_camera_backend_config_overrides_profile(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text('printer = "a1"\ncamera_backend = "pyav"\n')
    assert Settings.load(path).camera_backend == "pyav"


def test_app_tokens_loaded(tmp_path):
    env = tmp_path / ".env"
    env.write_text(
        "BAMBU_ACCESS_CODE=a\nBAMBU_SERIAL=s\nBAMBU_HOST=h\nAPP_TOKEN_MINIAPP=t1\nCLIENT_TOKEN_ASSISTANT=t2\nAPP_TOKEN_=x\n"
    )
    s = Secrets.load(env)
    assert s.app_tokens == {"miniapp": "t1"}
    assert s.client_tokens == {"assistant": "t2"}


def test_halfway_settings(tmp_path):
    assert (Settings().halfway_message, Settings().halfway_min_left) == (True, 15)
    toml = tmp_path / "config.toml"
    toml.write_text("halfway_message = false\nhalfway_min_left = 30\n")
    s = Settings.load(toml)
    assert (s.halfway_message, s.halfway_min_left) == (False, 30)
    for bad in ('halfway_message = "yes"\n', "halfway_min_left = -1\n", "halfway_min_left = true\n"):
        toml.write_text(bad)
        with pytest.raises(ValueError):
            Settings.load(toml)


def test_ready_3mf_root(tmp_path):
    toml = tmp_path / "config.toml"
    assert Settings.load(toml if toml.exists() else _empty(tmp_path)).ready_3mf_root is None
    root = (tmp_path / "prints").as_posix()
    toml.write_text(f'ready_3mf_root = "{root}"\n')
    assert Settings.load(toml).ready_3mf_root == Path(root)
    toml.write_text('ready_3mf_root = "prints"\n')
    with pytest.raises(ValueError, match="ready_3mf_root must be an absolute path"):
        Settings.load(toml)


def test_scans_root(tmp_path):
    toml = tmp_path / "config.toml"
    assert Settings.load(_empty(tmp_path)).scans_root is None
    root = (tmp_path / "scans").as_posix()
    toml.write_text(f'scans_root = "{root}"\n')
    assert Settings.load(toml).scans_root == Path(root)
    toml.write_text('scans_root = "scans"\n')
    with pytest.raises(ValueError, match="scans_root must be an absolute path"):
        Settings.load(toml)


def _empty(tmp_path):
    path = tmp_path / "empty.toml"
    path.write_text("")
    return path


def test_material_warning_settings(tmp_path):
    s = Settings()
    assert (s.ams_humidity_warn_pct, s.effect_warn_factor) == (40.0, 0.85)
    toml = tmp_path / "config.toml"
    toml.write_text("ams_humidity_warn_pct = 55\neffect_warn_factor = 0.7\n")
    s = Settings.load(toml)
    assert (s.ams_humidity_warn_pct, s.effect_warn_factor) == (55.0, 0.7)
    for bad in ("ams_humidity_warn_pct = 0", "ams_humidity_warn_pct = 101", "effect_warn_factor = 1.5",
                "effect_warn_factor = true", 'effect_warn_factor = "0.8"'):
        toml.write_text(bad + "\n")
        with pytest.raises(ValueError):
            Settings.load(toml)


def test_drying_reminder_settings(tmp_path):
    s = Settings()
    assert (s.dry_remind_days_high, s.dry_remind_days_medium, s.dry_remind_hour) == (7, 21, 10)
    toml = tmp_path / "config.toml"
    toml.write_text("dry_remind_days_high = 5\ndry_remind_days_medium = 14\ndry_remind_hour = 9\n")
    s = Settings.load(toml)
    assert (s.dry_remind_days_high, s.dry_remind_days_medium, s.dry_remind_hour) == (5, 14, 9)
    for bad in ("dry_remind_days_high = -1", "dry_remind_days_medium = 1.5", "dry_remind_hour = 24",
                "dry_remind_hour = true", 'dry_remind_days_high = "7"'):
        toml.write_text(bad + "\n")
        with pytest.raises(ValueError):
            Settings.load(toml)


def test_ask_fit_setting(tmp_path):
    assert Settings().ask_fit == "fits"
    toml = tmp_path / "config.toml"
    toml.write_text("ask_fit = true\n")
    assert Settings.load(toml).ask_fit is True
    toml.write_text('ask_fit = "yes"\n')
    with pytest.raises(ValueError, match="ask_fit"):
        Settings.load(toml)


def test_low_stock_setting(tmp_path):
    assert Settings().low_stock_g == 150
    toml = tmp_path / "config.toml"
    toml.write_text("low_stock_g = 0\n")
    assert Settings.load(toml).low_stock_g == 0
    for bad in ("low_stock_g = -1", "low_stock_g = 1.5", "low_stock_g = true", 'low_stock_g = "150"'):
        toml.write_text(bad + "\n")
        with pytest.raises(ValueError):
            Settings.load(toml)


def test_plate_check_defaults(tmp_path):
    from bambu_mcp.plate_check import DEFAULT_ROI, PlateCheckSettings

    settings = Settings.load(tmp_path / "missing.toml")
    assert settings.plate_check == PlateCheckSettings()
    assert settings.plate_check.roi == DEFAULT_ROI
    assert (settings.plate_check.empty_max, settings.plate_check.occupied_min) == (12.0, 25.0)


def test_plate_check_overrides(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text(
        "[plate_check]\nenabled = false\nempty_max = 8\noccupied_min = 30.5\ntimeout_s = 5\n"
        "roi = [[0.1, 0.1], [0.9, 0.1], [0.9, 0.9]]\n"
    )
    pc = Settings.load(path).plate_check
    assert pc.enabled is False and pc.empty_max == 8.0 and pc.occupied_min == 30.5 and pc.timeout_s == 5.0
    assert pc.roi == ((0.1, 0.1), (0.9, 0.1), (0.9, 0.9))


@pytest.mark.parametrize(
    ("body", "key"),
    [
        ("empty_max = 30\noccupied_min = 20", "empty_max"),
        ("gain_min = 1.2", "gain_min"),
        ("dark_mean = -1", "dark_mean"),
        ("roi = [[0.1, 0.1], [1.5, 0.1], [0.9, 0.9]]", "roi"),
        ("roi = [[0.1, 0.1], [0.9, 0.1]]", "roi"),
        ("enabled = 1", "enabled"),
        ("colour = 3", "colour"),
    ],
)
def test_plate_check_rejects_bad_values(tmp_path, body, key):
    path = tmp_path / "config.toml"
    path.write_text(f"[plate_check]\n{body}\n")
    with pytest.raises(ValueError, match=key):
        Settings.load(path)


def test_prices_defaults(tmp_path):
    from bambu_mcp.prices.settings import DEFAULT_USER_AGENT, PricesSettings

    prices = Settings.load(tmp_path / "missing.toml").prices
    assert prices == PricesSettings()
    assert (prices.enabled, prices.hour, prices.spacing_s, prices.timeout_s) == (True, 9, 5.0, 20.0)
    assert (prices.max_bytes, prices.drop_alert_pct, prices.user_agent) == (3_000_000, 0, DEFAULT_USER_AGENT)


def test_prices_overrides(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text(
        '[prices]\nenabled = false\nhour = 7\nspacing_s = 2\ntimeout_s = 30.5\nmax_bytes = 1000000\n'
        'drop_alert_pct = 10\nuser_agent = "probe/1.0"\n'
    )
    p = Settings.load(path).prices
    assert (p.enabled, p.hour, p.spacing_s, p.timeout_s, p.max_bytes, p.drop_alert_pct, p.user_agent) == (
        False, 7, 2.0, 30.5, 1_000_000, 10, "probe/1.0")


@pytest.mark.parametrize(
    ("body", "key"),
    [
        ("hour = 24", "hour"),
        ("hour = -1", "hour"),
        ("hour = 9.5", "hour"),
        ("enabled = 1", "enabled"),
        ("spacing_s = -1", "spacing_s"),
        ("spacing_s = 0", "spacing_s"),
        ('user_agent = "цены/1.0"', "user_agent"),
        ("timeout_s = 0", "timeout_s"),
        ("timeout_s = true", "timeout_s"),
        ("max_bytes = 10", "max_bytes"),
        ("max_bytes = 10000001", "max_bytes"),  # the 200 MB service budget
        ("drop_alert_pct = 95", "drop_alert_pct"),
        ("drop_alert_pct = -5", "drop_alert_pct"),
        ('user_agent = ""', "user_agent"),
        ('user_agent = "a\\tb"', "user_agent"),
        ("cookie = 1", "cookie"),
    ],
)
def test_prices_rejects_bad_values(tmp_path, body, key):
    path = tmp_path / "config.toml"
    path.write_text(f"[prices]\n{body}\n", encoding="utf-8")
    with pytest.raises(ValueError, match=key):
        Settings.load(path)


def test_prices_must_be_a_table(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text("prices = 1\n")
    with pytest.raises(ValueError, match="prices"):
        Settings.load(path)


def test_roles_default_setting(tmp_path):
    assert Settings().roles_default is False
    toml = tmp_path / "config.toml"
    toml.write_text("")
    assert Settings.load(toml).roles_default is False
    toml.write_text("roles_default = true\n")
    assert Settings.load(toml).roles_default is True
    toml.write_text("roles_default = false\n")
    assert Settings.load(toml).roles_default is False
    toml.write_text('roles_default = "yes"\n')
    with pytest.raises(ValueError, match="roles_default"):
        Settings.load(toml)


@pytest.mark.parametrize("entry, parsed", [
    ("[::1]:8765", ("::1", 8765)),
    ("[fd00::10]:9000", ("fd00::10", 9000)),
    ("::1:8765", ("::1", 8765)),
    ("192.0.2.10:8765", ("192.0.2.10", 8765)),
])
def test_listen_ipv6_in_brackets(tmp_path, entry, parsed):
    toml = tmp_path / "config.toml"
    toml.write_text(f'listen = ["{entry}"]\n')
    assert Settings.load(toml).listen == [parsed]


@pytest.mark.parametrize("entry", ["0.0.0.0:8765", "[::]:8765", ":::8765", "[0:0::0]:8765"])
def test_listen_refuses_wildcard_addresses(tmp_path, entry):
    """The Host allowlist is built from the listen addresses: a wildcard would refuse every client."""
    toml = tmp_path / "config.toml"
    toml.write_text(f'listen = ["{entry}"]\n')
    with pytest.raises(ValueError, match="real LAN address"):
        Settings.load(toml)


@pytest.mark.parametrize("entry", ["[::1:8765", "[::1]8765", "[]:8765", "[::1]:", "host:http"])
def test_listen_refuses_malformed_entries(tmp_path, entry):
    toml = tmp_path / "config.toml"
    toml.write_text(f'listen = ["{entry}"]\n')
    with pytest.raises(ValueError, match="listen entries"):
        Settings.load(toml)


# -- auto resume (owner 2026-12-10) ------------------------------------------------------


def test_auto_resume_defaults(tmp_path):
    s = Settings.load(tmp_path / "missing.toml")
    assert s.auto_resume is True
    assert s.auto_resume_stages == ()


def test_auto_resume_from_toml(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text("auto_resume = false\nauto_resume_stages = [0, 99]\n", encoding="utf-8")
    s = Settings.load(path)
    assert s.auto_resume is False
    assert s.auto_resume_stages == (0, 99)


@pytest.mark.parametrize(
    "line",
    [
        'auto_resume = "yes"',
        "auto_resume_stages = 0",
        'auto_resume_stages = ["0"]',
        "auto_resume_stages = [true]",
        "auto_resume_stages = [16]",  # the owner's own pause
        "auto_resume_stages = [30]",  # a pause from the owner's G-code
        "auto_resume_stages = [6]",  # filament runout: an emergency
        "auto_resume_stages = [35]",  # nozzle clog: an emergency
    ],
)
def test_auto_resume_bad_values(tmp_path, line):
    path = tmp_path / "config.toml"
    path.write_text(line + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="auto_resume"):
        Settings.load(path)
