#!/usr/bin/env python3
"""BootFlow Watchtower network IDS and operator-controlled IP isolation."""
from __future__ import annotations

from datetime import datetime
import threading

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, Gio, GLib, Gtk

import watchtower_core as core
import watchtower_sensor as sensor

AUTO_SCAN_SECONDS = 5
ROUTER_CONTROL_URL = "http://tplinkwifi.net/webpages/index.html#accessControl"

BOOTFLOW_STYLE = {
    "background": "#08090b",
    "surface": "#151217",
    "bronze": "#b97832",
    "gold": "#e1ad62",
    "cyan": "#19c8ff",
    "text": "#f3e4cb",
    "muted": "#aa967b",
    "danger": "#ff625f",
}

CSS = b"""
window.bootflow-window { background: #08090b; color: #f3e4cb; }
.bootflow-shell {
  background: linear-gradient(145deg, #08090b, #151217);
  border: 1px solid #71441f; border-radius: 22px; padding: 18px;
}
.bootflow-title { color: #e1ad62; font-family: serif; font-size: 29px; font-weight: 800; letter-spacing: 2px; }
.bootflow-subtitle { color: #19c8ff; font-size: 11px; font-weight: 700; letter-spacing: 3px; }
.bootflow-divider { background: linear-gradient(90deg, transparent, #b97832, #19c8ff, #b97832, transparent); min-height: 2px; }
.status-secure { color: #55d98d; font-size: 24px; font-weight: 900; }
.status-review { color: #e1ad62; font-size: 24px; font-weight: 900; }
.status-alert { color: #ff625f; font-size: 24px; font-weight: 900; }
.mode-pill { color: #19c8ff; background: #10222a; border: 1px solid #137fa1; border-radius: 10px; padding: 5px 12px; font-weight: 800; }
.metric-card { background: linear-gradient(145deg, #201a18, #0d0e11); border: 1px solid #71441f; border-radius: 14px; padding: 12px; }
.metric-value { color: #e1ad62; font-size: 22px; font-weight: 900; }
.metric-name { color: #aa967b; font-size: 10px; letter-spacing: 1px; }
.section-card { background: #0d0e11; border: 1px solid #71441f; border-radius: 15px; padding: 10px; }
.section-title { color: #e1ad62; font-weight: 900; letter-spacing: 2px; }
list { background: transparent; color: #f3e4cb; }
row.device-row, row.event-row, row.blacklist-row { background: #171315; border: 1px solid #392519; border-radius: 10px; margin: 4px; padding: 8px; }
row.device-row:hover, row.event-row:hover, row.blacklist-row:hover, row:selected { background: #18252b; border-color: #19c8ff; }
row.deauthorized-row, row.blacklist-row { background: #2b1012; border-color: #ff625f; }
.primary-line { color: #f3e4cb; font-weight: 800; }
.secondary-line { color: #aa967b; font-size: 11px; }
.trusted { color: #55d98d; font-weight: 800; }
.new { color: #e1ad62; font-weight: 800; }
.unknown { color: #ff625f; font-weight: 800; }
.deauthorized { color: #ff625f; font-weight: 900; }
.blacklist-ip { color: #ff625f; font-weight: 900; }
.online { color: #55d98d; font-weight: 900; }
.offline { color: #aa967b; font-weight: 900; }
.severity-high, .severity-critical { color: #ff625f; font-weight: 900; }
.severity-medium { color: #e1ad62; font-weight: 900; }
.severity-low, .severity-info { color: #19c8ff; font-weight: 900; }
button.action { color: #08090b; background: linear-gradient(90deg, #b97832, #e1ad62); border: 1px solid #f2ca8a; border-radius: 10px; font-weight: 800; padding: 8px 14px; }
button.action:hover { color: #ffffff; background: #137fa1; border-color: #19c8ff; box-shadow: 0 0 10px rgba(25,200,255,.45); }
button.secondary { color: #e1ad62; background: #151217; border: 1px solid #71441f; border-radius: 10px; padding: 8px 12px; }
button.secondary:hover { color: #19c8ff; border-color: #19c8ff; }
button:disabled { opacity: .48; }
.details { color: #f3e4cb; background: #151217; border: 1px solid #392519; border-radius: 10px; padding: 10px; }
.footer { color: #aa967b; font-size: 10px; letter-spacing: 1px; }
scrollbar slider { background: #b97832; min-width: 8px; border-radius: 8px; }
"""


