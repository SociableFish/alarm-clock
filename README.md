# UNOFFICIAL UNDERTALE ALARM CLOCK

## **NOTE: THERE WAS AN OFFICIAL APP, BUT DEVELOPMENT FOR THAT IS CANCELED. THIS IS NOT THAT APP.**

## USE

**For now, Windows is the only supported operating system.**

In the folder you download, it is `ALARMCLOCK.exe` in the `ALARMCLOCK` folder.
Other contents of the folder contain useful information about the app, but not
ultimately needed to run it.

This is an alarm clock app with the official Undertale Alarm Clock dialogues
(and some extras), alarms, a clock, a timer, and a stopwatch. Use Undertale's
controls (arrow keys, Z, X) to navigate the app.

This app is portable (no installation needed). You only need the `ALARMCLOCK`
folder, which need not be called that.

## PREPARATION AND BUILDING

To prepare the repository for building:

1. Navigate to the repository root.
1. Create a `venv` virtual environment under EXACTLY CPython 3.14.6.
1. With the virtual environment activated, run `python3.14 -m pip install .`.

To build, run `python3.14 build.py` in the repository root with the virtual
environment activated, creating the `dist` folder, which is renamed and
distributed to users as the binary download.

To run from source without building, navigate to `src` and run
`python3.14 -m alarm_clock` with the virtual environment activated.

## CONTRIBUTIONS

This project does not accept external contributions.