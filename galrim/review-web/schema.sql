-- 갈림길 판정 화면용 Supabase 스키마. SQL Editor에 통째로 붙여 넣고 한 번 실행한다.
-- 테이블은 RLS를 켜고 정책을 두지 않아 공개 키로는 직접 읽거나 쓸 수 없다.
-- 읽기·쓰기는 아래 함수(RPC)로만 하고, 함수는 팀 비밀번호를 확인한다.

create table if not exists public.review_config (
  role text primary key check (role in ('labeler', 'admin')),
  passcode text not null
);

create table if not exists public.review_items (
  kind text not null check (kind in ('split', 'pair')),
  key text not null,
  ord integer not null,
  payload jsonb not null,
  primary key (kind, key)
);

create table if not exists public.review_labels (
  kind text not null check (kind in ('split', 'pair')),
  key text not null,
  annotator text not null,
  label text not null,
  note text not null default '',
  issue_id text not null default '',
  split_type text not null default '',
  labeled_at timestamptz not null default now(),
  primary key (kind, key, annotator)
);

alter table public.review_config enable row level security;
alter table public.review_items enable row level security;
alter table public.review_labels enable row level security;
revoke all on public.review_config, public.review_items, public.review_labels from anon, authenticated;

-- 비밀번호 확인. 관리자 비밀번호는 팀 비밀번호 자리에도 통과한다.
create or replace function public.review_guard(p_pass text, p_admin boolean default false)
returns void language plpgsql security definer set search_path = public as $$
begin
  if p_pass is null or length(p_pass) = 0 then
    raise exception '비밀번호가 필요합니다.' using errcode = '28000';
  end if;
  if p_admin then
    if not exists (select 1 from review_config where role = 'admin' and passcode = p_pass) then
      raise exception '관리자 비밀번호가 맞지 않습니다.' using errcode = '28000';
    end if;
  elsif not exists (select 1 from review_config where passcode = p_pass) then
    raise exception '비밀번호가 맞지 않습니다.' using errcode = '28000';
  end if;
end $$;

-- 검수자 본인의 판정만 붙여서 항목을 돌려준다. 다른 사람의 판정은 보이지 않는다.
create or replace function public.review_list(p_pass text, p_kind text, p_annotator text)
returns jsonb language plpgsql security definer set search_path = public as $$
begin
  perform review_guard(p_pass);
  return coalesce((
    select jsonb_agg(jsonb_build_object(
      'key', i.key, 'ord', i.ord, 'payload', i.payload,
      'label', l.label, 'note', coalesce(l.note, '')
    ) order by i.ord)
    from review_items i
    left join review_labels l
      on l.kind = i.kind and l.key = i.key and l.annotator = p_annotator
    where i.kind = p_kind
  ), '[]'::jsonb);
end $$;

create or replace function public.review_save(
  p_pass text, p_annotator text, p_kind text, p_key text, p_label text, p_note text
) returns jsonb language plpgsql security definer set search_path = public as $$
declare
  item review_items%rowtype;
  who text := btrim(coalesce(p_annotator, ''));
begin
  perform review_guard(p_pass);
  if length(who) < 1 or length(who) > 20 then
    raise exception '검수자 이름은 1~20자로 입력하세요.' using errcode = '22023';
  end if;
  if p_kind = 'split' and p_label not in ('real', 'basis', 'same', 'unsupported') then
    raise exception '알 수 없는 판정입니다.' using errcode = '22023';
  end if;
  if p_kind = 'pair' and p_label not in ('same', 'different') then
    raise exception '알 수 없는 판정입니다.' using errcode = '22023';
  end if;
  select * into item from review_items where kind = p_kind and key = p_key;
  if not found then
    raise exception '없는 항목입니다.' using errcode = '22023';
  end if;
  insert into review_labels (kind, key, annotator, label, note, issue_id, split_type, labeled_at)
  values (
    p_kind, p_key, who, p_label, left(coalesce(p_note, ''), 200),
    coalesce(item.payload ->> 'issueId', ''), coalesce(item.payload ->> 'type', ''), now()
  )
  on conflict (kind, key, annotator) do update
    set label = excluded.label, note = excluded.note, labeled_at = excluded.labeled_at;
  return jsonb_build_object('ok', true);
