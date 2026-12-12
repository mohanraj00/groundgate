"""The image damage of the set ``forms``: fixed transforms of a rendered page.

Each transform gives a function that moves a point of the old page to the new one, and a
function that makes the new page. So the gold boxes of a set need no image. The random numbers
come from ``RandomState``, whose stream numpy does not change, so the same page and the same
seed give the same pixels.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from typing import Any

import draw
import numpy as np

Pixels = Any  # an array of gray values from 0 to 255, row by row
Move = Callable[[float, float], tuple[float, float]]  # a point of the old page on the new page
Damage = tuple[Move, Callable[[], draw.Page]]
WHITE = 255.0


def pixels(page: draw.Page, dpi: int) -> Pixels:
    """The page as an array of floats."""
    [image] = draw.render(draw.pdf([page]), dpi)
    flat = np.frombuffer(image.pixels, dtype=np.uint8).astype(np.float64)
    return flat.reshape(image.height, image.width)


def page_of(gray: Pixels, width: float, height: float) -> draw.Page:
    """A page that is only the image ``gray``."""
    data = np.clip(np.rint(gray), 0, 255).astype(np.uint8)
    rows, columns = data.shape
    return draw.Page(width, height, image=draw.Image(columns, rows, data.tobytes()))


def moved(box: draw.Box, move: Move) -> draw.Box:
    """The box that holds the moved corners of ``box``."""
    x0, top, x1, bottom = box
    points = [move(x, y) for x, y in ((x0, top), (x1, top), (x1, bottom), (x0, bottom))]
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    return [round(v, 2) for v in (min(xs), min(ys), max(xs), max(ys))]


def blur(gray: Pixels, weight: float) -> Pixels:
    """Mix each pixel with its 4 neighbours. ``weight`` is the part of each neighbour."""
    edge = np.pad(gray, 1, mode="edge")
    near = edge[:-2, 1:-1] + edge[2:, 1:-1] + edge[1:-1, :-2] + edge[1:-1, 2:]
    return gray * (1 - 4 * weight) + near * weight


def noise(gray: Pixels, random: Any, spread: float) -> Pixels:
    return gray + random.normal(0.0, spread, gray.shape)


def warp(gray: Pixels, matrix: Any, background: float) -> Pixels:
    """Move the image by the 3 by 3 ``matrix``, which maps a pixel of the old image to the new
    one. The size does not change. A place with no old pixel gets ``background``."""
    rows, columns = gray.shape
    back = np.linalg.inv(matrix)
    y, x = np.mgrid[0:rows, 0:columns].astype(np.float64)
    w = back[2, 0] * x + back[2, 1] * y + back[2, 2]
    old_x = (back[0, 0] * x + back[0, 1] * y + back[0, 2]) / w
    old_y = (back[1, 0] * x + back[1, 1] * y + back[1, 2]) / w
    x0, y0 = np.floor(old_x).astype(np.int64), np.floor(old_y).astype(np.int64)
    part_x, part_y = old_x - x0, old_y - y0
    framed = np.pad(gray, 1, constant_values=background)  # the index is one more on each axis

    def at(dy: int, dx: int) -> Pixels:
        return framed[np.clip(y0 + dy + 1, 0, rows + 1), np.clip(x0 + dx + 1, 0, columns + 1)]

    top = at(0, 0) * (1 - part_x) + at(0, 1) * part_x
    bottom = at(1, 0) * (1 - part_x) + at(1, 1) * part_x
    return top * (1 - part_y) + bottom * part_y


def turn(degrees: float, width: float, height: float) -> Any:
    """The matrix that turns a page clockwise around its center."""
    c, s = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))
    x, y = width / 2, height / 2
    return np.array([[c, -s, x - c * x + s * y], [s, c, y - s * x - c * y], [0.0, 0.0, 1.0]])


def corners(old: list[tuple[float, float]], new: list[tuple[float, float]]) -> Any:
    """The matrix that maps 4 points to 4 points, as a camera at an angle does."""
    rows, right = [], []
    for (x, y), (u, v) in zip(old, new, strict=True):
        rows += [[x, y, 1, 0, 0, 0, -u * x, -u * y], [0, 0, 0, x, y, 1, -v * x, -v * y]]
        right += [u, v]
    return np.append(np.linalg.solve(np.array(rows), np.array(right)), 1.0).reshape(3, 3)


def mover(matrix: Any) -> Move:
    def move(x: float, y: float) -> tuple[float, float]:
        u, v, w = (float(value) for value in matrix @ np.array([x, y, 1.0]))
        return u / w, v / w

    return move


def scaled(matrix: Any, dpi: int) -> Any:
    """A matrix on points as a matrix on pixels."""
    up = np.diag([dpi / 72, dpi / 72, 1.0])
    return up @ matrix @ np.linalg.inv(up)


def scan(page: draw.Page, random: Any, degrees: float = 0.0) -> Damage:
    """A print that a flat scanner reads at 300 dpi: a small blur, noise and a skew."""
    matrix = turn(degrees, page.width, page.height)

    def build() -> draw.Page:
        gray = warp(pixels(page, 300), scaled(matrix, 300), WHITE)
        gray = noise(blur(gray, 0.1) * 0.97, random, 6.0)
        return page_of(gray, page.width, page.height)

    return mover(matrix), build


def fax(page: draw.Page, random: Any) -> Damage:
    """Fax quality: 200 dpi, only black and white, with specks."""

    def build() -> draw.Page:
        gray = noise(blur(pixels(page, 200), 0.12), random, 25.0)
        black = np.where(gray < 150, 0.0, WHITE)
        specks = random.random_sample(gray.shape)
        black[specks < 0.0004] = 0.0
        black[specks > 0.9996] = WHITE
        return page_of(black, page.width, page.height)

    return (lambda x, y: (x, y)), build


def photo(page: draw.Page, random: Any) -> Damage:
    """A phone photo: the page at an angle on a dark table, with a shadow and a blur."""
    wide, high = page.width, page.height
    old = [(0.0, 0.0), (wide, 0.0), (wide, high), (0.0, high)]
    inset = random.uniform(0.02, 0.07, (4, 2)) * np.array([wide, high])
    sides = ((1, 1), (-1, 1), (-1, -1), (1, -1))
    new = [
        (x + sx * float(dx), y + sy * float(dy))
        for (x, y), (sx, sy), (dx, dy) in zip(old, sides, inset, strict=True)
    ]
    matrix = corners(old, new)

    def build() -> draw.Page:
        gray = warp(pixels(page, 200), scaled(matrix, 200), 70.0)
        rows, columns = gray.shape
        y, x = np.mgrid[0:rows, 0:columns].astype(np.float64)
        light = 1.0 - 0.45 * (x / columns * 0.6 + y / rows * 0.4)  # dark toward one corner
        if random.randint(2):
            light = light[:, ::-1]
        gray = blur(blur(gray * light, 0.15), 0.15)
        return page_of(noise(gray, random, 5.0), wide, high)

    return mover(matrix), build


def quarter(page: draw.Page, random: Any, turns: int) -> Damage:
    """A scan of a page that lies on its side (1 turn clockwise) or on its head (2 turns)."""
    wide, high = page.width, page.height

    def build() -> draw.Page:
        gray = noise(blur(pixels(page, 300), 0.1) * 0.97, random, 6.0)
        size = (high, wide) if turns == 1 else (wide, high)
        return page_of(np.rot90(gray, -turns), *size)

    if turns == 1:
        return (lambda x, y: (high - y, x)), build
    return (lambda x, y: (wide - x, high - y)), build
