# History: search every log

Open **Logs** and tap the search field above the list. History searches every Wi-Fi and Bluetooth log saved on the device,
on Lite and on Typix. It works offline.

| Find a device | Every time and place it was heard |
| :---: | :---: |
| ![Bluetooth devices found by a part of their name](screens/history-search.png) | ![One device on a map, with its visits and the log of each](screens/history-device.png) |
| **Everything heard at one time and place** | **Pick the place on your routes** |
| ![Devices heard within 5 minutes and 100 m, each with its log](screens/history-time-and-place.png) | ![The routes of past drives around the chosen place](screens/history-map.png) |

The pictures show made-up data.

## Find a device

1. Tap the field and type a part of a name or an address, such as `airpods`, `A4:91:B1` or `a491b1`. Several words may be in
   any order. Names a device had in older logs count too.
2. **Bluetooth** or **Wi-Fi** shortens the list. The button at the right changes the order.
3. Tap a device. The page shows when it was first and last heard, a map, and one line for each visit: when, where, how
   strong, and the log it came from.
4. Tap a visit to see it on the map. **Who else was here?** lists everything else heard then and there.
   **Open this log** opens the report on its log.

## Time and place

1. **When**: type a date and time, such as `2026-12-30 18:22` or `Dec 30 6:22 pm`, take a whole log, or go to the end of
   the last drive. ◀ and ▶ step through time. The button beside them sets how many minutes around it count.
2. **Where**: pick a spot on the map of your routes, use where you are now, or type a latitude and longitude. The button
   beside it sets how far around it counts. Leave either one out to search by the other alone.
3. Each line is one device, with the time it was heard, its signal and its log. Tap it for its whole history.

**Times I was here** lists every time your logs put you at the place. When nothing was heard then and there, a button goes
to the closest time something was.

## Good to know

- The place is where you were when you heard the device, not where the device was.
- Phones and many other Bluetooth devices change their address every few minutes. History matches the exact address, so
  such a device shows up as several. The same address is not proof of the same owner.
- The first visit reads every log once, in the background. Later only new logs are read. This waits while a wardrive or
  Recon runs. Deleting a log takes it out of History.
- The searchable copy is `history/index.sqlite3` in the Quartermaster folder. It is never uploaded. It can be deleted: it is
  made again from the logs.
- Aircraft and mesh logs are not searched here.

## Keys

| Key | What it does |
| --- | --- |
| H or / in Logs | Open History |
| ← → | The other search |
| ↑ ↓, Enter | Choose and open |
| S or / | Type a name or address |
| B, O | Wi-Fi or Bluetooth, order of the list |
| T, P | Time, place |
| W, R | Minutes and distance around it |
| , and . | The time before and after |
| L on a device | Open the log of the chosen visit |
