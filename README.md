# UNOFFICIAL UNDERTALE ALARM CLOCK

(I will respond to takedown requests from an official source.)

## **NOTE: THERE WAS AN OFFICIAL APP, BUT DEVELOPMENT FOR THAT IS CANCELED. THIS IS NOT THAT APP.**

## USE

**The developers of this app take no responsibility if you use this as your
actual alarm clock.**

**For now, Windows is the only supported operating system.**

In the folder you download, it is `ALARMCLOCK.exe` in the `ALARMCLOCK` folder.
Other contents of the folder contain useful information about the app, but not
ultimately needed to run it.

This is an alarm clock app with the official Undertale Alarm Clock dialogues
(and some extras), alarms, a clock, a timer, and a stopwatch. Use Undertale's
controls (arrow keys, Z, X are the only buttons in use) to navigate the app.

This app is portable (no installation needed). You only need the `ALARMCLOCK`
folder, which need not be called that.

## IF AN ALARM GOES OFF

Press X to dismiss it. If you do not for 10 seconds, you will be redirected to
an alarm clock dialogue at random. (Also accessible by going to "Dialogues" on
the main menu.)

## PREPARATION AND BUILDING

To prepare the repository for building:

1. Navigate to the repository root.
1. Create a `venv` virtual environment under EXACTLY Python 3.14.6.
1. With the virtual environment activated, run `python -m pip install .`.

To build, run `python build.py` in the repository root with the virtual
environment activated, creating the `dist` folder, which is renamed and
distributed to users as the binary download.

To run from source without building, navigate to `src` and run
`python -m alarm_clock` with the virtual environment activated.