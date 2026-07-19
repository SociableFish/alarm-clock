# SPDX-License-Identifier: GPL-3.0-or-later

from collections.abc import Iterable, Iterator
import dataclasses
import enum
import itertools
import re
from typing import final, Generic, Literal, NamedTuple, TypeVar

import numpy as np
import pygame

from alarm_clock import errors
from alarm_clock import files
from alarm_clock.files import AbsPath, StrPath
from alarm_clock import typed_cache


type SurfAndPos = tuple[pygame.Surface, int, int]


type Surfarray = np.ndarray[tuple[int, int, Literal[4]], np.dtype[np.uint8]]


@final
class Align(enum.Enum):
    MIN = enum.auto()
    MID = enum.auto()
    MAX = enum.auto()


@final
@dataclasses.dataclass(frozen=True, slots=True)
class Rect:
    """Like `pygame.Rect`, but immutable, not a tuple, and must have
non-negative width and height."""
    x: int
    y: int
    w: int
    h: int

    def __post_init__(self, /) -> None:
        if self.w < 0 or self.h < 0:
            raise ValueError("w and h must be positive")

    @staticmethod
    def bounds_points(p1: tuple[int, int], /, *ps: tuple[int, int]) -> Rect:
        (xmin, ymin), (xmax, ymax) = p1, p1
        for px, py in ps:
            xmin = min(xmin, px)
            xmax = max(xmax, px)
            ymin = min(ymin, py)
            ymax = max(ymax, py)
        return Rect(xmin, ymin, xmax - xmin, ymax - ymin)

    @property
    def rect(self, /) -> tuple[int, int, int, int]:
        return (self.x, self.y, self.w, self.h)

    @property
    def xmin(self, /) -> int:
        return self.x

    @property
    def xmax(self, /) -> int:
        return self.x + self.w

    @property
    def ymin(self, /) -> int:
        return self.y

    @property
    def ymax(self, /) -> int:
        return self.y + self.h

    def pos(self, rx: int | Align, ry: int | Align, /) -> tuple[int, int]:
        x: int = self.x
        y: int = self.y
        match rx:
            case Align.MIN:
                pass
            case Align.MID:
                x += self.w // 2
            case Align.MAX:
                x += self.w
            case int():
                x += rx
        match ry:
            case Align.MIN:
                pass
            case Align.MID:
                y += self.h // 2
            case Align.MAX:
                y += self.h
            case int():
                y += ry
        return (x, y)

    def pos_and_args(
            self,
            rx: Align,
            ry: Align,
            /
    ) -> tuple[tuple[int, int], tuple[Align, Align]]:
        return self.pos(rx, ry), (rx, ry)

    def shift_edges(
            self,
            /,
            *,
            top: int = 0,
            bottom: int = 0,
            left: int = 0,
            right: int = 0
    ) -> Rect:
        return Rect.bounds_points(
            (self.xmin + left, self.ymin + top),
            (self.xmax + right, self.ymax + bottom)
        )

    def shift_in(self, by: int, /) -> Rect:
        return self.shift_edges(top=by, bottom=-by, left=by, right=-by)

    def only(
            self,
            /,
            *,
            top: int | None = None,
            bottom: int | None = None,
            left: int | None = None,
            right: int | None = None
    ) -> Rect:
        if top is None:
            top = self.h
        if bottom is None:
            bottom = self.h
        if left is None:
            left = self.w
        if right is None:
            right = self.w
        top = min(max(top, 0), self.h)
        bottom = min(max(bottom, self.h - top), self.h)
        left = min(max(left, 0), self.w)
        right = min(max(right, self.w - left), self.w)
        return self.shift_edges(
            top=self.h - bottom,
            bottom=top - self.h,
            left=self.w - right,
            right=left - self.w
        )


WIDTH = 640
HEIGHT = 480
DIMENSIONS = (WIDTH, HEIGHT)


UI_PAD = 10


SCREEN_RECT = Rect(0, 0, WIDTH, HEIGHT)


_Alpha = TypeVar("_Alpha", bound=int, covariant=True, default=int)


_HEX_COLOR = re.compile(r"#[0-9a-fA-F]{6}")


@final
class Color(Generic[_Alpha], NamedTuple):
    """Like `pygame.Color`, but immutable."""
    r: int
    g: int
    b: int
    a: _Alpha

    @staticmethod
    def opaque(r: int, g: int, b: int, /) -> OpaqueColor:
        return Color[Literal[255]](r, g, b, 255)

    @staticmethod
    def from_hex(hex: str, /) -> OpaqueColor:
        if not _HEX_COLOR.fullmatch(hex):
            raise ValueError("hex is not a hex color")
        return Color.opaque(
            int(hex[1:3], base=16),
            int(hex[3:5], base=16),
            int(hex[5:7], base=16)
        )


