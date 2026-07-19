# SPDX-License-Identifier: GPL-3.0-or-later

import abc
from collections.abc import Iterator, Mapping, Sequence
import dataclasses
from decimal import Decimal
from fractions import Fraction
import json
from json import JSONDecodeError
import operator
import re
from typing import cast, final, Protocol, SupportsIndex

from alarm_clock import errors
from alarm_clock import files
from alarm_clock.files import StrPath, AbsPath
from alarm_clock.frozendict import FrozenDict
from alarm_clock import typed_cache


class _SupportsWrite[T](Protocol):
    @abc.abstractmethod
    def write(self, to_write: T, /) -> object:
        raise NotImplementedError


_NONNUMERIC_FLOATS = ("Infinity", "-Infinity", "NaN")


_NUMBER = re.compile(r"(-?(0|[1-9][0-9]*))(\.[0-9]+)?([eE][-+]?[0-9]+)?")


@final
@dataclasses.dataclass(frozen=True, slots=True)
class JsonNumber:
    """Class that represents a string storing a JSON number exactly as it
appears in a JSON file. Equality and hashing is based on the exact string
representation. From RFC 8259:
```
number = [ minus ] int [ frac ] [ exp ]
decimal-point = %x2E       ; .
digit1-9 = %x31-39         ; 1-9
e = %x65 / %x45            ; e E
exp = e [ minus / plus ] 1*DIGIT
frac = decimal-point 1*DIGIT
int = zero / ( digit1-9 *DIGIT )
minus = %x2D               ; -
plus = %x2B                ; +
zero = %x30                ; 0
```
"""
    string: str

    def __post_init__(self, /) -> None:
        if self.string in _NONNUMERIC_FLOATS:
            raise JSONDecodeError(
                msg=f"JSON requires numbers, which {self.string} is not",
                doc=self.string,
                pos=0
            )
        if not _NUMBER.fullmatch(self.string):
            raise JSONDecodeError(
                msg="Something not a JSON number was passed in",
                doc=self.string,
                pos=0
            )
        pass

    @staticmethod
    def from_number(
            number: SupportsIndex | float | Decimal,
            /
    ) -> "JsonNumber":
        if isinstance(number, SupportsIndex):
            number = operator.index(number)
        if isinstance(number, float):
            number = Decimal(number)  # Exact conversion
        return JsonNumber(str(number))

    def as_float(self, /) -> float:
        return float(self.string)

    def as_fraction(self, /) -> Fraction:
        return Fraction(self.string)

    def as_decimal(self, /) -> Decimal:
        return Decimal(self.string)

    def as_int(self, /) -> int | None:
        result, must_be_zero = divmod(self.as_fraction(), 1)
        if must_be_zero:
            return None
        return result


_STRICT_DECODER = json.JSONDecoder(
    parse_int=JsonNumber,
    parse_float=JsonNumber,
    parse_constant=JsonNumber,
    strict=True
)


type Json = JsonNumber | str | bool | None | JsonArray | JsonObject


type JsonArray = tuple[Json, ...]


type JsonObject = FrozenDict[str, Json]


type _DecodeResult = (
    JsonNumber
    | str
    | bool
    | None
    | list[_DecodeResult]
    | tuple[_DecodeResult, ...]
    | dict[str, _DecodeResult]
    | FrozenDict[str, _DecodeResult]
)


type EncodeInput = (
    JsonNumber
    | SupportsIndex
    | float
    | Decimal
    | str
    | bool
    | None
    | Sequence[EncodeInput]
    | Mapping[str, EncodeInput]
)


def _to_shallow_immutable(
        value: _DecodeResult,
        /
) -> Json | tuple[_DecodeResult, ...] | FrozenDict[str, _DecodeResult]:
    if isinstance(value, list):
        return tuple(value)
    elif isinstance(value, dict):
        return FrozenDict(value)
    return value


