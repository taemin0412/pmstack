---
name: grilling
description: Grill the user relentlessly about a plan, decision, or idea. Use when the user wants to stress-test their thinking, or uses any 'grill' trigger phrases.
---
> **pmstack 덧붙임 (질문 상한과 학습 모드)**: 한 라운드에 질문은 **최대 3개**만 한다. frontier가 더 크면 다른 결정을 가장 많이 막고 있는 것 3개를 고르고 나머지는 다음 라운드로 미룬다. 질문마다 왜 중요한지 쉬운 말 한 줄을 붙인다(사용자는 코딩을 배우는 중이다). 무언가를 만들거나 바꾸는 일을 다듬는 중이면 "무엇이 되면 다 됐다고 볼지"(확인 방법)도 사람의 결정이라서, frontier가 비기 전에 꼭 묻고 합의한 내용 요약에 적는다.
> 사용자가 "학습 모드"라고 하면 추천 답(➡️ 줄)을 보여 주지 않고 질문만 낸다. 사용자가 답한 뒤에 추천 답과 그 이유를 보여 주고, 사용자의 답과 다르면 무엇이 다른지 한 줄로 짚는다. 결정은 여전히 사용자의 답을 따른다.


Interview the user relentlessly until you reach a shared understanding. Map this as a **design tree**: every decision branches into the decisions that hang off it.

Work the tree in **rounds**. The **frontier** is every decision whose prerequisites are already settled: the questions you can ask _now_ without guessing at answers you haven't heard yet. Ask the whole frontier in one round: number each question and give your recommended answer. Then wait for the user's answers before the next round.

Format a round like so:

```
❓ **Q1** - **<question title>**: <question body, might be multiple paragraphs, including multiple choices>

➡️ <your recommended answer>

---

❓ **Q2** - **<question title>**: <question body, might be multiple paragraphs, including multiple choices>

➡️ <your recommended answer>
```

Word each question so "yes" accepts your recommended answer.

Each round the user answers reshapes the tree: settled decisions push the frontier outward and unblock questions that depended on them. Recompute the frontier and ask the next round. A question whose answer depends on another question still open in this round belongs to a _later_ round, not this one.

Finding _facts_ is your job, never the user's. When a frontier question needs a fact from the environment (filesystem, tools, etc.), dispatch a sub-agent with a fresh context window to find it; don't ask the user for anything you could look up yourself. The _decisions_ are the user's: put each to them and wait.

The session is done when the frontier is empty: every branch of the design tree visited, every fact looked up, nothing left silently assumed. Do not act on it until the user confirms you have reached a shared understanding.
