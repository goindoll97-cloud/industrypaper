# 화합물군 균형 재실험 v2 (2026-12-02)

## 무엇을 바꾸었나

기존 B90의 세 유형 중 **화합물군(COMPOUND_CLASS) 30문항만** 다시 구성하고 5회 재실험한다. 기존 원물질·염류 30문항과 혼합물 30문항, 기존 스크립트·기존 결과는 수정하거나 덮어쓰지 않는다.

| 화합물군의 고시 판단방식 | 기존 30문항 | 새 30문항 | 난이도 구성 |
| --- | ---: | ---: | --- |
| CAS 직접 지정(DIRECT_SPECIFIC) | 21 | 10 | EASY 5, HARD 5 |
| 화합물군 포함(GROUP_INCLUDED) | 5 | 10 | EASY 5, HARD 5 |
| 해당 고시 항목의 명시적 제외(EXPLICIT_EXCEPTION) | 4 | 10 | EASY 5, HARD 5 |
| 합계 | 30 | 30 | EASY 15, HARD 15 |

기존 화합물군에서 **19개(직접 지정 10, 포함 5, 제외 4)**를 유지하고 **11개(포함 5, 제외 6)**를 신규 후보로 추가한다. 신규 CAS·영문명·분자식, 지정근거 고시행, 물질 식별 링크는 공개 스크립트의 NEW 목록에 작성돼 있으며 실행 전에 로컬 검토표를 생성한다.

**중요:** 신규 11개는 PubChem 등의 CAS·분자식 정보와 고시 문구를 바탕으로 선정한 **잠정 후보**다. 모델 출력·정답지는 논문 투고 전에 전문가의 독립적인 물질 식별 및 법령 적용 검토가 필요하다. 특히 특정 화합물군의 제외는 그 조항에서의 제외이지 **고시 전체에서 완전히 규제되지 않음**을 뜻하지 않는다. 완전한 법률상 판정과 혼동하지 않는다.

## 전제 조건

- Windows PowerShell, Python 3, Ollama(로컬 실행).
- 원래 B90 프로그램 및 고시자료와 **기존 로컬 비공개 정답지**가 그대로 있어야 한다. 필요한 파일은 다음과 같다.
  - llm_capability_study/retrieval_v4/private/gold_60.jsonl
  - llm_capability_study/expanded_b90/private/provisional_b90/ 내 잠정 B90 자료
- 이 비공개 파일들을 GitHub에 업로드하지 않는다.
- 모델: qwen3.5:9b (모델 A), qwen3.5:4b (모델 B), qwen3:4b-instruct (모델 C).
- 실험조건은 기존 B90 반복실험과 동일하게 고정: temperature 0, seed 20261120, 컨텍스트 4096, 검색어 생성 384 토큰, 판정 900 토큰, 각 5회.
- 질문에 CAS, 영문명, 분자식을 제공한다. SMILES 및 외부 화학구조 판정 알고리즘은 사용하지 않는다. 고시 데이터베이스에서 검색한 원문 근거를 바탕으로 LLM이 최종 판정한다.

## Windows PowerShell 실행 명령어

프로젝트 설치 위치가 다르면 첫 줄만 자신의 폴더로 수정한다.

~~~powershell
cd F:\framework_chemical_regul_paper
git pull origin main
cd .\llm_capability_study\expanded_b90

# 기존 B90 자료 동결상태 확인
python .\prepare_provisional_b90.py --check

# 새 90문항 입력과 잠정 Gold, 신규 11개 법령 검토표 생성 (최초 1회만)
python .\balanced_compound_v2.py --prepare

# 30문항 비율, 난이도, 60문항 보존, 고시 원본 SHA 검증
python .\balanced_compound_v2.py --check

# 필요한 세 모델 설치 (이미 있으면 생략 가능)
ollama pull qwen3.5:9b
ollama pull qwen3.5:4b
ollama pull qwen3:4b-instruct

# 일부만 점검: 모델별/반복별 1문항 실행 (선택 사항)
python .\balanced_compound_v2.py --run --limit 1

# 30문항 x 3모델 x 5회 본실험; 기존 완료 문항은 자동 건너뜀
python .\balanced_compound_v2.py --run

