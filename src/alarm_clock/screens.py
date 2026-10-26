# SPDX-License-Identifier: GPL-3.0-or-later

import abc
import bisect
from collections.abc import Callable, Iterable, Mapping
import copy
import dataclasses
import datetime as dt
import enum
import functools
import io
import itertools
import math
import os
import pathlib
import random
import re
import sys
from typing import Any, ClassVar, final, Generic, override, NoReturn, \
    Literal, Protocol, TypeVar

import pygame

from alarm_clock.constants import Key, ASSETS, SETTINGS_NAME, SETTINGS, \
    WINDOW_TITLE, STARTUP_SHORTCUTS, UNDERTALE_LOGO, TORIEL_BODY, RIBBON, \
    DT_MONO_16X32, DT_MONO_32X64, DT_SANS_32, NAMES_TO_FONTS, DT_SANS_64, \
    ALARM, INTRO, SELECT, SQUEAK, DIALOGUE_INFO
from alarm_clock import errors
from alarm_clock import files
from alarm_clock.files import StrPath
from alarm_clock import gfx
from alarm_clock.gfx import Surfarray
from alarm_clock import rich_text
from alarm_clock import single_instance
from alarm_clock import sounds
from alarm_clock import strict_json
from alarm_clock.time_utils import TimePoint, Stopwatch, ImmutableStopwatch, \
    Timer, IsoWeekday, Timespec, fixed_width_timedelta_string, twelve_hour_time
from alarm_clock.strict_json import EncodeInput, Json, JsonNumber
from alarm_clock import typed_cache


_T_co = TypeVar("_T_co", default=Any, covariant=True)
_U_co = TypeVar("_U_co", default=Any, covariant=True)


class KeySet(frozenset[Key], enum.Enum):
    """`frozenset`s of `Key`s with special meaning for the UI."""
    CONFIRM = frozenset((Key.Z, Key.RETURN, Key.KP_ENTER))
    CANCEL = frozenset((Key.X, Key.LSHIFT, Key.RSHIFT))
    # MENU not present because the whole app except dialogue is a menu
    UP = frozenset((Key.UP, Key.KP8))
    DOWN = frozenset((Key.DOWN, Key.KP2))
    LEFT = frozenset((Key.LEFT, Key.KP4))
    RIGHT = frozenset((Key.RIGHT, Key.KP6))


@final
@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class Input:
    held_for: frozendict[Key, ImmutableStopwatch] = frozendict()
    one_of_held_for: frozendict[KeySet, ImmutableStopwatch] = frozendict()

    def key_held_for(self, key: Key, /) -> dt.timedelta:
        """Outputs `datetime.timedelta()` if it is not held."""
        if (held_for := self.held_for.get(key)) is not None:
            return held_for.elapsed
        return dt.timedelta()

    def key_set_held_for(self, key_set: KeySet, /) -> dt.timedelta:
        """Outputs `datetime.timedelta()` if it is not held."""
        if (held_for := self.one_of_held_for.get(key_set)) is not None:
            return held_for.elapsed
        return dt.timedelta()

    def as_key_set(self, /) -> KeySet | None:
        if not (
            just_pressed :=
            [k for k, v in self.one_of_held_for.items() if not v.elapsed]
        ):
            return None
        return just_pressed[0]


class Screen(Protocol):
    """Callable with a state."""
    __slots__ = ()

    @abc.abstractmethod
    def __call__(self, state: State, /) -> None:
        raise NotImplementedError


@final
@dataclasses.dataclass(frozen=True, slots=True)
class TitleScreen(Screen):
    from_entry: Stopwatch

    @override
    def __call__(self, state: State, /) -> None:
        self.from_entry.running = True
        prev_frame_elapsed: dt.timedelta = \
            state.prev_frame - self.from_entry.started_at
        render_first_line_at = dt.timedelta(seconds=1)
        render_second_line_at = dt.timedelta(seconds=3)
        render_third_line_at = dt.timedelta(seconds=5)
        render_fourth_line_at = dt.timedelta(seconds=7)
        logo_height: int = UNDERTALE_LOGO.size[1]
        divided_height: int = (gfx.HEIGHT - logo_height) // 2
        if self.from_entry.elapsed >= render_first_line_at:
            if prev_frame_elapsed < render_first_line_at:
                INTRO.play()
            top_area: gfx.Rect = gfx.SCREEN_RECT \
                .only(top=divided_height) \
                .shift_edges(bottom=-gfx.UI_PAD)
            gfx.blit(
                state.window,
                rich_text.render(
                    DT_SANS_64,
                    rich_text.rich_text("THE UNOFFICIAL")
                ),
                *top_area.pos_and_args(gfx.Align.MID, gfx.Align.MAX)
            )
        if self.from_entry.elapsed >= render_second_line_at:
            if prev_frame_elapsed < render_second_line_at:
                INTRO.play()
            gfx.blit(
                state.window,
                UNDERTALE_LOGO,
                *gfx.SCREEN_RECT.pos_and_args(gfx.Align.MID, gfx.Align.MID)
            )
        bottom_area: gfx.Rect = gfx.SCREEN_RECT \
            .only(bottom=divided_height) \
            .shift_edges(top=gfx.UI_PAD)
        if self.from_entry.elapsed >= render_third_line_at:
            if prev_frame_elapsed < render_third_line_at:
                INTRO.play()
            gfx.blit(
                state.window,
                rich_text.render(
                    DT_SANS_64,
                    rich_text.rich_text("ALARM CLOCK APP")
                ),
                *bottom_area.pos_and_args(gfx.Align.MID, gfx.Align.MIN)
            )
        bottom_area = bottom_area.shift_edges(top=64)
        if self.from_entry.elapsed >= render_fourth_line_at:
            if prev_frame_elapsed < render_fourth_line_at:
                INTRO.play()
            gfx.blit(
                state.window,
                rich_text.render(
                    DT_SANS_32,
                    rich_text.rich_text("Press Z to continue", gfx.GRAY127)
                ),
                *bottom_area.pos_and_args(gfx.Align.MID, gfx.Align.MIN)
            )
        if state.input.as_key_set() == KeySet.CONFIRM:
            SELECT.play()
            state.screen = MAIN_MENU


def draw_top_text_bar_get_below_rect(
    surface: pygame.Surface,
    top_text: str,
    /
) -> gfx.Rect:
    result: gfx.Rect = gfx.Rect(0, 0, *surface.size) \
        .shift_edges(top=gfx.UI_PAD, bottom=-gfx.UI_PAD)
    gfx.blit(
        surface,
        rich_text.render(
            DT_SANS_32,
            rich_text.rich_text(top_text), gfx.Align.MID
        ),
        *result.pos_and_args(gfx.Align.MID, gfx.Align.MIN)
    )
    result = result.shift_edges(top=32 + gfx.UI_PAD)
    surface.fill(gfx.WHITE, result.only(top=5))
    return result.shift_edges(top=5 + gfx.UI_PAD)


@dataclasses.dataclass(frozen=True, slots=True)
class SelectScreen(Generic[_T_co]):
    """Paginated selection screen. Requires at least one option to select.
Supports being used even if not the actual screen by using the
`render_and_capture_input` method."""
    MAX_OPTIONS: ClassVar[int] = 10
    title: str
    options: tuple[tuple[str, _T_co], ...]
    index: int = 0

    def __post_init__(self, /) -> None:
        if self.index not in range(len(self.options)):
            raise IndexError

    @property
    def pages(self, /) -> int:
        return (len(self.options) - 1) // SelectScreen.MAX_OPTIONS + 1

    def moved_up(self, /) -> SelectScreen:
        return copy.replace(self, index=max(self.index - 1, 0))

    def moved_down(self, /) -> SelectScreen:
        return copy.replace(
            self,
            index=min(self.index + 1, len(self.options) - 1)
        )

    @final
    class Action(enum.Enum):
        MOVE_UP = enum.auto()
        MOVE_DOWN = enum.auto()
        MOVE_TO_PARENT = enum.auto()

    MOVE_UP: ClassVar = Action.MOVE_UP
    MOVE_DOWN: ClassVar = Action.MOVE_DOWN
    MOVE_TO_PARENT: ClassVar = Action.MOVE_TO_PARENT

    @final
    @dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
    class Selection(Generic[_U_co]):
        index: int
        value: _U_co  # type: ignore

    def render_and_capture_input(
            self,
            state: State,
            /
    ) -> "SelectScreen.Action | SelectScreen.Selection[_T_co] | None":
        title: str
        indexed_names: Iterable[tuple[int | None, str]]
        if self.pages == 1:
            title = self.title
            indexed_names = \
                ((idx, name) for idx, (name, _) in enumerate(self.options))
        else:
            page_0idx: int = self.index // SelectScreen.MAX_OPTIONS
            start_idx: int = page_0idx * SelectScreen.MAX_OPTIONS
            end_idx: int = start_idx + SelectScreen.MAX_OPTIONS
            title = f"{self.title} (Page {page_0idx + 1}/{self.pages})"
            indexed_names = (
                [(
                    None,
                    f"Page {page_0idx}/{self.pages}" if page_0idx else ""
                )]
                + [
                    (idx, self.options[idx][0])
                    for idx in range(len(self.options))[start_idx:end_idx]
                ]
                + [(
                    None,
                    f"Page {page_0idx + 2}/{self.pages}"
                    if page_0idx != self.pages - 1
                    else ""
                )]
            )
        draw_in: gfx.Rect = \
            draw_top_text_bar_get_below_rect(state.window, title)
        gfx.blit(
            state.window,
            rich_text.render(
                DT_SANS_32,
                rich_text.join(
                    rich_text.rich_text("\n"),
                    (
                        rich_text.button_text(name, idx == self.index)
                        for idx, name in indexed_names
                    )
                ),
                gfx.Align.MID
            ),
            *draw_in.pos_and_args(gfx.Align.MID, gfx.Align.MID)
        )
        match state.input.as_key_set():
            case KeySet.UP:
                if self.index:
                    SQUEAK.play()
                    return SelectScreen.MOVE_UP
                return None
            case KeySet.DOWN:
                if self.index != len(self.options) - 1:
                    SQUEAK.play()
                    return SelectScreen.MOVE_DOWN
                return None
            case KeySet.CONFIRM:
                SELECT.play()
                return SelectScreen.Selection(
                    index=self.index,
                    value=self.options[self.index][1]
                )
            case KeySet.CANCEL:
                return SelectScreen.MOVE_TO_PARENT
            case KeySet() | None:
                return None

    def __call__(
            self: SelectScreen[Callable[[State], Screen]],
            state: State,
            /
    ) -> None:
        match self.render_and_capture_input(state):
            case SelectScreen.MOVE_UP:
                state.screen = self.moved_up()
            case SelectScreen.MOVE_DOWN:
                state.screen = self.moved_down()
            case SelectScreen.MOVE_TO_PARENT:
                state.move_to_parent_screen()
            case SelectScreen.Selection(value=screen_maker):
                state.move_to_child_screen(screen_maker(state))
            case None:
                pass


