# SPDX-License-Identifier: GPL-3.0-or-later

import abc
from collections.abc import Callable, Iterable, Iterator
import ctypes
import ctypes.wintypes
import dataclasses
import datetime as dt
import enum
import functools
import itertools
import io
import math
import os
import pathlib
import random
import re
import sys
from types import MappingProxyType
from typing import Generic, NamedTuple, final, Literal, NewType, NoReturn, \
    overload, Protocol, runtime_checkable, Self, TypeVar

import pygame

from alarm_clock import constants


_T_co = TypeVar("_T_co", covariant=True)


type StrPath = str | os.PathLike[str]


@runtime_checkable
class CustomErrorMessageBox(Protocol):
    """Deriving from this protocol is useless if one does not also derive from
`Exception`."""
    __slots__ = ()

    @property
    @abc.abstractmethod
    def title(self, /) -> str:
        raise NotImplementedError

    @property
    @abc.abstractmethod
    def text(self, /) -> str:
        raise NotImplementedError


class SupportsRichComparison(Protocol):
    """Supports all 6 of `==`, `!=`, `<`, `<=`, `>`, `>=`."""
    __slots__ = ()

    @abc.abstractmethod
    def __lt__(self, other: Self, /) -> bool:
        raise NotImplementedError

    @abc.abstractmethod
    def __le__(self, other: Self, /) -> bool:
        raise NotImplementedError

    @abc.abstractmethod
    def __gt__(self, other: Self, /) -> bool:
        raise NotImplementedError

    @abc.abstractmethod
    def __ge__(self, other: Self, /) -> bool:
        raise NotImplementedError


def clip[T: SupportsRichComparison](val: T, minval: T, maxval: T, /) -> T:
    """Defined as `min(maxval, max(val, minval))` to match `numpy.clip`."""
    return min(maxval, max(val, minval))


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


_message_box_w: Callable[[Literal[0], str, str, int], int] = \
    ctypes.WINFUNCTYPE(
        ctypes.c_int,
        ctypes.wintypes.HWND,
        ctypes.wintypes.LPCWSTR,
        ctypes.wintypes.LPCWSTR,
        ctypes.wintypes.UINT
    )(
        ("MessageBoxW", ctypes.windll.user32),
        ((1, "hwnd", 0), (1, "text"), (1, "title"), (1, "type"))
    )


_MB_ICONERROR = 0x00000010
_MB_ICONWARNING = 0x00000030
_MB_OK = 0x00000000
_MB_YESNO = 0x00000004
_IDYES = 6
_IDNO = 7


def error_message_box(*, title: str, text: str) -> None:
    """Shows a Win32 error message box."""
    if not _message_box_w(0, str(text), str(title), _MB_ICONERROR | _MB_OK):
        sys.exit(1)


def warning_yesno_message_box(*, title: str, text: str) -> bool:
    """Shows a warning message box, returns "was Yes selected"."""
    match _message_box_w(
        0,
        str(text),
        str(title),
        _MB_ICONWARNING | _MB_YESNO
    ):
        case r if r == _IDYES:
            return True
        case r if r == _IDNO:
            return False
        case _:
            sys.exit(1)


def error_message_box_exit(*, title: str, text: str) -> NoReturn:
    """Shows an error message box before calling `sys.exit(1)`."""
    pygame.display.quit()
    error_message_box(title=title, text=text)
    sys.exit(1)


def invalid_internal_path(path: StrPath, /) -> NoReturn:
    error_message_box_exit(
        title="Invalid internal file or folder!",
        text=absolute(path)
    )


@final
class _OPENFILENAMEW(ctypes.Structure):
    """Type corresponding to the Windows type `OPENFILENAMEW`."""

    _fields_ = (
        ("lStructSize", ctypes.wintypes.DWORD),
        ("hwndOwner", ctypes.wintypes.HWND),
        ("hInstance", ctypes.wintypes.HINSTANCE),
        ("lpstrFilter", ctypes.wintypes.LPCWSTR),
        ("lpstrCustomFilter", ctypes.wintypes.LPWSTR),
        ("nMaxCustFilter", ctypes.wintypes.DWORD),
        ("nFilterIndex", ctypes.wintypes.DWORD),
        ("lpstrFile", ctypes.wintypes.LPWSTR),
        ("nMaxFile", ctypes.wintypes.DWORD),
        ("lpstrFileTitle", ctypes.wintypes.LPWSTR),
        ("nMaxFileTitle", ctypes.wintypes.DWORD),
        ("lpstrInitialDir", ctypes.wintypes.LPCWSTR),
        ("lpstrTitle", ctypes.wintypes.LPCWSTR),
        ("Flags", ctypes.wintypes.DWORD),
        ("nFileOffset", ctypes.wintypes.WORD),
        ("nFileExtension", ctypes.wintypes.WORD),
        ("lpstrDefExt", ctypes.wintypes.LPCWSTR),
        ("lCustData", ctypes.wintypes.LPARAM),
        ("lpfnHook", ctypes.wintypes.LPVOID),
        ("lpTemplateName", ctypes.wintypes.LPCWSTR),
        ("pvReserved", ctypes.wintypes.LPVOID),
        ("dwReserved", ctypes.wintypes.DWORD),
        ("FlagsEx", ctypes.wintypes.DWORD),
    )


