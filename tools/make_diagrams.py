"""Draws the animated diagrams used in the README (docs/images/*.gif).

Usage:  uv run --with pillow python tools/make_diagrams.py      (needs Pillow and ffmpeg)

Each frame is drawn at 2x and downsampled; ffmpeg builds an optimised palette per GIF.
Colours follow the app's Theme (Source/ui/PlotComponents.h).
"""
import math
import re
import os
import shutil
import subprocess
import sys
import tempfile

from PIL import Image, ImageDraw, ImageFont

W, H, S, FPS = 960, 540, 2, 20
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "docs", "images")

BG = (21, 23, 28)
PANEL = (30, 33, 40)
PLOT = (16, 18, 22)
GRID = (42, 46, 55)
GRID_MAJOR = (58, 63, 75)
TEXT = (216, 220, 228)
DIM = (138, 145, 160)
FAINT = (70, 75, 88)
C1 = (255, 159, 28)      # chain 1
C2 = (46, 196, 182)      # chain 2
PINK = (241, 91, 181)
BLUE = (110, 160, 255)

FONT_CJK = ["/System/Library/Fonts/STHeiti Medium.ttc", "/System/Library/Fonts/PingFang.ttc",
            "C:/Windows/Fonts/msjh.ttc"]
FONT_MONO = ["/System/Library/Fonts/Menlo.ttc", "C:/Windows/Fonts/consola.ttf"]
_fonts = {}


def font(size, mono=False):
    key = (size, mono)
    if key not in _fonts:
        for path in (FONT_MONO if mono else FONT_CJK):
            if os.path.exists(path):
                _fonts[key] = ImageFont.truetype(path, int(size * S))
                break
        else:
            sys.exit("No suitable font found")
    return _fonts[key]


def clamp(x, lo=0.0, hi=1.0):
    return max(lo, min(hi, x))


def ease(x):
    x = clamp(x)
    return x * x * (3 - 2 * x)


def phase(t, start, end):
    return ease((t - start) / (end - start))


def mix(a, b, k):
    return tuple(int(a[i] + (b[i] - a[i]) * k) for i in range(3))


class Frame:
    def __init__(self):
        self.im = Image.new("RGB", (W * S, H * S), BG)
        self.d = ImageDraw.Draw(self.im)

    @staticmethod
    def p(*xy):
        return [v * S for v in xy]

    def box(self, x0, y0, x1, y1, fill=PANEL, outline=None, r=10, width=1.5):
        self.d.rounded_rectangle(self.p(x0, y0, x1, y1), radius=r * S, fill=fill,
                                 outline=outline, width=int(width * S) if outline else 0)

    def text(self, x, y, s, size=14, color=TEXT, anchor="la", mono=False):
        self.d.text((x * S, y * S), s, font=font(size, mono), fill=color, anchor=anchor)

    def width(self, s, size=14, mono=False):
        return font(size, mono).getlength(s) / S

    def line(self, pts, color, width=2):
        self.d.line([v * S for xy in pts for v in xy], fill=color, width=int(width * S), joint="curve")

    def arrow(self, pts, color, width=2, head=8):
        self.line(pts, color, width)
        (x0, y0), (x1, y1) = pts[-2], pts[-1]
        a = math.atan2(y1 - y0, x1 - x0)
        tip = (x1, y1)
        left = (x1 - head * math.cos(a - 0.45), y1 - head * math.sin(a - 0.45))
        right = (x1 - head * math.cos(a + 0.45), y1 - head * math.sin(a + 0.45))
        self.d.polygon([v * S for xy in (tip, left, right) for v in xy], fill=color)

    def dot(self, x, y, r, color):
        self.d.ellipse(self.p(x - r, y - r, x + r, y + r), fill=color)

    def curve(self, x0, x1, fn, color, width=2, n=160):
        self.line([(x0 + (x1 - x0) * i / n, fn(i / n)) for i in range(n + 1)], color, width)

    def finish(self):
        return self.im.resize((W, H), Image.LANCZOS)


