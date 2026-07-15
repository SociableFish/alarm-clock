# SPDX-License-Identifier: GPL-3.0-or-later

import abc
import bisect
from collections.abc import Callable, Mapping
import copy
import dataclasses
import datetime as dt
import enum
import functools
import io
import math
import os
import pathlib
import random
import sys
from tkinter import messagebox
from typing import ClassVar, final, override, NoReturn, Protocol

import pygame

from alarm_clock.atomic_replace import AtomicReplace
from alarm_clock import constants
from alarm_clock import helpers
from alarm_clock.monotonic import TimePoint
from alarm_clock import strict_json
from alarm_clock.strict_json import EncodeInput, Json, JsonNumber


@final
class Key(enum.Enum):
    """From https://pyga.me/docs/ref/key.html."""
    BACKSPACE = pygame.K_BACKSPACE
    TAB = pygame.K_TAB
    CLEAR = pygame.K_CLEAR
    RETURN = pygame.K_RETURN
    PAUSE = pygame.K_PAUSE
    ESCAPE = pygame.K_ESCAPE
    SPACE = pygame.K_SPACE
    EXCLAIM = pygame.K_EXCLAIM
    QUOTEDBL = pygame.K_QUOTEDBL
    HASH = pygame.K_HASH
    DOLLAR = pygame.K_DOLLAR
    AMPERSAND = pygame.K_AMPERSAND
    QUOTE = pygame.K_QUOTE
    LEFTPAREN = pygame.K_LEFTPAREN
    RIGHTPAREN = pygame.K_RIGHTPAREN
    ASTERISK = pygame.K_ASTERISK
    PLUS = pygame.K_PLUS
    COMMA = pygame.K_COMMA
    MINUS = pygame.K_MINUS
    PERIOD = pygame.K_PERIOD
    SLASH = pygame.K_SLASH
    K_0 = pygame.K_0
    K_1 = pygame.K_1
    K_2 = pygame.K_2
    K_3 = pygame.K_3
    K_4 = pygame.K_4
    K_5 = pygame.K_5
    K_6 = pygame.K_6
    K_7 = pygame.K_7
    K_8 = pygame.K_8
    K_9 = pygame.K_9
    COLON = pygame.K_COLON
    SEMICOLON = pygame.K_SEMICOLON
    LESS = pygame.K_LESS
    EQUALS = pygame.K_EQUALS
    GREATER = pygame.K_GREATER
    QUESTION = pygame.K_QUESTION
    AT = pygame.K_AT
    LEFTBRACKET = pygame.K_LEFTBRACKET
    BACKSLASH = pygame.K_BACKSLASH
    RIGHTBRACKET = pygame.K_RIGHTBRACKET
    CARET = pygame.K_CARET
    UNDERSCORE = pygame.K_UNDERSCORE
    BACKQUOTE = pygame.K_BACKQUOTE
    A = pygame.K_a
    B = pygame.K_b
    C = pygame.K_c
    D = pygame.K_d
    E = pygame.K_e
    F = pygame.K_f
    G = pygame.K_g
    H = pygame.K_h
    I = pygame.K_i  # noqa: E741
    J = pygame.K_j
    K = pygame.K_k
    L = pygame.K_l
    M = pygame.K_m
    N = pygame.K_n
    O = pygame.K_o  # noqa: E741
    P = pygame.K_p
    Q = pygame.K_q
    R = pygame.K_r
    S = pygame.K_s
    T = pygame.K_t
    U = pygame.K_u
    V = pygame.K_v
    W = pygame.K_w
    X = pygame.K_x
    Y = pygame.K_y
    Z = pygame.K_z
    DELETE = pygame.K_DELETE
    KP0 = pygame.K_KP0
    KP1 = pygame.K_KP1
    KP2 = pygame.K_KP2
    KP3 = pygame.K_KP3
    KP4 = pygame.K_KP4
    KP5 = pygame.K_KP5
    KP6 = pygame.K_KP6
    KP7 = pygame.K_KP7
    KP8 = pygame.K_KP8
    KP9 = pygame.K_KP9
    KP_PERIOD = pygame.K_KP_PERIOD
    KP_DIVIDE = pygame.K_KP_DIVIDE
    KP_MULTIPLY = pygame.K_KP_MULTIPLY
    KP_MINUS = pygame.K_KP_MINUS
    KP_PLUS = pygame.K_KP_PLUS
    KP_ENTER = pygame.K_KP_ENTER
    KP_EQUALS = pygame.K_KP_EQUALS
    UP = pygame.K_UP
    DOWN = pygame.K_DOWN
    RIGHT = pygame.K_RIGHT
    LEFT = pygame.K_LEFT
    INSERT = pygame.K_INSERT
    HOME = pygame.K_HOME
    END = pygame.K_END
    PAGEUP = pygame.K_PAGEUP
    PAGEDOWN = pygame.K_PAGEDOWN
    F1 = pygame.K_F1
    F2 = pygame.K_F2
    F3 = pygame.K_F3
    F4 = pygame.K_F4
    F5 = pygame.K_F5
    F6 = pygame.K_F6
    F7 = pygame.K_F7
    F8 = pygame.K_F8
    F9 = pygame.K_F9
    F10 = pygame.K_F10
    F11 = pygame.K_F11
    F12 = pygame.K_F12
    F13 = pygame.K_F13
    F14 = pygame.K_F14
    F15 = pygame.K_F15
    NUMLOCK = pygame.K_NUMLOCK
    CAPSLOCK = pygame.K_CAPSLOCK
    SCROLLOCK = pygame.K_SCROLLOCK
    RSHIFT = pygame.K_RSHIFT
    LSHIFT = pygame.K_LSHIFT
    RCTRL = pygame.K_RCTRL
    LCTRL = pygame.K_LCTRL
    RALT = pygame.K_RALT
    LALT = pygame.K_LALT
    RMETA = pygame.K_RMETA
    LMETA = pygame.K_LMETA
    LSUPER = pygame.K_LSUPER
    RSUPER = pygame.K_RSUPER
    MODE = pygame.K_MODE
    HELP = pygame.K_HELP
    PRINT = pygame.K_PRINT
    SYSREQ = pygame.K_SYSREQ
    BREAK = pygame.K_BREAK
    MENU = pygame.K_MENU
    POWER = pygame.K_POWER
    EURO = pygame.K_EURO
    AC_BACK = pygame.K_AC_BACK


