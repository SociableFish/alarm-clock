# SPDX-License-Identifier: GPL-3.0-or-later

import pygame

from alarm_clock import files
from alarm_clock.files import AbsPath, StrPath
from alarm_clock import typed_cache


pygame.mixer.init()
pygame.mixer.set_num_channels(64)


@typed_cache.cache
def _abspath_sound(filename: AbsPath, /) -> pygame.Sound:
    # To force a FileNotFoundError to include the filename
    with open(filename, "rb") as file:
        return pygame.Sound(file)


def get_sound(filename: StrPath, /) -> pygame.Sound:
    return _abspath_sound(files.absolute(filename)).copy()
