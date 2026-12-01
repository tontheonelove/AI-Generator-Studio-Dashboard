import json
import os
import threading
import requests

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SETTINGS_PATH = os.path.join(BASE_DIR, "comfy_settings.json")
CONFIG_PATH = os.path.join(BASE_DIR, "config.json")
_lock = threading.Lock()


def _default_input_dir():
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            return json.load(f).get("comfyui_input_dir", os.path.join(BASE_DIR, "inputs"))
    except Exception:
        return os.path.join(BASE_DIR, "inputs")


def _defaults():
    return {
        "active_id": "local",
        "profiles": [
            {
                "id": "local", "name": "Local ComfyUI", "mode": "local",
                "host": "127.0.0.1", "port": 8188,
                "input_dir": _default_input_dir(), "api_key": "",
            },
            {
                "id": "runpod", "name": "RunPod", "mode": "runpod",
                "url": "https://YOUR-POD-8188.proxy.runpod.net", "api_key": "",
            },
        ],
    }


def _write(data):
    with open(SETTINGS_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def load_settings():
    with _lock:
        if os.path.exists(SETTINGS_PATH):
            try:
                with open(SETTINGS_PATH, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, dict) and data.get("profiles"):
                    return data
            except Exception as e:
                print(f"[Settings] ⚠️ parse error: {e}")
        data = _defaults()
        _write(data)
        return data


def save_settings(data):
    with _lock:
        _write(data)
    return data


def get_profile(pid=None):
    data = load_settings()
    pid = pid or data.get("active_id")
    for p in data["profiles"]:
        if p["id"] == pid:
            return p
    return data["profiles"][0]


def build_connection(p):
    mode = p.get("mode", "local")
    headers = {}
    key = (p.get("api_key") or "").strip()
    if key:
        headers["Authorization"] = f"Bearer {key}"

    if mode == "runpod":
        url = (p.get("url") or "").strip().rstrip("/")
        if not url.startswith(("http://", "https://")):
            url = "https://" + url
        http = url
        ws = url.replace("https://", "wss://", 1).replace("http://", "ws://", 1)
        input_dir = None
    else:
        host = p.get("host", "127.0.0.1")
        port = int(p.get("port", 8188))
        http = f"http://{host}:{port}"
        ws = f"ws://{host}:{port}"
        input_dir = p.get("input_dir") or _default_input_dir()

    return {
        "id": p["id"], "name": p.get("name", p["id"]), "mode": mode,
        "http": http, "ws": ws, "headers": headers, "input_dir": input_dir,
    }


def get_active_connection():
    return build_connection(get_profile())


def test_connection(p, timeout=8):
    conn = build_connection(p)
    try:
        r = requests.get(conn["http"] + "/system_stats", headers=conn["headers"], timeout=timeout)
        r.raise_for_status()
        info = r.json()
        dev = (info.get("devices") or [{}])[0]
        return {
            "ok": True, "message": "Connected",
            "name": conn["name"], "mode": conn["mode"],
            "device": dev.get("name", ""), "vram_total": dev.get("vram_total", 0),
        }
    except Exception as e:
        return {"ok": False, "message": str(e), "name": conn["name"], "mode": conn["mode"]}