@final
@dataclasses.dataclass(frozen=True, slots=True)
class ShowTopTextBarCenterText(Screen):
    top_text: str
    center_text: rich_text.RichText

    @override
    def __call__(self, state: State, /) -> None:
        draw_in: gfx.Rect = \
            draw_top_text_bar_get_below_rect(state.window, self.top_text)
        gfx.blit(
            state.window,
            rich_text.render(DT_SANS_32, self.center_text, gfx.Align.MID),
            *draw_in.pos_and_args(gfx.Align.MID, gfx.Align.MID)
        )
        if state.input.as_key_set() == KeySet.CANCEL:
            state.move_to_parent_screen()


@final
@dataclasses.dataclass(frozen=True, slots=True)
class YesNoScreen(Screen):
    top_text: str
    above_buttons: rich_text.RichText
    # Buttons: Yes No
    on_yes_button: bool
    on_yes: Callable[[], None]

    @override
    def __call__(self, state: State, /) -> None:
        draw_in: gfx.Rect = \
            draw_top_text_bar_get_below_rect(state.window, self.top_text)
        gfx.blit(
            state.window,
            rich_text.render(
                DT_SANS_32,
                tuple(self.above_buttons)
                + rich_text.button_text("\nYes", self.on_yes_button)
                + rich_text.rich_text(" ")
                + rich_text.button_text("No", not self.on_yes_button),
                gfx.Align.MID
            ),
            *draw_in.pos_and_args(gfx.Align.MID, gfx.Align.MID)
        )
        match state.input.as_key_set():
            case KeySet.LEFT:
                if not self.on_yes_button:
                    SQUEAK.play()
                    state.screen = copy.replace(self, on_yes_button=True)
            case KeySet.RIGHT:
                if self.on_yes_button:
                    SQUEAK.play()
                    state.screen = copy.replace(self, on_yes_button=False)
            case KeySet.CONFIRM:
                SELECT.play()
                if self.on_yes_button:
                    self.on_yes()
                else:
                    state.move_to_parent_screen()
            case KeySet.CANCEL:
                state.move_to_parent_screen()
            case KeySet() | None:
                pass


@final
@dataclasses.dataclass(frozen=True, slots=True)
class ReturnArg(Generic[_T_co]):
    arg: _T_co  # type: ignore

    def __call__(self, /, *_: object, **__: object) -> _T_co:
        return self.arg


@final
@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class StringEditor(Screen):
    """Interface for creating a printable ASCII value similar to Undertale's
"Name the fallen human." screen. Throws `IndexError` for out-of-bounds
positions. `try_change` must return whether a string was successfully able to
be changed, and the user cannot leave this screen until the string can
successfully be changed."""
    MODE_TO_LAYOUT: ClassVar = frozendict[str, tuple[tuple[str, ...], ...]]({
        "LETTER": (
            tuple("BACKSPACE A B C D E F G H I J K L M".split(" ")),
            tuple("SPACE N O P Q R S T U V W X Y Z".split(" ")),
            tuple("LETTER a b c d e f g h i j k l m".split(" ")),
            tuple("NUMBER n o p q r s t u v w x y z".split(" ")),
            ("SYMBOL",)
        ),
        "NUMBER": (
            tuple("BACKSPACE 0 1 2 3 4 5 6 7 8 9".split(" ")),
            # To make all layouts the same width
            ("SPACE                          ",),
            ("LETTER",),
            ("NUMBER",),
            ("SYMBOL",)
        ),
        "SYMBOL": (
            tuple("BACKSPACE ! \" # $ % & ' ( ) * + , -".split(" ")),
            tuple("SPACE . / : ; < = > ? @ [ \\ ] ^".split(" ")),
            tuple("LETTER _ ` { | } ~".split(" ")),
            ("NUMBER",),
            ("SYMBOL",)
        )
    })
    OFFSETS: ClassVar[tuple[int, ...]] = (0, 4, 3, 3, 3)
    BACKSPACE_POS: ClassVar[tuple[int, int]] = (0, 0)
    SPACE_POS: ClassVar[tuple[int, int]] = (0, 1)
    LETTER_POS: ClassVar[tuple[int, int]] = (0, 2)
    NUMBER_POS: ClassVar[tuple[int, int]] = (0, 3)
    SYMBOL_POS: ClassVar[tuple[int, int]] = (0, 4)
    MAX_DRAWN_WIDTH: ClassVar[int] = 35
    top_text: str
    string: str
    maxlen: int | None
    try_change: Callable[[str], bool]
    on_exit: Callable[[], None] = ReturnArg(None)
    mode: Literal["LETTER", "NUMBER", "SYMBOL"] = "LETTER"
    x_pos: int = 0
    y_pos: int = 0

    def __post_init__(self, /) -> None:
        for char in self.string:
            if not "\x20" <= char <= "\x7E":
                raise ValueError
        if self.maxlen is not None:
            if self.maxlen < 0:
                raise ValueError
            if len(self.string) > self.maxlen:
                raise ValueError
        if self.x_pos < 0 or self.y_pos < 0:
            raise IndexError
        # Ran for the IndexError if it is out-of-bounds
        StringEditor.MODE_TO_LAYOUT[self.mode][self.y_pos][self.x_pos]

    @override
    def __call__(self, state: State, /) -> None:
        draw_in: gfx.Rect = \
            draw_top_text_bar_get_below_rect(state.window, self.top_text)
        layout = StringEditor.MODE_TO_LAYOUT[self.mode]
        x_pos: int = self.x_pos
        y_pos: int = self.y_pos
        layout_text: rich_text.RichText = rich_text.join(
            rich_text.rich_text("\n"),
            (
                itertools.chain(
                    rich_text.rich_text(" " * StringEditor.OFFSETS[y_idx]),
                    rich_text.join(
                        rich_text.rich_text(" "),
                        (
                            rich_text.button_text(
                                char, (x_idx, y_idx) == (x_pos, y_pos)
                            )
                            for x_idx, char in enumerate(row)
                        )
                    )
                )
                for y_idx, row in enumerate(layout)
            )
        )
        string: str = self.string
        abbreviated: str = string
        if len(abbreviated) > self.MAX_DRAWN_WIDTH:
            abbreviated = "..." + abbreviated[3 - self.MAX_DRAWN_WIDTH:]
        gfx.blit(
            state.window,
            rich_text.render(
                DT_MONO_16X32,
                rich_text.rich_text(abbreviated + "\n\n") + tuple(layout_text),
                gfx.Align.MIN
            ),
            *draw_in.pos_and_args(gfx.Align.MID, gfx.Align.MID)
        )
        changed: str
        match (x_pos, y_pos), state.input.as_key_set():
            case _, KeySet.UP | KeySet.DOWN | KeySet.LEFT | KeySet.RIGHT as \
                    dir:
                new_x: int
                new_y: int
                match dir:
                    case KeySet.UP:
                        new_x = x_pos
                        new_y = y_pos - 1
                    case KeySet.DOWN:
                        new_x = x_pos
                        new_y = y_pos + 1
                    case KeySet.LEFT:
                        new_x = x_pos - 1
                        new_y = y_pos
                    case KeySet.RIGHT:
                        new_x = x_pos + 1
                        new_y = y_pos
                try:
                    state.screen = copy.replace(self, x_pos=new_x, y_pos=new_y)
                    SQUEAK.play()
                except IndexError:
                    pass
            case StringEditor.BACKSPACE_POS, KeySet.CONFIRM:
                if self.string:
                    SELECT.play()
                    changed = string[:-1]
                    self.try_change(changed)
                    state.screen = copy.replace(self, string=changed)
            case StringEditor.SPACE_POS, KeySet.CONFIRM:
                if self.maxlen is None or len(string) < self.maxlen:
                    SELECT.play()
                    changed = string + " "
                    self.try_change(changed)
                    state.screen = copy.replace(self, string=changed)
            case StringEditor.LETTER_POS, KeySet.CONFIRM:
                SELECT.play()
                state.screen = copy.replace(self, mode="LETTER")
            case StringEditor.NUMBER_POS, KeySet.CONFIRM:
                SELECT.play()
                state.screen = copy.replace(self, mode="NUMBER")
            case StringEditor.SYMBOL_POS, KeySet.CONFIRM:
                SELECT.play()
                state.screen = copy.replace(self, mode="SYMBOL")
            case _, KeySet.CONFIRM:
                if self.maxlen is None or len(string) < self.maxlen:
                    SELECT.play()
                    changed = string + layout[y_pos][x_pos]
                    self.try_change(changed)
                    state.screen = copy.replace(self, string=changed)
            case _, KeySet.CANCEL:
                if self.try_change(self.string):
                    self.on_exit()
                    state.move_to_parent_screen()
            case _, None:
                pass


@final
@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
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
    @typed_cache.cache
    def from_name(name: str, /) -> Face:
        path: pathlib.Path = ASSETS / "faces" / name
        images = list[pygame.Surface]()
        for imageno in range(len(os.listdir(path)) - 1):
            images.append(pygame.transform.scale_by(
                gfx.get_image(path / f"{imageno}.png"),
                2
            ))
        info_path: pathlib.Path = path / "info.json"
        try:
            info: Json = strict_json.load_from_filename(info_path)
        except strict_json.JSONDecodeError:
            errors.invalid_internal_path(info_path)
        if not isinstance(info, Mapping):
            errors.invalid_internal_path(info_path)
        if not info.keys() <= {"x_pos", "y_pos", "of_toriel", "ribbon_pos"}:
            errors.invalid_internal_path(info_path)
        if not isinstance(x_pos := info["x_pos"], JsonNumber):
            errors.invalid_internal_path(info_path)
        if (x_pos_int := x_pos.as_int()) is None:
            errors.invalid_internal_path(info_path)
        if not isinstance(y_pos := info["y_pos"], JsonNumber):
            errors.invalid_internal_path(info_path)
        if (y_pos_int := y_pos.as_int()) is None:
            errors.invalid_internal_path(info_path)
        if not isinstance(of_toriel := info.get("of_toriel", False), bool):
            errors.invalid_internal_path(info_path)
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
                    errors.invalid_internal_path(info_path)
            ribbon_pos_list = list[tuple[int, int]]()
            for pos in ribbon_pos_json_val:
                match pos:
                    case (JsonNumber() as ribbon_x, JsonNumber() as ribbon_y):
                        pass
                    case _:
                        errors.invalid_internal_path(info_path)
                if (ribbon_x_int := ribbon_x.as_int()) is None:
                    errors.invalid_internal_path(info_path)
                if (ribbon_y_int := ribbon_y.as_int()) is None:
                    errors.invalid_internal_path(info_path)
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
    font: rich_text.TextboxFont
    # (standard chars, (line, exclusive end pos))...
    chars_to_pos: tuple[tuple[int, tuple[int, int]], ...]
    lines: tuple[rich_text.RichTextTup, ...]
    align_asterisk_lines: bool
    # He progresses in blocks rather than one time unit at a time
    of_mettaton: bool
    # Can't use only one sound because Mettaton randomly chooses 1/9
    voice: tuple[pygame.Sound, ...]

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
            text: rich_text.RichText,
            font: rich_text.TextboxFont,
            align_asterisk_lines: bool,
            of_mettaton: bool,
            voice: tuple[pygame.Sound, ...],
    ) -> Textbox:
        lines = rich_text.rich_split(text, "\n")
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
            voice=voice,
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
        textbox_surface: pygame.Surface = rich_text.empty_textbox_texture()
        max_lineno, end_pos = self.chars_to_pos[self.char_index_for(chars)][1]
        x_textoff: int = rich_text.TEXTBOX_X_TEXTOFF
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
                x_textoff += rich_text.FACE_X_OFF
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
            textbox_surface.blits(
                gfx.offset(
                    rich_text.render_as_chars(
                        self.font.font,
                        line,
                        wave_time=(
                            wave_time
                            + (
                                lineno
                                * rich_text.TEXTBOX_LINE_HEIGHT
                                * rich_text.TEXTBOX_WAVE_ANGLE_RAD_PER_PX
                                / math.tau
                                * rich_text.TEXTBOX_WAVE_PERIOD
                            )
                        )
                    )[1],
                    this_line_x_textoff,
                    self.font.y_textoff
                    + lineno * rich_text.TEXTBOX_LINE_HEIGHT
                )
            )
        return textbox_surface


