# streamframe

Scrapes YouTube live chat, viewer count, and subscriber count — **no API key required** — and broadcasts everything over a local WebSocket. Emoji are decoded as either cached PNG images (custom channel emoji) or standard Unicode characters.

Designed to feed overlays, bots, or any local consumer over `ws://localhost:7000`.

---

## Features

- **Live chat** — messages with structured segments (text + emoji) via [pytchat](https://github.com/taizan-hokuto/pytchat)
- **Viewer & subscriber count** — scraped from the YouTube watch page every 30 s
- **Custom emoji** — decoded from a local PNG cache built from a HAR export
- **Unicode emoji** — standard emoji (😂 🇻🇳 etc.) decoded to characters via `emoji-unicode.js`
- **No YouTube Data API** — zero quota usage

---

## How it works

```
YouTube live stream
      │
      ▼
chat_service.py   ← pytchat (chat) + aiohttp scrape (viewers/subs)
      │
      ▼  WebSocket  ws://localhost:7000
      │
      ▼
your overlay / bot / consumer
```

### Message format

**Chat message:**
```json
{
  "type": "chat",
  "time": "21:05",
  "username": "viewer123",
  "channelId": "UCxxxxx",
  "message": "hello :face-purple-crying:",
  "segments": [
    { "t": "text",  "v": "hello " },
    { "t": "emoji", "id": "g6_km98...", "url": "https://yt3.ggpht.com/..." }
  ],
  "isMod": false,
  "isMember": true,
  "isOwner": false
}
```

**Stats update** (every 30 s):
```json
{
  "type": "stats",
  "viewers": 142,
  "subs": "1.2K",
  "title": "Live stream title"
}
```

**Stream info** (on connect and stream start):
```json
{
  "type": "stream_info",
  "videoId": "dQw4w9WgXcQ"
}
```

---

## Setup

### Install dependencies

```bash
pip install -r requirements.txt
```

### Configure

Edit `chat_service.py`:

```python
YT_HANDLE      = 'yourchannel'   # your YouTube @handle (no @)
WS_PORT        = 7000            # WebSocket port
STATS_INTERVAL = 30              # seconds between viewer/sub scrape
```

### Run

```bash
python3 chat_service.py
```

The service finds your active live stream automatically and reconnects when it ends and a new one starts.

---

## Chat overlay for OBS

`chat-overlay.html` is a ready-to-use transparent browser source you can drop on top of **any** OBS scene. It connects to the relay, renders custom emoji and Unicode emoji, and falls back to the YouTube Data API if the relay is unreachable.

**Quick setup:**

1. Copy `chat-overlay.html` and `config.js` to the same folder on your machine
2. Edit `config.js` (do **not** edit the HTML file):

```js
const WS_URL    = 'ws://localhost:7000'; // or ws://<device-ip>:7000
const EMOJI_DIR = 'file:///path/to/streamframe/emoji-cache/';
const CUSTOM_EMOJI = { /* paste emoji-cache/emoji-map.json contents here */ };
```

3. *(Optional)* Inline `emoji-unicode.js` into the marked `<script>` block at the top of `chat-overlay.html` to enable standard emoji shortcodes (`:loudly_crying_face:` → 😭). OBS blocks external `file://` script imports so it must be pasted in directly.

4. In OBS: **Sources → + → Browser → Local File** → select `chat-overlay.html`
   - Width: `1920` · Height: `1080`
   - Check **Refresh browser when scene becomes active**

**Customise position and size** by editing the `#chat-wrap` block in the `<style>` section of `chat-overlay.html`:

```css
#chat-wrap {
  bottom: 80px;   /* distance from bottom */
  left: 24px;     /* distance from left */
  width: 360px;   /* chat panel width */
  max-height: 480px;
}
```

---

## Emoji decoding

### Custom channel emoji (PNG images)

Custom emoji appear in chat as `{ "t": "emoji", "id": "...", "url": "..." }` segments. Build the local image cache from a browser HAR export:

1. Open your live stream in Chrome/Firefox
2. DevTools → **Network** tab → let chat load
3. Right-click → **Save all as HAR with content**
4. Run:

```bash
python3 har-extract.py path/to/archive.har
```

This saves PNGs to `emoji-cache/` and updates `emoji-cache/emoji-map.json` (id → filename).  
Shortcode → ID mapping reference: [brainwo's gist](https://gist.github.com/brainwo/8ea346ff73ace01aa5b7dd23014246e6)

### Standard Unicode emoji

`emoji-unicode.js` contains a 4968-entry map of shortcode → Unicode character (including country flags like 🇻🇳). Generated from the Python [`emoji`](https://pypi.org/project/emoji/) library.

Consumers can use this map to render `:loudly_crying_face:` → 😭 without any image.

---

## Running on a separate device (Raspberry Pi or any Linux machine)

This is useful if you want the relay always running without keeping a terminal open on your main PC.

### Step 1 — Prepare the device

SSH into the device and install dependencies:

```bash
ssh user@192.168.1.x

sudo apt update
sudo apt install -y python3 python3-pip git
```

### Step 2 — Copy the project to the device

On your **main machine**, copy the project over:

```bash
scp -r ~/path/to/streamframe user@192.168.1.x:~/streamframe
```

Or clone directly on the device if you have it on GitHub:

```bash
git clone https://github.com/youruser/streamframe.git ~/streamframe
```

### Step 3 — Install Python dependencies on the device

```bash
ssh user@192.168.1.x
cd ~/streamframe
pip install -r requirements.txt
```

### Step 4 — Configure

Edit `chat_service.py` on the device:

```bash
nano ~/streamframe/chat_service.py
```

Set your handle and make sure the service listens on all interfaces (so your main PC can connect):

```python
YT_HANDLE = 'yourchannel'
WS_HOST   = '0.0.0.0'        # listen on all interfaces, not just localhost
WS_PORT   = 7000
```

### Step 5 — Test it manually first

```bash
python3 ~/streamframe/chat_service.py
```

You should see:
```
21:05:00  INFO  streamframe chat relay starting on ws://0.0.0.0:7000
21:05:00  INFO  live video found: dQw4w9WgXcQ
21:05:00  INFO  starting chat relay for dQw4w9WgXcQ
```

From your main machine, verify the WebSocket is reachable:

```bash
# install wscat if needed: npm install -g wscat
wscat -c ws://192.168.1.x:7000
```

You should connect and start receiving chat JSON when viewers send messages.

### Step 6 — Install as a systemd service (auto-start on boot)

On the device, create the service file:

```bash
sudo nano /etc/systemd/system/streamframe.service
```

Paste this — replace `youruser` with your actual username and update the path if needed:

```ini
[Unit]
Description=streamframe YouTube Chat Relay
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=youruser
ExecStart=/usr/bin/python3 /home/youruser/streamframe/chat_service.py
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
```

Enable and start:

```bash
sudo systemctl daemon-reload
sudo systemctl enable streamframe
sudo systemctl start streamframe
```

Check it's running:

```bash
sudo systemctl status streamframe
```

### Step 7 — Point your overlay to the device

In `config.js`, change `WS_URL` to the device's local IP:

```js
const WS_URL = 'ws://192.168.1.x:7000';
```

### Useful commands

```bash
# view live logs
sudo journalctl -u streamframe -f

# restart after config change
sudo systemctl restart streamframe

# stop the service
sudo systemctl stop streamframe

# disable auto-start
sudo systemctl disable streamframe
```

### Find the device's IP address

```bash
# on the device
hostname -I
```

---

## Requirements

- Python 3.10+
- No YouTube API key needed
