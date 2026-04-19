#!/usr/bin/env python3
"""
DEV.STREAM — YouTube Live Chat relay
Run on Raspberry Pi as a systemd service.
Uses pytchat (no API quota) for chat.
Scrapes viewer + sub count directly from YouTube pages (no API key).
Serves chat + stats over WebSocket to OBS overlay on your main machine.
"""

import asyncio
import json
import logging
import os
import re
import aiohttp
from aiohttp import web
import pytchat
import websockets
from datetime import datetime

# ══════════════════════════════════════════════════════════════════
# CONFIG
# ══════════════════════════════════════════════════════════════════
YT_HANDLE      = 'daopctn'   # your YouTube @handle (no @)
WS_HOST        = '0.0.0.0'
WS_PORT        = 7000
HTTP_PORT      = 7001         # quotes HTTP server
STATS_INTERVAL = 30           # seconds between viewer/sub scrape
QUOTES_FILE    = os.path.join(os.path.dirname(__file__), 'quotes.json')
DONATION_FILE  = os.path.join(os.path.dirname(__file__), 'donation.json')
# ══════════════════════════════════════════════════════════════════

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s  %(levelname)s  %(message)s',
    datefmt='%H:%M:%S',
)
log = logging.getLogger('chat-relay')

clients: set = set()
current_video_id: str | None = None

