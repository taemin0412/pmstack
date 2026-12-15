---
name: to-tickets
description: Break a plan, spec, or the current conversation into a set of tracer-bullet tickets, each declaring its blocking edges, published to the configured tracker (edges as text in one file per ticket locally, or native blocking links on a real tracker).
disable-model-invocation: true
---
> **pmstack 덧붙임 (티켓 양식)**: 아래 티켓 양식(로컬 파일·이슈 둘 다)에 네 칸을 **꼭** 넣는다.
> - **확인 방법:** 이 티켓이 됐는지 볼 명령과 기대 결과(종료 코드 포함). 예: `npm test -- cart` → 종료 코드 0, `3 passed`이고 `failed` 없음. 화면이면 "앱을 띄워 장바구니에 2개 담으면 합계가 2개로 보인다". wide refactor의 중간 batch처럼 혼자서는 초록이 될 수 없는 티켓은 "기존 테스트 결과가 batch 전보다 나빠지지 않음"을 확인 방법으로 적는다.
> - **테스트 경계:** 어디를 테스트할지. 예: "장바구니 합계 함수". 모르겠으면 "파일 하나: <파일 이름>"이라고 적는다.
> - **분야:** 코드 / 트레이딩 / 문서 / 기타. 분야가 확인 방법의 모양을 정한다(코드는 명령과 출력, 트레이딩은 손으로 계산해 둔 값과 대조, 문서는 근거·링크 검수 항목).
> - **되돌릴 수 없는 일:** 있음/없음. 돈이 오가는 동작, 외부 발행, 삭제가 들어가면 "있음"이고, 그 단계는 실행 전에 사람이 따로 승인한다.
>
> 기계가 읽는 칸 두 개도 넣는다(로컬 파일이면 `**Status:**` 줄 아래, 이슈면 본문에). pmstack 도구 `scripts/tickets.py`(이 스킬 폴더 기준 `../../scripts/tickets.py`)가 이 칸으로 frontier·겹침·상태를 다룬다.
> - `**고칠 파일:** pnl.py, examples/x.txt` — 이 티켓이 고칠 것 같은 파일. 모르면 `모름`.
> - 확인 방법 문장 아래에 ```` ```check ```` 블록. 한 줄에 명령 하나: `<명령> => <종료 코드>[, <출력에 있어야 할 글자>]`. 예: `python check_sample.py => 0, OK`. "되돌릴 수 없는 일: 있음"인 명령은 문장으로만 적고 블록에 넣지 않는다(블록의 명령은 에이전트가 그대로 돌린다).
> - **명령으로 볼 수 없는 확인(문서·트레이딩 판단·화면)은 ```` ```review ```` 블록**에 적는다. 한 줄에 하나: `<검수 항목> => <증거 모양>`. 예: `README의 모든 숫자 주장 옆에 출처가 있다 => 주장과 출처를 파일:줄로 인용`, `손익 표의 합계가 거래 원장 CSV의 합과 같다 => 원장 줄 번호와 계산식`. 항목은 이 일을 하지 않은 사람이 글자대로 참·거짓을 가를 수 있게 쓴다("잘 썼다", "읽기 쉽다"처럼 판단이 갈리는 말은 쓰지 않고, 무엇을 무엇과 대조하는지 적는다). 구현 뒤 **검수자 서브에이전트**(implementer가 아님)가 항목마다 증거를 붙여 통과·실패를 판정 파일에 적고, 관문(`gate.py`)은 그 판정 파일을 읽는다. 기계로 볼 수 있는 부분(링크가 열리는지, 개수, 숫자 대조, 형식)은 먼저 검사 스크립트를 만들어 ```` ```check ````로 돌리고, 판단이 꼭 필요한 것만 review로 남긴다. 검수 항목만 있는 티켓은 빨간 확인에서 `검수만`으로 나오니, 4단계에서 각 항목이 지금 글로는 아직 거짓인지(이미 참이면 바뀔 것을 못 잡는 항목) 함께 보여 준다. review 항목이 있는 티켓은 `고칠 파일`을 `모름`으로 두지 않는다(검수 뒤 내용이 바뀌었는지 관문이 그 파일로 본다. `tickets.py check`가 오류로 잡는다). "Blocked by"는 제목이 아니라 번호로 적는다(`01, 03`).
> - 여러 티켓이 같은 프로그램에 옵션·모드를 하나씩 더하면, 함께 쓸 때도 되는지 볼 조합을 명세 파일(`spec.md`)에 ```` ```smoke ```` 블록으로 적어 함께 승인받는다. 한 줄에 하나, 넣고 뺄 부분을 `{…}`로 묶는다: `python pnl.py examples/sample.csv {--detail} {--from 2026-12-02 --to 2026-12-05} {--sort pnl} => 0, 전체 손익`. 줄 앞에 `@02,03`을 붙이면 그 티켓들이 모두 합쳐진 뒤에만 돈다(BLOCKED로 빠진 티켓의 옵션은 돌지 않게). merger 관문은 태그 붙은 줄만 돌리고, 태그 없는 줄은 부모의 통합 관문에서만 도니, 여러 티켓에 걸친 줄에는 태그를 붙인다. 모든 조합(최대 64개)을 `scripts/gate.py`가 돌린다. 셸 없이 돌리므로 파이프·리다이렉트·`-c` 인라인 코드는 쓰지 않고 스크립트 파일로 적는다. 정답 출력까지 필요한 조합만 따로 기대 파일로 만든다.
>
> **위험 명령 대조:** 이 대조는 **티켓을 쓸 때, 사람이 승인하기 전에만** 한다. 승인 뒤 구현 중에 위험이 보이면 확인 방법을 바꾸지 말고 `done-gate`대로 BLOCKED로 넘긴다.
> - **원칙:** 대상을 되살릴 수 없게 바꾸거나, 밖으로 내보내거나, 돈을 움직이는 명령은 모두 위험 명령이다. 아래는 예시일 뿐이다: 지우기·덮어쓰기(`rm -r`, `del`, `rd`, `Remove-Item`, `Clear-Content`, 이미 있는 파일로 `>`·`Set-Content`·`mv`·`cp`, `sed -i`, `git reset --hard`, `git clean`, `git checkout .`·`git restore .`, `git branch -D`, `git stash drop`, SQL `DROP`·`DELETE`·`TRUNCATE`·조건 없는 `UPDATE`, `docker ... prune`, `terraform destroy`, `kubectl delete`), 내보내기(`git push`, `npm publish`, `gh release`·`gh pr create`, 배포, 메일·메시지·웹훅 보내기, 남의 서버로 `curl -X POST/PUT/DELETE`), 돈(실제 주문·결제·송금·환전, `--dry-run` 없는 매매 스크립트).
> - 확인 방법이 스크립트(`npm run x`, `make x`, `./x.sh`, `python x.py`)를 부르면 그 **내용도 열어** 같은 대조를 한다.
> - **되살릴 수 있다**고 보는 것은 둘뿐이다: (가) git에 커밋된 내용 그대로 되돌릴 수 있다(`git status`로 커밋 안 된 수정이 없는지 확인), (나) 같은 명령으로 언제든 다시 만드는 산출물이다(빌드 결과, 이번 확인이 새로 만드는 임시 폴더·파일). `.gitignore`에 걸린 폴더는 git으로 살릴 수 없으니, 안의 파일이 (나)인지 내용을 보고 판단하고 **모르면 되살릴 수 없다**고 본다.
>
> 되살릴 수 없는 위험 명령이 있으면:
> 1. 가능하면 확인 방법을 위험 없는 것으로 바꾼다. 예: 지우고 다시 만드는 대신 새 임시 폴더에 출력, push 대신 로컬 커밋 확인.
> 2. 바꿀 수 없으면 "되돌릴 수 없는 일" 칸을 "있음: <그 명령과 대상>"으로 적고, 그 단계를 ```` ```human ```` 블록에 한 줄씩 적는다: `<사람이 할 일> => <끝났다고 볼 증거>`(예: `실제 계좌로 1주 주문 => 체결 내역의 주문 번호`). 에이전트는 그 단계를 하지 않고 그 앞까지만 만든다. 사람이 하거나 승인해 끝낸 뒤 `tickets.py <기능 폴더> human-done <NN> <번호> --evidence "<한 일과 결과>"`로 티켓 끝 `## 사람이 한 일` 절에 기록하고(터미널에서 티켓 번호를 다시 입력해야 함. 사용자가 채팅으로 "했다"고 하면 부모 세션이 `--from-chat "<그 말 그대로>"`를 붙여 기록) 그 티켓 파일만 커밋한다(티켓이 합쳐진 뒤, 통합 브랜치 폴더에서만 된다). 모든 단계가 기록돼야 닫기 관문이 통과한다. "있음"인데 ```` ```human ```` 블록이 없으면 `tickets.py check`가 오류로 막는다(아직 시작 전인 `ready-for-agent` 티켓만. 이미 시작한 티켓은 경고만 낸다).
> 3. 1이든 2든 4단계에서 그 줄을 짚어 "원래 명령이 <대상>을 영구히 지워요/공개해요, 그래서 이렇게 바꿨어요/칸을 있음으로 적었어요"라고 사람에게 따로 말한다. 사람이 "없음"이라고 했던 경우면 그 차이도 말한다. 조용히 고치고 넘어가지 않는다.
>
> **모순 검사:** 위험 명령 대조와 같은 때(승인 전)에 한다. 티켓 안에서, 그리고 **모든 티켓끼리** 아래가 **함께 참이 될 수 있는지** 본다: 수용 기준끼리, 수용 기준과 확인 방법, What to build와 확인 방법.
> - 흔한 모양: 기본 동작(계산·출력·형식)을 바꾸라면서 확인 방법은 바꾸기 전 출력을 그대로 요구한다. 앞 티켓이 출력을 바꾸는데 뒤 티켓의 기대 출력은 바꾸기 전 모양이다. 두 티켓이 같은 출력 줄에 서로 다른 모양을 요구한다. 기대 값이 What to build의 규칙으로 계산한 값과 다르다.
> - 의심되면 말로 판단하지 말고 계산해 본다: 규칙대로 기대 값을 구해 확인 방법의 기대 값과 대조한다.
> - **기계 검사(빨간 확인):** 글로 보는 검사는 놓친다("기본 계산을 바꾼다"와 "기존 기대 출력은 그대로"가 한 티켓에 같이 들어가 구현 단계에서야 걸린 적이 있다). 티켓을 다 쓰고 기대 파일을 만든 뒤, 승인 전에 `python -I -X utf8 <gate.py> <기능 폴더> --red`를 돌린다(`gate.py`는 `tickets.py`와 같은 폴더, 이 스킬 폴더 기준 `../../scripts/gate.py`. 로컬 티켓 파일일 때만 쓸 수 있다). 동작을 바꾸는 티켓은 구현 전에 check가 하나 이상 **실패(빨강)**해야 한다. `초록`(이미 모두 통과)이 나오면 확인이 바뀔 동작을 못 잡거나, 옛 동작을 고정해 요구와 부딪히는 것이니 아래처럼 질문으로 꺼낸다. 동작을 바꾸지 않는 티켓(리팩터·문서)만 티켓에 `**빨간 확인:** 필요 없음 — <이유>` 줄을 (목록 기호 없이 줄 맨 앞에) 적어 면제한다. `실행 못 함`(명령이 안 돎·시간 초과)·`양식 오류`·`막음`도 승인 전에 고친다.
> - **증인 검사(함께 될 수 있나):** 빨간 확인은 "이미 통과함"만 잡고 "구현해도 함께 통과할 수 없음"은 못 잡는다(한 티켓의 기대 파일은 새 계산으로 바뀐 숫자인데 같은 티켓의 다른 확인이 옛 출력을 그대로 요구한 적이 있다). 동작을 바꾸는 티켓은 모두 버릴 시험 구현을 저장소 **밖** 임시 폴더에 같은 경로로 쓰고(예: `<임시>/pnl.py`) `python -I -X utf8 <gate.py> <기능 폴더> --witness <임시 폴더>`를 돌린다. 작업 트리는 그대로 두고 통째로 만든 복사본에서 BLOCKED 아닌 모든 티켓의 check·smoke를 함께 돌린다. 통과하면 함께 될 수 있다는 증거이고, 손으로 낸 기대 값의 대조도 된다. 시험 구현을 고쳐도 통과시킬 수 없으면 실패한 확인과 통과한 확인을 짚어 아래처럼 질문으로 꺼낸다. 시험 구현에는 구현 파일만 넣는다(티켓·명세와 커밋 안 된 파일, 곧 방금 쓴 기대 파일은 도구가 덮어쓰지 않는다). 시험 구현에 맞춰 기대 파일을 고치지 않고, 시험 구현은 커밋하지 않고 버린다(구현은 implementer 몫). 시험 구현이 너무 큰 티켓만 `--tickets`로 빼고 돌린다(빼지 않으면 그 티켓 check가 실패해 모순처럼 보인다). 단 빨간 확인이 "지금도 통과하는 확인"을 알린 티켓은 빼지 않는다. 뺀 티켓은 4단계에서 미리보기가 없다고 말하고 기대 출력으로 방향을 승인받는다.
> - **실행 중 다시 승인:** `implement-spec` 중 사람이 방향에 반대해 BLOCKED로 묶인 티켓을 고칠 때는 빨간 확인·증인 검사에 `--reapprove <NN>`을 붙인다(BLOCKED 티켓은 기본으로 건너뛴다). 이미 합친 티켓의 확인은 바꾸지 않는다. 승인받으면 BLOCKED 절을 지우고 Status를 claimed로 돌려, 고친 티켓·명세·기대 파일과 한 커밋으로 남긴다(새 승인 커밋).
> - **미리보기(방향 확인은 여기서):** 증인 검사에 `--preview "<프로그램을 실제로 돌리는 명령>"`(예: `python pnl.py examples/sample.csv --fee-total`)을 붙여, 4단계에서 기대 출력과 함께 "이렇게 나올 거예요"로 보여 준다. 실행이 시작되면 사람에게 방향을 다시 묻지 않으니(`implement-spec`은 pstack처럼 멈추지 않고 진행한다), "이게 원한 모양인가"는 이 미리보기로 승인 때 정한다. 미리보기가 정상으로 끝나지 않으면(도구가 경고함) 그 출력은 보여 주지 않고 시험 구현을 고친다.
> - 모순을 찾으면 조용히 고치지 말고 4단계에서 질문으로 꺼낸다: "<티켓>의 <A>와 <B>는 함께 될 수 없어요. 어느 쪽을 따를까요?" 사람이 답하기 전에는 그 티켓을 승인받지 않는다. 사람이 일부러 그대로 두라고 하면 그대로 둔다.
>
> **같은 파일 겹침:** 서로 막지 않아 동시에 시작할 티켓들이 같은 파일을 고칠 것 같으면(로컬 티켓이면 5단계에서 쓴 뒤 `tickets.py <기능 폴더> overlap`으로도 확인), 4단계에서 한 줄로 알린다: "<01>과 <02>는 둘 다 <파일>을 고쳐서 합칠 때 충돌이 날 수 있어요. 동시에 두고, 합칠 때 두 동작을 다 살려요." 이것만으로 막는 관계를 새로 만들지는 않는다(사람이 원하면 만든다).
>
> **확인 도구와 기대 출력:** 확인 방법이 아직 없는 검사 스크립트·기대 출력 파일·테스트 자료를 쓰면, 그것도 **이 단계에서** 만들어 티켓과 함께 승인받는다. 구현하는 쪽은 그것을 만들거나 고치지 않는다(바꾸면 `done-gate`가 BLOCKED로 본다).
> - 4단계에서 기대 출력의 핵심 줄과 그 값을 어떻게 구했는지 보여 준다. 사람은 "정답"을 승인한다.
> - 기대 값은 구현할 코드를 돌려서 얻지 않는다(아직 없다). 규칙대로 손으로 계산하고, 가능하면 지금 코드의 기존 함수만 빌린 임시 계산으로 한 번 더 구해 둘이 같은지 본다. 다르면 모순 검사로 돌린다.
> - 손으로 구하기 어려운 출력(큰 자료, 화면)은 성질로 적는다(예: "전체 합계 = 종목별 합계의 합", "종료 코드 0이고 `failed` 없음"). 그렇게 적었다고 4단계에서 말한다.
> - 5단계(Publish)에서 티켓과 함께 저장소 안(예: `examples/`, `tests/fixtures/`)에 쓰고, 확인 방법이 그 경로를 가리키게 한다. 검사 스크립트도 위험 명령 대조를 받는다.
> - 쓴 뒤 **새 동작을 보는 명령 확인**만 한 번씩 돌린다: 구현 전이니 실패해야 하고, 기존 확인은 그대로 통과해야 한다. 벌써 통과하면 새 동작을 못 보는 확인이니 고쳐서 사람에게 다시 보여 준다. 돌리지 않는 것: "되돌릴 수 없는 일: 있음"인 확인, 원래 지금도 통과해야 하는 확인("나빠지지 않음", prefactor, 성질 확인), 명령이 아닌 확인(문서 검수, 화면).
> - 이 파일들은 구현 전에 **따로 커밋**돼 있어야 한다. 그래야 다른 worktree·서브에이전트가 보고, 구현 커밋에 섞여 `done-gate`가 "확인 방법이 바뀜"으로 오해하지 않는다. 커밋은 사람이 정하니 4단계에서 알린다. 원격 이슈 트래커면 그 커밋이 원격에 올라가기 전에는 `ready-for-agent`를 붙이지 않는다.
>
> 로컬 티켓이면 5단계에서 다 쓴 뒤 `python -I -X utf8 <tickets.py> <기능 폴더> check`를 돌린다. 오류(없는 티켓에 막힘, 순환, check 줄 모양, check 블록의 위험 명령)가 있으면 고친다. 경고는 사람에게 알린다.
>
> 4단계(Quiz the user)에서 티켓마다 네 칸과 고칠 파일, 기대 출력을 보여 주고, 위험 명령 대조·모순 검사·같은 파일 겹침에서 나온 것을 함께 말한 뒤 사람이 승인하게 한다. 승인된 확인 방법과 기대 출력은 구현 중에 바꾸지 않는다(`done-gate`가 이것을 그대로 돌린다). "파일 경로를 적지 말라"는 아래 규칙은 이 칸들과 확인용 파일 경로에는 적용하지 않는다.


