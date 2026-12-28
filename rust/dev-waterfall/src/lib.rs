//! Sunshine Dev waterfall: real top-duration selection and timeline geometry.
//! Inputs are the numeric projection of the already-JS-coerced records.
//! Names, resource URLs and initiator types stay in JavaScript.
#![deny(unsafe_code)]
#![deny(unsafe_op_in_unsafe_fn)]

use std::cmp::Ordering;

pub const MAX_RECORDS: usize = 1000;
const MAX_TIMING: f64 = 1_000_000_000_000.0;

#[derive(Debug, Copy, Clone, PartialEq)]
pub struct Plan {
    pub count: usize,
    pub total: f64,
}

/// Input pairs [start, duration] exactly as the original JS projection.
/// Output triples [original index, offsetPct, widthPct]. All inputs must
/// be finite, duration positive and |timing| <= 1e12 ms. JS falls back for
/// anything outside the bounded real Resource Timing path.
pub fn waterfall(input: &[f64], n: usize, order: &mut [usize], output: &mut [f64]) -> Option<Plan> {
    if input.len()%2!=0 || n>MAX_RECORDS {return None}
    let count=input.len()/2;
    if count>MAX_RECORDS || order.len()<count || output.len()<count.min(n)*3 {return None}
    for (i,pair) in input.chunks_exact(2).enumerate() {
        let start=pair[0];let duration=pair[1];
        if !start.is_finite() || start.abs()>MAX_TIMING ||
           !duration.is_finite() || duration<=0.0 || duration>MAX_TIMING {return None}
        order[i]=i;
    }
    if count==0 {return Some(Plan{count:0,total:0.0})}
    let k=count.min(n);
    if k==0 {return Some(Plan{count:0,total:1.0})}
    // JavaScript first uses a stable decreasing-duration sort. Add the
    // original index as tie-breaker to make selection deterministic without
    // sorting every discarded resource.
    let by_duration=|a:&usize,b:&usize| {
        input[b*2+1].partial_cmp(&input[a*2+1]).unwrap_or(Ordering::Equal)
            .then_with(||a.cmp(b))
    };
    let order=&mut order[..count];
    if k<count {order.select_nth_unstable_by(k,by_duration);}
    let top=&mut order[..k];
    // Then JavaScript stably sorts that selected prefix by start time,
    // preserving the duration/index order for equal starts.
    top.sort_unstable_by(|a,b|input[a*2].partial_cmp(&input[b*2]).unwrap_or(Ordering::Equal)
        .then_with(||by_duration(a,b)));
    let min_start=input[top[0]*2];
    let mut max_end=f64::NEG_INFINITY;
    for &i in top.iter(){max_end=max_end.max(input[i*2]+input[i*2+1]);}
    let total=(max_end-min_start).max(1.0);
    for (dst,&i) in output.chunks_exact_mut(3).zip(top.iter()) {
        dst[0]=i as f64;
        dst[1]=((input[i*2]-min_start)/total)*100.0;
        dst[2]=((input[i*2+1]/total)*100.0).max(1.0);
    }
    Some(Plan{count:k,total})
}

