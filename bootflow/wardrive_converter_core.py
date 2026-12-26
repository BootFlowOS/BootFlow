#!/usr/bin/env python3
"""Offline wardriving log parsing and export for BootFlowOS."""
from __future__ import annotations

import csv
import json
import re
import zipfile
from dataclasses import dataclass
from pathlib import Path
from xml.etree import ElementTree as ET


@dataclass(slots=True)
class Network:
    bssid: str = ""
    ssid: str = ""
    auth: str = ""
    first_seen: str = ""
    channel: str = ""
    rssi: str = ""
    latitude: str = ""
    longitude: str = ""
    altitude: str = ""
    accuracy: str = "0"
    network_type: str = "WIFI"


WIGLE_COLUMNS = [
    "MAC", "SSID", "AuthMode", "FirstSeen", "Channel", "RSSI",
    "CurrentLatitude", "CurrentLongitude", "AltitudeMeters",
    "AccuracyMeters", "Type",
]

SUPPORTED_OUTPUTS = {
    "wdgwars": "WDGWars Upload (WiGLE 1.6 CSV)",
    "wigle": "WiGLE Upload (WiGLE 1.6 CSV)",
    "standard_csv": "Universal / Standard CSV",
    "kismet_csv": "Kismet CSV",
    "kml": "Google Earth KML",
    "geojson": "GeoJSON Map",
    "gpx": "GPX Waypoints",
}


def _clean(value) -> str:
    return "" if value is None else str(value).strip()


