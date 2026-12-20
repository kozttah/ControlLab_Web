fn main() {
    // Keep the module import-free. A Worker adapter can register typed host
    // trampolines in the indirect table before calling the search exports.
    if std::env::var("CARGO_CFG_TARGET_ARCH").as_deref() == Ok("wasm32") {
        println!("cargo:rustc-link-arg=--export-table");
        println!("cargo:rustc-link-arg=--growable-table");
    }
}
