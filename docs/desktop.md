# Desktop installation on HackberryPi CM5

Lite retains the Debian package, Q20 editing/navigation and resizable desktop window, and adds experimental [HackRF / PortaPack HRF aircraft reception](hackrf.md). Version 0.1.11 adds [one shared channel list for all radios](wardriving.md), continuous Bluetooth listening and a new interface. It uses the Quartermaster 1.5.19 engine pinned in this repository. A green build is not a physically accepted release.

Use a working **64-bit HackberryPi CM5 desktop**: Debian 12/13, Raspberry Pi OS Bookworm/Trixie, or Kali Rolling with Python 3.11 or later. Your OS must already support the Hackberry display, touch controller, Q20 keyboard and attached radios. Kali's Raspberry Pi 5 support alone does not establish Hackberry panel compatibility. This package does not replace the OS, kernel, graphics configuration or audio server.

1. Save any active drive and close Lite. Back up `~/.local/state/quartermaster-lite`.
2. Obtain `quartermaster-lite-desktop_0.1.11_all.deb`, `SHA256SUMS.txt`, `INSTALL.txt` and `install-desktop.py` from the **same** attached release or the successful `quartermaster-lite-desktop` Actions artifact for the candidate commit. GitHub may require sign-in to download a CI artifact.
3. From that directory, run:

   ```sh
   sha256sum -c SHA256SUMS.txt
   sudo apt update
   sudo apt install ./quartermaster-lite-desktop_0.1.11_all.deb
   sudo quartermaster-lite-setup-user "$USER"
   ```

4. Log out and back in, then open **Quartermaster Lite** from your application menu. For a desktop icon, or when upgrading from the old desktop ZIP, run `python3 install-desktop.py hackberry` as your normal user. This redirects owned shortcuts and hides the old menu ID; foreign shortcuts are left alone. The packaged menu opens a resizable window and offers a fullscreen action. The optional Hackberry shortcut opens fullscreen; use `uconsole` for a windowed shortcut. Neither requires Tab for pointer/touch navigation.
5. Open **Settings → Speakers & audio**, pair your own internal speaker, check output, and preview a sound. Besides Quartermaster's own tones there is **Rangers**: six quick communicator beeps, a short recording. Choose the corresponding output in the desktop sound settings. See [the complete installation instructions](../INSTALL.txt) for PipeWire/PulseAudio prerequisites.
6. Check **Hardware** with your adapters connected. Set your actual radio country. Start a test drive after a valid GPS fix, check counters, stop/save, reopen the log, and exit back to the desktop.

[Keyboard & touch](q20-controls.md) describes the Q20 controls. The installer preserves saved settings, logs and the existing desktop. From 0.1.7, **Settings → Check for updates** installs a new release and opens Lite again. From 0.1.8 the same button is on Home, and it turns gold when Lite finds a newer version by itself. It looks 20 seconds after the start and then twice a day; **Settings → Look for updates → When I ask** switches that off. Installing by hand requires closing Lite first; `sudo apt remove quartermaster-lite-desktop` removes the application and helper but retains saved data. Do not install the desktop package on top of the dedicated appliance image.

The package also clears old Python bytecode during upgrades and repairs installed code-directory permissions. These packaging fixes are covered by reinstall/removal regression tests.

## What this package provisions

- The app, icon, menu shortcut, full pinned core and licenses.
- Python/SDL, serial, BlueZ, NetworkManager and audio command dependencies.
- A scan service with network rights only, for Wi-Fi scans, the radio country and Bluetooth listening.
- A separate Lite radio socket and restricted helper service, retaining the core helper's capabilities and sandbox. Standalone Quartermaster's helper is not overwritten.
- Supported-device udev rules and an explicit command to grant the selected local user radio/USB access. Other desktop accounts are not silently added.
- Existing per-user state under `${XDG_STATE_HOME:-$HOME/.local/state}/quartermaster-lite`. No saved radio, alert or pacing preference is changed by package installation.

The installer cannot provide support for arbitrary hardware. Adapter detection, usable bands and reception depend on the OS driver, firmware, electrical power and regional rules. Physical Q20, speaker, USB hotplug and sustained collection tests remain separate acceptance checks.
