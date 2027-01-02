# Quartermaster Typix 0.1.11 — preview 1

Quartermaster Typix is an application for the **standard TypixDeck**, with a native
1024×768 interface and the pinned Quartermaster 1.5.19 collection core. The 0.1.5 preview
was checked on a TypixDeck CM4 running the manufacturer's Debian 13 desktop,
with a USB GPS and an ALFA MT7921U tri-band adapter. CM5 and other OS combinations
still need physical acceptance, and so do the scanner and the interface that are new in
0.1.11: they were tested with simulated radios and displays only. This is an application package for a working Typix
desktop, not a flashable OS image.

**[Download the Typix 0.1.11 preview](https://github.com/valleytechsolutions/quartermaster-lite/releases/tag/v0.1.11-typix-preview.1)** ·
[Copy-ready installation instructions](typix-install.md)

Use the package named **quartermaster-typix**. The Hackberry image and the
quartermaster-lite-desktop package target different hardware and launchers.

These are the actual application renderer at 1024×768 with synthetic demonstration
data, not photographs or measurements from a physical TypixDeck.

![Typix home](images/typix-home.png)
![Typix wardrive with the moving channel picture](images/typix-wardrive-motion.webp)
![Typix hardware](images/typix-hardware.png)

Green is 2.4 GHz, cyan 5 GHz, violet 6 GHz and blue Bluetooth. See
[how scanning works](wardriving.md). Aircraft and LoRa files for WDGWars and Wardrift are explained in
[recording aircraft and LoRa](recording.md).

### Alert cards

Category colors, confidence and signal readings remain visible without covering
the drive counters. Tap the card to dismiss it or select **Quiet 10 min**.
The warning badge animates briefly; the detection and tone rules remain in the core.

![Animated Typix alert with synthetic data](images/typix-alert.gif)

### Save feedback

The original compass and spyglass provide feedback while logs are saved and radio
ownership is restored. Actual saves may finish before the illustrated loop completes.
There is no extra delay or artificial progress percentage.

![Typix save animation](images/typix-saving.gif)

### Device controls

![Configurable shortcuts](images/typix-shortcuts.png)
![Radio assignments](images/typix-radio-assignments.png)

## Installation on the Typix desktop

Start with the manufacturer's working Typix OS for your CM4 or CM5 and board revision.
Keep its display overlays, touch driver, USB audio kernel, battery driver and management
services installed. The application package does not replace the OS, kernel, boot
configuration, keyboard firmware or ESP32 firmware.

1. Save any active drive and quit Quartermaster before upgrading.
2. Download `quartermaster-typix_0.1.11.preview1_all.deb` and `SHA256SUMS.txt` from
   the [Typix release](https://github.com/valleytechsolutions/quartermaster-lite/releases/tag/v0.1.11-typix-preview.1).
3. In a terminal in the download folder, verify and install:

   ```sh
   sha256sum --check SHA256SUMS.txt &&
   sudo apt install ./quartermaster-typix_0.1.11.preview1_all.deb &&
   sudo quartermaster-typix-setup-user "$USER"
   ```

4. On first installation, log out of the desktop and log back in to apply group
   membership. Check `quartermaster-typix --version`; it should report Typix 0.1.11
   with Quartermaster 1.5.19.
5. Open **Quartermaster Typix** from the application menu. It opens full screen; the
   launcher also offers **Open in a window**. The command is `quartermaster-typix`;
   add `--window` for a resizable window.
6. Choose your actual radio country. Plug in your GPS and supported USB receivers.
   Open **Hardware** to review them. Tap a host adapter to set an optional band subset.
   Connected/routed adapters and active collection retain the core's assignment guards.
7. Under **Settings**, choose the alert categories, tones and volume you want.
   **Device health & audio** includes a speaker preview. Listen to it before relying
   on audible alerts.

Upgrades preserve existing category and scan-mode choices. To enable all supported
alert categories, use **Settings → Drive Alerts → Alert me about** and enable the
categories you want. These choices do not change tone assignments or evidence
requirements. Start a wardrive after checking Hardware; located logging waits for
a usable GPS fix. Finish with **Stop + save** before disconnecting receivers.

Settings and logs use `${XDG_STATE_HOME:-~/.local/state}/quartermaster-typix`.
The scan service uses `/run/quartermaster-typix/scan.sock` and the radio helper
`/run/quartermaster-typix/radio.sock`. The launcher exports
`QM_RADIO_SOCKET` before importing the core, and isolated scan workers inherit it.
This covers direct clients, captured function defaults and worker processes; replacing
only the client class does not route all of them. Existing Quartermaster,
Lite and Cardputer profiles are not migrated or overwritten. Do not run two collecting
applications against the same physical radio simultaneously.

The dependency list targets Debian 13/Trixie ARM64. Other Debian/Kali desktops need
the correct Typix board support and remain unverified. This is an application package,
not a ready-to-flash OS image.
The package requires the MP3 decoder, RTL-SDR tools and USB mode-switch support used
by the existing sound library and receiver integrations. Radio-specific kernel drivers
and firmware still come from the operating system; a package cannot add missing radio
bands or make every USB adapter compatible.

## Controls

- Home uses the same illustrated tiles and original compass/logo as Lite, arranged
  for the Typix's 4:3 screen. Tap a tile to open it. During a wardrive, the large
  session panel shows elapsed time and Wi-Fi, Bluetooth and logged-row totals;
  tap it to return to that session.
- Hover outlines a control and pressing highlights it. A drag cancels the click;
  pointer motion does not move the keyboard selection or start an action.
- Tap a page, list row, switch or confirmation to activate it. Swipe a scrollable list
  vertically, use the mouse wheel, or drag its scroll thumb.
- **Back** remains in the header. **More** exposes the current page's secondary actions.
- A pointer moves the cursor; it does not generate arrow presses. Right-click goes back.
- Arrow keys and Enter navigate. Tab/Shift+Tab move focus between visible controls.
  Ordinary letters, Shift, numbers, symbols, Backspace, Delete and cursor selection work
  in text fields. Desktop modifier shortcuts remain with the desktop.
- On the manufacturer's stock keymap, **Fn+Tab is Escape**, Fn+Backspace is Delete,
  and Fn+1–6 emit F1–F6. These six app shortcuts are configurable under
  **Settings → Keyboard shortcuts**. Defaults: Wardrive, Logs, Stats, Settings,
  Hardware and Home. They open pages; they do not start recording without an action.
- F13–F18 are also accepted when delivered to the application. Some desktop keymaps
  bind these to desktop functions, so verify the actual events before using them.

The idle Home compass and icons animate through small cached display updates, capped
at 12 frames per second. They stop during Wardrive, Recon, firmware operations, visible
notices and loss of window focus. Animation does not request scans, redraw the whole
application on each tick, change counters or move touch targets. Child pages retain
the sidebar and header Back control.

The stock six symbol keys are **not six ordinary application keys**. Square changes
display ownership through the ESP32, Triangle/Cross control volume, Circle/Clover
control brightness, and Diamond changes keyboard backlighting. App settings cannot
override actions that never reach Linux. An optional keyboard mapping requires separate
firmware review and physical acceptance; no keyboard update is performed by this package.
The [optional source overlay](../hardware/typix-keyboard/README.md) adds a hardware/app
bank toggle on Fn+Q, retains modifier access to hardware functions and preserves key
releases across a bank change. It is a source candidate, not accepted keyboard firmware.

## Audio, battery and internal controller

Typix speakers use USB audio through its ESP32/ES8389 hardware, not a Bluetooth speaker.
The application prefers the desktop PipeWire sink at unity stream gain and retains the
core's ALSA fallback and bounded alert queue. System mute and output volume are preserved.
Prepared alert WAVs are cached as 48 kHz, 16-bit stereo for the Typix USB output.
Conversion runs on the audio workers, retains the selected tone and level, and leaves
original sound files intact. Cancellation, retry and expiry checks remain in the core player.
Select the Typix USB output in OS sound settings. Do not assume a completed playback
process proves that sound reached the speakers.

The manufacturer documents a CM5 USB audio issue and a patched kernel; retain the correct
Typix kernel. No kernel replacement or global audio configuration is installed here.
The application does not promise better reception or louder output than the source
hardware without a physical comparison.

Battery state comes from the vendor's `stc3117-battery` power-supply driver. Missing or
invalid readings display no percentage; they are not converted into 0%. Core charging,
low-battery checkpoint and shutdown behavior is retained. There is no direct shared-I2C
probe and no Hackberry MAX17048 fallback.

The internal `303a:80c3` controller and `/dev/typixdeck-esp` management link are excluded
from serial discovery. External ESP32 nodes, USB GPS and supported USB LoRa devices stay
eligible. The internal controller is not used as a survey node. Cardputer caps, Scout
GPIO transport and Waveshare controls are not exposed in Typix settings.

## Source and validation

The Typix application is `qtypix/`. Its current core is pinned independently under
`vendor/Quartermaster-Typix`; Lite's existing `vendor/Quartermaster` pin remains unchanged.
Generic display editing and gesture helpers are reused from Lite. Licenses and upstream
credits are retained. Channel scheduling and Bluetooth listening are in `qmradio/` and are
shared by both apps. Signal evidence, alert policy, GPS gating and saved-data formats are
those of the core.
The app adds missing `/usr/sbin` and `/sbin` entries to its own command search path so
installed radio tools can be found in a standard Debian desktop session. This does not
change the user's system environment or regulatory restrictions.
Updates come from a second service, `quartermaster-typix-update`. It runs as root only while a member of the
`quartermaster-radio` group installs an update, and it accepts a version number and nothing else: no address, file
or command. It looks the release up on GitHub itself, refuses an older version, a wrong package or a SHA-256 that
differs from the release, waits until the app has closed, then hands the package to `apt`. Lite's desktop package
has the same service under its own name. Looking for a newer version only reads the public list of releases on GitHub. `tools/test_update.py` runs a whole update in a disposable container.
The radio helper uses a dedicated, non-login `quartermaster-typix-helper` system
account so Debian's D-Bus daemon can authenticate it. Its capability limits,
filesystem restrictions and radio ownership checks remain in place. The package
does not change system-wide D-Bus policy. Upgrade scripts clean only
this package's Python bytecode caches, including when reproducible source timestamps
match the previous build. User profiles and sound libraries remain outside the package.
Typix logs identify the display as `1024x768`; the WiGLE columns and GPS requirements
are shared with the pinned collection core.

```sh
git submodule update --init --recursive
python3 -m pytest typix_tests
python3 tools/render_typix.py --out build/typix-screens --tour --animated-home
python3 tools/build_typix.py --out build
```

### Validation and limits

These checks were made with 0.1.5 on the standard TypixDeck CM4. Installation and upgrade preserved settings and logs.
Touch navigation, plausible battery readings, clear speaker playback, visible natural
alert cards, Wi-Fi/BLE collection, saved CSVs and return to the desktop were checked.
The final two drives saved 127 and 128 located rows with Wi-Fi observations on all
three bands. Saved summaries agreed with the CSVs; neither run had scan errors,
GPS loss or record-writing errors. Collection continued during sound playback.

The same runtime passed 84 Typix tests, 259 selected scheduling/recording tests and
a separate 389-test alert/recording suite in ARM64 Linux emulation. Those suites
overlap and are not a combined unique-test count. Package startup, upgrade, removal
and preservation checks also passed. The save animation passed rendering and SDL
tests; its brief physical display was not visually confirmed. An earlier run had
a transient USB scan error that recovered, so uninterrupted reception is not claimed.

Remaining hardware acceptance includes the complete keyboard shortcut matrix,
CM5, other Linux distributions, low-battery/charging transitions, audio-output
recovery, GPS/radio hotplug, multiple simultaneous USB receivers, USB LoRa, and
sustained moving-route collection. The optional keyboard firmware is not accepted.
USB band assignments are available where supported by the adapter, driver and regulatory
domain. They do not enable missing 6 GHz hardware support.

## Wardrive recording and channel coverage

The normal GPS policy remains unchanged: a drive waits for a usable fix before starting
its timer, counters and located log. The Typix dashboard explains whether the receiver
is absent, still acquiring satellites, too old or below the saved accuracy requirement.
After a fix is lost, the header says **GPS paused** while located recording waits to
resume. An explicitly enabled local-recording mode retains its separate behavior.
Storage and scan errors remain visible; a blank recent list alone is not evidence of
a failed scanner.

The live list and band counters use the same theme palette as Quartermaster:
2.4 GHz is green, 5 GHz cyan and 6 GHz violet in the Dark theme. Every Wi-Fi row has
a band badge; Bluetooth rows have a separate BT badge. Other themes use the core's
own corresponding colors.

All Wi-Fi radios share one list of channels, and the country you choose is applied to
Linux so that permitted 6 GHz channels are scanned. [How scanning works](wardriving.md)
has the details, the simulated measurements and their limits.

## Alerts and display feedback

The native Home, Wardrive and Settings pages use the same current alert events,
category colors, confidence labels, grouping and signal readings as the Cardputer
interface. Tap an alert to dismiss it, or tap **Quiet 10 min** to use the existing
temporary quiet control. Del and Q retain their keyboard actions. Top wardrive alerts
sit below the counters and band totals. Confirmation messages take precedence;
tapping a confirmation does not dismiss a hidden alert.

A small warning badge animates for three seconds and then stays still. The SDL display
thread updates only that cached 64×64 area; it does not call the scanner or audio queue.
During normal Stop + save, an animated compass surrounds the original spyglass while
the existing log flush and radio restoration finish. It has no artificial delay or
percentage. Low-battery warnings keep their existing priority.

Alert categories, tones, volume and evidence requirements remain saved configuration.
Besides Quartermaster's own tones there is **Rangers**: six quick communicator beeps, a short recording.
The sound preview plays a tone without fabricating a detection or log entry.

## Manufacturer references

- [TypixDeck overview](https://docs.typixnode.com/typixdeck/overview/)
- [Installing Typix OS](https://docs.typixnode.com/typixdeck/install-os/)
- [Stock OS manual](https://docs.typixnode.com/typixdeck/manual-stock-os/)
- [USB audio kernel notes](https://docs.typixnode.com/typixdeck/manual-usb-audio-kernel/)
- [Battery and fan support](https://docs.typixnode.com/typixdeck/manual-battery-fan/)
- [Keyboard source](https://github.com/TypixNode/TypixDeck-keyboard-firmware/tree/e7832754567bc008b9e117d728794d9f9f75278a)