def install_style() -> None:
    provider = Gtk.CssProvider()
    provider.load_from_data(CSS)
    Gtk.StyleContext.add_provider_for_display(
        Gdk.Display.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
    )


def clear_box(box: Gtk.Box | Gtk.ListBox) -> None:
    while child := box.get_first_child():
        box.remove(child)


def format_time(value: str) -> str:
    try:
        return datetime.fromisoformat(value).astimezone().strftime("%b %d  %I:%M:%S %p")
    except (TypeError, ValueError):
        return str(value)


class WatchtowerWindow(Gtk.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app)
        self.set_title("BootFlow Watchtower")
        self.set_default_size(1050, 760)
        self.add_css_class("bootflow-window")
        self.selected_device = None
        self.selected_event = None
        self.selected_blacklist = None
        self.scan_in_progress = False
        core.initialize_database()

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        root.add_css_class("bootflow-shell")

        header = Gtk.Box(spacing=12)
        heading = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True)
        title = Gtk.Label(label="BOOTFLOW WATCHTOWER", xalign=0)
        title.add_css_class("bootflow-title")
        subtitle = Gtk.Label(label="NETWORK INTRUSION DETECTION  •  BASELINE  •  ALERT", xalign=0)
        subtitle.add_css_class("bootflow-subtitle")
        heading.append(title)
        heading.append(subtitle)
        header.append(heading)
        mode = Gtk.Label(label="ACTIVE DEFENSE")
        mode.add_css_class("mode-pill")
        header.append(mode)
        scan = Gtk.Button(label="SCAN NOW")
        scan.add_css_class("action")
        scan.connect("clicked", self.scan_now)
        header.append(scan)
        root.append(header)
        divider = Gtk.Separator()
        divider.add_css_class("bootflow-divider")
        root.append(divider)

        status_bar = Gtk.Box(spacing=12)
        status_caption = Gtk.Label(label="NETWORK STATUS", xalign=0)
        status_caption.add_css_class("section-title")
        status_bar.append(status_caption)
        self.network_status = Gtk.Label(label="INITIALIZING", hexpand=True, xalign=0)
        status_bar.append(self.network_status)
        self.last_scan = Gtk.Label(label="Last scan: Never")
        self.last_scan.add_css_class("secondary-line")
        status_bar.append(self.last_scan)
        root.append(status_bar)

        metrics = Gtk.Grid(column_spacing=10, column_homogeneous=True)
        self.metric_labels = {}
        for column, (key, name) in enumerate((
            ("devices_online", "DEVICES ONLINE"),
            ("devices_trusted", "TRUSTED DEVICES"),
            ("connections_analyzed", "CONNECTIONS ANALYZED · 24H"),
            ("unusual_events", "UNUSUAL EVENTS · 24H"),
            ("threats", "HIGH ALERTS · 24H"),
        )):
            card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
            card.add_css_class("metric-card")
            value = Gtk.Label(label="0")
            value.add_css_class("metric-value")
            label = Gtk.Label(label=name)
            label.add_css_class("metric-name")
            card.append(value)
            card.append(label)
            metrics.attach(card, column, 0, 1, 1)
            self.metric_labels[key] = value
        root.append(metrics)

        content = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL, vexpand=True)
        content.set_position(490)

        device_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        device_card.add_css_class("section-card")
        device_title = Gtk.Label(label="KNOWN DEVICES", xalign=0)
        device_title.add_css_class("section-title")
        device_card.append(device_title)
        device_scroll = Gtk.ScrolledWindow(vexpand=True)
        self.device_list = Gtk.ListBox()
        self.device_list.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.device_list.connect("row-selected", self.device_selected)
        device_scroll.set_child(self.device_list)
        device_card.append(device_scroll)
        device_actions = Gtk.Box(spacing=8)
        trust = Gtk.Button(label="TRUST DEVICE")
        trust.add_css_class("action")
        trust.connect("clicked", self.trust_selected)
        device_actions.append(trust)
        rename = Gtk.Button(label="RENAME DEVICE")
        rename.add_css_class("secondary")
        rename.connect("clicked", self.rename_selected)
        device_actions.append(rename)
        isolate = Gtk.Button(label="BLOCK IP FROM THIS COMPUTER")
        isolate.add_css_class("secondary")
        isolate.connect("clicked", self.isolate_selected)
        device_actions.append(isolate)
        device_card.append(device_actions)
        router_control = Gtk.Button(label="OPEN ROUTER ACCESS CONTROL")
        router_control.add_css_class("secondary")
        router_control.connect("clicked", self.open_router_access_control)
        device_card.append(router_control)
        blacklist_title = Gtk.Label(label="BLACKLISTED IPS", xalign=0)
        blacklist_title.add_css_class("section-title")
        device_card.append(blacklist_title)
        blacklist_scroll = Gtk.ScrolledWindow()
        blacklist_scroll.set_min_content_height(115)
        self.blacklist_list = Gtk.ListBox()
        self.blacklist_list.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.blacklist_list.connect("row-selected", self.blacklist_selected)
        blacklist_scroll.set_child(self.blacklist_list)
        device_card.append(blacklist_scroll)
        reauthorize = Gtk.Button(label="REAUTHORIZE SELECTED IP")
        reauthorize.add_css_class("secondary")
        reauthorize.connect("clicked", self.reauthorize_selected)
        device_card.append(reauthorize)
        content.set_start_child(device_card)

        event_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        event_card.add_css_class("section-card")
        event_title = Gtk.Label(label="EVENT TIMELINE", xalign=0)
        event_title.add_css_class("section-title")
        event_card.append(event_title)
        event_scroll = Gtk.ScrolledWindow(vexpand=True)
        self.event_list = Gtk.ListBox()
        self.event_list.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.event_list.connect("row-selected", self.event_selected)
        event_scroll.set_child(self.event_list)
        event_card.append(event_scroll)
        self.details = Gtk.Label(label="Select an event to review evidence.", xalign=0, wrap=True)
        self.details.add_css_class("details")
        event_card.append(self.details)
        investigate = Gtk.Button(label="INVESTIGATE")
        investigate.add_css_class("secondary")
        investigate.connect("clicked", self.investigate_selected)
        event_card.append(investigate)
        content.set_end_child(event_card)
        root.append(content)

        self.footer = Gtk.Label(label="HOST FIREWALL  •  ROUTER ACCESS CONTROL REQUIRES OPERATOR CONFIRMATION")
        self.footer.add_css_class("footer")
        root.append(self.footer)
        self.set_child(root)
        self.refresh()
        self.periodic_scan()
        GLib.timeout_add_seconds(AUTO_SCAN_SECONDS, self.periodic_scan)

    def periodic_scan(self):
        self.start_scan(user_requested=False)
        return GLib.SOURCE_CONTINUE

    def scan_now(self, *_):
        self.start_scan(user_requested=True)

    def start_scan(self, user_requested: bool) -> None:
        if self.scan_in_progress:
            if user_requested:
                self.footer.set_text("NETWORK SCAN ALREADY IN PROGRESS")
            return
        self.scan_in_progress = True
        self.footer.set_text("NETWORK DISCOVERY IN PROGRESS…")
        threading.Thread(target=self._scan_worker, daemon=True).start()

    def _scan_worker(self) -> None:
        error = None
        try:
            sensor.scan_once()
        except Exception as exc:
            error = str(exc)
        GLib.idle_add(self._scan_finished, error)

    def _scan_finished(self, error: str | None):
        self.scan_in_progress = False
        if error:
            self.footer.set_text(f"SENSOR ERROR  •  {error}")
        else:
            self.footer.set_text(
                "AUTO-SCAN ACTIVE  •  EVERY 5 SECONDS  •  DEAUTHORIZED IPS REMAIN BLOCKED"
            )
        self.refresh()
        return GLib.SOURCE_REMOVE

    def refresh(self):
        summary = core.dashboard_summary()
        status = summary["network_status"]
        self.network_status.set_text(status)
        for css_class in ("status-secure", "status-review", "status-alert"):
            self.network_status.remove_css_class(css_class)
        self.network_status.add_css_class({"SECURE": "status-secure", "REVIEW": "status-review"}.get(status, "status-alert"))
        self.last_scan.set_text(f"Last scan: {format_time(summary['last_scan'])}")
        for key, label in self.metric_labels.items():
            label.set_text(f"{summary[key]:,}")
        self.rebuild_devices(core.list_devices())
        self.rebuild_blacklist(core.list_blacklist())
        self.rebuild_events(core.list_events(limit=75))

    def rebuild_devices(self, devices):
        wanted_device_key = self.selected_device["device_key"] if self.selected_device else None
        clear_box(self.device_list)
        if not devices:
            self.selected_device = None
            self.device_list.append(Gtk.Label(label="No devices observed yet. Run a scan.", xalign=0))
            return
        selected_row = None
        for device in devices:
            row = Gtk.ListBoxRow()
            row.device = device
            box = Gtk.Box(spacing=10)
            text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True)
            primary = Gtk.Label(label=device["label"] or device["ip"], xalign=0)
            primary.add_css_class("primary-line")
            secondary = Gtk.Label(
                label=f"{device['ip']}  •  {device['mac'] or 'MAC unavailable'}  •  {device['interface'] or 'interface unknown'}",
                xalign=0,
            )
            secondary.add_css_class("secondary-line")
            text.append(primary)
            text.append(secondary)
            availability = "ONLINE" if device["online"] else "OFFLINE"
            state = Gtk.Label(label=availability + f"  •  {device['status']}")
            state.add_css_class(availability.lower())
            state.add_css_class(device["status"].lower())
            box.append(text)
            box.append(state)
            row.set_child(box)
            row.add_css_class("device-row")
            if device["status"] == "DEAUTHORIZED":
                row.add_css_class("deauthorized-row")
            self.device_list.append(row)
            if device["device_key"] == wanted_device_key:
                selected_row = row
        if selected_row:
            self.device_list.select_row(selected_row)
        else:
            self.selected_device = None

    def rebuild_blacklist(self, blocked):
        wanted_blacklist_ip = self.selected_blacklist["ip"] if self.selected_blacklist else None
        clear_box(self.blacklist_list)
        if not blocked:
            self.selected_blacklist = None
            self.blacklist_list.append(Gtk.Label(label="No IP addresses are deauthorized.", xalign=0))
            return
        selected_row = None
        for item in blocked:
            row = Gtk.ListBoxRow()
            row.blocked = item
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            address = Gtk.Label(label=item["ip"], xalign=0)
            address.add_css_class("blacklist-ip")
            label = Gtk.Label(
                label=f"{item['label'] or item['device_key']}  •  BLOCKED FROM THIS COMPUTER  •  {format_time(item['deauthorized_at'])}",
                xalign=0,
            )
            label.add_css_class("secondary-line")
            box.append(address)
            box.append(label)
            row.set_child(box)
            row.add_css_class("blacklist-row")
            self.blacklist_list.append(row)
            if item["ip"] == wanted_blacklist_ip:
                selected_row = row
        if selected_row:
            self.blacklist_list.select_row(selected_row)
        else:
            self.selected_blacklist = None

    def rebuild_events(self, events):
        clear_box(self.event_list)
        if not events:
            self.event_list.append(Gtk.Label(label="No security events recorded.", xalign=0))
            return
        for event in events:
            row = Gtk.ListBoxRow()
            row.event = event
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            top = Gtk.Box(spacing=8)
            severity = Gtk.Label(label=event["severity"])
            severity.add_css_class(f"severity-{event['severity'].lower()}")
            summary = Gtk.Label(label=event["summary"], xalign=0, hexpand=True, ellipsize=3)
            summary.add_css_class("primary-line")
            top.append(severity)
            top.append(summary)
            stamp = Gtk.Label(label=format_time(event["occurred_at"]), xalign=0)
            stamp.add_css_class("secondary-line")
            box.append(top)
            box.append(stamp)
            row.set_child(box)
            row.add_css_class("event-row")
            self.event_list.append(row)

    def device_selected(self, _listbox, row):
        self.selected_device = getattr(row, "device", None) if row else None

    def blacklist_selected(self, _listbox, row):
        self.selected_blacklist = getattr(row, "blocked", None) if row else None

    def event_selected(self, _listbox, row):
        self.selected_event = getattr(row, "event", None) if row else None
        if self.selected_event:
            event = self.selected_event
            state = "INVESTIGATED" if event["investigated"] else "OPEN"
            self.details.set_text(
                f"{event['severity']}  •  {event['kind']}  •  {state}\n"
                f"{event['summary']}\n{event['details']}"
            )

    def show_notice(self, title: str, message: str) -> None:
        dialog = Gtk.Window(title=title, transient_for=self, modal=True)
        dialog.set_default_size(460, -1)
        shell = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL, spacing=12,
            margin_top=18, margin_bottom=18, margin_start=18, margin_end=18,
        )
        text = Gtk.Label(label=message, xalign=0, wrap=True)
        text.add_css_class("details")
        okay = Gtk.Button(label="OK")
        okay.add_css_class("action")
        okay.set_halign(Gtk.Align.END)
        okay.connect("clicked", lambda *_: dialog.close())
        shell.append(text)
        shell.append(okay)
        dialog.set_child(shell)
        dialog.present()

    def rename_selected(self, *_):
        if not self.selected_device:
            self.footer.set_text("SELECT A DEVICE BEFORE RENAMING IT")
            return
        dialog = Gtk.Window(title="Rename Known Device", transient_for=self, modal=True)
        dialog.set_default_size(420, -1)
        shell = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=12,
            margin_top=18,
            margin_bottom=18,
            margin_start=18,
            margin_end=18,
        )
        prompt = Gtk.Label(
            label=f"Friendly name for {self.selected_device['ip']}", xalign=0
        )
        prompt.add_css_class("section-title")
        entry = Gtk.Entry()
        entry.set_text(self.selected_device["label"] or "")
        entry.set_placeholder_text("Example: Living Room TV")
        actions = Gtk.Box(spacing=8, halign=Gtk.Align.END)
        cancel = Gtk.Button(label="CANCEL")
        cancel.add_css_class("secondary")
        cancel.connect("clicked", lambda *_: dialog.close())
        save = Gtk.Button(label="SAVE NAME")
        save.add_css_class("action")
        save.connect("clicked", self.save_device_name, entry, dialog)
        entry.connect("activate", self.save_device_name, entry, dialog)
        actions.append(cancel)
        actions.append(save)
        shell.append(prompt)
        shell.append(entry)
        shell.append(actions)
        dialog.set_child(shell)
        dialog.present()
        entry.grab_focus()

    def save_device_name(self, _widget, entry, dialog):
        name = entry.get_text().strip()
        if not name:
            self.footer.set_text("DEVICE NAME CANNOT BE EMPTY")
            return
        core.rename_device(core.DEFAULT_DB, self.selected_device["device_key"], name)
        dialog.close()
        self.footer.set_text(f"DEVICE RENAMED  •  {name}")
        self.refresh()

    def trust_selected(self, *_):
        if not self.selected_device:
            self.footer.set_text("SELECT A DEVICE BEFORE CHANGING TRUST STATUS")
            return
        if self.selected_device["status"] == "DEAUTHORIZED":
            self.footer.set_text("REAUTHORIZE THIS IP FROM THE BLACKLIST BEFORE TRUSTING IT")
            return
        core.trust_device(core.DEFAULT_DB, self.selected_device["device_key"])
        self.footer.set_text(f"TRUSTED DEVICE  •  {self.selected_device['ip']}")
        self.refresh()

    def isolate_selected(self, *_):
        if not self.selected_device:
            self.footer.set_text("SELECT A DEVICE ROW FIRST")
            self.show_notice("Selection Required", "SELECT A DEVICE ROW FIRST")
            return
        if self.selected_device["status"] == "DEAUTHORIZED":
            self.footer.set_text("THIS DEVICE IP IS ALREADY DEAUTHORIZED")
            return
        ip = self.selected_device["ip"]
        dialog = Gtk.Window(title="Confirm IP Isolation", transient_for=self, modal=True)
        dialog.set_default_size(480, -1)
        shell = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL, spacing=12,
            margin_top=18, margin_bottom=18, margin_start=18, margin_end=18,
        )
        warning = Gtk.Label(
            label=(
                f"BLOCK {ip} FROM THIS COMPUTER?\n\n"
                "This host firewall blocks traffic only between this computer and the exact IP. "
                "It does not disconnect the device from the router, LAN, or Internet. "
                "Use OPEN ROUTER ACCESS CONTROL for whole-network blocking. The host block "
                "remains until REAUTHORIZE SELECTED IP is pressed."
            ),
            xalign=0, wrap=True,
        )
        warning.add_css_class("deauthorized")
        actions = Gtk.Box(spacing=8, halign=Gtk.Align.END)
        cancel = Gtk.Button(label="CANCEL")
        cancel.add_css_class("secondary")
        cancel.connect("clicked", lambda *_: dialog.close())
        confirm = Gtk.Button(label="BLOCK ON THIS COMPUTER")
        confirm.add_css_class("action")
        confirm.connect("clicked", self.confirm_isolation, dialog)
        actions.append(cancel)
        actions.append(confirm)
        shell.append(warning)
        shell.append(actions)
        dialog.set_child(shell)
        dialog.present()

    def confirm_isolation(self, _button, dialog):
        device_key = self.selected_device["device_key"]
        ip = self.selected_device["ip"]
        dialog.close()
        self.footer.set_text(f"AUTHORIZATION REQUIRED  •  BLOCKING {ip} IN + OUT")
        threading.Thread(
            target=self._isolation_worker, args=(device_key, ip), daemon=True
        ).start()

    def _isolation_worker(self, device_key, ip):
        error = None
        try:
            core.isolate_device(core.DEFAULT_DB, device_key)
        except Exception as exc:
            error = str(exc)
        GLib.idle_add(self._firewall_finished, "DEAUTHORIZED", ip, error)

    def reauthorize_selected(self, *_):
        if not self.selected_blacklist:
            self.footer.set_text("SELECT A BLACKLISTED IP ROW FIRST")
            self.show_notice("Selection Required", "SELECT A BLACKLISTED IP ROW FIRST")
            return
        ip = self.selected_blacklist["ip"]
        self.footer.set_text(f"AUTHORIZATION REQUIRED  •  REAUTHORIZING {ip}")
        threading.Thread(target=self._reauthorize_worker, args=(ip,), daemon=True).start()

    def open_router_access_control(self, *_):
        if not self.selected_device:
            self.footer.set_text("SELECT A DEVICE ROW FIRST")
            self.show_notice("Selection Required", "SELECT A DEVICE ROW FIRST")
            return
        device = self.selected_device
        try:
            Gio.AppInfo.launch_default_for_uri(ROUTER_CONTROL_URL, None)
        except GLib.Error as exc:
            self.footer.set_text(f"ROUTER PAGE ERROR  •  {exc.message}")
            self.show_notice("Router Page Error", exc.message)
            return
        self.footer.set_text(
            f"ROUTER ACCESS CONTROL OPENED  •  CONFIRM {device['label'] or device['ip']}  •  "
            f"{device['ip']}  •  {device['mac'] or 'MAC unavailable'}"
        )

    def _reauthorize_worker(self, ip):
        error = None
        try:
            core.reauthorize_ip(core.DEFAULT_DB, ip)
        except Exception as exc:
            error = str(exc)
        GLib.idle_add(self._firewall_finished, "REAUTHORIZED", ip, error)

    def _firewall_finished(self, action, ip, error):
        if error:
            self.footer.set_text(f"FIREWALL ERROR  •  {error}")
        else:
            self.footer.set_text(f"IP {action}  •  {ip}")
        self.refresh()
        return GLib.SOURCE_REMOVE

    def investigate_selected(self, *_):
        if not self.selected_event:
            self.footer.set_text("SELECT AN EVENT TO INVESTIGATE")
            return
        core.mark_investigated(core.DEFAULT_DB, self.selected_event["id"])
        self.footer.set_text("EVENT MARKED INVESTIGATED  •  EVIDENCE RETAINED")
        self.refresh()


class WatchtowerApp(Gtk.Application):
    def __init__(self):
        super().__init__(application_id="org.bootflow.Watchtower")

    def do_activate(self):
        install_style()
        window = self.props.active_window or WatchtowerWindow(self)
        window.present()


if __name__ == "__main__":
    WatchtowerApp().run()
