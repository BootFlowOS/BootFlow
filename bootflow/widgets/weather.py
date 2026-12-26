#!/usr/bin/env python3
"""BootFlowOS weather panel."""

import json
import urllib.request
from pathlib import Path

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, Gio, GLib, Gtk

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
    padding: 18px;
}
.bootflow-title {
    color: #e1ad62;
    font-family: serif;
    font-size: 28px;
    font-weight: 800;
    letter-spacing: 2px;
}
.bootflow-subtitle { color: #19c8ff; font-weight: 700; letter-spacing: 4px; }
.bootflow-divider {
    background: linear-gradient(90deg, transparent, #b97832, #19c8ff, #b97832, transparent);
    min-height: 2px;
}
.weather-card {
    background: linear-gradient(145deg, #1e1917, #0d0e11);
    border: 1px solid #71441f;
    border-radius: 16px;
    padding: 18px;
}
.weather-content { color: #f3e4cb; font-family: monospace; font-size: 14px; }
button.weather-refresh {
    color: #08090b;
    background: linear-gradient(90deg, #b97832, #e1ad62);
    border: 1px solid #f2ca8a;
    border-radius: 12px;
    font-weight: 800;
    padding: 10px 18px;
}
button.weather-refresh:hover {
    color: #ffffff;
    background: #137fa1;
    border-color: #19c8ff;
    box-shadow: 0 0 12px rgba(25, 200, 255, .45);
}
scrolledwindow { background: transparent; border: none; }
scrollbar slider { background: #b97832; min-width: 8px; border-radius: 8px; }
"""

CONFIG = Path.home() / ".config/bootflow/weather.json"
DEFAULT_CONFIG = {
    "latitude": 42.36,
    "longitude": -71.06,
    "location": "BootFlow Location",
}


def install_style() -> None:
    provider = Gtk.CssProvider()
    provider.load_from_data(CSS)
    Gtk.StyleContext.add_provider_for_display(
        Gdk.Display.get_default(),
        provider,
        Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
    )


def load_config():
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    if not CONFIG.exists():
        CONFIG.write_text(json.dumps(DEFAULT_CONFIG, indent=2))
    return json.loads(CONFIG.read_text())


def weather_label(code):
    mapping = {
        0: "Clear", 1: "Mostly Clear", 2: "Partly Cloudy", 3: "Overcast",
        45: "Fog", 48: "Fog", 51: "Light Drizzle", 53: "Drizzle",
        55: "Heavy Drizzle", 61: "Light Rain", 63: "Rain", 65: "Heavy Rain",
        71: "Light Snow", 73: "Snow", 75: "Heavy Snow", 80: "Rain Showers",
        81: "Rain Showers", 82: "Heavy Showers", 95: "Thunderstorm",
    }
    return mapping.get(code, f"Weather Code {code}")


class WeatherWindow(Gtk.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app)
        self.set_title("BootFlow Weather")
        self.set_default_size(470, 620)
        self.add_css_class("bootflow-window")

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        root.add_css_class("bootflow-shell")

        title = Gtk.Label(label="BOOTFLOW WEATHER")
        title.add_css_class("bootflow-title")
        root.append(title)
        subtitle = Gtk.Label(label="LIVE CONDITIONS  •  5-DAY OUTLOOK")
        subtitle.add_css_class("bootflow-subtitle")
        root.append(subtitle)
        divider = Gtk.Separator()
        divider.add_css_class("bootflow-divider")
        root.append(divider)

        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        card.add_css_class("weather-card")
        card.set_vexpand(True)
        self.status = Gtk.Label(xalign=0, yalign=0, wrap=True, selectable=True)
        self.status.add_css_class("weather-content")
        scroller = Gtk.ScrolledWindow(vexpand=True, hexpand=True)
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroller.set_child(self.status)
        card.append(scroller)
        root.append(card)

        refresh = Gtk.Button(label="REFRESH WEATHER")
        refresh.add_css_class("weather-refresh")
        refresh.connect("clicked", lambda *_: self.refresh())
        root.append(refresh)
        self.set_child(root)
        GLib.idle_add(self.refresh)

    def refresh(self):
        cfg = load_config()
        lat, lon = cfg["latitude"], cfg["longitude"]
        self.status.set_text("Retrieving weather data…")
        url = (
            "https://api.open-meteo.com/v1/forecast"
            f"?latitude={lat}&longitude={lon}"
            "&current=temperature_2m,relative_humidity_2m,apparent_temperature,"
            "precipitation,weather_code,wind_speed_10m"
            "&daily=temperature_2m_max,temperature_2m_min,"
            "precipitation_probability_max,weather_code,sunrise,sunset"
            "&temperature_unit=fahrenheit&wind_speed_unit=mph"
            "&forecast_days=5&timezone=auto"
        )
        try:
            request = urllib.request.Request(url, headers={"User-Agent": "BootFlow-OS-V2"})
            with urllib.request.urlopen(request, timeout=10) as response:
                data = json.load(response)
            current, daily = data["current"], data["daily"]
            text = (
                f'{cfg["location"].upper()}\n\n'
                f'{weather_label(current["weather_code"]).upper()}\n'
                f'Temperature       {current["temperature_2m"]:.1f} °F\n'
                f'Feels like        {current["apparent_temperature"]:.1f} °F\n'
                f'Humidity          {current["relative_humidity_2m"]}%\n'
                f'Wind              {current["wind_speed_10m"]:.1f} mph\n'
                f'Precipitation     {current["precipitation"]}\n\n'
                "5-DAY FORECAST\n─────────────────────────\n"
            )
            for i, day in enumerate(daily["time"]):
                text += (
                    f'\n{day}  {weather_label(daily["weather_code"][i])}\n'
                    f'Low {daily["temperature_2m_min"][i]:.0f}°  /  '
                    f'High {daily["temperature_2m_max"][i]:.0f}°  •  '
                    f'Rain {daily["precipitation_probability_max"][i]}%\n'
                )
            text += f'\nSunrise  {daily["sunrise"][0]}\nSunset   {daily["sunset"][0]}'
            self.status.set_text(text)
        except Exception as exc:
            self.status.set_text(
                "UNABLE TO RETRIEVE WEATHER\n\n"
                f"{exc}\n\nConfigure location in:\n~/.config/bootflow/weather.json"
            )
        return False


class WeatherApp(Gtk.Application):
    def __init__(self):
        super().__init__(application_id="org.bootflow.Weather")

    def do_activate(self):
        install_style()
        window = self.props.active_window or WeatherWindow(self)
        window.present()


if __name__ == "__main__":
    WeatherApp().run()
