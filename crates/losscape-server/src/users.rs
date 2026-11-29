//! The administrator's list of accounts, and deleting one.
//!
//! Deleting an account takes its sessions, API keys, linked external sign-ins, memberships,
//! notifications and settings with it, at once. What it did stays: its runs and checkpoints
//! belong to their projects (who started them becomes unknown). Projects it owns become the
//! administrator's: a project always has someone to answer for it.

use axum::Json;
use axum::extract::{Path, State};
use axum::http::StatusCode;
use serde::{Deserialize, Serialize};

use crate::auth::{AuthUser, forbidden};
use crate::error::ApiError;
use crate::read::UiError;
use crate::state::AppState;

fn require_admin(user: &AuthUser) -> Result<(), ApiError> {
    user.require_session()?;
    if !user.is_admin {
        return Err(forbidden("administrators only"));
    }
    Ok(())
}

#[derive(Serialize, sqlx::FromRow)]
pub struct Account {
    username: String,
    display_name: Option<String>,
    email: Option<String>,
    is_admin: bool,
    /// Can't sign in (an administrator account with LOSSCAPE_ADMIN=forbidden, say).
    disabled: bool,
    created_at_ms: i64,
    /// Its latest sign-in or use of an API key; null: never.
    last_seen_ms: Option<i64>,
    /// Projects it owns: they become the administrator's if it's deleted.
    owns: Vec<String>,
    /// Projects it's a member of, owned ones included.
    projects: i64,
    /// Runs it started (since that's been recorded).
    runs: i64,
    /// Signs in with an external provider (GitHub, single sign-on...).
    external: bool,
}

/// `GET /api/v1/admin/users` (administrator): every account, newest first.
pub async fn list(
    State(state): State<AppState>,
    user: AuthUser,
) -> Result<Json<Vec<Account>>, UiError> {
    require_admin(&user)?;
    Ok(Json(
        sqlx::query_as(
            "SELECT u.username, u.display_name, u.email, u.is_admin,
                    u.disabled_at IS NOT NULL AS disabled,
                    (extract(epoch from u.created_at) * 1000)::bigint AS created_at_ms,
                    (extract(epoch from GREATEST(
                        (SELECT max(created_at) FROM sessions s WHERE s.user_id = u.id),
                        (SELECT max(last_used_at) FROM api_keys k WHERE k.user_id = u.id)
                    )) * 1000)::bigint AS last_seen_ms,
                    COALESCE((SELECT array_agg(p.name ORDER BY p.name)
                              FROM project_members m JOIN projects p ON p.id = m.project_id
                              WHERE m.user_id = u.id AND m.role = 'owner'), '{}') AS owns,
                    (SELECT count(*) FROM project_members m WHERE m.user_id = u.id) AS projects,
                    (SELECT count(*) FROM runs r WHERE r.created_by = u.id) AS runs,
                    EXISTS (SELECT 1 FROM user_identities i WHERE i.user_id = u.id) AS external
             FROM users u
             ORDER BY u.created_at DESC",
        )
        .fetch_all(state.pg())
        .await?,
    ))
}

#[derive(Deserialize, Default)]
pub struct Delete {
    /// The administrator agrees to take over the projects it owns.
    #[serde(default)]
    take_projects: bool,
}

/// `DELETE /api/v1/admin/users/{username}` `{"take_projects": true}` (administrator): the
/// account, for good. Its projects, if any, become the administrator's, which takes saying so.
pub async fn delete(
    State(state): State<AppState>,
    user: AuthUser,
    Path(username): Path<String>,
    body: Option<Json<Delete>>,
) -> Result<StatusCode, UiError> {
    require_admin(&user)?;
    let body = body.map(|b| b.0).unwrap_or_default();
    let mut tx = state.pg().begin().await?;
    let found: Option<i64> =
        sqlx::query_scalar("SELECT id FROM users WHERE lower(username) = lower($1) FOR UPDATE")
            .bind(&username)
            .fetch_optional(&mut *tx)
            .await?;
    let Some(id) = found else {
        return Err(ApiError::new(
            StatusCode::NOT_FOUND,
            "unknown_user",
            format!("no account named {username}"),
        )
        .into());
    };
    if id == user.id {
        return Err(ApiError::invalid(
            "you can't delete your own account here: you'd lock yourself out",
        )
        .into());
    }
    let owned: Vec<(i64, String)> = sqlx::query_as(
        "SELECT p.id, p.name FROM project_members m JOIN projects p ON p.id = m.project_id
         WHERE m.user_id = $1 AND m.role = 'owner' ORDER BY p.name",
    )
    .bind(id)
    .fetch_all(&mut *tx)
    .await?;
    if !owned.is_empty() && !body.take_projects {
        let names: Vec<&str> = owned.iter().map(|(_, n)| n.as_str()).collect();
        return Err(ApiError::new(
            StatusCode::CONFLICT,
            "owns_projects",
            format!(
                "{username} owns {}: they become yours when it's deleted; say so (take_projects)",
                names.join(", ")
            ),
        )
        .into());
    }
    for (project, _) in &owned {
        // One owner per project: theirs goes before yours comes.
        sqlx::query("DELETE FROM project_members WHERE project_id = $1 AND user_id = $2")
            .bind(project)
            .bind(id)
            .execute(&mut *tx)
            .await?;
        sqlx::query(
            "INSERT INTO project_members (project_id, user_id, role) VALUES ($1, $2, 'owner')
             ON CONFLICT (project_id, user_id) DO UPDATE SET role = 'owner'",
        )
        .bind(project)
        .bind(user.id)
        .execute(&mut *tx)
        .await?;
    }
    // Sessions, keys, memberships, notifications... go with it (ON DELETE CASCADE); its runs
    // and checkpoints stay, with no one as their creator.
    sqlx::query("DELETE FROM users WHERE id = $1")
        .bind(id)
        .execute(&mut *tx)
        .await?;
    tx.commit().await?;
    // Its keys may be cached, and its roles, and the projects that changed owner.
    let caches = state.auth_caches();
    caches.forget_api_keys();
    caches.forget_user(id);
    for (project, _) in &owned {
        caches.forget_project(*project);
    }
    tracing::info!(
        admin = user.id,
        deleted = id,
        username,
        projects = owned.len(),
        "account deleted"
    );
    Ok(StatusCode::NO_CONTENT)
}
