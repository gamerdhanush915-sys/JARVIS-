#!/usr/bin/env python3
"""
Jarvis TV Bridge - lets Jarvis control an Android TV / Google TV or a Samsung (Tizen) TV.

Run it on the SAME device where you open Jarvis (for example in Termux on your phone):
    python jarvis_tv_bridge.py 192.168.1.50            # finds out the brand by itself
    python jarvis_tv_bridge.py 192.168.1.50 --samsung  # force Samsung
    python jarvis_tv_bridge.py 192.168.1.50 --android  # force Android TV / Google TV

Install what you need:
    Android TV / Google TV:  pip install androidtvremote2
    Samsung:                 pip install samsungtvws

First run only:
    Android TV: the TV shows a code. Type it here and press Enter.
    Samsung:    the TV asks "Allow Jarvis?". Choose Allow with the TV remote.
Then in Jarvis open Settings -> TV control, turn it on and tap "Test TV".
"""
import asyncio
import json
import os
import socket
import sys
import time
import urllib.request

ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
HOST = (ARGS[0] if ARGS else os.environ.get("TV_IP", "")).strip()
BRAND = ("samsung" if "--samsung" in sys.argv else "android" if "--android" in sys.argv
         else os.environ.get("TV_BRAND", "")).lower()
PORT = int(os.environ.get("BRIDGE_PORT", "8765"))
REST_PORT = int(os.environ.get("SAMSUNG_REST_PORT", "8001"))
WAKE_WAIT = float(os.environ.get("WAKE_WAIT", "12"))
ALLOWED_ORIGIN = os.environ.get("JARVIS_ORIGIN", "https://gamerdhanush915-sys.github.io")
STATE_DIR = os.path.expanduser("~/.jarvis_tv")
CERT = os.path.join(STATE_DIR, "cert.pem")
KEY = os.path.join(STATE_DIR, "key.pem")
TOKEN = os.path.join(STATE_DIR, "samsung_token.txt")
MAC_FILE = os.path.join(STATE_DIR, "samsung_mac.txt")

KEYS = {
    "POWER", "HOME", "BACK", "DPAD_UP", "DPAD_DOWN", "DPAD_LEFT", "DPAD_RIGHT", "DPAD_CENTER",
    "VOLUME_UP", "VOLUME_DOWN", "VOLUME_MUTE", "CHANNEL_UP", "CHANNEL_DOWN",
    "MEDIA_PLAY", "MEDIA_PAUSE", "MEDIA_PLAY_PAUSE", "MEDIA_STOP", "MEDIA_NEXT",
    "MEDIA_PREVIOUS", "MEDIA_REWIND", "MEDIA_FAST_FORWARD", "MENU",
}
ALIASES = {
    "you tube": "youtube", "amazon prime": "prime video", "amazon prime video": "prime video",
    "prime": "prime video", "hot star": "hotstar", "disney plus": "disney", "disney hotstar": "hotstar",
    "disney+": "disney", "sony liv": "sonyliv", "jio cinema": "jiocinema", "google play": "play store",
    "google chrome": "chrome", "browser": "chrome", "apple tv": "apple tv", "tv plus": "samsung tv plus",
}


class BadRequest(Exception):
    pass


class Dropped(Exception):
    pass


