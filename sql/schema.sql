-- Run once (scripts/init_db.py does it for you, or paste into the Supabase SQL editor).
create extension if not exists vector;

create table if not exists chunks (
  id          bigint generated always as identity primary key,
  source      text not null,          -- PDF file name
  page        int  not null,          -- 0-based page number
  start_index int  not null default 0,
  content     text not null,
  embedding   vector(384) not null,   -- must match EMBEDDING_DIM in app/config.py
  created_at  timestamptz not null default now()
);

create index if not exists chunks_embedding_idx
  on chunks using hnsw (embedding vector_cosine_ops);
create index if not exists chunks_source_idx on chunks (source);

-- Supabase exposes tables through its public API. Enabling row level security with no
-- policies blocks that API (anon key). The app connects directly as the database owner.
alter table chunks enable row level security;
