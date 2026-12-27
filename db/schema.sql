-- Hello60 schema. Personal data (name, email) lives only in contacts; everything else is keyed by a random session id.
create table if not exists events (
  event_id text primary key, host_name text not null, profile text not null, title text not null,
  held_on date not null, created_at timestamptz default now());

create table if not exists sessions (
  session_id text primary key, event_id text references events(event_id),
  age int, stop_age int, monthly_spend bigint, monthly_saving bigint, savings_so_far bigint, equity_share numeric,
  liquid_cash bigint, emis bigint, loans_outstanding bigint, term_cover bigint, health_own bigint, health_employer bigint,
  dependants int, answers_confirmed boolean default false, consent_at timestamptz, created_at timestamptz default now());

create table if not exists questions (
  id bigserial primary key, session_id text references sessions(session_id) on delete cascade,
  text text not null, topic text, answer_general text, answer_yours text, cites text[], created_at timestamptz default now());

create table if not exists look_items (
  id bigserial primary key, session_id text references sessions(session_id) on delete cascade,
  list text check (list in ('keep','review','ask')), text text not null, cites text[]);

create table if not exists contacts (           -- the only table with personal data
  session_id text primary key references sessions(session_id) on delete cascade,
  name text, email text not null, consent_purpose text not null, consent_at timestamptz not null);

create table if not exists bookings (
  session_id text primary key references sessions(session_id) on delete cascade,
  slot timestamptz not null, mode text check (mode in ('call','video','in_person')));

create table if not exists briefs (
  brief_id text primary key, session_id text references sessions(session_id) on delete cascade,
  status text check (status in ('draft','approved','sent')), markdown text not null,
  approved_by text, approved_at timestamptz, created_at timestamptz default now());

create table if not exists consent_log (
  id bigserial primary key, session_id text, purpose text, action text check (action in ('given','withdrawn','deleted')),
  at timestamptz default now());
