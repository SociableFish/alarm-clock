import datetime as dt
import pathlib
import sys


if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
    MEIPASS = pathlib.Path(sys._MEIPASS).resolve()  # type: ignore
else:
    MEIPASS = pathlib.Path(__file__, "../../..").resolve()  # type: ignore
ASSETS = MEIPASS / "assets"
CONFIG = MEIPASS / "config.json"
MONO_WIDTH_PX = 16
FONT_HEIGHT_PX = 32
WHITESPACE = " \n\r\t"
WIDTH = 640
HEIGHT = 480
DIMENSIONS = (WIDTH, HEIGHT)
UI_PAD = 10
TEXTBOX_WIDTH = 578
TEXTBOX_HEIGHT = 152
TEXTBOX_DIMS = (TEXTBOX_WIDTH, TEXTBOX_HEIGHT)
TEXTBOX_BORDER_SIZE = 6
TEXTBOX_PAD = 6
TEXTBOX_X_TEXTOFF = 28
FACE_X_OFF = 116
TEXTBOX_LINE_SIZE = MONO_WIDTH_PX * 33
TEXTBOX_LINE_HEIGHT = 36
TIME_PER_CHAR = dt.timedelta(seconds=1) / 30
TEXTBOX_WAVE_PERIOD = dt.timedelta(seconds=1)
TEXTBOX_MAX_WAVE_SHIFT = 4
TEXTBOX_MAX_SHAKE_SHIFT = 1
TEXTBOX_WAVE_ANGLE_RAD_PER_PX = 0.02