def rich_text_from_json(data: Json, /) -> rich_text.RichTextTup:
    if not isinstance(data, tuple):
        raise ValueError
    result = list[rich_text.RichTextChar]()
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
        color: gfx.OpaqueColor = gfx.Color.from_hex(color_str)
        pos: rich_text.RichTextPos
        match segment.get("pos", "still"):
            case "still":
                pos = rich_text.RichTextPos.STILL
            case "wave":
                pos = rich_text.RichTextPos.WAVE
            case "shake":
                pos = rich_text.RichTextPos.SHAKE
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
            result.append(rich_text.RichTextChar.make(
                char=char,
                color=color,
                pos=pos,
                wait=wait_int
            ))
    return tuple(result)


@typed_cache.cache
def textboxes_from(info: StrPath, /) -> tuple[Textbox, ...]:
    try:
        info_contents: Json = strict_json.load_from_filename(info)
    except strict_json.JSONDecodeError:
        errors.invalid_internal_path(info)
    if not (isinstance(info_contents, tuple) and info_contents):
        errors.invalid_internal_path(info)
    textboxes = list[Textbox]()
    for textbox_info in info_contents:
        if not isinstance(textbox_info, Mapping):
            errors.invalid_internal_path(info)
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
                "voices"
            }
        ):
            errors.invalid_internal_path(info)
        face: Face | None
        if "face" not in textbox_info:
            face = None
        elif not isinstance(face_name := textbox_info["face"], str):
            errors.invalid_internal_path(info)
        else:
            face = Face.from_name(face_name)
        if not isinstance(
            face_fixed := textbox_info.get("face_fixed", False),
            bool
        ):
            errors.invalid_internal_path(info)
        elif face_fixed:
            if face is None:
                errors.invalid_internal_path(info)
            face = face.fixed()
        if not isinstance(ribbon := textbox_info.get("ribbon", False), bool):
            errors.invalid_internal_path(info)
        try:
            text: rich_text.RichTextTup = \
                rich_text_from_json(textbox_info["text"])
        except ValueError:
            errors.invalid_internal_path(info)
        if not isinstance(
            align_asterisk_lines
            := textbox_info.get("align_asterisk_lines", False),
            bool
        ):
            errors.invalid_internal_path(info)
        if not isinstance(
            of_mettaton := textbox_info.get("of_mettaton", False),
            bool
        ):
            errors.invalid_internal_path(info)
        if not isinstance(
            font_name := textbox_info.get("font", "Determination Mono"),
            str
        ):
            errors.invalid_internal_path(info)
        if (font := NAMES_TO_FONTS.get(font_name)) is None:
            errors.invalid_internal_path(info)
        voice: tuple[pygame.Sound, ...]
        if "voices" not in textbox_info:
            voice = ()
        elif not isinstance(sounds_name := textbox_info["voices"], str):
            errors.invalid_internal_path(info)
        else:
            voice_path: pathlib.Path = ASSETS / "voices" / sounds_name
            voice = tuple(
                sounds.get_sound(voice_path / filename)
                for filename in os.listdir(voice_path)
            )
        textboxes.append(Textbox.from_text(
            face=face,
            ribbon=ribbon,
            text=text,
            align_asterisk_lines=align_asterisk_lines,
            of_mettaton=of_mettaton,
            font=font,
            voice=voice,
        ))
    return tuple(textboxes)


@final
class DialogueScreen(Screen):
    """Screen displaying a list of textboxes. """
    __slots__ = (
        "_title",
        "_textboxes",
        "_curr_textbox_idx",
        "_from_entry",
        "_from_textbox",
        "_skipped_to_end"
    )
    _title: str
    _textboxes: tuple[Textbox, ...]
    _curr_textbox_idx: int
    _from_entry: ImmutableStopwatch
    _from_textbox: Stopwatch
    _skipped_to_end: bool

    def __init__(
            self,
            title: str,
            info: StrPath,
            state: State,
            /
    ) -> None:
        if not (textboxes := textboxes_from(info)):
            raise ValueError("At least one textbox required")
        self._title = title
        self._textboxes = textboxes
        self._curr_textbox_idx = 0
        self._from_entry = ImmutableStopwatch.started_now(GetCurrFrame(state))
        self._from_textbox = Stopwatch.started_now(GetCurrFrame(state))
        self._skipped_to_end = False

    @property
    def curr_textbox(self, /) -> Textbox:
        return self._textboxes[self._curr_textbox_idx]

    def chars_since_last_action(self, at: TimePoint, /) -> int:
        if self._skipped_to_end:
            return self.curr_textbox.max_chars
        result: int = \
            (at - self._from_textbox.started_at) // rich_text.TIME_PER_CHAR
        if self.curr_textbox.of_mettaton:
            result = result // 4 * 6
        return result

    @override
    def __call__(self, state: State, /) -> None:
        draw_in: gfx.Rect = \
            draw_top_text_bar_get_below_rect(state.window, self._title)
        exit_progress: float = min(
            state.input.key_set_held_for(KeySet.CANCEL)
            / dt.timedelta(seconds=3),
            1
        )
        if (
            self._from_entry.elapsed <= dt.timedelta(seconds=5)
            or KeySet.CANCEL in state.input.one_of_held_for
        ):
            hold_x_arr: Surfarray = gfx.to_surfarray(rich_text.render(
                DT_MONO_16X32,
                rich_text.rich_text(
                    "Hold X or SHIFT for 3 seconds to exit",
                    gfx.GRAY127
                    if KeySet.CANCEL not in state.input.one_of_held_for
                    else gfx.WHITE
                )
            ))
            max_x_invert: int = round(exit_progress * hold_x_arr.shape[0])
            hold_x_arr[:max_x_invert, :, :3] = \
                255 - hold_x_arr[:max_x_invert, :, :3]
            hold_x_arr[:max_x_invert, :, 3] = 255
            gfx.blit(
                state.window,
                gfx.from_surfarray(hold_x_arr),
                *draw_in.shift_in(gfx.UI_PAD)
                .pos_and_args(gfx.Align.MIN, gfx.Align.MIN)
            )
        textbox: Textbox = self.curr_textbox
        chars: int = self.chars_since_last_action(state.curr_frame)
        prev_chars: int = self.chars_since_last_action(state.prev_frame)
        index_changed: bool = (
            textbox.char_index_for(chars) != textbox.char_index_for(prev_chars)
        )
        gfx.blit(
            state.window,
            textbox.surface(
                chars=chars,
                wave_time=self._from_textbox.elapsed
            ),
            *draw_in.shift_in(rich_text.TEXTBOX_PAD)
            .pos_and_args(gfx.Align.MID, gfx.Align.MAX)
        )
        if index_changed and (voice := textbox.voice):
            random.choice(voice).play()
        if exit_progress >= 1:
            state.move_to_parent_screen()
        match state.input.as_key_set():
            case KeySet.CONFIRM:
                if chars >= textbox.max_chars:
                    if self._curr_textbox_idx != len(self._textboxes) - 1:
                        self._curr_textbox_idx += 1
                        self._from_textbox.elapsed = dt.timedelta()
                        self._skipped_to_end = False
                    else:
                        state.move_to_parent_screen()
            case KeySet.CANCEL:
                self._skipped_to_end = True
            case _:
                pass


def _all_dialogues() -> tuple[Callable[[State], Screen], ...]:
    result = list[Callable[["State"], Screen]]()
    for _, cat_info in DIALOGUE_INFO:
        for name, path in cat_info:
            result.append(functools.partial(DialogueScreen, name, path))
    return tuple(result)


ALL_DIALOGUES = _all_dialogues()


@final
@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class WentOff(Screen):
    from_entry: ImmutableStopwatch
    background: pygame.Surface

    @override
    def __call__(self, state: State, /) -> None:
        state.window.blit(self.background)
        draw_in: gfx.Rect = draw_top_text_bar_get_below_rect(
            state.window,
            "The following went off (press X to dismiss all):"
        )
        gfx.blit(
            state.window,
            rich_text.render(
                DT_SANS_32,
                rich_text.join(
                    rich_text.rich_text("\n"),
                    map(rich_text.rich_text, state.went_off)
                ),
                gfx.Align.MID
            ),
            *draw_in.pos_and_args(gfx.Align.MID, gfx.Align.MID)
        )
        if state.input.as_key_set() == KeySet.CANCEL:
            state.stop_alarms()
            state.move_to_parent_screen()
        if self.from_entry.elapsed >= dt.timedelta(seconds=10):
            state.stop_alarms()
            state.screen = random.choice(ALL_DIALOGUES)(state)


class AlarmInterface(Protocol):
    __slots__ = ()

    @abc.abstractmethod
    def go_off_between(
        self,
        from_excl: dt.datetime,
        to_incl: dt.datetime,
        /
    ) -> bool:
        """May assume that both `from_excl` and `to_incl` are aware. Returns
whether there is at least one time the alarm should have gone off `t` such that
`from_excl < t <= to_incl`."""
        raise NotImplementedError

    @abc.abstractmethod
    def to_json(self, /) -> EncodeInput:
        raise NotImplementedError


