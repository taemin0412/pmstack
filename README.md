# pmstack

pstack(일하는 방법: 원칙·검증·깊은 리뷰)과 mattpocock skills(일하는 순서: grill → spec → tickets → implement)를 겹침 없이 합친, 이 PC 전용 로컬 Claude Code 플러그인이다. 한국어 길잡이 `/pmstack:guide`가 하려는 일을 듣고 다음에 부를 스킬 하나를 골라 준다.

## 쓰는 법

- 이번 실행에만 붙여 보기: `claude --plugin-dir C:\Users\01037\pmstack`
- 길잡이: `/pmstack:guide 하려는 일 한 줄`
- 원래 `pstack`·`mattpocock-skills` 플러그인과 같이 켜지 않는다(같은 스킬이 두 벌이 된다).

## 설치와 되돌리기 (폴더 하나씩)

- 설치: `powershell -ExecutionPolicy Bypass -File install.ps1 -Project <폴더>`. 먼저 `backups\<폴더 이름>\<시각>\`에 설정을 남긴다.
- 되돌리기: `powershell -ExecutionPolicy Bypass -File rollback.ps1 -Project <폴더>`. pmstack이 없던 가장 최근 백업으로 돌린다.
- 지금 설치된 곳: `C:\Users\01037\mattpocock`, `C:\Users\01037\p-matt`.
- 원본(src·overlays·manifest)을 고쳤으면 `sync.py`를 돌린 뒤 그 폴더에서 새 세션을 연다.

## 구조

- `vendor/` 원본 사본(손대지 않음). 출처는 `vendor/SOURCES.txt`.
- `manifest.json` 가져올 스킬, 뺄 스킬, 이름 바꿀 스킬, 바꿔 쓸 글자.
- `overlays/` 특정 스킬 맨 앞에 붙이는 규칙(tdd 값싼 테스트 우선, 게임 중 서브에이전트 2개).
- `src/guide/` 직접 쓴 한국어 길잡이.
- `skills/`, `agents/` `scripts/sync.py`가 만든 결과물. 직접 고치지 않는다.

## 원본이 바뀌었을 때

`vendor/`를 새로 받은 뒤 `python -I -X utf8 scripts/sync.py`를 다시 돌리고 `claude plugin validate .`로 검사한다.

## 라이선스

MIT 두 개를 함께 따른다. `NOTICE.md`, `LICENSE-pstack`, `LICENSE-mattpocock`를 본다.
