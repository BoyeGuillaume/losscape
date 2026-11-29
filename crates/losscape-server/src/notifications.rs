//! Notifications: a run started or ended (finished, failed, killed, crashed). Each member of its
//! project, and whoever started it, decides per project: about all runs, only their own (the
//! default), or none; and can mute one run. Read by the web interface, which polls for them.

use std::time::Duration;

use axum::Json;
use axum::extract::{Path, Query, State};
use axum::http::StatusCode;
use serde::{Deserialize, Serialize};
use sqlx::PgPool;
use uuid::Uuid;

use crate::auth::{self, AuthUser, Role, members};
use crate::error::ApiError;
use crate::read::{UiError, parse_run_id, unknown_project};
use crate::state::AppState;

/// How often runs gone silent are looked for (a run is crashed after 2 minutes without a
/// heartbeat).
const CRASH_CHECK_EVERY: Duration = Duration::from_secs(30);
/// Notifications are kept this long.
const KEEP_DAYS: i32 = 30;
const MAX_LIST: i64 = 100;
/// A run started longer ago than this (synced later, from offline) isn't announced as started.
const LIVE_START: &str = "10 minutes";

/// What happened to a run.
#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Kind {
    Started,
    Finished,
    Failed,
    Killed,
    Crashed,
}

impl Kind {
    fn as_str(self) -> &'static str {
        match self {
            Kind::Started => "started",
            Kind::Finished => "finished",
            Kind::Failed => "failed",
            Kind::Killed => "killed",
            Kind::Crashed => "crashed",
        }
    }

    /// The end a run's final state is, if it is one.
    pub fn ended(state: &str) -> Option<Self> {
        match state {
            "finished" => Some(Kind::Finished),
            "failed" => Some(Kind::Failed),
            "killed" => Some(Kind::Killed),
            "crashed" => Some(Kind::Crashed),
            _ => None,
        }
    }
}

/// Tells who wants to know that `kind` happened to `run`, and queues it for their email and
/// webhook, where this server sends them. Returns how many were told.
pub async fn notify(state: &AppState, run: Uuid, kind: Kind) -> Result<i64, sqlx::Error> {
    let delivery = state.delivery();
    sqlx::query_scalar(
        "WITH told AS (
             INSERT INTO notifications (user_id, run_id, kind)
             SELECT who.user_id, r.id, $2
             FROM runs r
             CROSS JOIN LATERAL (
                 SELECT m.user_id FROM project_members m WHERE m.project_id = r.project_id
                 UNION SELECT r.created_by WHERE r.created_by IS NOT NULL
             ) who
             LEFT JOIN notification_settings s
                 ON s.user_id = who.user_id AND s.project_id = r.project_id
             WHERE r.id = $1
               AND CASE COALESCE(s.level, 'mine')
                       WHEN 'all' THEN true
                       WHEN 'mine' THEN who.user_id = r.created_by
                       ELSE false
                   END
               AND NOT EXISTS (
                   SELECT 1 FROM run_mutes mu WHERE mu.user_id = who.user_id AND mu.run_id = r.id
               )
             RETURNING id, user_id
         ), queued AS (
             INSERT INTO notification_deliveries (notification_id, channel)
             SELECT told.id, c.channel
             FROM told
             JOIN notification_channels ch ON ch.user_id = told.user_id
             CROSS JOIN LATERAL (VALUES
                 ('email', $3 AND ch.email_on AND ch.email IS NOT NULL),
                 ('webhook', $4 AND ch.webhook_on AND ch.webhook_url IS NOT NULL)
             ) c (channel, wanted)
             WHERE c.wanted
             RETURNING 1
         )
         SELECT count(*) FROM told",
    )
    .bind(run)
    .bind(kind.as_str())
    .bind(delivery.email_available())
    .bind(delivery.webhooks_available())
    .fetch_one(state.pg())
    .await
}

/// Like [`notify`], for request handlers: a failure is logged, never the request's.
pub async fn notify_quietly(state: &AppState, run: Uuid, kind: Kind) {
    if let Err(err) = notify(state, run, kind).await {
        tracing::warn!(%run, ?kind, %err, "notifying failed");
    }
}

/// A new run: announced if it's starting now, not if it ran long ago and is only being synced.
pub async fn run_created(state: &AppState, run: Uuid) {
    let live: Result<bool, _> = sqlx::query_scalar(&format!(
        "SELECT COALESCE(client_created_at, created_at) > now() - interval '{LIVE_START}'
         FROM runs WHERE id = $1"
    ))
    .bind(run)
    .fetch_one(state.pg())
    .await;
    if live.unwrap_or(false) {
        notify_quietly(state, run, Kind::Started).await;
    }
}

