use std::collections::HashMap;
use std::sync::{Arc, RwLock, Weak};
use std::time::Duration;

use axum::http::StatusCode;
use sqlx::PgPool;
use sqlx::postgres::PgPoolOptions;
use subtle::ConstantTimeEq;
use tokio::task::JoinHandle;
use uuid::Uuid;

use crate::auth::oauth::OAuthRuntime;
use crate::auth::{AuthCaches, secrets};
use crate::config::{AdminPolicy, AuthConfig, Branding, Config, SetupToken, Signup};
use crate::error::ApiError;
use crate::ingest::{IngestQueue, spawn_flusher};
use crate::live::LiveHub;
use crate::storage::Storage;

/// Limits of one query made on behalf of a user: bytes, and seconds.
const CLICKHOUSE_READ_MEMORY: &str = "2000000000";
const CLICKHOUSE_READ_SECONDS: &str = "60";

/// The token that makes someone administrator: needed while there's none (and one is
/// allowed), whether there are no accounts yet or only ordinary ones (after admin was
/// forbidden, say). Shown in the log, or set in the settings.
async fn setup_token(pg: &PgPool, auth: &AuthConfig) -> Result<Option<String>, StartError> {
    if auth.admin == AdminPolicy::Forbidden || matches!(auth.setup_token, SetupToken::NotRequired) {
        return Ok(None);
    }
    let (accounts, admin): (bool, bool) = sqlx::query_as(
        "SELECT EXISTS (SELECT 1 FROM users),
                EXISTS (SELECT 1 FROM users WHERE is_admin AND disabled_at IS NULL)",
    )
    .fetch_one(pg)
    .await?;
    if admin {
        return Ok(None);
    }
    Ok(match &auth.setup_token {
        SetupToken::Fixed(token) => Some(token.clone()),
        _ => {
            let token = secrets::random_token();
            // Not through the log filter: this has to be seen, and only ever goes out while
            // there's no administrator to protect.
            if accounts {
                eprintln!(
                    "\n  This server has no administrator. To make an account its administrator, sign in\n  with it and use this setup token (Settings, Account):\n\n      {token}\n"
                );
            } else {
                eprintln!(
                    "\n  No accounts yet. To create the first one, the administrator, use this setup token:\n\n      {token}\n"
                );
            }
            Some(token)
        }
    })
}

pub type StartError = Box<dyn std::error::Error + Send + Sync>;

#[derive(Clone)]
pub struct AppState(Arc<Inner>);

/// For what watches over something else in the background, and shouldn't keep the server up.
#[derive(Clone)]
pub struct WeakAppState(Weak<Inner>);

impl WeakAppState {
    pub fn upgrade(&self) -> Option<AppState> {
        self.0.upgrade().map(AppState)
    }
}

struct Inner {
    pg: PgPool,
    ch: clickhouse::Client,
    ch_read: clickhouse::Client,
    auth: AuthConfig,
    auth_caches: AuthCaches,
    oauth: OAuthRuntime,
    ingest: IngestQueue,
    live: Arc<LiveHub>,
    branding: Branding,
    live_recheck: Duration,
    /// Asked for when creating the first account; None once there are accounts.
    setup_token: Option<String>,
    /// run id -> project id. Runs never change project; entries go when runs are deleted.
    run_projects: RwLock<HashMap<Uuid, i64>>,
    /// Where checkpoints are kept, if anywhere.
    storage: Option<Storage>,
    max_checkpoint_bytes: u64,
    /// Wakes the checkpoint cleaner (files of deleted checkpoints to delete).
    clean: tokio::sync::Notify,
    /// Email and webhooks, for notifications.
    delivery: crate::delivery::Delivery,
}

