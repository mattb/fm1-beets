# MIDI control

Beets accepts ordinary MIDI over its existing USB MIDI and TRS MIDI input paths. No JSON or SysEx is needed to play or change settings. MIDI channel 1 addresses deck A; channel 2 addresses deck B. Other channels are ignored. The channel numbers below are human-facing, starting at 1.

| Message | Action | Values |
| --- | --- | --- |
| Note On 36–43 | Trigger slices 1–8 on this deck | Velocity 1–127 triggers; zero and Note Off do nothing |
| Program Change 0–9 | Select one of the ten loops | 0–7: Beets 1–8; 8: Amen 1; 9: Amen 2 |
| CC 20–24 | Repeat, skip, reverse, stutter, loop-switch probability | 0–127 maps to 0–100%, rounded |
| CC 25 | Deck mute | 0–63 off, 64–127 on |
| CC 26 | Probability bypass | Same switch threshold |
| CC 27 | Auto advance | Same switch threshold |
| CC 28 | Force reverse | Same switch threshold; send zero to release |
| CC 29 | Force stutter | Same switch threshold; send zero to release |
| CC 14 / 15 | First / last slice | Eight equal bins: 0–15 selects slice 1, …, 112–127 selects slice 8 |
| CC 40–47 | Enable individual slices 1–8 | Same switch threshold |
| CC 50–59 | Enable individual loops 1–10 | Same switch threshold |
| CC 7 | Master attenuation | 0 silent, 127 full; global from either channel |
| CC 16 | Internal tempo | 0–127 maps to 60–220 BPM; ignored with external clock |
| CC 17 | Blend toward B | 0–127 maps to 0–100% |
| CC 18 | Transport | 0–63 stop, 64–127 play; repeated values do not toggle/restart |
| CC 19 | Physical panel focus | 0–63 A, 64–127 B |
| CC 85 | Output routing | Off: dual mono; on: A left/B right; accepted only while stopped |
| CC 86 | Save settings | Off→on requests Save in the main loop; send zero before another press; requires stopped transport |
| CC 87 | Re-cue both decks | A value ≥64 cues each deck's first slice |
| CC 120 | All Sound Off | Stops transport, releases forced effects and immediately silences auditions |
| CC 121 | Reset controllers | Releases this deck's forced effects and restores full MIDI master |
| CC 123 | All Notes Off | Releases this deck's forced effects; does not stop a running sequencer |

Global controls are accepted on either deck channel. Notes and Program Change keep their usual roles; the Beets-specific CC assignments above are an application map, not a General MIDI instrument profile. Controllers should send absolute values. Configure switches to send 0 and 127 rather than alternate trigger pulses.

Loop, cue and range changes retain Beets' existing musical scheduling: while playing they can wait until the next eighth-note boundary. The engine normalizes crossed range ends and keeps at least one eligible slice/loop. Save uses the existing settings format, including output routing. MIDI master and forced effects are transient and reset at boot. The physical master remains a ceiling on the audible output; the USB deck stems retain their existing pre-master behavior.

MIDI Clock, Start, Continue and Stop retain the existing external-clock implementation described in [MIDI-CLOCK.md](MIDI-CLOCK.md). A transport-only controller should use CC 18; sending MIDI Start selects an external clock source and expects clock pulses.

The full ASCII JSON SysEx state stream remains available for visual feedback, including queued changes and changes made on the device. Receiving a CC does not blindly echo it back: the firmware's resulting state is authoritative. Controller-specific LED protocols and automatic CC/note feedback are not implemented by this map.

The companion's loop buttons, slice pads and dials send these same standard messages. Its More panel exposes range and eligibility. Its Source panel holds tempo, blend, master, focus, output routing, re-cue, panic and Save. Native CoreMIDI and Web MIDI pair the selected source with an unambiguous output of the same name. Demo sends no controller messages.

Run `node tests/midi-control-wasm.mjs` after a web build to check the actual firmware artifact. The test covers both deck channels, parameters, range/masks, save, routing restrictions, audible audition, master silence and panic. `tests/run-tests.sh` also runs it alongside the existing audio and persistence regressions.