def along(pts, u):
    """Point at fraction u of a polyline's length."""
    segs = [math.dist(pts[i], pts[i + 1]) for i in range(len(pts) - 1)]
    target = clamp(u) * sum(segs)
    for i, L in enumerate(segs):
        if target <= L or i == len(segs) - 1:
            k = target / L if L else 0
            return (pts[i][0] + (pts[i + 1][0] - pts[i][0]) * k, pts[i][1] + (pts[i + 1][1] - pts[i][1]) * k)
        target -= L


def stream(f, pts, t, color, n=4, speed=0.7, r=3.5):
    """Dots flowing along a path."""
    for i in range(n):
        x, y = along(pts, (t * speed + i / n) % 1.0)
        f.dot(x, y, r, color)


def title(f, number, s, sub=None):
    f.box(24, 20, 24 + 30, 50, fill=C1, r=7)
    f.text(39, 35, str(number), 17, BG, "mm")
    f.text(66, 35, s, 20, TEXT, "lm")
    if sub:
        f.text(W - 26, 35, sub, 13, DIM, "rm")


def caption(f, lines):
    for i, s in enumerate(lines):
        f.text(W / 2, 478 + i * 24, s, 14, DIM, "mm")


def pill(f, x, y, s, color, size=12, fill=None, mono=False):
    w = f.width(s, size, mono) + 18
    f.box(x, y - 12, x + w, y + 12, fill=fill or mix(PANEL, color, 0.18), outline=mix(PANEL, color, 0.7), r=12, width=1)
    f.text(x + w / 2, y, s, size, mix(TEXT, color, 0.35), "mm", mono)
    return w


def wrap(s, size, max_w):
    out, line = [], ""
    for ch in re.findall(r"[A-Za-z0-9.%]+|.", s):   # keep numbers and words together
        if font(size).getlength(line + ch) / S > max_w:
            out.append(line)
            line = ""
        line += ch
    if line:
        out.append(line)
    return out


def write_gif(frames, name):
    os.makedirs(OUT, exist_ok=True)
    tmp = tempfile.mkdtemp()
    try:
        for i, im in enumerate(frames):
            im.save(os.path.join(tmp, f"f{i:04d}.png"))
        path = os.path.join(OUT, name)
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-framerate", str(FPS), "-i", os.path.join(tmp, "f%04d.png"),
                        "-vf", "split[a][b];[a]palettegen=max_colors=128:stats_mode=full[p];[b][p]paletteuse=dither=none",
                        "-loop", "0", path], check=True)
        print(f"{path}: {len(frames)} frames, {os.path.getsize(path) / 1024:.0f} KB")
    finally:
        shutil.rmtree(tmp)


