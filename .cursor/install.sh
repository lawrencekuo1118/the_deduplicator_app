#!/usr/bin/env bash
set -euo pipefail

# System dependency: Tkinter (python3-tk) is required by image_dedupe_gui.py,
# which imports tkinter at module load. The default base image does not ship it,
# so install it here. Guarded so repeat runs are fast and idempotent.
if ! python3 -c "import tkinter" >/dev/null 2>&1; then
  sudo apt-get update -qq
  sudo DEBIAN_FRONTEND=noninteractive apt-get install -y python3-tk
fi

# Python dependencies (Pillow, ImageHash).
pip3 install --break-system-packages -r requirements.txt
