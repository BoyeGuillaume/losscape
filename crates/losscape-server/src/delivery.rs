//! Notifications beyond the web interface: by email (with `LOSSCAPE_SMTP_URL`), and posted to
//! webhooks (unless `LOSSCAPE_WEBHOOKS=off`). Queued when a notification is made, sent in the
//! background with retries, so a slow mail server or webhook never holds up a run.
//!
//! Webhooks are URLs users give: the server only calls public addresses (and the networks of
//! `LOSSCAPE_WEBHOOK_ALLOW`), never its own network, so they can't be used to reach what's
//! behind it. Checked on the addresses actually connected to, after DNS, and no redirect is
//! followed.

use std::net::{IpAddr, SocketAddr};
use std::sync::Arc;
use std::time::Duration;

use hmac::{Hmac, KeyInit, Mac};
use lettre::message::Mailbox;
use lettre::message::header::ContentType;
use lettre::{AsyncSmtpTransport, AsyncTransport, Message, Tokio1Executor};
use serde_json::{Value, json};
use sha2::Sha256;
use uuid::Uuid;

use crate::config::{IpNet, NotifyConfig};
use crate::state::AppState;

const EVERY: Duration = Duration::from_secs(5);
const BATCH: i64 = 50;
/// Tries before a delivery is given up.
const MAX_ATTEMPTS: i32 = 6;
const WEBHOOK_TIMEOUT: Duration = Duration::from_secs(10);
/// The header with the payload's HMAC-SHA256, keyed with the webhook's secret.
pub const SIGNATURE_HEADER: &str = "x-losscape-signature";

pub struct Delivery {
    mailer: Option<(AsyncSmtpTransport<Tokio1Executor>, Mailbox)>,
    webhooks: Option<reqwest::Client>,
    /// Networks webhooks may reach besides public addresses.
    allow: Vec<IpNet>,
    public_url: Option<String>,
    app_name: String,
}

impl Delivery {
    pub fn new(
        config: &NotifyConfig,
        public_url: Option<String>,
        app_name: String,
    ) -> Result<Self, String> {
        let mailer = match (&config.smtp_url, &config.email_from) {
            (Some(url), Some(from)) => {
                let transport = AsyncSmtpTransport::<Tokio1Executor>::from_url(url)
                    .map_err(|e| format!("LOSSCAPE_SMTP_URL: {e}"))?
                    .timeout(Some(Duration::from_secs(20)))
                    .build();
                let from: Mailbox = from
                    .parse()
                    .map_err(|e| format!("LOSSCAPE_EMAIL_FROM {from:?}: {e}"))?;
                Some((transport, from))
            }
            _ => None,
        };
        let webhooks = if config.webhooks {
            Some(
                reqwest::Client::builder()
                    .dns_resolver(Arc::new(Guarded(Arc::new(config.webhook_allow.clone()))))
                    .redirect(reqwest::redirect::Policy::none())
                    .no_proxy()
                    .connect_timeout(Duration::from_secs(5))
                    .timeout(WEBHOOK_TIMEOUT)
                    .user_agent(format!("losscape/{}", losscape_core::VERSION))
                    .build()
                    .map_err(|e| format!("webhook client: {e}"))?,
            )
        } else {
            None
        };
        Ok(Self {
            mailer,
            webhooks,
            allow: config.webhook_allow.clone(),
            public_url,
            app_name,
        })
    }

    /// Nothing sent but in the web interface: for tests, and servers without the settings.
    pub fn none() -> Self {
        Self {
            mailer: None,
            webhooks: None,
            allow: Vec::new(),
            public_url: None,
            app_name: "losscape".into(),
        }
    }

    pub fn email_available(&self) -> bool {
        self.mailer.is_some()
    }

    pub fn webhooks_available(&self) -> bool {
        self.webhooks.is_some()
    }

    pub fn allow(&self) -> &[IpNet] {
        &self.allow
    }

