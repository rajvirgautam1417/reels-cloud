#!/bin/bash
# Tools a cloud machine needs: ffmpeg with libx264 (static GPL build); with "emoji", a colour emoji font (the "📸 Screenshot लो!"
# badge). Google Chrome and node are already on GitHub's ubuntu-latest image; the page's own fonts travel inside the project.
set -euo pipefail
T0=$SECONDS
if ! ffmpeg -hide_banner -encoders 2>/dev/null | grep -q libx264; then
  curl -sSL https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-linux64-gpl.tar.xz | tar -xJ -C /tmp
  sudo cp /tmp/ffmpeg-master-latest-linux64-gpl/bin/ffmpeg /tmp/ffmpeg-master-latest-linux64-gpl/bin/ffprobe /usr/local/bin/
fi
if [ "${1:-}" = emoji ]; then
  mkdir -p ~/.local/share/fonts
  curl -sSL -o ~/.local/share/fonts/NotoColorEmoji.ttf https://github.com/googlefonts/noto-emoji/raw/main/fonts/NotoColorEmoji.ttf
  fc-cache -f >/dev/null
fi
echo "setup: $((SECONDS - T0)) s · $(nproc) cores · $(free -g | awk '/Mem:/{print $2}') GB RAM · $(ffmpeg -version | head -1 | cut -c1-40)"