@final
@dataclasses.dataclass(frozen=True, slots=True)
class OneTimeAlarm(AlarmInterface):
    """Alarm that goes off once, at a `datetime.datetime` with `second=0` and
`microsecond=0` and `tzinfo=datetime.UTC`. Current schema (everything must be
backwards compatible, but loading configurations with past versions is not
guaranteed):

JSON object with only these keys:
* `"type": "one_time"`
* `"at"`
    * Must be an ISO 8601 datetime of the form `"yyyy-mm-ddThh:mmZ"` """
    AT: ClassVar = re.compile(
        r"[0-9]{4}\-[01][0-9]\-[0-3][0-9]T[012][0-9]:[0-5][0-9]Z"
    )
    at: dt.datetime

    def __post_init__(self, /) -> None:
        match self.at:
            case dt.datetime(second=0, microsecond=0, tzinfo=dt.UTC):
                pass
            case _:
                raise ValueError

    def display_local_time(self, /) -> dt.time:
        """Returns a `datetime.time` with `second=0` and `microsecond=0` and
`tzinfo=None`."""
        return self.at.astimezone().time().replace(second=0, microsecond=0)

    @staticmethod
    def at_local_time_after_now(
            now: dt.datetime,
            at: dt.time,
            /
    ) -> OneTimeAlarm:
        """`now` must be aware, "local time" is its `tzinfo`, and `at` must
have `second=0` and `microsecond=0` and `tzinfo=None`."""
        match now:
            case dt.datetime(tzinfo=None):
                raise ValueError
            case dt.datetime(
                hour=hour,
                minute=minute,
                second=second,
                microsecond=microsecond
            ):
                now_day_offset = dt.timedelta(
                    hours=hour,
                    minutes=minute,
                    seconds=second,
                    microseconds=microsecond
                )
        match at:
            case dt.time(
                hour=hour,
                minute=minute,
                second=0,
                microsecond=0,
                tzinfo=None
            ):
                at_day_offset = dt.timedelta(hours=hour, minutes=minute)
            case _:
                raise ValueError
        result_at: dt.datetime = (
            now.astimezone(dt.UTC)
            - now_day_offset
            + at_day_offset
        ).replace(second=0, microsecond=0)
        while result_at > now:
            result_at -= dt.timedelta(days=1)
        while result_at <= now:
            result_at += dt.timedelta(days=1)
        return OneTimeAlarm(result_at)

    @override
    def go_off_between(
            self,
            from_excl: dt.datetime,
            to_incl: dt.datetime,
            /
    ) -> bool:
        if from_excl.tzinfo is None or to_incl.tzinfo is None:
            raise ValueError
        return from_excl < self.at <= to_incl

    @staticmethod
    def from_json(alarm: Json, /) -> OneTimeAlarm:
        if not isinstance(alarm, Mapping):
            raise ValueError
        if not alarm.keys() == {"type", "at"}:  # type: ignore
            raise ValueError
        if alarm["type"] != "one_time":
            raise ValueError
        if not isinstance(at_str := alarm["at"], str):
            raise ValueError
        if not OneTimeAlarm.AT.fullmatch(at_str):
            raise ValueError
        return OneTimeAlarm(dt.datetime.fromisoformat(at_str))

    @override
    def to_json(self, /) -> EncodeInput:
        return {
            "type": "one_time",
            "at": (
                self.at.replace(tzinfo=None)
                .isoformat(timespec=Timespec.MINUTES)
                + "Z"
            )
        }


@final
@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class WeeklyAlarm(AlarmInterface):
    """Alarm that goes off at a given `datetime.time` with `second=0` and
`microsecond=0` and `tzinfo=None`, as determined by ignoring timezone
information. Current schema (everything must be backwards compatible,
but loading configurations with past versions is not guaranteed):

JSON object with only these keys:
* `"type": "weekly"`
* `"at"`
    * Must be an ISO 8601 time of the form `"Thh:mm"`
* `"only_on"` (optional, default `[1, 2, 3, 4, 5, 6, 7]`)
    * Must be a nonempty JSON array containing integers 1-7"""
    AT: ClassVar = re.compile(r"T[012][0-9]:[0-5][0-9]")
    at: dt.time
    only_on: frozenset[IsoWeekday]

    def __post_init__(self, /) -> None:
        match self.at:
            case dt.time(second=0, microsecond=0, tzinfo=None):
                pass
            case _:
                raise ValueError
        if not self.only_on:
            raise ValueError

    @override
    def go_off_between(
            self,
            from_excl: dt.datetime,
            to_incl: dt.datetime,
            /
    ) -> bool:
        if from_excl.tzinfo is None or to_incl.tzinfo is None:
            raise ValueError
        from_excl = from_excl.replace(tzinfo=None)
        to_incl = to_incl.replace(tzinfo=None)
        if from_excl >= to_incl:
            return False
        after_from: dt.datetime = dt.datetime.combine(from_excl, self.at)
        not_after_to: dt.datetime = dt.datetime.combine(to_incl, self.at)
        if after_from <= from_excl:
            after_from += dt.timedelta(days=1)
        if not_after_to > to_incl:
            not_after_to -= dt.timedelta(days=1)
        while after_from.isoweekday() not in self.only_on:
            after_from += dt.timedelta(days=1)
        while not_after_to.isoweekday() not in self.only_on:
            not_after_to -= dt.timedelta(days=1)
        return after_from <= not_after_to

    @staticmethod
    def from_json(alarm: Json, /) -> WeeklyAlarm:
        if not isinstance(alarm, Mapping):
            raise ValueError
        if not (
            {"type", "at"}
            <= alarm.keys()
            <= {"type", "at", "only_on"}
        ):
            raise ValueError
        if alarm["type"] != "weekly":
            raise ValueError
        if not isinstance(at_str := alarm["at"], str):
            raise ValueError
        if not WeeklyAlarm.AT.fullmatch(at_str):
            raise ValueError
        at: dt.time = dt.time.fromisoformat(at_str)
        only_on: set[IsoWeekday]
        if "only_on" not in alarm:
            only_on = set(IsoWeekday)
        elif not isinstance(only_on_tuple := alarm["only_on"], tuple):
            raise ValueError
        elif not only_on_tuple:
            raise ValueError
        else:
            only_on = set()
            for iso_weekday_json in only_on_tuple:
                if not isinstance(iso_weekday_json, JsonNumber):
                    raise ValueError
                match iso_weekday_json.as_int():
                    case 1 | 2 | 3 | 4 | 5 | 6 | 7 as weekday:
                        only_on.add(IsoWeekday(weekday))
                    case _:
                        raise ValueError
        return WeeklyAlarm(at=at, only_on=frozenset(only_on))

    @override
    def to_json(self, /) -> EncodeInput:
        return {
            "type": "weekly",
            "at": "T" + self.at.isoformat(timespec=Timespec.MINUTES),
            "only_on": sorted(self.only_on)
        }


type Alarm = OneTimeAlarm | WeeklyAlarm


def alarm_from_json(alarm: Json, /) -> Alarm:
    """Current schema (everything must be backwards compatible, but loading
configurations with past versions is not guaranteed):

JSON object that is either a `OneTimeAlarm` or a `WeeklyAlarm`"""
    if not isinstance(alarm, Mapping):
        raise ValueError
    if not alarm.keys() >= {"type"}:
        raise ValueError
    match alarm["type"]:
        case "one_time":
            return OneTimeAlarm.from_json(alarm)
        case "weekly":
            return WeeklyAlarm.from_json(alarm)
        case _:
            raise ValueError


@final
class AlarmInfo:
    """Current schema (everything must be backwards compatible,
but loading configurations with past versions is not guaranteed):

JSON object with only these keys:
* `"name"`
    * Must be a printable ASCII string of length 1-20
* `"alarm"`
    * Valid alarm that can be passed to `alarm_from_json`
* `"active"` (optional, default `true`)
    * Must be a JSON boolean"""
    __slots__ = ("_name", "_alarm", "_active")

    MAX_NAME_LEN: ClassVar[int] = 20
    _name: str
    _alarm: Alarm
    _active: bool

    def __init__(
            self,
            /,
            *,
            name: str,
            alarm: Alarm,
            active: bool = True
    ) -> None:
        if not 1 <= len(name) <= AlarmInfo.MAX_NAME_LEN:
            raise ValueError
        for char in name:
            if not "\x20" <= char <= "\x7E":
                raise ValueError
        self._name = name
        self._alarm = alarm
        self._active = active

    @property
    def name(self, /) -> str:
        return self._name

    @name.setter
    def name(self, set_to: str, /) -> None:
        if not self.try_change_name(set_to):
            raise ValueError

    @property
    def alarm(self, /) -> Alarm:
        return self._alarm

    @alarm.setter
    def alarm(self, set_to: Alarm, /) -> None:
        self._alarm = set_to

    @property
    def active(self, /) -> bool:
        return self._active

    @active.setter
    def active(self, set_to: bool, /) -> None:
        self._active = set_to

    def try_change_name(self, new_name: str, /) -> bool:
        if not 1 <= len(new_name) <= AlarmInfo.MAX_NAME_LEN:
            return False
        for char in new_name:
            if not "\x20" <= char <= "\x7E":
                return False
        self._name = new_name
        return True

    @staticmethod
    def from_json(info: Json, /) -> AlarmInfo:
        if not isinstance(info, Mapping):
            raise ValueError
        if not (
            {"name", "alarm"}
            <= info.keys()
            <= {"name", "alarm", "active"}
        ):
            raise ValueError
        if not isinstance(name := info["name"], str):
            raise ValueError
        elif not 1 <= len(name) <= AlarmInfo.MAX_NAME_LEN:
            raise ValueError
        for char in name:
            if not "\x20" <= char <= "\x7E":
                raise ValueError
        alarm: Alarm = alarm_from_json(info["alarm"])
        if not isinstance(active := info.get("active", True), bool):
            raise ValueError
        return AlarmInfo(name=name, alarm=alarm, active=active)

    def to_json(self, /) -> EncodeInput:
        return {
            "name": self.name,
            "alarm": self.alarm.to_json(),
            "active": self.active
        }


@final
@dataclasses.dataclass(slots=True, kw_only=True)
class Settings:
    """Current schema (everything must be backwards compatible, but loading
configurations with past versions is not guaranteed):

`alarmclock_settings.json` must be a JSON object with only these keys:
* `"use_12_hour_time"` (optional, default `false`)
    * Must be a JSON boolean
* `"alarms"` (optional, default `[]`)
    * Must be a JSON array of valid alarm information objects that can be
passed to `AlarmInfo.from_json`"""
    use_12_hour_time: bool
    alarms: list[AlarmInfo]

    @staticmethod
    def default() -> Settings:
        return Settings.from_json(frozendict())

    @staticmethod
    def from_json(settings: Json, /) -> Settings:
        if not isinstance(settings, Mapping):
            raise ValueError
        if not settings.keys() <= {"use_12_hour_time", "alarms"}:
            raise ValueError
        if not isinstance(
            use_12_hour_time := settings.get("use_12_hour_time", False),
            bool
        ):
            raise ValueError
        if not isinstance(alarms_tuple := settings.get("alarms", ()), tuple):
            raise ValueError
        alarms = list[AlarmInfo]()
        for alarm in alarms_tuple:
            alarms.append(AlarmInfo.from_json(alarm))
        return Settings(
            use_12_hour_time=use_12_hour_time,
            alarms=alarms
        )

    def to_json(self, /) -> EncodeInput:
        return {
            "use_12_hour_time": self.use_12_hour_time,
            "alarms": [alarm.to_json() for alarm in self.alarms]
        }

    def time_string(
            self,
            t: dt.time,
            /,
            timespec: Timespec = Timespec.AUTO
    ) -> str:
        """Time string respecting the value of `use_12_hour_time` by using that
to switch between `twelve_hour_time` and `datetime.time.isoformat`."""
        if self.use_12_hour_time:
            return twelve_hour_time(t, timespec)
        else:
            return t.isoformat(timespec)


@final
@dataclasses.dataclass(frozen=True, slots=True)
class GetCurrFrame:
    """Compares equal if states are identical, making it a good instance or
nested member for various purposes."""
    state: State

    def __call__(self, /) -> TimePoint:
        return self.state.curr_frame


@final
class FlashMode(enum.IntEnum):
    CANCEL = pygame.FLASH_CANCEL
    BRIEFLY = pygame.FLASH_BRIEFLY
    UNTIL_FOCUSED = pygame.FLASH_UNTIL_FOCUSED


@final
class MessageboxType(enum.StrEnum):
    INFO = "info"
    WARN = "warn"
    ERROR = "error"


