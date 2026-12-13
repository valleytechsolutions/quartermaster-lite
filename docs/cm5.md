# HackberryPi CM5 installation

The dedicated Preview 3 image is for a **HackberryPi CM5 Lite without eMMC**, Q20 Classic keyboard and a spare microSD card. It contains Lite 0.1.2 and Quartermaster 1.5.2 with explicit USB-only LoRa support. The separate Preview 2 desktop package remains available for an already working 64-bit HackberryPi desktop; it does not contain the new image provisioning.

## Dedicated microSD image

1. Keep your working card and copy any drive logs you want to retain. Download `Quartermaster-Lite-CM5-Q20-preview3.img.xz` and `SHA256SUMS.txt` from [Preview 3](https://github.com/valleytechsolutions/quartermaster-lite/releases/tag/v0.1.2-cm5-preview.3). Compare the file's SHA-256 with the checksum file using `Get-FileHash -Algorithm SHA256` on Windows or `sha256sum` on Linux.
2. In [Raspberry Pi Imager](https://www.raspberrypi.com/documentation/computers/imager.html), choose **Use custom**, select the verified `.img.xz`, then select your spare card. Check its name and capacity: writing erases it. Let Imager verify the write.
3. With the Hackberry powered off, insert the card. Set the Q20's left switch to the **internal Pi** position. Disconnect a Q20 programming cable from your laptop. Start the device. The image is configured to sign in locally and open Quartermaster Lite without a desktop setup wizard.
4. On first launch, tap the country where you are operating. Open **Settings → Home Wi-Fi**, tap your network, type its password and press Enter. The connected status shows its IP address. No Tab key is needed. Country selection configures Linux Wi-Fi and the app's radio region; it cannot bypass adapter or regulatory channel restrictions.
5. The local console account is `pi` with initial password `pi`. Open **Settings → Terminal** and run `passwd` to change it.
6. Tap Home tiles and rows; swipe lists or drag the right-hand scrollbar. **Back** remains at the upper left. Keyboard arrows and Enter also work, and the Q20 types normally in fields. With Caps Lock off, the trackpad moves the pointer. Settings also has **Chromium**; close its window to return to Lite.

The image is configured to start in Quartermaster Lite and has no full desktop session. An active drive still requires a valid GPS fix. To shut down after saving a drive, open Terminal and run `sudo systemctl poweroff`. Quit restarts the dedicated session. Keep your previous card for rollback.

### Optional SSH setup

SSH is enabled with **public key authentication only**. Before the first boot, copy your OpenSSH public key, for example `id_ed25519.pub`, to the card's visible boot partition as `quartermaster.pub`. Copy only the `.pub` file. The image consumes it on boot; a private key or password does not belong on the card. Connect by Ethernet or configured Wi-Fi using `ssh pi@quartermaster.local` or the IP shown by `hostname -I`. Check the host fingerprint on the device before accepting it on your computer.

SSH generates host keys on the device. The distributed image contains no Wi-Fi credentials or SSH private keys. If you omit `quartermaster.pub`, use the local Terminal to add a key later.

### First physical checks

The replacement image was mounted and its installed application checked in ARM64 emulation. Its physical acceptance is still pending. On the Hackberry, verify the 720 × 720 picture, all Q20 keys and trackpad actions, touchscreen Back and scrolling, speaker volume, battery reading, GPS fix, Wi-Fi and Bluetooth collection, a saved drive, and shutdown. Check actual 6 GHz reception with a compatible adapter and a known access point, and USB LoRa reception with a supported MeshStick or MeshToad. Radio → LoRa does not require the Cardputer cap. [Report failures](https://github.com/valleytechsolutions/quartermaster-lite/issues) with the exact step and device model. Avoid sharing live locations, device identifiers or credentials.

## Desktop installation

Use this route if your Hackberry already has a working 64-bit Raspberry Pi OS or Debian desktop. It preserves your OS, boot settings and existing Quartermaster profiles.

1. Download `Quartermaster-Lite-0.1.1-desktop.zip` and `SHA256SUMS.txt` from [Preview 2](https://github.com/valleytechsolutions/quartermaster-lite/releases/tag/v0.1.1-cm5-preview.2). Check the ZIP's SHA-256.
2. Extract the entire ZIP. Open a terminal in the extracted `Quartermaster-Lite` directory. Close any running Quartermaster window.
3. Install dependencies and run the installer as your normal user:

   ```sh
   sudo apt update
   sudo apt install python3 python3-pil python3-pygame python3-numpy python3-serial python3-dbus xdg-user-dirs
   python3 install-desktop.py hackberry
   ```

4. Open **Quartermaster Lite** from the desktop icon or application menu. The desktop may ask you to allow launching the new shortcut. The app stores its own settings and drive data in `~/.local/state/quartermaster-lite`.

The package needs ARM64 and Python 3.11 or newer. The desktop installer does not add automatic startup. Terminal and Chromium shortcuts inside Lite are specific to the dedicated image; use your desktop's applications on a normal install.

For the uConsole, use its [separate installation guide](uconsole.md). Never flash the Hackberry image to a uConsole.
