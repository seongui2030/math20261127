-- =====================================================================
-- 009_year_rollover.sql : 학년도 전환 (학교 이동·새 학년도)
--
-- 하는 일
--   1) school_settings     : 학교 이름·학년도·학기 시작일 (1행). 명단 업로드의 학년도, 파기 확인 문구(학교 이름)에 씀
--   2) item_stats_archive  : 학년도·문항별 익명 통계 (풀이 수·정답 수·푼 학생 수·신고 수). 학생 정보 없음
--   3) admin_audit         : 관리자 작업 기록 (내보내기·통계·파기·명단 업로드·설정). 세부 내용은 건수만
--   4) rollover_preview(학년도)          : 파기하면 지워질 건수 (읽기만)
--      rollover_archive(학년도)          : 익명 통계 저장 (다시 실행하면 덮어씀)
--      rollover_purge(학년도, 학교 이름) : 개인정보 파기. 학교 이름이 설정과 다르면 아무것도 하지 않음
--
-- 파기 대상: 관리자가 아닌 학생·교사 계정(로그인 계정 auth.users) -> 연결된 profiles·풀이 기록·학급 구성·상담·
--            멘토·오류 신고가 함께 지워짐(on delete cascade). 그 학년도까지의 명단(관리자 행 제외)·학급, 학급 멘토 설정,
--            학사 예외일도 지움. 문항·해설·단원·숨김 문항·익명 통계·관리자 계정은 그대로.
--            한 번의 트랜잭션이라 중간에 실패하면 전부 취소됨. 되돌릴 수 없으니 반드시 앱에서 ① 내보내기를 먼저.
--
-- 먼저 실행할 것: 001·003·004·007·008. 여러 번 실행해도 안전합니다. (Supabase > SQL Editor)
-- 개인정보: RLS 를 켜고 정책을 만들지 않습니다. 함수는 앱 서버(service_role)만 실행할 수 있습니다.
-- =====================================================================

create table if not exists school_settings (
  id           smallint primary key default 1 check (id = 1),
  school_name  text not null default '',
  school_year  smallint not null default 2026 check (school_year between 2020 and 2100),
  term_start   date,
  updated_by   uuid references profiles(id) on delete set null,
  updated_at   timestamptz not null default now()
);
insert into school_settings (id) values (1) on conflict (id) do nothing;

create table if not exists item_stats_archive (
  school_year  smallint not null,
  qid          text not null,
  answers      integer not null default 0,
  correct      integer not null default 0,
  students     integer not null default 0,
  reports      integer not null default 0,
  archived_at  timestamptz not null default now(),
  primary key (school_year, qid)
);

create table if not exists admin_audit (
  id           bigint generated always as identity primary key,
  at           timestamptz not null default now(),
  actor_id     uuid,                                   -- 관리자 id (참조 없음: 기록이 지워지지 않게)
  action       text not null,                          -- export · archive · purge · roster_upload · settings
  school_year  smallint,
  detail       jsonb not null default '{}'::jsonb      -- 건수만 (이메일·이름 넣지 않음)
);
create index if not exists idx_admin_audit_action on admin_audit (action, school_year);

alter table school_settings    enable row level security;
alter table item_stats_archive enable row level security;
alter table admin_audit        enable row level security;

-- 파기 대상 계정: 관리자가 아닌 학생·교사 (새 학년도 명단에 이미 올라간 사람은 제외)
create or replace function rollover_targets(p_year integer)
returns table (uid uuid) language sql stable security definer set search_path = public as $$
  select p.id
    from profiles p
   where p.role in ('student', 'teacher')
     and not exists (select 1 from allowed_users a
                      where a.email = lower(p.email) and (a.role = 'admin' or a.school_year > p_year))
$$;

create or replace function rollover_preview(p_year integer)
returns jsonb language plpgsql stable security definer set search_path = public as $$
declare t uuid[];
begin
  select coalesce(array_agg(uid), '{}') into t from rollover_targets(p_year);
  return jsonb_build_object(
    'students',    (select count(*) from profiles where id = any(t) and role = 'student'),
    'teachers',    (select count(*) from profiles where id = any(t) and role = 'teacher'),
    'roster_rows', (select count(*) from allowed_users where school_year <= p_year and role <> 'admin'),
    'answers',     (select count(*) from answer_log where student_id = any(t)),
    'notes',       (select count(*) from counseling_notes where student_id = any(t) or teacher_id = any(t)),
    'mentoring',   (select count(*) from mentoring_log where mentor_id = any(t) or mentee_id = any(t)),
    'reports',     (select count(*) from question_issue_reports where reporter_id = any(t)),
    'classes',     (select count(*) from classes where school_year <= p_year),
    'calendar',    (select count(*) from calendar_exceptions));
end $$;

create or replace function rollover_archive(p_year integer)
returns integer language plpgsql security definer set search_path = public as $$
declare n integer;
begin
  insert into item_stats_archive (school_year, qid, answers, correct, students, reports, archived_at)
  select p_year, s.qid, s.answers, s.correct, s.students, coalesce(r.n, 0), now()
    from (select qid, count(*) as answers, count(*) filter (where correct) as correct,
                 count(distinct student_id) as students
            from answer_log group by qid) s
    left join (select qid, count(*) as n from question_issue_reports group by qid) r on r.qid = s.qid
  on conflict (school_year, qid) do update
     set answers = excluded.answers, correct = excluded.correct, students = excluded.students,
         reports = excluded.reports, archived_at = now();
  get diagnostics n = row_count;
  return n;
end $$;

create or replace function rollover_purge(p_year integer, p_confirm text)
returns jsonb language plpgsql security definer set search_path = public, auth as $$
declare s school_settings; t uuid[]; res jsonb;
begin
  select * into s from school_settings where id = 1;
  if not found or coalesce(s.school_name, '') = '' or p_confirm is distinct from s.school_name
     or p_year <> s.school_year then
    raise exception 'confirm_mismatch: 학교 이름 또는 학년도가 설정과 다릅니다.';
  end if;
  res := rollover_preview(p_year);
  select coalesce(array_agg(uid), '{}') into t from rollover_targets(p_year);
  delete from counseling_notes where student_id = any(t) or teacher_id = any(t);   -- teacher_id 는 cascade 가 아님
  delete from auth.users where id = any(t);                                          -- profiles 이하 cascade
  delete from allowed_users where school_year <= p_year and role <> 'admin';
  delete from classes where school_year <= p_year;
  delete from class_settings;
  delete from calendar_exceptions;
  return res;
end $$;

revoke execute on function rollover_targets(integer) from public, anon, authenticated;
revoke execute on function rollover_preview(integer) from public, anon, authenticated;
revoke execute on function rollover_archive(integer) from public, anon, authenticated;
revoke execute on function rollover_purge(integer, text) from public, anon, authenticated;
grant execute on function rollover_targets(integer) to service_role;
grant execute on function rollover_preview(integer) to service_role;
grant execute on function rollover_archive(integer) to service_role;
grant execute on function rollover_purge(integer, text) to service_role;
