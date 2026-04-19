// yt-chat-relay — user config
// Edit this file. Do NOT edit chat-overlay.html directly.

const WS_URL      = 'ws://localhost:7000';  // relay WebSocket URL
const MAX_ROWS    = 20;                      // max visible chat lines
const EMOJI_DIR   = '';                      // path to emoji-cache/ folder
                                             // e.g. 'file:///home/you/yt-chat-relay/emoji-cache/'

// Custom channel emoji — paste emoji-cache/emoji-map.json contents here
// Format: { "emoji-id": "filename.png", ... }
const CUSTOM_EMOJI = {};

// YouTube Data API fallback (optional — chat still works without this)
const YT_API_KEY    = '';
const YT_CHANNEL_ID = '';
const FALLBACK_WAIT = 15000; // ms before switching to API if relay is down
