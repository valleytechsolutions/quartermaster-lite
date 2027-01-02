# How Lite and Typix scan

Version 0.1.6 replaces the channel scheduling of both handheld apps. Logs, GPS rules, alerts and uploads stay with the
pinned Quartermaster core.

## Every channel, every radio, one list

- All Wi-Fi radios share one list of the 2.4, 5 and 6 GHz channels Linux allows. A radio that is free takes the channels
  that are due most, so two adapters never sit on the same channel, and a slow adapter never holds up a fast one.
- A visit covers some channels at a time instead of a whole band. Busy channels are visited more often, and every other
  channel still gets its regular turn.
- From 0.1.8 on, the app measures how long each radio needs to start a scan and to hear one channel. A radio that starts at
  once takes a few channels at a time. One that needs half a second first takes many, so that it does not spend its time
  on starting.
- The adapter with the best ears gets the popular channels. An adapter with an external aerial hears about twice the
  networks of a built-in radio, so from 0.1.9 on it visits channels 1, 6 and 11 and the busy part of 5 GHz, and all of
  6 GHz if the built-in radio has none. The built-in radio takes the quieter channels, and a popular one only when the
  adapter cannot be back in time. Who hears better is measured during the drive: two equal adapters share everything
  evenly, and if the best one stops, the other takes over its channels within seconds.
- The GPS speed sets the rhythm. On a fast road the busy channels come round sooner, because an access point is out of
  earshot after seconds. On foot, or at a red light, the rare channels get more time.
- 6 GHz access points that a 2.4 or 5 GHz beacon names are looked for next, if no radio has heard them yet.
- Linux is asked directly over its nl80211 interface. No `iw` process is started for each scan.
- A channel the adapter refuses is set aside on its own and tried again later. The other channels go on.
- A radio that carries your internet connection scans part of the time, and less when another radio is free. Above about
  7 mph it scans more. After it loses the connection it gets 20 seconds to find it again.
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

## Be a 6 GHz node for a Biscuit or a Dual Band Wardriver

**Nodes → Biscuit node** and **Nodes → JCMK node** let this device scan 6 GHz for another wardriver, which logs everything with
its own GPS. They are Quartermaster's own modes, and the [Biscuit node](https://github.com/valleytechsolutions/Quartermaster/blob/main/docs/guide/biscuit.md)
and [JCMK node](https://github.com/valleytechsolutions/Quartermaster/blob/main/docs/guide/jcmk.md) guides apply here too. You need a
USB adapter with an MT7921AU or MT7925U chip, such as the ALFA AWUS036AXM, that is not connected to a network.

- **Biscuit** (firmware v1.7.0 or newer): set it to **Extended** node mode, start the node here, then search for nodes in the
  Biscuit manager app and add this one. It shows as a Pager. Start the wardrive on the Biscuit.
- **Dual Band Wardriver** (firmware v2.4.1 or newer): set it to **Core** mode with **ESP-NOW encryption off** and start the node
  here. The cores that answer are listed: tap yours. Later starts join it again, and **New core** in the menu forgets it.

On a touch screen, **Start node**, **Stop node** and **New core** are in the menu at the top of the page. The app applies your
country before a node starts and puts it back while the node runs, as in a drive. One node mode runs at a time, and a wardrive or
Recon waits until it is stopped.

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

Nothing here is a drive on a real street. Both tables compare schedules under equal, simulated conditions.

**Linux and its Wi-Fi code are real, the radios and the air are simulated.** A street with about 450 access points on the
three bands, passed at about 30 mph in 45 seconds. The share of passed access points that were heard:

| Scanner | One tri-band radio | Two tri-band radios |
| --- | ---: | ---: |
| Lite 0.1.6 | 85% | 97% |
| Lite 0.1.5 | 52% | 59% |
| Channel hopping, 5 channels a second | 46% | not measured |

**Everything is simulated, with the pace of real radios.** An ALFA tri-band adapter (MT7921AU) on a TypixDeck was timed
with ordinary scans: 0.12 s to start one and 0.06 s for each channel on every band. Other adapters may need longer to start.
0.1.6 and 0.1.7 always scanned for about three quarters of a second at a time, which wastes most of the time of an adapter
that starts slowly. Four minutes at 30 mph, one tri-band radio:

| Schedule | MT7921AU as timed | Start 0.35 s, listening 0.11 s a channel | Start 0.6 s, 0.12 s |
| --- | ---: | ---: | ---: |
| Lite 0.1.8 | 88% | 81% | 74% |
| Lite 0.1.7 | 86% | 72% | 28% |
| Quartermaster 1.5.19 test build, Popular | 84% | 76% | 69% |
| Kismet, one channel after another | 35% | 35% | 35% |

The difference is largest on 6 GHz. With the timed MT7921AU, Lite 0.1.8 hears 63% of the 6 GHz access points, 0.1.7 54% and
the Popular schedule 37%.

**The same with the built-in Wi-Fi at work too.** On a TypixDeck indoors the ALFA heard 15 to 18 networks where the
built-in radio heard 8 to 10, so the built-in one is given 70% of the range here. It scans 60% of the time, as it does on
the road while it carries the internet connection. The CardputerZero schedule has its own 2.4 GHz radio next to the same
adapter:

| Schedule | 30 mph | 56 mph | 6 GHz at 30 mph |
| --- | ---: | ---: | ---: |
| Lite 0.1.9, popular channels for the best ears | 89% | 80% | 67% |
| Lite 0.1.8, every channel for every radio | 84% | 74% | 76% |
| Quartermaster 1.5.19 test build, Popular | 84% | 73% | 37% |

In 0.1.8 the built-in radio took most visits to the popular channels, and what it did not hear there was lost.

A schedule on paper is not a drive: a fair comparison with Kismet or a CardputerZero needs the same receivers, antennas,
route, time and GPS conditions, and has not been made yet.