BLACK = Color.from_hex("#000000")
RED = Color.from_hex("#FF0000")
SOUL_CYAN = Color.from_hex("#42FCFF")
SOUL_ORANGE = Color.from_hex("#FCA600")
SOUL_BLUE = Color.from_hex("#003CFF")
SOUL_PURPLE = Color.from_hex("#D535D9")
SOUL_GREEN = Color.from_hex("#00C000")
YELLOW = Color.from_hex("#FFFF00")
WHITE = Color.from_hex("#FFFFFF")
GRAY127 = Color.from_hex("#7F7F7F")
TRANSPARENT = Color[Literal[0]](0, 0, 0, 0)


type OpaqueColor = Color[Literal[255]]


def unicolor_surface(
        xsize: float,
        ysize: float,
        color: Color[int],
        /
) -> pygame.Surface:
    result = pygame.Surface((xsize, ysize), pygame.SRCALPHA, 32)
    result.fill(color)
    return result


@typed_cache.cache
def _cached_image_load(filename: AbsPath, /) -> pygame.Surface:
    try:
        # To force a FileNotFoundError to include the filename
        with open(filename, "rb") as file:
            return pygame.image.load(file, namehint=str(filename))
    except pygame.error as exc:
        errors.raise_with_title_and_message(
            exc,
            title="Invalid image",
            message=f"{filename!r} is not an image of a recognized format"
        )


def get_image(filename: StrPath, /) -> pygame.Surface:
    shared: pygame.Surface = \
        _cached_image_load(files.absolute(filename))
    result: pygame.Surface = unicolor_surface(*shared.size, TRANSPARENT)
    result.blit(shared)
    return result


def blit(
        dst: pygame.Surface,
        src: pygame.Surface,
        pos: tuple[int, int],
        align: tuple[Align, Align],
        /
) -> None:
    blit_x, blit_y = pos
    src_xsize, src_ysize = src.size
    match align[0]:
        case Align.MIN:
            pass
        case Align.MID:
            blit_x -= src_xsize // 2
        case Align.MAX:
            blit_x -= src_xsize
    match align[1]:
        case Align.MIN:
            pass
        case Align.MID:
            blit_y -= src_ysize // 2
        case Align.MAX:
            blit_y -= src_ysize
    dst.blit(src, (blit_x, blit_y))


def offset(
        surfs: Iterable[SurfAndPos],
        /,
        x: int = 0,
        y: int = 0
) -> Iterator[SurfAndPos]:
    return ((surf, px + x, py + y) for surf, px, py in surfs)


def blit_all(dest: pygame.Surface, src: Iterable[SurfAndPos], /) -> None:
    for surf, x, y in src:
        dest.blit(surf, (x, y))


def single_surface_from(
        surf_and_pos: Iterable[SurfAndPos],
        /
) -> pygame.Surface:
    it1, it2 = itertools.tee(surf_and_pos)
    max_x: float = 0
    max_y: float = 0
    for surf, x, y in it1:
        sxs, sys = surf.size
        max_x = max(max_x, sxs + x)
        max_y = max(max_y, sys + y)
    result: pygame.Surface = unicolor_surface(max_x, max_y, TRANSPARENT)
    blit_all(result, it2)
    return result


def to_surfarray(surf: pygame.Surface, /) -> Surfarray:
    """Mutable array of dtype `uint8` and shape `surf.size + (4,)`, copied. No
unnecessary copies."""
    result = np.zeros(surf.size + (4,), dtype=np.uint8)
    # Arranged like this so that pixels3d claims a lock for both assignments
    pixels3d: np.ndarray = pygame.surfarray.pixels3d(surf)
    pixels_alpha: np.ndarray = pygame.surfarray.pixels_alpha(surf)
    result[:, :, :3] = pixels3d
    result[:, :, 3] = pixels_alpha
    del pixels3d
    del pixels_alpha
    return result


def from_surfarray(arr: Surfarray, /) -> pygame.Surface:
    """Array of dtype `uint8` and shape `surf.size + (4,)` expected. No
unnecessary copies."""
    result = unicolor_surface(*arr.shape[:2], TRANSPARENT)
    pygame.surfarray.pixels3d(result)[:] = arr[:, :, :3]
    pygame.surfarray.pixels_alpha(result)[:] = arr[:, :, 3]
    return result
