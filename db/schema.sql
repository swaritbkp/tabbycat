-- Hello60 schema (T-05). Personal data (name, email) lives only in contacts; everything else is keyed by a
-- random session id. A session's answers are kept as one JSON document so the app and the store cannot drift.
-- Deleting a session removes its contact, booking and briefs (on delete cascade); consent_log keeps only
-- the session id, purpose, action and time, so it holds no personal data.

create table if not exists sessions (
  session_id text primary key,
  event_id   text not null,
  state      jsonb not null,             -- answers, confirmations, questions, second look, booking slot and mode
  created_at timestamptz not null default now());

create table if not exists contacts (     -- the only table with personal data
  session_id      text primary key references sessions(session_id) on delete cascade,
  name            text,
  email           text not null,
  consent_purpose text not null,
  consent_at      timestamptz not null);

create table if not exists bookings (     -- unique slot: two people can never hold the same meeting time
  session_id text primary key references sessions(session_id) on delete cascade,
  slot       text not null unique);

create table if not exists briefs (
  brief_id   text primary key,
  session_id text not null references sessions(session_id) on delete cascade,
  status     text not null check (status in ('draft','approved','sent')),
  doc        jsonb not null,
  updated_at timestamptz not null default now());

create index if not exists briefs_status on briefs(status);

create table if not exists consent_log (
  id         bigserial primary key,
  session_id text not null,
  purpose    text not null,
  action     text not null check (action in ('given','withdrawn','deleted')),
  at         timestamptz not null default now());

create table if not exists reminders (    -- one row per sent reminder: the primary key stops double sends
  session_id text not null references sessions(session_id) on delete cascade,
  kind       text not null,
  sent_at    timestamptz not null default now(),
  primary key (session_id, kind));

create index if not exists sessions_created on sessions(created_at);

-- Optimistic lock (0.9): every save bumps the version and must name the version it read, so two taps or two
-- tabs can never silently overwrite each other's answers.
alter table sessions add column if not exists version integer not null default 0;

-- 0.12: events, a tamper-evident audit log of host actions, faster event views, recorded migrations
create table if not exists schema_migrations (
  version    text primary key,
  applied_at timestamptz not null default now());

create index if not exists sessions_event on sessions(event_id, created_at desc);

create table if not exists events (       -- set up by the host; no personal data
  event_id   text primary key,
  title      text not null,
  starts_on  date,
  city       text,
  theme      text,
  created_at timestamptz not null default now());

create table if not exists audit_log (    -- append only; each row carries the hash of the row before it
  id        bigserial primary key,
  at        text not null,                 -- ISO time exactly as hashed
  actor     text not null,
  action    text not null,
  target    text,
  detail    jsonb not null default '{}',
  prev_hash text not null,
  hash      text not null unique);

insert into schema_migrations (version) values ('0.9-optimistic-lock'), ('0.12-events-audit-encryption')
  on conflict do nothing;

-- 0.12: a one-time follow-up consent is marked 'used' once the host sends it
do $$ begin
  if not exists (select 1 from pg_constraint where conname = 'consent_log_action_check'
                 and pg_get_constraintdef(oid) like '%used%') then
    alter table consent_log drop constraint if exists consent_log_action_check;
    alter table consent_log add constraint consent_log_action_check
      check (action in ('given', 'withdrawn', 'deleted', 'used'));
  end if;
end $$;

-- 0.13: an optional mobile for WhatsApp, kept only with its own consent and sealed like the email
alter table contacts add column if not exists phone text;
create table if not exists webhook_outbox (  -- event and session id only: the payload is built when it is sent
  id         bigserial primary key,
  event      text not null,
  session_id text not null,                  -- no foreign key: lead.deleted outlives the session
  state      text not null default 'queued' check (state in ('queued','sent','failed')),
  tries      integer not null default 0,
  next_at    timestamptz not null default now(),
  note       text not null default '',
  created_at timestamptz not null default now());
create index if not exists webhook_due on webhook_outbox(state, next_at);

insert into schema_migrations (version) values ('0.13-whatsapp-webhook') on conflict do nothing;

-- Forgets that couldn't reach the memory service: kept until Omega confirms the erase. A random person id and the
-- answer's name only ("*" is everything); never a value. Done rows keep only when, for the ops page.
create table if not exists memory_erase_queue (
  id         bigserial primary key,
  person_id  text not null,
  slot       text not null,
  state      text not null default 'queued' check (state in ('queued','done','failed')),
  tries      integer not null default 0,
  next_at    timestamptz not null default now(),
  note       text not null default '',
  created_at timestamptz not null default now());
create index if not exists memory_erase_due on memory_erase_queue(state, next_at);

insert into schema_migrations (version) values ('0.15-memory-erase-queue') on conflict do nothing;