UI_KEYS = frozenset((
    Key.D,  # Dismiss
    Key.Z,  # Select
    Key.X,  # Deny/Go back
    Key.UP,
    Key.DOWN,
    Key.LEFT,
    Key.RIGHT,
    Key.ESCAPE  # Deny/Go back
))


@final
@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class Input:
    pressed: frozenset[Key]
    just_pressed: frozenset[Key]
    just_released: frozenset[Key]

    def as_ui_key(self, /) -> Key | None:
        if len(ui_key_pressed := self.just_pressed.intersection(UI_KEYS)) != 1:
            return None
        return next(iter(ui_key_pressed))


class StateHandler(Protocol):
    __slots__ = ()

    """Callable with a state."""
    @abc.abstractmethod
    def __call__(self, state: State, /) -> None:
        raise NotImplementedError


UNDERTALE_LOGO = pygame.transform.scale_by(
    helpers.get_image(constants.ASSETS / "undertale_logo.png"),
    2
)


@final
@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class TitleScreen(StateHandler):
    entry_time: TimePoint | None = None

    @override
    def __call__(self, state: State, /) -> None:
        if self.entry_time is None:
            state.screen = TitleScreen(entry_time=state.curr_frame)
            state.screen(state)
            return
        render_first_line_at = dt.timedelta(seconds=1)
        render_second_line_at = dt.timedelta(seconds=3)
        render_third_line_at = dt.timedelta(seconds=5)
        render_fourth_line_at = dt.timedelta(seconds=7)
        logo_height: int = UNDERTALE_LOGO.size[1]
        divided_height: int = (constants.HEIGHT - logo_height) // 2
        if state.curr_frame - self.entry_time >= render_first_line_at:
            if state.prev_frame - self.entry_time < render_first_line_at:
                helpers.INTRO.play()
            top_area: helpers.Rect = helpers.SCREEN_RECT \
                .only(top=divided_height) \
                .shift_edges(bottom=-constants.UI_PAD)
            helpers.blit(
                state.window,
                helpers.render_text(
                    helpers.DT_SANS_64,
                    helpers.rich_text("THE UNOFFICIAL")
                ),
                *top_area.pos_and_args(helpers.Align.MID, helpers.Align.MAX)
            )
        if state.curr_frame - self.entry_time >= render_second_line_at:
            if state.prev_frame - self.entry_time < render_second_line_at:
                helpers.INTRO.play()
            helpers.blit(
                state.window,
                UNDERTALE_LOGO,
                *helpers.SCREEN_RECT.pos_and_args(*helpers.MID_MID)
            )
        bottom_area: helpers.Rect = helpers.SCREEN_RECT \
            .only(bottom=divided_height) \
            .shift_edges(top=constants.UI_PAD)
        if state.curr_frame - self.entry_time >= render_third_line_at:
            if state.prev_frame - self.entry_time < render_third_line_at:
                helpers.INTRO.play()
            helpers.blit(
                state.window,
                helpers.render_text(
                    helpers.DT_SANS_64,
                    helpers.rich_text("ALARM CLOCK APP")
                ),
                *bottom_area.pos_and_args(helpers.Align.MID, helpers.Align.MIN)
            )
        bottom_area = bottom_area.shift_edges(top=64)
        if state.curr_frame - self.entry_time >= render_fourth_line_at:
            if state.prev_frame - self.entry_time < render_fourth_line_at:
                helpers.INTRO.play()
            helpers.blit(
                state.window,
                helpers.render_text(
                    helpers.DT_SANS_32,
                    helpers.rich_text("Press Z to continue", helpers.GRAY127)
                ),
                *bottom_area.pos_and_args(helpers.Align.MID, helpers.Align.MIN)
            )
        if state.input.as_ui_key() == Key.Z:
            helpers.SELECT.play()
            state.screen = MAIN_MENU


def draw_top_text_bar_get_below_rect(
        surface: pygame.Surface,
        top_text: str,
        /
) -> helpers.Rect:
    result: helpers.Rect = helpers.Rect(0, 0, *surface.size).shift_edges(
        top=constants.UI_PAD,
        bottom=-constants.UI_PAD
    )
    helpers.blit(
        surface,
        helpers.render_text(
            helpers.DT_SANS_32,
            helpers.rich_text(top_text),
            helpers.Align.MID
        ),
        *result.pos_and_args(helpers.Align.MID, helpers.Align.MIN)
    )
    result = result.shift_edges(top=32 + constants.UI_PAD)
    surface.fill(helpers.WHITE, result.only(top=5))
    return result.shift_edges(top=5 + constants.UI_PAD)


@final
@dataclasses.dataclass(frozen=True, slots=True)
class SelectScreen(StateHandler):
    title: str
    options: tuple[tuple[str, Callable[[State], StateHandler]], ...]
    index: int = 0

    def __post_init__(self, /) -> None:
        if self.index not in range(len(self.options)):
            raise IndexError

    @override
    def __call__(self, state: State, /) -> None:
        draw_in: helpers.Rect = \
            draw_top_text_bar_get_below_rect(state.window, self.title)
        helpers.blit(
            state.window,
            helpers.render_text(
                helpers.DT_SANS_32,
                helpers.join(
                    helpers.rich_text("\n"),
                    (
                        helpers.button_text(name, idx == self.index)
                        for idx, (name, _) in enumerate(self.options)
                    )
                ),
                helpers.Align.MID
            ),
            *draw_in.pos_and_args(helpers.Align.MID, helpers.Align.MID)
        )
        match state.input.as_ui_key():
            case Key.UP:
                helpers.SQUEAK.play()
                state.screen = self.at(max(self.index - 1, 0))
            case Key.DOWN:
                helpers.SQUEAK.play()
                state.screen = \
                    self.at(min(self.index + 1, len(self.options) - 1))
            case Key.X:
                state.move_to_parent_screen()
            case Key.Z:
                helpers.SELECT.play()
                state.move_to_child_screen(self.options[self.index][1](state))
            case _:
                pass

    def at(self, index: int, /) -> SelectScreen:
        return copy.replace(self, index=index)


