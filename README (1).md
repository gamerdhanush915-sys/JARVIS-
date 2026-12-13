# Jarvis TV Bridge (Android TV, Google TV and Samsung)

A web page can't talk to a TV on your Wi-Fi, so this tiny helper does it for Jarvis.
It must run on the same device where you open Jarvis (your phone via Termux, or your PC).

## Phone setup (Termux)
1. Install **Termux** from F-Droid.
2. In Termux run `pkg install python python-cryptography`, then install your TV's library:
   - Android TV / Google TV: `pip install androidtvremote2`
   - Samsung: `pip install samsungtvws`
3. Copy `jarvis_tv_bridge.py` to your phone's Downloads, then in Termux:
   `termux-setup-storage` and `cp ~/storage/downloads/jarvis_tv_bridge.py ~`
4. Find the TV's IP address: Settings > Network (for example 192.168.1.50).
5. Run `python jarvis_tv_bridge.py 192.168.1.50`. It works out the brand by itself.
   If it guesses wrong, add `--samsung` or `--android` at the end.
   - Android TV: type the code the TV shows (first time only).
   - Samsung: choose **Allow** on the TV when it asks "Allow Jarvis?" (first time only).
6. In Jarvis: Settings > TV control > turn on, then tap **Test TV**.

## Things to say
"Turn the TV volume up", "TV volume down 5", "mute the TV", "turn off the TV", "open YouTube on TV",
"pause the TV", "TV go home", "next channel on TV", "is the TV on".

## Notes
- Samsung: turning the TV **on** by voice needs the TV to answer a wake signal. Turn it on once with
  the remote while the bridge runs so Jarvis learns its address. Some models can't be woken this way.
- Samsung app IDs differ a little between models, so an app may not open on some TVs.
- If Chrome asks to allow local network access, tap Allow.
