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
        with screens.State(window) as state:
            state.event_loop()
    except FileNotFoundError as exc:
        filename: Any = exc.filename
        if not isinstance(filename, str | bytes):
            helpers.error_message_box_exit(
                title="FileNotFoundError from library has invalid filename",
                text=traceback.format_exc()
            )
        if isinstance(filename, bytes):
            filename = os.fsdecode(filename)
        helpers.error_message_box_exit(
            title="File or directory not found",
            text=f"Expected file or directory at {filename!r}"
        )
    except Exception as exc:
        if isinstance(exc, helpers.CustomErrorMessageBox):
            helpers.error_message_box_exit(title=exc.title, text=exc.text)
        helpers.error_message_box_exit(
            title="Unhandled exception!",
            text=traceback.format_exc()
        )
    finally:
        pygame.quit()


if __name__ == "__main__":
    main()
