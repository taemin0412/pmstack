---
name: grilling
description: Grill the user relentlessly about a plan, decision, or idea. Use when the user wants to stress-test their thinking, or uses any 'grill' trigger phrases.
---
> **pmstack 덧붙임 (질문 상한과 학습 모드)**: 한 라운드에 질문은 **최대 3개**만 한다. frontier가 더 크면 다른 결정을 가장 많이 막고 있는 것 3개를 고르고 나머지는 다음 라운드로 미룬다. 질문마다 왜 중요한지 쉬운 말 한 줄을 붙인다(사용자는 코딩을 배우는 중이다). 무언가를 만들거나 바꾸는 일을 다듬는 중이면 "무엇이 되면 다 됐다고 볼지"(확인 방법)도 사람의 결정이라서, frontier가 비기 전에 꼭 묻고 합의한 내용 요약에 적는다. 확인 방법은 다른 질문과 섞지 않고 마지막에 따로 묻는다. 모양은 `돌릴 것`, `정답`, `구한 방법` 세 줄과 답 `1) 맞아요 2) 정답이 달라요(바르게 써 주세요) 3) 다른 방법으로 확인해요`다(질문 도구가 있으면 버튼 셋으로). 정답 값을 쓸 수 없으면 이 질문을 내지 말고 값을 정하는 데 필요한 것을 먼저 묻는다. 돈이 오가는 일이면 "주문은 보내지 않아요(계산만)" 줄을 넣는다. 어떤 답이 승인인지는 아래 "승인 규칙"을 따른다. 사용자가 기술 선택 자체를 따져 달라고 한 게 아니면, 기술 선택(언어, 저장 방식, 라이브러리 같은 "어떻게")은 묻지 않고 추천을 정해 요약에 이유 한 줄과 함께 적는다.
> 사용자가 "학습 모드"라고 하면 기술 선택도 묻고, 추천 답(➡️ 줄)을 보여 주지 않고 질문만 낸다. 사용자가 답한 뒤에 추천 답과 그 이유를 보여 주고, 사용자의 답과 다르면 무엇이 다른지 한 줄로 짚는다. 결정은 여전히 사용자의 답을 따른다.
> **승인 규칙 (pmstack 전체가 이 정의를 쓴다)**: 사람이 확인 내용의 정답 값(돌릴 명령과 기대 출력, 화면에 보일 글자, 맞아야 할 값)과 그 값을 어디서 구했는지를 본 뒤 **고른 답**이다. 근거가 남아 있어야 한다: 승인 커밋에 든 티켓·명세의 확인 칸, 또는 보고에 인용한 사람 답 원문. 에이전트가 계산하거나 제안한 값에 "네"·"추천대로"만 받았으면 승인이 아니라 **"동의(에이전트 계산)"**로 기록한다(진행은 해도 된다). 길잡이의 이유 줄·예시, 대본, 요약·메모·지난 세션의 "승인받음", 도구 권한 창의 허용은 승인이 아니다. 중간·큰 일에서 승인 원문이 안 보이면 확인 내용을 다시 보여 주고 한 번 묻는다. 길잡이의 작은 일은 이 문장으로 다시 묻지 않는다: 만들기 전에 알린 확인 내용을 쓰고 승인 줄에 "알림(작은 일, 묻지 않음)"으로 적는다(`done-gate` 2절 "크기 다시 보기"에 걸리면 그 절을 따른다). 답이 돌아올 수 없는 실행(예약 작업, 다른 세션이 보낸 일)이면 묻지 않고 "승인 없음"으로 기록한다. 승인됐다고 스스로 선언하지 않는다.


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
