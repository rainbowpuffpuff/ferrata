//! The checkpoint guests for LEZ v0.4.0 zones (`checkpoint_lez040`, rule (A); `checkpoint_b_lez040`, rule (B)): their
//! ELFs and image ids, and the v0.4.0 segment guest's (`segment_lez040`, which they verify).
include!(concat!(env!("OUT_DIR"), "/methods.rs"));
pub use methods_segment_lez_0_4_0::{SEGMENT_LEZ040_ELF, SEGMENT_LEZ040_ID, SEGMENT_LEZ040_PATH};
