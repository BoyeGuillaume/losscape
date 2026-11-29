//! Where a user's notifications go besides the web interface: an email address, confirmed with
//! a code sent to it (so nobody has the server mail someone else), and a webhook. Changed from
//! the web interface only (a signed-in session), like the account's other settings.

use axum::Json;
use axum::extract::State;
use axum::http::StatusCode;
use serde::{Deserialize, Serialize};
use subtle::ConstantTimeEq;

use crate::auth::{AuthUser, secrets};
use crate::delivery::{check_url, webhook_payload};
use crate::error::ApiError;
use crate::read::UiError;
use crate::state::AppState;

const MAX_URL: usize = 2000;
/// How long a confirmation code works, and how often one can be asked for.
const CODE_MINUTES: i32 = 30;
const RESEND_SECONDS: i32 = 60;
const MAX_CODE_ATTEMPTS: i32 = 5;

#[derive(sqlx::FromRow, Default)]
struct Row {
    email: Option<String>,
    email_on: bool,
    pending_email: Option<String>,
    webhook_url: Option<String>,
    webhook_format: String,
    webhook_on: bool,
    webhook_secret: Option<String>,
}

#[derive(Serialize)]
pub struct EmailChannel {
    /// The server sends email (`LOSSCAPE_SMTP_URL`).
    available: bool,
    /// Confirmed.
    address: Option<String>,
    on: bool,
    /// Waiting for its code.
    pending: Option<String>,
}

#[derive(Serialize)]
pub struct WebhookChannel {
    /// The server calls webhooks (`LOSSCAPE_WEBHOOKS`).
    available: bool,
    url: Option<String>,
    format: String,
    on: bool,
    /// For checking the signature (`X-Losscape-Signature`) of what's posted.
    secret: Option<String>,
}

#[derive(Serialize)]
pub struct Channels {
    email: EmailChannel,
    webhook: WebhookChannel,
}

async fn row(state: &AppState, user: i64) -> Result<Row, ApiError> {
    Ok(sqlx::query_as(
        "SELECT email, email_on, pending_email, webhook_url, webhook_format, webhook_on,
                webhook_secret
         FROM notification_channels WHERE user_id = $1",
    )
    .bind(user)
    .fetch_optional(state.pg())
    .await?
    .unwrap_or_else(|| Row {
        webhook_format: "json".into(),
        ..Row::default()
    }))
}

async fn channels(state: &AppState, user: i64) -> Result<Channels, ApiError> {
    let r = row(state, user).await?;
    let delivery = state.delivery();
    Ok(Channels {
        email: EmailChannel {
            available: delivery.email_available(),
            on: r.email_on && r.email.is_some(),
            address: r.email,
            pending: r.pending_email,
        },
        webhook: WebhookChannel {
            available: delivery.webhooks_available(),
            on: r.webhook_on && r.webhook_url.is_some(),
            url: r.webhook_url,
            format: r.webhook_format,
            secret: r.webhook_secret,
        },
    })
}

/// `GET /api/v1/me/notification-channels`.
pub async fn get(State(state): State<AppState>, user: AuthUser) -> Result<Json<Channels>, UiError> {
    Ok(Json(channels(&state, user.id).await?))
}

#[derive(Deserialize)]
pub struct Change {
    email_on: Option<bool>,
    webhook_on: Option<bool>,
    /// Empty: removes it.
    webhook_url: Option<String>,
    webhook_format: Option<String>,
}

