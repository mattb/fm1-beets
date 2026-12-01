#!/usr/bin/env python3
"""Separate application wallclock, sample timeline and ADC/DAC timestamp roundtrips."""
import argparse,pathlib,json,wave,numpy as np
p=argparse.ArgumentParser();p.add_argument('prefix',type=pathlib.Path);a=p.parse_args()
r=json.loads(a.prefix.with_suffix('.json').read_text());timings=json.loads(a.prefix.with_suffix('.timing.json').read_text());inputs=timings['input'];outputs=timings['output'];rate=r['rate']
with wave.open(str(a.prefix)+'.wav') as w:x=np.frombuffer(w.readframes(w.getnframes()),'<i2').reshape(-1,6).astype(float)
ix=np.flatnonzero(np.abs(x[:,0])>500);groups=np.split(ix,np.flatnonzero(np.diff(ix)>8)+1) if len(ix) else []
peaks=np.array([g[np.argmax(np.abs(x[g,0]))] for g in groups]);in_starts=np.array([t['frame'] for t in inputs]);out_starts=np.array([t['frame'] for t in outputs]);rows=[];used_peaks=set();expected=0;eligible=[];missing=[];emitted_end=max(t['frame']+t['frames'] for t in outputs)
peak_times=[inputs[int(np.searchsorted(in_starts,peak,side='right')-1)]['wall_ns'] for peak in peaks]
for identity,outpos in enumerate(r['pulse_positions']):
 if outpos<rate//2 or outpos>min(len(x)-rate//2,emitted_end-1):continue
 ot=outputs[int(np.searchsorted(out_starts,outpos,side='right')-1)]
 expected+=1;eligible.append(ot['wall_ns'])
 candidates=[int(peak) for peak,stamp in zip(peaks,peak_times) if 0<=stamp-ot['wall_ns']<=200000000]
 if len(candidates)!=1 or candidates[0] in used_peaks:missing.append(identity);continue
 inpos=candidates[0];used_peaks.add(inpos)
 it=inputs[int(np.searchsorted(in_starts,inpos,side='right')-1)]
 rows.append({'pulse':identity,'sent_frame':outpos,'received_frame':inpos,'wallclock_ms':(it['wall_ns']-ot['wall_ns'])/1e6,'handoff_wallclock_ms':(it['wall_ns']-ot.get('handoff_ns',ot['wall_ns']))/1e6,'sample_lag_ms':(inpos-outpos)/rate*1000,'adc_dac_estimate_ms':((it['adc']+(inpos-it['frame'])/rate)-(ot['dac']+(outpos-ot['frame'])/rate))*1000})
 if 'current' in ot and 'current' in it:
  rows[-1]['output_lead_estimate_ms']=(ot['dac']+(outpos-ot['frame'])/rate-ot['current'])*1000
  rows[-1]['input_age_estimate_ms']=(it['current']-it['adc']-(inpos-it['frame'])/rate)*1000
  rows[-1]['clock_mapping_difference_ms']=((it['wall_ns']-ot['wall_ns'])/1e6)-(it['current']-ot['current'])*1000
def stats(key):
 v=np.array([row[key] for row in rows if key in row]);return {'min':float(v.min()),'median':float(np.median(v)),'p95':float(np.percentile(v,95)),'max':float(v.max())} if len(v) else None
errors=[]
unmatched=[int(peak) for peak,stamp in zip(peaks,peak_times) if eligible and eligible[0]<=stamp<=eligible[-1]+200000000 and peak not in used_peaks]
if unmatched:errors.append('unmatched received pulses in steady-state window')
if len(rows)<20:errors.append('fewer than20 matched pulses')
if len(rows)!=expected:errors.append(f'matched{len(rows)} of{expected} eligible pulses')
if r.get('result')!='PASS':errors.append('capture validation failed')
if rows and (min(row['wallclock_ms'] for row in rows)<0 or max(row['wallclock_ms'] for row in rows)>200):errors.append('wallclock delay outside0..200ms')
if np.max(np.abs(x[rate//2:,1:]))>2:errors.append('other channels not silent')
report={'result':'FAIL' if errors else 'PASS','errors':errors,'matched_pulses':len(rows),'expected_pulses':expected,'emitted_pulses':sum(pos<emitted_end for pos in r['pulse_positions']),'detected_pulses':len(peaks),'missing_eligible_pulses':missing,'unmatched_received_frames':unmatched,'portaudio_version':r.get('portaudio_version'),'suggested_latency':r.get('suggested_latency','high'),'requested_blocksize':r['requested_blocksize'],'actual_callback_frames':r['actual_callback_frames'],'actual_output_callback_frames':r.get('actual_output_callback_frames'),'portaudio_latency_seconds':r['portaudio_latency_seconds'],'application_wallclock_ms':stats('wallclock_ms'),'application_handoff_wallclock_ms':stats('handoff_wallclock_ms'),'output_lead_estimate_ms':stats('output_lead_estimate_ms'),'input_age_estimate_ms':stats('input_age_estimate_ms'),'clock_mapping_difference_ms':stats('clock_mapping_difference_ms'),'sample_timeline_lag_ms':stats('sample_lag_ms'),'adc_dac_timestamp_estimate_ms':stats('adc_dac_estimate_ms'),'matching':'exactly one received peak within 0..200ms of each eligible output callback entry','pulses':rows,'limits':['application_wallclock_ms uses output callback entry for comparison with old runs; application_handoff_wallclock_ms uses buffer-filled time where recorded; both end at input callback entry and include host buffering and scheduling','ADC/DAC estimates use PortAudio CoreAudio timestamps; not independently measured hardware timestamps','Sample lag includes the independent streams starting at different times; it is not wallclock latency','Digital USB loopback only; no analog path or firmware-only latency claim']}
a.prefix.with_suffix('.wallclock.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2));raise SystemExit(bool(errors))
