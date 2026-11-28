//! The v0.4.0 checkpoint guests verify segment receipts, so they need the v0.4.0 segment guest's image id at compile
//! time (as methods/build.rs does for the default guests). methods-segment-lez-0-4-0 (a build dependency) has already
//! built `segment_lez040`; its id is handed to the checkpoint guests' compilation through `FERRATA_SEGMENT_ID`, which
//! risc0-build's inner cargo inherits (it removes only CARGO* variables) and the guests read with `env!`.
fn main() {
    let id = methods_segment_lez_0_4_0::SEGMENT_LEZ040_ID.iter().map(u32::to_string).collect::<Vec<_>>().join(",");
    std::env::set_var("FERRATA_SEGMENT_ID", &id);
    println!("cargo:rustc-env=FERRATA_SEGMENT_ID={id}");
    risc0_build::embed_methods();
}
