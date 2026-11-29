-- =====================================================================
-- 004_records.sql : 풀이 기록(answer_log) + 서버(service_role) 권한 정리
--
-- 하는 일
--   1) answer_log : 학생이 문제를 '제출할 때마다' 한 줄씩 저장 (정답·문제 본문은 저장하지 않음)
--        -> 학생 달력·교사 현황·관리자 통계가 모두 이 표 하나로 계산됩니다.
--   2) 앱 서버가 쓰는 표에 service_role 권한을 줍니다 (상담 메모, 학급, 명단 등).
--
-- 개인정보: RLS 를 켜고 정책을 만들지 않습니다. 앱 서버(service_role)만 읽고 씁니다.
-- 여러 번 실행해도 안전합니다. (Supabase > SQL Editor 에서 실행)
-- =====================================================================

create table if not exists answer_log (
  id           uuid primary key default gen_random_uuid(),
  student_id   uuid not null references profiles(id) on delete cascade,
  session_key  text not null,                       -- 한 번의 풀이(앱이 만든 짧은 번호)
  unit_id      text not null,
  qid          text not null,                       -- 문항 식별자(source_ref)
  phase        text not null check (phase in ('ladder', 'retry')),
  level        text not null check (level in ('low', 'mid', 'high')),
  correct      boolean not null,
  done         boolean not null default false,      -- 이 제출로 오늘 풀이가 끝났는지
  answered_at  timestamptz not null default now(),
  day          date not null default ((now() at time zone 'Asia/Seoul')::date)   -- 한국 날짜
);
create index if not exists idx_answer_log_student_day on answer_log (student_id, day);
create index if not exists idx_answer_log_day on answer_log (day);
create index if not exists idx_answer_log_student_q on answer_log (student_id, qid);

alter table answer_log enable row level security;

-- 앱 서버가 쓰는 표들 (이미 있어도 안전)
grant select, insert, update, delete on answer_log          to service_role;
grant select, insert, update, delete on counseling_notes    to service_role;
grant select, insert, update, delete on calendar_exceptions to service_role;
grant select, insert, update, delete on classes             to service_role;
grant select, insert, update, delete on class_members       to service_role;
grant select, insert, update, delete on profiles            to service_role;
grant select, insert, update, delete on allowed_users       to service_role;