HEADERS = {'User-Agent': 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/120 Safari/537.36'}


# ── WebSocket server ───────────────────────────────────────────────

async def ws_handler(websocket, path=None):
    clients.add(websocket)
    log.info(f'overlay connected  ({len(clients)} total)')
    if current_video_id:
        try:
            await websocket.send(json.dumps({'type': 'stream_info', 'videoId': current_video_id}))
        except Exception:
            pass
    try:
        await websocket.wait_closed()
    finally:
        clients.discard(websocket)
        log.info(f'overlay disconnected  ({len(clients)} remaining)')


async def broadcast(payload: dict):
    if not clients:
        return
    data = json.dumps(payload, ensure_ascii=False)
    await asyncio.gather(*[c.send(data) for c in clients], return_exceptions=True)


# ── YouTube scraping ───────────────────────────────────────────────

async def find_live_video() -> str:
    """Scrape /@handle/live to find the live video ID — no API key needed."""
    url = f'https://www.youtube.com/@{YT_HANDLE}/live'
    while True:
        try:
            async with aiohttp.ClientSession() as s:
                async with s.get(url, headers=HEADERS, timeout=aiohttp.ClientTimeout(total=10), allow_redirects=True) as r:
                    text = await r.text()
                    m = re.search(r'"videoId":"([a-zA-Z0-9_-]{11})"', text)
                    if m:
                        vid = m.group(1)
                        log.info(f'live video found: {vid}')
                        return vid
        except Exception as e:
            log.warning(f'error finding live video: {e}')
        log.info('no live stream yet — retrying in 10s')
        await asyncio.sleep(10)


async def scrape_stats(video_id: str):
    """Scrape viewer count + sub count from ytInitialData in watch page."""
    url = f'https://www.youtube.com/watch?v={video_id}'
    try:
        async with aiohttp.ClientSession() as s:
            async with s.get(url, headers=HEADERS, timeout=aiohttp.ClientTimeout(total=10)) as r:
                text = await r.text()

        viewers = None
        subs = None

        # viewer count: first run text in videoViewCountRenderer
        m = re.search(r'"videoViewCountRenderer".*?"runs":\[{"text":"(\d[\d,]*)"}', text)
        if m:
            viewers = int(m.group(1).replace(',', ''))

        # subscriber count: label text e.g. "141 người đăng ký"
        m = re.search(r'"subscriberCountText".*?"label":"([^"]+)"', text)
        if m:
            n = re.search(r'[\d,.]+[KMB]?', m.group(1))
            if n:
                subs = n.group(0)

        # video title from videoDetails
        title = None
        m = re.search(r'"videoDetails".*?"title":"([^"]+)"', text)
        if m:
            title = m.group(1)

        if viewers is not None or subs is not None or title is not None:
            await broadcast({'type': 'stats', 'viewers': viewers, 'subs': subs, 'title': title})
            log.info(f'stats — viewers: {viewers}, subs: {subs}, title: {title}')

    except Exception as e:
        log.warning(f'stats scrape error: {e}')


async def stats_loop(video_id: str):
    """Periodically scrape and broadcast stats while stream is live."""
    while current_video_id == video_id:
        await scrape_stats(video_id)
        await asyncio.sleep(STATS_INTERVAL)


# ── Chat relay loop ────────────────────────────────────────────────

def build_message(item) -> dict | None:
    if item.type not in ('textMessage', 'superChatEvent', 'superStickerEvent'):
        return None

    segments = []
    try:
        for seg in item.messageEx:
            if seg.type == 'text':
                segments.append({'t': 'text', 'v': seg.textRun.text})
            elif seg.type == 'emoji':
                e = seg.emoji
                if e.url:
                    log.info(f'emoji id={e.id!r} url={e.url!r} custom={e.isCustomEmoji}')
                    segments.append({'t': 'emoji', 'id': e.id, 'url': e.url})
                elif e.txt:
                    segments.append({'t': 'text', 'v': e.txt})
    except Exception:
        segments = [{'t': 'text', 'v': item.message}]

    msg = {
        'type':      'chat',
        'time':      datetime.now().strftime('%H:%M'),
        'username':  item.author.name,
        'channelId': item.author.channelId,
        'message':   item.message,
        'segments':  segments,
        'isMod':     item.author.isChatModerator,
        'isMember':  item.author.isChatSponsor,
        'isOwner':   item.author.isChatOwner,
    }
    if item.type in ('superChatEvent', 'superStickerEvent'):
        msg['superchat'] = True
        msg['amount']    = item.amountString
    return msg


async def chat_loop():
    global current_video_id
    while True:
        video_id = await find_live_video()
        current_video_id = video_id
        await broadcast({'type': 'stream_info', 'videoId': video_id})
        log.info(f'starting chat relay for {video_id}')

        # start stats scraping in background
        asyncio.ensure_future(stats_loop(video_id))

        try:
            chat = pytchat.create(video_id=video_id, interruptable=False)
            while chat.is_alive():
                for item in chat.get().sync_items():
                    payload = build_message(item)
                    if payload:
                        log.debug(f'{payload["username"]}: {payload["message"][:40]}')
                        asyncio.ensure_future(broadcast(payload))
                    maybe_save_quote(payload)
                    await maybe_add_donation(payload)
                await asyncio.sleep(0.5)
        except Exception as e:
            log.warning(f'chat error: {e}')

        current_video_id = None
        log.info('stream ended — waiting 30s then looking for next stream')
        await asyncio.sleep(30)


# ── Quotes ────────────────────────────────────────────────────────

def load_quotes() -> list:
    if os.path.exists(QUOTES_FILE):
        try:
            with open(QUOTES_FILE) as f:
                return json.load(f)
        except Exception:
            pass
    return []

def save_quote(text: str, author: str):
    quotes = load_quotes()
    quotes.append({
        'timestamp': datetime.now().strftime('%Y-%m-%d %H:%M'),
        'text':      text,
        'author':    author,
    })
    with open(QUOTES_FILE, 'w') as f:
        json.dump(quotes, f, ensure_ascii=False, indent=2)
    log.info(f'quote saved: [{author}] {text[:60]}')

def maybe_save_quote(msg: dict):
    """Called for every chat message. Saves if it starts with !q or !quote."""
    raw = (msg.get('message') or '').strip()
    m = re.match(r'^!q(?:uote)?\s+(.+)', raw, re.IGNORECASE)
    if m:
        save_quote(m.group(1).strip(), msg['username'])


# ── Donation ──────────────────────────────────────────────────────

def load_donation() -> int:
    if os.path.exists(DONATION_FILE):
        try:
            with open(DONATION_FILE) as f:
                return int(json.load(f).get('total', 0))
        except Exception:
            pass
    return 0

def persist_donation(total: int):
    with open(DONATION_FILE, 'w') as f:
        json.dump({'total': total}, f)

async def maybe_add_donation(msg: dict):
    if msg is None or not msg.get('isOwner'):
        return
    raw = (msg.get('message') or '').strip()
    m = re.search(r'donate\s+([\d,\.]+)\s*vnd', raw, re.IGNORECASE)
    if not m:
        return
    amount_str = re.sub(r'[,\.]', '', m.group(1))
    try:
        amount = int(amount_str)
    except ValueError:
        return
    total = load_donation() + amount
    persist_donation(total)
    log.info(f'donation +{amount:,} VND  →  total {total:,} VND')
    await broadcast({'type': 'donation', 'total': total})


# ── HTTP server (quotes API) ───────────────────────────────────────

async def handle_quotes(request):
    quotes = load_quotes()
    return web.Response(
        text=json.dumps(quotes, ensure_ascii=False),
        content_type='application/json',
        headers={'Access-Control-Allow-Origin': '*'},
    )

async def handle_donation(request):
    return web.Response(
        text=json.dumps({'total': load_donation()}, ensure_ascii=False),
        content_type='application/json',
        headers={'Access-Control-Allow-Origin': '*'},
    )

async def start_http():
    app = web.Application()
    app.router.add_get('/quotes', handle_quotes)
    app.router.add_get('/donation', handle_donation)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, '0.0.0.0', HTTP_PORT)
    await site.start()
    log.info(f'quotes API on http://0.0.0.0:{HTTP_PORT}/quotes')


# ── Entry point ────────────────────────────────────────────────────

async def main():
    log.info(f'DEV.STREAM chat relay starting on ws://{WS_HOST}:{WS_PORT}')
    await start_http()
    async with websockets.serve(ws_handler, WS_HOST, WS_PORT):
        await chat_loop()


asyncio.run(main())
