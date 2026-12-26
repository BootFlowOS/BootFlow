#!/usr/bin/env bash
set -euo pipefail

SOURCE_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"

LIB_DIR="/usr/local/lib/bootflow"
WIDGET_DIR="/usr/local/share/bootflow-widgets"
PLANNER_BIN="/usr/local/bin/bootflow-planner"
DESKTOP_DIR="/usr/share/applications"

BACKUP_DIR="/var/lib/bootflow-installer"
BACKUP_FILES="$BACKUP_DIR/files"
MANIFEST="$BACKUP_DIR/manifest"

LAUNCHERS=(
    bootflow-command-center.desktop
    bootflow-watchtower.desktop
    bootflow-wardrive-converter.desktop
    bootflow-planner.desktop
    bootflow-pod.desktop
    bootflow-system-stats.desktop
    bootflow-weather.desktop
)

if [[ $EUID -ne 0 ]]; then
    echo "Run with: sudo bash install.sh"
    exit 1
fi

if [[ ! -d "$SOURCE_DIR/bootflow" || ! -d "$SOURCE_DIR/bootflow-widgets" ]]; then
    echo "Error: BootFlow source folders are missing."
    exit 1
fi

if [[ -e "$BACKUP_DIR" ]]; then
    echo "A previous installer backup already exists."
    echo "Uninstall the previous installation before reinstalling."
    exit 1
fi

echo "Creating backup of existing BootFlow files..."
install -d "$BACKUP_FILES"
: > "$MANIFEST"

backup_path() {
    local path="$1"
    local relative="${path#/}"

    if [[ -e "$path" || -L "$path" ]]; then
        printf '%s\tpresent\n' "$path" >> "$MANIFEST"
        mkdir -p "$BACKUP_FILES/$(dirname "$relative")"
        cp -a -- "$path" "$BACKUP_FILES/$relative"
    else
        printf '%s\tabsent\n' "$path" >> "$MANIFEST"
    fi
}

backup_path "$LIB_DIR"
backup_path "$WIDGET_DIR"
backup_path "$PLANNER_BIN"

for launcher in "${LAUNCHERS[@]}"; do
    backup_path "$DESKTOP_DIR/$launcher"
done

echo "Installing dependencies..."
apt-get update
apt-get install -y \
    python3 \
    python3-gi \
    gir1.2-gtk-4.0 \
    python3-psutil \
    zenity \
    libnotify-bin \
    nftables \
    iproute2 \
    pkexec \
    nmap

echo "Installing BootFlow applications..."

rm -rf "$LIB_DIR" "$WIDGET_DIR"
install -d "$LIB_DIR" "$WIDGET_DIR"

cp -a "$SOURCE_DIR/bootflow/." "$LIB_DIR/"
cp -a "$SOURCE_DIR/bootflow-widgets/." "$WIDGET_DIR/"

find "$LIB_DIR" "$WIDGET_DIR" -type f -name '*.before-*' -delete
find "$LIB_DIR" "$WIDGET_DIR" -type d -name '__pycache__' -prune -exec rm -rf {} +

chown -R root:root "$LIB_DIR" "$WIDGET_DIR"
find "$LIB_DIR" "$WIDGET_DIR" -type d -exec chmod 755 {} \;
find "$LIB_DIR" "$WIDGET_DIR" -type f -name '*.py' -exec chmod 755 {} \;
find "$LIB_DIR" "$WIDGET_DIR" -type f -name '*.sh' -exec chmod 755 {} \;

echo "Installing Mission Brief launcher..."

cat > "$PLANNER_BIN" <<'LAUNCHER'
#!/usr/bin/env bash
exec /usr/bin/python3 /usr/local/share/bootflow-widgets/planner-gui.py "$@"
LAUNCHER

chmod 755 "$PLANNER_BIN"

create_launcher() {
    local filename="$1"
    local name="$2"
    local comment="$3"
    local executable="$4"
    local icon="$5"

    cat > "$DESKTOP_DIR/$filename" <<LAUNCHER
[Desktop Entry]
Type=Application
Name=$name
Comment=$comment
Exec=$executable
Icon=$icon
Terminal=false
Categories=Utility;
StartupNotify=true
LAUNCHER

    chmod 644 "$DESKTOP_DIR/$filename"
}

echo "Creating desktop shortcuts..."

create_launcher "bootflow-command-center.desktop" \
    "BootFlow Command Center" \
    "BootFlow system tools and widgets" \
    "$LIB_DIR/command_center.py" \
    "utilities-system-monitor"

create_launcher "bootflow-watchtower.desktop" \
    "WatchTower BF" \
    "Passive network visibility and host isolation" \
    "$LIB_DIR/watchtower.py" \
    "network-workgroup"

create_launcher "bootflow-wardrive-converter.desktop" \
    "Recond WarDriver V1" \
    "Wardriving log converter" \
    "$LIB_DIR/wardrive_converter.py" \
    "network-wireless"

create_launcher "bootflow-planner.desktop" \
    "Mission Brief" \
    "BootFlow mission planner and reminders" \
    "$PLANNER_BIN" \
    "office-calendar"

create_launcher "bootflow-pod.desktop" \
    "POD" \
    "BootFlow personal operations dashboard" \
    "$LIB_DIR/widgets/pod.py" \
    "applications-system"

create_launcher "bootflow-system-stats.desktop" \
    "BootFlow System Stats" \
    "BootFlow system monitoring" \
    "$LIB_DIR/widgets/system_stats.py" \
    "utilities-system-monitor"

create_launcher "bootflow-weather.desktop" \
    "BootFlow Weather" \
    "BootFlow weather and forecast" \
    "$LIB_DIR/widgets/weather.py" \
    "weather"

if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "$DESKTOP_DIR" || true
fi

echo
echo "BootFlow installation completed."
echo "A restoration backup is stored in: $BACKUP_DIR"
echo "Existing user data was not modified."
echo "Existing background services were not changed."
echo "Firewall rules were not changed."
