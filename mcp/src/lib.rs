//! Reach Workshop's tools for Halo: Reach gametypes and maps, as an MCP server and a command line. docs/how-it-works.md says what's in each file.
pub mod backups;
pub mod basemap;
pub mod bits;
pub mod bungie;
pub mod config;
pub mod geometry;
pub mod hotreload;
pub mod jsonc;
pub mod map_edit;
pub mod mapfile;
pub mod mapstudio;
pub mod mcc_strings;
pub mod mccopen;
pub mod old_settings;
pub mod package;
pub mod playlists;
pub mod projects;
pub mod protocol;
pub mod rvt;
pub mod script_fit;
pub mod setup;
pub mod tools;
pub mod util;

pub const VERSION: &str = env!("CARGO_PKG_VERSION");