@final
@dataclasses.dataclass(frozen=True, slots=True)
class ShowTopTextBarCenterText(StateHandler):
    top_text: str
    center_text: helpers.RichText

    @override
    def __call__(self, state: State, /) -> None:
        draw_in: helpers.Rect = \
            draw_top_text_bar_get_below_rect(state.window, self.top_text)
        helpers.blit(
            state.window,
            helpers.render_text(
                helpers.DT_SANS_32,
                self.center_text,
                helpers.Align.MID
            ),
            *draw_in.pos_and_args(helpers.Align.MID, helpers.Align.MID)
        )
        if state.input.as_ui_key() == Key.X:
            state.move_to_parent_screen()


TORIEL_BODY = pygame.transform.scale_by(
    helpers.get_image(constants.ASSETS / "faces/toriel_body.png"),
    2
)


RIBBON = pygame.transform.scale_by(
    helpers.get_image(constants.ASSETS / "faces/ribbon.png"),
    2
)


@final
@dataclasses.dataclass(frozen=True, slots=True)
class Face:
    images: tuple[pygame.Surface, ...]
    x_pos: int
    y_pos: int
    # In the game files, she (no other character) is split into her varying
    # face and her constant body (its own sprite, declared above) in textboxes
    of_toriel: bool
    # The ribbon Flowey wears (also its own sprite, declared above) lacks a
    # constant position across his faces, but none of his in-game sprites have
    # it, so I overlay it on top
    ribbon_pos: tuple[tuple[int, int], ...] | None

    def __post_init__(self, /) -> None:
        if not self.images:
            raise ValueError("At least one image required")
        if (
            self.ribbon_pos is not None
            and len(self.images) != len(self.ribbon_pos)
        ):
            raise ValueError(
                "Must have the same number of images as ribbon positions"
            )

    @staticmethod
    @helpers.cache
    def from_name(name: str, /) -> Face:
        path: pathlib.Path = constants.ASSETS / "faces" / name
        images = list[pygame.Surface]()
        for imageno in range(len(os.listdir(path)) - 1):
            images.append(pygame.transform.scale_by(
                helpers.get_image(path / f"{imageno}.png"),
                2
            ))
        info_path: pathlib.Path = path / "info.json"
        try:
            info: Json = strict_json.load_from_filename(info_path)
        except strict_json.JSONDecodeError:
            helpers.invalid_internal_path(info_path)
        if not isinstance(info, Mapping):
            helpers.invalid_internal_path(info_path)
        if not info.keys() <= {"x_pos", "y_pos", "of_toriel", "ribbon_pos"}:
            helpers.invalid_internal_path(info_path)
        if not isinstance(x_pos := info["x_pos"], JsonNumber):
            helpers.invalid_internal_path(info_path)
        if (x_pos_int := x_pos.as_int()) is None:
            helpers.invalid_internal_path(info_path)
        if not isinstance(y_pos := info["y_pos"], JsonNumber):
            helpers.invalid_internal_path(info_path)
        if (y_pos_int := y_pos.as_int()) is None:
            helpers.invalid_internal_path(info_path)
        if not isinstance(of_toriel := info.get("of_toriel", False), bool):
            helpers.invalid_internal_path(info_path)
        ribbon_pos: tuple[tuple[int, int], ...] | None
        if "ribbon_pos" not in info:
            ribbon_pos = None
        else:
            match info["ribbon_pos"]:
                case (JsonNumber(), JsonNumber()) as single_pos:
                    ribbon_pos_json_val: tuple[Json, ...] = \
                        (single_pos,) * len(images)
                case tuple(ribbon_pos_json_val):
                    pass
                case _:
                    helpers.invalid_internal_path(info_path)
            ribbon_pos_list = list[tuple[int, int]]()
            for pos in ribbon_pos_json_val:
                match pos:
                    case (JsonNumber() as ribbon_x, JsonNumber() as ribbon_y):
                        pass
                    case _:
                        helpers.invalid_internal_path(info_path)
                if (ribbon_x_int := ribbon_x.as_int()) is None:
                    helpers.invalid_internal_path(info_path)
                if (ribbon_y_int := ribbon_y.as_int()) is None:
                    helpers.invalid_internal_path(info_path)
                ribbon_pos_list.append((ribbon_x_int, ribbon_y_int))
            ribbon_pos = tuple(ribbon_pos_list)
        return Face(
            images=tuple(images),
            x_pos=x_pos_int,
            y_pos=y_pos_int,
            of_toriel=of_toriel,
            ribbon_pos=ribbon_pos
        )

    def fixed(self, /) -> Face:
        if self.ribbon_pos is None:
            return copy.replace(self, images=self.images[:1])
        else:
            return copy.replace(
                self,
                images=self.images[:1],
                ribbon_pos=self.ribbon_pos[:1]
            )


