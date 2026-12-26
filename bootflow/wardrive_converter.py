#!/usr/bin/env python3
"""BootFlowOS offline wardriving log converter."""
from __future__ import annotations

import argparse
import threading
from pathlib import Path

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, Gio, GLib, Gtk

from wardrive_converter_core import SUPPORTED_OUTPUTS, convert_file

DOWNLOADS = Path.home() / "Downloads"
FORMAT_KEYS = list(SUPPORTED_OUTPUTS)

BOOTFLOW_STYLE = {
    "background": "#08090b",
    "surface": "#151217",
    "bronze": "#b97832",
    "gold": "#e1ad62",
    "cyan": "#19c8ff",
    "text": "#f3e4cb",
}

CSS = b"""
window.bootflow-window { background: #08090b; color: #f3e4cb; }
.bootflow-shell {
  background: linear-gradient(145deg, #08090b, #151217);
  border: 1px solid #71441f; border-radius: 22px; padding: 22px;
}
.bootflow-title { color: #e1ad62; font-family: serif; font-size: 30px; font-weight: 800; letter-spacing: 2px; }
.bootflow-subtitle { color: #19c8ff; font-size: 11px; font-weight: 700; letter-spacing: 3px; }
.bootflow-divider { background: linear-gradient(90deg, transparent, #b97832, #19c8ff, #b97832, transparent); min-height: 2px; }
.converter-card { background: #0d0e11; border: 1px solid #71441f; border-radius: 16px; padding: 18px; }
.section-title { color: #e1ad62; font-weight: 900; letter-spacing: 1px; }
.file-name { color: #f3e4cb; background: #151217; border: 1px solid #392519; border-radius: 10px; padding: 12px; }
.status { color: #19c8ff; background: #10222a; border: 1px solid #137fa1; border-radius: 10px; padding: 12px; }
.help { color: #aa967b; font-size: 11px; }
button.action { color: #08090b; background: linear-gradient(90deg, #b97832, #e1ad62); border: 1px solid #f2ca8a; border-radius: 10px; font-weight: 800; padding: 10px 16px; }
button.action:hover { color: white; background: #137fa1; border-color: #19c8ff; }
button.secondary { color: #e1ad62; background: #151217; border: 1px solid #71441f; border-radius: 10px; padding: 10px 14px; }
button.secondary:hover { color: #19c8ff; border-color: #19c8ff; }
dropdown { color: #f3e4cb; background: #151217; border: 1px solid #71441f; border-radius: 10px; padding: 8px; }
"""


def install_style() -> None:
    provider = Gtk.CssProvider()
    provider.load_from_data(CSS)
    Gtk.StyleContext.add_provider_for_display(
        Gdk.Display.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
    )


