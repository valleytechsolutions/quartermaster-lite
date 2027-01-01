# How Lite and Typix scan

Version 0.1.6 replaces the channel scheduling of both handheld apps. Logs, GPS rules, alerts and uploads stay with the
pinned Quartermaster core.

## Every channel, every radio, one list

- All Wi-Fi radios share one list of the 2.4, 5 and 6 GHz channels Linux allows. A radio that is free takes the channels
  that are due most, so two adapters never sit on the same channel, and a slow adapter never holds up a fast one.
- A visit covers a few channels at a time instead of a whole band. Busy channels are visited more often, and every other
  channel still gets its regular turn.
- 6 GHz access points that a 2.4 or 5 GHz beacon announces are looked up next, without waiting for their turn.
- Linux is asked directly over its nl80211 interface. No `iw` process is started for each scan.
- A channel the adapter refuses is set aside on its own and tried again later. The other channels go on.
- A radio that carries your internet connection scans part of the time, and less when another radio is free. After it
  loses the connection it gets 20 seconds to find it again.
- Bluetooth has its receiver open all the time instead of in turns. If the controller does not allow that, the earlier
  BlueZ scan takes over.

## Your country, and why 6 GHz was missing

Linux keeps 6 GHz, and a part of 5 GHz, switched off until it knows the country. Earlier Typix previews asked for the
country but never passed it on to Linux, so a tri-band adapter looked like a dual-band one. The app now applies the
country when it starts, when you change it, and before each drive. **Hardware** shows the country in use. Until you have
chosen one, the app goes by your time zone and offers that country first.

During a drive the app also keeps it. Some devices start with the country of their maker, and Linux returns to that one when
it loses the access point that announced yours. A TypixDeck that starts as China then lost 6 GHz in the middle of a drive. The
app now puts your country back within a second.

Choose the country you are in. Channels that are not allowed there stay off, and an adapter, driver or firmware without
6 GHz support stays without it. If Linux keeps a channel off, the channel picture says so.

If Hardware says **Linux did not take country**, the Wi-Fi rules of the system are missing or not signed for its kernel. This selects the other signed copy on Debian systems:

```sh
sudo apt install wireless-regdb
sudo update-alternatives --set regulatory.db /lib/firmware/regulatory.db-upstream
sudo reboot
```

## USB monitor mode

A USB adapter that only listens (Deep scan, shown as `qmmon0`) no longer scans and finds far fewer networks. From 0.1.7 on
it is always a spare one: the apps never take the last USB adapter for a band, whatever **Settings → USB monitor mode** says.
In 0.1.6, **All USB** and **Debug all USB** took the only tri-band adapter, which also switched off 6 GHz. Off finds the most
networks.

## The channel picture

Wardrive and Recon show every channel as a bar: green for 2.4 GHz, cyan for 5 GHz and violet for 6 GHz in the Dark theme.
A bar is as high as the channel was busy on its last visit and fades with the time since. The light behind the bars is
where each radio listens now. The seconds under a band are the typical time since its channels were last heard.

## The scan service

A small service does the work that needs rights: starting scans, setting the country, and opening the Bluetooth receiver.
It has the CAP_NET_ADMIN and CAP_NET_RAW capabilities only, runs as its own account, starts on demand, and answers only
members of the `quartermaster-radio` group. It listens; it has no command to transmit frames of its own. An active scan
sends the usual probe requests, as every Wi-Fi scan does, and only where Linux permits it.

If the service is missing, the apps fall back to the earlier scanner and **Hardware** says why.

```sh
systemctl status quartermaster-typix-scan.socket     # TypixDeck
systemctl status quartermaster-lite-scan.socket      # HackberryPi and uConsole
```

## What was measured

A simulated street with about 450 access points on the three bands, passed at about 30 mph in 45 seconds. The Linux
Wi-Fi code is real; the radios and the air are simulated. The share of passed access points that were heard:

| Scanner | One tri-band radio | Two tri-band radios |
| --- | ---: | ---: |
| Lite 0.1.6 | 85% | 97% |
| Lite 0.1.5 | 52% | 59% |
| Channel hopping, 5 channels a second | 46% | not measured |

These numbers compare schedules under equal conditions. They are not a measurement on a TypixDeck, and no side-by-side
drive against Kismet or a CardputerZero has been made yet. A fair comparison needs the same receivers,
antennas, route, time and GPS conditions.
