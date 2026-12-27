"""Merry Little Home content bot. Runs on GitHub Actions, free, with no secrets.

python make.py pins    draw every pin image listed in jobs.json that is missing in pins/
python make.py video   make one product video, write out/<id>.mp4 and add it to feed.json
"""
import asyncio, datetime as dt, io, json, math, os, re, subprocess, sys, time, wave
import numpy as np, requests
from PIL import Image, ImageDraw, ImageFont, ImageOps

SHOP = 'https://merrylittlehome.myshopify.com'
PAPER, INK, STONE, TERRA, SAGE, LINEN = '#FBF8F2', '#3B3028', '#6B5D51', '#A4573C', '#5A6B52', '#EDE3D6'
W, H, FPS = 1080, 1920, 30
UA = {'User-Agent': 'Mozilla/5.0 (Merry Little Home content bot)'}
_c = {}

def get(url, **kw):
    for n in range(4):
        try:
            r = requests.get(url, headers=UA, timeout=40, **kw)
            if r.status_code == 200: return r
        except requests.RequestException: pass
        time.sleep(3 * (n + 1))
    raise RuntimeError('no answer from ' + url.split('?')[0])

def load(url):
    if url not in _c:
        _c[url] = Image.open(io.BytesIO(get(url + ('&' if '?' in url else '?') + 'width=1400').content)).convert('RGB')
    return _c[url]

def font(size, w='Bold'):
    f = ImageFont.truetype('DMSans.ttf', size); f.set_variation_by_name(w); return f

def wrap(d, text, f, w):
    out, cur = [], ''
    for word in text.split():
        t = (cur + ' ' + word).strip()
        if d.textlength(t, font=f) <= w: cur = t
        else: out.append(cur); cur = word
    return out + [cur]

def fit(d, text, w, size, lines, weight='Bold'):
    while True:
        f = font(size, weight); L = wrap(d, text, f, w)
        if (len(L) <= lines and all(d.textlength(x, font=f) <= w for x in L)) or size < 24: return f, L
        size -= 4

def studio(im):
    c = [im.getpixel(p) for p in ((3, 3), (im.width - 4, 3), (3, im.height - 4), (im.width - 4, im.height - 4))]
    return min(min(x) for x in c) > 236

