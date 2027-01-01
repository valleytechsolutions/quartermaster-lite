"""What both apps add to Quartermaster's own: aircraft and LoRa are saved outside a wardrive too."""

from functools import partial

from quartermaster.system import faults
from quartermaster.ui import lora_screens
from quartermaster.ui.gfx import GREEN

from qmrecord import airlog, capture, loralog, options

FOLDER = "lora"


class RecordApp:
    """Mixed into an app in front of Quartermaster's."""

    airlog = None

    def __init__(self, *args, **kwargs):
        options.install()
        super().__init__(*args, **kwargs)
        for key in (options.KEEP, options.PRESETS, options.RAW):
            self.cfg.setdefault(key, options.config.DEFAULTS[key])
        make_drive = self.wardrive_factory

        def recording_drive(cfg, gps, **extra):
            # Before the drive looks for unfinished files: these are finished, and not a crash's.
            self.finish_listening()
            extra.setdefault("listener", self._drive_listener)
            return make_drive(cfg, gps, **extra)
        if kwargs.get("wardrive") is None:
            self.wardrive_factory = recording_drive

    def keeps(self, key):
        return self.cfg.get(key, True) is not False

    def _older_files(self):
        """Whether files of an earlier run are being finished now: a new journal would be taken for one of them."""
        return self._finisher is not None and self._finisher.is_alive()

    def _wide_country(self):
        return self.cfg.get("country", "US") if self.cfg.get(options.PRESETS, "all") == "all" else None

    def _capture(self):
        return capture.Capture(self.root / FOLDER, "%s %s" % (self.package or "quartermaster-lite", self.release)) \
            if self.keeps(options.RAW) else None

    def _drive_listener(self, *args, **kwargs):
        return loralog.RecordingListener(*args, **kwargs).record(self._wide_country(), self._capture())

    def _listened(self, what, path, count):
        """A file was saved, on whichever thread finished it."""
        def tell():
            self.toast("Saved %d %s for WDGWars and Wardrift." % (count, what[count != 1]), GREEN, 5)
            self.stale()
            self.uploader.kick()
        self.call_soon(tell)

    def finish_listening(self):
        self._lora_stop()
        if self.airlog is not None:
            self.airlog.finish()

    # Aircraft
    def sky_open(self):
        fresh, viewer = self.sky is None, super().sky_open()
        if fresh and viewer is not None and self.keeps(options.KEEP):
            self.airlog = airlog.AirLog(self.logs_dir, viewer, self.gps, partial(self._listened, ("aircraft", "aircraft")),
                                        self._older_files).start()
        return viewer

    def sky_close(self):
        log, self.airlog = self.airlog, None
        if log is not None:
            log.stop()
        super().sky_close()

    # LoRa
    def lora_plan(self):
        plan = super().lora_plan()
        # While this device takes part in the chat it stays where the answers come.
        if self.cfg.get("lora_listen", "all") != "all" or self.cfg.get("lora_tx") is True:
            return plan
        country = self._wide_country()
        return loralog.channels.widen(plan, country) if country else plan

    def lora_open(self):
        if not self.wardriving and self.lora is None and self.keeps(options.KEEP) and \
                lora_screens.why_quiet(self) is None:
            live = loralog.RecordingSession(self.gps, self.cap.radio, self.lora_plan(), self.logs_dir,
                                            partial(self._listened, ("mesh node", "mesh nodes")), self._older_files)
            live.record(capture=self._capture())
            live.presence = self._lora_presence
            self.lora = live
            self.lora_arm()
            live.begin()
        return super().lora_open()

    def _lora_stop(self):
        live = self.lora
        super()._lora_stop()
        if isinstance(live, loralog.RecordingSession):
            try:
                live.finish()
            except Exception:
                faults.note("Saving what the LoRa screen heard")

    def change(self, key, value):
        super().change(key, value)
        if key in ("lora_tx", options.PRESETS) and self.lora is not None:
            self.lora.replan(self.lora_plan())

    # Life
    def run(self):
        try:
            capture.recover(self.root / FOLDER)
        except OSError:
            faults.note("Finishing the last raw LoRa capture")
        watch = getattr(self.cap, "watch", None)
        if watch is not None:
            watch(wanted=lambda: self.cfg.get("lora", "auto") is not False,
                  gps_source=lambda: self.cfg.get("gps_source", ""))
        try:
            super().run()
        finally:
            if watch is not None:
                self.cap.unwatch()