# 완결된 결과만 채점
python .\balanced_compound_v2.py --score
~~~

기존의 F 드라이브 경로는 예시다. 실제 기존 폴더가 D 드라이브라면 그 경로를 사용한다. Ollama 앱을 실행해 둔다.

중간에 종료되면 동일한 **--run** 명령을 재실행한다. 이전 기록은 별도 폴더에 보존하고, 모델 digest·코드 해시·문항 해시·설정이 다른 결과를 섞지 못하도록 차단한다. 이미 --prepare가 끝났다면 다시 실행하지 말고 --check부터 수행한다.

기존 B90 잠정 정답지가 없는 새 PC에서는 먼저 기존 README에 따라 원래 비공개 파일을 복원해야 한다. 정답지 없이 새 문항을 임의로 채점하는 것을 금지한다.

## 새 실험의 로컬 전용 결과

- **private/balanced_compound_v2/**
  - cases_90_B_balanced.jsonl: 실제 판정 질문 90개(기존 S/M 60개 + 화합물군 30개)
  - gold_90_B_balanced_PROVISIONAL.jsonl: 비공개 잠정 정답지
  - new_11_review_queue.csv: 새 11개 물질의 CAS, 분자식, 고시항목, 식별 링크, 미검증 상태
  - manifest.json: 입력과 정답의 SHA256 고정
- **results_balanced_compound_v2/**
  - repeat_01~repeat_05/: 모델별 원본 응답
  - analysis/balanced_compound_summary_PRIVATE.csv: 모델별 화합물군 전체 및 세 유형의 평균 정답률
  - analysis/balanced_compound_each_repeat_PRIVATE.csv: 반복별 정확도, 근거 고시행 검색률
  - analysis/balanced_compound_case_audit_PRIVATE.csv: 어떤 문항에서 검색·판정이 틀렸는지
  - analysis/balanced_90_combined_exploratory_PRIVATE.csv: 기존 60문항 결과파일이 있을 때만 출력하는 **탐색적** 90문항 정확도

논문의 최종 정확도는 **규제대상 지정범위 포함 여부**를 기준으로 한다. 지정번호/소번호는 정답률에 반영하지 않는다. 고시행 검색 성공률은 진단용으로 별도 보고하여 **검색 실패와 고시 해석 실패**를 구분한다.

기존 원물질·염류와 혼합물 60문항의 5회 반복 결과를 함께 비교하려면 기존 결과 위치를 유지한다.

~~~text
expanded_b90/results_b90_repeated/analysis/REPEAT_case_scores_PRIVATE.csv
expanded_b90/results_b90_repeated/analysis/REPEAT_provenance_PRIVATE.json
~~~

두 파일이 있으면 새 화합물군 정답률과 기존 60문항의 정답률을 결합한 **새 90문항 탐색적 정답률**을 생성한다. **실제로 90문항 전체를 다시 실행한 것은 아니다.** 처리시간을 새로운 90문항 실행시간이라고 주장하지 말아야 한다.

## 논문에서 해석할 때 주의할 점

1. 세 모델은 서로 다른 원자료를 검색하는 것이 아니라, 같은 1,451개 고시 항목을 검색한다. 화합물군 소속 판단은 별도의 SMILES/RDKit 구조검증을 의미하지 않는다.
2. 각 세부 유형은 10문항이므로 작은 차이를 과도하게 일반화하지 않는다. 신규 사례가 특정 화합물군(셀레늄·비소·납·아연·안티몬·수은)에 집중돼 있으므로 물질군 구성에 따른 편향이 있을 수 있다.
3. 신규 11문항의 답은 전문가 검증 전 **잠정**이다. 특히 제외 조건은 지정범위와 고시 전체 규제여부를 혼동하지 않도록 검토한다.
4. 이 실험의 새 화합물군 30문항 성능을 보고할 때는 **기존 30문항(21/5/4)의 결과와 동일한 문제지로 실험한 것처럼 직접 비교하면 안 된다.** 균형 설계의 효과와 모델 성능 차이를 구분한다.
5. Qwen3 4B와 Qwen3.5 4B는 이름에서 크기가 유사해도 학습방식과 버전이 다르다. 단일 실험으로 차이의 원인이 버전 또는 매개변수 수뿐이라고 단정하지 않는다.
