"""Pictures Tk cannot draw smoothly by itself: round corners, the score ring and the icons. Made here, so the app needs no files
and no other library."""
import base64
import math
import struct
import tkinter as tk
import zlib

# Icons on a grid of 24 by 24. L: a line through these points, C: a circle (x, y, radius), D: a dot,
# A: a part of a circle (x, y, radius, from, to) in degrees, clockwise from the right
ICONS = {
    'overview': ['A 12 15 9 180 360', 'L 12 15 16.5 9.5', 'L 3 15 3 17', 'L 21 15 21 17'],
    'list': ['D 4.5 6 1.3', 'D 4.5 12 1.3', 'D 4.5 18 1.3', 'L 9 6 20.5 6', 'L 9 12 20.5 12', 'L 9 18 20.5 18'],
    'audit': ['C 10.5 10.5 7', 'L 15.6 15.6 21 21', 'L 7.4 10.8 9.6 13 13.6 8.4'],
    'fix': ['A 16.2 7.8 4.6 -5 275', 'L 12.9 11.1 4.5 19.5', 'L 16.6 3.4 16.2 7.8 20.6 7.4'],
    'undo': ['L 4 4.5 4 10 9.5 10', 'A 12 13 8 202 480'],
    'commands': ['L 4 6 10 12 4 18', 'L 12.5 18.5 20 18.5'],
    'tests': ['L 3.5 6.5 5.7 8.7 9.7 4.3', 'L 13 6.5 20.5 6.5', 'L 3.5 17 5.7 19.2 9.7 14.8', 'L 13 17 20.5 17'],
    'look': ['A 12 18.5 12 212.8 327.2', 'A 12 5.5 12 32.8 147.2', 'C 12 12 3'],
    'hand': ['L 5.5 5 5.5 21 18.5 21 18.5 5 5.5 5', 'L 9 5 9 3 15 3 15 5', 'L 8.8 13.4 11 15.6 15.2 10.8'],
    'worse': ['L 3 7 9 13 13 9 21 17', 'L 15.5 17 21 17 21 11.5'],
    'good': ['C 12 12 9', 'L 7.8 12.3 10.7 15.2 16.2 9'],
    'computers': ['L 3 4 21 4 21 16 3 16 3 4', 'L 12 16 12 20.5', 'L 7.5 20.5 16.5 20.5'],
    'clock': ['C 12 12 9', 'L 12 6.8 12 12 15.6 14.2'],
    'settings': ['L 3.5 7 6.4 7', 'C 9 7 2.6', 'L 11.6 7 20.5 7', 'L 3.5 17 12.4 17', 'C 15 17 2.6', 'L 17.6 17 20.5 17'],
    'copy': ['L 9 9 20 9 20 20 9 20 9 9', 'L 6 15 4 15 4 4 15 4 15 6'],
    'apply': ['L 13.5 3 5 13.5 11 13.5 10.5 21 19 10.5 13 10.5 13.5 3'],
    'dot': ['D 12 12 6.5'],
    'update': ['L 12 3.5 12 15.5', 'L 7 10.8 12 15.8 17 10.8', 'L 4.5 20.5 19.5 20.5'],
    'stop': ['L 6 6 18 6 18 18 6 18 6 6'],
}


def has_focus(widget):
    """focus_get() of tkinter fails while a menu is open"""
    return str(widget.tk.call('focus')) == str(widget)


def rgb(color):
    return tuple(int(color[i:i + 2], 16) for i in (1, 3, 5))


def picture(root, width, height, rows, clear=False):
    """rows: the bytes of each line, 3 for each point, or 4 with clear=True (the last says how solid the point is)"""
    def chunk(kind, body):
        return struct.pack('>I', len(body)) + kind + body + struct.pack('>I', zlib.crc32(kind + body) & 0xffffffff)
    data = b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', width, height, 8, 6 if clear else 2, 0, 0, 0)) + \
        chunk(b'IDAT', zlib.compress(b''.join(b'\0' + bytes(row) for row in rows), 6)) + chunk(b'IEND', b'')
    return tk.PhotoImage(master=root, data=base64.b64encode(data), format='png')


def in_box(x, y, x0, y0, x1, y1, r):
    if not (x0 <= x <= x1 and y0 <= y <= y1):
        return False
    dx, dy = max(x0 + r - x, 0, x - (x1 - r)), max(y0 + r - y, 0, y - (y1 - r))
    return dx * dx + dy * dy <= r * r


