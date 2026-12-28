# Host runbook

For the distributor, RM or adviser running an event, and whoever sets Hello60 up for them.

## Before the event
1. **Set the host.** In `.env`: `HELLO60_PROFILE` (`mutual_fund_distributor`, `bank_rm` or `sebi_ria`), `HELLO60_HOST_NAME`, `HELLO60_HOST_REG_NO` (ARN or SEBI number) and a long random `HELLO60_HOST_TOKEN`.
2. **Set your hours.** Edit `config/host_availability.yaml`: the weekly windows when you can meet, slot length, how far ahead slots start.
3. **Check the rules.** In `rules/rules.yaml`, any rule with `valid_until` in the past needs a fresh figure (the PPF rate is set by quarter). Rules marked `draft` still show; verify them and set `status: verified`, `verified_by` and `verified_on`.
4. **Start and check.** `make run`, then open `/ready`. `ready: true` means config and storage are fine. Anything under `degraded` (no model key, tracing off, email printed) still works, just more simply.
5. **Make the QR.** Point it at the event's chat page, for example `https://<your-host>/e/chd-2027-01-10`. The event id is letters, digits, dashes and underscores, up to 40 characters.

## Putting it online (the live link)
The repo has a `Dockerfile` (non-root, health check, one worker in memory or two with Postgres) and CI builds and starts it on every push.
1. **Any Docker host** (Render, Railway, Fly.io, a VM): create a web service from this repo's `Dockerfile`; the app listens on `$PORT` (default 8000).
2. **Add Postgres** and set `DATABASE_URL`; the schema is applied on start. Without it, sessions live in memory and a restart clears them.
3. **Set the environment**: the host settings above, `HELLO60_HTTPS=1` and `HELLO60_TRUST_PROXY=1` behind the host's HTTPS proxy, and the Future AGI keys from docs/FUTURE_AGI_SETUP.md.
4. **Check**: `/ready` shows `ready: true`; open `/e/<event-id>` on a phone and run one sample person from the menu.
Locally the same stack runs with `docker compose up --build`.

## During the event
- People scan, answer five questions, see their ranges, ask a question and may answer up to three planner-style questions.
- Each person can ask 10 questions; the rest come to you in the meeting. A whole room on one Wi-Fi is fine.
- If `/ready` turns 503, storage is down: people see "please try again" and nothing is lost that was already saved.

## After the event: briefs
1. Open `/host` and sign in with your token.
2. Each brief follows the six planning steps: their situation, their goals in their own words, what Hello60 showed them, then points to cover by area, each with the rule it rests on.
3. Edit the suggested answer if you like. If your edit adds a number Hello60 didn't calculate, or a word your licence doesn't allow (a distributor can't say "advice"), you'll see a warning first. Fix it, or tick "Send anyway".
4. Approve and send. The email carries your disclaimers and, if they booked, a calendar file. A brief can't be sent twice.

## Deleting someone's data
When a person asks, `DELETE /sessions/{session_id}` removes their answers, contact, booking and briefs, frees their slot, and records the deletion (without personal data) in the consent log. DPDP Rules allow up to 90 days; Hello60 deletes at once.

## If something goes wrong
| What you see | What it means | What to do |
|---|---|---|
| `/ready` 503, storage failed | Database unreachable | Check `DATABASE_URL` and the database; restart |
| Answers are plainer than usual | Model key missing or the model is paused after failures | Nothing urgent; check the gateway in Future AGI |
| "Too many requests" | Rate limit | Wait the seconds shown; raise the limits in `.env` if a large room needs it |
| Can't sign in to `/host` | Wrong token, or 10 tries in 10 minutes | Check `HELLO60_HOST_TOKEN`; wait 10 minutes |
| Each request has an `X-Request-ID` | Use it to find the log line | Logs are JSON lines with no personal data |

## Backups and restore
Railway keeps the Postgres volume, but a copy you hold is the backup that counts.
- **Take one** (Railway, tabbycat service, Console): `pg_dump "$DATABASE_URL" -Fc -f /tmp/hello60.dump`, then download it
  through the Files panel. Do it before every event and after it.
- **Restore** into an empty database: `pg_restore -d "$DATABASE_URL" --clean --if-exists /tmp/hello60.dump`. Contacts stay
  sealed; restore needs the same `HELLO60_DATA_KEYS` that sealed them.
- **Check it worked:** `/ready` is 200, `/host/audit` says the chain verifies, and a test conversation on `/e/demo` books.

## Rotating keys and tokens
| What | How | Effect on people mid-conversation |
|---|---|---|
| `HELLO60_DATA_KEYS` (contact encryption) | Make a key in the Console: `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`. Paste it **first** in the variable, a comma, then the old key. After the redeploy run `python -m hello60.vault reseal`, then remove the old key | None |
| `HELLO60_HOST_TOKEN` | Paste a new random value of 24+ characters; redeploy | The host signs in again; attendees see nothing |
| `FI_GATEWAY_KEY`, `FI_API_KEY`, `FI_SECRET_KEY` | Make new ones in Future AGI, paste, redeploy, then revoke the old ones there | Replies use code's own words for the minute the model is away |

Never paste a key into a chat, a file or a commit; the Railway Variables page is the only place keys live.

## Incidents
| What happened | First step (minutes) | Then |
|---|---|---|
| The model says something wrong | Empty `FI_GATEWAY_KEY` in Railway: every reply then comes from code and the rules | Find the turn in `/host/quality` and the Future AGI trace, add a case to `evals/data/conversations.jsonl`, fix, put the key back |
| A flood of requests | Lower `HELLO60_RATE_IP_PER_MIN` and `HELLO60_RATE_CREATE_PER_HOUR` | Check `/host/ops` for the source; the limits recover by themselves |
| Someone asks for their data to go | `DELETE /sessions/{id}` (see above) | It is in the consent log without personal data |
| Contact data may have leaked | Rotate `HELLO60_DATA_KEYS` and the host token; take a backup for the record | Under India's DPDP rules, tell the Data Protection Board and the people affected without delay; `/host/audit` shows every export |
| The database is down | `/ready` shows it; restart the Postgres service in Railway | Restore from the latest backup if it doesn't come back |
| A deploy broke something | Railway, Deployments, the last good one, Redeploy | Push the fix with the checks green |
