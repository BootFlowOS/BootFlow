#!/usr/bin/env python3
"""Privileged nftables controller for BootFlow Watchtower IP isolation.

This file must be root-owned when invoked through pkexec. It accepts only a
validated IP and a fixed action; it never evaluates shell input.
"""
from __future__ import annotations

import argparse
import ipaddress
import json
import os
import subprocess
import tempfile
from pathlib import Path

STATE_DIR = Path("/var/lib/bootflow-watchtower")
STATE_FILE = STATE_DIR / "blacklist.json"
TABLE_FAMILY = "inet"
TABLE_NAME = "bootflow_watchtower"


def validate_ip(value: str) -> str:
    try:
        address = ipaddress.ip_address(str(value).strip())
    except ValueError as exc:
        raise ValueError("A valid IP address is required") from exc
    if address.is_unspecified or address.is_loopback or address.is_multicast:
        raise ValueError("Loopback, unspecified, and multicast addresses cannot be isolated")
    return address.compressed


def local_addresses() -> set[str]:
    try:
        result = subprocess.run(
            ["ip", "-json", "address", "show"],
            text=True,
            capture_output=True,
            timeout=10,
            check=True,
        )
        rows = json.loads(result.stdout or "[]")
    except (OSError, subprocess.SubprocessError, json.JSONDecodeError):
        return set()
    found = set()
    for row in rows:
        for item in row.get("addr_info", []):
            value = item.get("local")
            if value:
                try:
                    found.add(ipaddress.ip_address(value).compressed)
                except ValueError:
                    continue
    return found


def load_state(path: Path = STATE_FILE) -> list[str]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Cannot read firewall blacklist: {exc}") from exc
    if not isinstance(value, list):
        raise RuntimeError("Firewall blacklist has an invalid format")
    return sorted({validate_ip(item) for item in value})


def write_state(addresses: list[str], path: Path = STATE_FILE) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix="blacklist-", suffix=".json", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(sorted(set(addresses)), stream, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(temporary, 0o600)
        os.replace(temporary, path)
    finally:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass


def render_rules(addresses: list[str]) -> str:
    ipv4 = sorted(ip for ip in addresses if ipaddress.ip_address(ip).version == 4)
    ipv6 = sorted(ip for ip in addresses if ipaddress.ip_address(ip).version == 6)

    def elements(values: list[str]) -> str:
        return f"        elements = {{ {', '.join(values)} }}\n" if values else ""

    return (
        f"table {TABLE_FAMILY} {TABLE_NAME} {{\n"
        "    set blocked_ipv4 {\n"
        "        type ipv4_addr\n"
        f"{elements(ipv4)}"
        "    }\n"
        "    set blocked_ipv6 {\n"
        "        type ipv6_addr\n"
        f"{elements(ipv6)}"
        "    }\n"
        "    chain input {\n"
        "        type filter hook input priority -10; policy accept;\n"
        "        ip saddr @blocked_ipv4 drop\n"
        "        ip6 saddr @blocked_ipv6 drop\n"
        "    }\n"
        "    chain output {\n"
        "        type filter hook output priority -10; policy accept;\n"
        "        ip daddr @blocked_ipv4 drop\n"
        "        ip6 daddr @blocked_ipv6 drop\n"
        "    }\n"
        "}\n"
    )


def apply_rules(addresses: list[str]) -> None:
    probe = subprocess.run(
        ["nft", "list", "table", TABLE_FAMILY, TABLE_NAME],
        text=True,
        capture_output=True,
        timeout=15,
        check=False,
    )
    rules = render_rules(addresses)
    if probe.returncode == 0:
        rules = f"delete table {TABLE_FAMILY} {TABLE_NAME}\n" + rules
    subprocess.run(
        ["nft", "--check", "-f", "-"],
        input=rules,
        text=True,
        capture_output=True,
        timeout=15,
        check=True,
    )
    subprocess.run(
        ["nft", "-f", "-"],
        input=rules,
        text=True,
        capture_output=True,
        timeout=15,
        check=True,
    )


def update(action: str, value: str | None = None, state_path: Path = STATE_FILE) -> list[str]:
    addresses = load_state(state_path)
    if action == "sync":
        proposed = addresses
    else:
        address = validate_ip(value or "")
        if address in local_addresses():
            raise ValueError("Watchtower will not isolate an IP assigned to this computer")
        proposed = list(addresses)
        if action == "isolate" and address not in proposed:
            proposed.append(address)
        elif action == "reauthorize":
            proposed = [item for item in proposed if item != address]
    proposed = sorted(set(proposed))
    apply_rules(proposed)
    write_state(proposed, state_path)
    return proposed


def main() -> int:
    parser = argparse.ArgumentParser(description="BootFlow Watchtower firewall controller")
    parser.add_argument("action", choices=("isolate", "reauthorize", "sync"))
    parser.add_argument("ip", nargs="?")
    args = parser.parse_args()
    if args.action != "sync" and not args.ip:
        parser.error("isolate and reauthorize require an IP address")
    try:
        update(args.action, args.ip)
    except (ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        parser.exit(1, f"Watchtower firewall error: {exc}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
