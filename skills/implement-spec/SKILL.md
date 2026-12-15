---
name: implement-spec
description: "Implement the result of /to-spec and /to-tickets in code."
disable-model-invocation: true
---
> **pmstack 덧붙임 (완료 관문)**: 아래 흐름에 이것을 더한다.
> - 이 플러그인의 스킬은 `pmstack:` 접두어를 붙여야 Skill 도구로 불린다. 아래 본문의 `tdd`는 `pmstack:tdd`, `standards-review`는 `pmstack:standards-review`, `done-gate`는 `pmstack:done-gate`로 부른다. 접두어 없이 부르면 실패한다.
> - implementer 서브에이전트에게는 아래 `prompt.py`가 만든 지시문을 준다(서브에이전트라는 것, 시작 커밋, 사람에게 묻지 않는다는 것이 들어 있다).
> - implementer는 통합 브랜치 끝을 자기 브랜치에 merge한 **뒤**, 보고하기 **전에** Skill 도구로 `pmstack:done-gate`를 부르고 판정과 증거를 보고에 넣는다. BLOCKED면 이유·명령·출력 핵심·(있으면) 사람에게 물을 질문까지 보고한다.
> - 부모는 BLOCKED 보고를 받으면 그 내용을 원래 티켓에 `## BLOCKED` 절로 적고, 그 티켓을 합치지 않으며 **다시 띄우지 않는다**. 그 티켓에 막힌 티켓도 시작하지 않는다. 이 티켓들은 "남은 일"로 보고 나머지 frontier를 계속한다.
> - BLOCKED가 아닌 티켓이 모두 끝나면 아래 7단계로 간다. 통합 관문(`done-gate`)은 **합친 티켓들의 확인 방법**(로컬 티켓이면 명세의 smoke 조합 포함)만 함께 돌리고, 리뷰 수정을 합친 뒤 한 번 더 돌린다. 통합 관문이 BLOCKED면 8단계로 가지 않고 사람에게 보고한다.
> - 8단계에서 BLOCKED 티켓과 그것에 막힌 티켓은 닫지 않고, 마지막 보고에 "사람이 볼 일"로 따로 적는다.
>
> **로컬 티켓이면 도구를 쓴다.** pmstack 도구 `scripts/tickets.py`(이 스킬 폴더 기준 `../../scripts/tickets.py`, `python -I -X utf8`로 실행)로 그래프를 다룬다. 말로 세지 않는다.
> - 1단계에서 `<기능 폴더> check`를 돌린다. 오류(위험 명령이 든 check 블록 포함)가 있으면 시작하지 않고 사람에게 알린다. 이때 통합 브랜치 끝 커밋을 **승인 커밋**으로 적어 둔다(티켓과 명세의 확인 방법을 사람이 승인한 때). 아래 관문 명령에 모두 `--base <승인 커밋>`을 붙인다. 사람이 확인 방법을 바꾸라고 승인하면(BLOCKED 답변 등) 그 변경만 통합 브랜치에 커밋하고, 그 커밋을 새 승인 커밋으로 쓴다.
> - frontier는 `frontier`로 구한다(BLOCKED와 그 뒤에 막힌 티켓도 여기서 나온다). 띄우기 전에 `overlap`으로 같은 파일 짝을 보고, 있으면 merger가 충돌을 풀 것을 각오한다.
> - 상태는 이렇게 바꾼다: implementer를 띄우기 **전에** `set-status <NN> claimed`, merger가 통합 브랜치에 합친 뒤 `merged`(이것이 뒤 티켓을 풀어 frontier를 넓힌다), 8단계에서 닫을 때 `done`. claimed·merged·done으로 바꾸면 **그 티켓 파일만 바로 통합 브랜치에 커밋**한다(`git commit -m "<NN> <상태>" -- <티켓 파일>`). 커밋하지 않고 두면 implementer가 같은 파일의 체크 표시를 고친 브랜치를 합칠 때 git이 거부한다. claimed 커밋 뒤의 통합 브랜치 끝을 implementer의 기준 커밋으로 준다.
> - BLOCKED 기록을 붙일 때는 `set-status <NN> blocked`도 하되, 기록과 함께 커밋하지 않고 작업 트리에 남긴다(`done-gate` 4절). 이 기록은 작업 트리에만 있으니 통합 브랜치 폴더에서 `git reset --hard`, `git checkout -- .`, `git stash`, `git clean`을 쓰지 않는다. `## BLOCKED` 절이 있는 티켓은 도구가 다른 상태로 바꾸지 않는다.
> - 관문 명령은 `scripts/gate.py`(같은 폴더)로 돌린다. implementer는 자기 worktree 안에서 done-gate로 `gate.py <기능 폴더> --tickets <NN> --no-smoke --cwd . --base <승인 커밋>`(기능 폴더도 worktree 안의 경로), 부모의 통합 관문은 `gate.py <기능 폴더> --tickets <지금까지 합친 번호 전부> --base <승인 커밋>`(그 티켓들의 check 전부 + 명세의 smoke 조합). 번호를 부모가 직접 넘겨야 누가 상태 줄을 되돌려도 빠지지 않는다. `--base`가 잡는 것은 check·smoke **줄**이 바뀌었거나 티켓 파일이 없어진 경우다. check가 부르는 확인 도구·기대 파일(`check_case.py`, `examples/*.expected.txt` 같은 것)의 변경은 잡지 못하므로, merger에게 합치기 전에 `git diff --stat <통합 브랜치>...<implementer 브랜치> -- <그 파일들>`(점 세 개: implementer 몫만)을 보게 하고, 바뀌었으면 합치지 말고 BLOCKED로 사람에게 넘긴다. 판정·종료 코드(통과 0 / 실패 1 / BLOCKED 2)와 출력 핵심 줄을 done-gate 증거로 인용한다. BLOCKED(위험 명령, BLOCKED 티켓, check 없음, 합친 티켓 없음, 양식 오류, 확인 방법이 승인 때와 다름)는 고치지 말고 사람에게 넘긴다. 도구가 위험 명령을 막는 것은 안전띠일 뿐이니, 넣기 전 대조를 건너뛰지 않는다.
> - **사람은 앞과 끝에서만(pstack 방식: 하고 나서 보여 준다).** 방향은 티켓 승인 때 미리보기로 정했으니 실행 중에는 "계속할까요?"를 묻지 않는다. 티켓을 합칠 때마다 진행을 한 줄로 알리고(질문 아님) 계속한다. 결정은 `show-me-your-work` 스킬의 TSV 형식으로 저장소 옆 `<이름>.wt/<기능>-trail.tsv`에 남긴다(claim, merge, BLOCKED, 빨간 확인 걸림, fix/close 선택, restart마다 한 줄. `evidence` 칸에는 커밋·파일 경로).
>   - **그 티켓만 멈추고 나머지는 계속:** implementer·merger의 BLOCKED 보고, 빨간 확인 걸림. 티켓 끝 `## BLOCKED` 절과 `set-status <NN> blocked`(커밋 안 함)로 기록하고, 마지막 보고의 "사람이 볼 일"에 넣는다.
>   - **전체를 멈추고 바로 사람에게 보고:** 통합 관문(리뷰 수정 뒤 관문 포함)이 통과가 아님, `next.py`·`gate.py`·`prompt.py` 종료 2, 사람이 멈추라고 함.
>   - **사람 단계(되돌릴 수 없는 일):** 티켓의 ```` ```human ```` 단계는 에이전트가 하지 않는다. implementer·merger·리뷰 앞 관문은 `--no-human`으로 이 단계를 '사람 차례'로만 보이고, `next.py`가 모두 합친 뒤 "사람이 볼 일"에 단계마다 할 일과 기록 명령(`tickets.py human-done`)을 낸다. 사람이 기록해 커밋할 때까지 close는 나오지 않는다(리뷰·fix는 그동안 계속). 사람에게 그 단계를 바로 알리고, 사람이 채팅으로 끝냈다고 하면 그 말 그대로 `--from-chat`에 넣어 기록한다. 사람이 한 말 없이 기록하지 않는다. 기록은 티켓이 merged·done이 된 뒤 통합 브랜치 폴더에서만 된다(worktree에서는 도구가 거부). 티켓·리뷰 수정 브랜치가 `## 사람이 한 일` 기록을 더하거나 바꿨으면 `next.py`가 합치지 않는다(티켓은 block, 리뷰 수정은 사람에게).
>   - **선택형 중간 멈춤:** 사람이 처음에 "중간에 보여 줘"·"with checkpoint"라고 했을 때만, 처음으로 set-merged를 커밋한 뒤 결정용 요약(실제 출력, 바뀐 파일, 남은 티켓)을 보여 주고 답을 기다린다. 기다리는 동안 `next.py`를 `--hold`로 돌린다(새 서브에이전트를 띄우거나 상태를 넘기는 할 일 — claim·start·restart·relaunch·verify·catch-up·rework·merge·리뷰·fix·merge-review·close·끝 보고 — 이 빠지고 "미룸"으로만 보인다. set-merged·restore-verdict·cleanup 같은 장부 정리는 그대로 나온다). 돌고 있는 implementer는 끝나게 두고 보고만 받아 둔다.
>   - **사람이 중간에 방향에 반대하면:** 새 claim·start·merge를 멈추고, 사람이 다시 승인할 때까지 `next.py`를 `--hold`로 돌린다. 돌고 있거나 끝났지만 아직 안 합친 티켓은 끝에 `## BLOCKED` 절(이유: 사람이 방향에 반대, 그 말)을 붙이고 `set-status <NN> blocked`(커밋 안 함)를 한다. `to-tickets`는 사람만 부를 수 있으니(Skill 도구·서브에이전트로 못 부름) 사람에게 `/pmstack:to-tickets <기능 폴더> 티켓 <NN>을 고치기: <사람의 말>`을 입력해 달라고 한다. 그 승인 단계에서 티켓과 확인 방법·기대 출력을 고치고, 빨간 확인·증인 검사에는 `--reapprove <NN>`을 붙인다(BLOCKED 티켓은 기본으로 건너뛴다). 사람이 승인하면 고친 티켓(BLOCKED 절은 지우고 Status는 claimed로)·명세·기대 파일을 한 커밋으로 남긴다. 이 커밋이 새 승인 커밋이니 그 뒤로 `next.py`·`gate.py`·`prompt.py`의 `--base`를 이 커밋으로 바꾸고 `--hold`를 떼고, `--origin`은 1단계 값 그대로 둔다. `next.py`는 이 커밋보다 먼저 갈라졌고 그 뒤 티켓이나 그 확인 파일이 바뀐 브랜치에 `restart`를 낸다(옛 구현은 합치지 않고 이름을 바꿔 증거로 남김, 바뀌지 않은 다른 티켓은 그대로 합침). 리뷰 기준점과 끝 요약은 그 시작점부터 잡아 먼저 합친 티켓도 빠지지 않는다(`--origin`을 빼면 도구가 티켓 브랜치가 처음 갈라진 곳을 찾아 쓰고 어느 브랜치 때문인지 보인다). 이미 합친 것은 되돌리지 않고 고칠 티켓을 새로 만든다.
>   - 끝나면 `next.py`의 `report` 할 일대로 결정용 요약을 보고한다(질문 아님).
> - **순서는 `scripts/next.py`(같은 폴더)가 정한다.** 통합 브랜치 폴더에서 `next.py <기능 폴더> --base <승인 커밋> --branch <통합 브랜치> --origin <1단계의 승인 커밋>`을 돌리면(`--origin`은 실행 내내 1단계 값 그대로: 리뷰·끝 요약의 시작점이라 승인 커밋이 중간에 바뀌거나 지난 실행의 브랜치가 남아 있어도 이번 실행만 본다) 지금 할 일(claim, start, restart, relaunch, verify, catch-up, rework, block, merge, set-merged, restore-verdict, review, fix, merge-review, close, cleanup, commit-status, report)과 그 명령이 나온다. claim 명령 맨 앞의 빨간 확인(`gate.py --red --tickets <번호>`)이 종료 1이면 `빨강`·`면제`·`검수만`이 아닌 티켓(초록·막음·확인 없음)은 claim 명령에서 빼고, 그 티켓 끝에 `## BLOCKED` 절(빨간 확인 결과, 질문)을 붙여 `set-status <NN> blocked`를 한 뒤(커밋하지 않음) 나머지를 계속하고, 마지막 보고의 "사람이 볼 일"로 묻는다(초록은 확인이 바뀔 동작을 못 잡거나, 옛 동작을 고정해 요구와 부딪히거나, 다른 티켓이 이미 그 일을 했다는 뜻). 리뷰 보고를 저장하면 fix(고칠 지적이 있을 때)와 close(없을 때) 두 길이 나오니 하나만 고른다. merger 지시문 파일이 있으면 띄운 것으로 보고 기다리니, 지시문은 띄우기 직전에 만든다. 이미 합친 검수 티켓의 파일을 다른 브랜치가 고치면 합치기 전에 그 브랜치 끝에서 다시 검수한다(판정 `<기능>-<X>.verdict.next.<src>.tsv`, 지시문 `<기능>-<X>.verifier.next.<src>.md`, `<src>`는 `ticket/<기능>-02`면 `02`, `review/<기능>-fix-01-02`면 `fix-01-02`). 그 브랜치가 통합 브랜치 끝을 아직 포함하지 않으면 먼저 `catch-up`이 나온다(표시 파일 `<기능>-<src>.catch-up`을 남기고 그 worktree에서 통합 브랜치 끝을 `--no-ff`로 합친다. 충돌이 나면 `merge --abort` 뒤 그 implementer·fixer를 `--resume`으로 다시 띄워 합치게 한다). 합칠 때 원래 판정은 `.verdict.prev.tsv`로 백업되고, 티켓 브랜치의 merger가 BLOCKED되거나 브랜치가 restart되면 `restore-verdict`가 백업을 되돌린다(리뷰 수정 merger가 BLOCKED되면 리뷰 브랜치가 남아 있어 되돌리지 않는다: 사람에게 알리고, 사람이 그 브랜치를 지우면 되돌리기가 나온다)(장부 정리라 `--hold` 중에도 나온다). 도구는 아무것도 바꾸지 않는다. 명령을 돌리고 서브에이전트를 띄운 뒤, 보고가 오거나 커밋할 때마다 다시 돌린다. "기다리는 것"만 있으면 보고를 기다리고, "사람이 볼 일"(BLOCKED, 그것에 막힌 티켓)은 마지막 보고에 넣는다. 이름 규칙(`ticket/<기능>-<NN>`, `review/<기능>-fix-<합친 번호들>`, worktree·지시문·리뷰 보고는 저장소 옆 `<이름>.wt/`)을 따르고, 손으로 합칠 때도 `--no-ff`로 합쳐야 상태를 읽을 수 있다. 명령은 저장소 맨 위 폴더에서 돌린다. **세션이 끊긴 뒤 이어받을 때**(새 세션, 압축 뒤 서브에이전트 알림이 없음, 지시문을 만든 지 오래인데 커밋이 없음)는 그 세션에서 띄운 서브에이전트가 아직 돌고 있지 않은지 확인한 뒤 `--resume`을 붙인다: 기다림 대신 다시 띄우는 할 일이 나온다(멈춘 implementer·fixer는 `relaunch`로 같은 worktree에서 reset 없이 이어 하는 지시문, 검수자는 `verify`, merger는 `merge`·`merge-review`로 다시, 합치다 멈춘 merger는 `git merge --abort` 뒤 다시). 돌고 있는 서브에이전트가 있으면 붙이지 않고, 다시 띄운 뒤에는 `--resume` 없이 돌린다(붙이면 방금 띄운 것을 또 띄운다). `--hold` 중에는 relaunch도 미뤄진다. implementer 보고가 '통과'인데 체크 표시가 없으면 `--done <NN>`을 붙인다(그 뒤 merger·검수자 지시문을 만들면 도구가 기억하니, 계속 붙이지 않아도 된다). BLOCKED 티켓의 worktree는 도구가 지우라고 하지 않는다(사람이 원인을 본 뒤 지운다. 사람이 고쳐 다시 승인한 뒤 `restart`가 내는 정리는 그 뒤라서 따른다). BLOCKED를 풀거나 승인 커밋이 바뀌어 브랜치가 낡으면 `restart`가 옛 브랜치 이름을 바꿔 증거로 남기고 새로 시작하게 한다. 서브에이전트 보고를 대조할 때 `git diff --stat`에 보고에 없는 파일이나 `__pycache__`·`*.pyc` 같은 산출물이 있으면 합치지 않고 그 브랜치에서 추적을 빼게 한다. 7단계 리뷰 서브에이전트에게는 읽기만 시키고, 통합 브랜치 폴더에서 `git stash`·`reset`·`checkout`·`clean`·`commit`을 하지 말라고(실험은 저장소 밖 복사본에서) 적는다. 종료 2면 그 이유를 사람에게 알린다.
> - **서브에이전트 지시문은 `scripts/prompt.py`(같은 폴더)로 만들고, 출력을 고치지 않고 그대로 넘긴다.** 위 규칙(시작 커밋 확인, check 명령, `--base`, 지킬 확인 파일 diff, merge 뒤 관문, 하지 않는 것)이 틀(`templates/`)에 들어 있다.
>   - implementer: `prompt.py implementer <기능 폴더> <NN> --base <승인 커밋> --branch <통합 브랜치>`. claimed 커밋을 한 **뒤**에 만든다(통합 브랜치 끝에 claimed가 커밋돼 있지 않거나, 막는 티켓이 아직 merged·done이 아니면 도구가 거부한다). 지시문에는 다른 열린 티켓 목록이 들어가고, implementer는 그 티켓들의 일을 미리 하지 않는다.
>   - merger: `prompt.py merger <기능 폴더> <NN> --base <승인 커밋> --branch <통합 브랜치> --source <implementer 브랜치>`. merger는 통합 브랜치 폴더에서 일하고, 합친 상태에서 이번 티켓과 이미 합친 티켓 전부의 check, 그리고 `@NN` 태그가 붙고 그 티켓들이 다 합쳐진 smoke를 돌린다(`--tagged-smoke`: 다른 티켓을 깨는 합치기를 바로 잡는다. 태그 없는 smoke 줄은 통합 관문에서만 돈다). '이미 합친 티켓'은 지시문을 만든 순간의 상태로 정해지니, merger 지시문은 **띄우기 직전에** 만든다(앞 merger가 끝나 상태를 merged로 바꾼 뒤).
>   - verifier(검수자): 티켓에 ```` ```review ```` 항목이 있으면 implementer가 끝난 뒤 합치기 **전에** `next.py`가 `verify`를 낸다. `prompt.py verifier <기능 폴더> <NN> --base <승인 커밋> --branch <통합 브랜치> --source <implementer 브랜치> --worktree <그 worktree> --out <판정 파일>` 출력을 **새** 서브에이전트(판단 몫 모델, 그 티켓의 implementer가 아님)에게 준다. 검수자는 읽기만 하고 항목마다 증거를 붙여 판정 파일(`<이름>.wt/<기능>-<NN>.verdict.tsv`)을 쓴다. 지시문을 만들 때 도구가 새 비밀값을 지시문에만 넣고 (비밀값, 검수할 커밋)을 작업 폴더 밖 열쇠(`~/.pmstack/verdict.key`)로 서명해 판정 파일 옆 `.seal`에 남기니, 관문은 이 봉인이 맞는 판정만 받는다(implementer·fixer가 스스로 쓴 판정, 옛 비밀값으로 새 커밋에 쓴 판정은 막힘. 같은 PC에서 열쇠를 일부러 찾아 읽는 에이전트까지 막지는 못한다). 그래서 검수자 지시문 파일은 검수자에게만 주고, 판정 파일을 옮길 때는 `.seal`도 함께 옮긴다(`next.py` 명령이 그렇게 함). 모두 통과면 `merge`, 실패면 `rework`(판정 파일을 `.verdict-<n>.tsv`로 옮기고 실패 항목을 넣은 implementer 지시문으로 같은 worktree에서 다시, 2번까지), 세 번째도 실패면 `block`(BLOCKED 절로 사람에게). implementer는 이런 티켓에서 관문을 `--no-review`로 돌려 검수 항목을 '검수 대기'로만 보고, merger·통합 관문은 판정 파일이 그 커밋을 통과로 판정했는지 본다. 검수는 티켓 브랜치 끝에서 한 번 하니, 합친 뒤 여러 티켓이 함께 맞는지는 7단계 리뷰(Spec 축)가 본다. 판정은 자기가 검수한 커밋까지만 덮는다: 그 뒤에 그 티켓의 고칠 파일을 바꾼 커밋이 있으면(다른 티켓이든 리뷰 수정이든) 관문이 "다시 검수"로 막는다. 그래서 합치려는 브랜치(티켓 브랜치나 fixer 브랜치)가 이미 합친 검수 티켓의 파일을 고쳤으면, `next.py`가 merger 전에 그 티켓마다 `verify`(`--source <그 브랜치>`, 판정은 `<기능>-<NN>.verdict.next.tsv`)를 다시 내고, 통과하면 merger 명령 앞에서 그 판정을 원래 자리로 옮긴다. 실패면 합치지 않는다. 티켓이면 그 티켓을 BLOCKED로, 리뷰 수정이면 `rework`(판정을 `<기능>-<NN>.verdict.fix-<합친 번호>-<n>.tsv`로 옮기고 `prompt.py fixer ... --rework <그 파일>`로 같은 fix worktree에서 실패 항목만 고침, 2번까지)를 내고, 세 번째도 실패면 사람에게. fixer 관문은 `--no-review`로 돈다. 판정 파일의 줄 모양이나 항목 글이 틀리면 고친 시도로 세지 않고 그 파일을 `.bad.tsv`로 치운 뒤 다시 검수하고, `restart`는 옛 판정 파일도 옛 브랜치 이름을 붙여 치운다.
>   - 7단계 리뷰 수정: standards-review 보고를 작업 트리 밖 파일로 저장하고 `prompt.py fixer <기능 폴더> --tickets <합친 번호 전부> --base <승인 커밋> --branch <통합 브랜치> --review <그 파일>`. 끝나면 그 브랜치도 merger로 합친다: `prompt.py merger <기능 폴더> --review-branch <fixer 브랜치> --tickets <합친 번호 전부> --base <승인 커밋> --branch <통합 브랜치>`(넘긴 번호에 지금 merged·done인 티켓을 도구가 더한다). implementer·fixer 보고 마지막 줄의 `스킬:`에 `안 부름`이나 `실패`가 있으면(검수 항목만 있는 티켓의 tdd `해당 없음`은 괜찮다) 그 단계(빨간 단계·완료 관문)를 건너뛴 것이니 증거를 다시 보거나 다시 띄운다.
>   - 종료 코드 2(없는 티켓, 숫자가 아닌 번호, BLOCKED, 막는 티켓이 안 합쳐짐, check·고칠 파일 줄 없음, 위험 명령, 따옴표 오류, claimed 미커밋)면 띄우지 않고 그 이유를 사람에게 알린다. 손으로 지시문을 쓰는 것은 원격 이슈처럼 도구를 쓸 수 없을 때뿐이다. 그때는 그 티켓의 ```` ```check ```` 명령을 넣기 전에 위험 명령 대조를 한 번 더 한다.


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
