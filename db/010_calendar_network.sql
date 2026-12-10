-- =====================================================================
-- 010_calendar_network.sql : 학사 일정 구분 + 교사 외부 접속 허락
--
-- 하는 일
--   1) calendar_exceptions.kind : 학생이 앱을 쓰지 않는 날의 구분
--        holiday(휴일·대체휴일·재량휴업) · vacation(방학) · exam(시험) · event(행사)
--      관리자 화면 '📅 학사 일정' 에서 CSV(시작일,종료일,구분,이름)로 올립니다.
--      구분과 관계없이 모든 날은 '앱을 쓰지 않는 날'로 쳐서 목표 달성률·연속일·미접속 계산에서 뺍니다.
--   2) remote_access : 관리자가 교사에게 준 '학교 밖 접속' 허락 (기한이 지나면 저절로 효력 없음)
--      학교 와이파이 제한(ALLOWED_NETWORKS)을 켰을 때만 쓰입니다. 관리자는 늘 밖에서도 접속할 수 있습니다.
--      명단(allowed_users)에서 그 교사가 지워지면(학년도 전환 파기 포함) 허락도 함께 지워집니다.
--
-- 먼저 실행할 것: 001·003·004. 여러 번 실행해도 안전합니다. (Supabase > SQL Editor)
-- 개인정보: RLS 를 켜고 정책을 만들지 않습니다. 앱 서버(service_role)만 읽고 씁니다.
-- =====================================================================

alter table calendar_exceptions add column if not exists kind text not null default 'holiday';
alter table calendar_exceptions drop constraint if exists calendar_exceptions_kind_check;
alter table calendar_exceptions add constraint calendar_exceptions_kind_check
  check (kind in ('holiday', 'vacation', 'exam', 'event'));

create table if not exists remote_access (
  email       text primary key references allowed_users(email) on delete cascade,
  until       timestamptz not null,                    -- 이 시각까지 학교 밖 접속 허락
  granted_by  uuid,                                    -- 허락한 관리자 id
  granted_at  timestamptz not null default now()
);

alter table remote_access enable row level security;
grant select, insert, update, delete on remote_access to service_role;
