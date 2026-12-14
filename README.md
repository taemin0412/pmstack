# pmstack

pstack(일하는 방법: 원칙·검증·깊은 리뷰)과 mattpocock skills(일하는 순서: grill → spec → tickets → implement)를 겹침 없이 합친, 이 PC 전용 로컬 Claude Code 플러그인이다. 한국어 길잡이 `/pmstack:guide`가 하려는 일을 듣고 다음에 부를 스킬 하나를 골라 준다.

뼈대는 mattpocock 흐름이고, pstack의 "실행으로 증명하기"는 이음매 두 곳에서 붙는다.

- **티켓 양식**: `to-tickets`가 티켓마다 "확인 방법"(돌릴 명령과 기대 결과)과 "테스트 경계"를 쓰고 사람이 승인한다.
- **완료 관문** `done-gate`: `implement`·`implement-spec`이 커밋·보고 전에 그 확인 방법을 실제로 돌린다. 증명 못 하면 BLOCKED로 멈춘다.

사람은 "무엇을 만들지"를 정하고, 에이전트는 "어떻게 만들지"를 묻지 않고 진행한다. 배우는 날에는 요청에 "학습 모드"를 붙인다.

## 쓰는 법

- 이번 실행에만 붙여 보기: `claude --plugin-dir C:\Users\01037\pmstack`
- 길잡이: `/pmstack:guide 하려는 일 한 줄`
- 원래 `pstack`·`mattpocock-skills` 플러그인과 같이 켜지 않는다(같은 스킬이 두 벌이 된다).

## 설치와 되돌리기 (폴더 하나씩)

- 설치: `powershell -ExecutionPolicy Bypass -File install.ps1 -Project <폴더>`. 먼저 `backups\<폴더 이름>\<시각>\`에 설정을 남긴다.
- 되돌리기: `powershell -ExecutionPolicy Bypass -File rollback.ps1 -Project <폴더>`. pmstack이 없던 가장 최근 백업으로 돌린다.
- 지금 설치된 곳: `C:\Users\01037\mattpocock`, `C:\Users\01037\p-matt`.
- 원본(src·overlays·manifest)을 고쳤으면: `sync.py` → `claude plugin validate .` → `.claude-plugin/plugin.json`과 `marketplace.json`의 `version`을 올림 → 설치한 폴더에서 `claude plugin marketplace update pmstack-local`, `claude plugin update pmstack@pmstack-local --scope project` → 그 폴더에서 새 세션을 연다. 설치본은 캐시 사본이라 버전을 올리지 않으면 바뀌지 않는다.
- 이 폴더는 git 저장소다. 고치기 전 상태로 돌아가려면 `git log`로 커밋을 보고 되돌린다.

## 구조

- `vendor/` 원본 사본(손대지 않음). 출처는 `vendor/SOURCES.txt`.
- `manifest.json` 가져올 스킬, 뺄 스킬, 이름 바꿀 스킬, 바꿔 쓸 글자.
- `overlays/` 특정 스킬·에이전트 맨 앞에 붙이는 규칙. `manifest.json`의 `overlays`(스킬), `agent_overlays`(에이전트)에 적는다. 값은 파일 하나 또는 목록. 붙일 대상이 없거나, 파일이 비었거나, 실제로 안 붙으면 `sync.py`가 결과물을 지우기 전에 멈춘다.
- `src/guide/` 직접 쓴 한국어 길잡이(일 크기별 입구 포함), `src/done-gate/` 완료 관문.
- `skills/`, `agents/` `scripts/sync.py`가 만든 결과물. 직접 고치지 않는다.

## 원본이 바뀌었을 때

`vendor/`를 새로 받은 뒤 `python -I -X utf8 scripts/sync.py`를 다시 돌리고 `claude plugin validate .`로 검사한다.

## 라이선스

MIT 두 개를 함께 따른다. `NOTICE.md`, `LICENSE-pstack`, `LICENSE-mattpocock`를 본다.
