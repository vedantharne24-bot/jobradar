create extension if not exists vector;

create table if not exists jobs (
    id            bigserial primary key,
    source        text not null,
    board         text not null,
    source_id     text not null,
    company       text not null,
    title         text not null,
    location      text not null default '',
    remote        boolean not null default false,
    level         text not null default 'unspecified',
    url           text not null,
    description   text not null default '',
    skills        text[] not null default '{}',
    -- array_to_string isn't immutable so it can't be used in the generated column below
    skills_text   text not null default '',
    fingerprint   text not null,
    content_hash  text not null,
    posted_at     timestamptz,
    first_seen_at timestamptz not null default now(),
    updated_at    timestamptz not null default now(),
    closed_at     timestamptz,
    embedding     vector({dim}),
    embedded_hash text,
    tsv tsvector generated always as (
        setweight(to_tsvector('english', title), 'A') ||
        setweight(to_tsvector('english', skills_text), 'B') ||
        setweight(to_tsvector('english', company), 'B') ||
        setweight(to_tsvector('english', left(description, 20000)), 'C')
    ) stored,
    unique (source, source_id)
);

-- this column used to be last_seen_at and was written for every job on every run
do $$ begin
    if exists (select 1 from information_schema.columns
               where table_schema = current_schema() and table_name = 'jobs'
                 and column_name = 'last_seen_at') then
        alter table jobs rename column last_seen_at to updated_at;
    end if;
end $$;

create index if not exists jobs_tsv_idx on jobs using gin (tsv);
create index if not exists jobs_embedding_idx on jobs using hnsw (embedding vector_cosine_ops);
create index if not exists jobs_fingerprint_idx on jobs (fingerprint);
create index if not exists jobs_board_idx on jobs (source, board);

create table if not exists ingest_runs (
    id          bigserial primary key,
    source      text not null,
    board       text not null,
    started_at  timestamptz not null default now(),
    finished_at timestamptz,
    fetched     int not null default 0,
    inserted    int not null default 0,
    updated     int not null default 0,
    closed      int not null default 0,
    duplicates  int not null default 0,
    error       text
);

-- how the site is used, see usage.py
create table if not exists usage (
    day     date not null default current_date,
    visitor text not null,
    kind    text not null,
    n       int  not null default 1,
    primary key (day, visitor, kind)
);
