#!/usr/bin/env python3
"""
Extract YouTube emoji images from a HAR file.
Usage: python3 har-extract.py path/to/file.har
"""
import json, sys, os, base64, re

HAR_FILE  = sys.argv[1] if len(sys.argv) > 1 else os.path.expanduser('~/Downloads/archive.har')
CACHE_DIR = os.path.join(os.path.dirname(__file__), 'emoji-cache')
MAP_FILE  = os.path.join(CACHE_DIR, 'emoji-map.json')

os.makedirs(CACHE_DIR, exist_ok=True)

with open(HAR_FILE, 'r', encoding='utf-8') as f:
    har = json.load(f)

# Load existing map
try:
    with open(MAP_FILE) as f:
        emap = json.load(f)
except Exception:
    emap = {}

saved = 0
for entry in har['log']['entries']:
    url = entry['request']['url']
    if not re.search(r'yt3\.(?:ggpht|googleusercontent)\.com.*=w\d+-h\d+', url):
        continue

    content = entry['response']['content']
    body = content.get('text', '')
    if not body:
        continue

    # ID = path segment before = params
    path = url.split('?')[0].split('/')[-1]
    emoji_id = re.sub(r'=w\d+.*$', '', path)
    filename = emoji_id + '.png'
    out_path = os.path.join(CACHE_DIR, filename)

    try:
        encoding = content.get('encoding', '')
        if encoding == 'base64':
            data = base64.b64decode(body)
        else:
            data = body.encode('latin-1')

        with open(out_path, 'wb') as f:
            f.write(data)

        emap[emoji_id] = filename
        saved += 1
        print(f'saved {filename}')
    except Exception as e:
        print(f'skip {emoji_id}: {e}')

with open(MAP_FILE, 'w') as f:
    json.dump(emap, f, ensure_ascii=False, indent=2)

print(f'\ndone — {saved} new emojis, {len(emap)} total in map')
