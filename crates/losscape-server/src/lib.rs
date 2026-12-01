//! losscape API server.

pub mod app;
pub mod auth;
pub mod board;
pub mod channels;
pub mod checkpoints;
mod clickhouse_store;
pub mod config;
pub mod delivery;
pub mod error;
pub mod hashing;
pub mod history;
pub mod ingest;
pub mod links;
pub mod live;
pub mod metric_defs;
pub mod notifications;
pub mod project_requests;
pub mod projects;
pub mod proto_body;
pub mod purge;
pub mod read;
pub mod retention;
pub mod runs;
pub mod search;
pub mod serve;
pub mod state;
pub mod storage;
pub mod tags;
mod tar;
#[cfg(feature = "testing")]
pub mod testing;
pub mod tls;
pub mod users;
pub mod views;
