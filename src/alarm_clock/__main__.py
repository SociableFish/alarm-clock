# SPDX-License-Identifier: GPL-3.0-or-later

import argparse
from collections.abc import Iterable
import dataclasses
import os
import threading
import traceback
import multiprocessing
import sys
from typing import Any, final, NoReturn

import pygame
import win32api

from alarm_clock.constants import ASSETS, WINDOW_TITLE
from alarm_clock import errors
from alarm_clock.errors import CustomErrorMessageBox
from alarm_clock import gfx
from alarm_clock import screens
from alarm_clock import single_instance


@final
@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class ParsedArgs:
    window_shown: bool


def parse_args(args: Iterable[str], /) -> ParsedArgs:
    parser = argparse.ArgumentParser(prog="ALARMCLOCK")
    parser.add_argument(
        "--hide-window",
        dest="window_shown",
        action="store_false"
    )
    namespace = parser.parse_args(args)
    return ParsedArgs(window_shown=namespace.window_shown)


def main(args: Iterable[str] = (), /) -> NoReturn:
    parsed_args: ParsedArgs = parse_args(args)
    mutex: int | None = None
    try:
        mutex = single_instance.owned_win32_mutex_handle()
        if mutex is None:
            if single_instance.send_activate_instance_event():
                sys.exit(0)
            errors.showerror_exit(
                title="Initialization error",
                message="Could not start application"
            )
        pygame.display.init()
        threading.Thread(
            target=single_instance.create_events,
            daemon=True
        ).start()
        window = pygame.Window(
            title=WINDOW_TITLE,
            size=gfx.DIMENSIONS,
            hidden=True
        )
        window.maximize()
        window.set_icon(gfx.get_image(ASSETS / "icon.ico"))
        screens.State(
            window_object=window,
            window_shown=parsed_args.window_shown
        ).event_loop()
    except FileNotFoundError as exc:
        filename: Any = exc.filename
        if not isinstance(filename, str | bytes):
            errors.showerror_exit(
                title=(
                    "FileNotFoundError from library has "
                    "invalid filename"
                ),
                message=traceback.format_exc()
            )
        if isinstance(filename, bytes):
            filename = os.fsdecode(filename)
        errors.showerror_exit(
            title="File or directory not found",
            message=f"Expected file or directory at {filename!r}"
        )
    except SystemExit:
        raise
    except BaseException as exc:
        if isinstance(exc, CustomErrorMessageBox):
            errors.showerror_exit(title=exc.title, message=exc.message)
        errors.showerror_exit(
            title="Unhandled exception!",
            message=traceback.format_exc()
        )
    finally:
        pygame.quit()
        if mutex is not None:
            single_instance.release_win32_mutex(mutex)
            win32api.CloseHandle(mutex)


if __name__ == "__main__":
    multiprocessing.freeze_support()
    main(sys.argv[1:])