/// `PUT /api/v1/me/notification-channels` `{"email_on", "webhook_on", "webhook_url",
/// "webhook_format"}`, each optional.
pub async fn change(
    State(state): State<AppState>,
    user: AuthUser,
    Json(body): Json<Change>,
) -> Result<Json<Channels>, UiError> {
    user.require_session()?;
    let current = row(&state, user.id).await?;
    let delivery = state.delivery();
    if let Some(format) = &body.webhook_format
        && !matches!(format.as_str(), "json" | "slack" | "discord")
    {
        return Err(ApiError::invalid("webhook_format: json, slack or discord").into());
    }
    let url = match body.webhook_url.as_deref().map(str::trim) {
        None => current.webhook_url.clone(),
        Some("") => None,
        Some(url) => {
            if url.len() > MAX_URL {
                return Err(
                    ApiError::invalid(format!("webhook_url: at most {MAX_URL} bytes")).into(),
                );
            }
            check_url(url, delivery.allow())
                .map_err(|e| ApiError::invalid(format!("webhook_url: {e}")))?;
            Some(url.to_owned())
        }
    };
    let email_on = body.email_on.unwrap_or(current.email_on);
    if email_on && (current.email.is_none() || !delivery.email_available()) {
        return Err(ApiError::invalid(if delivery.email_available() {
            "confirm an email address first"
        } else {
            "this server doesn't send email"
        })
        .into());
    }
    let webhook_on = body.webhook_on.unwrap_or(current.webhook_on) && url.is_some();
    if body.webhook_on == Some(true) && !delivery.webhooks_available() {
        return Err(ApiError::invalid("this server doesn't call webhooks").into());
    }
    if body.webhook_on == Some(true) && url.is_none() {
        return Err(ApiError::invalid("give the webhook's URL first").into());
    }
    // A secret comes with the first URL, and stays (the receiver checks with it).
    let secret = current
        .webhook_secret
        .clone()
        .or_else(|| url.as_ref().map(|_| secrets::random_token()));
    sqlx::query(
        "INSERT INTO notification_channels
             (user_id, email_on, webhook_url, webhook_format, webhook_on, webhook_secret)
         VALUES ($1, $2, $3, $4, $5, $6)
         ON CONFLICT (user_id) DO UPDATE SET
             email_on = EXCLUDED.email_on, webhook_url = EXCLUDED.webhook_url,
             webhook_format = EXCLUDED.webhook_format, webhook_on = EXCLUDED.webhook_on,
             webhook_secret = EXCLUDED.webhook_secret",
    )
    .bind(user.id)
    .bind(email_on)
    .bind(&url)
    .bind(body.webhook_format.unwrap_or(current.webhook_format))
    .bind(webhook_on)
    .bind(&secret)
    .execute(state.pg())
    .await?;
    Ok(Json(channels(&state, user.id).await?))
}

#[derive(Deserialize)]
pub struct Address {
    address: String,
}

/// `POST /api/v1/me/notification-channels/email` `{"address"}`: sends a code to it, to confirm
/// it's yours.
pub async fn add_email(
    State(state): State<AppState>,
    user: AuthUser,
    Json(body): Json<Address>,
) -> Result<Json<Channels>, UiError> {
    user.require_session()?;
    let delivery = state.delivery();
    if !delivery.email_available() {
        return Err(ApiError::invalid("this server doesn't send email").into());
    }
    let address = body.address.trim();
    if address.len() > 254 || address.parse::<lettre::Address>().is_err() {
        return Err(ApiError::invalid("not an email address").into());
    }
    let recent: bool = sqlx::query_scalar(
        "SELECT EXISTS (SELECT 1 FROM notification_channels
                        WHERE user_id = $1 AND pending_sent_at > now() - make_interval(secs => $2))",
    )
    .bind(user.id)
    .bind(RESEND_SECONDS as f64)
    .fetch_one(state.pg())
    .await?;
    if recent {
        return Err(ApiError::new(
            StatusCode::TOO_MANY_REQUESTS,
            "too_many_requests",
            "a code was just sent: wait a minute before asking for another",
        )
        .into());
    }
    let code = confirmation_code();
    let mut body_text = format!(
        "Your code to receive {} notifications at this address: {code}\n\n\
         It works for {CODE_MINUTES} minutes. If you didn't ask for it, ignore this email: \
         nothing will be sent here.\n",
        delivery.app_name()
    );
    if let Some(settings) = delivery.settings_url() {
        body_text.push_str(&format!("\nEnter it at {settings}\n"));
    }
    delivery
        .send_email(
            address,
            &format!("[{}] Your confirmation code", delivery.app_name()),
            body_text,
        )
        .await
        .map_err(|e| ApiError::new(StatusCode::BAD_GATEWAY, "email_failed", e))?;
    sqlx::query(
        "INSERT INTO notification_channels
             (user_id, pending_email, pending_code_hash, pending_sent_at, pending_attempts)
         VALUES ($1, $2, $3, now(), 0)
         ON CONFLICT (user_id) DO UPDATE SET
             pending_email = EXCLUDED.pending_email,
             pending_code_hash = EXCLUDED.pending_code_hash,
             pending_sent_at = now(), pending_attempts = 0",
    )
    .bind(user.id)
    .bind(address)
    .bind(hash(&code))
    .execute(state.pg())
    .await?;
    tracing::info!(user = user.id, "notification email to confirm");
    Ok(Json(channels(&state, user.id).await?))
}

#[derive(Deserialize)]
pub struct Code {
    code: String,
}

