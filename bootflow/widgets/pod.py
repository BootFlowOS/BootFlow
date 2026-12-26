#!/usr/bin/env python3
"""BootFlowOS Plan • Organize • Deploy task board."""

import json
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
window.bootflow-window { background: #08090b; color: #f3e4cb; }
.bootflow-shell {
    background: linear-gradient(145deg, #08090b, #151217);
    border: 1px solid #71441f;
    border-radius: 22px;
    padding: 20px;
}
.bootflow-title {
    color: #e1ad62;
    font-family: serif;
    font-size: 30px;
    font-weight: 800;
    letter-spacing: 2px;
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
.entry-panel {
    background: linear-gradient(145deg, #201a18, #0d0e11);
    border: 1px solid #71441f;
    border-radius: 14px;
    padding: 10px;
}
entry.pod-entry {
    color: #f3e4cb;
    background: #0d0e11;
    border: 1px solid #71441f;
    border-radius: 10px;
    caret-color: #19c8ff;
    padding: 10px;
}
entry.pod-entry:focus {
    border-color: #19c8ff;
    box-shadow: 0 0 9px rgba(25, 200, 255, .4);
}
button.pod-add {
    color: #08090b;
    background: linear-gradient(90deg, #b97832, #e1ad62);
    border: 1px solid #f2ca8a;
    border-radius: 10px;
    font-weight: 800;
    padding: 10px 18px;
}
button.pod-add:hover {
    color: #ffffff;
    background: #137fa1;
    border-color: #19c8ff;
    box-shadow: 0 0 10px rgba(25, 200, 255, .45);
}
.pod-list-card {
    background: #0d0e11;
    border: 1px solid #71441f;
    border-radius: 16px;
    padding: 8px;
}
list { background: transparent; color: #f3e4cb; }
row.pod-row {
    color: #f3e4cb;
    background: #171315;
    border: 1px solid #392519;
    border-radius: 11px;
    margin: 5px;
    padding: 10px;
}
row.pod-row:hover { border-color: #b97832; background: #201a18; }
checkbutton check {
    color: #08090b;
    background: #0d0e11;
    border: 1px solid #b97832;
    border-radius: 5px;
}
checkbutton check:checked { color: #08090b; background: #19c8ff; border-color: #19c8ff; }
.task-complete { color: #aa967b; text-decoration-line: line-through; }
button.pod-delete {
    color: #e1ad62;
    background: #151217;
    border: 1px solid #71441f;
    border-radius: 8px;
    padding: 6px 10px;
}
button.pod-delete:hover { color: #ffffff; background: #7b2f2f; border-color: #df6a6a; }
.pod-status { color: #aa967b; font-size: 11px; letter-spacing: 2px; }
.empty-state { color: #aa967b; font-style: italic; padding: 30px; }
scrollbar slider { background: #b97832; min-width: 8px; border-radius: 8px; }
"""

DATA = Path.home() / ".local/share/bootflow/pod.json"
DATA.parent.mkdir(parents=True, exist_ok=True)


def install_style() -> None:
    provider = Gtk.CssProvider()
    provider.load_from_data(CSS)
    Gtk.StyleContext.add_provider_for_display(
        Gdk.Display.get_default(),
        provider,
        Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
    )


def load_tasks():
    try:
        tasks = json.loads(DATA.read_text())
        return tasks if isinstance(tasks, list) else []
    except Exception:
        return []


def save_tasks(tasks):
    DATA.write_text(json.dumps(tasks, indent=2))


class PodWindow(Gtk.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app)
        self.set_title("BootFlow POD")
        self.set_default_size(570, 680)
        self.add_css_class("bootflow-window")
        self.tasks = load_tasks()

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=13)
        root.add_css_class("bootflow-shell")

        title = Gtk.Label(label="BOOTFLOW POD")
        title.add_css_class("bootflow-title")
        root.append(title)
        subtitle = Gtk.Label(label="PLAN  •  ORGANIZE  •  DEPLOY")
        subtitle.add_css_class("bootflow-subtitle")
        root.append(subtitle)
        divider = Gtk.Separator()
        divider.add_css_class("bootflow-divider")
        root.append(divider)

        entry_box = Gtk.Box(spacing=9)
        entry_box.add_css_class("entry-panel")
        self.entry = Gtk.Entry(hexpand=True)
        self.entry.add_css_class("pod-entry")
        self.entry.set_placeholder_text("Add task, reminder, or operation…")
        self.entry.connect("activate", self.add_task)
        add = Gtk.Button(label="ADD TASK")
        add.add_css_class("pod-add")
        add.connect("clicked", self.add_task)
        entry_box.append(self.entry)
        entry_box.append(add)
        root.append(entry_box)

        list_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        list_card.add_css_class("pod-list-card")
        list_card.set_vexpand(True)
        scroll = Gtk.ScrolledWindow(vexpand=True)
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.listbox = Gtk.ListBox()
        self.listbox.set_selection_mode(Gtk.SelectionMode.NONE)
        scroll.set_child(self.listbox)
        list_card.append(scroll)
        root.append(list_card)

        self.status = Gtk.Label()
        self.status.add_css_class("pod-status")
        root.append(self.status)
        self.set_child(root)
        self.rebuild()

    def add_task(self, *_):
        text = self.entry.get_text().strip()
        if not text:
            return
        self.tasks.append({"text": text, "done": False})
        save_tasks(self.tasks)
        self.entry.set_text("")
        self.rebuild()

    def rebuild(self):
        while child := self.listbox.get_first_child():
            self.listbox.remove(child)

        if not self.tasks:
            empty = Gtk.Label(label="No active operations. Add the first task above.")
            empty.add_css_class("empty-state")
            self.listbox.append(empty)

        for index, task in enumerate(self.tasks):
            row_box = Gtk.Box(spacing=10)
            row_box.set_margin_top(4)
            row_box.set_margin_bottom(4)
            check = Gtk.CheckButton()
            check.set_active(task.get("done", False))
            label = Gtk.Label(label=task.get("text", ""), hexpand=True, xalign=0, wrap=True)
            if task.get("done", False):
                label.add_css_class("task-complete")
            delete = Gtk.Button(label="DELETE")
            delete.add_css_class("pod-delete")
            check.connect("toggled", self.toggle_task, index)
            delete.connect("clicked", self.delete_task, index)
            row_box.append(check)
            row_box.append(label)
            row_box.append(delete)
            row = Gtk.ListBoxRow(child=row_box)
            row.add_css_class("pod-row")
            self.listbox.append(row)

        complete = sum(bool(task.get("done")) for task in self.tasks)
        open_count = len(self.tasks) - complete
        self.status.set_text(f"{open_count} OPEN  •  {complete} COMPLETE  •  POD READY")

    def toggle_task(self, button, index):
        if index < len(self.tasks):
            self.tasks[index]["done"] = button.get_active()
            save_tasks(self.tasks)
            self.rebuild()

    def delete_task(self, _button, index):
        if index < len(self.tasks):
            self.tasks.pop(index)
            save_tasks(self.tasks)
            self.rebuild()


class PodApp(Gtk.Application):
    def __init__(self):
        super().__init__(application_id="org.bootflow.Pod")

    def do_activate(self):
        install_style()
        window = self.props.active_window or PodWindow(self)
        window.present()


if __name__ == "__main__":
    PodApp().run()
