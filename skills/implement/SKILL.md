---
name: implement
description: "Implement a piece of work based on a spec or set of tickets."
disable-model-invocation: true
---
> **pmstack 덧붙임 (완료 관문)**: 아래에서 **커밋하는 곳마다 바로 전에**(처음 커밋, 리뷰 뒤 "Commit any fixes on top" 둘 다) Skill 도구로 `pmstack:done-gate`를 부른다(플러그인 스킬은 접두어를 붙여야 불린다). 판정이 BLOCKED면 커밋하지 않고 멈춰 사람에게 보고한다.
> - 확인 방법과 테스트 경계(seam)는 티켓 칸을 쓴다. 티켓이 없으면(작은·중간 일) `grill-me`에서 사람이 정한 확인 방법을 쓰고, 그것도 없으면 **시작하기 전에** 사람에게 확인 방법 하나를 제안해 승인받는다(확인 방법은 "무엇을"에 속한다). 승인된 확인 방법은 `done-gate` 보고에 그대로 적는다.
> - 구현 중에 "무엇을 만들지"에 대한 질문(요구가 비었거나 서로 충돌)이 생기면 추측해서 채우지 말고 멈춰 사람에게 묻는다. "어떻게 만들지"는 묻지 않고 진행한다.


Implement the work described by the user in the spec or tickets.

If the user passes a ticket reference, fetch it (and its spec, if any) from the issue tracker and state its title before starting. If the reference is ambiguous, ask.

Call the Skill tool with "tdd" where possible, at pre-agreed seams.

Run typechecking regularly, single test files regularly, and the full test suite once at the end.

Once done, commit your work to the current branch.

Then call the Skill tool with "standards-review" to review the work. Commit any fixes on top.
