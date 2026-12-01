// Route ordinary MIDI into the exact firmware input path; retain complete telemetry bytes.
globalThis.fm1App = {
  message(fm1, message) {
    if (message.midi) {
      const [s, a = 0, b = 0] = message.midi;
      const cin = s >= 0xf8 ? 15 : s >> 4;
      fm1.ex.web_midi_in(0, (cin | s << 8 | a << 16 | b << 24) >>> 0);
    }
  },
  process(fm1) {
    const ex = fm1.ex;
    const length = ex.beets_web_frame_len();
    if (length) {
      const midi = new Uint8Array(fm1.mem.buffer, ex.beets_web_frame(), length).slice();
      ex.beets_web_frame_clear();
      fm1.port.postMessage({type: 'app', midi}, [midi.buffer]);
    }
    const n = ex.web_out_n();
    if (n) {
      const packets = new Uint32Array(fm1.mem.buffer, ex.web_out_pkts(), n).slice();
      ex.web_out_clear();
      fm1.port.postMessage({type: 'app', packets}, [packets.buffer]);
    }
  },
};