# To Tickets

Break a plan, spec, or conversation into a set of **tickets**: tracer-bullet vertical slices, each declaring the tickets that **block** it.

The issue tracker and triage label vocabulary should have been provided to you. If not, tell the user to run `/setup-matt-pocock-skills`.

## Process

### 1. Gather context

Work from whatever is already in the conversation context. If the user passes a reference (a spec path, an issue number or URL) as an argument, fetch it and read its full body and comments.

### 2. Explore the codebase (optional)

If you have not already explored the codebase, do so to understand the current state of the code. Ticket titles and descriptions should use the project's domain glossary vocabulary, and respect ADRs in the area you're touching.

Look for opportunities to prefactor the code to make the implementation easier. "Make the change easy, then make the easy change."

### 3. Draft vertical slices

Break the work into **tracer bullet** tickets.

<vertical-slice-rules>

- Each slice cuts a narrow but COMPLETE path through every layer (schema, API, UI, tests): vertical, NOT a horizontal slice of one layer
- A completed slice is demoable or verifiable on its own
- Each slice is sized to fit in a single fresh context window
- Any prefactoring should be done first

</vertical-slice-rules>

Give each ticket its **blocking edges**: the other tickets that must complete before it can start. A ticket with no blockers can start immediately.

**Wide refactors are the exception to vertical slicing.** A **wide refactor** is one mechanical change (rename a column, retype a shared symbol) whose **blast radius** fans across the whole codebase, so a single edit breaks thousands of call sites at once and no vertical slice can land green. Don't force it into a tracer bullet; sequence it as **expand–contract**. First expand: add the new form beside the old so nothing breaks. Then migrate the call sites over in batches sized by blast radius (per package, per directory), each batch its own ticket blocked by the expand, keeping CI green batch to batch because the old form still exists. Finally contract: delete the old form once no caller remains, in a ticket blocked by every migrate batch. When even the batches can't stay green alone, keep the sequence but let them share an integration branch that all block a final integrate-and-verify ticket; green is promised only there.

