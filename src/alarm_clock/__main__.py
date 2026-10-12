# SPDX-License-Identifier: GPL-3.0-or-later

import os
import traceback
from typing import Any, NoReturn

import pygame

from alarm_clock.constants import ASSETS
from alarm_clock import errors
from alarm_clock.errors import CustomErrorMessageBox
from alarm_clock import gfx
from alarm_clock import screens


def main() -> NoReturn:
    try:
        pygame.display.init()
        window = pygame.Window(
            title="UNOFFICIAL Undertale Alarm Clock",
            size=gfx.DIMENSIONS
        )
        window.set_icon(gfx.get_image(ASSETS / "icon.ico"))
        screens.State(window_object=window, window_shown=True).event_loop()
    except FileNotFoundError as exc:
        filename: Any = exc.filename
        if not isinstance(filename, str | bytes):
            errors.showerror_exit(
                title="FileNotFoundError from library has invalid filename",
                message=traceback.format_exc()
            )
        if isinstance(filename, bytes):
            filename = os.fsdecode(filename)
        errors.showerror_exit(
            title="File or directory not found",
            message=f"Expected file or directory at {filename!r}"
        )
    except Exception as exc:
        if isinstance(exc, CustomErrorMessageBox):
            errors.showerror_exit(title=exc.title, message=exc.message)
        errors.showerror_exit(
            title="Unhandled exception!",
            message=traceback.format_exc()
        )
    finally:
        pygame.quit()


if __name__ == "__main__":
    main()
