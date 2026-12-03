-- =====================================================================
-- k12-math-rag-tutor : 005_ebsi_search.sql
-- EBSi 기출 문항을 questions 에 넣고 '글자 검색'으로 찾기 위한 준비.
-- Supabase SQL Editor 에서 통째로 실행합니다. (여러 번 실행해도 안전)
-- 순서: 001 -> 002 -> 003 -> 004 -> 005 -> (임베딩 모델을 정한 뒤) 006
--
-- 이 파일이 하는 일
--   1) pg_trgm 확장: 한국어 사전 없이도 '글자 조각' 일치로 비슷한 문장을 찾음
--   2) questions 에 EBSi 전용 열 추가 (회차·번호·검색용 평문·그림 경로 등)
--   3) 검색·필터용 인덱스
--   4) 글자 검색 함수 search_items_text() — 서버(service_role)만 호출 가능
--
-- 이 파일이 하지 않는 일
--   * 데이터 적재(별도 스크립트, 사용자가 직접 실행)
--   * 임베딩(벡터) 열 — 모델마다 차원이 달라 006 에서 만듦
--   * 학생 노출: EBSi 문항은 status='draft', rights_status='unreviewed' 로 들어가며,
--     001 의 게시 조건(검증·단원·난이도·이용 허락 cleared) 때문에 그대로는 published 가 될 수 없음
-- =====================================================================

-- 1. 확장 (Supabase 는 확장을 extensions 스키마에 두는 것을 권장)
create extension if not exists pg_trgm with schema extensions;

-- 2. EBSi 전용 열 (다른 출처 문항에는 비어 있어도 됨)
alter table questions
  add column if not exists exam_year       smallint,   -- 2025
  add column if not exists exam_month      smallint,   -- 10
  add column if not exists exam_number     smallint,   -- 문항 번호 1~30
  add column if not exists search_text     text,       -- 검색용 평문: 본문+보기+그림 라벨에서 $, \frac 등 기호를 걷어낸 글
  add column if not exists figure_text     text,       -- 그림 위 라벨(꼭짓점 이름·식 등)의 LaTeX. 본문에서 뺀 것
  add column if not exists item_image_path text,       -- 문항 전체 이미지(Storage 경로). 표·조립제법처럼 글로 옮기기 어려운 문항용
  add column if not exists figure_paths    text[] not null default '{}';  -- 그림 조각 경로들 (figure_path 는 첫 번째 그림)

-- 3. 인덱스
--   글자 조각 검색(유사도)용
create index if not exists questions_search_trgm_idx
  on questions using gin (search_text extensions.gin_trgm_ops);
--   회차·학년·단원 필터용
create index if not exists questions_exam_idx
  on questions (source, exam_year, exam_month, grade_code, unit_id);

-- 4. 글자 검색 함수
--   q_text 와 비슷한 문항을 점수 순으로 돌려줌. p_student=true(기본)이면 게시·이용허락된 문항만.
--   교사용 화면이나 검수 도구에서는 p_student=false 로 초안(draft)까지 볼 수 있음.
create or replace function search_items_text(
  q_text     text,
  p_grade    text     default null,
  p_year     smallint default null,
  p_unit     text     default null,
  p_diff     difficulty default null,
  p_limit    int      default 5,
  p_student  boolean  default true
) returns table (id uuid, score real)
language sql stable
set search_path = public, extensions
as $$
  select q.id,
         greatest(similarity(q.search_text, q_text), word_similarity(q_text, q.search_text)) as score
  from questions q
  where q.search_text is not null
    and (not p_student or (q.status = 'published' and q.rights_status = 'cleared'))
    and (p_grade is null or q.grade_code = p_grade)
    and (p_year  is null or q.exam_year  = p_year)
    and (p_unit  is null or q.unit_id    = p_unit)
    and (p_diff  is null or q.difficulty = p_diff)
  order by score desc
  limit greatest(1, least(p_limit, 50));
$$;

-- 서버(service_role)만 호출. 브라우저용 anon/authenticated 키로는 호출 불가.
revoke all on function search_items_text(text, text, smallint, text, difficulty, int, boolean) from public;
revoke all on function search_items_text(text, text, smallint, text, difficulty, int, boolean) from anon, authenticated;
grant execute on function search_items_text(text, text, smallint, text, difficulty, int, boolean) to service_role;

-- 확인용 (실행 후 열이 생겼는지)
-- select column_name, data_type from information_schema.columns
--  where table_name = 'questions' and column_name in
--  ('exam_year','exam_month','exam_number','search_text','figure_text','item_image_path','figure_paths');
