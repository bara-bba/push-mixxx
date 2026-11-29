"""Pushy's loading screen on the Push (960x160), shown while Mixxx starts or
restarts instead of its boot: the outlined PUSHY word with two echoes that
breathe up and down (the look of pushy-loading.html, font Guisol) and a
hairline bar whose fill is Mixxx's REAL start-up progress (MixxxBootProgress),
the same way boxy's loading screen follows its boot."""
import math
import os
import time

from PIL import Image, ImageChops, ImageDraw, ImageFont

FONT = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fonts', 'Guisol-Bold.ttf')
SIZE = (960, 160)
WORD = 'PUSHY'
FONT_PX = 72          # the word's size at scale 1
STROKE = 2            # outline width
PERIOD = 3.2          # seconds per breath
ECHO_DY = 8           # echoes drift this far up / down
ECHO_OPACITY = 0.35   # at the top of the breath
WORD_Y = 66           # centre of the word
BAR_W, BAR_H, BAR_Y = 220, 2, 127
BAR_DIM = 64          # the track: 25 % white
# the end, as on boxy (its service.py finish()): bar full, the echoes finish
# their breath and settle, hold, the bar converges to the centre, the word
# alone for a moment, then Mixxx
HOLD_SETTLED, CLOSE_TIME, HOLD_STILL = 0.5, 0.5, 2.0

MIXXX_LOG = os.path.expanduser('~/.mixxx/mixxx.log')
# Mixxx's start-up, as its log tells it (Mixxx starts a fresh mixxx.log each
# run): (log line, stage). Stage 0 = Mixxx not running yet (mixxx.service waits
# for the K6), 1 = its process is up, 6 = its main window is on screen.
LOG_STAGES = (('is starting...', 1),
              ('Connecting to database', 2),
              ('Starting library scanner thread', 3),
              ('Creating ControllerManager', 4),
              ('Displaying main window', 5))
# stage -> (floor %, next milestone %, time constant s): between milestones the
# bar creeps toward the next one so it never looks stuck, but never reaches it
# before Mixxx does, and it only goes forward
STAGES = [(0, 12, 4.0),
          (12, 25, 2.0),
          (25, 40, 3.0),
          (40, 62, 4.0),
          (62, 78, 3.0),
          (78, 90, 2.0),
          (90, 100, 0.6)]


def _ease(t):
    """CSS ease-in-out, cubic-bezier(.42, 0, .58, 1)."""
    lo, hi = 0.0, 1.0
    for _ in range(24):
        m = (lo + hi) / 2
        x = 3 * (1 - m) ** 2 * m * 0.42 + 3 * (1 - m) * m ** 2 * 0.58 + m ** 3
        lo, hi = (m, hi) if x < t else (lo, m)
    m = (lo + hi) / 2
    return 3 * (1 - m) * m ** 2 + m ** 3


def _breathe(p):
    """0 -> 1 -> 0 over the loop, eased each half (the HTML's alternate animation)."""
    return _ease(p * 2) if p < 0.5 else _ease((1 - p) * 2)


class MixxxBootProgress:
    """0..1: how far Mixxx is through starting, from what it is really doing.
    window_up() says whether Mixxx's main window is on screen yet."""

    def __init__(self, window_up=lambda: False):
        self._window_up = window_up
        self.reset()

    def reset(self):
        self._stage, self._entered, self._shown = 0, time.monotonic(), 0.0
        self._checked, self._pid = 0.0, None

    def _mixxx(self):
        import psutil
        for p in psutil.process_iter(['name', 'create_time']):
            if (p.info['name'] or '') == 'mixxx':
                return p.pid, p.info['create_time']
        return None, None

    def _log_stage(self, started):
        try:
            if os.stat(MIXXX_LOG).st_mtime < started - 1:
                return 1   # still the previous run's log
            with open(MIXXX_LOG, 'rb') as f:
                text = f.read(512 * 1024).decode('utf-8', 'replace')
        except OSError:
            return 1
        stage = 1
        for needle, st in LOG_STAGES:
            if needle in text:
                stage = max(stage, st)
        return stage

    def _detect(self):
        pid, started = self._mixxx()
        if pid != self._pid:
            if self._pid is not None:   # Mixxx quit or restarted: start over
                self.reset()
            self._pid = pid
        if pid is None:
            return 0
        if self._window_up():
            return 6
        return self._log_stage(started)

    def value(self):
        now = time.monotonic()
        if now - self._checked > 0.5:
            self._checked = now
            new = self._detect()
            if new > self._stage:
                self._stage, self._entered = new, now
        floor, nxt, tau = STAGES[self._stage]
        creep = floor + (nxt - floor - 1) * (1 - math.exp(-(now - self._entered) / tau))
        self._shown = max(self._shown, floor, creep)
        return self._shown / 100