# ----------------------------------------------------------------------------------------------
# 1. Measurement: test signal -> chain 1 / chain 2 -> spectrum
# ----------------------------------------------------------------------------------------------
def measure_gif():
    seconds = 7.0
    frames = []
    fund_db = -6.0
    h1 = {2: -60, 3: -50, 4: -78, 5: -72, 7: -88}
    h2 = {3: -38, 5: -52, 7: -64, 9: -76, 11: -88, 13: -98}
    floor = -118

    for i in range(int(seconds * FPS)):
        t = i / FPS
        f = Frame()
        title(f, 1, "量測：送出測試訊號，經過你的插件，分析輸出", "Harmonic 分頁 / THD")

        # Signal generator
        f.box(30, 190, 215, 350, outline=GRID_MAJOR)
        f.text(122, 212, "測試訊號", 15, TEXT, "mm")
        f.box(44, 230, 201, 312, fill=PLOT, r=6)
        f.curve(48, 197, lambda u: 271 - 30 * math.sin(2 * math.pi * (u * 2.2 - t * 0.9)), DIM, 2)
        f.text(122, 332, "997 Hz、−6 dBFS 正弦", 12, DIM, "mm")

        # Chains
        chains = [(115, C1, "Chain 1", ["EQ", "Saturator"], 1.3), (295, C2, "Chain 2", ["Tanh（內建）"], 3.2)]
        for y0, col, name, slots, drive in chains:
            f.box(270, y0, 525, y0 + 140, outline=mix(PANEL, col, 0.8))
            f.text(286, y0 + 20, name, 15, col, "lm")
            x = 352
            for s in slots:
                x += pill(f, x, y0 + 20, s, col) + 6
            f.box(284, y0 + 40, 511, y0 + 126, fill=PLOT, r=6)
            norm = math.tanh(drive)
            f.curve(288, 507, lambda u, d=drive, n=norm, y=y0: y + 83 - 32 * math.tanh(d * math.sin(2 * math.pi * (u * 2.2 - t * 0.9))) / n, col, 2)

        paths_in = [[(215, 270), (242, 270), (242, 185), (270, 185)], [(215, 270), (242, 270), (242, 365), (270, 365)]]
        for p in paths_in:
            f.arrow(p, FAINT, 2)
            stream(f, p, t, DIM, n=3)
        paths_out = [[(525, 185), (556, 185), (556, 258), (590, 258)], [(525, 365), (556, 365), (556, 282), (590, 282)]]
        for p, col in zip(paths_out, (C1, C2)):
            f.arrow(p, mix(BG, col, 0.5), 2)
            stream(f, p, t + 0.3, col, n=3)
        f.text(573, 270, "FFT", 11, DIM, "mm")

        # Spectrum
        f.box(590, 100, 934, 440, outline=GRID_MAJOR)
        f.text(606, 120, "頻譜（兩條 chain 疊在一起）", 14, TEXT, "lm")
        px0, px1, py0, py1 = 626, 920, 142, 370
        f.box(px0, py0, px1, py1, fill=PLOT, r=4)

        def fx(hz):
            return px0 + (math.log10(hz) - math.log10(20)) / 3 * (px1 - px0)

        def fy(db):
            return py0 + (0 - db) / 120 * (py1 - py0)

        for hz in (100, 1000, 10000):
            f.line([(fx(hz), py0), (fx(hz), py1)], GRID_MAJOR, 1)
            f.text(fx(hz), py1 + 12, {100: "100", 1000: "1k", 10000: "10k"}[hz], 11, DIM, "mm")
        for db in (-30, -60, -90):
            f.line([(px0, fy(db)), (px1, fy(db))], GRID, 1)
            f.text(px0 - 6, fy(db), str(db), 10, DIM, "rm")

        grow_start = 1.2
        fade = 1 - phase(t, seconds - 0.5, seconds)
        for col, harm, off in ((C1, h1, -3), (C2, h2, 3)):
            items = [(1, fund_db)] + sorted(harm.items())
            for idx, (k, lvl) in enumerate(items):
                hz = 997 * k
                if hz > 20000:
                    continue
                g = phase(t, grow_start + idx * 0.22, grow_start + idx * 0.22 + 0.6) * fade
                if g <= 0:
                    continue
                top = floor + (lvl - floor) * g
                x = fx(hz) + off
                f.line([(x, fy(floor)), (x, fy(top))], col, 3)
                if k > 1 and g > 0.95 and col == C2 and k <= 5:
                    f.text(x + 4, fy(top) - 8, f"H{k}", 10, DIM, "lm")
        f.text(fx(997) + 8, fy(fund_db) + 4, "基頻", 10, DIM, "lm")

        # THD readouts count up with the bars
        g = phase(t, grow_start, grow_start + 2.0) * fade
        for j, (col, name, val) in enumerate(((C1, "Chain 1", 0.67), (C2, "Chain 2", 2.61))):
            x = 610 + j * 160
            f.text(x, 410, "THD " + name, 12, DIM, "lm")
            f.text(x + 148, 410, f"{val * g:.2f} %", 15, col, "rm", mono=True)

        caption(f, ["兩條 chain 同時量測、即時更新；延遲依插件回報的 latency 自動對齊",
                    "八個分頁：Linear、Harmonic、Oscilloscope、Dynamics、Hammerstein、Reverb、Performance、Specs"])
        frames.append(f.finish())
    write_gif(frames, "measure.gif")