def photo(im, w, h):
    if studio(im):
        bg = Image.new('RGB', (w, h), 'white'); im = ImageOps.contain(im, (w - 60, h - 60), Image.LANCZOS)
        bg.paste(im, ((w - im.width) // 2, (h - im.height) // 2)); return bg
    return ImageOps.fit(im, (w, h), Image.LANCZOS)

def lines(d, x, y, L, f, fill, lh):
    for t in L: d.text((x, y), t, font=f, fill=fill); y += lh
    return y

# ---------- pins ----------
def pin(j, out):
    head, facts, src = j['head'], j['facts'], load(j['photo'])
    im = Image.new('RGB', (1000, 1500), PAPER); d = ImageDraw.Draw(im)
    if j['layout'] == 0:
        f, L = fit(d, head, 880, 96, 3); lh = int(f.size * 1.08)
        lines(d, 60, 70 + (3 - len(L)) * lh // 3, L, f, INK, lh)
        im.paste(photo(src, 1000, 1000), (0, 420)); d.rectangle([0, 1420, 1000, 1500], fill=INK)
        ff = font(32, 'Medium'); d.text((60, 1440), 'merrylittlehome', font=ff, fill=PAPER)
        n = d.textlength(facts[0], font=ff)
        if n < 560: d.text((940 - n, 1440), facts[0], font=ff, fill=LINEN)
    elif j['layout'] == 1:
        im.paste(photo(src, 1000, 1000), (0, 0)); d.rectangle([0, 1000, 1000, 1500], fill=INK)
        f, L = fit(d, head, 880, 80, 3); y = lines(d, 60, 1045, L, f, PAPER, int(f.size * 1.1)) + 14
        for t in facts[:2]:
            ff, LL = fit(d, t, 880, 38, 1, 'Medium')
            if y < 1390: y = lines(d, 60, y, LL, ff, LINEN, 52)
        d.text((60, 1440), 'merrylittlehome', font=font(28, 'Medium'), fill='#CDBBA8')
    else:
        im.paste(photo(src, 1000, 800), (0, 0))
        f, L = fit(d, head, 880, 72, 2); y = lines(d, 60, 840, L, f, TERRA, int(f.size * 1.1)) + 20
        for t in facts[:4]:
            ff, LL = fit(d, t, 800, 42, 2, 'Medium')
            d.rounded_rectangle([60, y + 8, 94, y + 42], 9, fill=SAGE)
            d.line([(68, y + 26), (75, y + 33), (87, y + 17)], fill='white', width=5)
            y = lines(d, 124, y, LL, ff, INK, 52) + 16
        d.text((60, 1440), 'merrylittlehome', font=font(28, 'Medium'), fill=STONE)
    im.save(out, quality=88)

def pins():
    os.makedirs('pins', exist_ok=True); n = 0
    for j in json.load(open('jobs.json'))['pins']:
        out = f'pins/{j["name"]}.jpg'
        if not os.path.exists(out): pin(j, out); n += 1
    print('pins drawn:', n)

# ---------- video ----------
PH = 1230                                       # height of the photo area
def scene(ph, text, small, bg, fg, first=False):
    """Returns (oversized photo, text block)"""
    s = 1.32; im = photo(ph, int(W * s), int(PH * s))
    b = Image.new('RGB', (W, H - PH), bg); d = ImageDraw.Draw(b)
    f, L = fit(d, text, W - 140, 132, 3); lh = int(f.size * 1.06)
    y = lines(d, 70, max(50, (560 - lh * len(L) - (70 if small else 0)) // 2), L, f, fg, lh)
    if small: d.text((70, y + 18), small, font=font(46, 'Medium'), fill=fg)
    return np.asarray(im), np.asarray(b)

def camera(big, t, k):
    """Fast push that settles, direction changes from scene to scene."""
    import cv2
    e = 1 - math.exp(-5 * t); bh, bw = big.shape[:2]
    z = (1.30 - 0.22 * e) if k % 2 else (1.06 + 0.20 * e)
    w, h = bw / z, bh / z; mx, my = bw - w, bh - h
    fx, fy = [(.5, .5), (.2 + .3 * e, .35), (.8 - .3 * e, .6), (.5, .2 + .3 * e)][k % 4]
    M = np.float32([[W / w, 0, -mx * fx * W / w], [0, PH / h, -my * fy * PH / h]])
    return cv2.warpAffine(big, M, (W, PH), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)

def spoken(t):
    for a, b in ((r'(?<=\d) lb(?= stepper)', ' pound'), (r'(?<=\d) in(?= (wide seat|monitor|square base))', ' inch'), (r'(?<=\d) x (?=\d)', ' by '), (r'(?<=\d) in\b(?! (one|a|the|each)\b)', ' inches'), (r'(?<=\d) lb\b', ' pounds'), (r'(?<=\d)W\b', ' watts'), (r'°F', 'degrees')):
        t = re.sub(a, b, t)
    return t

def speak(text, path):
    try:
        import edge_tts
        asyncio.run(asyncio.wait_for(edge_tts.Communicate(text, 'en-US-AvaMultilingualNeural', rate='+8%').save(path), 40))
        raw = subprocess.run(['ffmpeg', '-v', 'error', '-i', path, '-f', 's16le', '-ar', '44100', '-ac', '1', '-'], capture_output=True, check=True).stdout
        a = np.frombuffer(raw, np.int16).astype(np.float32) / 32768
        loud = np.where(np.abs(a) > .012)[0]
        return a[max(0, loud[0] - 900):loud[-1] + 2500] if len(loud) else None
    except Exception as e:
        print('voice skipped:', type(e).__name__); return None

def music(total, cuts, seed):
    sr = 44100; n = int(total * sr); t = np.arange(n) / sr; rng = np.random.default_rng(seed)
    out = np.zeros(n, np.float32); root = [220, 246.94, 196, 261.63][seed % 4]
    chords = [(1, 1.26, 1.498), (.8909, 1.122, 1.335), (.75, .9439, 1.122), (.8909, 1.122, 1.335)]
    beat = 60 / 112
    for b in range(int(total / beat) + 1):
        i = int(b * beat * sr); m = min(n - i, int(.45 * sr))
        if m <= 0: break
        x = np.arange(m) / sr
        out[i:i + m] += .20 * np.sin(2 * np.pi * (52 * x + 7 * (1 - np.exp(-30 * x)))) * np.exp(-9 * x)
        f = root * chords[(b // 4) % 4][b % 3] * (2 if b % 4 == 3 else 1)
        out[i:i + m] += .075 * (np.sin(2 * np.pi * f * x) + .4 * np.sin(4 * np.pi * f * x)) * np.exp(-6 * x)
    for c in cuts:
        i = int(c * sr); m = min(n - i, int(.16 * sr))
        if m > 0: out[i:i + m] += .10 * rng.standard_normal(m) * np.exp(-28 * np.arange(m) / sr)
    return out

def video():
    J = json.load(open('jobs.json')); feed = json.load(open('feed.json')) if os.path.exists('feed.json') else []
    ideas = [p for p in J['pins'] if p['product']]; used = [f['idea'] for f in feed]
    last = [f['product'] for f in feed[-6:]]
    ideas.sort(key=lambda p: (used.count(p['name']), p['product'] in last, [f['product'] for f in feed].count(p['product'])))
    for idea in ideas:                          # the first product that is really on sale now
        try: pr = get(f'{SHOP}/products/{idea["product"]}.js').json()
        except RuntimeError as e: print(e); continue
        if pr.get('available'): break
    else: raise SystemExit('nothing on sale')
    P = next(p for p in J['products'] if p['handle'] == idea['product'])
    price = min(v['price'] for v in pr['variants'] if v['available']) / 100
    many = len({v['price'] for v in pr['variants'] if v['available']}) > 1
    ph = [idea['photo']] + [u for u in P['photos'] if u != idea['photo']]
    facts = list(idea['facts'])
    for p in J['pins']:                         # top up short lists with other facts of the same product
        if p['product'] == idea['product']:
            for f in p['facts']:
                if len(facts) < 3 and f.lower() not in [x.lower() for x in facts]: facts.append(f)
    facts = facts[:4]; ptxt = f'{"From " if many else ""}${price:,.2f}'
    later = os.environ.get('NOPRICE') == '1'     # videos that go out weeks later carry no price
    text = [idea['head']] + facts + ['See it at Merry Little Home' if later else ptxt]
    say = [idea['head']] + facts + ['See the price and sizes at Merry Little Home.' if later else f'It is {"from " if many else ""}{price:.0f} dollars at Merry Little Home.']
    cols = [(INK, PAPER), (PAPER, INK), (TERRA, '#FFFFFF'), (SAGE, '#FFFFFF'), (LINEN, INK), (INK, PAPER)]
    S, dur, voices = [], [], []
    for k, t in enumerate(text):
        end = k == len(text) - 1; bg, fg = cols[0] if k == 0 else cols[5] if end else cols[1 + (k - 1) % 4]
        S.append(scene(load(ph[k % len(ph)]) if not end else load(ph[0]), t, 'merrylittlehome.myshopify.com' if end else P['name'] if k == 0 else '', bg, fg, k == 0))
        v = speak(spoken(say[k]), f'/tmp/v{k}.mp3'); voices.append(v)
        dur.append(max(1.7 if k in (0, len(text) - 1) else 1.25, (len(v) / 44100 + .12) if v is not None else 0))
    cuts = np.concatenate([[0], np.cumsum(dur)]); total = float(cuts[-1])
    a = music(total, cuts[1:-1], len(feed))
    if any(v is not None for v in voices): a *= .45
    for c, v in zip(cuts, voices):
        if v is not None: i = int(c * 44100); m = min(len(v), len(a) - i); a[i:i + m] += v[:m] * .95
    a = np.clip(a / max(.9, np.abs(a).max()) * .9, -1, 1)
    with wave.open('/tmp/a.wav', 'wb') as w: w.setnchannels(1); w.setsampwidth(2); w.setframerate(44100); w.writeframes((a * 32767).astype(np.int16).tobytes())
    vid = dt.datetime.now(dt.timezone.utc).strftime('%Y%m%d%H%M%S') + '-' + idea['name']; os.makedirs('out', exist_ok=True); out = f'out/{vid}.mp4'
    ff = subprocess.Popen(['ffmpeg', '-y', '-v', 'error', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{W}x{H}', '-r', str(FPS), '-i', '-', '-i', '/tmp/a.wav',
        '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '20', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '160k', '-shortest', '-movflags', '+faststart', out], stdin=subprocess.PIPE)
    frame = np.empty((H, W, 3), np.uint8)
    for n in range(int(total * FPS)):
        t = n / FPS; k = int(np.searchsorted(cuts, t, 'right') - 1); u = t - cuts[k]; big, block = S[k]
        frame[:PH] = camera(big, u + (.12 if k == 0 else 0), k)
        slide = 0 if k == 0 else int(70 * math.exp(-16 * u))
        frame[PH:] = block[0, 0]
        frame[PH + slide:] = block[:H - PH - slide]
        ff.stdin.write(frame.tobytes())
    ff.stdin.close()
    if ff.wait(): raise SystemExit('ffmpeg failed')
    ai = any(v is not None for v in voices)
    title = f'{idea["phrase"]}: {idea["head"].rstrip(".")}'[:90] + ' #Shorts'
    desc = '\n'.join([pr['title'] + '.' if later else f'{pr["title"]}, {ptxt} at the time of posting.', f'{SHOP}/products/{idea["product"]}?utm_source=youtube&utm_medium=social&utm_campaign=bot', '',
        *('- ' + f for f in facts), '', 'Sold in our own store, Merry Little Home, an independent U.S. online retailer. Suppliers ship the orders.', 'Voice made with AI.' if ai else '']).strip()
    repo = os.environ.get('GITHUB_REPOSITORY', 'local/local')
    feed.append(dict(id=vid, idea=idea['name'], product=idea['product'], title=title, description=desc, seconds=round(total, 1), ai_voice=ai,
        video=f'https://github.com/{repo}/releases/download/videos/{vid}.mp4', made=dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds')))
    json.dump(feed, open('feed.json', 'w'), indent=1, ensure_ascii=False); print(out, round(total, 1), 's', title)

if __name__ == '__main__':
    if sys.argv[1] == 'pins': pins()
    else:
        for _ in range(int(os.environ.get('COUNT') or 1)): video()