def loads(document: str, /) -> Json:
    """Returns an immutable value and preserves numeric representations using
`JsonNumber`."""
    try:
        result: _DecodeResult = _STRICT_DECODER.decode(document)
    except RecursionError:
        raise JSONDecodeError(
            msg="JSON nested too deeply for this app to parse",
            doc=document,
            pos=0
        )
    # Convert mutable objects to immutable objects
    to_convert_stack = list[
        list[_DecodeResult]  # Convert elements
        | dict[str, _DecodeResult]  # Convert values
        | tuple[list[_DecodeResult], int]  # Replace element
        | tuple[dict[str, _DecodeResult], str]  # Replace value
    ]()
    if isinstance(result, list | dict):
        to_convert_stack.append(result)
    while to_convert_stack:
        match to_convert_stack.pop():
            case list(mut_arr):
                for idx, elem in enumerate(mut_arr):
                    if not isinstance(elem, list | dict):
                        continue
                    to_convert_stack.append((mut_arr, idx))
                    to_convert_stack.append(elem)
            case dict(mut_obj):
                for key, val in mut_obj.items():
                    if not isinstance(val, list | dict):
                        continue
                    to_convert_stack.append((mut_obj, key))
                    to_convert_stack.append(val)
            # Over-explicitness works around mypy bug
            case tuple((list(arr), int(mut_elem_idx))):
                arr[mut_elem_idx] = _to_shallow_immutable(arr[mut_elem_idx])
            case tuple((dict(obj), str(mut_elem_key))):
                obj[mut_elem_key] = _to_shallow_immutable(obj[mut_elem_key])
    result = _to_shallow_immutable(result)
    return cast(Json, result)


@typed_cache.cache
def _cached_load_from_filename(filename: AbsPath, /) -> Json:
    try:
        return loads(filename.read_text(encoding="utf-8"))
    except UnicodeDecodeError as exc:
        errors.raise_with_title_and_message(
            exc,
            title="Invalid JSON",
            message="JSON only requires applications to support UTF-8"
        )
    except JSONDecodeError as exc:
        errors.raise_with_title_and_message(
            exc,
            title="Invalid JSON",
            message=f"{filename!r} is not valid JSON:\n{exc.args[0]}"
        )


def load_from_filename(filename: StrPath, /) -> Json:
    """Returns an immutable value and preserves numeric representations using
`JsonNumber`. Cached based on absolute path."""
    return _cached_load_from_filename(files.absolute(filename))


def iterencode(
        value: EncodeInput,
        /,
        *,
        # ID->value keeps values alive so their IDs remain valid
        _memo: dict[int, object] | None = None,
) -> Iterator[str]:
    """More general, also supports `JsonNumber`, `typing.SupportsIndex`,
`decimal.Decimal`, arbitrary sequence types, and arbitrary mapping types. DOES
NOT auto-convert non-`str` mapping keys. Preserves exact values and key order,
but always uses the shortest possible ASCII representations."""
    if _memo is None:
        _memo = {}
    if id(value) in _memo:
        raise ValueError("Circular reference detected")
    _memo[id(value)] = value
    match value:
        case JsonNumber(to_yield):
            yield to_yield
        # Before number because in Python, bool <: int <: "has __index__"
        case True:
            yield "true"
        case False:
            yield "false"
        case SupportsIndex() | float() | Decimal():
            yield JsonNumber.from_number(value).string
        case str():
            yield json.dumps(value)
        case None:
            yield "null"
        case Sequence():
            yield "["
            for idx, subjson in enumerate(value):
                if idx != 0:
                    yield ","
                yield from iterencode(subjson, _memo=_memo)
            yield "]"
        case Mapping():
            yield "{"
            for idx, (key, val) in enumerate(value.items()):
                if idx != 0:
                    yield ","
                yield json.dumps(key)
                yield ":"
                yield from iterencode(val, _memo=_memo)
            yield "}"
    del _memo[id(value)]


def dump(value: EncodeInput, file: _SupportsWrite[str], /) -> None:
    for to_write in iterencode(value):
        file.write(to_write)
