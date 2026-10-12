# SPDX-License-Identifier: GPL-3.0-or-later

from collections.abc import Iterable, Iterator
import dataclasses
import datetime as dt
import enum
import math
import random
from typing import final

import pygame

from alarm_clock import gfx
from alarm_clock import typed_cache


pygame.font.init()


TEXTBOX_WIDTH = 578
TEXTBOX_HEIGHT = 152
TEXTBOX_DIMS = (TEXTBOX_WIDTH, TEXTBOX_HEIGHT)
TEXTBOX_BORDER_SIZE = 6
TEXTBOX_PAD = 6
TEXTBOX_X_TEXTOFF = 28
FACE_X_OFF = 116
TEXTBOX_LINE_HEIGHT = 36
TIME_PER_CHAR = dt.timedelta(seconds=1) / 30
TEXTBOX_WAVE_PERIOD = dt.timedelta(seconds=1)
TEXTBOX_MAX_WAVE_SHIFT = 4
TEXTBOX_MAX_SHAKE_SHIFT = 1
TEXTBOX_WAVE_ANGLE_RAD_PER_PX = 0.02


def join[T](
        between: Iterable[T],
        to_join: Iterable[Iterable[T]],
        /
) -> Iterator[T]:
    """Like `str.join` and `bytes.join`, but for any iterables, and returning
an iterator. Generalization of `itertools.chain.from_iterable`."""
    between_list = list[T]()
    for idx, it in enumerate(to_join):
        if idx == 1:
            for i in between:
                yield i
                between_list.append(i)
        elif idx > 1:
            yield from between_list
        yield from it


@final
class RichTextPos(enum.Enum):
    STILL = enum.auto()
    WAVE = enum.auto()
    SHAKE = enum.auto()


_WHITESPACE = " \n\r\t"


@final
@dataclasses.dataclass(frozen=True, slots=True)
class RichTextChar:
    char: str
    color: gfx.OpaqueColor
    pos: RichTextPos
    wait: int

    def __post_init__(self, /) -> None:
        if len(self.char) != 1:
            raise ValueError("RichTextChar must be a single character")
        if self.wait < 0:
            raise ValueError("Waits cannot be negative")
        if (self.char in _WHITESPACE) and self.wait:
            raise ValueError("Whitespace must not impose a wait")

    @staticmethod
    def make(
            char: str,
            color: gfx.OpaqueColor = gfx.WHITE,
            pos: RichTextPos = RichTextPos.STILL,
            wait: int = 1
    ) -> RichTextChar:
        if char in _WHITESPACE:
            wait = 0
        return RichTextChar(char=char, color=color, pos=pos, wait=wait)


type RichText = Iterable[RichTextChar]


type RichTextTup = tuple[RichTextChar, ...]


def rich_text(
        text: str,
        /,
        color: gfx.OpaqueColor = gfx.WHITE,
        pos: RichTextPos = RichTextPos.STILL,
        wait: int = 1
) -> RichTextTup:
    return tuple(
        RichTextChar.make(char=char, color=color, pos=pos, wait=wait)
        for char in text
    )


def button_text(
        text: str,
        selected: bool,
        /,
        pos: RichTextPos = RichTextPos.STILL
) -> tuple[RichTextChar, ...]:
    return rich_text(text, (gfx.WHITE, gfx.YELLOW)[selected], pos)


def _render_one_line_multicolor(
        font: pygame.Font,
        chars: RichText,
        line_y: int,
        /
) -> tuple[int, list[tuple[gfx.SurfAndPos, RichTextPos]]]:
    """Gets the X size (from unperturbed characters) and a list of tuples of
surfaces and positions and how to shake them."""
    combined: str = "".join(char.char for char in chars)
    if not combined:
        return (0, [])
    xsize: int = font.size(combined)[0]
    second = list[tuple[gfx.SurfAndPos, RichTextPos]]()
    curr_x: int = 0
    for char, char_metrics in zip(
        chars,
        font.metrics(combined),
        strict=True
    ):
        if char_metrics is None:
            raise ValueError("Cannot parse an unrecognized character")
        (_, _, _, _, advance) = char_metrics
        second.append((
            (
                font.render(char.char, False, char.color),
                (curr_x, line_y)
            ),
            char.pos
        ))
        curr_x += advance
    return xsize, second


