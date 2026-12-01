// Exercise controller messages through the shipped firmware WASM, not setter mocks.
import fs from 'node:fs';
import assert from 'node:assert/strict';
const binary = fs.readFileSync(new URL('../app/build/emu/app.wasm', import.meta.url));
let ex;
const {instance} = await WebAssembly.instantiate(binary, {
  wasi_snapshot_preview1: {clock_time_get: (_id, _prec, p) => { new DataView(ex.memory.buffer).setBigUint64(p, 0n, true); return 0; }, fd_write: () => 0, proc_exit: () => {}},
  env: {},
});
ex = instance.exports; ex._initialize?.(); ex.web_boot(); ex.web_master(4096);
let latest, peak = 0;
function render(ms=40) {
  for (let i=0; i<Math.ceil(ms*44.1/128); i++) {
    ex.web_render(128);
    const n=ex.beets_web_frame_len();
    if(n) {
      const bytes = new Uint8Array(ex.memory.buffer, ex.beets_web_frame(), n);
      const data = JSON.parse(new TextDecoder().decode(bytes.slice(8,-1)));
      if(data.type==='state') latest=data;
      ex.beets_web_frame_clear();
    }
    const pcm = new Float32Array(ex.memory.buffer,ex.web_out_l(),128);
    peak=Math.max(peak,...pcm.map(Math.abs));
  }
  return latest;
}
function send(status,a,b=0) { ex.web_midi_in(0, ((status>>4)|status<<8|a<<16|b<<24)>>>0); render(); }
function cc(key,value,lane=0) { send(0xb0+lane,key,value); }
render(100); assert(latest);
// Ignore other channels; preserve zero velocity Note On behavior.
const initial=latest.lanes[0].probability;
send(0xb2,20,127); assert.deepEqual(latest.lanes[0].probability,initial);
for(let d=0;d<2;d++) {
  send(0xc0+d,8+d); assert.equal(latest.lanes[d].loop,8+d);
  for(let p=0;p<5;p++) cc(20+p,127,d);
  assert.deepEqual(Object.values(latest.lanes[d].probability),[100,100,100,100,100]);
  cc(25,0,d); assert.equal(latest.lanes[d].muted,0);
  cc(26,127,d); assert.equal(latest.lanes[d].bypass,1);
  cc(27,127,d); assert.equal(latest.lanes[d].auto_next,1);
  cc(28,127,d); cc(29,127,d); render(120);
  assert.equal(latest.lanes[d].force_reverse,1); assert.equal(latest.lanes[d].force_stutter,1);
  cc(123,0,d); assert.equal(latest.lanes[d].force_reverse,0); assert.equal(latest.lanes[d].force_stutter,0);
  cc(14,16,d); cc(15,96,d); assert.equal(latest.lanes[d].first,1); assert.equal(latest.lanes[d].last,6);
  cc(40,0,d); assert.equal(latest.lanes[d].slice_mask&1,0);
  cc(40,127,d); assert.equal(latest.lanes[d].slice_mask&1,1);
  cc(50,0,d); assert.equal(latest.lanes[d].loop_mask&1,0);
  cc(50,127,d); assert.equal(latest.lanes[d].loop_mask&1,1);
  send(0x90+d,39,100); assert(peak>.001,'slice audition produces PCM');
  cc(26,0,d); cc(27,0,d);
  for(let p=0;p<5;p++) cc(20+p,0,d);
}
cc(16,127); assert.equal(latest.tempo,220);
cc(16,48); assert.equal(latest.tempo,120);
cc(17,127); assert.equal(latest.blend,100);
cc(17,64); assert.equal(latest.blend,50);
cc(19,127); assert.equal(latest.ui.focus,1);
cc(85,127); assert.equal(latest.output_split,1);
cc(86,127); cc(86,0); assert(ex.web_store_writes()>0,'Save executes in main loop');
cc(18,127); render(150); assert.equal(latest.playing,1);
cc(18,127); const tick=latest.step; render(150); assert.equal(latest.playing,1,'repeated Start CC does not toggle');
cc(85,0); assert.equal(latest.output_split,1,'routing changes blocked while playing');
cc(7,0); render(150); peak=0; render(100); assert.equal(peak,0,'CC7 silences master output');
cc(7,127); render(150); assert(peak>.001);
cc(120,0); render(150); peak=0; render(100); assert.equal(peak,0); assert.equal(latest.playing,0);
cc(85,0); assert.equal(latest.output_split,0);
send(0xfa,0); cc(18,0); send(0xf8,0);
assert.equal(latest.playing,0,'Stop cancels a pending external-clock start');
cc(18,127); send(0xf8,0); assert.equal(latest.playing,1);
cc(18,0); assert.equal(latest.playing,0);
const report={result:'PASS',checks:['channel isolation','PC loop selection','slice audition PCM','five probabilities','mute/bypass/auto','reverse/stutter persistence and release','range and masks','tempo/blend/focus','stopped-only routing','main-loop Save','idempotent transport','CC7 silence','panic silence','external-clock pending Start cancellation'],sampleRate:44100};
fs.mkdirSync(new URL('../app/build/tests/',import.meta.url),{recursive:true});
fs.writeFileSync(new URL('../app/build/tests/midi-control-wasm.json',import.meta.url),JSON.stringify(report,null,2));
console.log(report);
