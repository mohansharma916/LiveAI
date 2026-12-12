# Self-Hosted Google Meet / Zoom / Teams Bridge Setup (`attendee-labs/attendee`, MIT)

Attendee runs headful Chrome inside `Xvfb` and exposes `/api/v1/bots` on port `8000` to pipe our LiveKit Twin webpage (`?bot=1`) into Google Meet, Zoom, or Microsoft Teams.

## 1. Spin Up Self-Hosted Attendee
Run this on a CPU node (4+ vCPU, 8 GB RAM for 1–2 concurrent meeting bots):

```bash
git clone https://github.com/attendee-labs/attendee.git
cd attendee
docker compose -f dev.docker-compose.yaml build
docker compose -f dev.docker-compose.yaml run --rm attendee-app-local python init_env.py > .env
# Edit .env with your DB/Redis/AWS values (or local MinIO)
docker compose -f dev.docker-compose.yaml exec attendee-app-local python manage.py migrate
docker compose -f dev.docker-compose.yaml up -d
```

Set in `/Users/user/Documents/Projects/LIVEAI/.env`:
- `MEETING_BOT_PROVIDER=attendee`
- `ATTENDEE_API_URL=http://127.0.0.1:8000`
- `ATTENDEE_API_TOKEN=<token from http://localhost:8000>`
- `WEB_APP_PUBLIC_URL=https://<your-https-domain-or-ngrok>` *(Attendee blocks plain localhost URLs for webpage bots!)*

## 2. Skip the Google Meet Lobby (Signed-In Workspace Bot)
Anonymous bots must wait for someone to click **Admit** and are rejected when knocking is disabled.
1. Create a dedicated Google Workspace account for your Twin (e.g. `alex-ai@yourdomain.com`) with a real avatar photo.
2. Follow Attendee's `docs/signed_in_bots.md` guide to configure SAML SSO IdP login (more reliable than password + CAPTCHA flows).
3. Invite `alex-ai@yourdomain.com` to the Google Calendar event; it will bypass the lobby automatically (limit ~30–50 concurrent sessions per Google account).

## 3. Enable `/stop` Chat Kill-Switch Webhook
Run our webhook receiver so any meeting participant typing `/stop` immediately removes the bot:
```bash
uv run uvicorn integrations.attendee_webhook:app --host 0.0.0.0 --port 8003
```
Register `https://<your-domain>/webhooks/attendee` inside Attendee's webhook settings and set the matching `ATTENDEE_WEBHOOK_SECRET` in `.env` (`HMAC-SHA256` verification is enforced on every request).