@final
class State:
    __slots__ = (
        "_settings",
        "_from_invalid_settings",
        "_window_object",
        "_window_shown",
        "_screens",
        "_input",
        "_events",
        "_curr_frame",
        "_prev_frame",
        "_curr_frame_wall",
        "_prev_frame_wall",
        "_stopwatch",
        "_timer",
        "_went_off",
    )
    _settings: Settings
    _from_invalid_settings: bool
    _window_object: pygame.Window
    _window_shown: bool
    _screens: list[Screen]
    _input: Input
    _events: tuple[pygame.Event, ...]
    _curr_frame: TimePoint
    _prev_frame: TimePoint
    _curr_frame_wall: dt.datetime
    _prev_frame_wall: dt.datetime
    _stopwatch: Stopwatch
    _timer: Timer
    _went_off: list[str]

    def __init__(
            self,
            /,
            *,
            window_object: pygame.Window,
            window_shown: bool
    ) -> None:
        if window_object.size != gfx.DIMENSIONS:
            raise ValueError("Invalid window")
        window_object.hide()
        now: TimePoint = TimePoint.now()
        now_local_time: dt.datetime = dt.datetime.now().astimezone()
        try:
            self._settings = Settings.from_json(
                strict_json.load_from_filename(SETTINGS)
            )
            self._from_invalid_settings = False
        except FileNotFoundError:
            self._settings = Settings.default()
            self._from_invalid_settings = False
        except ValueError, OSError:
            pygame.display.message_box(
                title=f"{WINDOW_TITLE}: Invalid settings file",
                message=(
                    f"{SETTINGS!s} is not valid or is a folder, assuming "
                    "default app configuration"
                ),
                message_type="warn"
            )
            self._settings = Settings.default()
            self._from_invalid_settings = True
        self._window_object = window_object
        self._window_shown = window_shown
        self._screens = [TitleScreen(Stopwatch(GetCurrFrame(self)))]
        self._input = Input()
        self._events = ()
        self._curr_frame = now
        self._prev_frame = now
        self._curr_frame_wall = now_local_time
        self._prev_frame_wall = now_local_time
        self._stopwatch = Stopwatch(GetCurrFrame(self))
        self._timer = Timer(GetCurrFrame(self))
        self._went_off = []
        if window_shown:
            window_object.show()
        else:
            window_object.hide()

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
    def window_shown(self, /) -> bool:
        return self._window_shown

    def show_window(self, /) -> None:
        self._window_object.show()
        self._window_object.focus()
        if not self._window_shown:
            self._screens = [TitleScreen(Stopwatch(GetCurrFrame(self)))]
        self._window_shown = True

    def hide_window(self, /) -> None:
        if not self._window_shown:
            return
        self._window_object.hide()
        self._window_shown = False

    @property
    def window(self, /) -> pygame.Surface:
        return self._window_object.get_surface()

    @property
    def screen(self, /) -> Screen:
        return self._screens[-1]

    @screen.setter
    def screen(self, set_to: Screen, /) -> None:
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
    def curr_frame_wall(self, /) -> dt.datetime:
        """Aware, uses local time"""
        return self._curr_frame_wall

    @property
    def prev_frame_wall(self, /) -> dt.datetime:
        """Aware, uses local time"""
        return self._prev_frame_wall

    @property
    def stopwatch(self, /) -> Stopwatch:
        return self._stopwatch

    @property
    def timer(self, /) -> Timer:
        return self._timer

    @property
    def went_off(self, /) -> list[str]:
        return self._went_off

    @went_off.setter
    def went_off(self, set_to: list[str], /) -> None:
        self._went_off = set_to

    def flash_window(self, mode: FlashMode, /) -> None:
        try:
            self._window_object.flash(mode)
        except pygame.error:
            pass

    def hidden_window_message_box(
            self,
            /,
            *,
            title: str,
            message: str,
            message_type: MessageboxType,
            buttons: Iterable[str] = ("OK",),
            return_button: int = 0,
            escape_button: int | None = None,
    ) -> int:
        show_once_done: bool = self.window_shown
        self._window_object.hide()
        result: int = pygame.display.message_box(
            title=title,
            message=message,
            message_type=message_type.value,
            buttons=tuple(buttons),
            return_button=return_button,
            escape_button=escape_button,
        )
        if show_once_done:
            self._window_object.show()
        return result

    def switch_and_run_screen(self, screen: Screen, /) -> None:
        self.screen = screen
        self.screen(self)

    def stopwatch_started_now(self, /) -> ImmutableStopwatch:
        return ImmutableStopwatch.started_now(GetCurrFrame(self))

    def move_to_child_screen(self, to_add: Screen, /) -> None:
        self._screens.append(to_add)

    def move_to_parent_screen(self, /) -> None:
        if len(self._screens) > 1:
            self._screens.pop()

    def went_off_handler(self, /) -> None:
        if self.timer.running and self.timer.remaining <= dt.timedelta():
            self.went_off.append("Timer")
            self.timer.running = False
        for alarm in self.settings.alarms:
            if alarm.active and alarm.alarm.go_off_between(
                self.prev_frame_wall,
                self.curr_frame_wall
            ):
                self.went_off.append(alarm.name)
        if not self.went_off or isinstance(self.screen, WentOff):
            return
        self.show_window()
        self._screens = [MAIN_MENU]
        ALARM.stop()
        ALARM.play(loops=9)
        self.flash_window(FlashMode.BRIEFLY)
        background: Surfarray = gfx.to_surfarray(self.window)
        background >>= 2
        self.move_to_child_screen(WentOff(
            from_entry=ImmutableStopwatch.started_now(GetCurrFrame(self)),
            background=gfx.from_surfarray(background))
        )

    def exit_on_esc_handler(self, /) -> None:
        if Key.ESCAPE not in self.input.held_for:
            return
        exit_progress: float = min(
            self.input.key_held_for(Key.ESCAPE) / dt.timedelta(seconds=3),
            1
        )
        if exit_progress >= 1:
            self.soft_exit()
        (width_no_pad, height_no_pad), surfaces = rich_text.render_as_chars(
            DT_MONO_16X32,
            rich_text.rich_text("Quitting...")
        )
        hold_esc_padded: pygame.Surface = gfx.unicolor_surface(
            width_no_pad + 10,
            height_no_pad + 10,
            gfx.WHITE
        )
        hold_esc_padded.fill(
            gfx.BLACK,
            gfx.Rect(0, 0, *hold_esc_padded.size).shift_in(5)
        )
        hold_esc_padded.blits(gfx.offset(surfaces, 5, 5))
        hold_esc_padded_arr: Surfarray = gfx.to_surfarray(hold_esc_padded)
        max_x_invert: int = round(exit_progress * (width_no_pad + 10))
        hold_esc_padded_arr[:max_x_invert, :, :3] = \
            255 - hold_esc_padded_arr[:max_x_invert, :, :3]
        gfx.blit(
            self.window,
            gfx.from_surfarray(hold_esc_padded_arr),
            *gfx.SCREEN_RECT.pos_and_args(gfx.Align.MIN, gfx.Align.MIN)
        )

    def save_settings(self, /) -> None:
        raw_file = files.AtomicReplace(
            SETTINGS,
            prefix=SETTINGS_NAME + "-",
            suffix=".tmp"
        )
        with io.TextIOWrapper(
            io.BufferedWriter(raw_file),
            encoding="utf-8"
        ) as settings_file:
            strict_json.dump(self.settings.to_json(), settings_file)
            raw_file.replace = True

    def try_save_settings(self, /) -> None:
        if self.from_invalid_settings:
            return
        try:
            self.save_settings()
        except OSError:
            pass

    def ui_try_save_settings(self, /) -> None:
        self.hide_window()
        try_save: bool
        if not self.from_invalid_settings:
            try_save = True
        elif not self._window_shown:
            try_save = False
        else:
            try_save = pygame.display.message_box(
                title="Overwriting invalid settings file",
                message=(
                    "Do you want to overwrite the invalid configuration file "
                    f"at {SETTINGS!s}?"
                ),
                message_type="warn",
                buttons=("Yes", "No")
            ) == 0
        if try_save:
            try:
                self.save_settings()
            except OSError:
                errors.showerror_exit(
                    title="Failed to write settings file",
                    message="Failed to write settings file"
                )

    def stop_alarms(self, /) -> None:
        ALARM.stop()
        self.went_off.clear()

    def soft_exit(self, /) -> None:
        """Leaves the app still capable of listening to alarms and counting
down the timer."""
        self.ui_try_save_settings()
        if isinstance(self.screen, WentOff):
            self.stop_alarms()

    def event_loop(self, /) -> NoReturn:
        self._prev_frame = TimePoint.now()
        self._prev_frame_wall = dt.datetime.now().astimezone()
        self._curr_frame = TimePoint.now()
        self._curr_frame_wall = dt.datetime.now().astimezone()
        try:
            while True:
                started_now = \
                    ImmutableStopwatch.started_now(GetCurrFrame(self))
                self._events = tuple(pygame.event.get())
                held_for = dict(self.input.held_for)
                one_of_held_for = dict(self.input.one_of_held_for)
                for event in self.events:
                    if event.type == pygame.QUIT:
                        self.soft_exit()
                    elif event.type == pygame.KEYDOWN:
                        if event.key not in Key:
                            continue
                        key = Key(event.key)
                        held_for[key] = started_now
                    elif event.type == pygame.KEYUP:
                        if event.key not in Key:
                            continue
                        key = Key(event.key)
                        del held_for[key]
                    elif event.type == single_instance.SHOW_INSTANCE_EVENT:
                        self.show_window()
                for key_set in KeySet:
                    if key_set & held_for.keys():
                        if key_set not in one_of_held_for:
                            one_of_held_for[key_set] = started_now
                    else:
                        one_of_held_for.pop(key_set, None)
                self._input = Input(
                    held_for=frozendict(held_for),
                    one_of_held_for=frozendict(one_of_held_for)
                )
                self.window.fill(gfx.BLACK)
                if self._window_shown:
                    self.screen(self)
                    self.exit_on_esc_handler()
                self.went_off_handler()
                if self._window_shown:
                    self._window_object.flip()
                self._prev_frame = self.curr_frame
                self._prev_frame_wall = self.curr_frame_wall
                self._curr_frame = TimePoint.now()
                self._curr_frame_wall = dt.datetime.now().astimezone()
        finally:
            self.ui_try_save_settings()
            if isinstance(self.screen, WentOff):
                self.stop_alarms()


def dialogue_selector_screen() -> Screen:
    options = list[tuple[str, Callable[[State], Screen]]]()
    for cat_name, cat_info in DIALOGUE_INFO:
        cat_options = list[tuple[str, Callable[[State], Screen]]]()
        for name, path in cat_info:
            cat_options.append(
                (name, functools.partial(DialogueScreen, name, path))
            )
        options.append(
            (cat_name, ReturnArg(SelectScreen(cat_name, tuple(cat_options))))
        )
    return SelectScreen("Dialogues", tuple(options))


def clock_angle_for(value: float, /, *, total: int) -> float:
    return (0.25 - value % total / total) % 1 * math.tau