def render_as_chars(
        font: pygame.Font,
        text: RichText,
        align: gfx.Align = gfx.Align.MIN,
        /,
        *,
        wave_time: dt.timedelta = dt.timedelta()
) -> tuple[tuple[int, int], list[gfx.SurfAndPos]]:
    """Gets the size (from unperturbed characters) and a list of surfaces
and positions."""
    base_wave_angle: float = wave_time / TEXTBOX_WAVE_PERIOD * math.tau
    shake_random = random.Random(wave_time // TIME_PER_CHAR)
    height: int = font.get_height()
    char_line_list = list[list[RichTextChar]]([[]])
    for char in text:
        if char.char == "\n":
            char_line_list.append([])
        else:
            char_line_list[-1].append(char)
    total_lines: int = len(char_line_list)
    line_x_sizes_and_surf_and_pos = list(
        _render_one_line_multicolor(font, chars, height * lineno)
        for lineno, chars in enumerate(char_line_list)
    )
    max_x_size: int = max(x for x, _ in line_x_sizes_and_surf_and_pos)
    result = list[gfx.SurfAndPos]()
    for x_size, surf_and_pos_line in line_x_sizes_and_surf_and_pos:
        x_off: int
        match align:
            case gfx.Align.MIN:
                x_off = 0
            case gfx.Align.MID:
                x_off = (max_x_size - x_size) // 2
            case gfx.Align.MAX:
                x_off = max_x_size - x_size
        for (surf, (x_pos, y_pos)), text_pos in surf_and_pos_line:
            x_pos += x_off
            match text_pos:
                case RichTextPos.STILL:
                    pass
                case RichTextPos.WAVE:
                    angle: float = (
                        base_wave_angle
                        + TEXTBOX_WAVE_ANGLE_RAD_PER_PX * (
                            x_pos
                            + y_pos
                        )
                    )
                    x_pos += round(TEXTBOX_MAX_WAVE_SHIFT * math.cos(angle))
                    y_pos += round(TEXTBOX_MAX_WAVE_SHIFT * math.sin(angle))
                case RichTextPos.SHAKE:
                    x_pos += shake_random.randint(
                        -TEXTBOX_MAX_SHAKE_SHIFT,
                        TEXTBOX_MAX_SHAKE_SHIFT
                    )
                    y_pos += shake_random.randint(
                        -TEXTBOX_MAX_SHAKE_SHIFT,
                        TEXTBOX_MAX_SHAKE_SHIFT
                    )
            result.append((surf, (x_pos, y_pos)))
    return ((max_x_size, height * total_lines), result)


def render(
        font: pygame.Font,
        text: RichText,
        align: gfx.Align = gfx.Align.MIN,
        /
) -> pygame.Surface:
    size, surfaces = render_as_chars(font, text, align)
    return gfx.single_surface_from(surfaces, size)


@typed_cache.cache
def _empty_textbox_texture() -> pygame.Surface:
    result = gfx.unicolor_surface(*TEXTBOX_DIMS, gfx.WHITE)
    result.fill(
        gfx.BLACK,
        gfx.Rect(0, 0, *TEXTBOX_DIMS).shift_in(TEXTBOX_BORDER_SIZE)
    )
    return result


def empty_textbox_texture() -> pygame.Surface:
    return _empty_textbox_texture().copy()


def strip_formatting(text: RichText, /) -> str:
    return "".join(char.char for char in text)


def rich_split(text: RichText, on: str, /) -> tuple[RichTextTup, ...]:
    text = tuple(text)
    raw: list[str] = strip_formatting(text).split(on)
    begin_indices: list[int] = [0]
    for segment in raw[:-1]:
        begin_indices.append(begin_indices[-1] + len(on) + len(segment))
    return tuple(
        text[begin:begin + len(raw[idx])]
        for idx, begin in enumerate(begin_indices)
    )


@final
@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class TextboxFont:
    font: pygame.Font
    y_textoff: int
