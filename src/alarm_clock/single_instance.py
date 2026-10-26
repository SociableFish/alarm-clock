# SPDX-License-Identifier: GPL-3.0-or-later

import ctypes
import datetime as dt
import enum
import multiprocessing.connection as mc
import os
import time
from typing import NoReturn

import pygame
import win32api
import win32event

from alarm_clock.constants import APP_IDENTITY
from alarm_clock import errors
from alarm_clock.time_utils import TimePoint


# pywin32 lacks the function AllowSetForegroundWindow
_user32 = ctypes.WinDLL("user32", use_last_error=True)


_AllowSetForegroundWindow = _user32.AllowSetForegroundWindow  # type: ignore
_AllowSetForegroundWindow.argtypes = [ctypes.c_uint32]
_AllowSetForegroundWindow.restype = ctypes.c_int


def _grant_foreground() -> bool:
    ASFW_ANY = 0xFFFFFFFF
    return bool(_AllowSetForegroundWindow(ASFW_ANY))


SHOW_INSTANCE_EVENT = pygame.event.custom_type()


@enum.unique
class _Message(bytes, enum.Enum):
    """Recognized messages for IPC."""
    SHOW_INSTANCE = b"SHOW_INSTANCE"


_MESSAGE_MAX_LEN = max(max(map(len, _Message)), 64)


_MAX_DELAY = dt.timedelta(seconds=5)


def _try_recv_bytes(
        connection: mc.Connection,
        maxlength: int | None = None,
        /
) -> bytes | None:
    try:
        return connection.recv_bytes(maxlength)
    except (EOFError, OSError):
        return None


def _failed_init() -> NoReturn:
    errors.raise_with_title_and_message(
        RuntimeError("Program initialization failed"),
        title="Error!",
        message="Program initialization failed"
    )


def owned_win32_mutex_handle() -> int | None:
    handle: int = win32event.CreateMutex(  # type: ignore
        None,  # type: ignore
        False,
        rf"Local\{APP_IDENTITY}"
    ).Detach()
    if not handle:
        _failed_init()
    to_close: bool = True
    try:
        result = win32event.WaitForSingleObject(handle, 0)
        if result in (win32event.WAIT_OBJECT_0, win32event.WAIT_ABANDONED):
            to_close = False
            return handle
        elif result == win32event.WAIT_TIMEOUT:
            return None
        _failed_init()
    except OSError:
        _failed_init()
    finally:
        if to_close:
            win32api.CloseHandle(handle)


def release_win32_mutex(handle: int, /) -> None:
    if not handle:
        return
    win32event.ReleaseMutex(handle)


def create_events() -> NoReturn:
    """Run in a daemonic thread."""
    pipe_name: str = rf"\\.\pipe\{APP_IDENTITY}"
    try:
        while True:
            with mc.Listener(address=pipe_name, family="AF_PIPE") as listener:
                while True:
                    try:
                        connection = listener.accept()
                    except OSError:
                        break
                    with connection:
                        message = _try_recv_bytes(
                            connection,  # type: ignore
                            _MESSAGE_MAX_LEN
                        )
                    if message is None or message not in _Message:
                        continue
                    match _Message(message):
                        case _Message.SHOW_INSTANCE:
                            pygame.event.post(
                                pygame.Event(SHOW_INSTANCE_EVENT)
                            )
    except Exception:
        errors.showerror_exit(
            title="Internal error",
            message="Restarting ALARMCLOCK.exe may fix it.",
            exiter=os._exit
        )


def send_activate_instance_event() -> bool:
    pipe_name: str = rf"\\.\pipe\{APP_IDENTITY}"
    deadline: TimePoint = TimePoint.now() + _MAX_DELAY
    backoff = dt.timedelta(milliseconds=25)
    for _ in range(10):
        try:
            with mc.Client(address=pipe_name, family="AF_PIPE") as connection:
                _grant_foreground()
                connection.send_bytes(_Message.SHOW_INSTANCE)
            return True
        except OSError:
            if TimePoint.now() > deadline:
                return False
            time.sleep(backoff.total_seconds())
            backoff = min(backoff * 2, _MAX_DELAY)
    return False
