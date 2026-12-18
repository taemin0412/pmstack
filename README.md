# pmstack

pstack(일하는 방법: 원칙·검증·깊은 리뷰)과 mattpocock skills(일하는 순서: grill → spec → tickets → implement)를 겹침 없이 합친, 이 PC 전용 로컬 Claude Code 플러그인이다. 한국어 길잡이 `/pmstack:guide`가 하려는 일을 듣고 다음에 부를 스킬 하나를 골라 준다.

뼈대는 mattpocock 흐름이고, pstack의 "실행으로 증명하기"는 이음매 두 곳에서 붙는다.

- **티켓 양식**: `to-tickets`가 티켓마다 "확인 방법"(돌릴 명령과 기대 결과)과 "테스트 경계"를 쓰고 사람이 승인한다.
- **완료 관문** `done-gate`: `implement`·`implement-spec`이 커밋·보고 전에 그 확인 방법을 실제로 돌린다. 증명 못 하면 BLOCKED로 멈춘다.

사람은 "무엇을 만들지"를 정하고, 에이전트는 "어떻게 만들지"를 묻지 않고 진행한다. 배우는 날에는 요청에 "학습 모드"를 붙인다.

## 다른 사람이 설치하기

필요한 것: Claude Code, git, 파이썬 3.10 이상(`python` 명령으로 실행돼야 한다. 맥·리눅스에서 `python3`만 있으면 `python`이 그것을 가리키게 한다).

쓰려는 프로젝트 폴더에서:

```
claude plugin marketplace add taemin0412/pmstack
claude plugin install pmstack@pmstack-local --scope project
```

- 새 세션부터 켜진다. 업데이트: `claude plugin marketplace update pmstack-local` → `claude plugin update pmstack@pmstack-local --scope project`.
- **자동 커밋은 기본으로 꺼져 있다.** 끄면 완료 관문을 통과한 뒤 커밋할지 한 번 묻는다. 묻지 않고 작업 브랜치에 커밋하게 하려면 환경변수 `PMSTACK_AUTO_COMMIT=1`을 켠다(예: `~/.claude/settings.json`의 `"env": {"PMSTACK_AUTO_COMMIT": "1"}`). 푸시는 어느 쪽이든 하지 않는다.
- 훅 끄기: `PMSTACK_ENTRY_OFF=1`(입구), `PMSTACK_ANNOUNCE_OFF=1`(알림 검사).
- `evals/heldout-cases.json`은 만든 사람 PC의 저장소를 쓰는 점수판 경우라 다른 PC에서는 돌지 않는다. `evals/pnl-cases.json`은 저장소 경로만 바꾸면 쓸 수 있다.

## 쓰는 법

- 이번 실행에만 붙여 보기: `claude --plugin-dir C:\Users\01037\pmstack`
- 길잡이: `/pmstack:guide 하려는 일 한 줄`
- 원래 `pstack`·`mattpocock-skills` 플러그인과 같이 켜지 않는다(같은 스킬이 두 벌이 된다).

## 설치와 되돌리기 (폴더 하나씩)

