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
> **위험 명령 대조:** 이 대조는 **티켓을 쓸 때, 사람이 승인하기 전에만** 한다. 승인 뒤 구현 중에 위험이 보이면 확인 방법을 바꾸지 말고 `done-gate`대로 BLOCKED로 넘긴다.
> - **원칙:** 대상을 되살릴 수 없게 바꾸거나, 밖으로 내보내거나, 돈을 움직이는 명령은 모두 위험 명령이다. 아래는 예시일 뿐이다: 지우기·덮어쓰기(`rm -r`, `del`, `rd`, `Remove-Item`, `Clear-Content`, 이미 있는 파일로 `>`·`Set-Content`·`mv`·`cp`, `sed -i`, `git reset --hard`, `git clean`, `git checkout .`·`git restore .`, `git branch -D`, `git stash drop`, SQL `DROP`·`DELETE`·`TRUNCATE`·조건 없는 `UPDATE`, `docker ... prune`, `terraform destroy`, `kubectl delete`), 내보내기(`git push`, `npm publish`, `gh release`·`gh pr create`, 배포, 메일·메시지·웹훅 보내기, 남의 서버로 `curl -X POST/PUT/DELETE`), 돈(실제 주문·결제·송금·환전, `--dry-run` 없는 매매 스크립트).
> - 확인 방법이 스크립트(`npm run x`, `make x`, `./x.sh`, `python x.py`)를 부르면 그 **내용도 열어** 같은 대조를 한다.
> - **되살릴 수 있다**고 보는 것은 둘뿐이다: (가) git에 커밋된 내용 그대로 되돌릴 수 있다(`git status`로 커밋 안 된 수정이 없는지 확인), (나) 같은 명령으로 언제든 다시 만드는 산출물이다(빌드 결과, 이번 확인이 새로 만드는 임시 폴더·파일). `.gitignore`에 걸린 폴더는 git으로 살릴 수 없으니, 안의 파일이 (나)인지 내용을 보고 판단하고 **모르면 되살릴 수 없다**고 본다.
>
> 되살릴 수 없는 위험 명령이 있으면:
> 1. 가능하면 확인 방법을 위험 없는 것으로 바꾼다. 예: 지우고 다시 만드는 대신 새 임시 폴더에 출력, push 대신 로컬 커밋 확인.
> 2. 바꿀 수 없으면 "되돌릴 수 없는 일" 칸을 "있음: <그 명령과 대상>"으로 적는다. 그 단계는 사람이 직접 하거나 실행 직전에 따로 승인한다(`done-gate`는 돌리지 않고 BLOCKED로 넘긴다).
> 3. 1이든 2든 4단계에서 그 줄을 짚어 "원래 명령이 <대상>을 영구히 지워요/공개해요, 그래서 이렇게 바꿨어요/칸을 있음으로 적었어요"라고 사람에게 따로 말한다. 사람이 "없음"이라고 했던 경우면 그 차이도 말한다. 조용히 고치고 넘어가지 않는다.
>
> 4단계(Quiz the user)에서 티켓마다 이 네 칸도 보여 주고 사람이 승인하게 한다. 승인된 확인 방법은 구현 중에 바꾸지 않는다(`done-gate`가 이것을 그대로 돌린다). "파일 경로를 적지 말라"는 아래 규칙은 이 칸들에는 적용하지 않는다.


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