    pub async fn send_email(&self, to: &str, subject: &str, body: String) -> Result<(), String> {
        let Some((mailer, from)) = &self.mailer else {
            return Err("this server doesn't send email".into());
        };
        let to: Mailbox = to.parse().map_err(|e| format!("{to:?}: {e}"))?;
        let message = Message::builder()
            .from(from.clone())
            .to(to)
            .subject(subject)
            .header(ContentType::TEXT_PLAIN)
            .body(body)
            .map_err(|e| e.to_string())?;
        mailer
            .send(message)
            .await
            .map(|_| ())
            .map_err(|e| format!("sending the email: {e}"))
    }

    /// Posts `payload` to `url`, signed with `secret`.
    pub async fn post_webhook(
        &self,
        url: &str,
        secret: &str,
        payload: &Value,
    ) -> Result<(), String> {
        let Some(client) = &self.webhooks else {
            return Err("this server doesn't call webhooks".into());
        };
        check_url(url, self.allow())?;
        let body = payload.to_string();
        let response = client
            .post(url)
            .header(reqwest::header::CONTENT_TYPE, "application/json")
            .header(SIGNATURE_HEADER, signature(secret, body.as_bytes()))
            .body(body)
            .send()
            .await
            .map_err(|e| describe(&e))?;
        let status = response.status();
        if status.is_success() {
            Ok(())
        } else {
            Err(format!("the webhook answered HTTP {status}"))
        }
    }

    /// The page of a run, if the server knows its own address.
    pub fn run_url(&self, project: &str, run: Uuid) -> Option<String> {
        self.public_url.as_ref().map(|base| {
            format!(
                "{base}/p/{}/r/{}",
                crate::links::encode(project),
                run.simple()
            )
        })
    }

    pub fn settings_url(&self) -> Option<String> {
        self.public_url
            .as_ref()
            .map(|base| format!("{base}/settings#notifications"))
    }

    pub fn app_name(&self) -> &str {
        &self.app_name
    }
}

/// `sha256=<hex>`: the HMAC-SHA256 of the body, keyed with the webhook's secret.
pub fn signature(secret: &str, body: &[u8]) -> String {
    let mut mac = Hmac::<Sha256>::new_from_slice(secret.as_bytes()).expect("any key length");
    mac.update(body);
    let bytes = mac.finalize().into_bytes();
    let hex: String = bytes.iter().map(|b| format!("{b:02x}")).collect();
    format!("sha256={hex}")
}

fn describe(err: &reqwest::Error) -> String {
    let mut message = err.to_string();
    let mut source = std::error::Error::source(err);
    while let Some(inner) = source {
        message = format!("{message}: {inner}");
        source = inner.source();
    }
    message
}

/// A webhook's URL: http or https, and if its host is an address, one webhooks may reach.
/// (Names are checked once resolved, by [`Guarded`].)
pub fn check_url(url: &str, allow: &[IpNet]) -> Result<reqwest::Url, String> {
    let parsed = reqwest::Url::parse(url).map_err(|e| format!("not a URL: {e}"))?;
    if !matches!(parsed.scheme(), "https" | "http") {
        return Err("use an https:// URL".into());
    }
    if !parsed.username().is_empty() || parsed.password().is_some() {
        return Err("put no user or password in the URL".into());
    }
    let ip = match parsed.host() {
        Some(url::Host::Ipv4(ip)) => Some(IpAddr::V4(ip)),
        Some(url::Host::Ipv6(ip)) => Some(IpAddr::V6(ip)),
        Some(url::Host::Domain(_)) => None,
        None => return Err("the URL has no host".into()),
    };
    if let Some(ip) = ip
        && !reachable(ip, allow)
    {
        return Err(format!(
            "{ip} isn't a public address: webhooks can't call it"
        ));
    }
    Ok(parsed)
}

/// Whether webhooks may connect to `ip`: a public address, or one of the allowed networks.
pub fn reachable(ip: IpAddr, allow: &[IpNet]) -> bool {
    allow.iter().any(|net| net.contains(ip)) || is_public(ip)
}

