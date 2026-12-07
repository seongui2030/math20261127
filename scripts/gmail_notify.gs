/**
 * 수학 AI 튜터 — 문항 오류 신고를 관리자 Gmail 로 받는 Google Apps Script (웹 앱)
 *
 * 이 스크립트를 만든 구글 계정(관리자)의 Gmail 로 메일이 갑니다. 메일 주소는 어디에도 적지 않습니다.
 *
 * 설정 (한 번만)
 *   1) https://script.google.com 에서 '새 프로젝트' -> 이 파일 내용을 전부 붙여 넣고 저장
 *   2) 왼쪽 ⚙️ 프로젝트 설정 -> 스크립트 속성 -> 속성 추가
 *        이름: TOKEN   값: 아무 긴 문자열 (예: 비밀번호 생성기로 만든 40자)
 *   3) 오른쪽 위 '배포' -> '새 배포' -> 유형 '웹 앱'
 *        다음 사용자 인증 정보로 실행: 나
 *        액세스 권한이 있는 사용자: 모든 사용자
 *      -> '배포' (처음엔 Gmail 보내기 권한 허용 창이 뜸) -> 웹 앱 URL 복사 (https://script.google.com/macros/s/.../exec)
 *   4) Hugging Face Space -> Settings -> Variables and secrets -> New secret
 *        REPORT_NOTIFY_URL   = 3)의 웹 앱 URL
 *        REPORT_NOTIFY_TOKEN = 2)의 TOKEN 과 똑같은 값
 *   5) 시험: 아래 testMail 함수를 선택해 ▶ 실행 -> 관리자 Gmail 에 시험 메일이 오면 성공
 *
 * 보안: TOKEN 이 맞는 요청만 메일을 보냅니다. 제목 200자·본문 5000자로 자릅니다.
 * 하루 발송 한도(개인 계정 약 100통)를 넘지 않도록 앱은 '문항의 첫 신고'와 '자동 숨김' 때만 보냅니다.
 */
function doPost(e) {
  var data = {};
  try {
    data = JSON.parse((e && e.postData && e.postData.contents) || "{}");
  } catch (err) {
    return ContentService.createTextOutput("bad request");
  }
  var token = PropertiesService.getScriptProperties().getProperty("TOKEN");
  if (!token || data.token !== token) {
    return ContentService.createTextOutput("forbidden");
  }
  var subject = String(data.subject || "[수학튜터 오류신고]").slice(0, 200);
  var body = String(data.body || "").slice(0, 5000);
  MailApp.sendEmail(Session.getEffectiveUser().getEmail(), subject, body);
  return ContentService.createTextOutput("ok");
}

function testMail() {
  MailApp.sendEmail(Session.getEffectiveUser().getEmail(), "[수학튜터 오류신고] 시험 메일",
                    "Apps Script 설정이 끝났어요. 이제 HF Secrets 에 REPORT_NOTIFY_URL·REPORT_NOTIFY_TOKEN 을 넣으세요.");
}
