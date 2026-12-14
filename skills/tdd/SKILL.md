---
name: tdd
description: Test-driven development. Use when the user wants to build features or fix bugs test-first, mentions "red-green-refactor", or wants integration tests.
---
> **pmstack 덧붙임 (pstack `tdd`에서 가져온 규칙)**: 테스트 경로가 분명하고 값쌀 때만 이 루프를 돈다. 테스트를 만들려면 큰 하네스, 깨지기 쉬운 목(mock), 느린 E2E, 운영 환경 상태가 필요하면 새 테스트를 억지로 만들지 말고 가장 가까운 다른 확인(실행해 보기, 기존 테스트, 로그)을 쓰고 그 이유를 말한다. 사용자가 TDD를 직접 요청했으면 이 제한보다 요청이 먼저다.

> **pmstack 덧붙임 (pstack `tdd`에서 가져온 증거 규칙)**: 끝나면 결과가 아니라 증거로 보고한다. 고치기 전에 실패한 테스트 이름과 그 실패 내용(assertion 문장이 아니라 assertion의 diff)을 인용하고, 고친 뒤 통과한 실행을 적는다. 실패를 먼저 보이지 못했으면 이유와 대신 쓴 가장 가까운 확인을 적는다. 아래에서 테스트 경계(seam)를 사람과 정하라고 하지만, 사람 없이 도는 서브에이전트라면(부모 프롬프트가 그렇게 말해 줌) 티켓의 "테스트 경계" 칸을 쓰고, 그 칸도 없으면 스스로 정해 보고에 적는다. 완료 관문(`done-gate`)은 이 스킬이 아니라 `implement`·`implement-spec`이 티켓 전체가 끝났을 때 부른다.


# Test-Driven Development

TDD is the red → green loop. This skill is the reference that makes that loop produce tests worth keeping: what a good test is, where tests go, the anti-patterns, and the rules of the loop. Every section applies on every cycle: consult them before and during the loop, not after.

When exploring the codebase, read `GLOSSARY.md` (if it exists) so test names and interface vocabulary match the project's domain language, and respect ADRs in the area you're touching.

## What a good test is

Tests verify behavior through public interfaces, not implementation details. Code can change entirely; tests shouldn't. A good test reads like a specification: "user can checkout with valid cart" tells you exactly what capability exists, and it survives refactors because it doesn't care about internal structure.

See [tests.md](tests.md) for examples and [mocking.md](mocking.md) for mocking guidelines.

## Seams: where tests go

A **seam** is the public boundary you test at: the interface where you observe behavior without reaching inside. Tests live at seams, never against internals.

**Test only at pre-agreed seams.** Before writing any test, write down the seams under test and confirm them with the user. No test is written at an unconfirmed seam. You can't test everything, so agreeing the seams up front is how testing effort lands on the critical paths and complex logic instead of every edge case.

Ask: "What's the public interface, and which seams should we test?" Give each proposed seam a one-line note on what it catches and what it misses.

When the shape of that interface is itself in question (how deep the module is, where the seam belongs, what the interface should expose), call the Skill tool with "codebase-design" for the vocabulary. It is the shared source of the module, interface, depth, seam, adapter, leverage and locality terms, and it is a reference to consult, not a session to run.

## Anti-patterns

- **Implementation-coupled**: mocks internal collaborators, tests private methods, or verifies through a side channel (querying the database instead of using the interface). The tell: the test breaks when you refactor but behavior hasn't changed.
- **Tautological**: the assertion recomputes the expected value the way the code does (`expect(add(a, b)).toBe(a + b)`, a snapshot derived by hand the same way, a constant asserted equal to itself), so it passes by construction and can never disagree with the code. Expected values must come from an independent source of truth: a known-good literal, a worked example, the spec.
- **Horizontal slicing**: writing all tests first, then all implementation. Bulk tests verify _imagined_ behavior: you test the _shape_ of things rather than user-facing behavior, the tests go insensitive to real changes, and you commit to test structure before understanding the implementation. Work in **vertical slices** instead: one test → one implementation → repeat, each test a **tracer bullet** that responds to what the last cycle taught you.

## Rules of the loop

- **Red before green.** Write the failing test first, then only enough code to pass it. Don't anticipate future tests or add speculative features.
- **One slice at a time.** One seam, one test, one minimal implementation per cycle.
- **Refactoring is not part of the loop.** It belongs to the review stage (see the `standards-review` skill), not the red → green implementation cycle.
