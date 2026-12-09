# CLAUDE.md

> This file is auto-loaded by Claude Code at the start of each session.
> Fill the project settings before active work begins.

---

## 1. Project Settings

- **Project Name**: grooman (그루맨, grooman.kr)
- **Objective**: 대한민국 남성 그루밍 전문 커뮤니티·콘텐츠 플랫폼 (브랜드 중립성 최우선)
- **Mode**: fullstack  <!-- 모드별 권장 템플릿 세트는 50_resources/templates/_CATALOG.md 참조 — 필요한 템플릿만 로드. planning-handoff(사람 개발자 인계)는 20_guides/09 재포맷 규칙 적용 -->
- **Stack**: Next.js 14 (App Router·RSC·Server Actions) · Supabase (PostgreSQL·Auth·Storage·RLS) · Vercel (배포·Cron·Edge) · Tailwind + shadcn/ui · Tiptap v2 · Cloudinary · Claude API · TypeScript strict
- **Primary Approver**: hayden
- **Started On**: 2026-07-21  <!-- 방법론 적용일. 코드베이스는 이전부터 존재(자율빌드 스펙: 00_briefs/reference/2026-07-21_grooman-autonomous-build-spec.md) -->
- **Release Policy**: staged

---

<!-- methodology:managed:start id=operating-rules -->
## 2. Operating Rules

<!-- 이 섹션은 원칙·load-bearing 규칙만 담는다(Anthropic 권장: <200줄, 준수율↑). 절차 상세는 지침이 정본 — 복제하지 않고 포인터. METH-083 · METH-153(methodology:ADR-007 D3). -->

- Code is the source of truth for implementation; ADR for decisions code can't explain.
- `HANDOFF.md` is the only live state file (<150 lines). `TODO.md` is the active backlog (stable IDs + acceptance criteria).
- **세션·작업 종료 (의무)**: 작업 단위가 끝나면 4개 라이브 파일(`TODO.md`·`HANDOFF.md`·`.ai/checkpoint.md`·관찰 로그)을 갱신하고 `methodology.py ship -m "<conventional>"` 하나로 커밋·push 한다 — 별도 `git add`/`commit`/`push` 금지. 관찰 로그는 `methodology.py observe` CLI 로만 쓴다(`--rounds-total` 의무, 마찰은 `--friction`). 절차·크기 상한·막히는 조건: `20_guides/31` §1~2, 로그 형식: `20_guides/03` §5.
- **머지 착지**: push 후 `methodology.py land`(또는 `ship --land`). 자동 머지는 **Class A + CI green** 일 때만 — 그 밖에는 land 가 거부하고 사람을 부른다. `--no-ci-check` 기본 금지. 머지 기록 커밋·PR 을 만들지 않는다. `20_guides/31` §3.
- **스택-PR 금지·Done 은 PR 안에**: PR 은 main 직행 단일 PR 만. TODO Done 전이는 그 작업 PR 에 싣는다 — **main 의 `TODO.md` 만 사실**이다. `20_guides/31` §4.
- **운영 모드 키워드 트리거 (의무)**: 아래 키워드가 나오면 **해당 지침 본문을 먼저 로드한 뒤 착수**한다 — 조건·정지 규칙은 본문에만 있다. 경계 판정은 `20_guides/01` §5.11.
  - 실험 모드 · god 모드 · "제약 없이" · 샌드박스 · lab → **지침 28**
  - 자율주행 · 오토파일럿 · "N시간 알아서" · "밤새 돌려" · 루프 작업 → **지침 29** (권한·샌드박스가 없으면 착수하지 않는다)
  - 시간 지정 없는 자율("알아서 끝까지"·대규모 전파) → **지침 07** (팬아웃은 08)
