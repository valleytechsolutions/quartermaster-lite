# HackberryPi CM5 display preview

This build uses [the manufacturer's 720×720 DPI configuration](https://github.com/ZitaoTech/HackberryPiCM5/tree/main/Operating%20System/RaspberryPi_OS) on 64-bit Raspberry Pi OS Desktop. No changes to the CardputerZero or Waveshare packages are required.

## First boot

1. Use a spare microSD card with a CM5 Lite that boots from that slot. A module with onboard eMMC uses a different storage path. Check the installed module before proceeding.
2. In [Raspberry Pi Imager](https://www.raspberrypi.com/documentation/computers/imager.html) select the custom image. Verify the selected card carefully. Writing the image erases it.
3. Let verification finish. Insert the card with the handheld powered off. Complete the normal Raspberry Pi OS setup, create your own account and reach the desktop.
4. Lite starts in the desktop session. Press Esc on Home to quit. To reopen it, use the application menu or run `quartermaster-lite --display sdl`.
5. To disable startup at login for just your account, run `mkdir -p ~/.config && touch ~/.config/quartermaster-lite-no-autostart`. Remove that empty file to restore automatic startup.

The desktop image uses the OS-provided user session, Python and SDL. It does not create accounts, set passwords, turn on SSH or run a drive on startup. It does not install the optional privileged radio service. Features that depend on that service are unavailable on the image. The image also omits the optional RTL-SDR command-line package. The source installer and the image are separate installation methods.

## Display checks on hardware

- Inspect all four screen edges, with particular attention to the first column. Check touch alignment on all eight Home tiles, the footer and the back gesture.
- Move between rows with the keyboard and trackpad. Verify the correct tile gains focus, and a single click opens it once.
- Check Home with and without GPS. A receiver waiting for a valid fix must not show a recording timer. The compass artwork is decorative.
- Check that Settings remains readable under each theme. Preview an alert through the speaker and check the battery reading. Quit and reopen the app from the desktop.

The preview uses the stock HyperPixel square overlay. A shifted first column or a missing battery reading needs investigation on the actual board. No custom battery kernel module is installed.
