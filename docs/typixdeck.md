# Quartermaster Typix — development preview

Quartermaster Typix is an application for the **standard TypixDeck**, with a native
1024×768 interface and the pinned Quartermaster 1.5.11 collection core. This preview
has not been accepted on physical Typix hardware. Do not flash a Hackberry image onto
a TypixDeck: its display, touch controller, audio and battery drivers are different.

These are the actual application renderer at 1024×768 with synthetic demonstration
data, not photographs or measurements from a physical TypixDeck.

![Typix home](images/typix-home.png)
![Typix wardrive](images/typix-wardrive-live.png)
![Configurable shortcuts](images/typix-shortcuts.png)
![Radio assignments](images/typix-radio-assignments.png)

## Installation on the Typix desktop

Start with the manufacturer's working Typix OS for your CM5 and board revision.
Keep its display overlays, touch driver, USB audio kernel, battery driver and management
services installed. The application package does not replace the OS, kernel, boot
configuration, keyboard firmware or ESP32 firmware.

1. Download the reviewed `quartermaster-typix_0.1.0~preview1_all.deb` package.
2. In a terminal in the download folder, run:

   ```sh
   sudo apt install ./quartermaster-typix_0.1.0~preview1_all.deb
   sudo quartermaster-typix-setup-user "$USER"
   ```

3. Log out of the desktop, then log back in to apply group membership.
4. Open **Quartermaster Typix** from the application menu. It opens full screen; the
   launcher also offers **Open in a window**. The command is `quartermaster-typix`;
   add `--window` for a resizable window.
5. Choose your actual radio country. Plug in your GPS and supported USB receivers.
   Open **Hardware** to review them. Tap a host adapter to set an optional band subset.
   Connected/routed adapters and active collection retain the core's assignment guards.
6. Under **Settings**, choose the alert categories, tones and volume you want.
   **Device health & audio** includes a speaker preview. Listen to it before relying
   on audible alerts.

Settings and logs use `${XDG_STATE_HOME:-~/.local/state}/quartermaster-typix`.
The radio helper uses `/run/quartermaster-typix/radio.sock`. Existing Quartermaster,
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
credits are retained. No collection algorithms, Wi-Fi pacing, signal evidence, alert
policy, GPS gating or saved-data formats are changed by this port.

```sh
git submodule update --init --recursive
python3 -m pytest typix_tests
python3 tools/render_typix.py --out build/typix-screens --tour
python3 tools/build_typix.py --out build
```

Physical acceptance is still required: keyboard layers and shortcuts; touch edges and
dragging; actual speaker playback and output recovery; battery/discharge/charging;
GPS fix/loss/reconnect; Wi-Fi/Bluetooth reception and hotplug; USB LoRa ownership;
screen ownership switching; sustained collection and exit; install/upgrade preservation.
USB band assignments are available where supported by the adapter, driver and regulatory
domain. They do not enable missing 6 GHz hardware support.

## Manufacturer references

- [TypixDeck overview](https://docs.typixnode.com/typixdeck/overview/)
- [Installing Typix OS](https://docs.typixnode.com/typixdeck/install-os/)
- [Stock OS manual](https://docs.typixnode.com/typixdeck/manual-stock-os/)
- [USB audio kernel notes](https://docs.typixnode.com/typixdeck/manual-usb-audio-kernel/)
- [Battery and fan support](https://docs.typixnode.com/typixdeck/manual-battery-fan/)
- [Keyboard source](https://github.com/TypixNode/TypixDeck-keyboard-firmware/tree/e7832754567bc008b9e117d728794d9f9f75278a)