fn is_public(ip: IpAddr) -> bool {
    match ip {
        IpAddr::V4(v4) => {
            let [a, b, ..] = v4.octets();
            !(v4.is_unspecified()
                || v4.is_loopback()
                || v4.is_private()
                || v4.is_link_local()
                || v4.is_broadcast()
                || v4.is_multicast()
                || v4.is_documentation()
                || a == 0
                // Shared address space (carrier-grade NAT), and benchmarking.
                || (a == 100 && (64..128).contains(&b))
                || (a == 198 && (b == 18 || b == 19))
                || a >= 240)
        }
        IpAddr::V6(v6) => {
            if let Some(v4) = v6.to_ipv4_mapped() {
                return is_public(IpAddr::V4(v4));
            }
            let first = v6.segments()[0];
            !(v6.is_unspecified()
                || v6.is_loopback()
                || v6.is_multicast()
                // Unique local, link-local, and the NAT64 and documentation prefixes.
                || (first & 0xfe00) == 0xfc00
                || (first & 0xffc0) == 0xfe80
                || (first == 0x64 && v6.segments()[1] == 0xff9b)
                || (first == 0x2001 && v6.segments()[1] == 0x0db8))
        }
    }
}

/// Resolves names as usual, keeping only the addresses webhooks may reach.
struct Guarded(Arc<Vec<IpNet>>);

impl reqwest::dns::Resolve for Guarded {
    fn resolve(&self, name: reqwest::dns::Name) -> reqwest::dns::Resolving {
        let allow = self.0.clone();
        let host = name.as_str().to_owned();
        Box::pin(async move {
            let found: Vec<SocketAddr> = tokio::net::lookup_host((host.as_str(), 0))
                .await?
                .filter(|addr| reachable(addr.ip(), &allow))
                .collect();
            if found.is_empty() {
                return Err(format!("{host} has no public address: webhooks can't call it").into());
            }
            Ok(Box::new(found.into_iter()) as reqwest::dns::Addrs)
        })
    }
}

// ---- The queue -----------------------------------------------------------------------------

#[derive(sqlx::FromRow)]
struct Pending {
    id: i64,
    kind: String,
    run_id: Uuid,
    run_name: String,
    project: String,
    created_at_ms: i64,
    email: Option<String>,
    email_on: Option<bool>,
    webhook_url: Option<String>,
    webhook_on: Option<bool>,
    webhook_format: Option<String>,
    webhook_secret: Option<String>,
    visible: bool,
}

/// What a notification says, in words: `brave-falcon-12 failed`.
fn headline(kind: &str, run: &str) -> String {
    let what = match kind {
        "started" => "started",
        "finished" => "finished",
        "failed" => "failed",
        "killed" => "was stopped",
        "crashed" => "crashed (no news for 2 minutes)",
        other => other,
    };
    format!("{run} {what}")
}

/// Slack's and Mattermost's text: `&`, `<` and `>` escaped, so names can't make links or
/// mentions.
fn slack_escape(text: &str) -> String {
    text.replace('&', "&amp;")
        .replace('<', "&lt;")
        .replace('>', "&gt;")
}

/// The body posted to a webhook, in its format: `json`, `slack` (also Mattermost) or
/// `discord`.
pub fn webhook_payload(
    format: &str,
    kind: &str,
    run_id: Uuid,
    run_name: &str,
    project: &str,
    at_ms: i64,
    url: Option<&str>,
) -> Value {
    let text = format!("{} in {project}", headline(kind, run_name));
    match format {
        "slack" => {
            let name = slack_escape(run_name);
            let run = match url {
                Some(url) => format!("<{url}|{name}>"),
                None => name,
            };
            json!({ "text": format!("*{run}* {} in `{}`",
                headline(kind, "").trim(), slack_escape(project)) })
        }
        "discord" => json!({
            "content": match url { Some(url) => format!("{text}: {url}"), None => text },
            // Names are text: `@everyone` in one pings nobody.
            "allowed_mentions": { "parse": [] },
        }),
        _ => json!({
            "event": format!("run.{kind}"),
            "kind": kind,
            "text": text,
            "project": project,
            "run": { "id": run_id.simple().to_string(), "name": run_name, "url": url },
            "at_ms": at_ms,
        }),
    }
}