end $$;

-- 관리자: 항목 올리기. 같은 키는 덮어쓰고 이미 달린 판정은 그대로 둔다.
create or replace function public.review_seed(p_admin text, p_kind text, p_items jsonb)
returns integer language plpgsql security definer set search_path = public as $$
declare n integer;
begin
  perform review_guard(p_admin, true);
  insert into review_items (kind, key, ord, payload)
  select p_kind, e ->> 'key', (e ->> 'ord')::integer, e -> 'payload'
  from jsonb_array_elements(p_items) e
  on conflict (kind, key) do update set ord = excluded.ord, payload = excluded.payload;
  get diagnostics n = row_count;
  return n;
end $$;

-- 관리자: 이 종류에서 목록에 없는 항목과 그 판정을 지운다(항목을 바꿔 다시 올릴 때만 쓴다).
create or replace function public.review_prune(p_admin text, p_kind text, p_keys jsonb)
returns integer language plpgsql security definer set search_path = public as $$
declare n integer;
begin
  perform review_guard(p_admin, true);
  delete from review_labels
   where kind = p_kind and key not in (select jsonb_array_elements_text(p_keys));
  delete from review_items
   where kind = p_kind and key not in (select jsonb_array_elements_text(p_keys));
  get diagnostics n = row_count;
  return n;
end $$;

-- 관리자: 모든 판정을 내려받는다.
create or replace function public.review_export(p_admin text)
returns jsonb language plpgsql security definer set search_path = public as $$
begin
  perform review_guard(p_admin, true);
  return coalesce((
    select jsonb_agg(jsonb_build_object(
      'kind', kind, 'key', key, 'annotator', annotator, 'label', label, 'note', note,
      'issueId', issue_id, 'type', split_type, 'at', to_char(labeled_at at time zone 'utc', 'YYYY-MM-DD"T"HH24:MI:SS"+00:00"')
    ) order by annotator, kind, key)
    from review_labels
  ), '[]'::jsonb);
end $$;

-- 관리자: 검수자별 진행 상황.
create or replace function public.review_status(p_admin text)
returns jsonb language plpgsql security definer set search_path = public as $$
begin
  perform review_guard(p_admin, true);
  return jsonb_build_object(
    'items', (select coalesce(jsonb_object_agg(kind, n), '{}'::jsonb) from (select kind, count(*) n from review_items group by kind) t),
    'labels', coalesce((
      select jsonb_agg(jsonb_build_object('annotator', annotator, 'kind', kind, 'count', n, 'last', last))
      from (select annotator, kind, count(*) n, max(labeled_at) last from review_labels group by annotator, kind order by annotator, kind) t
    ), '[]'::jsonb)
  );
end $$;

revoke all on function public.review_guard(text, boolean) from public, anon, authenticated;
grant execute on function public.review_list(text, text, text) to anon, authenticated;
grant execute on function public.review_save(text, text, text, text, text, text) to anon, authenticated;
grant execute on function public.review_seed(text, text, jsonb) to anon, authenticated;
grant execute on function public.review_prune(text, text, jsonb) to anon, authenticated;
grant execute on function public.review_export(text) to anon, authenticated;
grant execute on function public.review_status(text) to anon, authenticated;

-- 비밀번호는 코드에 넣지 않는다. 아래 두 줄의 값을 직접 정한 뒤 따로 한 번 실행한다.
-- insert into public.review_config (role, passcode) values ('labeler', '팀비밀번호'), ('admin', '관리자비밀번호')
--   on conflict (role) do update set passcode = excluded.passcode;
