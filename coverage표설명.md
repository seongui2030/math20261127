# coverage_all.csv 설명

작성: 2026-12-03

## 1. `coverage_after.csv`(AI Hub)가 통합된 표인가?

네, 통합된 표입니다. `scripts/20_coverage_all.py`가 아래 4개 파일을 단원(`unit_id`) 기준으로 합칩니다.

| 출처 | 파일 |
|---|---|
| AI Hub | `data/aihub_normalized/coverage_after.csv` |
| EBSi 고1 | `data/ebsi/coverage_ebsi_h1.csv` |
| EBSi 고2 | `data/ebsi/coverage_ebsi_h2.csv` |
| EBSi 고3 | `data/ebsi/coverage_ebsi_h3.csv` |

- AI Hub 숫자는 `coverage_after.csv`의 값을 그대로 가져왔습니다. 합계 열에도 포함됩니다.
- 다시 만들기: `python scripts\20_coverage_all.py` → `data/coverage_all.csv`

## 2. 컬럼 설명

등급 기준:

- **A**: 글자만으로 문제가 완비된 문항
- **B**: 그림·선 상자가 있어서 문항 이미지를 함께 보여 줘야 하는 문항
- **usable** = A + B (자동 경고가 남은 C는 제외)

| 컬럼 | 뜻 |
|---|---|
| `unit_id`, `unit_name` | 단원 코드·이름 (U01~U42 공통·고등, M01~M35 중학교) |
| `aihub_A`, `ebsi_h1_A`, `ebsi_h2_A`, `ebsi_h3_A` | 출처별 A 문항 수 (하·중·상 합) |
| `aihub_usable`, `ebsi_h1_usable`, `ebsi_h2_usable`, `ebsi_h3_usable` | 출처별 usable(A+B) 문항 수 |
| `A_low`, `A_mid`, `A_high` | 네 출처를 합친 난이도별 A 수 (2점=하, 3점=중, 4점=상) |
| `usable_low`, `usable_mid`, `usable_high` | 네 출처를 합친 난이도별 usable 수 |
| `usable_total` | 위 세 개의 합 |

예: `U20` 순열과 조합

- 출처별 A: AI Hub 12, 고1 5, 고2 8, 고3 45
- 출처별 usable: AI Hub 25, 고1 13, 고2 22, 고3 146
- 전체 usable: 206개

출처별 합계(2026-12-03 기준):

| 출처 | A | usable(A+B) |
|---|---|---|
| AI Hub | 5,674 | 9,641 |
| EBSi 고1 | 540 | 838 |
| EBSi 고2 | 578 | 840 |
| EBSi 고3 | 773 | 1,260 |
| 합계 | 7,565 | 12,579 |

**주의**: AI Hub usable 9,641은 A 5,674 + B 3,967입니다. DB에는 A 5,674개만 들어가 있으므로, AI Hub는 `aihub_A`가 실제로 앱에 나오는 수에 가깝습니다. EBSi는 A와 B를 모두 적재합니다(B는 문항 이미지를 함께 표시).

## 3. "확률과 통계" 버튼은 누가 추가했나?

이번 작업에서 앱 코드(`app/`)나 단원 설정은 바꾸지 않았고, 화면 테스트도 하지 않았습니다. 이 카드는 데이터에 따라 자동으로 나타나는 구조입니다.

- `configs/curriculum_units.yaml`에서 `U20 순열과 조합`의 영역이 `[common, stats]`입니다. 그래서 공통수학 카드와 확률과 통계 카드 양쪽에 걸립니다.
- 앱은 시작할 때 DB 문항을 한 번 읽습니다(`app/main.py` 40~41줄). 그 영역에 풀 수 있는 문항이 있는 단원이 하나라도 있으면 영역 카드를 만듭니다(115줄).
- 교사와 관리자는 같은 문항 묶음(검수 전 draft 포함)을 봅니다(86~87줄). 역할 때문에 카드가 달라지지는 않습니다.

따라서 두 화면의 차이는 **앱이 다시 시작된 시점의 차이**로 보입니다.

- 관리자 화면: EBSi 고1·고2를 적재하기 전부터 떠 있던 앱
- 교사 화면: 적재 뒤 다시 시작되어 U20 문항이 늘어난 앱

실제 Space 화면은 확인하지 않았으므로 추정입니다. Space를 재시작한 뒤 두 계정으로 들어가 보면 확인할 수 있습니다. 둘 다 같은 카드가 보이면 이 설명이 맞습니다.

고3 데이터를 적재한 뒤 재시작하면 U37~U42(이항정리·확률·조건부확률·이산/연속 확률분포·통계적 추정) 문항이 생겨서, 확률과 통계 카드 안에 이 단원들이 보이게 됩니다.
