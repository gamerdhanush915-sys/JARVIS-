# Jarvis TV Bridge (Android TV / Google TV)

A web page can't talk to a TV on your Wi-Fi, so this tiny helper does it for Jarvis.
It must run on the same device where you open Jarvis (your phone via Termux, or your PC).

## Phone setup (Termux)
1. Install **Termux** from F-Droid.
2. In Termux:  `pkg install python python-cryptography`  then  `pip install androidtvremote2`
3. Copy this file to your phone's Downloads, then in Termux:
   `termux-setup-storage` and `cp ~/storage/downloads/jarvis_tv_bridge.py ~`
4. On the TV: Settings > Network shows its IP address (for example 192.168.1.50).
5. Run `python jarvis_tv_bridge.py 192.168.1.50` and type the code shown on the TV (first time only).
6. In Jarvis: Settings > TV control > turn on, then tap **Test TV**.

## Things to say
"Turn the TV volume up", "TV volume down 5", "mute the TV", "turn off the TV", "open YouTube on TV",
"pause the TV", "TV go home", "next channel on TV", "is the TV on".
If Chrome asks to allow local network access, tap Allow.
