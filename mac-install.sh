#!/usr/bin/env bash
# StreamFinder on a Mac (macOS 13+, Apple Silicon or Intel), one command in Terminal:
#   curl -fsSL https://raw.githubusercontent.com/poruto/stream-finder-torrent/master/mac-install.sh | bash
#
# Installs Homebrew when missing, then Python, git and ffmpeg, the app in its own Python
# environment, TorrServer and local Whisper, and runs them as launchd agents from every
# login on: restarted if they crash, updated from GitHub every 30 minutes.
# Control them with:  streamfinder start | stop | restart | status | update | logs
# Run it again any time: it updates and only adds what is missing.
set -euo pipefail

REPO_URL="https://github.com/poruto/stream-finder-torrent.git"
DIR="${STREAMFINDER_DIR:-$HOME/stream-finder-torrent}"
TS_TAG="${TORRSERVER_TAG:-MatriX.147}"
AGENTS="$HOME/Library/LaunchAgents"
LOGS="$HOME/Library/Logs/StreamFinder"
DOMAIN="gui/$(id -u)"

# --refresh (used by `streamfinder update`): only rewrite the agents and the command.
REFRESH=0
[ "${1:-}" = "--refresh" ] && REFRESH=1

[ "$(uname -s)" = Darwin ] || { echo "This installer is for macOS."; exit 1; }

# Homebrew: /opt/homebrew on Apple Silicon, /usr/local on Intel.
for brew in /opt/homebrew/bin/brew /usr/local/bin/brew; do
  [ -x "$brew" ] && eval "$("$brew" shellenv)" && break
done
if ! command -v brew >/dev/null 2>&1; then
  echo "==> Installing Homebrew (asks for your Mac password)"
  /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)" </dev/tty
  for brew in /opt/homebrew/bin/brew /usr/local/bin/brew; do
    [ -x "$brew" ] && eval "$("$brew" shellenv)" && break
  done
fi
BREW="$(brew --prefix)"

if [ "$REFRESH" = 0 ]; then
echo "==> Installing packages"
brew install python@3.12 git ffmpeg
PYTHON="$(brew --prefix python@3.12)/bin/python3.12"

if [ -d "$DIR/.git" ]; then
  echo "==> Updating $DIR"
  git -C "$DIR" fetch -q origin master
  git -C "$DIR" reset -q --hard FETCH_HEAD  # .env, cache/, data/ and bin/ are gitignored
else
  echo "==> Downloading StreamFinder into $DIR"
  git clone -q "$REPO_URL" "$DIR"
fi
cd "$DIR"

[ -x .venv/bin/python ] || "$PYTHON" -m venv .venv
echo "==> Installing Python dependencies"
.venv/bin/python -m pip install -q --disable-pip-version-check -r requirements.txt

echo "==> Downloading TorrServer $TS_TAG"
case "$(uname -m)" in
  arm64) ts_arch=arm64 ;;
  x86_64) ts_arch=amd64 ;;
  *) echo "Unsupported CPU: $(uname -m)"; exit 1 ;;
esac
mkdir -p bin data/torrserver cache
# A running TorrServer keeps its file: stop it first (it is started again below).
launchctl bootout "$DOMAIN/com.streamfinder.torrserver" 2>/dev/null || true
curl -fL -o bin/torrserver.new "https://github.com/YouROK/TorrServer/releases/download/$TS_TAG/TorrServer-darwin-$ts_arch"
chmod +x bin/torrserver.new
mv -f bin/torrserver.new bin/torrserver

if [ ! -f .env ]; then
  cp .env.example .env
  sed -i '' "s|^SECRET_KEY=.*|SECRET_KEY=$(head -c 32 /dev/urandom | od -An -tx1 | tr -d ' \n')|" .env
  sed -i '' "s|^HOST=.*|HOST=0.0.0.0|" .env
  # Port 5000 belongs to the AirPlay Receiver on macOS.
  sed -i '' "s|^PORT=.*|PORT=5001|" .env