# ----------------------------------------------------------------------------------------------
# 2. Plugin version: Off / Play 1 / Play 2 routing with latency alignment
# ----------------------------------------------------------------------------------------------
def routing_gif():
    per = 2.6
    states = 3
    frames = []
    rows = [  # y, label, colour, slots, latency, delay
        (196, "Off", (190, 196, 206), ["原音"], 0, 256),
        (284, "Play 1", C1, ["EQ", "Compressor"], 64, 192),
        (372, "Play 2", C2, ["Linear-phase EQ"], 256, 0),
    ]
    for i in range(int(per * states * FPS)):
        t = i / FPS
        active = int(t // per) % states
        local = (t % per) / per
        pulse = 1 - phase(local, 0, 0.18)
        f = Frame()
        title(f, 2, "插件版：在 DAW 裡邊聽邊比", "Off / Play 1 / Play 2")

        # DAW track
        f.box(28, 219, 196, 349, outline=GRID_MAJOR)
        f.text(112, 240, "DAW 軌道", 15, TEXT, "mm")
        f.box(40, 258, 184, 332, fill=PLOT, r=6)
        for k in range(56):
            x = 44 + k * 2.5
            a = 6 + 24 * abs(math.sin(k * 0.55) * math.sin(k * 0.13 + 1))
            f.line([(x, 295 - a), (x, 295 + a)], mix(PLOT, BLUE, 0.55), 1.4)
        ph = 44 + ((t * 0.35) % 1.0) * 136
        f.line([(ph, 260), (ph, 330)], TEXT, 1.5)

        # Plugin frame
        f.box(232, 86, 778, 446, outline=mix(PANEL, C1, 0.5), width=2)
        f.text(250, 110, "Plugin Analyzer（插件）", 15, TEXT, "lm")
        seg_x = 560
        for k, (_, label, col, *_rest) in enumerate(rows):
            on = k == active
            w = 64
            f.box(seg_x + k * w, 97, seg_x + (k + 1) * w - 3, 123, fill=mix(PANEL, col, 0.55 if on else 0.08),
                  outline=mix(PANEL, col, 0.9 if on else 0.3), r=6, width=1)
            f.text(seg_x + k * w + w / 2 - 1, 110, label, 12, BG if on else DIM, "mm")
        f.box(250, 135, 478, 155, fill=PLOT, r=5)
        f.text(258, 145, "回報給 DAW 的延遲：256 smp", 12, C1, "lm")

        split_x, merge_x = 268, 726
        f.line([(196, 284), (split_x, 284)], DIM, 2)
        stream(f, [(196, 284), (split_x, 284)], t, BLUE, n=2, speed=1.2)
        f.line([(split_x, rows[0][0]), (split_x, rows[-1][0])], FAINT, 2)

        for k, (y, label, col, slots, lat, delay) in enumerate(rows):
            on = k == active
            c = col if on else FAINT
            f.text(282, y - 24, label, 12, col if on else DIM, "lm")
            f.box(330, y - 22, 548, y + 22, fill=PANEL if on else BG, outline=mix(BG, c, 0.9), r=8, width=1.5 if on else 1)
            x = 340
            for s in slots:
                x += pill(f, x, y, s, col if on else FAINT, 11) + 5
            if lat:
                f.text(540, y, f"{lat}", 11, DIM, "rm", mono=True)
            dcol = PINK if on and delay else (DIM if delay else FAINT)
            f.box(576, y - 16, 686, y + 16, fill=PLOT, outline=mix(BG, dcol, 0.8), r=6, width=1)
            f.text(631, y, f"延遲 +{delay}", 12, dcol if delay else FAINT, "mm")
            path = [(split_x, y), (330, y)]
            f.arrow(path, mix(BG, c, 0.9), 2, 7)
            f.line([(548, y), (576, y)], mix(BG, c, 0.9), 2)
            f.line([(686, y), (merge_x, y)], mix(BG, c, 0.9), 2)
            if on:
                stream(f, [(split_x, y), (330, y)], t, col, n=2, speed=1.6)
                stream(f, [(548, y), (576, y)], t, col, n=1, speed=2.0)
                stream(f, [(686, y), (merge_x, y), (merge_x, 284), (778, 284)], t, col, n=3, speed=1.0)
        # Switch
        ay = rows[active][0]
        f.line([(merge_x, ay), (merge_x, 284)], rows[active][2], 3)
        f.dot(merge_x, 284, 6 + 4 * pulse, rows[active][2])
        f.arrow([(merge_x, 284), (808, 284)], rows[active][2], 3)

        # DAW output with a meter
        f.box(808, 219, 934, 359, outline=GRID_MAJOR)
        f.text(871, 240, "DAW 輸出", 15, TEXT, "mm")
        col = rows[active][2]
        for ch in range(2):
            lvl = 0.55 + 0.3 * abs(math.sin(t * 5.1 + ch)) * (0.8 if active == 0 else 1.0)
            x0 = 846 + ch * 26
            f.box(x0, 258, x0 + 16, 322, fill=PLOT, r=3)
            f.box(x0, 322 - 64 * lvl, x0 + 16, 322, fill=col, r=3)
        f.text(871, 340, "總延遲 256 smp", 11, DIM, "mm")

        caption(f, ["三條路徑的總延遲都等於 256 smp（較短的路徑自動補延遲），播放中切換也不會錯位",
                    "每個 slot 有兩個實例：一個量測、一個處理 DAW 音訊；參數即時同步，其他狀態每 0.5 秒同步"])
        frames.append(f.finish())
    write_gif(frames, "routing.gif")


# ----------------------------------------------------------------------------------------------
# 3. MCP: an LLM drives the running window
# ----------------------------------------------------------------------------------------------
def mcp_gif():
    seconds = 10.0
    frames = []
    ask = "把 Chain 2 的 Drive 調到 50%，再比較兩條 chain 的 THD"
    reply = "Drive 調到 50% 後，Chain 2 的 THD 從 0.67% 升到 2.41%，約是 Chain 1 的 3.6 倍"
    req_path = [(330, 246), (370, 246)], [(540, 246), (612, 246)]
    resp_path = [(612, 290), (540, 290)], [(370, 290), (330, 290)]

    for i in range(int(seconds * FPS)):
        t = i / FPS
        f = Frame()
        title(f, 3, "MCP：讓 LLM 操作你正在用的視窗", "App 或 DAW 裡的插件")

        # Chat panel
        f.box(28, 76, 330, 452, outline=GRID_MAJOR)
        f.text(44, 98, "LLM 用戶端（例如 Claude）", 14, TEXT, "lm")
        f.line([(28, 116), (330, 116)], GRID, 1)
        n = int(len(ask) * phase(t, 0.2, 1.8) + 0.5) if t < 1.8 else len(ask)
        lines = wrap(ask[:n], 13, 228)
        if n:
            h = 16 + 20 * len(wrap(ask, 13, 228))
            f.box(78, 130, 318, 130 + h, fill=mix(PANEL, BLUE, 0.25), r=10)
            for k, s in enumerate(lines):
                f.text(90, 146 + k * 20, s, 13, TEXT, "lm")
        chips = [(2.0, "instance_set_parameters"), (4.1, "instance_measure · thd")]
        for k, (start, s) in enumerate(chips):
            if t >= start:
                done = t >= (3.8 if k == 0 else 6.9)
                y = 214 + k * 30
                f.box(40, y - 11, 300, y + 11, fill=PLOT, outline=GRID_MAJOR, r=6, width=1)
                f.dot(54, y, 4, C2 if done else C1)
                f.text(66, y, s, 11, DIM, "lm", mono=True)
        if t >= 7.0:
            n = int(len(reply) * phase(t, 7.0, 8.6) + 0.5)
            rl = wrap(reply, 13, 250)
            shown = wrap(reply[:n], 13, 250)
            f.box(40, 282, 312, 282 + 16 + 20 * len(rl), fill=PANEL, outline=GRID_MAJOR, r=10, width=1)
            for k, s in enumerate(shown):
                f.text(52, 298 + k * 20, s, 13, TEXT, "lm")

        # MCP server
        f.box(370, 216, 540, 320, outline=mix(PANEL, C1, 0.6))
        f.text(455, 240, "plugin-analyzer-cli", 12, TEXT, "mm", mono=True)
        f.text(455, 262, "mcp", 13, C1, "mm", mono=True)
        f.text(455, 296, "stdio / JSON-RPC", 11, DIM, "mm")
        for p in req_path:
            f.arrow(p, FAINT, 2, 7)
        for p in resp_path:
            f.arrow(p, FAINT, 2, 7)
        f.text(576, 232, "127.0.0.1", 10, DIM, "mm", mono=True)
        f.text(576, 306, "+ token", 10, DIM, "mm", mono=True)

        def packet(start, dur, paths, label, col):
            if not (start <= t <= start + dur):
                return
            u = (t - start) / dur
            seg = 0 if u < 0.5 else 1
            x, y = along(paths[seg], (u % 0.5) * 2)
            f.dot(x, y, 6, col)
            f.text(455, 190 if paths is req_path else 346, label, 12, col, "mm", mono=True)

        packet(2.4, 1.0, req_path, "{ \"Drive\": \"50%\" }", C1)
        packet(4.5, 1.0, req_path, "{ \"mode\": \"thd\" }", C1)
        packet(5.9, 1.0, resp_path, "thd_percent: 0.67 / 2.41", C2)

        # Running instance
        f.box(612, 76, 934, 452, outline=GRID_MAJOR)
        f.text(628, 98, "Plugin Analyzer", 14, TEXT, "lm")
        f.text(918, 98, "MCP on", 11, C2, "rm")
        f.line([(612, 116), (934, 116)], GRID, 1)
        drive = 20 + 30 * phase(t, 3.4, 3.9)
        flash = 1 - phase(t, 3.9, 4.6) if t >= 3.4 else 0
        for k, (col, name) in enumerate(((C1, "Chain 1"), (C2, "Chain 2"))):
            y = 146 + k * 66
            f.box(626, y - 18, 920, y + 40, fill=PANEL, outline=mix(PANEL, col, 0.6), r=8, width=1)
            f.text(638, y - 2, name, 13, col, "lm")
            pill(f, 708, y - 2, "Saturator", col, 11)
            val = drive if k == 1 else 20
            f.text(638, y + 22, "Drive", 11, DIM, "lm")
            f.box(684, y + 18, 860, y + 26, fill=PLOT, r=4)
            f.box(684, y + 18, 684 + 176 * val / 100, y + 26, fill=mix(col, TEXT, 0.4 * flash if k == 1 else 0), r=4)
            f.text(906, y + 22, f"{val:.0f}%", 11, TEXT if k == 1 and flash > 0 else DIM, "rm", mono=True)

        f.box(626, 268, 920, 438, fill=PLOT, r=6)
        f.text(640, 286, "THD（Harmonic）", 12, DIM, "lm")
        measuring = 5.5 <= t < 6.2
        if measuring:
            f.text(906, 286, "量測中…", 11, C1, "rm")
        g = phase(t, 5.6, 6.3)
        vals = [(C1, "Chain 1", 0.67), (C2, "Chain 2", 0.67 + (2.41 - 0.67) * g)]
        base = 420
        for k, (col, name, v) in enumerate(vals):
            x = 690 + k * 120
            h = 108 * v / 2.6
            f.box(x, base - h, x + 56, base, fill=col, r=4)
            f.text(x + 28, base - h - 12, f"{v:.2f}%", 12, TEXT, "mm", mono=True)
            f.text(x + 28, 430, name, 10, DIM, "mm")

        caption(f, ["LLM 讀取設定、調參數、量測、擷取畫面；你的分頁不會被切換，DAW 裡視窗關著也能量",
                    "預設關閉（在 Settings 勾選才開啟）；只監聽 127.0.0.1；每次啟動產生隨機 token"])
        frames.append(f.finish())
    write_gif(frames, "mcp.gif")


if __name__ == "__main__":
    which = sys.argv[1:] or ["measure", "routing", "mcp"]
    for name in which:
        {"measure": measure_gif, "routing": routing_gif, "mcp": mcp_gif}[name]()
