#!/usr/bin/env bash
set -euo pipefail

BACKUP_DIR="/var/lib/bootflow-installer"
BACKUP_FILES="$BACKUP_DIR/files"
MANIFEST="$BACKUP_DIR/manifest"
DESKTOP_DIR="/usr/share/applications"

if [[ $EUID -ne 0 ]]; then
    echo "Run with: sudo bash uninstall.sh"
    exit 1
fi

if [[ ! -f "$MANIFEST" ]]; then
    echo "Error: No installer backup was found."
    echo "Nothing has been changed."
    exit 1
fi

allowed_paths=(
    /usr/local/lib/bootflow
    /usr/local/share/bootflow-widgets
    /usr/local/bin/bootflow-planner
    "$DESKTOP_DIR/bootflow-command-center.desktop"
    "$DESKTOP_DIR/bootflow-watchtower.desktop"
    "$DESKTOP_DIR/bootflow-wardrive-converter.desktop"
    "$DESKTOP_DIR/bootflow-planner.desktop"
    "$DESKTOP_DIR/bootflow-pod.desktop"
    "$DESKTOP_DIR/bootflow-system-stats.desktop"
    "$DESKTOP_DIR/bootflow-weather.desktop"
)

declare -A seen=()

echo "Checking backup manifest..."

while IFS=$'\t' read -r path status extra; do
    if [[ -z "$path" || -n "${extra:-}" ]]; then
        echo "Error: Invalid manifest entry."
        exit 1
    fi

    permitted=false

    for allowed in "${allowed_paths[@]}"; do
        if [[ "$path" == "$allowed" ]]; then
            permitted=true
            break
        fi
    done

    if [[ "$permitted" != true ]]; then
        echo "Error: Unexpected backup path: $path"
        exit 1
    fi

    if [[ -n "${seen[$path]+yes}" ]]; then
        echo "Error: Duplicate manifest entry: $path"
        exit 1
    fi

    seen["$path"]=1

    case "$status" in
        present)
            relative="${path#/}"
            saved="$BACKUP_FILES/$relative"

            if [[ ! -e "$saved" && ! -L "$saved" ]]; then
                echo "Error: Missing backup for $path"
                exit 1
            fi
            ;;
        absent)
            ;;
        *)
            echo "Error: Invalid status for $path"
            exit 1
            ;;
    esac
done < "$MANIFEST"

for path in "${allowed_paths[@]}"; do
    if [[ -z "${seen[$path]+yes}" ]]; then
        echo "Error: Manifest is missing $path"
        exit 1
    fi
done

echo "Backup validation passed."
echo "Restoring previous BootFlow installation..."

while IFS=$'\t' read -r path status; do
    case "$status" in
        present)
            relative="${path#/}"
            saved="$BACKUP_FILES/$relative"

            rm -rf -- "$path"
            mkdir -p "$(dirname "$path")"
            cp -a -- "$saved" "$(dirname "$path")/"
            echo "Restored: $path"
            ;;
        absent)
            rm -rf -- "$path"
            echo "Removed newly installed path: $path"
            ;;
    esac
done < "$MANIFEST"

if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "$DESKTOP_DIR" || true
fi

rm -rf -- "$BACKUP_DIR"

echo
echo "BootFlow application files have been restored."
echo "User data and existing system services were not removed."
echo "Installed system dependencies were left in place."
