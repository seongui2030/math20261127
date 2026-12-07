-- =====================================================================
-- 008_question_reports.sql : 문항 오류 신고 + 임시 숨김
--
-- 하는 일
--   1) question_issue_reports : 학생·교사가 문제 풀기 / 반복 오답 다시 풀기 화면에서 누른 '🚩 문제에 오류가 있어요' 한 번 = 한 줄
--                         (같은 사람·같은 문항·같은 날은 1건만). snapshot 에는 그때 보인 지문·보기·그림 경로와
--                         제출 여부·채점 결과만 담는다(정답·해설은 넣지 않음).
--   2) question_flags   : 학생 출제에서 숨긴 문항. 서로 다른 학생 2명 이상 또는 교사·관리자 1명이 신고하면 자동(auto),
--                         관리자 화면(/admin/reports)에서 숨기기·다시 공개(admin). 앱을 재시작해도 유지된다.
--
-- 개인정보: RLS 를 켜고 정책을 만들지 않습니다. 앱 서버(service_role)만 읽고 씁니다. (004·007 과 같은 방식)
-- 여러 번 실행해도 안전합니다. (Supabase > SQL Editor 에서 실행)
-- 이 SQL 을 실행하기 전에도 앱은 정상 동작합니다(신고 버튼만 보이지 않음).
-- =====================================================================

create table if not exists question_issue_reports (
  id             uuid primary key default gen_random_uuid(),
  qid            text not null,                                   -- 문항 id(source_ref)
  reporter_id    uuid not null references profiles(id) on delete cascade,
  reporter_role  text not null check (reporter_role in ('student', 'teacher', 'admin')),
  kind           text not null check (kind in ('stem', 'figure', 'answer', 'math', 'other')),
  note           text not null default '' check (char_length(note) <= 300),
  screen         text not null check (screen in ('quiz', 'stuck')),
  snapshot       jsonb not null default '{}'::jsonb,
  status         text not null default 'new' check (status in ('new', 'checking', 'fixed', 'no_issue', 'retire')),
  admin_note     text not null default '' check (char_length(admin_note) <= 500),
  resolved_by    uuid references profiles(id) on delete set null,
  resolved_at    timestamptz,
  created_at     timestamptz not null default now(),
  day            date not null default ((now() at time zone 'Asia/Seoul')::date),
  unique (qid, reporter_id, day)
);
create index if not exists idx_issue_reports_qid on question_issue_reports (qid);
create index if not exists idx_issue_reports_created on question_issue_reports (created_at desc);
create index if not exists idx_issue_reports_reporter_day on question_issue_reports (reporter_id, day);

create table if not exists question_flags (
  qid         text primary key,
  hidden      boolean not null default false,
  reason      text not null default 'admin' check (reason in ('auto', 'admin')),
  updated_by  uuid references profiles(id) on delete set null,
  updated_at  timestamptz not null default now()
);

alter table question_issue_reports enable row level security;
alter table question_flags   enable row level security;
