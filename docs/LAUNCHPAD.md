# Launchpad controllers

Beets supports the Launchpad Mini MK3 and Pro MK3 in Programmer mode. The FM1
owns the controls and LED state. LEDs show the resulting state, including edits
made on the FM1, rather than echoing the last pad press.

## Layout

The [original Norns Beets grid](https://github.com/mattb/beets/blob/226c2b892658bf7418555677a6a5aeab6fb3cfc6/lib/libbeets.lua#L711)
uses an 8×8 area for each voice. A Launchpad displays one voice at a time.
The top two buttons down its right edge select A (green) or B (blue).

| Grid row, from the top | Controls |
| --- | --- |
| 1 | Eight slices: hold two endpoints to set a range; tap the same slice twice to lock it |
| 2 | Eight original loops |
| 3 | Shift at column 1; Amen 1 and 2 at columns 6 and 7; auto-advance at column 8 |
| 4–8, columns 1–5 | Repeat, skip, reverse, stutter, loop-switch probability |
| Bottom right | Mute, toggled when released |

Each probability column runs from 100% at row 4 through 75%, 50%, 25%, to 0%
at the bottom. Hold Shift and press a slice or loop to toggle its eligibility.
The current loop stays eligible. A single slice tap leaves the range intact;
it does not audition a slice. These gestures follow the original Norns code.

The right-side buttons, from top to bottom, are A, B, Play/Stop, mutation bypass,
full slice range, cue the current voice, hold reverse, hold stutter. Switching
voices releases held modifiers. The two Amen cells and these side controls are
FM1 additions in otherwise unused space.

## Both devices connected to a Mac

Connect the FM1 and Launchpad to the Mac, then run from this repository:

```sh
.venv/bin/python tools/launchpad-bridge.py
# For a Pro MK3:
.venv/bin/python tools/launchpad-bridge.py --model pro
```

Ctrl-C exits and restores the Launchpad's prior mode/layout. The relay uses the
Launchpad's **MIDI** port, rather than DAW or DIN. It forwards pad/button messages
to FM1 channel 16 and forwards firmware LED messages back on channel 1.
Ordinary Beets MIDI control remains on channels 1 and 2.

Channel 16 CC119 selects the relay profile: 0 off, 1 Mini, 2 Pro. The relay sends
it every half-second. After two seconds without that heartbeat the firmware
releases held controls and disables the relay profile. Transport keeps running.
This is a transport adapter; the layout is implemented once in the firmware.

## Direct FM1 USB host

The build enables upstream fm1-base USB MIDI host support. While stopped, hold
**EDIT** and press **SAVE** to switch USB roles. The chord does not save settings.
Repeat it to return to USB device mode. The FM1 always boots in device mode.

Use a **powered hub or suitable powered adapter**: the FM1 supplies no USB power.
Host mode uses the connected controller's product name to select the profile
and enters Programmer mode automatically. The Mini uses USB MIDI cable 1; the
Pro uses cable 0. Other cables are ignored. Leaving host mode sends the controller
back to Live mode before changing roles.

While hosting a controller, the FM1 USB port cannot also supply computer USB
audio, MIDI, or the visualizer feed. Unplugging a controller releases its held
controls. Reconnecting repaints its LEDs.

## Verification

`tests/run-tests.sh` includes actual firmware WASM tests of both voices' Norns
gestures and a native host scenario for both controller profiles, cable
selection, mode commands, disconnect cleanup, role switching and device-mode
boot. These simulate the platform; they do not validate USB host wiring.

With the Mini and FM1 attached to a Mac, the optional hardware tools are:

```sh
# Requires ffmpeg, Pillow and numpy in addition to the MIDI dependencies.
.venv/bin/python tools/test-launchpad-camera.py
.venv/bin/python tools/smoke-launchpad.py
```

The first tool calibrates the webcam using four coloured corner LEDs, then
photographs and checks each of the 64 grid LEDs. Keep the camera still for the
second tool: it uses that calibration to check firmware-driven probability LEDs
on both voices. It also injects logical pad gestures into the real FM1 and checks
its JSON telemetry. It mutes the analog master during tests, restores musical
settings without saving, and leaves transport stopped.

Neither tool presses physical switches. Physical pad scanning needs manual
presses with the relay running. The Pro MK3 and direct FM1 USB-host connection
also need hardware validation; the current setup has a Mini and no powered hub.

Protocol references: [Mini MK3 programmer guide](https://fael-downloads-prod.focusrite.com/customer/prod/s3fs-public/downloads/Launchpad%20Mini%20-%20Programmers%20Reference%20Manual.pdf),
[Pro MK3 programmer guide](https://fael-downloads-prod.focusrite.com/customer/prod/s3fs-public/downloads/LPP3_prog_ref_guide_200415.pdf).
