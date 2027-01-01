"""Where LoRa is listened to: Meshtastic's modem presets and MeshCore's regional ones, the list Kismet hops too.

LongFast and MeshCore's public setting carry most of the traffic, so they keep two turns in three. The other presets
share the third. Kismet gives every preset the same time. Slots are worked out as Meshtastic's firmware does: the djb2
hash of the preset's name picks one of the channels that fit the region.
"""

import math

from quartermaster.lora import sx1262

# (name its slot is hashed from, kHz, SF, CR)
MESHTASTIC = (("LongTurbo", 500, 11, 8), ("LongSlow", 125, 12, 8), ("LongMod", 125, 11, 8), ("MediumFast", 250, 9, 5),
              ("MediumSlow", 250, 10, 5), ("ShortFast", 250, 7, 5), ("ShortSlow", 250, 8, 5), ("ShortTurbo", 500, 7, 5))
# (name, MHz, kHz, SF, CR)
MESHCORE = {
    "US": (("Narrow", 910.525, 62.5, 7, 5), ("SoCal", 927.875, 62.5, 7, 5), ("Costa Rica", 910.525, 125, 11, 5)),
    "EU_868": (("Narrow", 869.618, 62.5, 8, 8), ("SF7", 869.618, 62.5, 7, 5), ("Czech", 869.432, 62.5, 7, 5),
               ("Legacy", 869.525, 250, 11, 5)),
    "ANZ": (("Default", 915.800, 250, 10, 5), ("Narrow", 916.575, 62.5, 7, 7), ("Mid", 915.075, 125, 9, 5),
            ("SA/WA", 923.125, 62.5, 8, 8)),
    "NZ": (("NZ Narrow", 917.375, 62.5, 7, 5), ("NZ Gisborne", 917.375, 250, 11, 5)),
}


def air(profile):
    """Two settings that hear the same packets. The coding rate travels in the packet itself."""
    return profile.frequency_hz, profile.bandwidth_hz, profile.spreading_factor, profile.sync_word


def _meshtastic(region, name, khz, spreading, coding):
    low, high = sx1262.REGIONS[region]
    slots = int(math.floor((high - low) * 1000.0 / khz + 0.5))
    if slots < 1 or region == "EU_868" and name.endswith("Turbo"):
        return None
    slot = sx1262._djb2(name) % slots
    hz = int(round((low + khz / 2000.0 + slot * khz / 1000.0) * 1e6))
    return sx1262.Profile("meshtastic", name, hz, khz * 1000, spreading, coding, sx1262.MESHTASTIC_SYNC, 16)


def others(country):
    """Every preset of the country's region but the common ones."""
    region = sx1262.COUNTRY_REGION.get(country)
    if region is None:
        return []
    found = [_meshtastic(region, *row) for row in MESHTASTIC]
    found += [sx1262.Profile("meshcore", name, int(round(mhz * 1e6)), int(khz * 1000), sf, cr, sx1262.MESHCORE_SYNC,
                             32 if sf <= 8 else 16) for name, mhz, khz, sf, cr in MESHCORE.get(region, ())]
    seen, out = {air(profile) for profile in sx1262.plan(country)}, []
    for profile in found:
        if profile is not None and air(profile) not in seen:
            seen.add(air(profile))
            out.append(profile)
    return out


def widen(plan, country):
    """A plan of common settings with one of the others after each round of it."""
    plan, extra = list(plan), others(country)
    if not plan or not extra:
        return plan
    return [profile for other in extra for profile in plan + [other]]
