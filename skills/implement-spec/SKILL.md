---
name: implement-spec
description: "Implement the result of /to-spec and /to-tickets in code."
disable-model-invocation: true
---
> **pmstack 덧붙임 (완료 관문)**: 아래 흐름에 이것을 더한다.
> - implementer 서브에이전트를 띄울 때 프롬프트에 적는다: "너는 서브에이전트다. 기준 커밋은 <통합 브랜치 커밋>이다. 티켓의 확인 방법과 테스트 경계를 쓰고 사람에게 묻지 않는다."
> - implementer는 통합 브랜치 끝을 자기 브랜치에 merge한 **뒤**, 보고하기 **전에** Skill 도구로 `done-gate`를 부르고 판정과 증거를 보고에 넣는다. BLOCKED면 이유·명령·출력 핵심·(있으면) 사람에게 물을 질문까지 보고한다.
> - 부모는 BLOCKED 보고를 받으면 그 내용을 원래 티켓에 `## BLOCKED` 절로 적고, 그 티켓을 합치지 않으며 **다시 띄우지 않는다**. 그 티켓에 막힌 티켓도 시작하지 않는다. 이 티켓들은 "남은 일"로 보고 나머지 frontier를 계속한다.
> - BLOCKED가 아닌 티켓이 모두 끝나면 아래 7단계로 간다. 통합 관문(`done-gate`)은 **합친 티켓들의 확인 방법만** 함께 돌리고, 리뷰 수정을 합친 뒤 한 번 더 돌린다. 통합 관문이 BLOCKED면 8단계로 가지 않고 사람에게 보고한다.
> - 8단계에서 BLOCKED 티켓과 그것에 막힌 티켓은 닫지 않고, 마지막 보고에 "사람이 볼 일"로 따로 적는다.


You have been provided a spec. This spec should have tickets associated with it, describing how to implement the spec.

The issue tracker should have been provided to you. If not, tell the user to run `/setup-matt-pocock-skills`.

The goal is the entire spec implemented on a single **integration branch**, with every ticket resolved the way the issue tracker closes work.

The tickets are not a list of steps. They are a **task graph** with blocking relationships between them. This means there is always a **frontier** of tickets which are ready to be grabbed.

Delegate all hands-on work, including debugging, to subagents, each started with a fresh context window.

Communication to and from subagents should be sparse. Communicate primarily through **context pointers**: to the spec, tickets, research notes, and previous commits. Don't duplicate information already available via pointers.

**Implementer subagents** should be run in the background where possible for maximum concurrency.

## Steps

1. Read the spec and tickets to understand the task graph.

2. (optional) Use an **exploration subagent** to conduct any exploration required by the tickets - relevant codebase files or external documentation. Ensure the exploration subagent can save files - it should save its markdown notes in a directory outside the repo, accessible by all future subagents. This lets **implementer subagents** focus on implementation rather than exploration.

3. Create the integration branch. If the issue tracker closes work through PRs, or the user asks for one, open a draft PR after the first merge in step 5 (a branch with no commits ahead of main can't open one), marked as closing the spec and tickets.

4. Use a fresh **implementer subagent** for each ticket, each in its own worktree on its own branch. Each implementer subagent:
   - confirms its worktree is based on the integration branch before starting, and resets onto it if not;
   - calls the Skill tool with `tdd` to build the ticket;
   - merges the integration branch tip into its own branch before reporting done

5. Once an **implementer subagent** completes, merge its work to the integration branch with a **merger subagent**.

6. If this changes the **frontier** of available tickets, kick off more **implementer subagents** to work on the new tickets. This allows for maximum concurrency.

7. Once all tickets are complete, call the Skill tool with `standards-review` on the integration branch. Fix all issues raised by the code review in a single fresh **implementer subagent**.

8. If a draft PR exists, rewrite its body (keeping the closing references), comment the code review's reports on it and mark it ready for review. Otherwise, resolve each ticket the way the issue tracker closes work, and report the integration branch.

9. Clean up all **implementer subagent** worktrees.