@final
class ClockScreen(enum.Enum):
    INSTANCE = enum.auto()

    def __call__(self, state: State, /) -> None:
        draw_in: gfx.Rect = \
            draw_top_text_bar_get_below_rect(state.window, "Clock")
        match state.curr_frame_wall.time():
            case dt.time(
                hour=hour,
                minute=minute,
                second=second,
                microsecond=microsecond
            ) as wall_time:
                pass
        middle_x, middle_y = draw_in.pos(gfx.Align.MID, gfx.Align.MID)
        pygame.draw.circle(
            state.window,
            gfx.GRAY63,
            draw_in.pos(gfx.Align.MID, gfx.Align.MID),
            200,
            10
        )
        for mark_count, start, thickness in (
            (12, 160, 10),
            (60, 180, 4)
        ):
            for mark in range(mark_count):
                angle: float = clock_angle_for(mark, total=mark_count)
                gfx.line_as_thin_rect(
                    state.window,
                    gfx.GRAY63,
                    (
                        middle_x + start * math.cos(angle),
                        middle_y - start * math.sin(angle)
                    ),
                    # Not 200 because it would poke beyond the circle
                    (
                        middle_x + 195 * math.cos(angle),
                        middle_y - 195 * math.sin(angle)
                    ),
                    thickness
                )
        total_seconds: float = second + microsecond / 1000000
        total_minutes: float = minute + total_seconds / 60
        total_hours: float = hour + total_minutes / 60
        for angle, length, thickness in (
            (clock_angle_for(total_hours, total=12), 80, 10),
            (clock_angle_for(total_minutes, total=60), 140, 6),
            (clock_angle_for(total_seconds, total=60), 180, 4)
        ):
            gfx.line_as_thin_rect(
                state.window,
                gfx.GRAY127,
                (middle_x, middle_y),
                (
                    middle_x + length * math.cos(angle),
                    middle_y - length * math.sin(angle)
                ),
                thickness
            )
        gfx.blit(
            state.window,
            rich_text.render(
                DT_MONO_32X64,
                rich_text.rich_text(
                    state.settings.time_string(wall_time, Timespec.SECONDS)
                ),
                gfx.Align.MID
            ),
            (middle_x, middle_y),
            (gfx.Align.MID, gfx.Align.MID)
        )
        if state.input.as_key_set() == KeySet.CANCEL:
            state.move_to_parent_screen()


@final
@dataclasses.dataclass(frozen=True, slots=True)
class CreateANewAlarm(Screen):
    """Screen entered upon pressing "Create a new alarm," instantly switching
itself to `ManageAlarm` for the newly created alarm."""
    refresh_alarm_list: Callable[[State], None]

    def __call__(self, state: State, /) -> None:
        state.settings.alarms.insert(0, AlarmInfo(
            name="New Alarm",
            alarm=OneTimeAlarm.at_local_time_after_now(
                state.curr_frame_wall,
                dt.time()
            )
        ))
        state.try_save_settings()
        state.switch_and_run_screen(
            ManageAlarm(
                index=0,
                refresh_alarm_list=self.refresh_alarm_list
            )
        )


@final
class ManageAlarmPos(enum.Enum):
    # First row
    INCR_HOUR = enum.auto()
    INCR_TEN_MINUTES = enum.auto()
    INCR_MINUTE = enum.auto()
    # Second row (not visible or accessible in 24-hour mode)
    AM_PM = enum.auto()
    # Third row
    DECR_HOUR = enum.auto()
    DECR_TEN_MINUTES = enum.auto()
    DECR_MINUTE = enum.auto()
    # Fourth row
    MONDAY = enum.auto()
    TUESDAY = enum.auto()
    WEDNESDAY = enum.auto()
    THURSDAY = enum.auto()
    FRIDAY = enum.auto()
    SATURDAY = enum.auto()
    SUNDAY = enum.auto()
    # Fifth row
    CHANGE_NAME = enum.auto()
    # Sixth row
    ACTIVATE_DEACTIVATE = enum.auto()
    # Seventh row
    DELETE = enum.auto()

    def up(self, _: Settings, /) -> ManageAlarmPos:
        match self:
            case (
                ManageAlarmPos.INCR_HOUR
                | ManageAlarmPos.INCR_TEN_MINUTES
                | ManageAlarmPos.INCR_MINUTE
                | ManageAlarmPos.AM_PM
            ):
                return self
            case ManageAlarmPos.DECR_HOUR:
                return ManageAlarmPos.INCR_HOUR
            case ManageAlarmPos.DECR_TEN_MINUTES:
                return ManageAlarmPos.INCR_TEN_MINUTES
            case ManageAlarmPos.DECR_MINUTE:
                return ManageAlarmPos.INCR_MINUTE
            case (
                ManageAlarmPos.MONDAY
                | ManageAlarmPos.TUESDAY
                | ManageAlarmPos.WEDNESDAY
                | ManageAlarmPos.THURSDAY
                | ManageAlarmPos.FRIDAY
                | ManageAlarmPos.SATURDAY
                | ManageAlarmPos.SUNDAY
            ):
                return ManageAlarmPos.DECR_HOUR
            case ManageAlarmPos.CHANGE_NAME:
                return ManageAlarmPos.MONDAY
            case ManageAlarmPos.ACTIVATE_DEACTIVATE:
                return ManageAlarmPos.CHANGE_NAME
            case ManageAlarmPos.DELETE:
                return ManageAlarmPos.ACTIVATE_DEACTIVATE

    def down(self, _: Settings, /) -> ManageAlarmPos:
        match self:
            case ManageAlarmPos.INCR_HOUR:
                return ManageAlarmPos.DECR_HOUR
            case ManageAlarmPos.INCR_TEN_MINUTES:
                return ManageAlarmPos.DECR_TEN_MINUTES
            case ManageAlarmPos.INCR_MINUTE:
                return ManageAlarmPos.DECR_MINUTE
            case (
                ManageAlarmPos.AM_PM
                | ManageAlarmPos.DECR_HOUR
                | ManageAlarmPos.DECR_TEN_MINUTES
                | ManageAlarmPos.DECR_MINUTE
            ):
                return ManageAlarmPos.MONDAY
            case (
                ManageAlarmPos.MONDAY
                | ManageAlarmPos.TUESDAY
                | ManageAlarmPos.WEDNESDAY
                | ManageAlarmPos.THURSDAY
                | ManageAlarmPos.FRIDAY
                | ManageAlarmPos.SATURDAY
                | ManageAlarmPos.SUNDAY
            ):
                return ManageAlarmPos.CHANGE_NAME
            case ManageAlarmPos.CHANGE_NAME:
                return ManageAlarmPos.ACTIVATE_DEACTIVATE
            case ManageAlarmPos.ACTIVATE_DEACTIVATE:
                return ManageAlarmPos.DELETE
            case ManageAlarmPos.DELETE:
                return ManageAlarmPos.DELETE

    def left(self, _: Settings, /) -> ManageAlarmPos:
        match self:
            case (
                ManageAlarmPos.INCR_HOUR
                | ManageAlarmPos.DECR_HOUR
                | ManageAlarmPos.MONDAY
                | ManageAlarmPos.CHANGE_NAME
                | ManageAlarmPos.ACTIVATE_DEACTIVATE
                | ManageAlarmPos.DELETE
            ):
                return self
            case ManageAlarmPos.INCR_TEN_MINUTES:
                return ManageAlarmPos.INCR_HOUR
            case ManageAlarmPos.INCR_MINUTE:
                return ManageAlarmPos.INCR_TEN_MINUTES
            case ManageAlarmPos.AM_PM:
                return ManageAlarmPos.INCR_MINUTE
            case ManageAlarmPos.DECR_TEN_MINUTES:
                return ManageAlarmPos.DECR_HOUR
            case ManageAlarmPos.DECR_MINUTE:
                return ManageAlarmPos.DECR_TEN_MINUTES
            case ManageAlarmPos.TUESDAY:
                return ManageAlarmPos.MONDAY
            case ManageAlarmPos.WEDNESDAY:
                return ManageAlarmPos.TUESDAY
            case ManageAlarmPos.THURSDAY:
                return ManageAlarmPos.WEDNESDAY
            case ManageAlarmPos.FRIDAY:
                return ManageAlarmPos.THURSDAY
            case ManageAlarmPos.SATURDAY:
                return ManageAlarmPos.FRIDAY
            case ManageAlarmPos.SUNDAY:
                return ManageAlarmPos.SATURDAY

    def right(self, settings: Settings, /) -> ManageAlarmPos:
        match self:
            case (
                ManageAlarmPos.SUNDAY
                | ManageAlarmPos.CHANGE_NAME
                | ManageAlarmPos.ACTIVATE_DEACTIVATE
                | ManageAlarmPos.DELETE
            ):
                return self
            case ManageAlarmPos.INCR_HOUR:
                return ManageAlarmPos.INCR_TEN_MINUTES
            case ManageAlarmPos.INCR_TEN_MINUTES:
                return ManageAlarmPos.INCR_MINUTE
            case ManageAlarmPos.INCR_MINUTE:
                if settings.use_12_hour_time:
                    return ManageAlarmPos.AM_PM
                else:
                    return ManageAlarmPos.INCR_MINUTE
            case ManageAlarmPos.DECR_HOUR:
                return ManageAlarmPos.DECR_TEN_MINUTES
            case ManageAlarmPos.DECR_TEN_MINUTES:
                return ManageAlarmPos.DECR_MINUTE
            case ManageAlarmPos.DECR_MINUTE:
                if settings.use_12_hour_time:
                    return ManageAlarmPos.AM_PM
                else:
                    return ManageAlarmPos.DECR_MINUTE
            case ManageAlarmPos.AM_PM:
                if settings.use_12_hour_time:
                    return ManageAlarmPos.AM_PM
                else:
                    return ManageAlarmPos.INCR_MINUTE
            case ManageAlarmPos.MONDAY:
                return ManageAlarmPos.TUESDAY
            case ManageAlarmPos.TUESDAY:
                return ManageAlarmPos.WEDNESDAY
            case ManageAlarmPos.WEDNESDAY:
                return ManageAlarmPos.THURSDAY
            case ManageAlarmPos.THURSDAY:
                return ManageAlarmPos.FRIDAY
            case ManageAlarmPos.FRIDAY:
                return ManageAlarmPos.SATURDAY
            case ManageAlarmPos.SATURDAY:
                return ManageAlarmPos.SUNDAY

    def as_weekday(self, /) -> IsoWeekday | None:
        match self:
            case ManageAlarmPos.MONDAY:
                return IsoWeekday.MONDAY
            case ManageAlarmPos.TUESDAY:
                return IsoWeekday.TUESDAY
            case ManageAlarmPos.WEDNESDAY:
                return IsoWeekday.WEDNESDAY
            case ManageAlarmPos.THURSDAY:
                return IsoWeekday.THURSDAY
            case ManageAlarmPos.FRIDAY:
                return IsoWeekday.FRIDAY
            case ManageAlarmPos.SATURDAY:
                return IsoWeekday.SATURDAY
            case ManageAlarmPos.SUNDAY:
                return IsoWeekday.SUNDAY
            case _:
                return None


