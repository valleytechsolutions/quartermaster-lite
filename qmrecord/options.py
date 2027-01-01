"""The settings of this package, added to Quartermaster's own list so they are saved and shown with the rest."""

from quartermaster.system import config

KEEP, PRESETS, RAW = "record_listening", "lora_presets", "lora_raw"
ITEMS = (
    (KEEP, "Save what screens hear", [(True, "On"), (False, "Off")],
     "Aircraft and LoRa nodes heard on their screens are saved and uploaded to WDGWars and Wardrift, as a wardrive's are."),
    (PRESETS, "LoRa channels", [("all", "Every preset"), ("common", "Common only")],
     "Every preset also visits the other Meshtastic and MeshCore presets, a third of the time. Common stays on LongFast and MeshCore."),
    (RAW, "Raw LoRa packets", [(True, "On"), (False, "Off")],
     "Keeps every LoRa packet as a PCAP for Wireshark, on this device only. It is never uploaded."),
)


def install():
    """Before the settings are loaded. Once."""
    if any(item[0] == KEEP for item in config.SETTINGS):
        return
    entries = next(entries for _, entries in config.SECTIONS if any(entry[0] == "lora" for entry in entries))
    at = next(i for i, entry in enumerate(entries) if entry[0] == "lora") + 1
    entries[at:at] = ITEMS
    config.SETTINGS.extend(ITEMS)
    config.DEFAULTS.update({key: choices[0][0] for key, _, choices, _ in ITEMS})
