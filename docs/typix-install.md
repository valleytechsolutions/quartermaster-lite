# Install Quartermaster Typix 0.1.11 preview 1

For the **standard TypixDeck** with its working manufacturer OS and desktop. The
0.1.5 preview was tested on a TypixDeck CM4 running 64-bit Debian 13. Keep the manufacturer's
display, touch, USB audio and battery support installed. This application package
does not replace the OS or flash either controller's firmware.

## Download, verify and install

Save any active wardrive and quit Quartermaster first. Open a terminal on the Typix
and paste this complete block:

```sh
(
  set -eu
  mkdir -p "$HOME/Downloads/quartermaster-typix-0.1.11"
  cd "$HOME/Downloads/quartermaster-typix-0.1.11"
  release='https://github.com/valleytechsolutions/quartermaster-lite/releases/download/v0.1.11-typix-preview.1'
  curl --fail --location --retry 3 "$release/quartermaster-typix_0.1.11.preview1_all.deb" -o quartermaster-typix_0.1.11.preview1_all.deb
  curl --fail --location --retry 3 "$release/SHA256SUMS.txt" -o SHA256SUMS.txt
  sha256sum --check SHA256SUMS.txt
  sudo apt install ./quartermaster-typix_0.1.11.preview1_all.deb
  sudo quartermaster-typix-setup-user "$USER"
  quartermaster-typix --version
)
```

If `curl` is unavailable, download the package and `SHA256SUMS.txt` from the
[release page](https://github.com/valleytechsolutions/quartermaster-lite/releases/tag/v0.1.11-typix-preview.1)
using the browser, then run the verification and installation commands from that
download directory. Stop if checksum verification fails.

The GitHub asset uses `.preview1` in its filename. The installed Debian package
version remains `0.1.11~preview1`; this preserves preview upgrade ordering.

On first installation, log out of the desktop and log back in so the added radio
and USB group memberships take effect. Open **Quartermaster Typix** from the
application menu. The command is `quartermaster-typix`; use `quartermaster-typix
--window` for a resizable window. The expected version is **Typix 0.1.11**, using
the **Quartermaster 1.5.19** core.

An `_apt` notice about a package in a private Downloads directory concerns access
to that local file. Check that installation finished and the version command
succeeded. If apt reports a dependency or package error, resolve it before opening
the application.

## Later updates

From 0.1.7 the app updates itself. Press **Updates** under the menu on the left, or **Check for updates** on Home or in
Settings. Read what is new and press **Install**. Quartermaster closes, downloads the package, checks it against the release's SHA-256, installs it
and opens again. Drives, settings and keys stay. It needs an Internet connection and no running drive.
From 0.1.8 the app also looks for a newer version by itself, 20 seconds after the start and then twice a day, and the
button turns gold when there is one. Nothing is installed until you say so. **Settings → Look for updates → When I ask**
switches this off. 0.1.6 and older cannot update themselves: install the newest version once with the commands above.

## First drive

1. Choose the actual radio country when prompted. Linux keeps 6 GHz off without it.
   **Hardware** then shows **Channels for country** with your country.
2. Attach a supported GPS and Wi-Fi receiver. Open **Hardware** to check detection.
   A tri-band adapter, supporting driver and permitted channels are required for
   6 GHz reception. Tap a host adapter to choose an optional band subset.
3. In **Settings**, review the enabled alert categories, tones and volume. Use
   **Device health & audio → Preview alert sound** and confirm audible playback.
   A preview does not generate a detection card or record.
4. Start Wardrive. Located recording waits for a usable GPS fix. Watch the Wi-Fi,
   Bluetooth and logged-row counters. Finish with **Stop + save**.

Saved settings and logs live under
`${XDG_STATE_HOME:-$HOME/.local/state}/quartermaster-typix`. Upgrades retain them.
Back up that directory with the app closed before major OS changes. The application
uses a separate profile and launcher from Quartermaster Lite and other variants.
Only one collecting application should own a physical radio at a time.

## Controls and preview limits

Tap or click tiles and controls; swipe scrollable lists or use the wheel/scrollbar.
**Back** stays in the header. **More** exposes page actions. Arrow keys and Enter
navigate; normal typing remains available in text fields. Stock **Fn+1–6** app
shortcuts are configurable in Settings. The keyboard's top-row hardware functions
remain with the device firmware; the optional app-key bank is separate and is not
flashed by this package.

The [Typix guide and animated gallery](https://github.com/valleytechsolutions/quartermaster-lite/blob/main/docs/typixdeck.md)
describe the controls, audio route and physical checks. CM5, other OS builds,
complete hotplug/recovery coverage and sustained moving-route performance remain
preview acceptance items. Do not flash a Hackberry image onto a TypixDeck.
