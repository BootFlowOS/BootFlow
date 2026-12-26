#!/usr/bin/env python3
"""Passive BootFlow Watchtower sensor (MONITOR ONLY)."""
from __future__ import annotations

import argparse
import ipaddress
import json
import re
import subprocess
from pathlib import Path

import watchtower_core as core


ENDPOINT_RE = re.compile(r"^\[?(?P<address>.*?)\]?:(?P<port>\d+)$")
PROCESS_RE = re.compile(r'users:\(\("(?P<process>[^" ]+)')
FAILED_RE = re.compile(
    r"Failed (?:password|publickey) for (?:invalid user )?(?P<account>\S+) from (?P<source>[0-9a-fA-F:.]+)",
    re.IGNORECASE,
)


def local_probe_networks(address_rows: list[dict]) -> list[str]:
    """Return bounded directly-connected IPv4 ranges safe for quick discovery."""
    networks = []
    for row in address_rows:
        for address in row.get("addr_info", []):
            if address.get("family") != "inet" or address.get("scope") != "global":
                continue
            local = str(address.get("local", "")).strip()
            try:
                prefix = int(address.get("prefixlen", 24))
                ip = ipaddress.ip_address(local)
            except (TypeError, ValueError):
                continue
            # Never sweep more than one /24 per local address. This keeps the
            # five-second in-app cycle bounded on broad corporate/home routes.
            network = ipaddress.ip_network(f"{ip}/{max(prefix, 24)}", strict=False)
            value = str(network)
            if value not in networks:
                networks.append(value)
    return networks


def probe_local_networks() -> None:
    """Generate local traffic so responsive peers enter the kernel ARP cache."""
    rows = core.run_json_command(["ip", "-json", "-4", "address", "show", "up"])
    for network in local_probe_networks(rows):
        try:
            subprocess.run(
                ["nmap", "-sn", "-n", network, "--max-retries", "1", "--host-timeout", "2s"],
                text=True,
                capture_output=True,
                timeout=10,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            # A minimal image may omit nmap. Existing neighbor-cache discovery
            # still works and the monitor never changes network policy.
            continue


def collect_neighbors() -> list[dict]:
    probe_local_networks()
    rows = core.run_json_command(["ip", "-json", "neigh", "show"])
    neighbors = []
    for row in rows:
        states = {str(value).upper() for value in row.get("state", [])}
        if states.intersection({"FAILED", "INCOMPLETE", "NOARP"}):
            continue
        ip = row.get("dst")
        if not ip:
            continue
        neighbors.append({
            "ip": ip,
            "mac": row.get("lladdr", ""),
            "interface": row.get("dev", ""),
        })
    return neighbors


def collect_listeners() -> list[dict]:
    try:
        result = subprocess.run(
            ["ss", "-H", "-lntup"], text=True, capture_output=True, timeout=15, check=False
        )
    except (OSError, subprocess.TimeoutExpired):
        return []
    listeners = []
    for line in result.stdout.splitlines():
        fields = line.split()
        if len(fields) < 5:
            continue
        protocol = fields[0].lower()
        endpoint = fields[4]
        match = ENDPOINT_RE.match(endpoint)
        if not match:
            continue
        process_match = PROCESS_RE.search(line)
        listeners.append({
            "protocol": protocol,
            "address": match.group("address").split("%", 1)[0] or "*",
            "port": int(match.group("port")),
            "process": process_match.group("process") if process_match else "",
        })
    return listeners


def collect_connection_count() -> int:
    try:
        result = subprocess.run(
            ["ss", "-H", "-tun"], text=True, capture_output=True, timeout=15, check=False
        )
    except (OSError, subprocess.TimeoutExpired):
        return 0
    return sum(1 for line in result.stdout.splitlines() if line.strip())


def collect_failed_logins() -> list[dict]:
    """Read visible SSH failures. Restricted system logs simply yield no events."""
    try:
        result = subprocess.run(
            ["journalctl", "--since", "2 minutes ago", "--no-pager", "-o", "cat", "_COMM=sshd"],
            text=True,
            capture_output=True,
            timeout=15,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return []
    failures = []
    for line in result.stdout.splitlines():
        match = FAILED_RE.search(line)
        if match:
            failures.append({
                "source": match.group("source"),
                "account": match.group("account"),
                "service": "ssh",
            })
    return failures


def scan_once(db_path: Path = core.DEFAULT_DB) -> dict:
    return core.record_scan(
        db_path,
        neighbors=collect_neighbors(),
        listeners=collect_listeners(),
        connection_count=collect_connection_count(),
        failed_logins=collect_failed_logins(),
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="BootFlow Watchtower passive sensor")
    parser.add_argument("--once", action="store_true", help="run one observation cycle")
    parser.add_argument("--db", type=Path, default=core.DEFAULT_DB)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    summary = scan_once(args.db)
    if args.json:
        print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