@final
@dataclasses.dataclass(frozen=True, slots=True)
class ManageAlarm(Screen):
    """Screen for managing or deleting a particular alarm."""
    index: int
    refresh_alarm_list: Callable[[State], None]
    pos: ManageAlarmPos = ManageAlarmPos.INCR_HOUR

    @staticmethod
    def desired_alarm(
            *,
            now: dt.datetime,
            at: dt.time,
            only_on: frozenset[IsoWeekday]
    ) -> Alarm:
        """`now` must be aware, and `at` must have `second=0` and
`microsecond=0` and `tzinfo=None`."""
        if not only_on:
            return OneTimeAlarm.at_local_time_after_now(now, at)
        if now.tzinfo is None:
            raise ValueError
        return WeeklyAlarm(at=at, only_on=only_on)

    def __call__(self, state: State, /) -> None:
        if (
            not state.settings.use_12_hour_time
            and self.pos == ManageAlarmPos.AM_PM
        ):
            state.switch_and_run_screen(
                copy.replace(self, state=ManageAlarmPos.INCR_MINUTE)
            )
            return
        info: AlarmInfo = state.settings.alarms[self.index]
        draw_in: gfx.Rect = \
            draw_top_text_bar_get_below_rect(state.window, info.name)
        at: dt.time
        only_on: frozenset[IsoWeekday]
        match info.alarm:
            case OneTimeAlarm() as one_time:
                at = one_time.display_local_time()
                only_on = frozenset()
            case WeeklyAlarm(at=at, only_on=only_on):
                pass
        dividing_height: int = draw_in.h // 2 + 16
        time_area: gfx.Rect = draw_in.only(top=dividing_height)
        bottom_area: gfx.Rect = draw_in.shift_edges(top=dividing_height)
        time_str: str = state.settings.time_string(at, Timespec.MINUTES)
        time_line_len: int = len(time_str)
        rich_time_str = list(
            rich_text.rich_text(f"{" + ++":{time_line_len}}\n", gfx.GRAY127)
            + rich_text.rich_text(time_str)
            + rich_text.rich_text(f"\n{" - --":{time_line_len}}", gfx.GRAY127)
        )
        yellow_idxs: Iterable[int] = ()
        match self.pos:
            case ManageAlarmPos.INCR_HOUR:
                yellow_idxs = (1, time_line_len + 1, time_line_len + 2)
            case ManageAlarmPos.INCR_TEN_MINUTES:
                yellow_idxs = (3, time_line_len + 4)
            case ManageAlarmPos.INCR_MINUTE:
                yellow_idxs = (4, time_line_len + 5)
            case ManageAlarmPos.DECR_HOUR:
                yellow_idxs = (
                    time_line_len + 1,
                    time_line_len + 2,
                    2 * time_line_len + 3
                )
            case ManageAlarmPos.DECR_TEN_MINUTES:
                yellow_idxs = (time_line_len + 4, 2 * time_line_len + 5)
            case ManageAlarmPos.DECR_MINUTE:
                yellow_idxs = (time_line_len + 5, 2 * time_line_len + 6)
            case ManageAlarmPos.AM_PM:
                yellow_idxs = (time_line_len + 7, time_line_len + 8)
            case _:
                pass
        for yellow_idx in yellow_idxs:
            rich_time_str[yellow_idx] = \
                copy.replace(rich_time_str[yellow_idx], color=gfx.YELLOW)
        gfx.blit(
            state.window,
            rich_text.render(DT_MONO_32X64, rich_time_str),
            *time_area.pos_and_args(gfx.Align.MID, gfx.Align.MAX)
        )
        weekdays = list(rich_text.rich_text(
            "Mon Tue Wed Thu Fri Sat Sun",
            color=gfx.GRAY127
        ))
        for weekday in only_on:
            for index in range(4 * weekday - 4, 4 * weekday - 1):
                weekdays[index] = \
                    copy.replace(weekdays[index], color=gfx.WHITE)
        if (curr_weekday := self.pos.as_weekday()) is not None:
            new_color: gfx.Color
            if curr_weekday in only_on:
                new_color = gfx.YELLOW
            else:
                new_color = gfx.YELLOW127
            for index in range(4 * curr_weekday - 4, 4 * curr_weekday - 1):
                weekdays[index] = \
                    copy.replace(weekdays[index], color=new_color)
        buttons_text = (
            rich_text.rich_text("Repeats on:\n")
            + tuple(weekdays)
            + rich_text.button_text(
                "\nChange Name",
                self.pos is ManageAlarmPos.CHANGE_NAME
            )
            + rich_text.button_text(
                "\nDeactivate" if info.active else "\nActivate",
                self.pos is ManageAlarmPos.ACTIVATE_DEACTIVATE
            )
            + rich_text.button_text(
                "\nDelete",
                self.pos is ManageAlarmPos.DELETE
            )
        )
        gfx.blit(
            state.window,
            rich_text.render(DT_SANS_32, buttons_text, gfx.Align.MID),
            *bottom_area.pos_and_args(gfx.Align.MID, gfx.Align.MIN)
        )
        change: bool = False
        match self.pos, state.input.as_key_set():  # type: ignore
            case (
                _,
                (KeySet.UP | KeySet.DOWN | KeySet.LEFT | KeySet.RIGHT)
                as direction
            ):
                new_pos: ManageAlarmPos
                if direction is KeySet.UP:
                    new_pos = self.pos.up(state.settings)
                elif direction is KeySet.DOWN:
                    new_pos = self.pos.down(state.settings)
                elif direction is KeySet.LEFT:
                    new_pos = self.pos.left(state.settings)
                else:
                    new_pos = self.pos.right(state.settings)
                if new_pos is not self.pos:
                    SQUEAK.play()
                    state.screen = copy.replace(self, pos=new_pos)
            case ManageAlarmPos.INCR_HOUR, KeySet.CONFIRM:
                at = at.replace(hour=(at.hour + 1) % 24)
                change = True
            case ManageAlarmPos.INCR_TEN_MINUTES, KeySet.CONFIRM:
                if at.minute >= 50:
                    at = at.replace(minute=at.minute - 50)
                else:
                    at = at.replace(minute=at.minute + 10)
                change = True
            case ManageAlarmPos.INCR_MINUTE, KeySet.CONFIRM:
                if at.minute % 10 == 9:
                    at = at.replace(minute=at.minute - 9)
                else:
                    at = at.replace(minute=at.minute + 1)
                change = True
            case ManageAlarmPos.AM_PM, KeySet.CONFIRM:
                at = at.replace(hour=(at.hour + 12) % 24)
                change = True
            case ManageAlarmPos.DECR_HOUR, KeySet.CONFIRM:
                at = at.replace(hour=(at.hour - 1) % 24)
                change = True
            case ManageAlarmPos.DECR_TEN_MINUTES, KeySet.CONFIRM:
                if at.minute < 10:
                    at = at.replace(minute=at.minute + 50)
                else:
                    at = at.replace(minute=at.minute - 10)
                change = True
            case ManageAlarmPos.DECR_MINUTE, KeySet.CONFIRM:
                if at.minute % 10 == 0:
                    at = at.replace(minute=at.minute + 9)
                else:
                    at = at.replace(minute=at.minute - 1)
                change = True
            case (
                ManageAlarmPos.MONDAY
                | ManageAlarmPos.TUESDAY
                | ManageAlarmPos.WEDNESDAY
                | ManageAlarmPos.THURSDAY
                | ManageAlarmPos.FRIDAY
                | ManageAlarmPos.SATURDAY
                | ManageAlarmPos.SUNDAY
            ) as weekday_pos, KeySet.CONFIRM:
                weekday: IsoWeekday | None = (  # type: ignore
                    weekday_pos.as_weekday()
                )
                assert weekday is not None
                only_on ^= frozenset((weekday,))
                change = True
            case ManageAlarmPos.CHANGE_NAME, KeySet.CONFIRM:
                state.move_to_child_screen(StringEditor(
                    top_text="Change alarm name",
                    string=info.name,
                    maxlen=AlarmInfo.MAX_NAME_LEN,
                    try_change=info.try_change_name,
                    on_exit=state.try_save_settings
                ))
            case ManageAlarmPos.ACTIVATE_DEACTIVATE, KeySet.CONFIRM:
                info.active ^= True
                change = True
            case ManageAlarmPos.DELETE, KeySet.CONFIRM:
                state.settings.alarms.pop(self.index)
                state.try_save_settings()
                self.refresh_alarm_list(state)
                state.move_to_parent_screen()
            case _, KeySet.CANCEL:
                self.refresh_alarm_list(state)
                state.move_to_parent_screen()
            case _, None:
                pass
        if change:
            info.alarm = ManageAlarm.desired_alarm(
                now=state.curr_frame_wall,
                at=at,
                only_on=only_on
            )
            state.try_save_settings()


@final
@dataclasses.dataclass(slots=True)
class AlarmsScreen(Screen):
    # Pass self.refresh to allow alarm editor screens to refresh this one for
    # name changes, activity changes, or deletions
    options: SelectScreen[Callable[[Callable[[State], None]], Screen]]

    @staticmethod
    def options_from_state(state: State, /) -> SelectScreen[
        Callable[[Callable[[State], None]], Screen]
    ]:
        return SelectScreen(
            "Alarms",
            (
                ("Create a new alarm", CreateANewAlarm),
            ) + tuple(
                (
                    alarm.name if alarm.active else f"(Inactive) {alarm.name}",
                    functools.partial(ManageAlarm, index)
                )
                for index, alarm in enumerate(state.settings.alarms)
            )
        )

    @staticmethod
    def from_state(state: State, /) -> AlarmsScreen:
        return AlarmsScreen(AlarmsScreen.options_from_state(state))

    def refresh(self, state: State, /) -> None:
        old_index: int = self.options.index
        self.options = AlarmsScreen.options_from_state(state)
        self.options = copy.replace(
            self.options,
            index=min(old_index, len(self.options.options) - 1)
        )

    @override
    def __call__(self, state: State, /) -> None:
        match self.options.render_and_capture_input(state):
            case SelectScreen.MOVE_UP:
                self.options = self.options.moved_up()
            case SelectScreen.MOVE_DOWN:
                self.options = self.options.moved_down()
            case SelectScreen.MOVE_TO_PARENT:
                state.move_to_parent_screen()
            case SelectScreen.Selection(value=child_maker):
                state.move_to_child_screen(child_maker(self.refresh))
            case None:
                pass


