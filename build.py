import pathlib
import shutil
import subprocess


BUILD = pathlib.Path("build").resolve()
OUTPUT = pathlib.Path("dist").resolve()


def main() -> None:
    try:
        shutil.rmtree(BUILD)
    except FileNotFoundError:
        pass
    try:
        shutil.rmtree(OUTPUT)
    except FileNotFoundError:
        pass
    subprocess.run(["pyinstaller", ".spec"])
    shutil.rmtree(BUILD)
    # We handle these explicitly because pyinstaller would put them in
    # _internal, harming UX upon a user checking for these files
    pathlib.Path("COPYRIGHT").copy(OUTPUT / "COPYRIGHT")
    pathlib.Path("LICENSE").copy(OUTPUT / "LICENSE")


if __name__ == "__main__":
    main()