@final
@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class Textbox:
    face: Face | None
    ribbon: bool
    font: helpers.TextboxFont
    # (standard chars, (line, exclusive end pos))...
    chars_to_pos: tuple[tuple[int, tuple[int, int]], ...]
    lines: tuple[helpers.RichTextTup, ...]
    align_asterisk_lines: bool
    # He progresses in blocks rather than one time unit at a time
    of_mettaton: bool
    # Can't use only one sound because Mettaton randomly chooses 1/9
    sounds: tuple[pygame.Sound, ...]
    phone_sound: bool

    def __post_init__(self, /) -> None:
        if (self.face is None or self.face.ribbon_pos is None) and self.ribbon:
            raise ValueError("Cannot show a ribbon with nowhere for it to go")
        if len(self.lines) > 3:
            raise ValueError(
                "A textbox can only have text for at most 3 lines, shrink or "
                "split text into multiple textboxes"
            )

    @staticmethod
    def from_text(
            *,
            face: Face | None,
            ribbon: bool,
            text: helpers.RichText,
            font: helpers.TextboxFont,
            align_asterisk_lines: bool,
            of_mettaton: bool,
            sounds: tuple[pygame.Sound, ...],
            phone_sound: bool,
    ) -> Textbox:
        lines = helpers.rich_split(text, "\n")
        chars_to_pos = list[tuple[int, tuple[int, int]]]()
        time: int = 0
        for lineno, chars in enumerate(lines):
            chars_to_pos.append((time, (lineno, 0)))
            for charno, char in enumerate(chars, 1):
                time += char.wait
                chars_to_pos.append((time, (lineno, charno)))
        return Textbox(
            face=face,
            ribbon=ribbon,
            font=font,
            chars_to_pos=tuple(chars_to_pos),
            lines=lines,
            align_asterisk_lines=align_asterisk_lines,
            of_mettaton=of_mettaton,
            sounds=sounds,
            phone_sound=phone_sound,
        )

    @property
    def max_chars(self, /) -> int:
        return self.chars_to_pos[-1][0]

    def char_index_for(self, chars: int, /) -> int:
        return (
            bisect.bisect_right(self.chars_to_pos, chars, key=lambda t: t[0])
            - 1
        )

    def surface(
            self,
            /,
            *,
            chars: int,
            wave_time: dt.timedelta
    ) -> pygame.Surface:
        textbox_surface: pygame.Surface = helpers.empty_textbox_texture()
        max_lineno, end_pos = self.chars_to_pos[self.char_index_for(chars)][1]
        x_textoff: int = constants.TEXTBOX_X_TEXTOFF
        asterisk_space_textoff: int = self.font.font.size("* ")[0]
        match self.face:
            case Face(
                images=images,
                x_pos=x_pos,
                y_pos=y_pos,
                of_toriel=of_toriel,
                ribbon_pos=ribbon_pos
            ):
                image_idx: int
                if chars >= self.max_chars:
                    image_idx = 0
                else:
                    image_idx = chars // 6 % len(images)
                x_textoff += constants.FACE_X_OFF
                if of_toriel:
                    textbox_surface.blit(TORIEL_BODY, (20, 84))
                textbox_surface.blit(images[image_idx], (x_pos, y_pos))
                if self.ribbon:
                    assert ribbon_pos is not None
                    textbox_surface.blit(RIBBON, ribbon_pos[image_idx])
            case None:
                pass
        for lineno, line in enumerate(self.lines[:max_lineno + 1]):
            this_line_x_textoff: int = x_textoff
            if lineno == max_lineno:
                line = line[:end_pos]
            if (
                self.align_asterisk_lines
                and len(line) > 2
                and (line[0].char, line[1].char) == (" ", " ")
            ):
                line = line[2:]
                this_line_x_textoff += asterisk_space_textoff
            helpers.blit_all(
                textbox_surface,
                helpers.offset(
                    helpers.render_text_as_chars(
                        self.font.font,
                        line,
                        wave_time=(
                            wave_time
                            + (
                                lineno
                                * constants.TEXTBOX_LINE_HEIGHT
                                * constants.TEXTBOX_WAVE_ANGLE_RAD_PER_PX
                                / math.tau
                                * constants.TEXTBOX_WAVE_PERIOD
                            )
                        )
                    )[1],
                    this_line_x_textoff,
                    self.font.y_textoff
                    + lineno * constants.TEXTBOX_LINE_HEIGHT
                )
            )
        return textbox_surface


def rich_text_from_json(data: Json, /) -> helpers.RichTextTup:
    if not isinstance(data, tuple):
        raise ValueError
    result = list[helpers.RichTextChar]()
    for segment in data:
        if not isinstance(segment, Mapping):
            raise ValueError
        if not (
            {"text"}
            <= segment.keys()
            <= {"text", "color", "pos", "wait"}
        ):
            raise ValueError
        if not isinstance(text := segment["text"], str):
            raise ValueError
        if not isinstance(color_str := segment.get("color", "#FFFFFF"), str):
            raise ValueError
        color: helpers.OpaqueColor = helpers.Color.from_hex(color_str)
        pos: helpers.RichTextPos
        match segment.get("pos", "still"):
            case "still":
                pos = helpers.RichTextPos.STILL
            case "wave":
                pos = helpers.RichTextPos.WAVE
            case "shake":
                pos = helpers.RichTextPos.SHAKE
            case _:
                raise ValueError
        wait_int: int | None
        if "wait" not in segment:
            wait_int = 1
        elif not isinstance(wait := segment["wait"], JsonNumber):
            raise ValueError
        elif (wait_int := wait.as_int()) is None:
            raise ValueError
        for char in text:
            result.append(helpers.RichTextChar.make(
                char=char,
                color=color,
                pos=pos,
                wait=wait_int
            ))
    return tuple(result)


@helpers.cache
def textboxes_from(info: helpers.StrPath, /) -> tuple[Textbox, ...]:
    try:
        info_contents: Json = strict_json.load_from_filename(info)
    except strict_json.JSONDecodeError:
        helpers.invalid_internal_path(info)
    if not (isinstance(info_contents, tuple) and info_contents):
        helpers.invalid_internal_path(info)
    textboxes = list[Textbox]()
    for textbox_info in info_contents:
        if not isinstance(textbox_info, Mapping):
            helpers.invalid_internal_path(info)
        if not (
            {"text"}
            <= textbox_info.keys()
            <= {
                "face",
                "face_fixed",
                "ribbon",
                "text",
                "align_asterisk_lines",
                "of_mettaton",
                "font",
                "sounds",
                "phone_sound"
            }
        ):
            helpers.invalid_internal_path(info)
        face: Face | None
        if "face" not in textbox_info:
            face = None
        elif not isinstance(face_name := textbox_info["face"], str):
            helpers.invalid_internal_path(info)
        else:
            face = Face.from_name(face_name)
        if not isinstance(
            face_fixed := textbox_info.get("face_fixed", False),
            bool
        ):
            helpers.invalid_internal_path(info)
        elif face_fixed:
            if face is None:
                helpers.invalid_internal_path(info)
            face = face.fixed()
        if not isinstance(ribbon := textbox_info.get("ribbon", False), bool):
            helpers.invalid_internal_path(info)
        try:
            text: helpers.RichTextTup = \
                rich_text_from_json(textbox_info["text"])
        except ValueError:
            helpers.invalid_internal_path(info)
        if not isinstance(
            align_asterisk_lines
            := textbox_info.get("align_asterisk_lines", False),
            bool
        ):
            helpers.invalid_internal_path(info)
        if not isinstance(
            of_mettaton := textbox_info.get("of_mettaton", False),
            bool
        ):
            helpers.invalid_internal_path(info)
        if not isinstance(
            font_name := textbox_info.get("font", "Determination Mono"),
            str
        ):
            helpers.invalid_internal_path(info)
        if (font := helpers.NAMES_TO_FONTS.get(font_name)) is None:
            helpers.invalid_internal_path(info)
        sounds: tuple[pygame.Sound, ...]
        if "sounds" not in textbox_info:
            sounds = ()
        elif not isinstance(sounds_name := textbox_info["sounds"], str):
            helpers.invalid_internal_path(info)
        else:
            sounds_path: pathlib.Path = \
                constants.ASSETS / "sounds" / sounds_name
            sounds = tuple(
                helpers.get_sound(sounds_path / filename)
                for filename in os.listdir(sounds_path)
            )
        if not isinstance(
            phone_sound := textbox_info.get("phone_sound", False),
            bool
        ):
            helpers.invalid_internal_path(info)
        textboxes.append(Textbox.from_text(
            face=face,
            ribbon=ribbon,
            text=text,
            align_asterisk_lines=align_asterisk_lines,
            of_mettaton=of_mettaton,
            font=font,
            sounds=sounds,
            phone_sound=phone_sound,
        ))
    return tuple(textboxes)


