#!/usr/bin/env python3
"""Muted hardware control/LED test through a Mac relay, with webcam evidence.

Injects logical presses, validates FM1 telemetry and photographs the real LEDs.
Physical switch scanning and direct USB host wiring need separate tests.
Restores the initial musical settings without saving; leaves transport stopped.
"""
import argparse
from contextlib import ExitStack
import importlib.util
import json
from pathlib import Path
import subprocess
import time
import mido
import numpy as np
from PIL import Image

spec = importlib.util.spec_from_file_location('bridge', Path(__file__).with_name('launchpad-bridge.py'))
bridge = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bridge)
p = argparse.ArgumentParser(description=__doc__)
p.add_argument('--camera', default='0')
p.add_argument('--model', choices=['mini', 'pro'], default='mini')
p.add_argument('--output', default='build/tests/launchpad-hardware')
a = p.parse_args()
dest = Path(a.output).resolve()
dest.mkdir(parents=True, exist_ok=True)
(dest / 'results.json').unlink(missing_ok=True)
checks = []

with ExitStack() as stack:
    b = bridge.Bridge(stack, model=a.model)
    def cc(n, v, d=0):
        b.fm_out.send(mido.Message('control_change', channel=d, control=n, value=v))
        b.pump(.15)
    def tap(n):
        b.key(n, 1)
        b.key(n, 0)
    def check(condition, label):
        assert condition, label
        checks.append(label)
    b.pump(1.5)
    assert b.state, 'No Beets telemetry'
    original = b.state
    cc(18, 0)
    cc(7, 0)
    capture = subprocess.Popen([
        'ffmpeg', '-hide_banner', '-loglevel', 'error', '-f', 'avfoundation',
        '-pixel_format', 'uyvy422', '-framerate', '30', '-video_size', '1280x720',
        '-i', a.camera + ':none', '-vf', 'fps=5', '-y', str(dest / 'frame-%06d.jpg')],
        stdout=subprocess.DEVNULL, stderr=(dest / 'camera.log').open('w'))
    def photo(name):
        b.pump(.85)
        frames = sorted(dest.glob('frame-*.jpg'))
        assert len(frames) >= 3, 'Camera unavailable'
        path = dest / (name + '.jpg')
        path.write_bytes(frames[-2].read_bytes())
        return np.asarray(Image.open(path), dtype=float)
    try:
        b.pump(3)
        for d in range(2):
            tap(79 if d else 89)
            check(b.state['ui']['focus'] == d, f'deck {d} focus')
            for x in range(5):
                for y in range(3, 8):
                    tap((8-y)*10+x+1)
                    check(list(b.state['lanes'][d]['probability'].values())[x] == (7-y)*25,
                          f'deck {d} probability {x} = {(7-y)*25}')
            for i in range(8):
                tap(71+i)
                check(b.state['lanes'][d]['loop'] == i, f'deck {d} loop {i}')
            old_mask = b.state['lanes'][d]['loop_mask']
            b.key(61, 1); tap(71); b.key(61, 0)
            check(b.state['lanes'][d]['loop_mask'] == old_mask ^ 1, 'Shift loop eligibility')
            for note, field in [(68, 'auto_next'), (59, 'bypass')]:
                old = b.state['lanes'][d][field]
                tap(note)
                check(b.state['lanes'][d][field] == 1-old, f'{field} toggle')
                tap(note)
            tap(66)
            check(b.state['lanes'][d]['loop'] == 8, f'deck {d} Amen 1')
            tap(67)
            check(b.state['lanes'][d]['loop'] == 9, f'deck {d} Amen 2')
            tap(49)
            tap(83)
            check(b.state['lanes'][d]['first'] == 0 and b.state['lanes'][d]['last'] == 7, 'single tap preserves range')
            tap(83)
            check(b.state['lanes'][d]['first'] == b.state['lanes'][d]['last'] == 2, 'double tap locks slice')
            b.key(82, 1); b.key(86, 1)
            check((b.state['lanes'][d]['first'], b.state['lanes'][d]['last']) == (1, 5), 'chord range')
            b.key(82, 0); b.key(86, 0)
            old = b.state['lanes'][d]['slice_mask']
            b.key(61, 1); tap(84); b.key(61, 0)
            check(b.state['lanes'][d]['slice_mask'] == old ^ 8, 'Shift eligibility')
            mute = b.state['lanes'][d]['muted']
            b.key(18, 1)
            check(b.state['lanes'][d]['muted'] == mute, 'mute waits for release')
            b.key(18, 0)
            check(b.state['lanes'][d]['muted'] == 1-mute, 'mute toggles on release')
            b.key(29, 1); b.key(19, 1)
            check(b.state['lanes'][d]['force_reverse'] and b.state['lanes'][d]['force_stutter'], 'momentary effects on')
            b.key(29, 0); b.key(19, 0)
            check(not b.state['lanes'][d]['force_reverse'] and not b.state['lanes'][d]['force_stutter'], 'momentary effects released')
            tap(51)
            lit = photo(f'deck-{d}-repeat-100')
            tap(11)
            dark = photo(f'deck-{d}-repeat-0')
            check(b.leds[51] == 1 and b.leds[11] == (45 if d else 21), 'LED cache follows probability')
            # Calibrated upper-left probability pad is four rows down from note81.
            calibration = json.loads(Path('build/tests/launchpad-camera/results.json').read_text())
            matrix, target = [], []
            for (u,v), n in zip([(0,0),(7,0),(0,7),(7,7)],[81,88,11,18]):
                x,y = calibration['corners_xy'][str(n)]
                matrix.extend([[u,v,1,0,0,0,-u*x,-v*x],[0,0,0,u,v,1,-u*y,-v*y]])
                target.extend([x,y])
            h = np.append(np.linalg.solve(matrix,target),1).reshape(3,3)
            xy = h @ [0,3,1]; x,y = np.round(xy[:2]/xy[2]).astype(int)
            patch = (slice(y-8,y+9),slice(x-10,x+11))
            channel = 1 if d == 0 else 2
            color_lit = (lit[patch][:,:,channel]-lit[patch][:,:,0]).mean()
            color_dark = (dark[patch][:,:,channel]-dark[patch][:,:,0]).mean()
            check(color_lit-color_dark > 15, f'camera sees deck {d} probability LED change')
            cc(20, 64, d)
            check(b.leds[31] == (45 if d else 21) and b.leds[51] == 1,
                  'ordinary MIDI control updates controller LEDs')
        tap(69)
        check(b.state['playing'] == 1, 'transport starts')
        b.pump(.5)
        photo('playing')
        tap(69)
        check(b.state['playing'] == 0, 'transport stops')
    finally:
        capture.terminate(); capture.wait(timeout=10)
        for frame in dest.glob('frame-*.jpg'): frame.unlink()
        cc(120, 0)
        # Restore state through the documented standard MIDI controls; no Save.
        for d, lane in enumerate(original['lanes']):
            b.fm_out.send(mido.Message('program_change', channel=d, program=lane['loop']))
            cc(14, lane['first']*16, d); cc(15, lane['last']*16, d)
            for i, value in enumerate(lane['probability'].values()): cc(20+i, round(value*127/100), d)
            for n, field in [(25,'muted'),(26,'bypass'),(27,'auto_next')]: cc(n, lane[field]*127, d)
            for i in range(8): cc(40+i, 127 if lane['slice_mask']>>i&1 else 0, d)
            for i in range(10): cc(50+i, 127 if lane['loop_mask']>>i&1 else 0, d)
        cc(19, original['ui']['focus']*127)
        cc(7, 127)
        for d, lane in enumerate(original['lanes']):
            for field in ['loop','first','last','probability','muted','bypass','auto_next','slice_mask','loop_mask']:
                check(b.state['lanes'][d][field] == lane[field], f'deck {d} restored {field}')
    (dest/'results.json').write_text(json.dumps({'passed':True,'checks':checks,
        'physical_presses':b.presses,'coverage':'Real FM1 controls via injected MIDI, real controller LEDs observed by webcam'},indent=2)+'\n')
    print(f'PASS {len(checks)} assertions; camera evidence in {dest}')