class ConverterWindow(Gtk.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app)
        self.set_title("BootFlow Wardrive Converter")
        self.set_default_size(680, 560)
        self.add_css_class("bootflow-window")
        self.source_path: Path | None = None
        self.last_output: Path | None = None

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=13)
        root.add_css_class("bootflow-shell")
        title = Gtk.Label(label="WARDRIVE FILE CONVERTER", xalign=0)
        title.add_css_class("bootflow-title")
        root.append(title)
        subtitle = Gtk.Label(label="OFFLINE  •  MULTI-FORMAT  •  DOWNLOADS", xalign=0)
        subtitle.add_css_class("bootflow-subtitle")
        root.append(subtitle)
        divider = Gtk.Separator()
        divider.add_css_class("bootflow-divider")
        root.append(divider)

        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=11)
        card.add_css_class("converter-card")
        source_title = Gtk.Label(label="1  SELECT WARDRIVE LOG", xalign=0)
        source_title.add_css_class("section-title")
        card.append(source_title)
        choose_row = Gtk.Box(spacing=10)
        choose = Gtk.Button(label="CHOOSE FILE")
        choose.add_css_class("secondary")
        choose.connect("clicked", self.choose_file)
        choose_row.append(choose)
        self.file_label = Gtk.Label(label="No file selected", xalign=0, hexpand=True, ellipsize=3)
        self.file_label.add_css_class("file-name")
        choose_row.append(self.file_label)
        card.append(choose_row)

        format_title = Gtk.Label(label="2  CHOOSE OUTPUT FORMAT", xalign=0)
        format_title.add_css_class("section-title")
        card.append(format_title)
        self.format_dropdown = Gtk.DropDown.new_from_strings(list(SUPPORTED_OUTPUTS.values()))
        self.format_dropdown.set_selected(0)
        card.append(self.format_dropdown)

        self.convert_button = Gtk.Button(label="CONVERT TO DOWNLOADS")
        self.convert_button.add_css_class("action")
        self.convert_button.set_sensitive(False)
        self.convert_button.connect("clicked", self.start_conversion)
        card.append(self.convert_button)
        root.append(card)

        self.status = Gtk.Label(
            label=f"Ready. Converted files save automatically in {DOWNLOADS}",
            xalign=0, wrap=True, selectable=True,
        )
        self.status.add_css_class("status")
        root.append(self.status)
        open_downloads = Gtk.Button(label="OPEN DOWNLOADS FOLDER")
        open_downloads.add_css_class("secondary")
        open_downloads.connect("clicked", self.open_downloads)
        root.append(open_downloads)
        help_text = Gtk.Label(
            label="INPUT: WiGLE/Bruce CSV, Kismet CSV/NetXML, KML/KMZ, GeoJSON, GPX, and common CSV logs.\nOUTPUT: WDGWars, WiGLE, standard CSV, Kismet CSV, KML, GeoJSON, or GPX. Conversion stays on this computer.",
            xalign=0, wrap=True,
        )
        help_text.add_css_class("help")
        root.append(help_text)
        self.set_child(root)

    def choose_file(self, *_args) -> None:
        dialog = Gtk.FileDialog(title="Select a wardriving log")
        file_filter = Gtk.FileFilter()
        file_filter.set_name("Wardriving logs")
        for pattern in ("*.csv", "*.log", "*.txt", "*.xml", "*.netxml", "*.gpsxml", "*.kml", "*.kmz", "*.json", "*.geojson", "*.gpx"):
            file_filter.add_pattern(pattern)
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(file_filter)
        dialog.set_filters(filters)
        dialog.open(self, None, self.file_chosen)

    def file_chosen(self, dialog, result) -> None:
        try:
            selected = dialog.open_finish(result)
        except GLib.Error:
            return
        path = selected.get_path()
        if not path:
            self.show_error("The selected file is not available as a local file.")
            return
        self.source_path = Path(path)
        self.file_label.set_text(self.source_path.name)
        self.convert_button.set_sensitive(True)
        self.status.set_text(f"Selected: {self.source_path}\nChoose a format, then convert.")

    def start_conversion(self, *_args) -> None:
        if not self.source_path:
            self.show_error("Select a wardriving log first.")
            return
        index = int(self.format_dropdown.get_selected())
        output_format = FORMAT_KEYS[index]
        self.convert_button.set_sensitive(False)
        self.status.set_text(f"Converting {self.source_path.name}…")
        threading.Thread(target=self.convert_worker, args=(self.source_path, output_format), daemon=True).start()

    def convert_worker(self, source: Path, output_format: str) -> None:
        try:
            output, count = convert_file(source, output_format, DOWNLOADS)
        except Exception as exc:
            GLib.idle_add(self.conversion_failed, str(exc))
            return
        GLib.idle_add(self.conversion_finished, output, count)

    def conversion_finished(self, output: Path, count: int) -> bool:
        self.last_output = output
        self.convert_button.set_sensitive(True)
        self.status.set_text(f"CONVERSION COMPLETE  •  {count:,} records\nSaved to: {output}")
        return False

    def conversion_failed(self, message: str) -> bool:
        self.convert_button.set_sensitive(True)
        self.status.set_text(f"CONVERSION FAILED\n{message}")
        self.show_error(message)
        return False

    def show_error(self, message: str) -> None:
        Gtk.AlertDialog(message="Wardrive conversion problem", detail=message).show(self)

    def open_downloads(self, *_args) -> None:
        DOWNLOADS.mkdir(parents=True, exist_ok=True)
        Gio.AppInfo.launch_default_for_uri(DOWNLOADS.as_uri(), None)


class ConverterApp(Gtk.Application):
    def __init__(self):
        super().__init__(application_id="org.bootflow.WardriveConverter")

    def do_activate(self):
        install_style()
        window = self.props.active_window or ConverterWindow(self)
        window.present()


def main() -> int:
    parser = argparse.ArgumentParser(description="Convert wardriving logs offline")
    parser.add_argument("--convert", type=Path, help="source wardriving file")
    parser.add_argument("--format", choices=FORMAT_KEYS, default="wdgwars")
    parser.add_argument("--downloads", type=Path, default=DOWNLOADS)
    args = parser.parse_args()
    if args.convert:
        output, _count = convert_file(args.convert, args.format, args.downloads)
        print(output)
        return 0
    return ConverterApp().run()


if __name__ == "__main__":
    raise SystemExit(main())