/// Runs that just went silent: announced as crashed, once each (until they come back).
pub async fn announce_crashes(state: &AppState) -> Result<u64, sqlx::Error> {
    let runs: Vec<Uuid> = sqlx::query_scalar(
        "UPDATE runs SET crash_notified_at = now()
         WHERE state = 'running' AND crash_notified_at IS NULL AND archived_at IS NULL
           AND heartbeat_at < now() - interval '2 minutes'
           AND heartbeat_at > now() - interval '1 day'
         RETURNING id",
    )
    .fetch_all(state.pg())
    .await?;
    for &run in &runs {
        notify(state, run, Kind::Crashed).await?;
    }
    Ok(runs.len() as u64)
}

/// Looks for crashed runs, and drops old notifications, in the background.
pub fn spawn_watch(state: AppState) -> tokio::task::JoinHandle<()> {
    tokio::spawn(async move {
        let mut ticks = 0u64;
        loop {
            tokio::time::sleep(CRASH_CHECK_EVERY).await;
            match announce_crashes(&state).await {
                Ok(0) => {}
                Ok(n) => tracing::info!(runs = n, "crashed runs announced"),
                Err(err) => tracing::warn!(%err, "looking for crashed runs failed"),
            }
            ticks += 1;
            // About hourly.
            if ticks.is_multiple_of(120)
                && let Err(err) = forget_old(state.pg()).await
            {
                tracing::warn!(%err, "deleting old notifications failed");
            }
        }
    })
}

pub async fn forget_old(pg: &PgPool) -> Result<u64, sqlx::Error> {
    Ok(sqlx::query(
        "DELETE FROM notifications WHERE created_at < now() - make_interval(days => $1)",
    )
    .bind(KEEP_DAYS)
    .execute(pg)
    .await?
    .rows_affected())
}

#[derive(Serialize, sqlx::FromRow)]
pub struct Notification {
    id: i64,
    kind: String,
    run_id: Uuid,
    run_name: String,
    project: String,
    created_at_ms: i64,
    read: bool,
}

#[derive(Serialize)]
pub struct Notifications {
    unread: i64,
    items: Vec<Notification>,
}

#[derive(Deserialize)]
pub struct ListParams {
    /// Only these newer than this id.
    after: Option<i64>,
    limit: Option<i64>,
}

/// Only about runs of projects the user can still see.
const VISIBLE: &str = "FROM notifications n
     JOIN runs r ON r.id = n.run_id
     JOIN projects p ON p.id = r.project_id
     LEFT JOIN project_members m ON m.project_id = p.id AND m.user_id = $1
     WHERE n.user_id = $1 AND (m.user_id IS NOT NULL OR $2)";

/// `GET /api/v1/me/notifications[?after=<id>&limit=]`: newest first, with how many are unread.
pub async fn list(
    State(state): State<AppState>,
    user: AuthUser,
    Query(params): Query<ListParams>,
) -> Result<Json<Notifications>, UiError> {
    let limit = params.limit.unwrap_or(30).clamp(1, MAX_LIST);
    let items = sqlx::query_as(&format!(
        "SELECT n.id, n.kind, n.run_id, r.name AS run_name, p.name AS project,
                (extract(epoch from n.created_at) * 1000)::bigint AS created_at_ms,
                n.read_at IS NOT NULL AS read
         {VISIBLE} AND n.id > $3
         ORDER BY n.id DESC LIMIT $4"
    ))
    .bind(user.id)
    .bind(user.is_admin)
    .bind(params.after.unwrap_or(0))
    .bind(limit)
    .fetch_all(state.pg())
    .await?;
    let unread = sqlx::query_scalar(&format!("SELECT count(*) {VISIBLE} AND n.read_at IS NULL"))
        .bind(user.id)
        .bind(user.is_admin)
        .fetch_one(state.pg())
        .await?;
    Ok(Json(Notifications { unread, items }))
}

#[derive(Deserialize)]
pub struct MarkRead {
    #[serde(default)]
    ids: Vec<i64>,
    #[serde(default)]
    all: bool,
}