@final
class DialogueScreen(StateHandler):
    __slots__ = (
        "_title",
        "_textboxes",
        "_curr_textbox_idx",
        "_entry_time",
        "_last_textbox_entry",
        "_skipped_to_end"
    )

    _title: str
    _textboxes: tuple[Textbox, ...]
    _curr_textbox_idx: int
    _entry_time: TimePoint
    _last_textbox_entry: TimePoint
    _skipped_to_end: bool

    def __init__(
            self,
            title: str,
            info: helpers.StrPath,
            state: State,
            /
    ) -> None:
        if not (textboxes := textboxes_from(info)):
            raise ValueError("At least one textbox required")
        self._title = title
        self._textboxes = textboxes
        self._curr_textbox_idx = 0
        self._entry_time = state.curr_frame
        self._last_textbox_entry = state.curr_frame
        self._skipped_to_end = False

    @property
    def curr_textbox(self, /) -> Textbox:
        return self._textboxes[self._curr_textbox_idx]

    def chars_since_last_action(self, at: TimePoint, /) -> int:
        if self._skipped_to_end:
            return self.curr_textbox.max_chars
        result: int = \
            (at - self._last_textbox_entry) // constants.TIME_PER_CHAR
        if self.curr_textbox.of_mettaton:
            result = result // 4 * 6
        return result

    @override
    def __call__(self, state: State, /) -> None:
        draw_in: helpers.Rect = \
            draw_top_text_bar_get_below_rect(state.window, self._title)
        if state.curr_frame - self._entry_time <= dt.timedelta(seconds=5):
            helpers.blit(
                state.window,
                helpers.render_text(
                    helpers.DT_MONO_16X32,
                    helpers.rich_text("Press Esc to exit", helpers.GRAY127)
                ),
                *draw_in.shift_in(constants.UI_PAD)
                .pos_and_args(helpers.Align.MIN, helpers.Align.MIN)
            )
        textbox: Textbox = self.curr_textbox
        chars: int = self.chars_since_last_action(state.curr_frame)
        prev_chars: int = self.chars_since_last_action(state.prev_frame)
        index_changed: bool = (
            textbox.char_index_for(chars) != textbox.char_index_for(prev_chars)
        )
        helpers.blit(
            state.window,
            textbox.surface(
                chars=chars,
                wave_time=state.curr_frame - self._last_textbox_entry
            ),
            *draw_in.shift_in(constants.TEXTBOX_PAD)
            .pos_and_args(helpers.Align.MID, helpers.Align.MAX)
        )
        if index_changed and (sounds := textbox.sounds):
            if textbox.phone_sound and prev_chars == 0:
                helpers.PHONE.play()
            random.choice(sounds).play()
        match state.input.as_ui_key():
            case Key.ESCAPE:
                state.move_to_parent_screen()
            case Key.X:
                self._skipped_to_end = True
            case Key.Z:
                if chars >= textbox.max_chars:
                    if self._curr_textbox_idx != len(self._textboxes) - 1:
                        self._curr_textbox_idx += 1
                        self._last_textbox_entry = state.curr_frame
                        self._skipped_to_end = False
                    else:
                        state.move_to_parent_screen()
            case _:
                pass


@final
class Stopwatch:
    """Generalized domain object, non-negative time not guaranteed. To use,
construct with a function that returns the current time. You can then:
* Get/set `elapsed`
    * Samples current time once iff `running`
* Get/set `started_at`
    * Samples current time once iff not `running`
* Get/set `running`
    * Get does not sample current time
    * Set samples current time if changed to different value"""
    __slots__ = ("_now", "_elapsed_or_started_at")

    _now: Callable[[], TimePoint]
    _elapsed_or_started_at: dt.timedelta | TimePoint

    def __init__(self, now: Callable[[], TimePoint], /) -> None:
        self._now = now
        self._elapsed_or_started_at = dt.timedelta()

    @property
    def elapsed(self, /) -> dt.timedelta:
        match self._elapsed_or_started_at:
            case dt.timedelta() as elapsed:
                return elapsed
            case TimePoint() as started_at:
                return self._now() - started_at

    @elapsed.setter
    def elapsed(self, to: dt.timedelta, /) -> None:
        match self._elapsed_or_started_at:
            case dt.timedelta():
                self._elapsed_or_started_at = to
            case TimePoint():
                self._elapsed_or_started_at = self._now() - to

    @property
    def started_at(self, /) -> TimePoint:
        match self._elapsed_or_started_at:
            case dt.timedelta() as elapsed:
                return self._now() - elapsed
            case TimePoint() as started_at:
                return started_at

    @started_at.setter
    def started_at(self, to: TimePoint, /) -> None:
        match self._elapsed_or_started_at:
            case dt.timedelta():
                self._elapsed_or_started_at = self._now() - to
            case TimePoint():
                self._elapsed_or_started_at = to

    @property
    def running(self, /) -> bool:
        return isinstance(self._elapsed_or_started_at, TimePoint)

    @running.setter
    def running(self, to: bool, /) -> None:
        if self.running == to:
            return
        self._elapsed_or_started_at = self._now() - self._elapsed_or_started_at


