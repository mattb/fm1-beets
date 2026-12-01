# USB audio hardware validation

These macOS tools verify native 44.1 kHz USB audio. Capture works with Beets;
duplex playback and diagnostic MIDI commands require the muted fm1-base USB
audio diagnostic. Its loopback mode keeps the speaker and headphones silent.
The scripts do not flash firmware, save settings, or change MASTER.

Install dependencies and compile the shared CoreAudio inspector here:

```sh
brew install libusb portaudio
python3 -m venv .venv
.venv/bin/pip install numpy sounddevice mido python-rtmidi pyusb
swiftc coreaudio-inspect.swift -o coreaudio-inspect
./build-native.sh  # requires rustc; builds and runs offline callback tests
```

`coreaudio-inspect` reads physical formats and channel names in both directions.
`usb-descriptors.py --product 'FM1 USB Audio Test' --get-rate` reads the actual
USB descriptors. Capture supports GET_CUR; fixed-rate playback has no sampling
frequency control, so its descriptor and physical CoreAudio format establish
its rate. The probe never claims interfaces or detaches drivers.

Use `duplex-native` for real-time recordings. Its Rust callbacks copy samples and
record timestamps into preallocated buffers; they do not allocate, lock or log.
It uses the installed PortAudio library and adds no Rust crate dependencies.
Its PASS result covers callback capture integrity only. Run the waveform analyzer
and retain USB/CoreAudio probes to establish routing, format and continuity.

The Python `duplex.py` remains available for comparison and GC diagnostics. Its
allocating callbacks can stall under the GIL without a PortAudio error flag, so
its long-run failures cannot by themselves establish a firmware defect. It logs
cyclic GC events; `--gc-disabled` disables cyclic GC only while its streams are
active and restores the previous state afterward.

For diagnostic loopback, use the exact MIDI port listed by
`mido.get_output_names()`. macOS may retain the older name `X0X FM-1`.

```sh
.venv/bin/python diagnostic-midi.py --port 'X0X FM-1' --mode 2 --mask 63
./duplex-native --latency low --blocksize 0 --seconds 60 --output out/roundtrip
.venv/bin/python analyze.py out/roundtrip.wav --expected-peak-dbfs -18
```

Both harnesses use independent input and output callbacks because macOS exposes the
USB directions as separately clocked audio devices. They record sent and received
PCM and callback flags. Python also records physical formats, channel names and
USB descriptors automatically; collect the external probes for native runs. Startup flags in the first half-second remain in the report; steady-state
flags fail the check. The waveform analyzer also excludes that settling period. Its tone recurrence
residual detects phase discontinuities such as held, zeroed or deleted packets;
the 32-count PCM16 threshold was checked against a clean recording and injected
44-frame defects. This is waveform evidence, not proof of zero USB packet loss.
The Python harness also supports `--mask 1`, `2`, `4`, `8`, `16`, and `32`; pass
the same mask to `analyze.py` to check each route. Use `duplex.py --signal alignment` followed by
`analyze.py CAPTURE.wav --mode alignment` for shared-impulse channel alignment.

Run latency measurements only after the functional suite passes on the final
firmware. The mono test sends uniquely spaced impulses on channel 1:

```sh
./duplex-native --mono-wallclock --latency low --blocksize 0 --seconds 30 --output out/latency
.venv/bin/python analyze-wallclock.py out/latency
```

Use `--latency high` to reproduce the original conservative host policy. The
Python harness defaults to high; the native harness defaults to low.
For interactive audio, compare `--latency low --blocksize 0` on the same firmware
before changing device buffering. A numeric `--latency 0` requests the host's
minimum and is a stress test; a short passing capture does not establish stability.
The report records actual callback sizes in both directions and requested versus
reported latency. CoreAudio inspector buffer sizes are separate-process snapshots,
so do not equate them with active PortAudio client buffering without verification.

The analyzer requires exactly one received peak within 0–200 ms of each eligible
output callback, rejects missing, ambiguous, reused and extra interior pulses,
and reports minimum, median, 95th percentile and maximum delay. Pulse spacing
exceeds 200 ms; matching uses wall-clock times and does not assume a fixed sample
index offset between the two streams.

`application_wallclock_ms` retains the original output-callback entry measurement;
`application_handoff_wallclock_ms` measures from filling the output buffer to
entering the input callback. Both use `perf_counter_ns` and include host buffering
and scheduling. The report also gives descriptive sample-index lag, ADC/DAC
estimates and callback clock-mapping differences. Independent streams have
different sample origins, so their sample-index lag is not latency. CoreAudio
uses a common host clock for these timestamps; verify the recorded clock-mapping
differences before comparing across streams or using another backend. None of
these measures alone isolates firmware latency.

For Beets capture tests, use `../smoke-usb-stems.py`; its existing `capture.py`
interface remains supported. Keep the firmware hash, JSON reports and WAV files
together. These tests provide no analog electrical measurement, USB wire trace,
firmware counter proof, or iPad compatibility result.
