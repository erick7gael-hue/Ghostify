<p align="center"><img src="assets/ghostify.png" width="120" alt="Ghostify icon"></p>

<h1 align="center">Ghostify</h1>

<p align="center">Set your iPhone's location to anywhere in the world from your Windows PC, over USB or Wi-Fi.</p>

<p align="center"><a href="https://github.com/erick7gael-hue/ghostify/releases/latest/download/Ghostify.exe"><b>⬇ Download Ghostify.exe</b></a></p>

---

## What it does

Ghostify uses the iPhone's built-in developer location simulation to set a location of your choice on **your own iPhone**. Apps on the phone, Find My included, see that location until you turn it off.

- Search any address or city, or paste coordinates
- Save favorite places
- Works over USB, or over Wi-Fi after one-time setup
- One click to go back to your real location

## Setup (first time)

1. **Install Apple Devices** from the Microsoft Store. It provides the iPhone driver Windows needs.
2. **Download and open Ghostify.exe.** Click **Yes** when Windows asks for permission.
   Windows may show "Windows protected your PC" because the app isn't signed: click **More info → Run anyway**.
3. **Plug in your iPhone**, unlock it and tap **Trust This Computer**.
4. In Ghostify, click **Show Developer Mode option**. On the iPhone, go to **Settings → Privacy & Security → Developer Mode**, turn it on, let it restart, then tap **Turn On**.
5. Optional: click **Turn on Wi-Fi connection** so you can skip the cable next time.

## Using it

1. Open Ghostify and wait for **Connected - ready**.
2. Search for a place (or paste coordinates) and click **Set location**.
3. Keep Ghostify open while you use the location. **Back to real location**, closing Ghostify or restarting the iPhone ends it.

Over Wi-Fi, the PC must be on and on the same network as the iPhone.

## Troubleshooting

| Message | Fix |
| --- | --- |
| Apple's iPhone service isn't running / `usbmuxd` | Install **Apple Devices** (or iTunes from apple.com) and restart the PC |
| Developer Mode is disabled | See setup step 4 |
| Stuck on "connecting" | Unlock the phone, unplug and replug it, click **Refresh** |

Saved places are kept in `%APPDATA%\Ghostify\places.json`.

## Building from source

```
pip install pymobiledevice3 pyinstaller
python build.py
```

The exe is built automatically by GitHub Actions for every `v*` tag and attached to the release.

Built on [pymobiledevice3](https://github.com/doronz88/pymobiledevice3). Place search by [OpenStreetMap Nominatim](https://nominatim.org/).
