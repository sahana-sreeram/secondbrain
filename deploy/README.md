# VPS deployment

Use a Linux VPS with at least 2 GB RAM, Docker Engine, the Compose plugin, SSH keys, a firewall, and provider snapshots. Keep port `18789` bound to loopback as configured; administer it through an SSH tunnel or Tailscale rather than opening it publicly.

## Prepare

1. Copy `deploy/.env.example` to `deploy/.env` and set the secrets locally on the VPS.
2. Pin `OPENCLAW_VERSION` to the OpenClaw release tested in staging.
3. Build and start with `docker compose --env-file deploy/.env -f deploy/compose.yaml up -d --build`.
4. Run OpenClaw onboarding inside the container and add the Telegram channel.
5. Approve only the owner's Telegram pairing and keep the default DM pairing policy or a strict allowlist.
6. Mount/import the `second-brain-scheduler` skill in the agent workspace and verify the CLI from inside the container.

## Google Calendar setup

1. Create or select a Google Cloud project and enable the Google Calendar API.
2. Configure the Google Auth consent screen for your own account.
3. Create an OAuth client and authorize the Calendar scope for the Google account that owns your calendars.
4. Create a separate Google Calendar named `Second Brain`. Copy its calendar ID from Google Calendar settings.
5. Add `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REFRESH_TOKEN`, and `GOOGLE_WRITE_CALENDAR_ID` to `deploy/.env`.
6. Set `GOOGLE_READ_CALENDAR_IDS` to the comma-separated calendar IDs that should block time. Do not include the dedicated output calendar.
7. Restart Compose and run `second-brain sync-calendar` inside the container.

The integration reads busy time from source calendars. It writes and deletes only events carrying the private Second Brain management marker on the dedicated output calendar.

Google documents current credential creation and Calendar authorization at https://developers.google.com/workspace/guides/create-credentials and https://developers.google.com/workspace/calendar/api/auth.

## Morning brief

Create an OpenClaw agent cron job after Calendar OAuth is working. The recommended default is 7:30 AM in the profile timezone. Deliver to the paired Telegram owner's numeric chat ID.

```bash
node dist/index.js cron add \
  --name second-brain-morning-brief \
  --cron "30 7 * * *" \
  --tz "America/New_York" \
  --session isolated \
  --thinking low \
  --announce \
  --channel telegram \
  --to "YOUR_TELEGRAM_CHAT_ID" \
  --message "Sync Google Calendar with second_brain_sync_calendar. Then call second_brain_morning_brief. Send a concise brief with fixed appointments, scheduled tasks, active goals, deadlines, and capacity warnings. Do not invent missing data."
```

For near-real-time calendar changes, add a command cron job that runs `python3 -m secondbrain.cli --db /home/node/.openclaw/state/second-brain.sqlite3 sync-calendar` every five minutes. Keep the morning job even when periodic sync is enabled so its data is refreshed immediately before delivery.

The named volumes contain the gateway home and Second Brain database. Configure daily provider snapshots plus an encrypted off-provider backup of both volumes. Test restore before relying on the assistant.

## Local control tunnel

Forward the private Control UI over SSH:

```bash
ssh -L 18789:127.0.0.1:18789 your-user@your-vps
```

Then open `http://127.0.0.1:18789` locally and authenticate with the gateway token.

## Production checklist

- Replace `latest` with a pinned OpenClaw version.
- Restrict SSH to keys and disable root/password login.
- Enable automatic security updates for the host.
- Do not publish port 18789.
- Store `.env` only on the server with owner-only permissions.
- Back up and restore-test the named volumes.
- Review OpenClaw updates before deploying them.
