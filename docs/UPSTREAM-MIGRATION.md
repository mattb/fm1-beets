# Upstream fm1-base migration — 2026-11-30

Beets now pins unmodified fm1-base `0a31f39f6cf4d263e34debda6ebf03375c799ffb` from `charlesvestal/fm1-base` main. Its BSP is upstream `7a9d4da25e966b7635b6282f6da87025a4568e7e` from `hugelton/felucca-bsp`. Neither dependency needs a local patch or a personal fork.

The old Beets integration was fm1-base `25edf3c`. Its history remains under the local base ref `archive/beets-usb-audio-multichannel-20261130`; the firmware worktree's previous committed tip is under `archive/usb-audio-multichannel-20261130`. The old local builder patch was saved in the base's Git stash before switching. These archives are historical references and are not build dependencies.

## What stays

Beets still records six USB channels at 44.1 kHz: master L/R, deck A duplicated L/R and deck B duplicated L/R. Its engine renders once. The app writes stems through upstream `plat_usb_ch`; upstream supplies the master pair. USB playback remains disabled in Beets. The mono/split analog setting, saved settings, samples, musical scheduling, standard MIDI control map and ASCII JSON SysEx schema remain.

The WASM companion bridge stays in the Beets app. Its build now packages upstream's modular AudioWorklet dependencies too. The simulator-only USB inspection exports are app-owned and expose the upstream master/stem buffer to the existing regression tests.

## What we deliberately drop

| Old branch feature | Current behavior |
| --- | --- |
| Custom channel names: Master L/R, Deck A L/R, Deck B L/R | Six channels remain in that order, but the host uses upstream's channel labels/numbers. Our naming extension is gone. |
| Arbitrary named multichannel capture/playback configuration and prototype callbacks | Replaced by upstream's public APIs. The old `usb_audio_capture_channels`, `usb_audio_playback_channels` and callback contracts are not carried forward. Upstream's computer-to-app audio route is a separate API; Beets does not enable playback. |
| Atomic, whole-frame nonblocking SysEx enqueue | Uses upstream `plat_sysex_send`. It can wait for queue space, up to its documented timeout. The old nonblocking scheduling/CPU guarantees no longer apply. Serialization remains outside the audio interrupt. |
| Custom read-only-base/separate-app Docker mount patch | Removed. Builds use upstream's container implementation and common-root mounts. |
| Fork-specific base diagnostics and test helpers | Archived with the branch. Historical hardware evidence describes the old build, not this migration. |

Upstream's default SysEx queue is smaller than one Beets state frame, so a whole-frame capacity preflight would prevent every snapshot. We use upstream's normal sender, accepting its wait behavior rather than retaining our ring-size patch. The full ASCII JSON protocol remains usable, but its previous nonblocking performance evidence is historical.

## What becomes available

The dependency adds raw USB-host MIDI with cable numbers and SysEx for controllers such as Launchpads, newer USB audio routing/formats, Ableton Link/networking options, mirror resync and backup improvements, newer-panel support and an optional open compiler. These options are not automatically enabled. Beets still leaves USB host, Bluetooth, Link and USB playback disabled until their app integration is implemented and tested.

## Validation

Firmware, native host and WASM builds pass. The Beets regression suite passes with its six-channel test reading upstream's actual 16-bit master/stem buffer. Standard MIDI, samples, split output, persistence, legacy saves, telemetry framing and ordering pass. The display's actual AudioWorklet runtime test passes with the new firmware and modular worklet files: Amen 1/2 selection, MIDI parameter updates, PCM on Play and silence on Stop.

Physical FM1 enumeration, channel labels, audio timing and USB-host operation have not been retested for this revision. The device has not been flashed as part of this migration. Previous physical multichannel measurements must not be presented as measurements of this new upstream build.

Chrome smoke check on this upstream build also passed: Amen 1/2 selection, playback, held Mute, probability dragging, continuing telemetry and a clean Stop with zero output. No console errors were observed. This confirms the browser path, not physical USB hardware.