/// `POST /api/v1/me/notifications/read` `{"ids": [...]}` or `{"all": true}`.
pub async fn mark_read(
    State(state): State<AppState>,
    user: AuthUser,
    Json(body): Json<MarkRead>,
) -> Result<StatusCode, UiError> {
    if body.ids.len() > MAX_LIST as usize {
        return Err(ApiError::invalid(format!("ids: at most {MAX_LIST}")).into());
    }
    sqlx::query(
        "UPDATE notifications SET read_at = now()
         WHERE user_id = $1 AND read_at IS NULL AND ($2 OR id = ANY($3))",
    )
    .bind(user.id)
    .bind(body.all)
    .bind(&body.ids)
    .execute(state.pg())
    .await?;
    Ok(StatusCode::NO_CONTENT)
}

#[derive(Serialize, Deserialize)]
pub struct Level {
    /// `all`, `mine` or `none`.
    level: String,
}

/// `GET /api/v1/projects/{project}/notifications`: the caller's choice for this project.
pub async fn project_level(
    State(state): State<AppState>,
    user: AuthUser,
    Path(project): Path<String>,
) -> Result<Json<Level>, UiError> {
    let project_id = members::project_id(&state, &project).await?;
    auth::require_role(&state, &user, project_id, Role::Guest, unknown_project).await?;
    let level: Option<String> = sqlx::query_scalar(
        "SELECT level FROM notification_settings WHERE user_id = $1 AND project_id = $2",
    )
    .bind(user.id)
    .bind(project_id)
    .fetch_optional(state.pg())
    .await?;
    Ok(Json(Level {
        level: level.unwrap_or_else(|| "mine".into()),
    }))
}

/// `PUT /api/v1/projects/{project}/notifications` `{"level": "all" | "mine" | "none"}`.
pub async fn set_project_level(
    State(state): State<AppState>,
    user: AuthUser,
    Path(project): Path<String>,
    Json(body): Json<Level>,
) -> Result<StatusCode, UiError> {
    if !matches!(body.level.as_str(), "all" | "mine" | "none") {
        return Err(ApiError::invalid("level: all, mine or none").into());
    }
    let project_id = members::project_id(&state, &project).await?;
    auth::require_role(&state, &user, project_id, Role::Guest, unknown_project).await?;
    sqlx::query(
        "INSERT INTO notification_settings (user_id, project_id, level) VALUES ($1, $2, $3)
         ON CONFLICT (user_id, project_id) DO UPDATE SET level = EXCLUDED.level",
    )
    .bind(user.id)
    .bind(project_id)
    .bind(&body.level)
    .execute(state.pg())
    .await?;
    Ok(StatusCode::NO_CONTENT)
}

#[derive(Serialize)]
pub struct Muted {
    muted: bool,
}

/// `GET /api/v1/runs/{run}/mute`: whether the caller muted this run.
pub async fn run_muted(
    State(state): State<AppState>,
    user: AuthUser,
    Path(run): Path<String>,
) -> Result<Json<Muted>, UiError> {
    let run_id = parse_run_id(&run)?;
    auth::require_run(&state, &user, run_id, Role::Guest).await?;
    let muted = sqlx::query_scalar(
        "SELECT EXISTS (SELECT 1 FROM run_mutes WHERE user_id = $1 AND run_id = $2)",
    )
    .bind(user.id)
    .bind(run_id)
    .fetch_one(state.pg())
    .await?;
    Ok(Json(Muted { muted }))
}

/// `PUT /api/v1/runs/{run}/mute`: no more notifications about this run, for the caller.
pub async fn mute_run(
    State(state): State<AppState>,
    user: AuthUser,
    Path(run): Path<String>,
) -> Result<StatusCode, UiError> {
    let run_id = parse_run_id(&run)?;
    auth::require_run(&state, &user, run_id, Role::Guest).await?;
    sqlx::query("INSERT INTO run_mutes (user_id, run_id) VALUES ($1, $2) ON CONFLICT DO NOTHING")
        .bind(user.id)
        .bind(run_id)
        .execute(state.pg())
        .await?;
    Ok(StatusCode::NO_CONTENT)
}

/// `DELETE /api/v1/runs/{run}/mute`.
pub async fn unmute_run(
    State(state): State<AppState>,
    user: AuthUser,
    Path(run): Path<String>,
) -> Result<StatusCode, UiError> {
    let run_id = parse_run_id(&run)?;
    auth::require_run(&state, &user, run_id, Role::Guest).await?;
    sqlx::query("DELETE FROM run_mutes WHERE user_id = $1 AND run_id = $2")
        .bind(user.id)
        .bind(run_id)
        .execute(state.pg())
        .await?;
    Ok(StatusCode::NO_CONTENT)
}
