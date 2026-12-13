"""Apply the user's selected radio country on the dedicated image."""
from pathlib import Path
import subprocess
import threading

HELPER = Path('/usr/local/libexec/qm-wifi-country')


def apply(app, code):
    if app.wardriving or app.recon_running or getattr(app, '_region_busy', False):
        app.toast('Stop collection before changing the radio country.')
        return
    if len(code) != 2 or not code.isascii() or not code.isalpha() or not code.isupper():
        app.toast('Choose your specific country to configure Wi-Fi.')
        return
    app._region_busy = True

    def worker():
        try:
            result = subprocess.run(['sudo', '-n', str(HELPER), code], capture_output=True, timeout=20)
            ok = result.returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            ok = False

        def finished():
            app._region_busy = False
            from quartermaster.system import hardware
            hardware.forget_radios()
            app.toast('Radio country set. USB radios will refresh.' if ok else
                      'Radio country could not be applied. Check Settings.', seconds=7)
        app.on_screen_thread(finished)

    threading.Thread(target=worker, daemon=True, name='radio-country').start()