@overload
def _string_decay(arr: ctypes.Array[ctypes.c_char], /) -> ctypes.c_char_p:
    """Performs array decay, requiring the array to be nonempty and
null-terminated. (Types in C: `char[N]` -> `char*`)."""
    ...


@overload
def _string_decay(arr: ctypes.Array[ctypes.c_wchar], /) -> ctypes.c_wchar_p:
    """Performs array decay, requiring the array to be nonempty and
null-terminated. (Types in C: `wchar_t[N]` -> `wchar_t*`)."""
    ...


def _string_decay(
        arr: ctypes.Array[ctypes.c_char] | ctypes.Array[ctypes.c_wchar],
        /
) -> ctypes.c_char_p | ctypes.c_wchar_p:
    """Performs array decay, requiring the array to be nonempty and
null-terminated."""
    NULLS = frozenset[Literal["\0", b"\0"]](["\0", b"\0"])
    for val in arr:
        if val in NULLS:
            break
    else:  # nobreak
        raise ValueError("Array is not null-terminated")
    if arr._type_ is ctypes.c_char:
        return ctypes.cast(arr, ctypes.c_char_p)
    elif arr._type_ is ctypes.c_wchar:
        return ctypes.cast(arr, ctypes.c_wchar_p)
    else:
        assert False


def open_file_dialog(
        *,
        title: str = "Select a file",
        filter: Iterable[tuple[str, str]] = (("All Files", "*.*"),)
) -> pathlib.Path | None:
    OFN_FILEMUSTEXIST = 0x00001000
    OFN_PATHMUSTEXIST = 0x00000800
    TRUE_MAX_PATH = 32768
    with io.StringIO() as filter_io:
        for name, pattern in filter:
            if "\0" in name or "\0" in pattern:
                raise ValueError("No string in filter may contain NUL")
            filter_io.write(name)
            filter_io.write("\0")
            filter_io.write(pattern)
            filter_io.write("\0")
        filter_str: str = filter_io.getvalue()
    buffer: ctypes.Array[ctypes.c_wchar] = \
        ctypes.create_unicode_buffer(TRUE_MAX_PATH + 100)
    ofn = _OPENFILENAMEW()
    ofn.lStructSize = ctypes.sizeof(ofn)
    ofn.lpstrFile = _string_decay(buffer)
    ofn.nMaxFile = len(buffer)
    ofn.lpstrTitle = title
    ofn.Flags = OFN_FILEMUSTEXIST | OFN_PATHMUSTEXIST
    ofn.lpstrFilter = filter_str
    if ctypes.windll.comdlg32.GetOpenFileNameW(ctypes.byref(ofn)):
        return pathlib.Path(buffer.value)
    return None


def raise_with_title_and_text(
        exc: BaseException,
        /,
        *,
        title: str,
        text: str
) -> NoReturn:
    exc.title = title  # type: ignore
    exc.text = text  # type: ignore
    raise exc


AbsPath = NewType("AbsPath", str)


def absolute(path: StrPath, /) -> AbsPath:
    return AbsPath(str(pathlib.Path(path).resolve()))


def cache[**P, R](f: Callable[P, R], /) -> Callable[P, R]:
    """Typed version of `functools.cache`."""
    return functools.cache(f)  # type: ignore


@cache
def _cached_image_load(filename: AbsPath, /) -> pygame.Surface:
    try:
        # To force a FileNotFoundError to include the filename
        with open(filename, "rb") as file:
            return pygame.image.load(file, namehint=filename)
    except pygame.error as exc:
        raise_with_title_and_text(
            exc,
            title="Invalid image",
            text=f"{filename!r} is not an image of a recognized format"
        )


def get_image(filename: StrPath, /) -> pygame.Surface:
    shared: pygame.Surface = \
        _cached_image_load(absolute(filename))
    result: pygame.Surface = unicolor_surface(*shared.size, TRANSPARENT)
    result.blit(shared)
    return result


