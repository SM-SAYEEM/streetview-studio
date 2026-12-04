# Android Termux viewer-only quick start

Termux can run StreetView Studio as a local, read-only tour viewer. The downloader is a desktop feature; installing its optional packages on Android is not supported or required for viewing.

## Set up the app and tours

1. Install [Termux from F-Droid](https://f-droid.org/packages/com.termux/) and then install Python:

   ```sh
   pkg install python
   ```

2. Copy the application files to `~/streetview-studio` and copy your tour folders to a separate directory such as `~/StreetViewTours`. Keep tour data outside the application folder.
3. In `~/streetview-studio/config.json`, set `tours_directory` to `../StreetViewTours` (or the relative path to your copied tours directory). Keep each tour's existing `tour_data.json` unchanged.
4. Start the viewer:

   ```sh
   cd ~/streetview-studio
   python server.py --viewer-only
   ```

   You can also run `bash termux_start.sh` from the application folder.
5. Open **http://localhost:8080** in Chrome on the same phone. The server binds to localhost only; it is not exposed to Wi-Fi. If port 8080 is already occupied, the app selects another available port and prints its URL.

## Keep it running and stop it

Run `termux-wake-lock` while viewing to prevent Android from suspending Termux. When finished, return to Termux and press **Ctrl+C**; then run `termux-wake-unlock` to release the wake lock.

If a previous server is still running, stop it with **Ctrl+C** in that Termux session before starting another. If that session is no longer visible, inspect running processes with `ps -ef` and stop only the matching `python server.py` process by its PID (`kill <PID>`). The server also chooses another port when 8080 is busy.

## Panorama texture limits

The maximum WebGL texture size (`MAX_TEXTURE_SIZE`) depends on the phone and browser. In Chrome's remote DevTools console, run:

```js
document.createElement('canvas').getContext('webgl').getParameter(3379)
```

If the result is `4096`, an 8K panorama cannot be displayed at its full source resolution on that device; the browser/GPU scales it down. The tour should still play, but with reduced detail. Record the value for each tested device here; no physical Android device has been measured for this project:

| Device / browser | `MAX_TEXTURE_SIZE` |
| --- | --- |
| Not measured | Device-specific |