@final
class Timer:
    """Generalized domain object, non-negative time not guaranteed. To use,
construct with a function that returns the current time. You can then:
* Get/set `remaining`
    * Samples current time once iff `running`
* Get/set `deadline`
    * Samples current time once iff not `running`
* Get/set `running`
    * Get does not sample current time
    * Set samples current time if changed to different value"""
    __slots__ = ("_stopwatch", "_finish_at")

    _stopwatch: Stopwatch
    _finish_at: dt.timedelta

    def __init__(self, now: Callable[[], TimePoint], /) -> None:
        self._stopwatch = Stopwatch(now)
        self._finish_at = dt.timedelta()

    @property
    def remaining(self, /) -> dt.timedelta:
        return self._finish_at - self._stopwatch.elapsed

    @remaining.setter
    def remaining(self, to: dt.timedelta, /) -> None:
        self._finish_at = self._stopwatch.elapsed + to

    @property
    def deadline(self, /) -> TimePoint:
        return self._stopwatch.started_at + self._finish_at

    @deadline.setter
    def deadline(self, to: TimePoint, /) -> None:
        self._finish_at = to - self._stopwatch.started_at

    @property
    def running(self, /) -> bool:
        return self._stopwatch.running

    @running.setter
    def running(self, to: bool, /) -> None:
        self._stopwatch.running = to


def fixed_width_timedelta_string(td: dt.timedelta, /) -> str:
    """Only fixed-width for positive `td` less than 100 hours. Days are not
stored separately, they are counted as 24 hours each."""
    sign: str = "+" if td < dt.timedelta() else ""
    td = abs(td)
    seconds: int = td.seconds % 60
    minutes: int = td.seconds // 60 % 60
    hours: int = td.days * 24 + td.seconds // 3600
    return f"{sign}{hours:02}:{minutes:02}:{seconds:02}.{td.microseconds:06}"


@final
@dataclasses.dataclass(slots=True, kw_only=True)
class Settings:
    """Current schema (everything must be backwards compatible, but loading
configurations with past versions is not guaranteed):

`alarmclock_settings.json` must be a JSON object with only these keys:
* `"use_12_hour_time"` (optional, default `false`)
    * Must be a JSON boolean"""
    use_12_hour_time: bool = False

    @staticmethod
    def from_json(settings: Json, /) -> Settings:
        if not isinstance(settings, Mapping):
            raise ValueError
        if not settings.keys() <= {"use_12_hour_time"}:
            raise ValueError
        if not isinstance(
            use_12_hour_time := settings.get("use_12_hour_time", False),
            bool
        ):
            raise ValueError
        return Settings(use_12_hour_time=use_12_hour_time)

    def to_json(self, /) -> EncodeInput:
        return {
            "use_12_hour_time": self.use_12_hour_time
        }


@final
class State:
    __slots__ = (
        "_settings",
        "_from_invalid_settings",
        "_window",
        "_screens",
        "_input",
        "_events",
        "_curr_frame",
        "_prev_frame",
        "_stopwatch",
        "_timer",
    )

    _settings: Settings
    _from_invalid_settings: bool
    _window: pygame.Surface
    _screens: list[StateHandler]
    _input: Input
    _events: tuple[pygame.Event, ...]
    _curr_frame: TimePoint
    _prev_frame: TimePoint
    _stopwatch: Stopwatch
    _timer: Timer

    def __init__(self, window: pygame.Surface, /) -> None:
        if window.size != constants.DIMENSIONS:
            raise ValueError("Invalid window")
        now: TimePoint = TimePoint.now()
        try:
            self._settings = Settings.from_json(
                strict_json.load_from_filename(constants.SETTINGS)
            )
            self._from_invalid_settings = False
        except FileNotFoundError:
            self._settings = Settings()
            self._from_invalid_settings = False
        except ValueError, OSError:
            messagebox.showerror(
                title="Invalid settings file",
                message=(
                    f"{constants.SETTINGS!s} is not valid or is a folder, "
                    "assuming default app configuration"
                )
            )
            self._settings = Settings()
            self._from_invalid_settings = True
        self._window = window
        self._screens = [TitleScreen()]
        self._input = Input(
            pressed=frozenset(),
            just_pressed=frozenset(),
            just_released=frozenset()
        )
        self._events = ()
        self._curr_frame = now
        self._prev_frame = now
        self._stopwatch = Stopwatch(lambda: self.curr_frame)
        self._timer = Timer(lambda: self.curr_frame)

    @property
    def settings(self, /) -> Settings:
        return self._settings

    @settings.setter
    def settings(self, set_to: Settings, /) -> None:
        self._settings = set_to

    @property
    def from_invalid_settings(self, /) -> bool:
        return self._from_invalid_settings

    @property
    def window(self, /) -> pygame.Surface:
        return self._window

    @property
    def screen(self, /) -> StateHandler:
        return self._screens[-1]

    @screen.setter
    def screen(self, set_to: StateHandler, /) -> None:
        self._screens[-1] = set_to

    @property
    def input(self, /) -> Input:
        return self._input

    @property
    def events(self, /) -> tuple[pygame.Event, ...]:
        return self._events

    @property
    def curr_frame(self, /) -> TimePoint:
        return self._curr_frame

    @property
    def prev_frame(self, /) -> TimePoint:
        return self._prev_frame

    @property
    def stopwatch(self, /) -> Stopwatch:
        return self._stopwatch

    @property
    def timer(self, /) -> Timer:
        return self._timer

    def move_to_child_screen(self, to_add: StateHandler, /) -> None:
        self._screens.append(to_add)

    def move_to_parent_screen(self, /) -> None:
        if len(self._screens) > 1:
            self._screens.pop()

    def went_off_handler(self, /) -> None:
        if (
            self.timer.running
            and self.prev_frame <= self.timer.deadline <= self.curr_frame
        ):
            raise NotImplementedError

    def save_settings(self, /) -> None:
        raw_file = AtomicReplace(
            constants.SETTINGS,
            prefix=constants.SETTINGS_NAME + "-",
            suffix=".tmp"
        )
        with io.TextIOWrapper(
            io.BufferedWriter(raw_file),
            encoding="utf-8"
        ) as settings_file:
            strict_json.dump(self.settings.to_json(), settings_file)
            raw_file.replace = True

    def event_loop(self, /) -> NoReturn:
        pressed = set[Key]()
        self._prev_frame = TimePoint.now()
        try:
            while True:
                just_pressed = set[Key]()
                just_released = set[Key]()
                self._events = tuple(pygame.event.get())
                for event in self.events:
                    if event.type == pygame.QUIT:
                        sys.exit()
                    elif event.type == pygame.KEYDOWN:
                        if event.key in Key:
                            pressed.add(Key(event.key))
                            just_pressed.add(Key(event.key))
                    elif event.type == pygame.KEYUP:
                        if event.key in Key:
                            pressed.discard(Key(event.key))
                            just_released.add(Key(event.key))
                self._curr_frame = TimePoint.now()
                self._input = Input(
                    pressed=frozenset(pressed),
                    just_pressed=frozenset(just_pressed),
                    just_released=frozenset(just_released)
                )
                self.window.fill(helpers.BLACK)
                self.screen(self)
                self.went_off_handler()
                pygame.display.update()
                self._prev_frame = self.curr_frame
        finally:
            if not self.from_invalid_settings or messagebox.askyesno(
                title="Overwriting invalid settings file",
                message=(
                    "Do you want to overwrite the invalid configuration file "
                    f"at {constants.SETTINGS!s}?"
                ),
                icon=messagebox.WARNING
            ):
                try:
                    self.save_settings()
                except OSError:
                    helpers.showerror_exit(
                        title="Failed to write settings file",
                        message="Failed to write settings file"
                    )