fi
echo "Keys and logins can also be entered later on the web: Settings (login admin / admin)."
bash setup-keys.sh .env || true  # asks only for what is still missing
fi  # end of the full install
cd "$DIR"

PORT="$(sed -n 's/^PORT=\([0-9][0-9]*\).*/\1/p' .env | tail -n 1)"
PORT="${PORT:-5001}"
mkdir -p "$AGENTS" "$LOGS"

# A launchd agent: started at login, restarted when it exits (keep_alive=true) or run
# every `interval` seconds. Reloaded only when it changed, unless `force` is given.
add_agent() {
  local name="$1" keep_alive="$2" interval="$3" force="$4"; shift 4
  local label="com.streamfinder.$name" plist="$AGENTS/com.streamfinder.$name.plist" args="" arg
  for arg in "$@"; do args+="    <string>$arg</string>"$'\n'; done
  local schedule="    <key>KeepAlive</key><true/>"
  [ "$keep_alive" = true ] || schedule="    <key>StartInterval</key><integer>$interval</integer>"
  cat > "$plist.new" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key><string>$label</string>
    <key>ProgramArguments</key>
    <array>
$args    </array>
    <key>WorkingDirectory</key><string>$DIR</string>
    <key>EnvironmentVariables</key>
    <dict>
        <key>PATH</key><string>$BREW/bin:/usr/bin:/bin:/usr/sbin:/sbin</string>
        <key>HOME</key><string>$HOME</string>
    </dict>
    <key>RunAtLoad</key><true/>
$schedule
    <key>ThrottleInterval</key><integer>10</integer>
    <key>StandardOutPath</key><string>$LOGS/$name.log</string>
    <key>StandardErrorPath</key><string>$LOGS/$name.log</string>
</dict>
</plist>
PLIST
  if [ "$force" != force ] && cmp -s "$plist.new" "$plist" && launchctl print "$DOMAIN/$label" >/dev/null 2>&1; then
    rm -f "$plist.new"
    return
  fi
  mv -f "$plist.new" "$plist"
  launchctl bootout "$DOMAIN/$label" 2>/dev/null || true
  launchctl bootstrap "$DOMAIN" "$plist"
}

echo "==> Installing the background services"
add_agent torrserver true 0 keep "$DIR/bin/torrserver" -p 8090 -d "$DIR/data/torrserver" -k
add_agent app true 0 keep "$DIR/.venv/bin/gunicorn" --bind "0.0.0.0:$PORT" --workers 1 --threads 8 --timeout 120 app:app

echo "==> Installing the streamfinder command"
# Written next to it and moved into place: `streamfinder update` runs this while the old one is running.
cat > "$BREW/bin/streamfinder.new" <<SCRIPT
#!/usr/bin/env bash
# streamfinder start | stop | restart | status | update | auto-update | logs
set -uo pipefail
DIR="$DIR"
PORT="$PORT"
SCRIPT
cat >> "$BREW/bin/streamfinder.new" <<'SCRIPT'
DOMAIN="gui/$(id -u)"
AGENTS="$HOME/Library/LaunchAgents"
SERVICES=(torrserver app updater)
# Local Whisper for AI subtitles, when installed (install-whisper.sh)
[ -f "$AGENTS/com.streamfinder.whisper.plist" ] && SERVICES+=(whisper)

