#!/usr/bin/env python3
"""
Jarvis TV Bridge - lets Jarvis control an Android TV / Google TV.

Run it on the SAME device where you open Jarvis (for example in Termux on your phone):
    python jarvis_tv_bridge.py 192.168.1.50        # replace with your TV's IP address

First run only: the TV shows a pairing code. Type it here and press Enter.
Then in Jarvis open Settings -> TV control, turn it on and tap "Test TV".
"""
import asyncio
import json
import os
import sys

try:
    from androidtvremote2 import AndroidTVRemote, CannotConnect, ConnectionClosed, InvalidAuth
except ImportError:
    sys.exit("Missing library. Run:  pip install androidtvremote2")

HOST = (sys.argv[1] if len(sys.argv) > 1 else os.environ.get("TV_IP", "")).strip()
PORT = int(os.environ.get("BRIDGE_PORT", "8765"))
ALLOWED_ORIGIN = os.environ.get("JARVIS_ORIGIN", "https://gamerdhanush915-sys.github.io")
STATE_DIR = os.path.expanduser("~/.jarvis_tv")
CERT = os.path.join(STATE_DIR, "cert.pem")
KEY = os.path.join(STATE_DIR, "key.pem")

KEYS = {
    "POWER", "HOME", "BACK", "DPAD_UP", "DPAD_DOWN", "DPAD_LEFT", "DPAD_RIGHT", "DPAD_CENTER",
    "VOLUME_UP", "VOLUME_DOWN", "VOLUME_MUTE", "CHANNEL_UP", "CHANNEL_DOWN",
    "MEDIA_PLAY", "MEDIA_PAUSE", "MEDIA_PLAY_PAUSE", "MEDIA_STOP", "MEDIA_NEXT",
    "MEDIA_PREVIOUS", "MEDIA_REWIND", "MEDIA_FAST_FORWARD", "MENU",
}
APPS = {
    "youtube": "https://www.youtube.com",
    "netflix": "https://www.netflix.com/title",
    "prime video": "https://app.primevideo.com",
    "hotstar": "https://www.hotstar.com",
    "disney": "https://www.disneyplus.com",
    "spotify": "spotify://",
    "jiocinema": "market://launch?id=com.jio.media.ondemand",
    "sonyliv": "market://launch?id=com.sonyliv",
    "zee5": "market://launch?id=com.graymatrix.did",
    "chrome": "market://launch?id=com.android.chrome",
    "play store": "market://launch?id=com.android.vending",
}
ALIASES = {
    "you tube": "youtube", "amazon prime": "prime video", "amazon prime video": "prime video",
    "prime": "prime video", "hot star": "hotstar", "disney plus": "disney", "disney hotstar": "hotstar",
    "disney+": "disney", "sony liv": "sonyliv", "jio cinema": "jiocinema", "google play": "play store",
    "google chrome": "chrome", "browser": "chrome",
}
remote = None


class BadRequest(Exception):
    pass


def press(key):
    for candidate in (key, "KEYCODE_" + key):
        try:
            remote.send_key_command(candidate)
            return
        except (KeyError, ValueError):
            continue
    raise BadRequest("The TV doesn't know the key " + key)


async def connect():
    os.makedirs(STATE_DIR, exist_ok=True)
    r = AndroidTVRemote("Jarvis", CERT, KEY, HOST)
    await r.async_generate_cert_if_missing()
    while True:
        try:
            await r.async_connect()
            break
        except InvalidAuth:
            print("Pairing needed. Look at your TV for a code.")
            await r.async_start_pairing()
            while True:
                code = await asyncio.get_running_loop().run_in_executor(
                    None, input, "Enter the code shown on your TV: ")
                try:
                    await r.async_finish_pairing(code.strip())
                    break
                except InvalidAuth:
                    print("That code was wrong. Try again.")
                except ConnectionClosed:
                    print("Pairing was interrupted. Restarting it...")
                    await r.async_start_pairing()
        except CannotConnect:
            print("Can't reach the TV. Is it on, and on the same Wi-Fi? Retrying in 5 s...")
            await asyncio.sleep(5)
    r.keep_reconnecting()
    return r