def _key(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", value.lower())


ALIASES = {
    "bssid": ("mac", "bssid", "address"),
    "ssid": ("ssid", "essid", "networkname", "name"),
    "auth": ("authmode", "encryption", "crypt", "security"),
    "first_seen": ("firstseen", "lastseen", "timestamp", "time"),
    "channel": ("channel", "chan"),
    "rssi": ("rssi", "bestsignal", "signal", "signalstrength"),
    "latitude": ("currentlatitude", "gpsbestlat", "gpsminlat", "latitude", "lat"),
    "longitude": ("currentlongitude", "gpsbestlon", "gpsminlon", "longitude", "lon", "lng"),
    "altitude": ("altitudemeters", "altitude", "alt", "elevation"),
    "accuracy": ("accuracymeters", "accuracy", "hdop"),
    "network_type": ("type", "networktype"),
}


def _row_value(row: dict[str, str], field: str, default: str = "") -> str:
    normalized = {_key(key): value for key, value in row.items() if key is not None}
    for alias in ALIASES[field]:
        if _key(alias) in normalized and _clean(normalized[_key(alias)]):
            return _clean(normalized[_key(alias)])
    return default


def _network_from_row(row: dict[str, str]) -> Network:
    return Network(
        bssid=_row_value(row, "bssid"),
        ssid=_row_value(row, "ssid"),
        auth=_row_value(row, "auth"),
        first_seen=_row_value(row, "first_seen"),
        channel=_row_value(row, "channel"),
        rssi=_row_value(row, "rssi"),
        latitude=_row_value(row, "latitude"),
        longitude=_row_value(row, "longitude"),
        altitude=_row_value(row, "altitude"),
        accuracy=_row_value(row, "accuracy", "0"),
        network_type=_row_value(row, "network_type", "WIFI"),
    )


def read_csv(path: Path) -> list[Network]:
    with path.open(encoding="utf-8-sig", newline="", errors="replace") as stream:
        first = stream.readline()
        if first.lower().startswith("wiglewifi-"):
            pass
        else:
            stream.seek(0)
        sample = stream.read(4096)
        stream.seek(len(first) if first.lower().startswith("wiglewifi-") else 0)
        try:
            dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
        except csv.Error:
            dialect = csv.excel
        rows = csv.DictReader(stream, dialect=dialect)
        return [item for item in (_network_from_row(row) for row in rows) if item.bssid]


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()


def _descendant_text(element: ET.Element, *names: str) -> str:
    wanted = {name.lower() for name in names}
    for child in element.iter():
        if _local(child.tag) in wanted and _clean(child.text):
            return _clean(child.text)
    return ""


def read_netxml(path: Path) -> list[Network]:
    root = ET.parse(path).getroot()
    output = []
    for item in root.iter():
        if _local(item.tag) != "wireless-network":
            continue
        network = Network(
            bssid=_descendant_text(item, "bssid", "source"),
            ssid=_descendant_text(item, "essid", "ssid"),
            auth=_descendant_text(item, "encryption", "crypt"),
            first_seen=_clean(item.attrib.get("first-time")) or _descendant_text(item, "first-time"),
            channel=_descendant_text(item, "channel"),
            rssi=_descendant_text(item, "max_signal_dbm", "signal_dbm", "best-signal"),
            latitude=_descendant_text(item, "avg-lat", "best-lat", "min-lat"),
            longitude=_descendant_text(item, "avg-lon", "best-lon", "min-lon"),
            altitude=_descendant_text(item, "avg-alt", "best-alt"),
        )
        if network.bssid:
            output.append(network)
    return output


def _description_fields(text: str) -> dict[str, str]:
    fields = {}
    text = (text or "").replace("\\n", "\n")
    for key, value in re.findall(r"(?i)(SSID|ESSID|BSSID|MAC|Channel|RSSI|Signal|Encryption|Auth)\s*[:=]\s*([^<;\r\n]+)", text):
        fields[key] = value.strip()
    return fields


def read_kml(path: Path) -> list[Network]:
    if path.suffix.lower() == ".kmz":
        with zipfile.ZipFile(path) as archive:
            member = next(name for name in archive.namelist() if name.lower().endswith(".kml"))
            root = ET.fromstring(archive.read(member))
    else:
        root = ET.parse(path).getroot()
    output = []
    for placemark in root.iter():
        if _local(placemark.tag) != "placemark":
            continue
        description = _descendant_text(placemark, "description")
        fields = _description_fields(description)
        coordinates = _descendant_text(placemark, "coordinates").split(",")
        if len(coordinates) < 2:
            continue
        row = dict(fields)
        row.setdefault("SSID", _descendant_text(placemark, "name"))
        row["Longitude"], row["Latitude"] = coordinates[:2]
        if len(coordinates) > 2:
            row["Altitude"] = coordinates[2]
        network = _network_from_row(row)
        if network.bssid:
            output.append(network)
    return output


def read_geojson(path: Path) -> list[Network]:
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    output = []
    for feature in data.get("features", []):
        coordinates = feature.get("geometry", {}).get("coordinates", [])
        if len(coordinates) < 2:
            continue
        row = dict(feature.get("properties", {}))
        row["longitude"], row["latitude"] = coordinates[:2]
        if len(coordinates) > 2:
            row["altitude"] = coordinates[2]
        network = _network_from_row(row)
        if network.bssid:
            output.append(network)
    return output


def read_gpx(path: Path) -> list[Network]:
    root = ET.parse(path).getroot()
    output = []
    for waypoint in root.iter():
        if _local(waypoint.tag) != "wpt":
            continue
        row = {
            "latitude": waypoint.attrib.get("lat", ""),
            "longitude": waypoint.attrib.get("lon", ""),
            "ssid": _descendant_text(waypoint, "name", "ssid"),
            "bssid": _descendant_text(waypoint, "bssid", "mac"),
            "channel": _descendant_text(waypoint, "channel"),
            "rssi": _descendant_text(waypoint, "rssi", "signal"),
            "encryption": _descendant_text(waypoint, "encryption", "auth"),
            "altitude": _descendant_text(waypoint, "ele", "altitude"),
            "timestamp": _descendant_text(waypoint, "time", "timestamp"),
        }
        network = _network_from_row(row)
        if network.bssid:
            output.append(network)
    return output


def read_networks(path: Path | str) -> list[Network]:
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix in {".kml", ".kmz"}:
        return read_kml(path)
    if suffix in {".netxml", ".xml"}:
        return read_netxml(path)
    if suffix in {".geojson", ".json"}:
        return read_geojson(path)
    if suffix == ".gpx":
        return read_gpx(path)
    return read_csv(path)


def read_wigle(path: Path) -> list[Network]:
    with path.open(encoding="utf-8-sig", newline="") as stream:
        first = stream.readline()
        if not first.lower().startswith("wiglewifi-"):
            stream.seek(0)
        reader = csv.DictReader(stream)
        return [
            Network(
                bssid=_clean(row.get("MAC")),
                ssid=_clean(row.get("SSID")),
                auth=_clean(row.get("AuthMode")),
                first_seen=_clean(row.get("FirstSeen")),
                channel=_clean(row.get("Channel")),
                rssi=_clean(row.get("RSSI")),
                latitude=_clean(row.get("CurrentLatitude")),
                longitude=_clean(row.get("CurrentLongitude")),
                altitude=_clean(row.get("AltitudeMeters")),
                accuracy=_clean(row.get("AccuracyMeters")) or "0",
                network_type=_clean(row.get("Type")) or "WIFI",
            )
            for row in reader
            if _clean(row.get("MAC"))
        ]


def write_wigle(networks: list[Network], output: Path) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", encoding="utf-8", newline="") as stream:
        stream.write(
            "WigleWifi-1.6,appRelease=BootFlowWardriveConverter-1.0,"
            "model=BootFlowOS,release=2.0,device=linux,display=BootFlowOS,"
            "board=linux,brand=BootFlow\n"
        )
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(WIGLE_COLUMNS)
        for item in networks:
            writer.writerow([
                item.bssid, item.ssid, item.auth, item.first_seen, item.channel,
                item.rssi, item.latitude, item.longitude, item.altitude,
                item.accuracy or "0", item.network_type or "WIFI",
            ])


def write_standard_csv(networks: list[Network], output: Path) -> None:
    columns = ["ssid", "bssid", "latitude", "longitude", "altitude", "signal", "channel", "encryption", "type", "timestamp"]
    with output.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(columns)
        for item in networks:
            writer.writerow([item.ssid, item.bssid, item.latitude, item.longitude, item.altitude, item.rssi, item.channel, item.auth, item.network_type, item.first_seen])


def write_kismet_csv(networks: list[Network], output: Path) -> None:
    columns = ["Network", "ESSID", "BSSID", "Channel", "Encryption", "BestSignal", "GPSBestLat", "GPSBestLon", "GPSBestAlt", "FirstSeen"]
    with output.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(columns)
        for number, item in enumerate(networks, 1):
            writer.writerow([number, item.ssid, item.bssid, item.channel, item.auth, item.rssi, item.latitude, item.longitude, item.altitude, item.first_seen])


def write_kml(networks: list[Network], output: Path) -> None:
    ET.register_namespace("", "http://www.opengis.net/kml/2.2")
    root = ET.Element("{http://www.opengis.net/kml/2.2}kml")
    document = ET.SubElement(root, "Document")
    ET.SubElement(document, "name").text = "BootFlow Wardrive Conversion"
    for item in networks:
        placemark = ET.SubElement(document, "Placemark")
        ET.SubElement(placemark, "name").text = item.ssid or item.bssid
        ET.SubElement(placemark, "description").text = (
            f"SSID: {item.ssid}\nBSSID: {item.bssid}\nChannel: {item.channel}\n"
            f"RSSI: {item.rssi}\nEncryption: {item.auth}"
        )
        point = ET.SubElement(placemark, "Point")
        ET.SubElement(point, "coordinates").text = f"{item.longitude},{item.latitude},{item.altitude or '0'}"
    ET.ElementTree(root).write(output, encoding="utf-8", xml_declaration=True)


def _number(value: str, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def write_geojson(networks: list[Network], output: Path) -> None:
    features = []
    for item in networks:
        properties = {
            "ssid": item.ssid, "bssid": item.bssid, "channel": item.channel,
            "signal": item.rssi, "encryption": item.auth, "timestamp": item.first_seen,
            "type": item.network_type,
        }
        features.append({
            "type": "Feature",
            "geometry": {"type": "Point", "coordinates": [_number(item.longitude), _number(item.latitude), _number(item.altitude)]},
            "properties": properties,
        })
    output.write_text(json.dumps({"type": "FeatureCollection", "features": features}, indent=2) + "\n", encoding="utf-8")


def write_gpx(networks: list[Network], output: Path) -> None:
    root = ET.Element("gpx", version="1.1", creator="BootFlow Wardrive Converter")
    for item in networks:
        waypoint = ET.SubElement(root, "wpt", lat=item.latitude or "0", lon=item.longitude or "0")
        ET.SubElement(waypoint, "ele").text = item.altitude or "0"
        ET.SubElement(waypoint, "name").text = item.ssid or item.bssid
        if item.first_seen:
            ET.SubElement(waypoint, "time").text = item.first_seen
        extensions = ET.SubElement(waypoint, "extensions")
        for name, value in (("bssid", item.bssid), ("ssid", item.ssid), ("channel", item.channel), ("rssi", item.rssi), ("encryption", item.auth)):
            ET.SubElement(extensions, name).text = value
    ET.ElementTree(root).write(output, encoding="utf-8", xml_declaration=True)


def _available_path(path: Path) -> Path:
    if not path.exists():
        return path
    counter = 2
    while True:
        candidate = path.with_name(f"{path.stem}-{counter}{path.suffix}")
        if not candidate.exists():
            return candidate
        counter += 1


def convert_file(source: Path | str, output_format: str, downloads_dir: Path | str | None = None):
    source = Path(source)
    destination = Path(downloads_dir) if downloads_dir else Path.home() / "Downloads"
    if output_format not in SUPPORTED_OUTPUTS:
        raise ValueError(f"Unsupported output format: {output_format}")
    networks = read_networks(source)
    if not networks:
        raise ValueError("No wardriving network records were found in this file.")
    destination.mkdir(parents=True, exist_ok=True)
    names = {
        "wdgwars": ("wdgwars", ".csv"), "wigle": ("wigle", ".csv"),
        "standard_csv": ("standard", ".csv"), "kismet_csv": ("kismet", ".csv"),
        "kml": ("map", ".kml"), "geojson": ("map", ".geojson"), "gpx": ("waypoints", ".gpx"),
    }
    suffix, extension = names[output_format]
    output = _available_path(destination / f"{source.stem}-{suffix}{extension}")
    writers = {
        "wdgwars": write_wigle, "wigle": write_wigle,
        "standard_csv": write_standard_csv, "kismet_csv": write_kismet_csv,
        "kml": write_kml, "geojson": write_geojson, "gpx": write_gpx,
    }
    writers[output_format](networks, output)
    return output, len(networks)