/// `POST /api/v1/me/notification-channels/email/confirm` `{"code"}`: the address becomes the
/// one notifications go to, and they do.
pub async fn confirm_email(
    State(state): State<AppState>,
    user: AuthUser,
    Json(body): Json<Code>,
) -> Result<Json<Channels>, UiError> {
    user.require_session()?;
    let pending: Option<(Option<String>, Option<String>, i32, bool)> = sqlx::query_as(
        "UPDATE notification_channels SET pending_attempts = pending_attempts + 1
         WHERE user_id = $1 AND pending_email IS NOT NULL
         RETURNING pending_email, pending_code_hash, pending_attempts,
                   pending_sent_at > now() - make_interval(mins => $2)",
    )
    .bind(user.id)
    .bind(CODE_MINUTES)
    .fetch_optional(state.pg())
    .await?;
    let refused = |message: &str| ApiError::invalid(message.to_owned());
    let Some((Some(_), Some(expected), attempts, fresh)) = pending else {
        return Err(refused("no address waits for a code: ask for one first").into());
    };
    if !fresh {
        return Err(refused("this code has expired: ask for another").into());
    }
    if attempts > MAX_CODE_ATTEMPTS {
        return Err(refused("too many wrong codes: ask for another").into());
    }
    let given = hash(body.code.trim());
    if !bool::from(given.as_bytes().ct_eq(expected.as_bytes())) {
        return Err(refused("wrong code").into());
    }
    sqlx::query(
        "UPDATE notification_channels SET email = pending_email, email_on = true,
             pending_email = NULL, pending_code_hash = NULL, pending_sent_at = NULL,
             pending_attempts = 0
         WHERE user_id = $1",
    )
    .bind(user.id)
    .execute(state.pg())
    .await?;
    tracing::info!(user = user.id, "notification email confirmed");
    Ok(Json(channels(&state, user.id).await?))
}

/// `DELETE /api/v1/me/notification-channels/email`: forgets the address (and one waiting).
pub async fn remove_email(
    State(state): State<AppState>,
    user: AuthUser,
) -> Result<Json<Channels>, UiError> {
    user.require_session()?;
    sqlx::query(
        "UPDATE notification_channels SET email = NULL, email_on = false, pending_email = NULL,
             pending_code_hash = NULL, pending_sent_at = NULL, pending_attempts = 0
         WHERE user_id = $1",
    )
    .bind(user.id)
    .execute(state.pg())
    .await?;
    Ok(Json(channels(&state, user.id).await?))
}

/// `POST /api/v1/me/notification-channels/webhook/secret`: a new secret, the old one stops
/// working.
pub async fn new_secret(
    State(state): State<AppState>,
    user: AuthUser,
) -> Result<Json<Channels>, UiError> {
    user.require_session()?;
    sqlx::query("UPDATE notification_channels SET webhook_secret = $2 WHERE user_id = $1")
        .bind(user.id)
        .bind(secrets::random_token())
        .execute(state.pg())
        .await?;
    Ok(Json(channels(&state, user.id).await?))
}

#[derive(Deserialize)]
pub struct Test {
    channel: String,
}

/// `POST /api/v1/me/notification-channels/test` `{"channel": "email" | "webhook"}`: sends an
/// example now, and says what went wrong if it couldn't.
pub async fn test(
    State(state): State<AppState>,
    user: AuthUser,
    Json(body): Json<Test>,
) -> Result<StatusCode, UiError> {
    user.require_session()?;
    let r = row(&state, user.id).await?;
    let delivery = state.delivery();
    let failed = |e: String| ApiError::new(StatusCode::BAD_GATEWAY, "delivery_failed", e);
    match body.channel.as_str() {
        "email" => {
            let to = r
                .email
                .ok_or_else(|| ApiError::invalid("confirm an email address first"))?;
            delivery
                .send_email(
                    &to,
                    &format!("[{}] Test notification", delivery.app_name()),
                    "This is how run notifications will reach you.\n".into(),
                )
                .await
                .map_err(failed)?;
        }
        "webhook" => {
            let url = r
                .webhook_url
                .ok_or_else(|| ApiError::invalid("give the webhook's URL first"))?;
            let payload = webhook_payload(
                &r.webhook_format,
                "finished",
                uuid::Uuid::nil(),
                "test-notification",
                "example",
                0,
                None,
            );
            delivery
                .post_webhook(
                    &url,
                    r.webhook_secret.as_deref().unwrap_or_default(),
                    &payload,
                )
                .await
                .map_err(failed)?;
        }
        _ => return Err(ApiError::invalid("channel: email or webhook").into()),
    }
    Ok(StatusCode::NO_CONTENT)
}

/// Six digits, from the system's random numbers.
fn confirmation_code() -> String {
    let mut bytes = [0u8; 4];
    getrandom::fill(&mut bytes).expect("system randomness");
    format!("{:06}", u32::from_le_bytes(bytes) % 1_000_000)
}

fn hash(code: &str) -> String {
    secrets::sha256(code)
        .iter()
        .map(|b| format!("{b:02x}"))
        .collect()
}
