
create table if not exists settings (
  key         text primary key,
  value       text not null,
  description text
);
insert into settings (key, value, description) values
  ('daily_upload_limit_global',  '10',  'Max uploads per UTC day across ALL users'),
  ('daily_upload_limit_per_user','3',   'Max uploads per UTC day for one token'),
  ('max_file_mb',                '10',  'Max PDF size in MB (a token can override it)'),
  ('max_pages',                  '50',  'Max PDF pages (a token can override it)'),
  ('max_chunks',                 '400', 'Max indexed passages per document'),
  ('retention_days',             '7',   'Uploaded documents are deleted after this many days'),
  ('feedback_per_day',           '5',   'Max feedback messages per token per UTC day')
on conflict (key) do nothing;

-- A  SHA-256 hash of each token is stored
create table if not exists access_tokens (
  id           bigint generated always as identity primary key,
  label        text not null,
  token_hash   text not null unique,
  max_file_mb  int,            -- null = use settings.max_file_mb
  max_pages    int,            -- null = use settings.max_pages
  created_at   timestamptz not null default now(),
  expires_at   timestamptz,    -- null = never expires
  revoked      boolean not null default false,
  last_used_at timestamptz
);

create table if not exists uploads (
  id          bigint generated always as identity primary key,
  token_id    bigint not null references access_tokens(id),
  filename    text not null,
  size_bytes  bigint not null,
  pages       int not null,
  chunk_count int not null default 0,
  created_at  timestamptz not null default now(),
  expires_at  timestamptz not null,
  deleted_at  timestamptz
);
-- Enforces "one document at a time" per token.
create unique index if not exists uploads_one_active_per_token
  on uploads (token_id) where deleted_at is null;
create index if not exists uploads_created_idx on uploads (created_at);

-- Demo-library chunks keep upload_id null; private chunks point at their upload.
alter table chunks add column if not exists upload_id bigint references uploads(id);
create index if not exists chunks_upload_idx on chunks (upload_id);

create table if not exists feedback (
  id         bigint generated always as identity primary key,
  token_id   bigint not null references access_tokens(id),
  message    text not null check (char_length(message) <= 2000),
  created_at timestamptz not null default now()
);

alter table settings      enable row level security;
alter table access_tokens enable row level security;
alter table uploads       enable row level security;
alter table feedback      enable row level security;
