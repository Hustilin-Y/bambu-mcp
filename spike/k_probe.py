"""Stage 2 K spike, part B (docs/k-on-printer-spike.md): read the P2S pressure advance table.

Throwaway, read-only. Publishes exactly one command, ``extrusion_cali_get`` for one nozzle
diameter, then listens. Never sends set, select or delete. Run only on an idle printer, with the
owner's go. Secrets come from an env file (BAMBU_HOST, BAMBU_SERIAL, BAMBU_ACCESS_CODE) and are
never printed. Dumps go to spike/raw/k-<n>.json (git-ignored).

Usage:
    uv run --with paho-mqtt python -I spike/k_probe.py --env spike/.env [--seconds 300] [--nozzle 0.4]
"""

import argparse
import json
import ssl
import time
from pathlib import Path

import paho.mqtt.client as mqtt

HERE = Path(__file__).resolve().parent
RAW = HERE / "raw"


def load_env(path: Path) -> dict[str, str]:
    env = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            k, v = line.split("=", 1)
            env[k.strip()] = v.strip()
    return env


def cali_get(nozzle: str) -> dict:
    # Field names from Studio's PACalibExtruderInfo; an empty filament_id asks for every record.
    return {
        "print": {
            "sequence_id": "0",
            "command": "extrusion_cali_get",
            "filament_id": "",
            "nozzle_diameter": nozzle,
        }
    }


def interesting(data: dict) -> bool:
    body = data.get("print")
    if not isinstance(body, dict):
        return False
    command = str(body.get("command", ""))
    return command.startswith("extrusion_cali") or "cali_version" in body


def tray_summary(body: dict) -> list:
    out = []
    for unit in (body.get("ams") or {}).get("ams") or []:
        for tray in unit.get("tray") or []:
            out.append((unit.get("id"), tray.get("id"), tray.get("cali_idx"), tray.get("k")))
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--env", type=Path, default=HERE / ".env")
    ap.add_argument("--seconds", type=float, default=300)
    ap.add_argument("--nozzle", default="0.4")
    args = ap.parse_args()
    env = load_env(args.env)
    host, serial, code = env["BAMBU_HOST"], env["BAMBU_SERIAL"], env["BAMBU_ACCESS_CODE"]
    RAW.mkdir(exist_ok=True)
    state = {"n": len(list(RAW.glob("k-*.json"))), "last_version": None, "sent": False}

    def on_connect(client, userdata, flags, reason_code, properties):
        print(f"connect: {reason_code}")
        if reason_code.is_failure:
            return
        client.subscribe(f"device/{serial}/report")
        client.subscribe(f"device/{serial}/request")  # the broker may refuse it: that is a result too

    def on_subscribe(client, userdata, mid, reason_codes, properties):
        print(f"subscribe mid={mid}: {[str(c) for c in reason_codes]}")
        if not state["sent"]:
            state["sent"] = True
            client.publish(f"device/{serial}/request", json.dumps(cali_get(args.nozzle)))
            print("sent extrusion_cali_get")

    def on_message(client, userdata, msg):
        try:
            data = json.loads(msg.payload)
        except ValueError:
            print(f"{msg.topic}: non-JSON, {len(msg.payload)} bytes")
            return
        body = data.get("print") if isinstance(data.get("print"), dict) else {}
        version = body.get("cali_version")
        changed = version is not None and version != state["last_version"]
        if changed:
            print(f"cali_version {state['last_version']} -> {version}, trays {tray_summary(body)}")
            state["last_version"] = version
        if not (interesting(data) and (changed or str(body.get("command", "")).startswith("extrusion_cali"))):
            return
        state["n"] += 1
        data["_topic"] = msg.topic.split("/")[-1]
        data["_received_at"] = time.time()
        path = RAW / f"k-{state['n']:04d}.json"
        path.write_text(json.dumps(data, indent=1), encoding="utf-8")
        print(f"{path.name}: topic={data['_topic']} command={body.get('command')}")

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"kprobe-{int(time.time())}")
    client.username_pw_set("bblp", code)
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE  # a LAN probe; the service verifies the chain
    client.tls_set_context(ctx)
    client.on_connect, client.on_subscribe, client.on_message = on_connect, on_subscribe, on_message
    client.connect(host, 8883, keepalive=60)
    client.loop_start()
    try:
        time.sleep(args.seconds)
    finally:
        client.loop_stop()
        client.disconnect()
    print(f"done, dumps in {RAW}")


if __name__ == "__main__":
    main()
