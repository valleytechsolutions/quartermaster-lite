# Aircraft and LoRa for WDGWars and Wardrift

Lite and Typix save the aircraft and the mesh nodes they hear, in a wardrive and outside of one, and upload them to
WDGWars and Wardrift with the keys in **Settings**. WiGLE does not take either.

| Where | Aircraft | LoRa |
| --- | --- | --- |
| Wardrive | Saved with the drive | Saved with the drive |
| **Radio → Aircraft** | Saved when you leave the screen, and every hour | – |
| **Radio → LoRa** | – | Saved when you leave the screen, and every hour |

Each file is a normal log in `~/quartermaster/logs`: `quartermaster_<time>.aircraft.json.gz` or
`quartermaster_<time>.mesh.json.gz`. After a crash or a flat battery the next start finishes it. Nothing is written before
the GPS or the system clock knows the time.

WDGWars puts a mesh node on its map where the node says it is, so it gets only nodes that sent their position. Wardrift
gets every node. Neither site takes raw LoRa packets.

## Their own tabs in Logs

**Logs** has a tab for **Aircraft** and one for **LoRa**. Each row says when the log was started, how many aircraft or nodes
it holds, how many of those are mapped, whether it comes from listening or from a wardrive, for how long it ran, and where
it was uploaded. Tap a row for its report. **Upload all** sends the logs of the tab you are on.

## Settings

- **Save what screens hear**: off keeps the Aircraft and LoRa screens for looking only. Wardrives still save.
- **LoRa channels**: *Every preset* also visits the other Meshtastic and MeshCore presets of your region, one after each
  round of LongFast and MeshCore. *Common only* stays on those two. While sending is on, the LoRa screen stays on them
  too, so that no answer is missed.
- **Raw LoRa packets**: keeps every packet in `~/quartermaster/lora` as a PCAP with LoRaTAP headers, which Wireshark opens,
  and as a `.lora.jsonl` log with your position, the channel and the node. Quartermaster Desktop uses the same log format.
  Message text is never written to the log, but the PCAP holds the packets as they were sent, and anyone with the channel's
  key can read them. These files stay on your device. A new file starts at 64 MB, and recording stops when less than 64 MB
  is free.

## LoRa radios

- A USB LoRa stick with an SX1262, such as the MeshStick and the MeshToad.
- A LoRa board with the [LoRaPipe](https://github.com/krak3n77/lorapipe) firmware, the one Kismet's LoRaPipe source uses.
  Plug it in over USB. It is found within half a minute, once the GPS and the nodes had their look at the port. It only
  listens: Quartermaster never sends with it. Changing its channel takes about two seconds.

One LoRa radio is used at a time, and a stick comes before a board. Boards with the regular Meshtastic or MeshCore
firmware are read by Quartermaster Desktop, not by Lite.

LoRaPipe support was tested with a simulated board. It has not been tried with a real one yet.