class LoadingPage:
    def __init__(self, progress=None, fallback_font=None):
        self.progress = progress      # MixxxBootProgress (or anything with value() -> 0..1)
        self._fallback = fallback_font
        self._masks = {}   # font px -> outline mask (L) of the word, cropped
        self._t0 = time.monotonic()
        self._shown = False     # the loading screen is up and its end hasn't played yet
        self._done_at = None    # when loading finished (the end is playing)

    def closing(self):
        """True while the end still has to play (call render(done=True) until it's False)."""
        return self._shown

    def _font(self, px):
        try:
            return ImageFont.truetype(FONT, px)
        except OSError:
            return self._fallback or ImageFont.load_default()

    def _mask(self, px):
        """The word's outline only (transparent inside, like -webkit-text-stroke)."""
        m = self._masks.get(px)
        if m is None:
            font = self._font(px)
            l, t, r, b = font.getbbox(WORD, stroke_width=STROKE)
            w, h = r - l + 2, b - t + 2
            outer = Image.new('L', (w, h), 0)
            inner = Image.new('L', (w, h), 0)
            ImageDraw.Draw(outer).text((-l + 1, -t + 1), WORD, font=font, fill=255,
                                       stroke_width=STROKE, stroke_fill=255)
            ImageDraw.Draw(inner).text((-l + 1, -t + 1), WORD, font=font, fill=255)
            m = ImageChops.subtract(outer, inner)
            self._masks[px] = m
        return m

    def _paste(self, img, px, dy, opacity):
        m = self._mask(px)
        if opacity < 1.0:
            m = m.point(lambda v: int(v * opacity))
        x = (SIZE[0] - m.width) // 2
        y = WORD_Y + dy - m.height // 2
        img.paste((255, 255, 255), (x, y), m)

    def render(self, progress=None, done=False):
        """progress 0..1 (default: self.progress.value()); None draws the track only.
        done=True: loading finished, play the end (closing() turns False once it's over)."""
        now = time.monotonic()
        bar = 1.0   # bar length: shrinks to the centre at the end
        if not done:
            if not self._shown or self._done_at is not None:   # a new loading
                self._t0, self._done_at = now, None
            self._shown = True
            if progress is None and self.progress is not None:
                progress = self.progress.value()
            b = _breathe(((now - self._t0) % PERIOD) / PERIOD)
        else:
            if self._done_at is None:   # the breath in progress ends, then the echoes stay settled
                self._done_at = now
                self._settled = self._t0 + math.ceil((now - self._t0) / PERIOD) * PERIOD
            progress, settled = 1.0, self._settled
            b = _breathe(((now - self._t0) % PERIOD) / PERIOD) if now < settled else 0.0
            closing = (now - settled - HOLD_SETTLED) / CLOSE_TIME
            if closing > 0:
                bar = 1 - (1 - math.cos(math.pi * min(1.0, closing))) / 2   # sine in-out
            if now >= settled + HOLD_SETTLED + CLOSE_TIME + HOLD_STILL:
                self._shown, self._done_at = False, None
        img = Image.new('RGB', SIZE, (0, 0, 0))
        op = ECHO_OPACITY * b
        if op > 0.02:
            echo_px = round(FONT_PX * (0.96 + 0.04 * b))
            self._paste(img, echo_px, round(-ECHO_DY * b), op)
            self._paste(img, echo_px, round(ECHO_DY * b), op)
        self._paste(img, FONT_PX, 0, 1.0)
        d = ImageDraw.Draw(img)
        w = round(BAR_W * bar / 2) * 2
        if w > 0:
            x0 = (SIZE[0] - w) // 2
            d.rectangle([x0, BAR_Y, x0 + w - 1, BAR_Y + BAR_H - 1], fill=(BAR_DIM,) * 3)
            fill = round(w * max(0.0, min(1.0, progress or 0.0)))
            if fill > 0:
                d.rectangle([x0, BAR_Y, x0 + fill - 1, BAR_Y + BAR_H - 1], fill=(255, 255, 255))
        return img


if __name__ == '__main__':   # python screen/loading_page.py out.png: a few frames stacked
    import sys
    page = LoadingPage()
    frames = []
    for i in range(5):
        page._shown, page._t0 = True, time.monotonic() - i * PERIOD / 8
        frames.append(page.render(i / 4))
    sheet = Image.new('RGB', (SIZE[0], SIZE[1] * len(frames) + 4 * len(frames)), (255, 0, 0))
    for i, f in enumerate(frames):
        sheet.paste(f, (0, i * (SIZE[1] + 4)))
    sheet.save(sys.argv[1] if len(sys.argv) > 1 else 'loading.png')
