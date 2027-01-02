# OpenFlight Birdy

A small wireless side camera for putting, built to work alongside [OpenFlight](https://github.com/open-flight/openflight). Birdy sits beside the ball, films the putt at about 289 frames a second, and shows the speed, start direction and path on a web page.

![Birdy's printed case: angled, front, and inside from the back](docs/birdy-case.png)

*Renders of the case. The last one has the back cover off, showing the camera at the top and the Raspberry Pi below. The red block is space set aside for a future infrared light.*

> **Built with AI.** Much of this project's code and documentation was written with AI assistance. It may contain mistakes. Setting up Birdy installs packages, replaces a camera driver, adds a helper that runs as root and changes system settings on your Pi, so back up anything important and use it at your own risk.

> **Doesn't sync with OpenFlight yet.** Birdy currently works on its own, and nothing it measures is sent to OpenFlight.

**Status: working prototype for putting.** It reads real putts, but no reading has been checked against a tape measure yet.

## Where it's going

- **OpenFlight sync:** send Birdy's readings to OpenFlight and show them in its app.
- **Club face metrics:** use Birdy as OpenFlight's side camera to measure the club face as well as the ball. This is planned and hasn't been started, so Birdy doesn't measure anything about the club today.

## What it does

- Finds the ball by itself inside a green square on the page
- Measures putt speed from the first 0.15 seconds of the roll
- Shows start direction left or right of your aim, and where the ball would pass an 8 ft hole (adjustable)
- Draws an overhead view of the putt, with an estimate of the total roll
- Uses a printed floor marker to set the aim and correct for the camera's angle
- Sets its own brightness while it waits for a ball
- Makes its own Wi-Fi network when it can't find one it knows

Everything runs on the Raspberry Pi. The phone or computer only shows the page.

## Parts

- Raspberry Pi 3 B+
- InnoMaker OV9281 camera (mono, global shutter)
- The printed case in `case/STLs/`
- Screws, a tripod nut and a camera cable, listed in the [build guide](docs/BUILD.md#what-you-need)
- The floor marker: `marker/birdy_floor_marker.pdf` on paper, or the two-color 3D print (`birdy_marker_white.stl` and `birdy_marker_black.stl`, loaded together as one object)

Print the marker at 100% scale. **Its black square must measure 100 mm.**

## Putting it together

**[Follow the build guide](docs/BUILD.md)**, with a picture for each step. Do the setup below before you close the case, so you can check the camera first.

![Birdy's parts pulled apart, in the order they go together](docs/build/0-what-goes-where.png)

## Setup

These steps were worked out on one Pi running Debian 13 (Raspberry Pi OS) with kernel 6.18. They haven't been repeated on a fresh install.

1. **Turn on the camera.** In `/boot/firmware/config.txt`, set `camera_auto_detect=0`, add `dtoverlay=ov9281`, then restart.

2. **Install the high-speed camera driver.** Birdy has only been run with OpenFlight's [patched ov9282 driver](https://github.com/open-flight/openflight/tree/main/drivers/ov9281). Build it for your exact kernel, and keep a copy of the original. A kernel update will undo it.

3. **Install the tools:**

   ```bash
   sudo apt install python3-picamera2 python3-numpy python3-simplejpeg python3-pip gcc v4l-utils
   ```

4. **Copy this repository to the Pi and build:**

   ```bash
   cd putt-ui
   pip install --target lib --no-deps opencv-python-headless
   gcc -O3 -mcpu=cortex-a53 -shared -fPIC -o ballfit.so ballfit.c -lm
   gcc -O3 -mcpu=cortex-a53 -o puttcap puttcap.c -lpthread
   chmod +x cap.sh run.sh
   ```

5. **Start it:** run `./run.sh`, then open `http://<your-pi>.local:8080`.

6. **Finish the setup.** Stop the page with Ctrl+C, then run this from Birdy's normal user:

   ```bash
   sudo bash install-admin.sh
   ```

   Birdy now starts at power-on, and you can manage its Wi-Fi, updates, restart and shutdown. If you used the old `@reboot` crontab line, the installer removes it. It's safe to run again, and `--remove` undoes it.

   It also sets up **Birdy's own Wi-Fi**. When Birdy can't find a known network for about a minute, it makes one called **Birdy**. The installer shows the password at the end, so write it down. To choose your own, run `sudo BIRDY_WIFI_PASSWORD=yourpassword bash install-hotspot.sh`. Join that network and open `http://10.42.0.1:8080`.

The putting page has no login. Anyone on the same network can open it and see the camera, so only use Birdy on networks you trust. The settings below do need a password or a key.

## Managing Birdy

**With OpenFlight Manager:** pair Birdy there. A new Birdy can be paired at any time. After that, pairing is open for 2 minutes each time Birdy is powered on.

**On its own:** open the putting page and choose **Open Birdy settings**, or go to `https://<your-pi>.local:8443`. Your browser warns about the certificate the first time, because Birdy makes its own. Choose a password, and you can then change Wi-Fi, update, restart or shut down. If Birdy is already paired and has no password yet, unplug it, plug it back in and open the page within 2 minutes.

**Forgot the password?** Over SSH, run `rm /var/lib/birdy/password.json && sudo systemctl restart birdy-admin`, then power Birdy off and on and choose a new one within 2 minutes.

**Updates** come from this repository's `main` branch. If a new version doesn't start, Birdy goes back to the one it had. If you changed its files by hand, it leaves them alone and says so. To see what the services are doing: `journalctl -u birdy-page -u birdy-admin`.

The API is described in [docs/API.md](docs/API.md).

## Taking a putt

1. Point Birdy at the floor from the side, angled down, with 60 to 100 cm of floor in view at the ball.
2. Lay the marker flat, nearer to Birdy than the ball's path, with one edge pointing at the hole.
3. Put the ball in the green square and keep it still.
4. Wait for **"Ready. Putt when you like."**, then putt.

Good, even light helps more than any setting.

## What's in here

| Path | What it is |
|---|---|
| `putt-ui/setup_ui.py`, `setup.html` | The web page and the putt watcher |
| `putt-ui/puttcap.c`, `cap.sh` | Camera capture into memory |
| `putt-ui/track.py`, `ballfit.c` | Finding and following the ball |
| `putt-ui/aim.py` | Lens correction, direction, speed along the floor, roll estimate |
| `putt-ui/birdy-wifi`, `install-hotspot.sh` | Birdy's own Wi-Fi |
| `putt-ui/birdy_admin.py`, `admin.html` | Device management and its page, on port 8443 |
| `putt-ui/birdy-admin` | The small helper that runs as root |
| `putt-ui/birdy_update.py` | Updates, and going back if one fails |
| `putt-ui/install-admin.sh` | Sets up everything above |
| `putt-ui/run.sh` | Starts the page by hand and keeps it running |
| `tests/` | Tests for device management, on any computer with Python and Git: `python -m unittest discover tests` |
| `putt-ui/sim.py`, `e2e.py` | Simulated camera, and a full test that runs on the Pi |
| `putt-ui/aimtest.py`, `curvetest.py`, `lenstest.py` | Direction and speed tests that run on any computer with NumPy and OpenCV |
| `case/` | The case design, printed parts and reference models |
| `marker/` | Floor marker, to print on paper or in 3D |
| `docs/BUILD.md`, `docs/build/` | How to put Birdy together, with pictures |
| `docs/API.md` | The device management API |
| `docs/WRITEUP.md` | How it was built, test results and known limits |

## Known limits

- The lens correction was measured from one camera. Another lens needs its own values for `F` and `K1` in `aim.py`.
- Direction needs the whole marker in view.
- Total roll is an estimate that assumes a flat surface.
- Dim rooms need a longer exposure, which blurs fast putts.
- After a restart with no internet, putt times can be wrong.

## License

[GNU Affero General Public License v3.0 or later](LICENSE) (AGPL-3.0-or-later), the same as OpenFlight.
