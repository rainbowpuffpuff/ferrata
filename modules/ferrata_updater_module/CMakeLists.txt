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
# Linux nix platform overlay puts pcsclite in the build. (The pinned builder reads but does not pass on
# nix.cmake.extra_link_libraries.)
#
# On macOS PC/SC is a framework of the system, and so is SystemConfiguration, where the HTTP client reads the machine's
# proxies and the network crate its interfaces. Their crates ask for both (`framework=PCSC`, ...), but a Rust static
# library does not carry that into this link, and LogosModule.cmake links a Rust module with CoreFoundation and Security
# only. The library links without them all the same, and Logos Core cannot load it: until 23 December 2026 this module
# had 52 names that belonged to no library (modules/scripts/macho-unbound.py lists them for a package).
if(APPLE)
    logos_module(NAME ${MODULE_NAME})
    target_link_libraries(${MODULE_NAME}_module_plugin PRIVATE "-framework PCSC" "-framework SystemConfiguration")
else()
    logos_module(NAME ${MODULE_NAME} LINK_LIBRARIES pcsclite)
endif()
