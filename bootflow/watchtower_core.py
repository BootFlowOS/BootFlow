#!/usr/bin/env python3
"""BootFlow Watchtower inventory, anomaly detection, and IP isolation core."""
from __future__ import annotations

import json
import sqlite3
import subprocess
from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterable

DEFAULT_DATA_DIR = Path.home() / ".local/share/bootflow-watchtower"
DEFAULT_DB = DEFAULT_DATA_DIR / "watchtower.db"
FIREWALL_HELPER = Path("/usr/local/lib/bootflow/watchtower_firewall.py")
HIGH_RISK_PORTS = {22, 23, 445, 3389, 5900}


def _connect(path: Path | str) -> sqlite3.Connection:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=10)
    connection.row_factory = sqlite3.Row
    return connection


@contextmanager
def _database(path: Path | str):
    connection = _connect(path)
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def initialize_database(path: Path | str = DEFAULT_DB) -> None:
    with _database(path) as db:
        db.executescript(
            """
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS devices (
                device_key TEXT PRIMARY KEY,
                ip TEXT NOT NULL,
                mac TEXT,
                interface TEXT,
                label TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL,
                first_seen TEXT NOT NULL,
                last_seen TEXT NOT NULL,
                online INTEGER NOT NULL DEFAULT 1
            );
            CREATE TABLE IF NOT EXISTS services (
                service_key TEXT PRIMARY KEY,
                protocol TEXT NOT NULL,
                address TEXT NOT NULL,
                port INTEGER NOT NULL,
                process TEXT NOT NULL DEFAULT '',
                first_seen TEXT NOT NULL,
                last_seen TEXT NOT NULL,
                active INTEGER NOT NULL DEFAULT 1
            );
            CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                occurred_at TEXT NOT NULL,
                severity TEXT NOT NULL,
                kind TEXT NOT NULL,
                summary TEXT NOT NULL,
                details TEXT NOT NULL DEFAULT '',
                device_key TEXT,
                signature TEXT NOT NULL UNIQUE,
                investigated INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS scans (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                scanned_at TEXT NOT NULL,
                devices_online INTEGER NOT NULL,
                connections_analyzed INTEGER NOT NULL,
                listeners_seen INTEGER NOT NULL,
                failed_logins INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS blacklist (
                ip TEXT PRIMARY KEY,
                device_key TEXT NOT NULL,
                label TEXT NOT NULL DEFAULT '',
                previous_status TEXT NOT NULL,
                deauthorized_at TEXT NOT NULL
            );
            """
        )


def _utc_now(now: datetime | None = None) -> datetime:
    value = now or datetime.now(timezone.utc)
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _iso(now: datetime | None = None) -> str:
    return _utc_now(now).isoformat(timespec="seconds")


def _setting(db: sqlite3.Connection, key: str, default: str = "") -> str:
    row = db.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else default


def _set_setting(db: sqlite3.Connection, key: str, value: str) -> None:
    db.execute(
        "INSERT INTO settings(key, value) VALUES(?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, value),
    )


def _event(
    db: sqlite3.Connection,
    occurred_at: str,
    severity: str,
    kind: str,
    summary: str,
    signature: str,
    details: str = "",
    device_key: str | None = None,
) -> None:
    db.execute(
        "INSERT OR IGNORE INTO events "
        "(occurred_at, severity, kind, summary, details, device_key, signature) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (occurred_at, severity, kind, summary, details, device_key, signature),
    )