# ---------------------------------------------------------------- Android TV / Google TV
ANDROID_APPS = {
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


class AndroidBackend:
    label = "Android TV / Google TV"

    def __init__(self):
        self.remote = None

    async def connect(self):
        try:
            from androidtvremote2 import AndroidTVRemote, CannotConnect, ConnectionClosed, InvalidAuth
        except ImportError:
            sys.exit("Missing library. Run:  pip install androidtvremote2")
        self.ConnectionClosed = ConnectionClosed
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
        self.remote = r

    def _press(self, key):
        for candidate in (key, "KEYCODE_" + key):
            try:
                self.remote.send_key_command(candidate)
                return
            except (KeyError, ValueError):
                continue
            except self.ConnectionClosed:
                raise Dropped()
        raise BadRequest("The TV doesn't know the key " + key)

    async def status(self):
        info = getattr(self.remote, "device_info", None) or {}
        return {"ok": True, "tv": HOST, "brand": "android", "model": info.get("model", ""),
                "on": self.remote.is_on, "app": self.remote.current_app,
                "volume": getattr(self.remote, "volume_info", None)}

    async def key(self, key, times):
        for _ in range(times):
            self._press(key)
            await asyncio.sleep(0.12)

    async def power(self, want):
        now = self.remote.is_on
        if now is None or now != want:
            self._press("POWER")
            return True
        return False

    async def app(self, name):
        link = ANDROID_APPS.get(name)
        if not link and "." in name and " " not in name:
            link = "market://launch?id=" + name
        if not link:
            raise BadRequest("I don't know the app '%s'. Known: %s" % (name, ", ".join(sorted(ANDROID_APPS))))
        try:
            self.remote.send_launch_app_command(link)
        except self.ConnectionClosed:
            raise Dropped()


# ---------------------------------------------------------------- Samsung (Tizen)
SAMSUNG_KEYS = {
    "POWER": "KEY_POWER", "HOME": "KEY_HOME", "BACK": "KEY_RETURN", "MENU": "KEY_MENU",
    "DPAD_UP": "KEY_UP", "DPAD_DOWN": "KEY_DOWN", "DPAD_LEFT": "KEY_LEFT", "DPAD_RIGHT": "KEY_RIGHT",
    "DPAD_CENTER": "KEY_ENTER", "VOLUME_UP": "KEY_VOLUP", "VOLUME_DOWN": "KEY_VOLDOWN",
    "VOLUME_MUTE": "KEY_MUTE", "CHANNEL_UP": "KEY_CHUP", "CHANNEL_DOWN": "KEY_CHDOWN",
    "MEDIA_PLAY": "KEY_PLAY", "MEDIA_PAUSE": "KEY_PAUSE", "MEDIA_PLAY_PAUSE": "KEY_PLAY",
    "MEDIA_STOP": "KEY_STOP", "MEDIA_NEXT": "KEY_FF", "MEDIA_PREVIOUS": "KEY_REWIND",
    "MEDIA_REWIND": "KEY_REWIND", "MEDIA_FAST_FORWARD": "KEY_FF",
}
# App ids can differ a little between TV models and years.
SAMSUNG_APPS = {
    "youtube": "111299001912",
    "netflix": "3201907018807",
    "prime video": "3201512006785",
    "disney": "3201901017640",
    "hotstar": "3201901017640",
    "spotify": "3201606009684",
    "apple tv": "3201807016597",
}


def samsung_info():
    try:
        with urllib.request.urlopen("http://%s:%d/api/v2/" % (HOST, REST_PORT), timeout=3) as r:
            return json.loads(r.read().decode())
    except Exception:
        return None


def wake_on_lan(mac):
    m = mac.replace(":", "").replace("-", "").strip()
    if len(m) != 12:
        raise BadRequest("The saved TV address looks wrong.")
    packet = bytes.fromhex("FF" * 6 + m * 16)
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    try:
        s.sendto(packet, ("255.255.255.255", 9))
    finally:
        s.close()


class SamsungBackend:
    label = "Samsung TV"

    def __init__(self):
        self.tv = None

    def _tv(self):
        if self.tv is None:
            try:
                from samsungtvws import SamsungTVWS
            except ImportError:
                sys.exit("Missing library. Run:  pip install samsungtvws")
            os.makedirs(STATE_DIR, exist_ok=True)
            self.tv = SamsungTVWS(host=HOST, port=8002, token_file=TOKEN, name="Jarvis", timeout=60)
        return self.tv

    def _drop(self):
        try:
            if self.tv is not None:
                self.tv.close()
        except Exception:
            pass
        self.tv = None

    def _open(self):
        tv = self._tv()
        if hasattr(tv, "open"):
            tv.open()

    async def connect(self):
        print("Connecting to the Samsung TV. If it asks \"Allow Jarvis?\", choose Allow with the TV remote.")
        loop = asyncio.get_running_loop()
        while True:
            try:
                await loop.run_in_executor(None, self._open)
                break
            except SystemExit:
                raise
            except Exception as e:
                print("Can't reach the TV (%s). Is it on, and on the same Wi-Fi? Retrying in 5 s..." % type(e).__name__)
                self._drop()
                await asyncio.sleep(5)
        await self.status()

    async def _run(self, fn):
        loop = asyncio.get_running_loop()
        for attempt in (1, 2):
            try:
                return await loop.run_in_executor(None, lambda: fn(self._tv()))
            except SystemExit:
                raise
            except BadRequest:
                raise
            except Exception:
                self._drop()
                if attempt == 2:
                    raise Dropped()

    async def status(self):
        info = await asyncio.get_running_loop().run_in_executor(None, samsung_info)
        dev = (info or {}).get("device", {}) if isinstance(info, dict) else {}
        mac = dev.get("wifiMac")
        if mac:
            try:
                os.makedirs(STATE_DIR, exist_ok=True)
                open(MAC_FILE, "w").write(mac)
            except OSError:
                pass
        on = bool(info) and str(dev.get("PowerState", "on")).lower() == "on"
        return {"ok": True, "tv": HOST, "brand": "samsung", "model": dev.get("modelName") or dev.get("name", ""),
                "on": on, "app": None, "volume": None}

    async def key(self, key, times):
        code = SAMSUNG_KEYS.get(key)
        if not code:
            raise BadRequest("This TV can't do " + key)

        def go(tv):
            for _ in range(times):
                tv.send_key(code)
                time.sleep(0.15)
        await self._run(go)

    async def power(self, want):
        st = await self.status()
        if st["on"] == want:
            return False
        if not want:
            await self.key("POWER", 1)
            return True
        mac = os.environ.get("TV_MAC", "")
        if not mac and os.path.exists(MAC_FILE):
            mac = open(MAC_FILE).read().strip()
        if not mac:
            raise BadRequest("I can't wake this TV yet. Turn it on once with the remote while the bridge is running, so I can learn its address.")
        wake_on_lan(mac)
        end = time.time() + WAKE_WAIT
        while time.time() < end:
            await asyncio.sleep(1)
            if (await self.status())["on"]:
                return True
        raise BadRequest("I sent the wake signal, but the TV hasn't answered yet.")

    async def app(self, name):
        app_id = SAMSUNG_APPS.get(name) or (name if name.isdigit() else None)
        if not app_id:
            raise BadRequest("I don't know the app '%s'. Known: %s" % (name, ", ".join(sorted(SAMSUNG_APPS))))
        await self._run(lambda tv: tv.run_app(app_id))


# ---------------------------------------------------------------- tiny HTTP server for Jarvis
backend = None


async def do_status(_):
    return await backend.status()


async def do_key(body):
    key = str(body.get("key", "")).upper().replace("KEYCODE_", "")
    if key not in KEYS:
        raise BadRequest("Key not allowed: " + key)
    await backend.key(key, max(1, min(int(body.get("times", 1)), 20)))
    return {"ok": True}


async def do_power(body):
    want = bool(body.get("on"))
    changed = await backend.power(want)
    return {"ok": True, "on": want, "changed": bool(changed)}


async def do_app(body):
    name = str(body.get("name", "")).lower().strip()
    await backend.app(ALIASES.get(name, name))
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
            except (Dropped, AttributeError):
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
    global backend
    if not HOST:
        sys.exit("Usage: python jarvis_tv_bridge.py <TV_IP_ADDRESS> [--samsung|--android]")
    brand = BRAND
    if not brand:
        info = await asyncio.get_running_loop().run_in_executor(None, samsung_info)
        brand = "samsung" if isinstance(info, dict) and "device" in info else "android"
    backend = SamsungBackend() if brand == "samsung" else AndroidBackend()
    print("Connecting to your %s at %s ..." % (backend.label, HOST))
    await backend.connect()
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
