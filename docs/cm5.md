# HackberryPi CM5 installation

The dedicated image profile is for a **HackberryPi CM5 Lite without eMMC**, Q20 Classic keyboard and a spare microSD card. The later local candidates include Quartermaster 1.5.2 with USB-only LoRa support. As checked on December 13, 2026, Preview 2 is the last public image release. Preview 3/4 source or local images are not public release downloads. Use only an image actually attached to the release you select.

## Dedicated microSD image

1. Keep your working card and copy any drive logs you want to retain. Download the image and its matching `SHA256SUMS.txt` from [published releases](https://github.com/valleytechsolutions/quartermaster-lite/releases). Check its release notes: older images do not include later control and speaker fixes. Compare the file's SHA-256 with the checksum file using `Get-FileHash -Algorithm SHA256` on Windows or `sha256sum` on Linux.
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

For an existing Hackberry Debian, Raspberry Pi OS or Kali desktop, follow the [desktop package guide](desktop.md). The 0.1.4 candidate provides its runtime dependencies, icon, private radio helper and resizable window. It retains saved user profiles and does not replace the desktop or boot setup.

Use the [Q20 guide](q20-controls.md) for keyboard layers, pointer modes and touch. For the uConsole, use its [separate installation guide](uconsole.md). Never flash the Hackberry image to a uConsole.