@final
@dataclasses.dataclass(frozen=True, slots=True)
class TimerScreen(Screen):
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
        draw_in: gfx.Rect = \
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
        dividing_width: int = gfx.WIDTH // 2 + 88
        nonnegative_remaining: dt.timedelta = \
            max(state.timer.remaining, dt.timedelta())
        raw_timer: str = \
            fixed_width_timedelta_string(nonnegative_remaining)[:line_size]
        rich_plus_minus_timer = \
            list(
                rich_text.rich_text("++ ++ ++\n", gfx.GRAY127)
                + rich_text.rich_text(raw_timer)
                + rich_text.rich_text("\n-- -- --", gfx.GRAY127)
            )
        if self.index != TimerScreen.MAX_INDEX:
            for line in range(3):
                idx = (line_size + 1) * line + string_indices[self.index]
                rich_plus_minus_timer[idx] = copy.replace(
                    rich_plus_minus_timer[idx],
                    color=gfx.YELLOW if line == 1 else gfx.YELLOW127
                )
        left_area: gfx.Rect = \
            draw_in.only(left=dividing_width).shift_edges(right=-gfx.UI_PAD)
        right_area: gfx.Rect = \
            draw_in.shift_edges(left=dividing_width + gfx.UI_PAD)
        gfx.blit(
            state.window,
            rich_text.render(
                DT_MONO_32X64,
                rich_plus_minus_timer,
                gfx.Align.MID
            ),
            *left_area.pos_and_args(gfx.Align.MAX, gfx.Align.MID)
        )
        if state.timer.running:
            button_text = rich_text.button_text(
                " Stop",
                self.index == TimerScreen.MAX_INDEX
            )
        else:
            button_text = rich_text.button_text(
                "Start",
                self.index == TimerScreen.MAX_INDEX
            )
        gfx.blit(
            state.window,
            rich_text.render(DT_MONO_16X32, button_text, gfx.Align.MID),
            *right_area.pos_and_args(gfx.Align.MIN, gfx.Align.MID)
        )
        match state.input.as_key_set():
            case KeySet.UP if self.index != TimerScreen.MAX_INDEX:
                SQUEAK.play()
                to_add: dt.timedelta = place_values[self.index]
                if (
                    raw_timer[string_indices[self.index]]
                    == str(max_digits[self.index])
                ):
                    to_add *= -max_digits[self.index]
                state.timer.remaining = nonnegative_remaining + to_add
            case KeySet.DOWN if self.index != TimerScreen.MAX_INDEX:
                SQUEAK.play()
                to_sub: dt.timedelta = place_values[self.index]
                if raw_timer[string_indices[self.index]] == "0":
                    to_sub *= -max_digits[self.index]
                state.timer.remaining = nonnegative_remaining - to_sub
            case KeySet.LEFT if self.index != 0:
                SQUEAK.play()
                state.screen = copy.replace(self, index=self.index - 1)
            case KeySet.RIGHT if self.index != TimerScreen.MAX_INDEX:
                SQUEAK.play()
                state.screen = copy.replace(self, index=self.index + 1)
            case KeySet.CONFIRM if self.index == TimerScreen.MAX_INDEX:
                SELECT.play()
                state.timer.running ^= True
            case KeySet.CANCEL:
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
        draw_in: gfx.Rect = \
            draw_top_text_bar_get_below_rect(state.window, "Timer")
        dividing_height: int = draw_in.h // 2 + 16
        top_area: gfx.Rect = \
            draw_in.only(top=dividing_height)
        gfx.blit(
            state.window,
            rich_text.render(
                DT_MONO_32X64,
                rich_text.rich_text(
                    fixed_width_timedelta_string(state.stopwatch.elapsed)
                ),
                gfx.Align.MID
            ),
            *top_area.pos_and_args(gfx.Align.MID, gfx.Align.MAX)
        )
        bottom_area: gfx.Rect = \
            draw_in.shift_edges(top=dividing_height)
        buttons_text: rich_text.RichText
        if state.stopwatch.running:
            buttons_text = (
                rich_text.button_text(
                    "Stop",
                    self is StopwatchScreen.START_STOP
                )
                + rich_text.rich_text("  ")
                + rich_text.button_text("Reset", self is StopwatchScreen.RESET)
            )
        else:
            buttons_text = (
                rich_text.button_text(
                    "Start",
                    self == StopwatchScreen.START_STOP
                )
                + rich_text.rich_text(" ")
                + rich_text.button_text("Reset", self is StopwatchScreen.RESET)
            )
        gfx.blit(
            state.window,
            rich_text.render(DT_MONO_16X32, buttons_text, gfx.Align.MID),
            *bottom_area.pos_and_args(gfx.Align.MID, gfx.Align.MIN)
        )
        match self, state.input.as_key_set():
            case StopwatchScreen.RESET, KeySet.LEFT:
                SQUEAK.play()
                state.screen = StopwatchScreen.START_STOP
            case StopwatchScreen.START_STOP, KeySet.RIGHT:
                SQUEAK.play()
                state.screen = StopwatchScreen.RESET
            case _, KeySet.CANCEL:
                state.move_to_parent_screen()
            case StopwatchScreen.START_STOP, KeySet.CONFIRM:
                SELECT.play()
                state.stopwatch.running ^= True
            case StopwatchScreen.RESET, KeySet.CONFIRM:
                SELECT.play()
                state.stopwatch.elapsed = dt.timedelta()
            case _:
                pass


@final
class SettingsScreenPos(enum.Enum):
    # Buttons arranged like that vertically
    TOGGLE_12_24_HOUR_TIME = enum.auto()
    TOGGLE_ALARM_LOGON_ACTIVATION = enum.auto()

    def up(self, /) -> SettingsScreenPos:
        match self:
            case SettingsScreenPos.TOGGLE_12_24_HOUR_TIME:
                return SettingsScreenPos.TOGGLE_12_24_HOUR_TIME
            case SettingsScreenPos.TOGGLE_ALARM_LOGON_ACTIVATION:
                return SettingsScreenPos.TOGGLE_12_24_HOUR_TIME

    def down(self, /) -> SettingsScreenPos:
        match self:
            case SettingsScreenPos.TOGGLE_12_24_HOUR_TIME:
                return SettingsScreenPos.TOGGLE_ALARM_LOGON_ACTIVATION
            case SettingsScreenPos.TOGGLE_ALARM_LOGON_ACTIVATION:
                return SettingsScreenPos.TOGGLE_ALARM_LOGON_ACTIVATION


@final
@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class SettingsScreen(Screen):
    pos: SettingsScreenPos
    # This app never emits symlinks, only real shortcut files
    app_startup_shortcuts: tuple[pathlib.Path, ...]

    @staticmethod
    def get_app_startup_shortcuts() -> tuple[pathlib.Path, ...]:
        app_startup_shortcuts = list[pathlib.Path]()
        try:
            for shortcut in STARTUP_SHORTCUTS.iterdir():
                if shortcut.suffix != ".lnk":
                    continue
                if not shortcut.is_file(follow_symlinks=False):
                    continue
                if (
                    files.read_shortcut(shortcut).resolve()
                    != pathlib.Path(sys.executable).resolve()
                ):
                    continue
                app_startup_shortcuts.append(shortcut)
        except OSError:
            app_startup_shortcuts.clear()
        return tuple(app_startup_shortcuts)

    @staticmethod
    def from_state(_: State, /) -> SettingsScreen:
        return SettingsScreen(
            pos=SettingsScreenPos.TOGGLE_12_24_HOUR_TIME,
            app_startup_shortcuts=SettingsScreen.get_app_startup_shortcuts()
        )

    def __call__(self, state: State, /) -> None:
        draw_in: gfx.Rect = \
            draw_top_text_bar_get_below_rect(state.window, "Settings")
        text = (
            rich_text.button_text(
                "Use 24 hour time"
                if state.settings.use_12_hour_time
                else "Use 12 hour time",
                self.pos is SettingsScreenPos.TOGGLE_12_24_HOUR_TIME
            )
            + rich_text.rich_text("\n")
            + rich_text.button_text(
                "Disable alarm activation at logon"
                if self.app_startup_shortcuts
                else "Enable alarm activation at logon",
                self.pos is SettingsScreenPos.TOGGLE_ALARM_LOGON_ACTIVATION
            )
        )
        gfx.blit(
            state.window,
            rich_text.render(DT_SANS_32, text, gfx.Align.MID),
            *draw_in.pos_and_args(gfx.Align.MID, gfx.Align.MID)
        )
        try_saving: bool = False
        match self.pos, state.input.as_key_set():
            case _, (KeySet.UP | KeySet.DOWN as direction):
                new_pos: SettingsScreenPos
                if direction is KeySet.UP:
                    new_pos = self.pos.up()
                else:
                    new_pos = self.pos.down()
                if new_pos is not self.pos:
                    SQUEAK.play()
                    state.screen = copy.replace(self, pos=new_pos)
            case SettingsScreenPos.TOGGLE_12_24_HOUR_TIME, KeySet.CONFIRM:
                SELECT.play()
                state.settings.use_12_hour_time ^= True
                try_saving = True
            case (
                SettingsScreenPos.TOGGLE_ALARM_LOGON_ACTIVATION,
                KeySet.CONFIRM
            ):
                SELECT.play()
                if self.app_startup_shortcuts:
                    try:
                        for shortcut in self.app_startup_shortcuts:
                            os.remove(STARTUP_SHORTCUTS / shortcut)
                    except OSError:
                        state.hidden_window_message_box(
                            title=f"{WINDOW_TITLE}: Operation failed",
                            message=(
                                "Failed to disable alarm activation at logon"
                            ),
                            message_type=MessageboxType.ERROR
                        )
                else:
                    try:
                        new_shortcut_name: str = "ALARMCLOCK.lnk"
                        while (STARTUP_SHORTCUTS / new_shortcut_name) in \
                                self.app_startup_shortcuts:
                            # 256-bit guarantee of uniqueness
                            new_shortcut_name = os.urandom(32).hex() + ".lnk"
                        files.create_shortcut(
                            shortcut=STARTUP_SHORTCUTS / new_shortcut_name,
                            target=sys.executable,
                            args=("--hide-window",),
                        )
                    except OSError:
                        state.hidden_window_message_box(
                            title=f"{WINDOW_TITLE}: Operation failed",
                            message=(
                                "Failed to enable alarm activation at logon"
                            ),
                            message_type=MessageboxType.ERROR
                        )
                state.screen = copy.replace(
                    self,
                    app_startup_shortcuts=(
                        SettingsScreen.get_app_startup_shortcuts()
                    )
                )
            case _, KeySet.CANCEL:
                state.move_to_parent_screen()
                try_saving = True
            case _:
                pass
        if try_saving:
            state.try_save_settings()


CREDITS_SCREEN = ShowTopTextBarCenterText(
    "Credits",
    rich_text.rich_text(
        "Undertale and its Alarm Clock Winter Dialogue by\n"
        "Toby Fox.\n"
    )
    + rich_text.rich_text(
        "(find at https://undertale.com/alarmclock)\n"
        "\n",
        gfx.YELLOW
    )
    + rich_text.rich_text(
        "ALARMCLOCK by SociableFish.\n"
        "\n"
    )
    + rich_text.rich_text(
        "See COPYRIGHT and CREDITS files and the LICENSES\n"
        "folder for more information.",
        gfx.YELLOW
    )
)


DISABLE_APP = YesNoScreen(
    "Disable app until reopening",
    rich_text.rich_text(
        "Alarms will not go off until the app is reopened.\n"
        "The timer will reset.\n"
        "Only use to delete the app from the system once it\n"
        "is closed."
    ),
    False,
    sys.exit
)


MAIN_MENU = SelectScreen(
    "Main Menu",
    (
        (
            "Dialogues (Unofficial ones coming soon!)",
            ReturnArg(dialogue_selector_screen())
        ),
        ("Clock", ReturnArg(ClockScreen.INSTANCE)),
        ("Alarms", AlarmsScreen.from_state),
        ("Timer", ReturnArg(TimerScreen())),
        ("Stopwatch", ReturnArg(StopwatchScreen.START_STOP)),
        ("Settings", SettingsScreen.from_state),
        ("Credits", ReturnArg(CREDITS_SCREEN)),
        ("Disable app until reopening", ReturnArg(DISABLE_APP)),
    )
)