impl AppState {
    /// Connects to both stores, applies migrations and starts the ingest flusher.
    /// The flusher handle completes once every `AppState` clone is dropped and the
    /// queue is drained; await it on shutdown.
    pub async fn start(config: &Config) -> Result<(Self, JoinHandle<()>), StartError> {
        let pg = PgPoolOptions::new()
            .max_connections(16)
            .acquire_timeout(Duration::from_secs(5))
            .connect(&config.database_url)
            .await?;
        sqlx::migrate!("./migrations/postgres").run(&pg).await?;
        let ch = crate::clickhouse_store::connect_and_migrate(&config.clickhouse).await?;

        let setup_token = setup_token(&pg, &config.auth).await?;
        if config.auth.projects_locked() {
            tracing::info!(
                "projects are locked: new ones take an administrator's approval, and there can be none (LOSSCAPE_ADMIN=forbidden, LOSSCAPE_PROJECTS=approval)"
            );
        }
        if config.auth.admin == AdminPolicy::Forbidden && config.auth.signup == Signup::Closed {
            tracing::warn!(
                "LOSSCAPE_ADMIN=forbidden with LOSSCAPE_SIGNUP=closed: no new accounts can be made, only existing ones (and external sign-in links) are used"
            );
        }
        // Opened now, so that a wrong location stops the server right away.
        let storage = config.storage.as_deref().map(Storage::open).transpose()?;
        if let Some(storage) = &storage {
            tracing::info!(storage = %storage.description, "checkpoints kept in");
        }
        let ch_read = ch
            .clone()
            .with_option("max_memory_usage", CLICKHOUSE_READ_MEMORY)
            .with_option("max_execution_time", CLICKHOUSE_READ_SECONDS);
        let delivery = crate::delivery::Delivery::new(
            &config.notify,
            config.auth.public_url.clone(),
            config.branding.app_name.clone(),
        )?;
        let live = Arc::new(LiveHub::default());
        let (ingest, flusher) =
            spawn_flusher(pg.clone(), ch.clone(), live.clone(), config.ingest.clone());
        let state = Self(Arc::new(Inner {
            pg,
            ch,
            ch_read,
            auth: config.auth.clone(),
            auth_caches: AuthCaches::default(),
            oauth: OAuthRuntime::default(),
            ingest,
            live,
            branding: config.branding.clone(),
            live_recheck: config.live_recheck,
            setup_token,
            run_projects: RwLock::default(),
            storage,
            max_checkpoint_bytes: config.max_checkpoint_bytes,
            clean: tokio::sync::Notify::new(),
            delivery,
        }));
        Ok((state, flusher))
    }

    pub fn downgrade(&self) -> WeakAppState {
        WeakAppState(Arc::downgrade(&self.0))
    }

    pub fn live_recheck(&self) -> Duration {
        self.0.live_recheck
    }

    pub fn setup_token(&self) -> Option<&str> {
        self.0.setup_token.as_deref()
    }

    /// Whoever reaches a new server first can't become its administrator just by being first:
    /// they have to be able to see its log, or to have been given the token.
    pub fn check_setup_token(&self, given: Option<&str>) -> Result<(), ApiError> {
        let Some(expected) = self.setup_token() else {
            return Ok(());
        };
        let given = given.unwrap_or_default().trim();
        if bool::from(given.as_bytes().ct_eq(expected.as_bytes())) {
            return Ok(());
        }
        Err(ApiError::new(
            StatusCode::FORBIDDEN,
            "setup_token_required",
            "this needs the setup token from the server's log",
        ))
    }

    pub fn storage(&self) -> Option<&Storage> {
        self.0.storage.as_ref()
    }

    pub fn delivery(&self) -> &crate::delivery::Delivery {
        &self.0.delivery
    }

    pub fn max_checkpoint_bytes(&self) -> u64 {
        self.0.max_checkpoint_bytes
    }

    /// Has the checkpoint cleaner run now rather than at its next round.
    pub fn clean_soon(&self) {
        self.0.clean.notify_one();
    }

    /// Resolves when [`clean_soon`](Self::clean_soon) was called.
    pub async fn clean_requested(&self) {
        self.0.clean.notified().await;
    }

    pub fn pg(&self) -> &PgPool {
        &self.0.pg
    }

    pub fn ch(&self) -> &clickhouse::Client {
        &self.0.ch
    }

    /// For what users ask to read: within limits, so one request can't take over ClickHouse.
    pub fn ch_read(&self) -> &clickhouse::Client {
        &self.0.ch_read
    }

    pub fn auth_config(&self) -> &AuthConfig {
        &self.0.auth
    }

    pub fn auth_caches(&self) -> &AuthCaches {
        &self.0.auth_caches
    }

    pub fn oauth(&self) -> &OAuthRuntime {
        &self.0.oauth
    }

    pub fn ingest(&self) -> &IngestQueue {
        &self.0.ingest
    }

    pub fn branding(&self) -> &Branding {
        &self.0.branding
    }

    pub fn live(&self) -> &Arc<LiveHub> {
        &self.0.live
    }

    pub fn remember_run(&self, run_id: Uuid, project_id: i64) {
        self.0
            .run_projects
            .write()
            .expect("not poisoned")
            .insert(run_id, project_id);
    }

    /// Drops cached runs (deleted runs, or every run of a deleted project).
    pub fn forget_runs(&self, gone: impl Fn(&Uuid, &i64) -> bool) {
        self.0
            .run_projects
            .write()
            .expect("not poisoned")
            .retain(|run, project| !gone(run, project));
    }

    pub async fn project_of(&self, run_id: Uuid) -> Result<i64, ApiError> {
        if let Some(&id) = self
            .0
            .run_projects
            .read()
            .expect("not poisoned")
            .get(&run_id)
        {
            return Ok(id);
        }
        let project_id: i64 = sqlx::query_scalar("SELECT project_id FROM runs WHERE id = $1")
            .bind(run_id)
            .fetch_optional(self.pg())
            .await?
            .ok_or_else(ApiError::unknown_run)?;
        self.remember_run(run_id, project_id);
        Ok(project_id)
    }
}