- **외부 게이트 = Blocked 강제 (의무)**: 사람·외부만 풀 수 있는 대기 항목(승인·결제·자격증명·타인 응답)은 TODO `## Blocked` 로 옮기고 HANDOFF Blockers 와 일치시킨다 — Ready 체크박스·notes 에 숨기지 않는다. 등록 전 같은 건이 이미 있는지 grep. 새 TODO ID 는 `methodology.py reserve`. `20_guides/31` §5.
- **동시 세션 격리**: 같은 repo 에 다른 세션이 돌 가능성이 있으면 `origin/<기본브랜치>` 기반 **격리 워크트리에서 시작**한다. 경로 지정 `git add` 는 안전장치가 아니다. `20_guides/30`.
- **부팅 시작 (의무)**: 세션 시작 시 *먼저* `python3 60_tools/methodology.py boot` — 출력이 나열한 브리프 본문을 전부 읽고(`00_briefs/standing/` SOP 먼저, 옛 브리프가 충돌하면 사용자 확인) dashboard URL 을 첫 보고에 넣는다. 작업 질문에 곧바로 뛰어들지 않는다. 기본 로드는 `CLAUDE.md` + `HANDOFF.md`, 나머지는 필요 시.
- **문서 작업물 띄우기 (의무)**: 기획서, 명세, 보고서, ADR 처럼 사람이 읽을 문서를 쓰거나 고쳤으면 보고나 승인 요청 전에 그 파일을 사용자 화면에 먼저 띄운다(쓰는 도구의 파일 열기나 파일 보내기 기능). 고친 문서는 바뀐 위치를 함께 알린다. 띄울 수 없는 환경이면 클릭할 수 있는 경로를 답변 맨 위에 적고 띄우지 못했다고 밝힌다. 경로만 적고 승인을 묻지 않는다.
- **요청 시 절차**: 반복 작업 «기억해줘» → `00_briefs/standing/SOP_*` · 브리프를 던지면 유형별 폴더 분류 (`00_briefs/_README.md`) · «방법론에 반영해줘» → `methodology.py capsule` 후 커밋·push (`50_resources/meth_outbox/_README.md`).
- 컨텍스트 요약이 예고되면 *요약 전에* `.ai/checkpoint.md` 부터 갱신한다(`20_guides/06`).
- 식별자·버전 규칙은 `20_guides/02_식별자_및_버전_관리_규칙.md` 준수 후 새 ID 생성.
- `40_dev/snapshots/`는 날짜 산출물 — 라이브 아님. 사람 승인은 머지된 PR 또는 링크된 ADR·이슈로만 성립.
- Do not keep sprint summaries, deliverable tables, or open-issue lists in this file.

---

## 3. Change Class Triggers

### Class A

- Default class.
- Applies to normal feature work, UI copy/style changes, internal refactors, and bug fixes that do not change schema, auth, or external contracts.
- Gate: merged PR.

### Class B

Automatic `Class B` triggers:

- DB migration or schema change
- New external API or changed integration contract
- Authentication or authorization change
- Destructive data change
- Background job, scheduler, or queue introduction

Required evidence in the PR:

- decision rationale
- impact scope
- rollback plan
- data/auth/external-contract risk

### Class C

Automatic `Class C` candidates:

- pricing or billing policy
- legal, compliance, or policy change
- brand or public messaging change
- public release or launch decision
- scope commitment made to outside stakeholders

Process:

- pause implementation
- create or update an ADR or linked issue discussion
- wait for explicit human approval evidence
- implement only after that approval exists

Additional rule:

- AI may escalate work upward from `A` to `B/C`.
- AI must not silently downgrade an automatic `B/C` trigger.

---

## 4. File Roles

| File | Contains | Must NOT contain |
|------|----------|-----------------|
| `CLAUDE.md` | Project settings, change-class rules, workflow rules, file-role definitions, code/test conventions | Current sprint summaries, deliverable version tables, open-issue inventories, evolving implementation status |
| `AGENTS.md` | Codex-facing mirror of `CLAUDE.md` | Same restrictions as `CLAUDE.md` |
| `HANDOFF.md` | **누적 상태 보드**(대시보드 파싱): current focus, open issues/decisions, active links, recent changes(terse 1-line board) | Session narrative — 방금 한 것·step-by-step 다음 행동·막힌 것(→ `.ai/checkpoint.md`); long history, sprint archives, essays, duplicated ADR |
| `.ai/checkpoint.md` | **세션 서사 바통**(콜드스타트 인계·컴팩션 생존 앵커). **세션별 절 `## YYYY-MM-DD · <slug>` 을 맨 위에 추가, 최근 3절 유지**(오래된 절은 `rotate --checkpoint`, methodology:ADR-006): 방금 한 것(이번 세션)·다음 구체 행동·막힌 것·환경 | 누적 상태 — open-issue/decision 표·링크·running history(→ `HANDOFF.md`) |
| `TODO.md` | Active backlog items with stable IDs, mode, change class, owner, acceptance criteria | Full completion archives — move historical detail to git, PRs, or dated snapshots |
| `40_dev/adr/` | Durable decisions that code cannot explain | Implementation detail that belongs in code |
| `40_dev/snapshots/` | Dated outputs, reviews, plans, runbooks | Live operating state — never promote a snapshot to a live document |
| Output channel (`30_planning/*` 기획서, 서비스/랜딩 페이지, 앱 UI, 브랜드 카피 — 맥락 없는 외부 독자와 공유되는 배포물) | 독자가 알아야 할 순수·무시간적 내용 | 작업 메타 — 워크플로우 기제·결정 서사·편집 라벨 (메시지 채널로 라우팅; `20_guides/05_산출물_채널_분리_규칙.md`) |