async def do_status(_):
    info = getattr(remote, "device_info", None) or {}
    return {"ok": True, "tv": HOST, "model": info.get("model", ""), "on": remote.is_on,
            "app": remote.current_app, "volume": getattr(remote, "volume_info", None)}


async def do_key(body):
    key = str(body.get("key", "")).upper().replace("KEYCODE_", "")
    if key not in KEYS:
        raise BadRequest("Key not allowed: " + key)
    for _ in range(max(1, min(int(body.get("times", 1)), 20))):
        press(key)
        await asyncio.sleep(0.12)
    return {"ok": True}


async def do_power(body):
    want = bool(body.get("on"))
    now = remote.is_on
    if now is None or now != want:
        press("POWER")
        return {"ok": True, "on": want, "changed": True}
    return {"ok": True, "on": want, "changed": False}


async def do_app(body):
    name = str(body.get("name", "")).lower().strip()
    name = ALIASES.get(name, name)
    link = APPS.get(name)
    if not link and "." in name and " " not in name:
        link = "market://launch?id=" + name
    if not link:
        raise BadRequest("I don't know the app '%s'. Known: %s" % (name, ", ".join(sorted(APPS))))
    remote.send_launch_app_command(link)
    return {"ok": True}


ROUTES = {("GET", "/status"): do_status, ("POST", "/key"): do_key,
          ("POST", "/power"): do_power, ("POST", "/app"): do_app}


def origin_ok(origin):
    return (not origin or origin == ALLOWED_ORIGIN
            or origin.startswith("http://localhost") or origin.startswith("http://127.0.0.1"))


async def http(reader, writer):
    status, payload, origin = 500, {"ok": False, "error": "Bridge error"}, ""
    try:
        head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 10)
        lines = head.decode("latin-1").split("\r\n")
        method, path = lines[0].split(" ")[:2]
        path = path.split("?")[0]
        hdr = {}
        for ln in lines[1:]:
            if ":" in ln:
                k, v = ln.split(":", 1)
                hdr[k.strip().lower()] = v.strip()
        origin = hdr.get("origin", "")
        n = int(hdr.get("content-length") or 0)
        raw = await asyncio.wait_for(reader.readexactly(min(n, 65536)), 10) if n else b""
        if not origin_ok(origin):
            status, payload = 403, {"ok": False, "error": "Origin not allowed"}
        elif method == "OPTIONS":
            status, payload = 204, None
        elif (method, path) in ROUTES:
            try:
                status, payload = 200, await ROUTES[(method, path)](json.loads(raw or b"{}"))
            except BadRequest as e:
                status, payload = 400, {"ok": False, "error": str(e)}
            except (ConnectionClosed, AttributeError):
                status, payload = 503, {"ok": False, "error": "The TV connection dropped. Reconnecting..."}
        else:
            status, payload = 404, {"ok": False, "error": "Not found"}
    except Exception as e:  # keep the bridge alive whatever happens
        status, payload = 500, {"ok": False, "error": "Bridge error: %s" % type(e).__name__}
    data = b"" if payload is None else json.dumps(payload).encode()
    head = ["HTTP/1.1 %d %s" % (status, "OK" if status < 400 else "Error"),
            "Content-Type: application/json", "Content-Length: %d" % len(data),
            "Access-Control-Allow-Methods: GET, POST, OPTIONS",
            "Access-Control-Allow-Headers: content-type",
            "Access-Control-Allow-Private-Network: true", "Vary: Origin", "Connection: close"]
    if origin and origin_ok(origin):
        head.append("Access-Control-Allow-Origin: " + origin)
    writer.write(("\r\n".join(head) + "\r\n\r\n").encode() + data)
    try:
        await writer.drain()
    finally:
        writer.close()


async def main():
    global remote
    if not HOST:
        sys.exit("Usage: python jarvis_tv_bridge.py <TV_IP_ADDRESS>")
    print("Connecting to the TV at %s ..." % HOST)
    remote = await connect()
    server = await asyncio.start_server(http, "127.0.0.1", PORT)
    print("Ready. Jarvis can now control your TV (bridge on http://127.0.0.1:%d)." % PORT)
    print("Keep this window open. Press Ctrl+C to stop.")
    async with server:
        await server.serve_forever()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
