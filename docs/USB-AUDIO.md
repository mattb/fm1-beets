# USB audio routing

Beets exposes six PCM16 capture channels over its class-compliant USB interface:

| Channels | Names | Signal |
| --- | --- | --- |
| 1–2 | Master L, Master R | Existing mix, including BLEND, MASTER and mono/split routing |
| 3–4 | Deck A L, Deck A R | Deck A after its effects and mute envelope, before BLEND and MASTER |
| 5–6 | Deck B L, Deck B R | Deck B after its effects and mute envelope, before BLEND and MASTER |

Each deck currently produces mono audio, duplicated into its pair. Stems use the
engine's existing 0.9 headroom. Moving BLEND fully to one deck leaves the other
available on its separate recording channels. Muting a deck silences its stem.
Turning MASTER down silences the speaker and master pair while stems keep playing.
The deck names in this table describe the routing; they are not custom USB descriptor labels.

USB capture runs at the engine's native 44.1 kHz. USB playback from the computer
to the FM1 is disabled. Stereo analog output keeps its existing mono/split option
and MASTER behavior.

## Platform contract

Beets uses upstream `usb_audio_channels = 6` and fills the four stem channels through `plat_usb_ch` during its render. The platform supplies the master pair and converts the stream to 16-bit PCM. The app's engine still renders once.

Our custom channel-name and symmetric multichannel playback extensions have been retired. Channel ordering stays master L/R, deck A L/R, deck B L/R, but the host now shows upstream's labels or channel numbers. USB playback is disabled in Beets. See [UPSTREAM-MIGRATION.md](UPSTREAM-MIGRATION.md) for the exact changes and losses.

## Repeating hardware tests

`tools/usb-audio-validation/README.md` covers dependencies and compilation
of the CoreAudio helpers. The diagnostic checks channel ordering, tone amplitude,
isolation, alignment and continuity. It verifies the physical stream format and
USB endpoint sampling rate during recording. A requested WAV rate alone may hide
host resampling.

With Beets installed, run `tools/smoke-usb-stems.py` using the project Python venv.
It requires those compiled helpers in that validation directory. The script forces MASTER
to zero before playing, records each deck and mute/blend/split combination, then
restores controls and leaves transport stopped before releasing MASTER to the pot.
It never saves settings. It does not verify the analog signal electrically.

Hardware results and coverage limits belong in [VERIFICATION.md](VERIFICATION.md).
