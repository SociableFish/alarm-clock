# SPDX-License-Identifier: GPL-3.0-or-later

import os
import traceback
from typing import Any, NoReturn

import pygame

from alarm_clock import constants
from alarm_clock import helpers
from alarm_clock import screens


def main() -> NoReturn:
    try:
        pygame.display.init()
        window: pygame.Surface = pygame.display.set_mode(
            constants.DIMENSIONS,
            vsync=True
        )
        pygame.display.set_icon(helpers.get_image(
            constants.ASSETS / "icon.ico"
        ))
        pygame.display.set_caption("UNOFFICIAL Undertale Alarm Clock")
        screens.State(window).event_loop()
    except FileNotFoundError as exc:
        filename: Any = exc.filename
        if not isinstance(filename, str | bytes):
            helpers.showerror_exit(
                title="FileNotFoundError from library has invalid filename",
                message=traceback.format_exc()
            )
        if isinstance(filename, bytes):
            filename = os.fsdecode(filename)
        helpers.showerror_exit(
            title="File or directory not found",
            message=f"Expected file or directory at {filename!r}"
        )
    except Exception as exc:
        if isinstance(exc, helpers.CustomErrorMessageBox):
            helpers.showerror_exit(title=exc.title, message=exc.message)
        helpers.showerror_exit(
            title="Unhandled exception!",
            message=traceback.format_exc()
        )
    finally:
        pygame.quit()


if __name__ == "__main__":
    main()