def rounded(root, width, height, radius, back, fill, line, edge):
    """A box with round, smooth corners on the color behind it. Tk repeats its middle to fill a widget of any size. It has no
    see-through parts, because Tk on Windows is slow with those."""
    back = rgb(back)
    inner = rgb(fill) if fill else back
    outer = rgb(line) if line else inner
    points = (0.125, 0.375, 0.625, 0.875)

    def pixel(x, y):
        mix = [0, 0, 0]
        for v in points:
            for u in points:
                color = back
                if in_box(x + u, y + v, 0, 0, width, height, radius):
                    color = inner if in_box(x + u, y + v, edge, edge, width - edge, height - edge, max(0, radius - edge)) else outer
                for i in range(3):
                    mix[i] += color[i]
        return bytes(m // 16 for m in mix)

    # All places between the corners look the same, so only the corners have to be worked out
    corner = min(radius + 1, (width - 1) // 2, (height - 1) // 2)

    def row(y):
        return b''.join(pixel(x, y) for x in range(corner)) + pixel(corner, y) * (width - 2 * corner) + \
            b''.join(pixel(x, y) for x in range(width - corner, width))
    rows = [row(y) for y in range(corner)] + [row(corner)] * (height - 2 * corner) + [row(y) for y in range(height - corner, height)]
    return picture(root, width, height, rows)


def ring(root, size, thick, parts, back, empty):
    """A ring, filled clockwise from the top. parts: [(share of the whole, color)]. What is left has the color empty"""
    back, middle, outer = rgb(back), size / 2.0, size / 2.0 - 0.5
    inner, ends, at = outer - thick, [], 0.0
    for share, color in parts:
        if share > 0:
            at += share
            ends.append((min(1.0, at), rgb(color)))
    if at < 0.999:
        ends.append((1.0, rgb(empty)))
    cuts = [0.0] + [e for e, _color in ends[:-1]] if len(ends) > 1 else []
    gap, rows = thick * 0.16, []
    for y in range(size):
        row = bytearray()
        for x in range(size):
            dx, dy = x + 0.5 - middle, y + 0.5 - middle
            away = math.sqrt(dx * dx + dy * dy)
            cover = min(1.0, max(0.0, outer - away + 0.5)) * min(1.0, max(0.0, away - inner + 0.5))
            if cover <= 0:
                row += bytes(back)
                continue
            turn = (math.atan2(dx, -dy) / (2 * math.pi)) % 1.0
            color = next(c for e, c in ends if turn <= e + 1e-9)
            for cut in cuts:                # a thin space between the parts
                near = abs(turn - cut)
                near = min(near, 1 - near) * 2 * math.pi * away
                cover *= min(1.0, max(0.0, near - gap + 0.5))
            row += bytes(int(b + (c - b) * cover + 0.5) for b, c in zip(back, color))
        rows.append(row)
    return picture(root, size, size, rows)


def _line(points):
    pairs = [(points[i], points[i + 1]) for i in range(0, len(points), 2)]

    def away(x, y):
        best = 99.0
        for (x0, y0), (x1, y1) in zip(pairs, pairs[1:]):
            dx, dy = x1 - x0, y1 - y0
            t = min(1.0, max(0.0, ((x - x0) * dx + (y - y0) * dy) / (dx * dx + dy * dy)))
            best = min(best, math.hypot(x - x0 - t * dx, y - y0 - t * dy))
        return best
    return away


def _arc(cx, cy, r, start, end):
    ends = [(cx + r * math.cos(math.radians(a)), cy + r * math.sin(math.radians(a))) for a in (start, end)]

    def away(x, y):
        angle = math.degrees(math.atan2(y - cy, x - cx))
        if (angle - start) % 360 <= end - start:
            return abs(math.hypot(x - cx, y - cy) - r)
        return min(math.hypot(x - a, y - b) for a, b in ends)
    return away


def icon(root, name, size, color, stroke=1.9):
    """One icon, with see-through edges so it fits on every color"""
    shapes, dots = [], []
    for text in ICONS[name]:
        kind, numbers = text.split(' ')[0], [float(n) for n in text.split(' ')[1:]]
        if kind == 'L':
            shapes.append(_line(numbers))
        elif kind == 'C':
            shapes.append(_arc(*numbers + [0, 360]))
        elif kind == 'A':
            shapes.append(_arc(*numbers))
        else:
            dots.append(numbers)
    color, scale, rows = bytes(rgb(color)), 24.0 / size, []
    half = max(stroke / 2.0, 0.62 * scale)          # never thinner than a bit more than one point on the screen
    for j in range(size):
        row = bytearray()
        for i in range(size):
            x, y = (i + 0.5) * scale, (j + 0.5) * scale
            depth = max([half - away(x, y) for away in shapes] + [r - math.hypot(x - cx, y - cy) for cx, cy, r in dots])
            row += color + bytes([int(255 * min(1.0, max(0.0, depth / scale + 0.5)))])
        rows.append(row)
    return picture(root, size, size, rows, True)
