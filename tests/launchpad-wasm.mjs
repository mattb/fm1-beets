// The original Norns coordinates, exercised against the actual firmware WASM.
import fs from 'node:fs';
import assert from 'node:assert/strict';
let ex, latest;
const {instance} = await WebAssembly.instantiate(fs.readFileSync(new URL('../app/build/emu/app.wasm', import.meta.url)), {
  wasi_snapshot_preview1: {clock_time_get: (_id,_prec,p) => {new DataView(ex.memory.buffer).setBigUint64(p,0n,true); return 0;},fd_write:()=>0,proc_exit:()=>{}}, env:{}
});
ex=instance.exports; ex._initialize?.(); ex.web_boot();
function render(ms=80) {
  for(let i=0;i<Math.ceil(ms*44.1/128);i++) {
    ex.web_render(128);
    const n=ex.beets_web_frame_len();
    if(n) {
      const data=JSON.parse(new TextDecoder().decode(new Uint8Array(ex.memory.buffer,ex.beets_web_frame(),n).slice(8,-1)));
      if(data.type==='state') latest=data;
      ex.beets_web_frame_clear();
    }
  }
}
function send(status,n,v) {ex.web_midi_in(0,((status>>4)|status<<8|n<<16|v<<24)>>>0);}
function key(n,v=127) {send(0xbf,119,1); send(0x9f,n,v); render();}
function tap(n) {key(n); key(n,0);}
render();
send(0xbf,119,1); render(); assert.equal(latest.ui.dirty,0,'heartbeat does not dirty the saved setup');
for(let d=0;d<2;d++) {
  tap(d?79:89); assert.equal(latest.ui.focus,d);
  for(let x=0;x<5;x++) for(let y=3;y<8;y++) {
    tap((8-y)*10+x+1);
    assert.equal(Object.values(latest.lanes[d].probability)[x],(7-y)*25);
  }
  // One tap leaves the range alone; two consecutive taps lock, a chord sets endpoints.
  tap(49); tap(83); assert.equal(latest.lanes[d].first,0); assert.equal(latest.lanes[d].last,7);
  tap(83); assert.equal(latest.lanes[d].first,2); assert.equal(latest.lanes[d].last,2);
  key(82); key(86); assert.equal(latest.lanes[d].first,1); assert.equal(latest.lanes[d].last,5);
  key(82,0); key(86,0);
  const old=latest.lanes[d].slice_mask;
  key(61); tap(84); key(61,0); assert.equal(latest.lanes[d].slice_mask,old^8);
  tap(66); assert.equal(latest.lanes[d].loop,8);
  tap(67); assert.equal(latest.lanes[d].loop,9);
  const mask=latest.lanes[d].loop_mask;
  key(61); tap(67); key(61,0); assert.equal(latest.lanes[d].loop_mask,mask,'current loop stays eligible');
  const mute=latest.lanes[d].muted;
  key(18); assert.equal(latest.lanes[d].muted,mute,'mute toggles on release');
  key(18,0); assert.equal(latest.lanes[d].muted,1-mute);
  key(29); key(19); assert.equal(latest.lanes[d].force_reverse,1); assert.equal(latest.lanes[d].force_stutter,1);
  key(29,0); key(19,0); assert.equal(latest.lanes[d].force_reverse,0); assert.equal(latest.lanes[d].force_stutter,0);
}
key(29); render(2200); assert.equal(latest.lanes[1].force_reverse,0,'bridge loss releases held effects');
send(0xbf,119,0); render(); const before=latest.lanes[1].probability;
send(0x9f,51,127); render(); assert.deepEqual(latest.lanes[1].probability,before,'off means no control');
console.log('PASS Launchpad WASM: Norns grid, both decks, probabilities, range gestures, masks, Amen, mute, holds, lease');