@cache
def _abspath_sound(filename: AbsPath, /) -> pygame.Sound:
    # To force a FileNotFoundError to include the filename
    with open(filename, "rb") as file:
        return pygame.Sound(file)


def get_sound(filename: StrPath, /) -> pygame.Sound:
    return _abspath_sound(absolute(filename))


@final
class Align(enum.Enum):
    MIN = enum.auto()
    MID = enum.auto()
    MAX = enum.auto()


MID_MID = (Align.MID, Align.MID)


@final
class Rect(NamedTuple):
    """Like `pygame.Rect`, but immutable, and methods normalize it before any
operations."""
    x: int
    y: int
    w: int
    h: int

    def normalize(self, /) -> Rect:
        return Rect(
            self.x + min(self.w, 0),
            self.y + min(self.h, 0),
            abs(self.w),
            abs(self.h)
        )

    @property
    def xmin(self, /) -> int:
        self = self.normalize()
        return self.x

    @property
    def xmax(self, /) -> int:
        self = self.normalize()
        return self.x + self.w

    @property
    def ymin(self, /) -> int:
        self = self.normalize()
        return self.y

    @property
    def ymax(self, /) -> int:
        self = self.normalize()
        return self.y + self.h

    def pos(self, rx: int | Align, ry: int | Align, /) -> tuple[int, int]:
        self = self.normalize()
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
        self = self.normalize()
        return Rect(
            self.x + left,
            self.y + top,
            self.w + right - left,
            self.h + bottom - top
        ).normalize()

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
        self = self.normalize()
        if top is None:
            top = self.h
        if bottom is None:
            bottom = self.h
        if left is None:
            left = self.w
        if right is None:
            right = self.w
        top = clip(top, 0, self.h)
        bottom = clip(bottom, self.h - top, self.h)
        left = clip(left, 0, self.w)
        right = clip(right, self.w - left, self.w)
        return self.shift_edges(
            top=self.h - bottom,
            bottom=top - self.h,
            left=self.w - right,
            right=left - self.w
        )


SCREEN_RECT = Rect(0, 0, constants.WIDTH, constants.HEIGHT)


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


_Alpha = TypeVar("_Alpha", bound=int, covariant=True, default=int)


HEX_COLOR = re.compile(r"#[0-9a-fA-F]{6}")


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
        if not HEX_COLOR.fullmatch(hex):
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


type SurfAndPos = tuple[pygame.Surface, int, int]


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


@final
class RichTextPos(enum.Enum):
    STILL = enum.auto()
    WAVE = enum.auto()
    SHAKE = enum.auto()


@final
@dataclasses.dataclass(frozen=True, slots=True)
class RichTextChar:
    char: str
    color: OpaqueColor
    pos: RichTextPos
    wait: int

    def __post_init__(self, /) -> None:
        if len(self.char) != 1:
            raise ValueError("RichTextChar must be a single character")
        if self.wait < 0:
            raise ValueError("Waits cannot be negative")
        if (self.char in constants.WHITESPACE) and self.wait:
            raise ValueError("Whitespace must not impose a wait")

    @staticmethod
    def make(
            char: str,
            color: OpaqueColor = WHITE,
            pos: RichTextPos = RichTextPos.STILL,
            wait: int = 1
    ) -> RichTextChar:
        if char in constants.WHITESPACE:
            wait = 0
        return RichTextChar(char=char, color=color, pos=pos, wait=wait)


type RichText = Iterable[RichTextChar]


type RichTextTup = tuple[RichTextChar, ...]