#[cfg(target_arch="wasm32")]
mod bridge {
    use super::*;
    use std::cell::RefCell;
    thread_local! {
        static INPUT:RefCell<[f64;MAX_RECORDS*2]>=const{RefCell::new([0.0;MAX_RECORDS*2])};
        static OUTPUT:RefCell<[f64;MAX_RECORDS*3]>=const{RefCell::new([0.0;MAX_RECORDS*3])};
        static ORDER:RefCell<[usize;MAX_RECORDS]>=const{RefCell::new([0;MAX_RECORDS])};
        static META:RefCell<[f64;1]>=const{RefCell::new([0.0])};
    }
    // Standalone module-owned buffers; no Rust references exist between
    // exported calls. Scoped exceptions only for the unique ABI names.
    #[allow(unsafe_code)]
    #[unsafe(no_mangle)]
    pub extern "C" fn sunshine_waterfall_input_offset()->u32 {
        INPUT.with(|v|v.borrow().as_ptr() as u32)
    }
    #[allow(unsafe_code)]
    #[unsafe(no_mangle)]
    pub extern "C" fn sunshine_waterfall_output_offset()->u32 {
        OUTPUT.with(|v|v.borrow().as_ptr() as u32)
    }
    #[allow(unsafe_code)]
    #[unsafe(no_mangle)]
    pub extern "C" fn sunshine_waterfall_meta_offset()->u32 {
        META.with(|v|v.borrow().as_ptr() as u32)
    }
    #[allow(unsafe_code)]
    #[unsafe(no_mangle)]
    pub extern "C" fn sunshine_waterfall_build(count:u32,n:u32)->u32 {
        let count=count as usize;let n=n as usize;
        if count>MAX_RECORDS||n>MAX_RECORDS{return 0}
        INPUT.with(|input|OUTPUT.with(|output|ORDER.with(|order|META.with(|meta| {
            let mut order=order.borrow_mut();
            let plan=waterfall(&input.borrow()[..count*2],n,&mut order[..count],&mut output.borrow_mut()[..count.min(n)*3]);
            order[..count].fill(0);
            match plan {
                Some(p)=>{meta.borrow_mut()[0]=p.total;(1+p.count) as u32}
                None=>{meta.borrow_mut()[0]=0.0;0}
            }
        }))))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    fn run(input:&[f64],n:usize)->(Plan,Vec<f64>){
        let count=input.len()/2;
        let mut order=vec![0;count];let mut output=vec![0.;count.min(n)*3];
        let plan=waterfall(input,n,&mut order,&mut output).unwrap();
        (plan,output)
    }
    #[test] fn empty_and_zero_limit(){
        assert_eq!(run(&[],4),(Plan{count:0,total:0.},vec![]));
        assert_eq!(run(&[1.,2.],0),(Plan{count:0,total:1.},vec![]));
    }
    #[test] fn top_duration_then_start_with_ties(){
        let (p,r)=run(&[3.,5.,1.,5.,1.,10.,0.,1.,1.,5.],3);
        assert_eq!(p,Plan{count:3,total:10.});
        assert_eq!(r,[2.,0.,100.,1.,0.,50.,0.,20.,50.]);
    }
    #[test] fn tie_cutoff_uses_first_occurrences(){
        let (_,r)=run(&[2.,5.,1.,5.,0.,5.],2);
        assert_eq!(r[0],1.);assert_eq!(r[3],0.);
    }
    #[test] fn tiny_duration_and_negative_start(){
        let (p,r)=run(&[-2.,0.001,-1.5,0.01],2);
        assert_eq!(p.total,1.);assert_eq!(r,[0.,0.,1.,1.,50.,1.]);
    }
    #[test] fn refuses_bad_protocol_and_numbers(){
        for items in [&[0.,0.][..],&[0.,-1.],&[f64::NAN,1.],&[0.,f64::INFINITY],&[1e13,1.],&[0.]] {
            let mut o=[0;2];let mut r=[0.;6];assert!(waterfall(items,2,&mut o,&mut r).is_none());
        }
        let mut o=[0;1];let mut r=[0.;2];
        assert!(waterfall(&[0.,1.],1,&mut o,&mut r).is_none());
        assert!(waterfall(&[0.,1.],MAX_RECORDS+1,&mut o,&mut [0.;3]).is_none());
    }
    #[test] fn full_collected_capacity(){
        let mut input=Vec::new();
        for i in 0..MAX_RECORDS {input.extend([i as f64,(i+1) as f64]);}
        let (p,r)=run(&input,12);
        assert_eq!(p.count,12);assert_eq!(r[0],988.);assert_eq!(r[33],999.);
    }
}
