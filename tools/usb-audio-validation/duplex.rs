// Native real-time path for the muted six-channel FM1 diagnostic.
// Build: rustc -O duplex.rs -L /opt/homebrew/lib -l portaudio -o duplex-native
// Offline tests: rustc --test duplex.rs -L /opt/homebrew/lib -l portaudio -o /tmp/duplex-tests
use std::{cell::UnsafeCell, collections::BTreeSet, ffi::{c_char,c_int,c_ulong,c_void,CStr}, fs::File,
    io::{self,Write,BufWriter}, ptr, sync::atomic::{AtomicBool,AtomicUsize,Ordering}, time::{Duration,Instant}};
const RATE:usize=44100; const CH:usize=6; const MAX_CALLBACK:usize=8192;
#[repr(C)] struct DeviceInfo { version:c_int,name:*const c_char,host:c_int,input:c_int,output:c_int,low_in:f64,low_out:f64,high_in:f64,high_out:f64,rate:f64 }
#[repr(C)] struct Parameters { device:c_int,channels:c_int,format:c_ulong,latency:f64,specific:*mut c_void }
#[repr(C)] #[derive(Clone,Copy)] struct TimeInfo { adc:f64,current:f64,dac:f64 }
#[repr(C)] struct StreamInfo { version:c_int,input_latency:f64,output_latency:f64,rate:f64 }
type Callback=unsafe extern "C" fn(*const c_void,*mut c_void,c_ulong,*const TimeInfo,c_ulong,*mut c_void)->c_int;
#[link(name="portaudio")] unsafe extern "C" {
 fn Pa_Initialize()->c_int; fn Pa_Terminate()->c_int; fn Pa_GetErrorText(e:c_int)->*const c_char;
 fn Pa_GetVersionText()->*const c_char; fn Pa_GetDeviceCount()->c_int; fn Pa_GetDeviceInfo(i:c_int)->*const DeviceInfo;
 fn Pa_OpenStream(s:*mut *mut c_void,i:*const Parameters,o:*const Parameters,rate:f64,frames:c_ulong,flags:c_ulong,cb:Callback,data:*mut c_void)->c_int;
 fn Pa_StartStream(s:*mut c_void)->c_int; fn Pa_AbortStream(s:*mut c_void)->c_int; fn Pa_CloseStream(s:*mut c_void)->c_int;
 fn Pa_GetStreamInfo(s:*mut c_void)->*const StreamInfo;
}
fn pa(e:c_int)->Result<(),String>{if e<0 {Err(unsafe{CStr::from_ptr(Pa_GetErrorText(e))}.to_string_lossy().into_owned())}else{Ok(())}}
struct Audio;
impl Drop for Audio{fn drop(&mut self){unsafe{Pa_Terminate();}}}
struct Stream(*mut c_void);
impl Drop for Stream{fn drop(&mut self){unsafe{Pa_AbortStream(self.0);Pa_CloseStream(self.0);}}}
#[derive(Clone,Copy,Default)] struct Record{frame:usize,frames:usize,wall:u64,handoff:u64,adc:f64,current:f64,dac:f64,flags:c_ulong}
struct Storage{pcm:Vec<i16>,records:Vec<Record>,position:usize,count:usize}
struct Data{storage:UnsafeCell<Storage>,origin:Instant,target:usize,finished:AtomicBool,failure:AtomicUsize}
impl Data{
 fn new(pcm:Vec<i16>,target:usize,origin:Instant)->Box<Self>{
  let mut records=vec![Record::default();target/8+4096];
  // Touch pages before streaming; a worst-case one-frame callback exhausts the
  // bounded record array and fails explicitly rather than growing it in real time.
  for r in records.iter_mut(){unsafe{ptr::write_volatile(r,Record::default());}}
  let mut pcm=pcm; for n in (0..pcm.len()).step_by(2048){unsafe{let p=pcm.as_mut_ptr().add(n);ptr::write_volatile(p,*p);}}
  Box::new(Self{storage:UnsafeCell::new(Storage{pcm,records,position:0,count:0}),origin,target,finished:AtomicBool::new(false),failure:AtomicUsize::new(0)})
 }
 fn fail(&self,code:usize)->c_int{self.failure.store(code,Ordering::Release);self.finished.store(true,Ordering::Release);2}
}
// PortAudio serializes callbacks for each stream. Input and output have distinct
// Data objects. Main reads only atomics until both stream guards have closed.
unsafe fn transfer(input:*const c_void,output:*mut c_void,frames:c_ulong,t:*const TimeInfo,flags:c_ulong,user:*mut c_void,is_input:bool)->c_int{
 if user.is_null(){return 2;}
 let d=unsafe{&*(user as *const Data)};let wall=d.origin.elapsed().as_nanos() as u64;
 let n=frames as usize;
 if n==0 || n>MAX_CALLBACK || t.is_null(){return d.fail(1);}
 if (is_input && input.is_null()) || (!is_input && output.is_null()){return d.fail(2);}
 let s=unsafe{&mut *d.storage.get()};
 if s.count==s.records.len() || s.position.checked_add(n).is_none_or(|end|end>s.pcm.len()/CH){
  if !is_input{unsafe{ptr::write_bytes(output as *mut i16,0,n*CH);}}
  return d.fail(3);
 }
 let p=unsafe{s.pcm.as_mut_ptr().add(s.position*CH)};
 if is_input{unsafe{ptr::copy_nonoverlapping(input as *const i16,p,n*CH);}}
 else{unsafe{ptr::copy_nonoverlapping(p,output as *mut i16,n*CH);}}
 let handoff=d.origin.elapsed().as_nanos() as u64;let time=unsafe{*t};
 // Bounds were checked above. Raw pointer writes keep the callback panic-free.
 unsafe{ptr::write(s.records.as_mut_ptr().add(s.count),Record{frame:s.position,frames:n,wall,handoff,adc:time.adc,current:time.current,dac:time.dac,flags});}
 s.count+=1;s.position+=n;
 if is_input && s.position>=d.target{d.finished.store(true,Ordering::Release);1}else{0}
}
unsafe extern "C" fn input_cb(i:*const c_void,o:*mut c_void,n:c_ulong,t:*const TimeInfo,f:c_ulong,u:*mut c_void)->c_int{unsafe{transfer(i,o,n,t,f,u,true)}}
unsafe extern "C" fn output_cb(i:*const c_void,o:*mut c_void,n:c_ulong,t:*const TimeInfo,f:c_ulong,u:*mut c_void)->c_int{unsafe{transfer(i,o,n,t,f,u,false)}}
fn quote(s:&str)->String{
 let mut out=String::from("\"");
 for c in s.chars(){match c{'"'=>out.push_str("\\\""),'\\'=>out.push_str("\\\\"),c if c<' '=>out.push_str(&format!("\\u{:04x}",c as u32)),c=>out.push(c)}}
 out.push('"');out
}
fn wav(path:&str,pcm:&[i16])->io::Result<()>{
 let mut w=BufWriter::new(File::create(path)?);let len=(pcm.len()*2) as u32;
 w.write_all(b"RIFF")?;w.write_all(&(len+36).to_le_bytes())?;w.write_all(b"WAVEfmt ")?;
 for b in [16u32.to_le_bytes().to_vec(),1u16.to_le_bytes().to_vec(),(CH as u16).to_le_bytes().to_vec(),(RATE as u32).to_le_bytes().to_vec(),(RATE as u32*CH as u32*2).to_le_bytes().to_vec(),(CH as u16*2).to_le_bytes().to_vec(),16u16.to_le_bytes().to_vec()]{w.write_all(&b)?;}
 w.write_all(b"data")?;w.write_all(&len.to_le_bytes())?;for x in pcm{w.write_all(&x.to_le_bytes())?;}w.flush()
}
fn timing(w:&mut impl Write,rows:&[Record])->io::Result<()>{
 write!(w,"[")?;for (i,r) in rows.iter().enumerate(){if i>0{write!(w,",")?;}
 write!(w,"{{\"frame\":{},\"frames\":{},\"wall_ns\":{},\"handoff_ns\":{},\"adc\":{},\"current\":{},\"dac\":{},\"status\":{},\"flags\":{}}}",r.frame,r.frames,r.wall,r.handoff,r.adc,r.current,r.dac,quote(&if r.flags==0{String::new()}else{format!("PortAudio flags {}",r.flags)}),r.flags)?;}write!(w,"]")
}
fn array(values:impl IntoIterator<Item=usize>)->String{format!("[{}]",values.into_iter().map(|x|x.to_string()).collect::<Vec<_>>().join(","))}
fn run()->Result<(),Box<dyn std::error::Error>>{
 let mut seconds=10f64;let mut latency="low".to_string();let mut block=0usize;let mut mono=false;let mut prefix=None;
 let mut args=std::env::args().skip(1);while let Some(a)=args.next(){match a.as_str(){
  "--seconds"=>seconds=args.next().ok_or("missing seconds")?.parse()?,"--latency"=>latency=args.next().ok_or("missing latency")?,
  "--blocksize"=>block=args.next().ok_or("missing block size")?.parse()?,"--mono-wallclock"=>mono=true,"--output"=>prefix=args.next(),
  _=>return Err(format!("unknown argument {a}; use --seconds N --latency low|high|SECONDS --blocksize N --mono-wallclock --output PREFIX").into())}}
 if !(3.0..=600.0).contains(&seconds)||block>MAX_CALLBACK{return Err("invalid duration/block size".into());}
 let numeric=if latency=="low"||latency=="high"{None}else{let v:f64=latency.parse()?;if !v.is_finite()||v<0.0{return Err("invalid latency".into());}Some(v)};
 let prefix=prefix.ok_or("--output required")?;if let Some(p)=std::path::Path::new(&prefix).parent(){std::fs::create_dir_all(p)?;}
 let target=(seconds*RATE as f64).round() as usize;let mut pulses=vec![];let mut pos=4096;
 while pos<target-RATE/2{pulses.push(pos);pos+=8820+(pulses.len()*997)%4410;}
 let mut sent=vec![0i16;(target+RATE)*CH];
 if mono{for &p in &pulses{sent[p*CH]=4125;}}
 else{let hz=[331.,487.,683.,947.,1289.,1747.];for (f,frame) in sent.chunks_exact_mut(CH).enumerate(){for c in 0..CH{frame[c]=(4125.*(std::f64::consts::TAU*f as f64*hz[c]/RATE as f64).sin()).round() as i16;}}}
 pa(unsafe{Pa_Initialize()})?;let _audio=Audio;
 let count=unsafe{Pa_GetDeviceCount()};pa(count)?;let mut ins=vec![];let mut outs=vec![];
 for i in 0..count{let p=unsafe{Pa_GetDeviceInfo(i)};if p.is_null(){continue;}let d=unsafe{&*p};
  if unsafe{CStr::from_ptr(d.name)}.to_bytes()!=b"FM1 USB Audio Test"{continue;}
  let make=|is_input:bool|Parameters{device:i,channels:CH as c_int,format:8,latency:numeric.unwrap_or(if latency=="low"{if is_input{d.low_in}else{d.low_out}}else{if is_input{d.high_in}else{d.high_out}}),specific:ptr::null_mut()};
  if d.input==6{ins.push(make(true));}if d.output==6{outs.push(make(false));}}
 if ins.len()!=1||outs.len()!=1{return Err(format!("expected exactly one named six-channel input/output, found {}/{}",ins.len(),outs.len()).into());}
 let origin=Instant::now();let _=origin.elapsed();let mut input=Data::new(vec![0;(target+RATE)*CH],target,origin);let mut output=Data::new(sent,target,origin);
 let mut i=ptr::null_mut();pa(unsafe{Pa_OpenStream(&mut i,&ins[0],ptr::null(),RATE as f64,block as c_ulong,0,input_cb,(&mut *input as *mut Data).cast())})?;let input_stream=Stream(i);
 let mut o=ptr::null_mut();pa(unsafe{Pa_OpenStream(&mut o,ptr::null(),&outs[0],RATE as f64,block as c_ulong,0,output_cb,(&mut *output as *mut Data).cast())})?;let output_stream=Stream(o);
 let ip=unsafe{Pa_GetStreamInfo(i)};let op=unsafe{Pa_GetStreamInfo(o)};if ip.is_null()||op.is_null(){return Err("missing stream info".into());}
 let (il,ol,ir,or)=unsafe{((*ip).input_latency,(*op).output_latency,(*ip).rate,(*op).rate)};
 pa(unsafe{Pa_StartStream(i)})?;pa(unsafe{Pa_StartStream(o)})?;let started=Instant::now();
 println!("STREAMING");io::stdout().flush()?;
 while !input.finished.load(Ordering::Acquire)&&output.failure.load(Ordering::Acquire)==0&&started.elapsed().as_secs_f64()<seconds+15.0{std::thread::sleep(Duration::from_millis(5));}
 // Drop closes/joins callbacks before any buffer inspection or serialization.
 drop(output_stream);drop(input_stream);
 let mut errors=vec![];if input.failure.load(Ordering::Acquire)!=0||output.failure.load(Ordering::Acquire)!=0{errors.push("callback capacity/null failure");}
 let ist=unsafe{&*input.storage.get()};let ost=unsafe{&*output.storage.get()};
 if ist.position<target{errors.push("capture ended before target");}if ir!=RATE as f64||or!=RATE as f64{errors.push("PortAudio stream rate differs");}
 let it=&ist.records[..ist.count];let ot=&ost.records[..ost.count];
 if it.iter().chain(ot).any(|r|r.flags!=0&&r.frame>=RATE/2){errors.push("host callback flags after priming");}
 wav(&format!("{prefix}.wav"),&ist.pcm[..target.min(ist.position)*CH])?;wav(&format!("{prefix}.sent.wav"),&ost.pcm[..target*CH])?;
 let mut w=BufWriter::new(File::create(format!("{prefix}.timing.json"))?);write!(w,"{{\"input\":")?;timing(&mut w,it)?;write!(w,",\"output\":")?;timing(&mut w,ot)?;write!(w,"}}\n")?;w.flush()?;
 let version=unsafe{CStr::from_ptr(Pa_GetVersionText())}.to_string_lossy();let mut w=BufWriter::new(File::create(format!("{prefix}.json"))?);
 write!(w,"{{\"result\":{},\"errors\":[{}],\"backend\":\"Rust direct PortAudio; allocation-free callbacks\",\"signal\":{},\"rate\":{},\"frames\":{},\"pulse_positions\":{},\"requested_blocksize\":{},\"suggested_latency\":{},\"actual_callback_frames\":{},\"actual_output_callback_frames\":{},\"portaudio_latency_seconds\":[{},{}],\"portaudio_version\":{},\"callback_errors\":",
 quote(if errors.is_empty(){"PASS"}else{"FAIL"}),errors.iter().map(|e|quote(e)).collect::<Vec<_>>().join(","),quote(if mono{"mono-wallclock"}else{"tones"}),RATE,target,array(pulses),block,quote(&latency),array(it.iter().map(|r|r.frames).collect::<BTreeSet<_>>()),array(ot.iter().map(|r|r.frames).collect::<BTreeSet<_>>()),il,ol,quote(&version))?;
 let bad=it.iter().chain(ot).filter(|r|r.flags!=0&&r.frame>=RATE/2).copied().collect::<Vec<_>>();timing(&mut w,&bad)?;
 write!(w,",\"startup_callback_flags\":")?;let startup=it.iter().chain(ot).filter(|r|r.flags!=0&&r.frame<RATE/2).copied().collect::<Vec<_>>();timing(&mut w,&startup)?;
 write!(w,",\"limits\":[\"Device must already run muted diagnostic loopback\",\"USB descriptors and physical formats require external probes\",\"PASS here is callback capture integrity only; run waveform/latency analyzers\",\"Host timestamps are not USB wire or analog measurements\"]}}\n")?;w.flush()?;
 if !errors.is_empty(){return Err(errors.join("; ").into());}println!("PASS native capture: {target} frames; analyze {prefix}.wav separately");Ok(())
}
fn main(){if let Err(e)=run(){eprintln!("{e}");std::process::exit(1);}}
#[cfg(test)] mod tests{
 use super::*;
 fn clock()->TimeInfo{TimeInfo{adc:1.,current:2.,dac:3.}}
 #[test] fn installed_portaudio_abi(){
  use std::mem::{size_of,offset_of};
  assert_eq!(size_of::<c_ulong>(),8);assert_eq!(size_of::<DeviceInfo>(),72);
  assert_eq!((offset_of!(DeviceInfo,name),offset_of!(DeviceInfo,host),offset_of!(DeviceInfo,input),offset_of!(DeviceInfo,output),offset_of!(DeviceInfo,low_in),offset_of!(DeviceInfo,rate)),(8,16,20,24,32,64));
  assert_eq!(size_of::<Parameters>(),32);assert_eq!((offset_of!(Parameters,format),offset_of!(Parameters,latency),offset_of!(Parameters,specific)),(8,16,24));
  assert_eq!(size_of::<TimeInfo>(),24);assert_eq!(size_of::<StreamInfo>(),32);assert_eq!((offset_of!(StreamInfo,input_latency),offset_of!(StreamInfo,rate)),(8,24));
 }
 #[test] fn json_escaping(){assert_eq!(quote("a'é\"\\\n\u{1}"),"\"a'é\\\"\\\\\\u000a\\u0001\"");}
 #[test] fn input_copies_and_completes(){let mut d=Data::new(vec![0;24],4,Instant::now());let x=[123i16;24];let r=unsafe{input_cb(x.as_ptr().cast(),ptr::null_mut(),4,&clock(),8,(&mut*d as *mut Data).cast())};assert_eq!(r,1);let s=unsafe{&*d.storage.get()};assert_eq!(s.pcm,x);assert_eq!(s.count,1);assert_eq!(s.records[0].flags,8);assert_eq!(s.records[0].adc,1.);assert!(d.finished.load(Ordering::Acquire));}
 #[test] fn output_copies_and_bounds_abort(){let mut d=Data::new(vec![42;24],4,Instant::now());let mut x=[0i16;24];let u=(&mut*d as *mut Data).cast();assert_eq!(unsafe{output_cb(ptr::null(),x.as_mut_ptr().cast(),4,&clock(),0,u)},0);assert_eq!(x,[42;24]);assert_eq!(unsafe{output_cb(ptr::null(),x.as_mut_ptr().cast(),4,&clock(),0,u)},2);assert_eq!(x,[0;24]);assert_eq!(d.failure.load(Ordering::Acquire),3);}
 #[test] fn null_and_record_exhaustion_abort(){let mut d=Data::new(vec![0;24],4,Instant::now());let u=(&mut*d as *mut Data).cast();assert_eq!(unsafe{input_cb(ptr::null(),ptr::null_mut(),4,&clock(),0,u)},2);let x=[1i16;24];unsafe{(*d.storage.get()).records.clear();}assert_eq!(unsafe{input_cb(x.as_ptr().cast(),ptr::null_mut(),4,&clock(),0,u)},2);}
}
