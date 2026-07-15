import pathlib
import shutil
import subprocess
import sys
from typing import NoReturn


BUILD = pathlib.Path("build").resolve()
OUTPUT = pathlib.Path("dist").resolve()
NOT_IN_INTERNAL = ("COPYRIGHT", "CREDITS", "LICENSES")


def main() -> NoReturn:
    try:
        shutil.rmtree(BUILD)
    except FileNotFoundError:
        pass
    try:
        shutil.rmtree(OUTPUT)
    except FileNotFoundError:
        pass
    success: bool = not subprocess.run(["pyinstaller", ".spec"]).returncode
    try:
        shutil.rmtree(BUILD)
    except FileNotFoundError:
        pass
    if not success:
        try:
            shutil.rmtree(OUTPUT)
        except FileNotFoundError:
            pass
        sys.exit(1)
    # We handle these explicitly because pyinstaller would put them in
    # _internal, harming UX upon a user checking for these
    for file_or_folder in NOT_IN_INTERNAL:
        pathlib.Path(file_or_folder).copy(OUTPUT / file_or_folder)
    sys.exit(0)


if __name__ == "__main__":
    main()
