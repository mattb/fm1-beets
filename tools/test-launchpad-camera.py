#!/usr/bin/env python3
"""Observe every Mini MK3 grid LED through a stationary Mac webcam.

This checks MIDI output and pad orientation, not the mechanical input switches.
Requires mido/python-rtmidi, Pillow, numpy and ffmpeg. Restores the prior mode.
"""
import argparse
import json
from pathlib import Path
import subprocess
import time

import mido
import numpy as np
from PIL import Image

p = argparse.ArgumentParser(description=__doc__)
p.add_argument('--camera', default='0')
p.add_argument('--output', default='build/tests/launchpad-camera')
a = p.parse_args()
dest = Path(a.output).resolve()
dest.mkdir(parents=True, exist_ok=True)
header = [0, 32, 41, 2, 13]
port_in = next(n for n in mido.get_input_names() if 'LPMiniMK3 MIDI' in n)
port_out = next(n for n in mido.get_output_names() if 'LPMiniMK3 MIDI' in n)
capture = subprocess.Popen([
    'ffmpeg', '-hide_banner', '-loglevel', 'error', '-f', 'avfoundation',
    '-pixel_format', 'uyvy422', '-framerate', '30', '-video_size', '1280x720',
    '-i', a.camera + ':none', '-vf', 'fps=5', '-y', str(dest / 'frame-%06d.jpg')],
    stdout=subprocess.DEVNULL, stderr=(dest / 'camera.log').open('w'))

def photo(name):
    time.sleep(.85)
    frames = sorted(dest.glob('frame-*.jpg'))
    if len(frames) < 3:
        raise RuntimeError('Camera has not produced frames; see camera.log')
    data = frames[-2].read_bytes()  # previous complete frame
    path = dest / (name + '.jpg')
    path.write_bytes(data)
    return np.asarray(Image.open(path), dtype=float)

with mido.open_input(port_in) as inp, mido.open_output(port_out) as out:
    def sysex(*data):
        out.send(mido.Message('sysex', data=header + list(data)))

    def led(note, value):
        out.send(mido.Message('note_on', note=note, velocity=value))

    def clear():
        for row in range(1, 10):
            for col in range(1, 10):
                led(row * 10 + col, 0)

    previous = None
    results = []
    try:
        sysex(14)
        time.sleep(.3)
        replies = [list(m.data) for m in inp.iter_pending() if m.type == 'sysex']
        for data in replies:
            if data[:6] == header + [14] and len(data) == 7:
                previous = data[6]
        if previous is None:
            raise RuntimeError('No mode readback; refusing to overwrite unknown mode')
        out.send(mido.Message('sysex', data=[126, 127, 6, 1]))
        time.sleep(.2)
        identity = [list(m.data) for m in inp.iter_pending() if m.type == 'sysex']
        sysex(14, 1)
        clear()
        time.sleep(3)
        dark = photo('dark')
        corners = {}
        for note, color, label in [(81, 5, 'top-left-red'), (88, 21, 'top-right-green'),
                                   (11, 45, 'bottom-left-blue'), (18, 53, 'bottom-right-pink')]:
            led(note, color)
            img = photo(label)
            diff = np.maximum((img.max(2) - img.min(2)) - (dark.max(2) - dark.min(2)), 0)
            # Centroid around the brightest patch; ambient changes are weaker.
            y, x = np.unravel_index(np.argmax(diff), diff.shape)
            yy, xx = np.mgrid[max(0, y-20):y+21, max(0, x-20):x+21]
            weights = np.maximum(diff[yy, xx] - diff.max() * .5, 0)
            corners[note] = [float((xx * weights).sum() / weights.sum()),
                             float((yy * weights).sum() / weights.sum())]
            led(note, 0)
        # Projective transform handles the angled camera view.
        matrix, target = [], []
        for (u, v), note in zip([(0, 0), (7, 0), (0, 7), (7, 7)], [81, 88, 11, 18]):
            x, y = corners[note]
            matrix.extend([[u, v, 1, 0, 0, 0, -u*x, -v*x],
                           [0, 0, 0, u, v, 1, -u*y, -v*y]])
            target.extend([x, y])
        h = np.append(np.linalg.solve(matrix, target), 1).reshape(3, 3)
        centers = {}
        for row in range(8):
            for col in range(8):
                xy = h @ [col, row, 1]
                centers[(8-row)*10+col+1] = xy[:2] / xy[2]
        for note, (x, y) in centers.items():
            led(note, 3)  # white
            img = photo('pad-' + str(note))
            diff = np.maximum(img - dark, 0).sum(axis=2)
            scores = {}
            for other, (cx, cy) in centers.items():
                cx, cy = round(cx), round(cy)
                scores[other] = float(diff[cy-9:cy+10, cx-12:cx+13].mean())
            observed = max(scores, key=scores.get)
            results.append({'note': note, 'observed': observed,
                            'brightness_delta': scores[note],
                            'passed': observed == note and scores[note] > 40 and scores[note] > 1.5 * max(v for k, v in scores.items() if k != note)})
            led(note, 0)
            print(json.dumps(results[-1]), flush=True)
        report = {'identity': identity, 'previous_mode': previous,
                  'corners_xy': corners, 'pads': results,
                  'passed': all(r['passed'] for r in results),
                  'coverage': 'Camera-observed grid LEDs; no physical switch presses'}
        (dest / 'results.json').write_text(json.dumps(report, indent=2) + '\n')
        assert report['passed'], 'LED test failed; inspect images and results.json'
    finally:
        clear()
        if previous is not None:
            sysex(14, previous)
        capture.terminate()
        capture.wait(timeout=10)
        for frame in dest.glob('frame-*.jpg'):
            frame.unlink()
