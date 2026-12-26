# BootFlow

BootFlow is a collection of Linux desktop utilities and system tools designed to bring network visibility, system monitoring, workflow management, and security-related utilities together in one environment.

## Components

### WatchTower BF
A desktop application for passive network visibility, host monitoring, and operator-controlled IP isolation.

### Wardrive Converter
A utility for processing and converting wireless survey data.

### Command Center
A centralized interface for launching and managing selected tools.

### Mission Brief
A planner and workflow management utility.

### POD
A personal operations dashboard.

### System Stats
A system monitoring utility.

### Weather
A desktop weather utility.

### BootFlow Widgets
Supporting utilities for network information, system monitoring, weather, planning, and temperature monitoring.

## Platform

- Ubuntu Linux
- Python 3
- GTK 4
- GNOME-compatible desktop environment

## Requirements

The installation script installs the required Ubuntu packages using APT.

An internet connection and administrator privileges are required during installation.

## Installation

Clone the repository:

    git clone https://github.com/BootFlowOS/BootFlow.git

Enter the project directory:

    cd BootFlow

Run the installer:

    sudo bash install.sh

## Uninstallation

To restore the previous BootFlow files or remove files introduced by the installer:

    sudo bash uninstall.sh

The uninstaller leaves installed dependencies and personal application data in place.

## Security Notice

Use network monitoring and security tools only on systems and networks you own or are explicitly authorized to assess.

WatchTower firewall actions can affect network connectivity. Review actions carefully before using them.

## Project Status

Under development. Installation and removal scripts have passed initial syntax and static-analysis checks. Full functional testing is still pending.

## License

License to be determined.