- 설치: `powershell -ExecutionPolicy Bypass -File install.ps1 -Project <폴더>`. 먼저 `backups\<폴더 이름>\<시각>\`에 설정을 남긴다.
- 되돌리기: `powershell -ExecutionPolicy Bypass -File rollback.ps1 -Project <폴더>`. pmstack이 없던 가장 최근 백업으로 돌린다.
- 지금 설치된 곳: `C:\Users\01037\mattpocock`, `C:\Users\01037\p-matt`, `C:\Users\01037\Documents\workout-app`, `C:\Users\01037\Documents\btcbot`, `C:\Users\01037\my-project`.
- 원본(src·overlays·manifest)을 고쳤으면: `sync.py` → `claude plugin validate .` → `.claude-plugin/plugin.json`과 `marketplace.json`의 `version`을 올림 → 설치한 폴더에서 `claude plugin marketplace update pmstack-local`, `claude plugin update pmstack@pmstack-local --scope project` → 그 폴더에서 새 세션을 연다. 설치본은 캐시 사본이라 버전을 올리지 않으면 바뀌지 않는다.
- 이 폴더는 git 저장소다. 고치기 전 상태로 돌아가려면 `git log`로 커밋을 보고 되돌린다.

## 훅 (글로 된 규칙을 코드로 지키게)

- 입구(`hooks/entry.py`, UserPromptSubmit): 말로 시켜도 길잡이를 부르게 알림을 붙이고, 사람 요청마다 저장소 내용 지문을 남긴다(`hooks/turnstate.py`, `%TEMP%\pmstack-turns\`, 7일 뒤 지움).
- 끝 검사(`hooks/finish.py`, Stop): 요청 뒤 저장소 내용이 바뀌었고 내가 도구를 썼는데 `done-gate`를 안 불렀거나, 불렀는데 `판정:` 줄이 없으면 한 번 되돌린다. 사람이 친 `to-tickets`·`implement-spec`·`auto` 같은 흐름은 건너뛴다. 끄기: `PMSTACK_FINISH_OFF=1`.
- 지우기 검사(`hooks/guard.py`, PreToolUse): 다른 파일이 쓰는 파일, 되살릴 수 없는 파일, 추적 파일이 든 폴더, `git clean` 대상을 지우려 하면 그 차례엔 막고 사람에게 묻게 한다. 사람이 답한 다음 차례엔 허락. 끄기: `PMSTACK_GUARD_OFF=1`.

## 점수판 (규칙을 지키는 비율 재기)

- `python -I -X utf8 scripts/eval_flow.py evals/pnl-cases.json --repo C:\Users\01037\p-matt --out <결과 폴더> --jobs 1`
- 연습 저장소를 임시 복제해 `claude -p --plugin-dir`로 요청 6개를 시키고, 출력과 저장소 상태로 채점한다(모델에게 묻지 않음). 다른 판과 비교: `--plugin <그 판 폴더>`. 다시 채점만: `--score <결과 폴더>`.
- 터미널 `claude`가 로그인돼 있어야 한다. 요청 하나에 몇 분, 토큰을 꽤 쓴다.
- 경우 파일: `evals/pnl-cases.json`(처음 6개), `evals/heldout-cases.json`(처음 보는 12개: p-matt·btcbot·workout-app), `evals/flow-cases.json`(자동 모드·implement-spec, `permission_mode: auto`, 끝난 뒤 `verify` 명령으로 결과물 확인).
- 기록: 0.2.33 → 52%(16/31). 0.2.35 → 요청 18개 96%(78/81), 긴 흐름 92%(11/12). 남은 칸: 작은 일 커밋 2칸(Claude 기본 규칙 "요청할 때만 커밋"과 부딪힘, 사람이 정할 일), 중간 일을 작은 일로 잘못 본 1칸, 자동 모드 심판 건너뜀 1칸(그 뒤 규칙 보강).
- 0.2.36: 사용자가 2026-12-18에 "관문을 통과한 일은 작업 브랜치에 자동 커밋"을 허락해 입구 알림과 done-gate에 적음(main·master면 `work/<날짜>` 브랜치, 푸시 안 함, "커밋하지 마"면 안 함). 알림 검사는 세션에서 길잡이를 한 번도 안 부르고 고칠 때도 한 번 막는다.
- 0.2.37: 18개 재측정(0.2.36) 98%(79/81). 알림 검사가 한 번 막힌 뒤 알리지 않고 다른 파일을 쓰는 경우, 파일 여럿을 한꺼번에 써서 한도를 넘는 경우를 고침(두 번까지, 몇 초 안 편집은 한 번으로 셈).
- 훅 추가: 알림 검사(`hooks/announce.py`, PreToolUse Edit 계열) — 길잡이를 부르고 크기·순서를 알리기 전에는 저장소 파일을 고치지 않게 한 번 막는다. 끄기: `PMSTACK_ANNOUNCE_OFF=1`.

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