# Install the newest version from GitHub (fetch + reset, works after force-pushes).
# By hand it also asks for keys that are still missing (the updater has no terminal).
update() {
  git -C "$DIR" fetch -q origin master || return 1
  local keys=0
  if [ "$(git -C "$DIR" rev-parse HEAD)" = "$(git -C "$DIR" rev-parse FETCH_HEAD)" ]; then
    bash "$DIR/setup-keys.sh" "$DIR/.env" || keys=$?
    echo "$(date '+%F %T') already up to date ($(git -C "$DIR" rev-parse --short HEAD))"
    [ "$keys" = 2 ] && launchctl kickstart -k "$DOMAIN/com.streamfinder.app"
    return 0
  fi
  git -C "$DIR" reset -q --hard FETCH_HEAD || return 1
  "$DIR/.venv/bin/python" -m pip install -q --disable-pip-version-check -r "$DIR/requirements.txt" || return 1
  bash "$DIR/setup-keys.sh" "$DIR/.env" || true
  launchctl kickstart -k "$DOMAIN/com.streamfinder.app"
  echo "$(date '+%F %T') updated to $(git -C "$DIR" rev-parse --short HEAD)"
  # Last: the new version may bring new agents or a new version of this command
  # (and may restart the updater that runs this).
  bash "$DIR/mac-install.sh" --refresh
}

start() {
  for name in "${SERVICES[@]}"; do
    launchctl print "$DOMAIN/com.streamfinder.$name" >/dev/null 2>&1 \
      || launchctl bootstrap "$DOMAIN" "$AGENTS/com.streamfinder.$name.plist"
  done
  sleep 3
  status
  echo
  echo "Open on this Mac:     http://127.0.0.1:$PORT"
  echo "Open on your network: http://$(ipconfig getifaddr en0 2>/dev/null || ipconfig getifaddr en1 2>/dev/null || echo localhost):$PORT"
}

stop() {  # until `streamfinder start` or the next login
  for name in "${SERVICES[@]}"; do launchctl bootout "$DOMAIN/com.streamfinder.$name" 2>/dev/null; done
  return 0
}

status() {
  local name state
  for name in "${SERVICES[@]}"; do
    state=$(launchctl print "$DOMAIN/com.streamfinder.$name" 2>/dev/null | awk -F' = ' '/^\tstate = /{print $2; exit}')
    printf '%-11s %s\n' "$name" "${state:-stopped}"
  done
}

case "${1:-status}" in
  start) start ;;
  stop) stop; status ;;
  restart) stop; start ;;
  status) status ;;
  update) update && status ;;
  auto-update) update ;;  # used by the updater agent
  logs) tail -n 50 -f "$HOME/Library/Logs/StreamFinder/"*.log ;;
  *) echo "usage: streamfinder start|stop|restart|status|update|logs"; exit 1 ;;
esac
SCRIPT
chmod +x "$BREW/bin/streamfinder.new"
mv -f "$BREW/bin/streamfinder.new" "$BREW/bin/streamfinder"

# Local Whisper for AI subtitles - on by default (opt out: touch cache/.no-whisper).
if [ "$REFRESH" = 0 ] && [ ! -f cache/.no-whisper ]; then
  bash install-whisper.sh || echo "!! Local Whisper could not be installed - AI subtitles can use a Groq key instead (Settings)."
fi
if [ -x "$HOME/whisper.cpp/build/bin/whisper-server" ] && ! grep -q '^TRANSCRIBE_PROVIDER=' .env; then
  { echo "TRANSCRIBE_PROVIDER=local"; echo "TRANSCRIBE_API_URL=http://127.0.0.1:8178/v1"; } >> .env
  launchctl kickstart -k "$DOMAIN/com.streamfinder.app" 2>/dev/null || true
fi
if [ "$REFRESH" = 1 ] && [ -f "$AGENTS/com.streamfinder.whisper.plist" ]; then
  launchctl kickstart -k "$DOMAIN/com.streamfinder.whisper" 2>/dev/null || true  # new run settings come with the update
fi

# Last: on `streamfinder update` this reloads the updater that runs this script.
add_agent updater false 1800 keep "$BREW/bin/streamfinder" auto-update

if [ "$REFRESH" = 1 ]; then exit 0; fi

streamfinder start
echo
echo "StreamFinder now runs in the background from every login, restarts if it crashes and updates itself."
echo "Settings: login admin / admin (change it there). Command: streamfinder start|stop|restart|status|update|logs"
echo "If macOS asks whether TorrServer or Python may accept incoming connections, allow it (TV and phone)."
open "http://127.0.0.1:$PORT" 2>/dev/null || true
