"""The HackberryPi CM5's battery, read from its MAX17048 fuel gauge on I2C bus 11 at 0x36.

Quartermaster reads the battery from /sys/class/power_supply. A stock Raspberry Pi OS has no kernel driver for the
HackberryPi's gauge, so Lite reads its registers straight from /dev/i2c-11 (the installer adds the i2c group) and
hands the reading on in Quartermaster's own form, {"percent", "charging"}. Where the system does report a battery,
that reading wins, so a kernel driver added later is used as it is.
"""

import os

GAUGE_BUS, GAUGE_ADDRESS = 11, 0x36
REG_VCELL, REG_SOC, REG_CRATE = 0x02, 0x04, 0x16
I2C_SLAVE = 0x0703


def _word(fd, register):
    """One 16-bit register, high byte first."""
    os.write(fd, bytes([register]))
    data = os.read(fd, 2)
    if len(data) != 2:
        raise OSError("short read from the fuel gauge")
    return data[0] << 8 | data[1]


def from_registers(soc, volts, crate=None):
    """{"percent", "charging"} from the raw state of charge (1/256 % steps), the cell voltage and the charge rate
    (signed, 0.208 % an hour a step), or None when nothing answers like a battery."""
    if not 2.5 <= volts <= 4.5:
        return None
    percent = int(round(max(0.0, min(100.0, soc / 256.0))))
    rate = None
    if crate is not None:
        rate = (crate - 0x10000 if crate >= 0x8000 else crate) * 0.208
    return {"percent": percent, "charging": bool(rate is not None and rate > 0.5 and percent < 99)}


def read_gauge(bus=GAUGE_BUS, address=GAUGE_ADDRESS, word=None):
    fd = None
    if word is None:
        try:
            import fcntl
            fd = os.open("/dev/i2c-%d" % bus, os.O_RDWR)
            fcntl.ioctl(fd, I2C_SLAVE, address)
        except (ImportError, OSError):
            if fd is not None:
                os.close(fd)
            return None
        word = lambda register: _word(fd, register)  # noqa: E731
    try:
        soc = word(REG_SOC)
        volts = word(REG_VCELL) * 78.125e-6
        try:
            crate = word(REG_CRATE)
        except OSError:
            crate = None
    except OSError:
        return None
    finally:
        if fd is not None:
            os.close(fd)
    return from_registers(soc, volts, crate)


def install(power):
    """Make Quartermaster's power.battery() fall back on the gauge. Its battery watch, warnings and safe save at
    an empty battery then work on the HackberryPi as on the Cardputer."""
    system = power.battery
    if getattr(system, "lite", False):
        return

    def battery(*args, **kwargs):
        reading = system(*args, **kwargs)
        return reading if reading is not None else read_gauge()
    battery.lite = True
    power.battery = battery
