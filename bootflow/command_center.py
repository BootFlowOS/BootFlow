#!/usr/bin/env python3
"""BootFlowOS system command center."""

import subprocess
from pathlib import Path

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, Gio, Gtk

BOOTFLOW_STYLE = {
    "background": "#08090b",
    "surface": "#151217",
    "bronze": "#b97832",
    "gold": "#e1ad62",
    "cyan": "#19c8ff",
    "text": "#f3e4cb",
    "muted": "#aa967b",
}

CSS = b"""
window.bootflow-window {
    background: #08090b;
    color: #f3e4cb;
}
.bootflow-shell {
    background: linear-gradient(145deg, #08090b, #151217);
    border: 1px solid #71441f;
    border-radius: 22px;
    padding: 24px;
}
.bootflow-title {
    color: #e1ad62;
    font-family: serif;
    font-size: 30px;
    font-weight: 800;
    letter-spacing: 2px;
    text-shadow: 0 2px #000000;
}
.bootflow-subtitle {
    color: #19c8ff;
    font-size: 12px;
    font-weight: 700;
    letter-spacing: 4px;
}
.bootflow-divider {
    background: linear-gradient(90deg, transparent, #b97832, #19c8ff, #b97832, transparent);
    min-height: 2px;
}
button.command-tile {
    color: #f3e4cb;
    background: linear-gradient(145deg, #201a18, #0d0e11);
    border: 1px solid #71441f;
    border-radius: 16px;
    box-shadow: 0 5px 12px rgba(0, 0, 0, .55);
    min-height: 112px;
}
button.command-tile:hover {
    color: #ffffff;
    background: #18252b;
    border-color: #19c8ff;
    box-shadow: 0 0 12px rgba(25, 200, 255, .38);
}
button.command-tile image { color: #e1ad62; }
button.command-tile:hover image { color: #19c8ff; }
.command-label { font-weight: 800; letter-spacing: 1px; }
button.bootflow-secondary {
    color: #e1ad62;
    background: #151217;
    border: 1px solid #71441f;
    border-radius: 10px;
    padding: 8px 16px;
}
button.bootflow-secondary:hover { border-color: #19c8ff; color: #19c8ff; }
.bootflow-status { color: #aa967b; font-size: 11px; letter-spacing: 2px; }
"""


def install_style() -> None:
    provider = Gtk.CssProvider()
    provider.load_from_data(CSS)
    Gtk.StyleContext.add_provider_for_display(
        Gdk.Display.get_default(),
        provider,
        Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
    )


class CommandCenter(Gtk.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app)
        self.set_title("BootFlow Command Center")
        self.set_default_size(820, 680)
        self.add_css_class("bootflow-window")

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        root.add_css_class("bootflow-shell")

        title = Gtk.Label(label="BOOTFLOW OS")
        title.add_css_class("bootflow-title")
        root.append(title)

        subtitle = Gtk.Label(label="SYSTEM COMMAND CENTER")
        subtitle.add_css_class("bootflow-subtitle")
        root.append(subtitle)

        divider = Gtk.Separator()
        divider.add_css_class("bootflow-divider")
        root.append(divider)

        grid = Gtk.Grid(
            column_spacing=14,
            row_spacing=14,
            column_homogeneous=True,
            row_homogeneous=True,
            vexpand=True,
        )
        root.append(grid)

        local_weather = Path.home() / ".local/lib/bootflow/widgets/weather.py"
        weather_command = str(local_weather) if local_weather.exists() else "/usr/local/lib/bootflow/widgets/weather.py"
        local_pod = Path.home() / ".local/lib/bootflow/widgets/pod.py"
        pod_command = str(local_pod) if local_pod.exists() else "/usr/local/lib/bootflow/widgets/pod.py"
        local_watchtower = Path.home() / ".local/lib/bootflow/watchtower.py"
        watchtower_command = str(local_watchtower) if local_watchtower.exists() else "/usr/local/lib/bootflow/watchtower.py"
        items = [
            ("SYSTEM STATS", "utilities-system-monitor", "/usr/local/lib/bootflow/widgets/system_stats.py"),
            ("POD", "bootflow-pod", pod_command),
            ("WEATHER", "weather-clear-symbolic", weather_command),
            ("WATCHTOWER", "security-high-symbolic", watchtower_command),
            ("FILES", "org.gnome.Nautilus", "nautilus"),
            ("TERMINAL", "utilities-terminal", "gnome-terminal"),
            ("SETTINGS", "org.gnome.Settings", "gnome-control-center"),
        ]

        for index, (name, icon_name, command) in enumerate(items):
            button = Gtk.Button()
            button.add_css_class("command-tile")
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
            box.set_margin_top(14)
            box.set_margin_bottom(14)
            icon = Gtk.Image.new_from_icon_name(icon_name)
            icon.set_pixel_size(44)
            label = Gtk.Label(label=name)
            label.add_css_class("command-label")
            box.append(icon)
            box.append(label)
            button.set_child(box)
            button.connect("clicked", self.launch, command)
            grid.attach(button, index % 3, index // 3, 1, 1)

        bottom = Gtk.Box(spacing=10, homogeneous=True)
        for label, callback in (
            ("About BootFlow", self.show_about),
            ("System Information", self.system_info),
        ):
            button = Gtk.Button(label=label)
            button.add_css_class("bootflow-secondary")
            button.connect("clicked", callback)
            bottom.append(button)
        root.append(bottom)

        status = Gtk.Label(label="BOOTFLOW NETWORK  •  READY")
        status.add_css_class("bootflow-status")
        root.append(status)
        self.set_child(root)

    def launch(self, _button, command):
        try:
            subprocess.Popen(command.split(), start_new_session=True)
        except Exception as exc:
            dialog = Gtk.AlertDialog(
                message="Unable to launch component",
                detail=str(exc),
            )
            dialog.show(self)

    def show_about(self, *_):
        dialog = Gtk.AboutDialog()
        dialog.set_transient_for(self)
        dialog.set_modal(True)
        dialog.set_program_name("BootFlow OS")
        dialog.set_version("2.0")
        dialog.set_comments("BootFlow desktop environment and system command interface.")
        dialog.present()

    def system_info(self, *_):
        try:
            subprocess.Popen(["gnome-control-center", "system"], start_new_session=True)
        except Exception:
            subprocess.Popen(["gnome-control-center"], start_new_session=True)


class CommandCenterApp(Gtk.Application):
    def __init__(self):
        super().__init__(
            application_id="org.bootflow.CommandCenter",
            flags=Gio.ApplicationFlags.FLAGS_NONE,
        )

    def do_activate(self):
        install_style()
        window = self.props.active_window or CommandCenter(self)
        window.present()


if __name__ == "__main__":
    CommandCenterApp().run()