/// Sends what's due, in the background.
pub fn spawn(state: AppState) -> tokio::task::JoinHandle<()> {
    tokio::spawn(async move {
        loop {
            match deliver_due(&state).await {
                Ok(0) => {}
                Ok(n) => tracing::debug!(sent = n, "notifications delivered"),
                Err(err) => tracing::warn!(%err, "delivering notifications failed"),
            }
            tokio::time::sleep(EVERY).await;
        }
    })
}

/// Sends the deliveries that are due. Returns how many went out.
pub async fn deliver_due(state: &AppState) -> Result<u64, sqlx::Error> {
    let pg = state.pg();
    // Claimed for a while, so a second server (or a slow round) doesn't send them too.
    let claimed: Vec<(i64, String, i32)> = sqlx::query_as(
        "UPDATE notification_deliveries d
         SET next_at = now() + interval '5 minutes', attempts = d.attempts + 1
         WHERE (d.notification_id, d.channel) IN (
             SELECT notification_id, channel FROM notification_deliveries
             WHERE next_at <= now() ORDER BY next_at LIMIT $1 FOR UPDATE SKIP LOCKED)
         RETURNING d.notification_id, d.channel, d.attempts",
    )
    .bind(BATCH)
    .fetch_all(pg)
    .await?;
    if claimed.is_empty() {
        return Ok(0);
    }
    let ids: Vec<i64> = claimed.iter().map(|c| c.0).collect();
    let pending: Vec<Pending> = sqlx::query_as(
        "SELECT n.id, n.kind, n.run_id, r.name AS run_name, p.name AS project,
                (extract(epoch from n.created_at) * 1000)::bigint AS created_at_ms,
                ch.email, ch.email_on, ch.webhook_url, ch.webhook_on, ch.webhook_format,
                ch.webhook_secret,
                (m.user_id IS NOT NULL OR u.is_admin) AS visible
         FROM notifications n
         JOIN runs r ON r.id = n.run_id
         JOIN projects p ON p.id = r.project_id
         JOIN users u ON u.id = n.user_id
         LEFT JOIN notification_channels ch ON ch.user_id = n.user_id
         LEFT JOIN project_members m ON m.project_id = p.id AND m.user_id = n.user_id
         WHERE n.id = ANY($1)",
    )
    .bind(&ids)
    .fetch_all(pg)
    .await?;
    let delivery = state.delivery();
    let mut sent = 0;
    for (id, channel, attempts) in claimed {
        let Some(n) = pending.iter().find(|p| p.id == id) else {
            continue; // gone with its run
        };
        let url = delivery.run_url(&n.project, n.run_id);
        // Still wanted, now? Settings change, and people leave projects.
        let result = match channel.as_str() {
            "email" => match (&n.email, n.email_on, n.visible) {
                (Some(to), Some(true), true) => {
                    let mut body = format!(
                        "{}, in the project {}.\n",
                        headline(&n.kind, &n.run_name),
                        n.project
                    );
                    if let Some(url) = &url {
                        body.push_str(&format!("\nOpen it: {url}\n"));
                    }
                    if let Some(settings) = delivery.settings_url() {
                        body.push_str(&format!(
                            "\nYou get this because of your notification settings: {settings}\n"
                        ));
                    }
                    let subject = format!(
                        "[{}] {}",
                        delivery.app_name(),
                        headline(&n.kind, &n.run_name)
                    );
                    Some(delivery.send_email(to, &subject, body).await)
                }
                _ => None,
            },
            "webhook" => match (&n.webhook_url, n.webhook_on, n.visible) {
                (Some(hook), Some(true), true) => {
                    let payload = webhook_payload(
                        n.webhook_format.as_deref().unwrap_or("json"),
                        &n.kind,
                        n.run_id,
                        &n.run_name,
                        &n.project,
                        n.created_at_ms,
                        url.as_deref(),
                    );
                    let secret = n.webhook_secret.as_deref().unwrap_or_default();
                    Some(delivery.post_webhook(hook, secret, &payload).await)
                }
                _ => None,
            },
            _ => None,
        };
        match result {
            Some(Err(err)) if attempts < MAX_ATTEMPTS => {
                // Again in 30 s, 1 min, 2 min... at most an hour.
                let wait = 30 * 2i64.pow(attempts.saturating_sub(1) as u32).min(120);
                sqlx::query(
                    "UPDATE notification_deliveries
                     SET next_at = now() + make_interval(secs => $3), last_error = $4
                     WHERE notification_id = $1 AND channel = $2",
                )
                .bind(id)
                .bind(&channel)
                .bind(wait as f64)
                .bind(&err)
                .execute(pg)
                .await?;
            }
            outcome => {
                match &outcome {
                    Some(Ok(())) => sent += 1,
                    Some(Err(err)) => {
                        tracing::warn!(notification = id, channel, %err, "notification given up");
                    }
                    None => {}
                }
                sqlx::query(
                    "DELETE FROM notification_deliveries
                     WHERE notification_id = $1 AND channel = $2",
                )
                .bind(id)
                .bind(&channel)
                .execute(pg)
                .await?;
            }
        }
    }
    Ok(sent)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn webhooks_reach_public_addresses_only() {
        let ok = |s: &str| reachable(s.parse().unwrap(), &[]);
        for public in ["1.1.1.1", "93.184.216.34", "2606:4700::1111"] {
            assert!(ok(public), "{public}");
        }
        for private in [
            "127.0.0.1",
            "10.1.2.3",
            "172.16.0.1",
            "192.168.1.1",
            "169.254.169.254",
            "100.64.0.1",
            "0.0.0.0",
            "::1",
            "fd00::1",
            "fe80::1",
            "::ffff:127.0.0.1",
            "::ffff:10.0.0.1",
        ] {
            assert!(!ok(private), "{private}");
        }
        let allow: Vec<IpNet> = vec!["10.0.0.0/8".parse().unwrap()];
        assert!(reachable("10.1.2.3".parse().unwrap(), &allow));
        assert!(!reachable("192.168.1.1".parse().unwrap(), &allow));
    }

    #[test]
    fn webhook_urls_are_checked() {
        assert!(check_url("https://hooks.slack.com/services/x", &[]).is_ok());
        assert!(check_url("http://169.254.169.254/latest/meta-data", &[]).is_err());
        assert!(check_url("http://[::1]:8080/", &[]).is_err());
        assert!(check_url("ftp://example.com/", &[]).is_err());
        assert!(check_url("https://user:pw@example.com/", &[]).is_err());
        assert!(check_url("not a url", &[]).is_err());
    }

    #[test]
    fn payloads_escape_names() {
        let run = Uuid::now_v7();
        let slack = webhook_payload(
            "slack",
            "failed",
            run,
            "<!channel> & co",
            "p",
            0,
            Some("https://x/r"),
        );
        let text = slack["text"].as_str().unwrap();
        assert!(text.contains("&lt;!channel&gt; &amp; co"), "{text}");
        assert!(!text.contains("<!channel>"), "{text}");
        let discord = webhook_payload("discord", "failed", run, "@everyone", "p", 0, None);
        assert_eq!(discord["allowed_mentions"]["parse"], json!([]));
        let plain = webhook_payload("json", "crashed", run, "r", "p", 5, None);
        assert_eq!(plain["event"], "run.crashed");
        assert_eq!(plain["run"]["id"], run.simple().to_string());
    }

    #[test]
    fn signatures_are_hmac_sha256() {
        // From RFC 4231, test case 2.
        assert_eq!(
            signature("Jefe", b"what do ya want for nothing?"),
            "sha256=5bdcc146bf60754e6a042426089575c75a003f089d2739839dec58b964ec3843"
        );
    }
}
