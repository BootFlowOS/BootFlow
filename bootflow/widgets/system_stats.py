#!/usr/bin/env python3

import gi
gi.require_version("Gtk", "4.0")

from gi.repository import Gtk, GLib
import psutil
import time

class StatsWindow(Gtk.ApplicationWindow):

    def __init__(self, app):
        super().__init__(application=app)

        self.set_title("BootFlow System Stats")
        self.set_default_size(345, 390)

        root = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=11
        )

        root.set_margin_top(15)
        root.set_margin_bottom(15)
        root.set_margin_start(15)
        root.set_margin_end(15)

        title = Gtk.Label()
        title.set_markup(
            "<span size='13500' weight='bold'>"
            "SYSTEM STATS"
            "</span>"
        )

        root.append(title)

        self.cpu_label = Gtk.Label(xalign=0)
        self.cpu_bar = Gtk.ProgressBar()

        self.ram_label = Gtk.Label(xalign=0)
        self.ram_bar = Gtk.ProgressBar()

        self.disk_label = Gtk.Label(xalign=0)
        self.disk_bar = Gtk.ProgressBar()

        self.net_label = Gtk.Label(xalign=0)
        self.uptime_label = Gtk.Label(xalign=0)

        for widget in [
            self.cpu_label,
            self.cpu_bar,
            self.ram_label,
            self.ram_bar,
            self.disk_label,
            self.disk_bar,
            self.net_label,
            self.uptime_label,
        ]:
            root.append(widget)

        self.set_child(root)

        self.last_net = psutil.net_io_counters()
        self.last_time = time.time()

        self.refresh()
        GLib.timeout_add_seconds(1, self.refresh)

    def refresh(self):

        cpu = psutil.cpu_percent()
        mem = psutil.virtual_memory()
        disk = psutil.disk_usage("/")

        now_net = psutil.net_io_counters()
        now = time.time()

        elapsed = max(now - self.last_time, 0.01)

        rx = (
            now_net.bytes_recv -
            self.last_net.bytes_recv
        ) / elapsed

        tx = (
            now_net.bytes_sent -
            self.last_net.bytes_sent
        ) / elapsed

        self.last_net = now_net
        self.last_time = now

        uptime = int(time.time() - psutil.boot_time())

        hours = uptime // 3600
        minutes = (uptime % 3600) // 60

        self.cpu_label.set_text(
            f"CPU Usage: {cpu:.1f}%"
        )

        self.cpu_bar.set_fraction(cpu / 100)

        self.ram_label.set_text(
            f"RAM Usage: {mem.percent:.1f}% "
            f"({mem.used / 1024**3:.1f} / "
            f"{mem.total / 1024**3:.1f} GB)"
        )

        self.ram_bar.set_fraction(mem.percent / 100)

        self.disk_label.set_text(
            f"Disk Usage: {disk.percent:.1f}% "
            f"({disk.used / 1024**3:.1f} / "
            f"{disk.total / 1024**3:.1f} GB)"
        )

        self.disk_bar.set_fraction(disk.percent / 100)

        self.net_label.set_text(
            "Network\n"
            f"Download: {rx / 1024:.1f} KB/s\n"
            f"Upload:   {tx / 1024:.1f} KB/s"
        )

        self.uptime_label.set_text(
            f"Uptime: {hours}h {minutes}m"
        )

        return True


class App(Gtk.Application):

    def __init__(self):
        super().__init__(
            application_id="org.bootflow.SystemStats"
        )

    def do_activate(self):
        StatsWindow(self).present()


App().run()