def record_scan(
    path: Path | str,
    neighbors: Iterable[dict],
    listeners: Iterable[dict],
    connection_count: int,
    failed_logins: Iterable[dict],
    now: datetime | None = None,
) -> dict:
    """Record one passive observation cycle and return the current summary."""
    initialize_database(path)
    observed_at = _iso(now)
    neighbors = list(neighbors)
    listeners = list(listeners)
    failed_logins = list(failed_logins)

    with _database(path) as db:
        db.execute("UPDATE devices SET online = 0")
        for neighbor in neighbors:
            ip = str(neighbor.get("ip", "")).strip()
            mac = str(neighbor.get("mac", "")).strip().lower()
            interface = str(neighbor.get("interface", "")).strip()
            if not ip:
                continue
            device_key = mac if mac else f"ip:{ip}"
            existing = db.execute(
                "SELECT status, label FROM devices WHERE device_key = ?", (device_key,)
            ).fetchone()
            if existing:
                db.execute(
                    "UPDATE devices SET ip=?, mac=?, interface=?, last_seen=?, online=1 "
                    "WHERE device_key=?",
                    (ip, mac or None, interface, observed_at, device_key),
                )
            else:
                status = "NEW" if mac else "UNKNOWN"
                db.execute(
                    "INSERT INTO devices "
                    "(device_key, ip, mac, interface, status, first_seen, last_seen, online) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, 1)",
                    (device_key, ip, mac or None, interface, status, observed_at, observed_at),
                )
                kind = "NEW_DEVICE" if mac else "UNKNOWN_DEVICE"
                summary = f"New device {ip} appeared on {interface or 'the network'}"
                _event(
                    db, observed_at, "MEDIUM", kind, summary,
                    f"device:{device_key}",
                    details=f"Address: {ip}\nMAC: {mac or 'Unavailable'}\nStatus: {status}",
                    device_key=device_key,
                )

        baseline_ready = _setting(db, "service_baseline_ready") == "1"
        db.execute("UPDATE services SET active = 0")
        for listener in listeners:
            protocol = str(listener.get("protocol", "tcp")).lower()
            address = str(listener.get("address", "")).strip()
            try:
                port = int(listener.get("port", 0))
            except (TypeError, ValueError):
                continue
            if port <= 0:
                continue
            process = str(listener.get("process", "")).strip()
            service_key = f"{protocol}:{address}:{port}"
            existing = db.execute(
                "SELECT service_key FROM services WHERE service_key = ?", (service_key,)
            ).fetchone()
            if existing:
                db.execute(
                    "UPDATE services SET process=?, last_seen=?, active=1 WHERE service_key=?",
                    (process, observed_at, service_key),
                )
            else:
                db.execute(
                    "INSERT INTO services "
                    "(service_key, protocol, address, port, process, first_seen, last_seen, active) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, 1)",
                    (service_key, protocol, address, port, process, observed_at, observed_at),
                )
                if baseline_ready:
                    severity = "HIGH" if port in HIGH_RISK_PORTS and address not in {"127.0.0.1", "::1"} else "MEDIUM"
                    _event(
                        db, observed_at, severity, "NEW_SERVICE",
                        f"New exposed service detected on port {port}",
                        f"service:{service_key}",
                        details=f"Protocol: {protocol}\nBind address: {address}\nProcess: {process or 'Unknown'}",
                    )
        _set_setting(db, "service_baseline_ready", "1")

        grouped = Counter(
            (
                str(item.get("source", "unknown")),
                str(item.get("account", "unknown")),
                str(item.get("service", "authentication")),
            )
            for item in failed_logins
        )
        bucket = _utc_now(now).strftime("%Y-%m-%dT%H:%M")
        for (source, account, service), count in grouped.items():
            if count < 5:
                continue
            _event(
                db, observed_at, "HIGH", "AUTH_ANOMALY",
                f"Repeated failed {service} logins from {source}",
                f"auth:{source}:{account}:{service}:{bucket}",
                details=f"Account: {account}\nFailures observed: {count}",
            )

        online = db.execute("SELECT COUNT(*) AS count FROM devices WHERE online=1").fetchone()["count"]
        db.execute(
            "INSERT INTO scans "
            "(scanned_at, devices_online, connections_analyzed, listeners_seen, failed_logins) "
            "VALUES (?, ?, ?, ?, ?)",
            (observed_at, online, max(0, int(connection_count)), len(listeners), len(failed_logins)),
        )
        _set_setting(db, "last_scan", observed_at)

    return dashboard_summary(path, now=now)