def dialogue_selector_screen() -> StateHandler:
    dialogue_folder: pathlib.Path = constants.ASSETS / "dialogues"
    info_path: pathlib.Path = dialogue_folder / "info.json"
    try:
        info_file: Json = strict_json.load_from_filename(info_path)
    except strict_json.JSONDecodeError:
        helpers.invalid_internal_path(info_path)
    if not isinstance(info_file, tuple):
        helpers.invalid_internal_path(info_path)
    options = list[tuple[str, Callable[[State], StateHandler]]]()
    for category in info_file:
        match category:
            case tuple((str(cat_name), tuple(cat_info))):
                pass
            case _:
                helpers.invalid_internal_path(info_path)
        cat_options = list[tuple[str, Callable[[State], StateHandler]]]()
        for dialogue in cat_info:
            match dialogue:
                case tuple((str(name), str(rel_path))):
                    pass
                case _:
                    helpers.invalid_internal_path(info_path)
            abs_path: pathlib.Path = dialogue_folder / rel_path
            cat_options.append((
                name,
                functools.partial(DialogueScreen, name, abs_path)
            ))
        options.append((
            cat_name,
            helpers.ReturnArg(SelectScreen(cat_name, tuple(cat_options)))
        ))
    return SelectScreen("Dialogues", tuple(options))


NOT_IMPLEMENTED_SCREEN = ShowTopTextBarCenterText(
    "Not implemented",
    helpers.rich_text("Not implemented right now\nCome back later")
)


