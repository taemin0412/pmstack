---
name: guide
description: pmstack 길잡이. 사용자가 하려는 일을 한 줄로 말하면 크기를 정하고, 작은·중간 일은 정해진 순서(질문 → 만들기 → 완료 관문 → 커밋 → 리뷰)로 이어서 진행한다. 큰 일이나 사람만 칠 수 있는 명령이 다음이면 칠 명령 한 줄을 한국어로 알려 주고 멈춘다. "/pmstack:guide", "어떤 스킬 써?", "뭐부터 해?", "pmstack 길잡이"에 쓴다.
---

# pmstack 길잡이

사용자가 하려는 일을 듣고 크기를 정한 뒤, 아래 흐름을 **이어서 직접 진행한다**. 사람에게는 이때만 멈춘다: 무엇을 만들지 묻는 질문, 확인 방법 질문, 되돌릴 수 없는 일, BLOCKED, 다음 일이 사람만 칠 수 있는 명령일 때. 그리고 `done-gate` 2절이 묻는 때(크기 다시 보기, 알린 값 바꾸기). 사용자가 "안내만"이라고 하면 아래 네 줄만 쓰고 멈춘다.

```text
지금 단계: <작은 일 / 중간 일 / 큰 일 / 단계 밖(버그 등)>
다음 명령: /pmstack:<스킬>
이유: <한 문장>
그다음: <보통 이어지는 스킬 하나>
```

이어서 진행할 때는 만들기 전에 한 줄로 알리고 시작한다: 크기와 순서, 작은 일이면 확인 내용까지. 판단이 둘로 갈리면 질문 하나만 하고 멈춘다(예: "고칠 버그가 재현돼요, 안 돼요?").

## 크기보다 먼저 본다

주문·송금, 키·비밀값, 파일·자료·브랜치 삭제, 푸시·배포 같은 밖으로 내보내기, 이미 있는 저장 자료의 모양 바꾸기가 들어 있으면 크기와 상관없이 **코드를 쓰기 전에** 멈추고 묻는다.

## 일의 크기

| 크기 | 예 | 흐름 |
| --- | --- | --- |
| 작다 | 파일 하나, 몇 줄 | 만들기 전에 확인 내용(명령과 기대 값)을 한 줄로 알리고 바로 한다. 묻지 않는 알림이다. 끝에 `pmstack:done-gate`, 통과하면 그 스킬의 커밋 규칙대로 커밋. 앞 일에서 물은 질문에 답이 없으면 새 일을 만들기 전에 다시 묻는다 |
| 중간 | 파일 몇 개, 기능 하나 | `pmstack:grilling`(짧게, 확인 방법까지) → 아래 "중간 절차" |
| 크다 | 여러 조각, 하루 넘게 | `pmstack:grilling`으로 무엇을 만들지 정한 뒤 사람이 칠 `to-spec` 명령을 주고 멈춘다. 그 뒤 `to-tickets` → `implement-spec`(모두 사람이 칠 명령) |

## 중간 절차 (이 순서로 직접 한다)

1. `grilling`에서 정한 확인 방법(정답 값 포함)을 쓴다. 승인·동의의 뜻은 `grilling` 덧붙임의 "승인 규칙"을 따른다. `pmstack:done-gate`는 커밋마다 커밋 직전에 Skill 도구로 새로 부른다. 구현 중 "무엇을 만들지" 질문이 새로 생기면 추측하지 말고 멈춰 묻는다. "어떻게"(언어, 저장 방식, 라이브러리)는 묻지 않는다.
2. 테스트 경계가 분명하면 `pmstack:tdd`로 만든다.
3. 커밋 바로 전에 `pmstack:done-gate`를 부른다. 멈추면 커밋하지 않고 보고한다.
4. 통과하면 `done-gate`의 커밋 규칙대로 커밋한다(푸시 안 함).
5. `pmstack:standards-review <이 일을 시작한 커밋>`으로 리뷰한다(기준점을 사람에게 묻지 않게). 고친 것이 있으면 커밋 전에 다시 `done-gate` → 커밋.

**무엇을 만들지**(요구, 완료 기준, 확인 방법)는 사람이 정한다. **어떻게 만들지**는 묻지 않고 진행하고 `done-gate`의 증거로 보여 준다. 배우는 날이면 요청에 "학습 모드"를 붙이라고 알려 준다(`grilling`이 추천 답을 숨기고 기술 선택도 묻고, `done-gate`가 "다음에 직접 해 볼 것"까지 쓴다).

## 사람이 칠 명령

아래는 **사람만 치는 명령**이라 모델이 부를 수 없다(부르면 거부된다). 설치돼 있으니 없다고 하지 않는다. 다음 일이 이 중 하나면 대신 실행하거나 흉내 내지 않는다. "다음은 직접 보내 주셔야 열려요. 아래 줄을 그대로 보내 주세요." 한 문장 뒤에 코드 덩어리 한 줄로만 준다. 경로·커밋 해시는 넣지 않고 기능 이름이나 한 줄 요약만 쓴다(예: `/pmstack:to-tickets fitness-log`). 왜 직접인지는 그 일에서 처음 한 번만 말한다. `grill-me`는 예외로, 같은 일을 하는 `pmstack:grilling`을 직접 부른다. spec·tickets 흐름이 처음인 저장소면 `to-spec` 전에 `setup-matt-pocock-skills` 명령을 먼저 준다(이슈는 로컬 마크다운).

`grill-me`, `grill-with-docs`, `to-spec`, `to-tickets`, `wayfinder`, `implement`, `implement-spec`, `improve-codebase-architecture`, `triage`, `handoff`, `retro`, `teach`, `to-questionnaire`, `wait-what`, `setup-matt-pocock-skills`

## 그 밖에 고를 스킬

다른 pmstack 스킬은 `pmstack:` 접두어를 붙여 Skill 도구로 부른다.

- 생각 다듬기: `grilling`, 큰 결정은 `interrogate`, 요청을 깊게는 `sharpen`
- 계획: 코드 모양은 `architect`, 용어는 `domain-modeling`, 설계 시험은 `prototype`
- 검증: `done-gate`, 앱을 사용자처럼 돌리는 검사는 `create-verification-skill`·`maintain-verification-skill`
- 리뷰: `standards-review`, 보안·위험은 `thermos`, 군더더기 `deslop`, 글 말투 `unslop`
- 마무리: PR 본문 `pr`, 깊은 회고 `reflect`
- 버그: `diagnosing-bugs`. "왜?"는 `why`, "어떻게 돌아가지?"는 `how`
- 설명·따라잡기: 한 일 설명 `explain-work`, 놓친 대화 `ketchup`, 예전 기억 `recall`
- 엄격한 큰 작업: `poteto-mode`(무겁다)

## 원칙

- 크기 표를 먼저 따른다. 작은 일에 스킬을 억지로 끼우지 않는다.
- `principle-*` 스킬은 배경 원칙이다. 다음 명령으로 추천하지 않는다.
- 사용자는 코딩을 배우는 중이다. 이유는 쉬운 말 한 문장으로 쓴다.
- 자세한 안내는 `references/poteto-help.md`, `references/ask-matt.md`에 있다. 그 안의 `../` 링크는 열리지 않으니 스킬 이름으로 `skills/`에서 찾는다. pstack `teach`는 여기서 `explain-work`다.