def trust_device(path: Path | str, device_key: str, label: str = "") -> None:
    initialize_database(path)
    with _database(path) as db:
        db.execute(
            "UPDATE devices SET status='TRUSTED', label=CASE WHEN ?='' THEN label ELSE ? END "
            "WHERE (device_key=? OR mac=?) AND status!='DEAUTHORIZED'",
            (label, label, device_key.lower(), device_key.lower()),
        )


def _firewall_action(action: str, ip: str, runner=None) -> None:
    command = ["pkexec", str(FIREWALL_HELPER), action, ip]
    try:
        if runner is None:
            subprocess.run(command, text=True, capture_output=True, timeout=60, check=True)
        else:
            result = runner(command)
            if getattr(result, "returncode", 0):
                raise subprocess.CalledProcessError(
                    result.returncode, command, stderr=getattr(result, "stderr", "")
                )
    except (OSError, subprocess.SubprocessError) as exc:
        detail = str(getattr(exc, "stderr", "") or exc).strip()
        raise RuntimeError(detail or "Firewall authorization failed") from exc


def isolate_device(path: Path | str, device_key: str, runner=None) -> dict:
    """Block both directions for a device's current IP, then persist the state."""
    initialize_database(path)
    with _database(path) as db:
        device = db.execute(
            "SELECT * FROM devices WHERE device_key=? OR mac=?",
            (device_key.lower(), device_key.lower()),
        ).fetchone()
    if not device:
        raise ValueError("Selected device no longer exists")
    ip = device["ip"]
    previous_status = device["status"] if device["status"] != "DEAUTHORIZED" else "UNKNOWN"
    _firewall_action("isolate", ip, runner=runner)
    occurred_at = _iso()
    with _database(path) as db:
        existing = db.execute("SELECT previous_status FROM blacklist WHERE ip=?", (ip,)).fetchone()
        if existing:
            previous_status = existing["previous_status"]
        db.execute(
            "INSERT INTO blacklist(ip, device_key, label, previous_status, deauthorized_at) "
            "VALUES(?, ?, ?, ?, ?) ON CONFLICT(ip) DO UPDATE SET "
            "device_key=excluded.device_key, label=excluded.label",
            (ip, device["device_key"], device["label"], previous_status, occurred_at),
        )
        db.execute("UPDATE devices SET status='DEAUTHORIZED' WHERE device_key=?", (device["device_key"],))
        _event(
            db, occurred_at, "HIGH", "IP_DEAUTHORIZED",
            f"Host traffic blocked for {ip}", f"isolate:{ip}:{occurred_at}",
            details=(
                "Traffic between this computer and the IP is blocked until explicit "
                "reauthorization. Device-to-router traffic does not traverse this host."
            ),
            device_key=device["device_key"],
        )
    return next(item for item in list_blacklist(path) if item["ip"] == ip)


def reauthorize_ip(path: Path | str, ip: str, runner=None) -> None:
    """Remove an IP from the firewall and restore its prior inventory state."""
    initialize_database(path)
    with _database(path) as db:
        blocked = db.execute("SELECT * FROM blacklist WHERE ip=?", (ip,)).fetchone()
    if not blocked:
        raise ValueError("Selected IP is not blacklisted")
    _firewall_action("reauthorize", ip, runner=runner)
    occurred_at = _iso()
    with _database(path) as db:
        db.execute("DELETE FROM blacklist WHERE ip=?", (ip,))
        db.execute(
            "UPDATE devices SET status=? WHERE device_key=? AND status='DEAUTHORIZED'",
            (blocked["previous_status"], blocked["device_key"]),
        )
        _event(
            db, occurred_at, "INFO", "IP_REAUTHORIZED",
            f"Traffic reauthorized for {ip}", f"reauthorize:{ip}:{occurred_at}",
            details="The IP was removed from the Watchtower firewall blacklist.",
            device_key=blocked["device_key"],
        )


