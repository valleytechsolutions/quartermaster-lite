"""Process-local Typix integration; no board firmware or system settings are written."""

import os
from pathlib import Path

SIZE = (1024, 768)
MANAGEMENT_USB = "303a:80c3"
MANAGEMENT_LINK = Path("/dev/typixdeck-esp")
RADIO_SOCKET = "/run/quartermaster-typix/radio.sock"
SCAN_SOCKET = "/run/quartermaster-typix/scan.sock"


def configure():
    """Set private paths before importing the core's module-level defaults."""
    # Debian's ordinary desktop/SSH environment can omit sbin even though iw
    # and ip are installed there. Keep the caller's order, then add missing tools.
    search = (os.environ.get("PATH") or os.defpath).split(os.pathsep)
    for directory in ("/usr/sbin", "/sbin"):
        if directory not in search:
            search.append(directory)
    os.environ["PATH"] = os.pathsep.join(search)
    state = Path(os.environ.get("XDG_STATE_HOME", str(Path.home() / ".local/state")))
    if not state.is_absolute():
        raise ValueError("XDG_STATE_HOME must be absolute")
    root = state / "quartermaster-typix"
    os.environ.setdefault("QM_RADIO_SOCKET", RADIO_SOCKET)
    os.environ.setdefault("QM_SCAN_SOCKET", SCAN_SOCKET)
    for key, relative in (("CONFIG", "config.json"), ("ACCOUNTS", "accounts.json"),
                          ("LORA_IDENTITY", "lora-identity.json"), ("HOME", "data")):
        os.environ.setdefault("QUARTERMASTER_" + key, str(root / relative))
    return root


def management_port(path, hardware, link=MANAGEMENT_LINK):
    path = Path(path)
    try:
        if link.exists() and path.resolve() == link.resolve():
            return True
        return hardware.usb_id_of(path.resolve().name).lower() == MANAGEMENT_USB
    except OSError:
        return False


def install_serial_filter(hardware):
    """Exclude the internal audio/control MCU from shared serial discovery, including hotplug."""
    original = hardware.usb_serial_names
    if getattr(original, "typix", False):
        return

    def external(sys_tty=hardware.SYS_TTY):
        return [name for name in original(sys_tty)
                if hardware.usb_id_of(name, sys_tty).lower() != MANAGEMENT_USB
                and not (MANAGEMENT_LINK.exists()
                         and (Path("/dev") / name).resolve() == MANAGEMENT_LINK.resolve())]

    external.typix = True
    hardware.usb_serial_names = external


def battery(root=Path("/sys/class/power_supply")):
    """Use the vendor kernel driver. Never probe the shared I2C bus directly."""
    from quartermaster.system import power
    return power.battery(root)