def rich_text(
        text: str,
        /,
        color: OpaqueColor = WHITE,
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
    return rich_text(text, (WHITE, YELLOW)[selected], pos)


def _render_one_line_multicolor(
        font: pygame.Font,
        chars: RichText,
        line_y: int,
        /
) -> tuple[int, list[tuple[SurfAndPos, RichTextPos]]]:
    """Gets the X size (from unperturbed characters) and a list of tuples of
surfaces and positions and how to shake them."""
    combined: str = "".join(char.char for char in chars)
    if not combined:
        return (0, [])
    xsize: int = font.size(combined)[0]
    second = list[tuple[SurfAndPos, RichTextPos]]()
    curr_x: int = 0
    for char, (_, _, _, _, advance) in zip(
        chars,
        font.metrics(combined),
        strict=True
    ):
        second.append((
            (
                font.render(char.char, False, char.color),
                curr_x,
                line_y
            ),
            char.pos
        ))
        curr_x += advance
    return xsize, second


def render_text_as_chars(
        font: pygame.Font,
        text: RichText,
        align: Align = Align.MIN,
        /,
        *,
        wave_time: dt.timedelta = dt.timedelta()
) -> tuple[tuple[int, int], list[SurfAndPos]]:
    """Gets the size (from unperturbed characters) and a list of surfaces
and positions."""
    base_wave_angle: float = \
        wave_time / constants.TEXTBOX_WAVE_PERIOD * math.tau
    shake_random = random.Random(wave_time // constants.TIME_PER_CHAR)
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
    result = list[SurfAndPos]()
    for x_size, surf_and_pos_line in line_x_sizes_and_surf_and_pos:
        x_off: int
        match align:
            case Align.MIN:
                x_off = 0
            case Align.MID:
                x_off = (max_x_size - x_size) // 2
            case Align.MAX:
                x_off = max_x_size - x_size
        for (surf, x_pos, y_pos), text_pos in surf_and_pos_line:
            x_pos += x_off
            match text_pos:
                case RichTextPos.STILL:
                    pass
                case RichTextPos.WAVE:
                    angle: float = (
                        base_wave_angle
                        + constants.TEXTBOX_WAVE_ANGLE_RAD_PER_PX * (
                            x_pos
                            + y_pos
                        )
                    )
                    x_pos += round(
                        constants.TEXTBOX_MAX_WAVE_SHIFT * math.cos(angle)
                    )
                    y_pos += round(
                        constants.TEXTBOX_MAX_WAVE_SHIFT * math.sin(angle)
                    )
                case RichTextPos.SHAKE:
                    x_pos += shake_random.randint(
                        -constants.TEXTBOX_MAX_SHAKE_SHIFT,
                        constants.TEXTBOX_MAX_SHAKE_SHIFT
                    )
                    y_pos += shake_random.randint(
                        -constants.TEXTBOX_MAX_SHAKE_SHIFT,
                        constants.TEXTBOX_MAX_SHAKE_SHIFT
                    )
            result.append((surf, x_pos, y_pos))
    return ((max_x_size, height * total_lines), result)


def unicolor_surface(
        xsize: float,
        ysize: float,
        color: Color[int],
        /
) -> pygame.Surface:
    result = pygame.Surface((xsize, ysize), pygame.SRCALPHA, 32)
    result.fill(color)
    return result


def _single_surface_from(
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


def render_text(
        font: pygame.Font,
        text: RichText,
        align: Align = Align.MIN,
        /
) -> pygame.Surface:
    return _single_surface_from(render_text_as_chars(font, text, align)[1])


@cache
def _empty_textbox_texture() -> pygame.Surface:
    result = unicolor_surface(*constants.TEXTBOX_DIMS, WHITE)
    result.fill(
        BLACK,
        Rect(0, 0, *constants.TEXTBOX_DIMS)
        .shift_in(constants.TEXTBOX_BORDER_SIZE)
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
@dataclasses.dataclass(frozen=True, slots=True)
class ReturnArg(Generic[_T_co]):
    arg: _T_co  # type: ignore

    def __call__(self, /, *_: object, **__: object) -> _T_co:
        return self.arg


@final
@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class TextboxFont:
    font: pygame.Font
    y_textoff: int


pygame.font.init()


DT_MONO_16X32 = pygame.Font(constants.ASSETS / "fonts/dt_mono.ttf", 32)
DT_MONO_32X64 = pygame.Font(constants.ASSETS / "fonts/dt_mono.ttf", 64)
DT_SANS_32 = pygame.Font(constants.ASSETS / "fonts/dt_sans.ttf", 32)
DT_SANS_64 = pygame.Font(constants.ASSETS / "fonts/dt_sans.ttf", 64)


DT_MONO_TEXTBOX = TextboxFont(font=DT_MONO_16X32, y_textoff=20)
UT_SANS_TEXTBOX = TextboxFont(
    font=pygame.Font(constants.ASSETS / "fonts/ut_sans.ttf", 32),
    y_textoff=26
)
UT_PAPYRUS_TEXTBOX = TextboxFont(
    font=pygame.Font(constants.ASSETS / "fonts/ut_papyrus.ttf", 32),
    y_textoff=22
)


NAMES_TO_FONTS = MappingProxyType({
    "Determination Mono": DT_MONO_TEXTBOX,
    "Undertale Sans": UT_SANS_TEXTBOX,
    "Undertale Papyrus": UT_PAPYRUS_TEXTBOX
})


pygame.mixer.init()
pygame.mixer.set_num_channels(64)


INTRO = get_sound(constants.ASSETS / "sounds/intro.ogg")
PHONE = get_sound(constants.ASSETS / "sounds/phone.wav")
SELECT = get_sound(constants.ASSETS / "sounds/select.wav")
SQUEAK = get_sound(constants.ASSETS / "sounds/squeak.wav")