def list_blacklist(path: Path | str = DEFAULT_DB) -> list[dict]:
    initialize_database(path)
    with _database(path) as db:
        rows = db.execute(
            "SELECT * FROM blacklist ORDER BY deauthorized_at DESC, ip"
        ).fetchall()
    return [dict(row) for row in rows]


def rename_device(path: Path | str, device_key: str, label: str) -> None:
    """Persist a friendly device name without changing trust or presence state."""
    initialize_database(path)
    label = str(label).strip()
    if not label:
        raise ValueError("Device name cannot be empty")
    with _database(path) as db:
        db.execute(
            "UPDATE devices SET label=? WHERE device_key=? OR mac=?",
            (label, device_key.lower(), device_key.lower()),
        )


def mark_investigated(path: Path | str, event_id: int) -> None:
    initialize_database(path)
    with _database(path) as db:
        db.execute("UPDATE events SET investigated=1 WHERE id=?", (int(event_id),))


def list_devices(path: Path | str = DEFAULT_DB) -> list[dict]:
    initialize_database(path)
    with _database(path) as db:
        rows = db.execute(
            "SELECT * FROM devices ORDER BY online DESC, status='TRUSTED' DESC, last_seen DESC"
        ).fetchall()
    return [dict(row) for row in rows]


def list_events(path: Path | str = DEFAULT_DB, limit: int = 100) -> list[dict]:
    initialize_database(path)
    with _database(path) as db:
        rows = db.execute(
            "SELECT * FROM events ORDER BY occurred_at DESC, id DESC LIMIT ?", (int(limit),)
        ).fetchall()
    return [dict(row) for row in rows]


def dashboard_summary(path: Path | str = DEFAULT_DB, now: datetime | None = None) -> dict:
    initialize_database(path)
    cutoff = (_utc_now(now) - timedelta(hours=24)).isoformat(timespec="seconds")
    with _database(path) as db:
        counts = db.execute(
            "SELECT COUNT(*) AS total, "
            "SUM(CASE WHEN online=1 THEN 1 ELSE 0 END) AS online, "
            "SUM(CASE WHEN online=1 AND status='TRUSTED' THEN 1 ELSE 0 END) AS trusted "
            "FROM devices"
        ).fetchone()
        scan = db.execute(
            "SELECT COALESCE(SUM(connections_analyzed),0) AS connections, COUNT(*) AS scans "
            "FROM scans WHERE scanned_at>=?", (cutoff,)
        ).fetchone()
        alerts = db.execute(
            "SELECT "
            "SUM(CASE WHEN severity IN ('MEDIUM','HIGH','CRITICAL') THEN 1 ELSE 0 END) AS unusual, "
            "SUM(CASE WHEN severity IN ('HIGH','CRITICAL') THEN 1 ELSE 0 END) AS threats, "
            "MAX(CASE severity WHEN 'CRITICAL' THEN 3 WHEN 'HIGH' THEN 2 WHEN 'MEDIUM' THEN 1 ELSE 0 END) AS level "
            "FROM events WHERE occurred_at>=? AND investigated=0", (cutoff,)
        ).fetchone()
        last_scan = _setting(db, "last_scan", "Never")
    level = alerts["level"] or 0
    status = "ALERT" if level >= 2 else "REVIEW" if level == 1 else "SECURE"
    return {
        "mode": "ACTIVE DEFENSE",
        "network_status": status,
        "devices_total": counts["total"] or 0,
        "devices_online": counts["online"] or 0,
        "devices_trusted": counts["trusted"] or 0,
        "connections_analyzed": scan["connections"] or 0,
        "scans": scan["scans"] or 0,
        "unusual_events": alerts["unusual"] or 0,
        "threats": alerts["threats"] or 0,
        "last_scan": last_scan,
    }


def run_json_command(arguments: list[str]) -> list[dict]:
    try:
        result = subprocess.run(arguments, text=True, capture_output=True, timeout=15, check=False)
        if result.returncode != 0:
            return []
        value = json.loads(result.stdout or "[]")
        return value if isinstance(value, list) else []
    except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError):
        return []
