# Synchronizing instruments over BLE-MIDI

A reusable design pattern from [Fomajam](https://github.com/konsumer/fomajam):
use standard MIDI clock and transport over BLE-MIDI, preserve the sender's event
timestamps, and schedule received ticks against the audio clock with a small
latency cushion. This lets instruments follow musical timing despite uneven
Bluetooth packet delivery.

This note describes source inspected on 2026-11-01 at commit
[`acf42f3`](https://github.com/konsumer/fomajam/tree/acf42f3b12c0899d5fb6f3f22c56fe8a6119e008).
The algorithm is source-derived; no two-device Bluetooth timing measurements were
performed for this note. The implementation recommendations below distinguish
what Fomajam does from choices another project must make. Beets does not currently
implement this BLE clock path.

## Connection and musical protocol

Give one instrument authority over tempo and transport. In Fomajam, the leader
uses internal sync with clock output enabled. The follower selects Bluetooth MIDI
input and external sync. Either unit can establish the Bluetooth connection as a
central; that radio role is separate from musical leadership. The selected peer
can be saved and reconnected automatically. Fomajam supports one link at a time,
without pairing, using an open Bluetooth stack derived from Optimist and
felucca-bsp radio drivers. These are properties of this implementation, rather
than requirements for every BLE-MIDI instrument.
[Connection setup](https://github.com/konsumer/fomajam/blob/acf42f3b12c0899d5fb6f3f22c56fe8a6119e008/README.md#bluetooth-midi),
[stack integration](https://github.com/konsumer/fomajam/blob/acf42f3b12c0899d5fb6f3f22c56fe8a6119e008/platform/bt.c#L1-L21).

The musical messages are ordinary MIDI real-time messages:

| Message | Byte | Meaning |
| --- | --- | --- |
| Timing Clock | `F8` | 24 ticks per quarter note |
| Start | `FA` | Begin from the start |
| Continue | `FB` | Resume the stopped position |
| Stop | `FC` | Stop transport |

Count ticks in the instrument: six per sixteenth note, twelve per eighth note.
Fomajam uses six. Configure one clock source and prevent forwarding loops: a
follower should not send its received clock back to the leader. A reusable router
should retain the source identifier and choose output destinations explicitly.
Fomajam's send function broadcasts to USB and the active BLE link, so its manual
leader/follower settings matter.
[Clock messages](https://github.com/konsumer/fomajam/blob/acf42f3b12c0899d5fb6f3f22c56fe8a6119e008/platform/clock.c),
[sequencer ticks](https://github.com/konsumer/fomajam/blob/acf42f3b12c0899d5fb6f3f22c56fe8a6119e008/src/engine.c#L130-L181),
[output routing](https://github.com/konsumer/fomajam/blob/acf42f3b12c0899d5fb6f3f22c56fe8a6119e008/platform/fm1.c#L314-L330).

## Timestamp the intended event time

On the sender, generate clock from the audio timeline using a fractional tick
interval. At tempo `BPM`, the interval is `sample_rate × 60 / (24 × BPM)` frames.
Retain fractional frames so rounding each interval does not accumulate drift.

Attach the time at which the tick belongs in the rendered block. Fomajam calls
`midi_frame(at)` before sending; its BLE path converts that frame position into
the sender's millisecond timestamp. If several events leave in one Bluetooth
packet, their timestamps still describe their intended spacing. Keep outgoing
timestamps ordered according to BLE-MIDI's packet and wrap rules.
[Internal clock generation](https://github.com/konsumer/fomajam/blob/acf42f3b12c0899d5fb6f3f22c56fe8a6119e008/platform/clock.c#L105-L118),
[event timestamp conversion](https://github.com/konsumer/fomajam/blob/acf42f3b12c0899d5fb6f3f22c56fe8a6119e008/platform/fm1.c#L314-L328).

## Map the sender's timestamps to local deadlines

BLE-MIDI carries a 13-bit millisecond timestamp, which wraps every 8,192 ms. The
two devices have different clock origins. A packet's arrival time also includes
radio delivery delay, which varies between packets.

Fomajam estimates a baseline difference using the quickest observed delivery.
For each received event, its `bt_when()` mapping works as follows:

1. Read the local millisecond clock and a local high-resolution timer together.
2. Compute the difference between local milliseconds and the remote timestamp,
   modulo 8,192.
3. Initialize the baseline from the first message. A difference earlier than the
   baseline under modular comparison becomes the new baseline.
4. Otherwise age the baseline upward by 1 ms after more than 2 seconds without a
   reset of that aging timer. This permits gradual clock drift and changes in
   the delivery baseline.
5. Treat the amount above the baseline as delivery lateness. Fomajam caps this
   correction at 50 ms.
6. Form a local high-resolution deadline:

   `deadline = arrival_time − lateness + scheduling_cushion`

Fomajam's cushion is **6 ms**. That and the 50 ms correction cap are tuning choices
in this source, not guarantees provided by Bluetooth.
[Complete mapping](https://github.com/konsumer/fomajam/blob/acf42f3b12c0899d5fb6f3f22c56fe8a6119e008/platform/bt.c#L76-L99).

For example, suppose the sender timestamps three ticks 20 ms apart:

| Sender timestamp | Local arrival | Lateness above baseline | Local deadline with 6 ms cushion |
| --- | --- | --- | --- |
| 1,000 ms | 2,003 ms | 0 ms | 2,009 ms |
| 1,020 ms | 2,027 ms | 4 ms | 2,029 ms |
| 1,040 ms | 2,043 ms | 0 ms | 2,049 ms |

Arrival gaps are 24 ms and 16 ms; scheduled gaps are 20 ms and 20 ms. The second
tick waits only 2 ms after arrival, while the others wait 6 ms. This is how a
small delay can improve timing consistency.

The baseline includes the minimum observed delivery delay as well as the clock
origin difference. A one-way observation cannot separate those quantities. This
method reduces delivery jitter; it does not establish zero-lag alignment between
the devices. If a packet arrives after its deadline, the cushion cannot recover
that lost time. Choose and measure a late-event policy.

Use wrap-aware arithmetic throughout. A signed 13-bit difference cannot order
changes larger than half its 8,192 ms period unambiguously. Preserve a continuous
local time reference and track connection epochs; a long gap alone need not break
the mapping if both clocks keep running. For another project, reset or reacquire
the mapping after a disconnect, source change or silence that makes the remote
clock's continuity uncertain. Give each connected peer its own state. These are
adaptation requirements; `bt_when()` itself keeps static mapping state and does
not show an explicit reconnect reset.

## Deliver deadlines to the audio scheduler

Keep the Bluetooth callback short: decode, calculate a deadline, and enqueue the
message with its source and deadline in fixed storage. Fomajam uses a BLE input
ring, drains it from a timer interrupt, and passes clock messages to a common
clock queue. The audio side consumes those events before rendering a block.
[Receive path](https://github.com/konsumer/fomajam/blob/acf42f3b12c0899d5fb6f3f22c56fe8a6119e008/platform/bt.c#L94-L138).

The scheduler must leave future events pending, convert due timestamps into
positions within an audio block, and handle late events predictably. Fomajam
clamps overdue events to the start of the block. Its clock helper deliberately
uses the previous block's time window, adding one block of latency; its engine
then processes events in 32-frame chunks. The 6 ms cushion is therefore only one
component of the complete audible delay. Millisecond BLE timestamps and engine
processing granularity also limit timing precision.
[Block scheduling](https://github.com/konsumer/fomajam/blob/acf42f3b12c0899d5fb6f3f22c56fe8a6119e008/platform/clock.c#L1-L8),
[deadline consumption](https://github.com/konsumer/fomajam/blob/acf42f3b12c0899d5fb6f3f22c56fe8a6119e008/platform/clock.c#L76-L102),
[engine event handling](https://github.com/konsumer/fomajam/blob/acf42f3b12c0899d5fb6f3f22c56fe8a6119e008/src/engine.c#L298-L335).

For another firmware base, keep three responsibilities small and separate:

- The transport maps timestamps and carries source identity.
- A common clock scheduler delivers ticks and transport changes to the engine.
- The instrument counts ticks, changes position and generates sound.

Give each queue a defined producer and consumer. Serialize multiple producers or
use separate input queues. Use the platform's required memory-ordering rules;
`volatile` alone does not make a queue safe on every processor. Bound queue sizes
and decide what happens on overflow. Keep allocation, blocking work and UI calls
out of receive interrupts and audio rendering.

## Smooth the tempo estimate without moving the beat

Fomajam smooths the measured tick interval over roughly one beat for its tempo
estimate. Its displayed BPM has additional hysteresis. Sequencer advancement
still follows received ticks; it does not run from rounded display values.
[Tempo estimate](https://github.com/konsumer/fomajam/blob/acf42f3b12c0899d5fb6f3f22c56fe8a6119e008/platform/clock.c#L55-L67),
[display hysteresis](https://github.com/konsumer/fomajam/blob/acf42f3b12c0899d5fb6f3f22c56fe8a6119e008/src/main.c#L691-L710).

Decide clock-loss behavior explicitly. Fomajam clears the tempo estimate after a
second without a followed tick; that code alone does not issue a transport Stop.
A new instrument must choose whether to stop, hold, or free-run, and how to resume
without an unexpected jump. Start, Continue and Stop need separate handling.
This approach synchronizes musical events; audio sample clocks remain independent.

## Verify on two physical instruments

Start with one leader and one follower playing a transient on the same beat.
Record both audio outputs into two channels of one recorder or audio interface,
so their measured timing shares a clock. Report mean offset, variation around
that offset, long-term drift and missed beats separately.

Repeat across the intended tempo range, tempo changes, Start/Continue/Stop,
reconnects, radio interference and realistic audio/UI load. Cover timestamp and local-timer wrap,
long gaps, packet batching, late events, queue overflow, source changes and clock
forwarding loops with deterministic tests. Tune the cushion against measured
arrival jitter and deadline misses, then confirm the resulting audible offset.

Fomajam includes Mac tools for testing each BLE role and sending MIDI clock. They
are useful building blocks for a harness; a direct two-instrument audio recording
is needed to characterize musical synchronization on the intended hardware.
[Test tools](https://github.com/konsumer/fomajam/blob/acf42f3b12c0899d5fb6f3f22c56fe8a6119e008/test/ble/README.md).

The reusable idea is a standard musical protocol with preserved event timestamps,
a small adaptive clock mapping, and bounded delivery into the audio engine. Copy
that structure, measure its timing, and keep device-specific connection and radio
work in the transport layer. The linked implementation carries GPL-3.0-only
headers; this note explains its design rather than reproducing its source code.
