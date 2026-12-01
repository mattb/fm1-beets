#!/usr/bin/env python3
"""Connect a Mini/Pro MK3 and Beets FM1 through the Mac's USB MIDI ports.

The firmware owns the layout and LED state. This relay only changes the MIDI
channel to/from 16. Ctrl-C restores the Launchpad's previous operating mode.
"""
import argparse
from contextlib import ExitStack
import json
import time
import mido


class Bridge:
    def __init__(self, stack, fm1='X0X FM-1', model='mini'):
        self.profile = 1 if model == 'mini' else 2
        token = 'LPMiniMK3 MIDI' if self.profile == 1 else 'LPProMK3 MIDI'
        self.lp_in = stack.enter_context(mido.open_input(next(n for n in mido.get_input_names() if token in n)))
        self.lp_out = stack.enter_context(mido.open_output(next(n for n in mido.get_output_names() if token in n)))
        self.fm_in = stack.enter_context(mido.open_input(fm1))
        self.fm_out = stack.enter_context(mido.open_output(fm1))
        self.header = [0, 32, 41, 2, 13 if self.profile == 1 else 14]
        self.lp_out.send(mido.Message('sysex', data=self.header + [14 if self.profile == 1 else 0]))
        time.sleep(.2)
        replies = [list(m.data) for m in self.lp_in.iter_pending() if m.type == 'sysex']
        if self.profile == 1:
            modes = [d[6] for d in replies if d[:6] == self.header + [14] and len(d) == 7]
            self.restore = [14, modes[-1]] if modes else None
        else:
            layouts = [d[6:] for d in replies if d[:6] == self.header + [0] and len(d) == 9]
            self.restore = [0, *layouts[-1]] if layouts else None
        if self.restore is None:
            raise RuntimeError('Launchpad mode/layout readback missing')
        stack.callback(self.close)
        self.lp_out.send(mido.Message('sysex', data=self.header + [14, 1]))
        self.heartbeat = 0
        self.state = None
        self.leds = {}
        self.presses = []

    def close(self):
        # Cleanup each device independently if one has been unplugged.
        try:
            self.fm_out.send(mido.Message('control_change', channel=15, control=119, value=0))
        finally:
            for row in range(1, 10):
                for col in range(1, 10):
                    self.lp_out.send(mido.Message('note_on', note=row*10+col, velocity=0))
            self.lp_out.send(mido.Message('sysex', data=self.header + self.restore))

    def pump(self, seconds=.01):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if time.monotonic() - self.heartbeat > .5:
                self.fm_out.send(mido.Message('control_change', channel=15, control=119, value=self.profile))
                self.heartbeat = time.monotonic()
            for msg in self.lp_in.iter_pending():
                if msg.type in ('note_on', 'note_off', 'control_change'):
                    self.presses.append({'ms': round(time.monotonic()*1000), 'bytes': msg.bytes()})
                    print('PAD', msg, flush=True)
                    self.fm_out.send(msg.copy(channel=15))
            for msg in self.fm_in.iter_pending():
                if msg.type == 'note_on' and msg.channel == 15:
                    self.leds[msg.note] = msg.velocity
                    self.lp_out.send(msg.copy(channel=0))
                elif msg.type == 'sysex' and bytes(msg.data).startswith(b'\x7dBEETS\x01'):
                    obj = json.loads(bytes(msg.data)[7:])
                    if obj['type'] == 'state':
                        self.state = obj
            time.sleep(.002)

    def key(self, note, on):
        """Inject a logical press for tests; does not exercise a pad switch."""
        self.fm_out.send(mido.Message('note_on', channel=15, note=note, velocity=127 if on else 0))
        self.pump(.12)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--fm1', default='X0X FM-1')
    p.add_argument('--model', choices=['mini', 'pro'], default='mini')
    p.add_argument('--seconds', type=float, default=0)
    a = p.parse_args()
    with ExitStack() as stack:
        b = Bridge(stack, a.fm1, a.model)
        print('Connected. Right side: A, B, Play, Bypass, Full range, Cue, Reverse, Stutter.', flush=True)
        until = time.monotonic() + a.seconds if a.seconds else float('inf')
        try:
            while time.monotonic() < until:
                b.pump(.1)
        except KeyboardInterrupt:
            pass


if __name__ == '__main__':
    main()
