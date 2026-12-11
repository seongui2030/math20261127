-- =====================================================================
-- 011_calendar_info.sql : 학사 일정에 '표시만'(info) 구분 추가 — 나이스 학사일정 불러오기 (2026-12-11)
--
-- 하는 일
--   calendar_exceptions.kind 에 'info' 를 더합니다.
--     info = 수업하는 날의 행사(입학식·체육대회·진단검사 등)와 일부 학년만의 행사(일부 학년만의 시험은 exam).
--            달력에 이름만 보이고, 목표 달성률·연속일·미접속 계산에서는 빼지 않습니다(앱을 쓰는 날).
--   나머지 구분(holiday·vacation·exam·event)은 010 과 같이 '앱을 쓰지 않는 날'입니다.
--
-- 먼저 실행할 것: 010. 여러 번 실행해도 안전합니다. (Supabase > SQL Editor)
-- 이 SQL 을 실행하기 전에는 '표시만' 일정이 든 나이스 미리보기를 저장할 수 없습니다(저장 실패 안내가 나옴).
-- =====================================================================

alter table calendar_exceptions drop constraint if exists calendar_exceptions_kind_check;
alter table calendar_exceptions add constraint calendar_exceptions_kind_check
  check (kind in ('holiday', 'vacation', 'exam', 'event', 'info'));