### 4. Quiz the user

Present the proposed breakdown as a numbered list. For each ticket, show:

- **Title**: short descriptive name
- **Blocked by**: which other tickets (if any) must complete first
- **What it delivers**: the end-to-end behaviour this ticket makes work

Ask the user:

- Does the granularity feel right? (too coarse / too fine)
- Are the blocking edges correct: does each ticket only depend on tickets that genuinely gate it?
- Should any tickets be merged or split further?

Iterate until the user approves the breakdown.

### 5. Publish the tickets to the configured tracker

Publish the approved tickets. **How** depends on the tracker `/setup-matt-pocock-skills` configured; the tickets are the same either way, only the shape of the blocking edges changes:

- **Local files** → write one file per ticket under `.scratch/<feature-slug>/issues/<NN>-<slug>.md`, numbered from `01` in dependency order (blockers first). Each file's "Blocked by" lists the numbers/titles it depends on. Use the per-ticket file template below: one ticket per file, never a single combined file.
- **A real issue tracker (GitHub, Linear, …)** → publish one issue per ticket in dependency order (blockers first) so each ticket's blocking edges can reference real identifiers. Use the platform's native blocking relationship where it has one; otherwise set each ticket's "Blocked by" to the blocking issues. If the source was an existing issue, make each ticket its sub-issue (tracker doc's operation). Apply the `ready-for-agent` triage label unless instructed otherwise; the tickets are agent-grabbable by construction.

Work the **frontier**: any ticket whose blockers are all done. For a purely linear chain that means top to bottom.

Do NOT close or modify any parent issue.

<local-ticket-template>

# <NN>: <Ticket title>

**What to build:** the end-to-end behaviour this ticket makes work, from the user's perspective, not a layer-by-layer implementation list.

**Blocked by:** the numbers/titles of the tickets that gate this one, or "None (can start immediately)".

**Status:** ready-for-agent

- [ ] Acceptance criterion 1
- [ ] Acceptance criterion 2

</local-ticket-template>

<issue-template>

## Parent (optional)

The parent issue's title followed by its reference on the tracker.

## What to build

The end-to-end behaviour this ticket makes work, from the user's perspective, not layer-by-layer implementation.

## Acceptance criteria

- [ ] Criterion 1
- [ ] Criterion 2

## Blocked by

- A reference to each blocking ticket, or "None (can start immediately)". Omit this section when blockers were set as native edges.

</issue-template>

In either form, avoid specific file paths or code snippets: they go stale fast. Exception: if a prototype produced a snippet that encodes a decision more precisely than prose can (state machine, reducer, schema, type shape), inline it and note briefly that it came from a prototype. Trim to the decision-rich parts, not a working demo, just the important bits.
