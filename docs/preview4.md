# HackberryPi CM5 Preview 4 candidate

Lite 0.1.3 repairs direct controls and the dedicated image's audio route. It retains the pinned Quartermaster 1.5.2 collection engine with the existing USB LoRa host change. It does not replace CardputerZero or Waveshare installations.

## Controls

Alert-category switches, tone selection, mute, Preview, confirmations and text submission have native touch targets. Clicking a confirmation button performs that action; it no longer requires a second confirmation from the old keyboard toolbar. Wardrive has direct All, Wi-Fi and Bluetooth tabs. The upper-left Back button stays visible. Secondary actions are in the upper-right **•••** menu, replacing the bottom keyboard-hint toolbar.

The mouse/trackpad and touchscreen use separate gesture handling. Pointer movement never becomes arrow navigation, a held pointer click never becomes a long press, and wheel events only scroll lists. Touch drags move the viewport; scrollbar drags work with either input. A touch held in place opens Actions. The dedicated session uses flat acceleration and a lower pointer speed.

Keep the Q20 switch routed to the Pi. Caps Lock **off** moves the pointer; Caps Lock **on** changes the keyboard's trackpad into a scroll wheel. That behavior is in the keyboard firmware. Normal text entry remains on the physical keyboard. [Manufacturer's keyboard guide](https://github.com/ZitaoTech/HackberryPiCM5/tree/main/Keyboard)

## Speaker setup

The Hackberry's built-in speakers use an MH-M18 Bluetooth module and amplifier. They are not a wired Pi ALSA sound card. The module normally advertises as **XWF-M18-M28-M38**. [Manufacturer's speaker guide](https://github.com/ZitaoTech/HackberryPiCM5/tree/main/Speakers)

1. Finish any active collection before first-time pairing.
2. Open **Settings → Speakers & audio → Search speakers**.
3. Tap **Choose speaker to pair & connect**, select your internal module and confirm **Pair & connect**.
4. Tap **Check output**, then **Preview**. Check **Mute / unmute** if the output reports muted. Set **Output volume** and **Alert volume** to comfortable levels.
5. Return to **Settings → Alert me about** to preview each category's configured sound.

The image includes `pipewire-alsa`, `pulseaudio-utils`, PipeWire, WirePlumber and Bluetooth audio support. The unchanged Quartermaster ALSA tone player now reaches PipeWire's selected Bluetooth or USB sink. System volume and mute are changed only by explicit controls. Pairing trusts only the selected device. The selected speaker address is stored locally; subsequent app launches reconnect only that previously paired and trusted device.

Discovery runs off the UI thread on its own D-Bus connection and is unavailable during Wardrive/Recon. It releases only its own discovery session. Playback does not stop collection, reset a controller or change Wi-Fi sweep pacing. Physical coexistence and audible output still require a Hackberry test.

## Notifications and battery

Fresh Lite configurations enable every supported notification category. Existing saved lists, tones, mutes, filters and Quiet choices retain the core's existing configuration migration behavior. **Enable all** changes the notification list without overwriting sounds or mutes. It does not enable radio transmission, bypass GPS fix gating or alter scan pacing.

No battery symbol is shown when the OS/fuel gauge supplies no valid reading. The app does not invent a percentage or change the shared touchscreen I2C wiring. When a valid reading exists, the 5% save-and-stop protection remains. On a device without a readable gauge, use its physical battery LEDs and save before shutdown; automatic low-battery protection cannot operate without a reading.

## Verification and acceptance

Tests cover click actions, touch scrolling, pointer holds, stale-screen actions, category/tone selection, configuration recovery, bounded speaker discovery and explicit volume changes. An ARM64 image test plays a generated tone through the default ALSA device and captures nonzero PCM samples from a PipeWire test sink. This establishes software routing, not physical speaker output.

Before accepting on hardware, check all Q20 directions and clicks, touch Back and switches, scroll to both ends, pair the internal speaker, hear the selected caw/siren and other configured sounds, adjust volume, reboot and reconnect. Then record a GPS-gated drive with Wi-Fi/BLE, hear alerts and save the log. Compare reception on the same radios and route; emulator timings are not throughput measurements.

Keep the previous microSD card for rollback. Source, image verification and physical acceptance are separate checks; this candidate is not a claim that every attached adapter or speaker has been tested.