---

## 5. Human Approval Gates

Phase gates require explicit human instruction before the AI proceeds to the next phase.

Rules:
- AI does not cross a phase gate without a human review and an explicit next instruction.
- A phase gate is only passed when the human provides a named trigger phrase or links durable approval evidence (merged PR, ADR, or issue).
- AI may surface a gate recommendation ("ready for Phase N review") but must not self-advance.

Typical gate points:

| Gate | When | What the human provides |
|------|------|-------------------------|
| Research → Planning | After research deliverable | Instruction to begin planning document |
| Planning → Dev Spec | After planning review | Instruction to write development spec |
| Dev Spec → Build | After spec review | Instruction to start implementation |
| Build → Feedback | After build review | Instruction to begin feedback/hardening pass |
| Feedback → Next Sprint | After feedback integration | Instruction to update spec and start next sprint |
| Final | Work declared complete | Explicit completion declaration |

> Customize gate labels and trigger phrases for your project in `HANDOFF.md` or a project-specific ADR. Keep this section as the structural rule only.

---

## 6. Workflow

### Fullstack

1. Human adds or confirms a backlog item in `TODO.md`.
2. AI reads `CLAUDE.md` and `HANDOFF.md`.
3. AI loads only the relevant TODO, code, tests, and ADRs.
4. AI determines the change class.
5. AI implements the change, updates `HANDOFF.md` and `TODO.md` in the same PR, and opens it.
6. Human reviews and merges.
7. AI confirms the merge reached `main` (`land` / `maincheck`) — no follow-up record commit.

### Planning-Only

1. Human adds or confirms a planning item in `TODO.md`.
2. AI reads `CLAUDE.md` and `HANDOFF.md`.
3. AI performs research and writes a dated snapshot under `40_dev/snapshots/`.
4. AI updates `HANDOFF.md` and `TODO.md` in the same PR; human reviews through that PR or an issue thread.

Restrictions:

- no direct push to `main` (예외 없음 — methodology:ADR-007)
- no approval claims without linked evidence
- no snapshot may be treated as a live operating document

---

## 7. Code And Review Rules

> fullstack/dev 트랙은 아래 규칙을 *린트 가드레일로 fail-closed 강제*한다 — 메커니즘·레이어 의존성 규칙·god파일 분할 패턴은 `20_guides/19_클린아키텍처_클린코드_개발규칙.md` 참조.

### Naming

- files: plural nouns where appropriate (`users.ts`, `orders.ts`)
- banned suffixes: `Manager`, `Helper`, `Util`, `Thing`
- components/classes: PascalCase
- functions/variables: camelCase
- constants/env vars: UPPER_SNAKE_CASE
- types: PascalCase, no `I` prefix

### Structural Rules

- split functions that exceed 50 lines
- avoid nesting deeper than 3 levels
- no `any`; use `unknown` plus type guards
- no production `console.log`
- update barrel exports intentionally, not blindly

### Testing And Errors

- business logic changes require tests
- start from tests by default; if you cannot write tests first, explain why in the PR
- lint and type checks must pass before review
- do not swallow errors; normalize boundary errors intentionally
- auth, data, and external API changes must call out risk explicitly in the PR

### Decision Records

- architecture and product decisions go to `40_dev/adr/`
- use ADRs only when code cannot explain the reason

### Commit Types

- `feat`, `fix`, `refactor`, `docs`, `test`, `chore`

<!-- methodology:managed:end -->
