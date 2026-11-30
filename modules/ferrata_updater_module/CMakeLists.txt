# ferrata_updater_module: the module is the Rust crate under rust-lib/. The builder compiles it to a
# static library and links it into the plugin with the generated Qt glue (the builder's Rust template).

cmake_minimum_required(VERSION 3.14)
project(FerrataUpdaterModulePlugin LANGUAGES CXX)

if(DEFINED ENV{LOGOS_MODULE_BUILDER_ROOT})
    include($ENV{LOGOS_MODULE_BUILDER_ROOT}/cmake/LogosModule.cmake)
elseif(EXISTS "${CMAKE_CURRENT_SOURCE_DIR}/cmake/LogosModule.cmake")
    include(cmake/LogosModule.cmake)
else()
    message(FATAL_ERROR "LogosModule.cmake not found")
endif()

file(READ "${CMAKE_CURRENT_SOURCE_DIR}/metadata.json" METADATA_JSON)
string(JSON MODULE_NAME GET ${METADATA_JSON} name)

# The sequencer backend links LEZ's wallet, whose keycard support calls PC/SC. On Linux pcsc-sys leaves libpcsclite
# undefined in the Rust static library: logos_module's LINK_LIBRARIES come after that archive, and metadata.json's
# Linux nix platform overlay puts pcsclite in the build. On macOS pcsc-sys emits `framework=PCSC` itself, so pcsclite
# must not be requested from nixpkgs and no extra CMake library is needed. (The pinned builder reads but does not
# pass on nix.cmake.extra_link_libraries.)
if(APPLE)
    logos_module(NAME ${MODULE_NAME})
else()
    logos_module(NAME ${MODULE_NAME} LINK_LIBRARIES pcsclite)
endif()