@final
@dataclasses.dataclass(frozen=True, slots=True)
class TimerScreen(StateHandler):
    """Does not store a timer, that's done inside `State` so that it persists
even after exiting and reentering this screen."""
    # 0 1 2 3 4 5 6
    # x x:x x:x x [Start/Stop]
    MAX_INDEX: ClassVar[int] = 6
    index: int = MAX_INDEX

    def __post_init__(self, /) -> None:
        if self.index not in range(TimerScreen.MAX_INDEX + 1):
            raise IndexError

    def __call__(self, state: State, /) -> None:
        draw_in: helpers.Rect = \
            draw_top_text_bar_get_below_rect(state.window, "Timer")
        line_size: int = 8
        place_values: tuple[dt.timedelta, ...] = (
            dt.timedelta(hours=10),
            dt.timedelta(hours=1),
            dt.timedelta(minutes=10),
            dt.timedelta(minutes=1),
            dt.timedelta(seconds=10),
            dt.timedelta(seconds=1)
        )
        string_indices: tuple[int, ...] = (0, 1, 3, 4, 6, 7)
        max_digits: tuple[int, ...] = (9, 9, 5, 9, 5, 9)
        dividing_width: int = constants.WIDTH // 2 + 88
        nonnegative_remaining: dt.timedelta = \
            max(state.timer.remaining, dt.timedelta())
        raw_timer: str = \
            fixed_width_timedelta_string(nonnegative_remaining)[:line_size]
        rich_plus_minus_timer = \
            list(
                helpers.rich_text("++ ++ ++\n", helpers.GRAY127)
                + helpers.rich_text(raw_timer)
                + helpers.rich_text("\n-- -- --", helpers.GRAY127)
            )
        if self.index != TimerScreen.MAX_INDEX:
            for line in range(3):
                idx = (line_size + 1) * line + string_indices[self.index]
                rich_plus_minus_timer[idx] = copy.replace(
                    rich_plus_minus_timer[idx],
                    color=helpers.YELLOW
                )
        left_area: helpers.Rect = draw_in \
            .only(left=constants.WIDTH // 2 + 88) \
            .shift_edges(right=-constants.UI_PAD)
        right_area: helpers.Rect = \
            draw_in.shift_edges(left=dividing_width + constants.UI_PAD)
        helpers.blit(
            state.window,
            helpers.render_text(
                helpers.DT_MONO_32X64,
                rich_plus_minus_timer,
                helpers.Align.MID
            ),
            *left_area.pos_and_args(helpers.Align.MAX, helpers.Align.MID)
        )
        if state.timer.running:
            button_text = helpers.button_text(
                " Stop",
                self.index == TimerScreen.MAX_INDEX
            )
        else:
            button_text = helpers.button_text(
                "Start",
                self.index == TimerScreen.MAX_INDEX
            )
        helpers.blit(
            state.window,
            helpers.render_text(
                helpers.DT_MONO_16X32,
                button_text,
                helpers.Align.MID
            ),
            *right_area.pos_and_args(helpers.Align.MIN, helpers.Align.MID)
        )
        match state.input.as_ui_key():
            case Key.UP if self.index != TimerScreen.MAX_INDEX:
                helpers.SQUEAK.play()
                to_add: dt.timedelta = place_values[self.index]
                if (
                    raw_timer[string_indices[self.index]]
                    == str(max_digits[self.index])
                ):
                    to_add *= -max_digits[self.index]
                state.timer.remaining = nonnegative_remaining + to_add
            case Key.DOWN if self.index != TimerScreen.MAX_INDEX:
                helpers.SQUEAK.play()
                to_sub: dt.timedelta = place_values[self.index]
                if raw_timer[string_indices[self.index]] == "0":
                    to_sub *= -max_digits[self.index]
                state.timer.remaining = nonnegative_remaining - to_sub
            case Key.LEFT if self.index != 0:
                helpers.SQUEAK.play()
                state.screen = copy.replace(self, index=self.index - 1)
            case Key.RIGHT if self.index != TimerScreen.MAX_INDEX:
                helpers.SQUEAK.play()
                state.screen = copy.replace(self, index=self.index + 1)
            case Key.Z if self.index == TimerScreen.MAX_INDEX:
                helpers.SELECT.play()
                state.timer.running ^= True
            case Key.X:
                state.move_to_parent_screen()
            case _:
                pass


@final
class StopwatchScreen(enum.Enum):
    """Does not store a stopwatch, that's done inside `State` so that it
persists even after exiting and reentering this screen."""
    # Buttons arranged like that horizontally
    START_STOP = enum.auto()
    RESET = enum.auto()

    def __call__(self, state: State, /) -> None:
        draw_in: helpers.Rect = \
            draw_top_text_bar_get_below_rect(state.window, "Timer")
        dividing_height: int = draw_in.h // 2 + 16
        top_area: helpers.Rect = draw_in \
            .only(top=dividing_height) \
            .shift_edges(bottom=-constants.UI_PAD)
        helpers.blit(
            state.window,
            helpers.render_text(
                helpers.DT_MONO_32X64,
                helpers.rich_text(
                    fixed_width_timedelta_string(state.stopwatch.elapsed)
                ),
                helpers.Align.MID
            ),
            *top_area.pos_and_args(helpers.Align.MID, helpers.Align.MAX)
        )
        bottom_area: helpers.Rect = \
            draw_in.shift_edges(top=dividing_height + constants.UI_PAD)
        buttons_text: helpers.RichText
        if state.stopwatch.running:
            buttons_text = (
                helpers.button_text(
                    "Stop",
                    self == StopwatchScreen.START_STOP
                )
                + helpers.rich_text("  ")
                + helpers.button_text("Reset", self == StopwatchScreen.RESET)
            )
        else:
            buttons_text = (
                helpers.button_text(
                    "Start",
                    self == StopwatchScreen.START_STOP
                )
                + helpers.rich_text(" ")
                + helpers.button_text("Reset", self == StopwatchScreen.RESET)
            )
        helpers.blit(
            state.window,
            helpers.render_text(
                helpers.DT_MONO_16X32,
                buttons_text,
                helpers.Align.MID
            ),
            *bottom_area.pos_and_args(helpers.Align.MID, helpers.Align.MIN)
        )
        match self, state.input.as_ui_key():
            case StopwatchScreen.RESET, Key.LEFT:
                helpers.SQUEAK.play()
                state.screen = StopwatchScreen.START_STOP
            case StopwatchScreen.START_STOP, Key.RIGHT:
                helpers.SQUEAK.play()
                state.screen = StopwatchScreen.RESET
            case _, Key.X:
                state.move_to_parent_screen()
            case StopwatchScreen.START_STOP, Key.Z:
                state.stopwatch.running ^= True
            case StopwatchScreen.RESET, Key.Z:
                state.stopwatch.elapsed = dt.timedelta()
            case _:
                pass


@final
class SettingsScreen(enum.Enum):
    # Buttons arranged like that vertically
    USE_12_HOUR_TIME = enum.auto()

    def __call__(self, state: State, /) -> None:
        draw_in: helpers.Rect = \
            draw_top_text_bar_get_below_rect(state.window, "Settings")
        helpers.blit(
            state.window,
            helpers.render_text(
                helpers.DT_SANS_32,
                helpers.button_text(
                    "Use 24 hour time"
                    if state.settings.use_12_hour_time
                    else "Use 12 hour time",
                    self == SettingsScreen.USE_12_HOUR_TIME
                ),
                helpers.Align.MID
            ),
            *draw_in.pos_and_args(helpers.Align.MID, helpers.Align.MID)
        )
        try_saving: bool = False
        match self, state.input.as_ui_key():
            case _, Key.X:
                state.move_to_parent_screen()
                try_saving = True
            case SettingsScreen.USE_12_HOUR_TIME, Key.Z:
                helpers.SELECT.play()
                state.settings.use_12_hour_time ^= True
                try_saving = True
            case _:
                pass
        if try_saving and not state.from_invalid_settings:
            try:
                state.save_settings()
            except OSError:
                pass


CREDITS_SCREEN = ShowTopTextBarCenterText(
    "Credits",
    helpers.rich_text(
        "Undertale and its Alarm Clock Winter Dialogue by\n"
        "Toby Fox.\n"
    )
    + helpers.rich_text(
        "(find at https://undertale.com/alarmclock)\n"
        "\n",
        helpers.YELLOW
    )
    + helpers.rich_text(
        "ALARMCLOCK by SociableFish.\n"
        "\n"
    )
    + helpers.rich_text(
        "See COPYRIGHT and CREDITS files and the LICENSES\n"
        "folder for more information.",
        helpers.YELLOW
    )
)


MAIN_MENU = SelectScreen(
    "Main Menu",
    (
        ("Dialogues", helpers.ReturnArg(dialogue_selector_screen())),
        ("Clock", helpers.ReturnArg(NOT_IMPLEMENTED_SCREEN)),
        ("Alarms", helpers.ReturnArg(NOT_IMPLEMENTED_SCREEN)),
        ("Timer", helpers.ReturnArg(TimerScreen(TimerScreen.MAX_INDEX))),
        ("Stopwatch", helpers.ReturnArg(StopwatchScreen.START_STOP)),
        ("Settings", helpers.ReturnArg(SettingsScreen.USE_12_HOUR_TIME)),
        ("Credits", helpers.ReturnArg(CREDITS_SCREEN))
    )
)
