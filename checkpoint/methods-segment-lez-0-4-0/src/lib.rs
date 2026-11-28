//! The segment guest for LEZ v0.4.0 zones (`segment_lez040`): its ELF and image id. The v0.4.0 checkpoint guests
//! (methods-lez-0-4-0) verify segment receipts under this id.
include!(concat!(env!("OUT_DIR"), "/methods.rs"));
