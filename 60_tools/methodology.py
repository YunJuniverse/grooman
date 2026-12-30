#!/usr/bin/env python3
"""methodology — CLI for distributing & updating the methodology in projects.

Commands
--------
  methodology init <path> --type fullstack|planning-only [--label NAME]
      새 프로젝트에 방법론을 주입한다.

  methodology sync [--apply] [--target <version>]
      현재 폴더(.methodology-version 보유)를 업스트림과 동기화한다.
      --apply 없이 호출하면 변경 미리보기만 출력 (드라이런).

  methodology sync-all [--apply] [--root <dir>] [--include-dormant]
      root(기본: 방법론 상위) 아래 관리 다운스트림을 전부 발견해 일괄 sync.
      --apply 시 dirty·비-main 브랜치는 안전상 skip (--include-dirty/--allow-nonmain 로 강제).

  methodology status
      적용된 버전과 업스트림 버전을 비교한다.

  methodology diff <path>
      특정 파일에서 sync가 어떤 변경을 가할지 단일 파일 diff 표시.

  methodology version
      이 메소돌로지 자신의 버전을 출력한다.

  methodology observe --slug <kebab-slug> --summary <text> [options]
      L1 AI 관찰 로그를 생성한다.

  methodology observe --validate <path>
      L1 AI 관찰 로그의 필수 필드와 경로 규칙을 검증한다.

  methodology catalog init|status|seed-pending
      Pending Lesson과 active Catalog 흐름을 관리한다.

  methodology skeleton init|build|apply
      도메인 skeleton base/lock/apply v0 흐름을 실행한다.

  methodology thinktank
      L1 관찰 로그 기반 주간 인사이트 리포트를 생성한다.
      (_inbox 수거 캡슐이 있으면 target별 교차-repo 집계 섹션 추가)

  methodology capsule --slug <s> --target <t> --summary <text> [options]
      상류행 제안 캡슐을 outbox에 생성한다 — 1제안=1캡슐=1파일 (METH-117).
      사용자 명시 요청("방법론에 반영해줘")=의무, AI 자발=근거 있을 때만.

  methodology collect [--apply] [--root <dir>] [--no-fetch]
      (상류 전용) 다운스트림 outbox 캡슐을 일괄 수거해 _inbox에 적재한다.
      수동 트리거·다운스트림 무변경·수거 상태는 상류 원장(_ledger.json).

  methodology maincheck [<sha> ...]
      커밋이 origin main에 실제 도달했는지 검증한다 (기본 HEAD).
      TODO Done 전이·배포 판정 전 필수 — 스택-PR 미도달 사고 방지 (METH-120).

  methodology rotate [--apply] [--checkpoint]
      비대해진 라이브 파일을 기계 회전한다 — TODO Done(4건 유지)·HANDOFF
      Recent Changes(5건 유지) 초과분을 40_dev/snapshots/live-archive/ 로 이관.
      wrap --strict 는 규정 2배 초과를 fail 시키며, rotate 가 탈출구다 (METH-122).

  methodology prompt-report
      프롬프팅 코칭 리포트를 재생성한다 (METH-118). wrap 이 자동 호출하므로
      보통은 직접 부를 일이 없다 — 산출: 50_resources/prompting-report.md.

Classification
--------------
  shared          — sync가 항상 덮어쓴다 (20_guides/, 50_resources/, 그래프, 대시보드)
  init_scaffolds  — init이 1회 생성, sync는 절대 안 건드린다 (30_planning/, 40_dev/)
  managed         — sync가 마커 사이만 머지한다 (CLAUDE.md, AGENTS.md)
  project_local   — 프로젝트 산출물, sync 무관 (HANDOFF/TODO/code/...)

Markers
-------
  managed 파일에서 다음 마커 쌍 사이만 sync가 갱신한다:

      <!-- methodology:managed:start id=<block-id> -->
      ...
      <!-- methodology:managed:end -->
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import date, datetime, timezone
from difflib import unified_diff
from pathlib import Path
from typing import Any, Callable

# ─── 메소돌로지 자체 버전 ───────────────────────────────────────────────────
METHODOLOGY_VERSION = "v4.0"

METHODOLOGY_ROOT = Path(__file__).resolve().parent.parent


# 구조는 v4.0 고정 (60_tools / 50_resources / 70_meta ...).
# v3.2 이하 지원 종료 — 옛 구조 저장소는 `migrations/v3.2_to_v4.0.py` 로 먼저 이관.

# ─── 매니페스트 ─────────────────────────────────────────────────────────────
MANIFEST = {
    # sync가 항상 덮어쓰는 디렉터리·파일 (재귀 복사)
    "shared_paths": [
        "00_briefs/_README.md",
        "00_briefs/standing/SOP_template.md",
        "00_briefs/standing/SOP_scraping-pace.md",  # METH-125: 전 repo 공통 수집 페이스 SOP
        "00_briefs/standing/SOP_external-sheet-edit.md",  # METH-149: repo 밖 스프레드시트 정본 편집
        "20_guides",
        "50_resources/templates",
        "50_resources/prompts",
        "50_resources/catalog/_README.md",
        "50_resources/skeletons/_README.md",
        "50_resources/ai_observations/_README.md",
        # METH-117: outbox 는 _README 만 shared — 캡슐 본체는 다운스트림 소유(절대 미러/prune 안 됨).
        # _inbox(상류 수거함)는 상류 전용 — shared/init 어디에도 넣지 않는다.
        "50_resources/meth_outbox/_README.md",
        "60_tools/methodology-graph.json",
        "60_tools/generate-dashboard.py",
        "60_tools/methodology.py",
        "60_tools/stack.json",
        "60_tools/build-guard.sh",
        "10_foundation/WHITEPAPER.md",
        "10_foundation/HOW_TO_APPLY.md",
        "10_foundation/KICKOFF_PROMPT.md",
        "10_foundation/DIAGRAM.md",
        "10_foundation/USER_GUIDE.md",
        "60_tools/commands.json",
        ".ai/schema",
        ".ai/adapters",
        "ONBOARDING.md",
        ".github/workflows/methodology-applied-ci.yml",
        ".github/workflows/methodology-auto-merge.yml",
        "open-dashboard.command",
        "_start",
        ".gitattributes",   # METH-147 판단 ②: TODO·HANDOFF merge=union
    ],
    # init이 1회 생성하는 디렉터리·파일 (sync 무시)
    "init_paths": [
        "00_briefs/standing",
        "00_briefs/meetings",
        "00_briefs/research",
        "00_briefs/reference",
        "00_briefs/ideas",
        "00_briefs/archived",
        "30_planning",
        "40_dev",
        "50_resources/catalog/_pending",
        "50_resources/catalog/archived",
        "50_resources/skeletons",
        "50_resources/ai_observations",
        "50_resources/meth_outbox",
    ],
    # init_paths 복사에서 제외할 패턴 (repo-relative path, re.match)
    # — 본 저장소가 자기 자신에 방법론을 적용해 쌓은 *실 운영 기록*
    # (domain: meta — ADR-NNN/관찰로그/스냅샷/스켈레톤/pending lesson).
    # v0 스켈레톤이 아니므로 적용 프로젝트로 새면 ADR-002(메타-방법론 격리) 위반.
    # 신규 프로젝트는 _README.md/README.md 등 안내 템플릿만 받고
    # 자신의 기록을 처음부터 직접 쌓아간다.
    "init_path_excludes": [
        r"^40_dev/adr/ADR-\d{3}-",                           # 방법론 자신의 ADR-NNN(3자리). 적용 프로젝트는 ADR-NNNN(4자리)로 새로 시작
        r"^40_dev/snapshots/(?!README\.md$)",                # README 제외 모든 실 스냅샷(insights/ 포함)
        r"^50_resources/ai_observations/(?!_README\.md$)",  # _README 제외 모든 실 관찰 로그
        r"^50_resources/skeletons/meta/",                    # 방법론 자신의 meta 도메인 스켈레톤
        r"^50_resources/catalog/_pending/P-\d{3}_",          # 방법론 자신의 pending lesson
        r"^50_resources/meth_outbox/(?!_README\.md$)",      # 캡슐 본체는 각 repo 소유 — 새 프로젝트로 안 샘
    ],
    # init이 src→dst 매핑으로 복사하는 단일 파일들 (PROJECT_NAME 치환 가능)
    "init_files": [
        # (src_in_methodology, dst_in_project, substitute)
        ("CLAUDE.md", "CLAUDE.md", True),
        ("AGENTS.md", "AGENTS.md", True),
        ("50_resources/templates/HANDOFF.md", "HANDOFF.md", True),
        ("50_resources/templates/TODO.md", "TODO.md", True),
        ("50_resources/templates/context.json", ".ai/context.json", True),
        ("50_resources/templates/checkpoint.md", ".ai/checkpoint.md", True),
    ],
    # sync가 마커 사이만 머지하는 파일
    "managed_files": [
        "CLAUDE.md",
        "AGENTS.md",
    ],
    # 절대로 외부 프로젝트에 주입되면 안 되는 경로 (메타-방법론 등)
    # MANIFEST는 whitelist 방식이라 1차 안전 — excluded_paths는 2차 안전망.
    # init/sync 시작 시 검증되며, shared_paths/init_paths/init_files와 겹치면 즉시 fail.
    "excluded_paths": [
        "70_meta",
    ],
}

MARKER_RE = re.compile(
    r"<!--\s*methodology:managed:start\s+id=([\w\-]+)\s*-->(.*?)<!--\s*methodology:managed:end\s*-->",
    re.DOTALL,
)

VERSION_FILE_NAME = ".methodology-version"
META_ROOT = Path("70_meta")
OBSERVATION_DIR = Path("50_resources/ai_observations")  # default (v4.0). 실제 사용은 _observation_dir(target).


def _observation_dir(target: Path) -> Path:
    """관찰 로그 디렉터리 (v4.0 고정)."""
    return target / "50_resources" / "ai_observations"
CATALOG_DIR = Path("50_resources/catalog")
SKELETONS_DIR = Path("50_resources/skeletons")
INSIGHTS_DIR = Path("40_dev/snapshots/insights")
OBSERVATION_TASK_TYPES = {"bootstrap", "feature", "bugfix", "refactor", "research", "docs"}
SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
OBSERVATION_FILE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}_[a-z0-9]+(?:-[a-z0-9]+)*\.md$")

# METH-118 프롬프팅 코칭 루프 — 상시 기록(wrap)·자동 갱신 리포트
PROMPTING_VAGUE_MAX = 200  # 발췌 상한 — 원문 전체 저장 금지(볼륨·sensitive 반경)
PROMPT_REPORT_PATH = Path("50_resources/prompting-report.md")

# METH-117 역방향 루프 — 캡슐 outbox(다운스트림 발신) / _inbox(상류 수거함)
OUTBOX_DIR = Path("50_resources/meth_outbox")
INBOX_DIR = Path("50_resources/meth_inbox")
CAPSULE_TYPES = {"guide-update", "friction-escalation", "pattern", "tool-change"}
CAPSULE_FILE_RE = OBSERVATION_FILE_RE  # 동일 명명: YYYY-MM-DD_<slug>.md
CAPSULE_BODY_MAX_LINES = 120  # 포인터+요약 원칙 — 원문 덤프 차단


# ─── 유틸 ───────────────────────────────────────────────────────────────────


def info(msg: str) -> None:
    print(f"\033[36m[info]\033[0m {msg}")


def ok(msg: str) -> None:
    print(f"\033[32m[ok]\033[0m {msg}")


def warn(msg: str) -> None:
    print(f"\033[33m[warn]\033[0m {msg}")


def err(msg: str) -> None:
    print(f"\033[31m[err]\033[0m {msg}", file=sys.stderr)


def read_text(p: Path) -> str:
    return p.read_text(encoding="utf-8")


def write_text(p: Path, content: str) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")


def utc_stamp() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def utc_date() -> str:
    return datetime.now(timezone.utc).date().isoformat()


def host_os_label() -> str:
    try:
        system = subprocess.check_output(["uname", "-s"], text=True).strip().lower()
        release = subprocess.check_output(["uname", "-r"], text=True).strip()
        return f"{system}-{release}"
    except Exception:
        return "unknown"


def upstream_commit() -> str:
    try:
        return subprocess.check_output(
            ["git", "-C", str(METHODOLOGY_ROOT), "rev-parse", "--short", "HEAD"],
            text=True,
        ).strip()
    except Exception:
        return "unknown"


def substitute(content: str, label: str, mode: str | None, today: str) -> str:
    out = content.replace("[PROJECT_NAME]", label)
    if mode:
        out = out.replace("[fullstack / planning-only]", mode)
        out = out.replace("[PROJECT_MODE]", mode)
    out = out.replace("[YYYY-MM-DD]", today)
    return out


# ─── 마커 머지 ──────────────────────────────────────────────────────────────


def parse_managed_blocks(text: str) -> dict[str, str]:
    return {m.group(1): m.group(0) for m in MARKER_RE.finditer(text)}


def merge_managed(source_text: str, target_text: str) -> tuple[str, dict]:
    """target의 마커 블록을 source의 같은 id 블록으로 교체.

    반환: (새 target_text, 통계 dict)
    """
    src_blocks = parse_managed_blocks(source_text)
    tgt_blocks = parse_managed_blocks(target_text)

    replaced = 0
    untouched = 0
    deprecated = []  # target에는 있지만 source에 없는 id

    def _sub(m: re.Match) -> str:
        nonlocal replaced, untouched
        block_id = m.group(1)
        if block_id in src_blocks:
            new_block = src_blocks[block_id]
            if new_block.strip() == m.group(0).strip():
                untouched += 1
            else:
                replaced += 1
            return new_block
        deprecated.append(block_id)
        return m.group(0)

    new_text = MARKER_RE.sub(_sub, target_text)

    # source에는 있지만 target에 없는 id → 끝에 추가
    new_in_source = [bid for bid in src_blocks if bid not in tgt_blocks]
    if new_in_source:
        added_blocks = "\n\n".join(src_blocks[bid] for bid in new_in_source)
        new_text = new_text.rstrip() + "\n\n" + added_blocks + "\n"

    return new_text, {
        "replaced": replaced,
        "untouched": untouched,
        "deprecated": deprecated,
        "added": new_in_source,
    }


# ─── 버전 파일 ──────────────────────────────────────────────────────────────


def load_version_file(target: Path) -> dict:
    p = target / VERSION_FILE_NAME
    if not p.exists():
        return {}
    return json.loads(read_text(p))


def write_version_file(target: Path, label: str | None) -> None:
    payload = {
        "methodology_version": METHODOLOGY_VERSION,
        "applied_at": str(date.today()),
        "applied_from": "ai-pipeline-methodology",
        "upstream_commit": upstream_commit(),
        "project_label": label,
    }
    write_text(target / VERSION_FILE_NAME, json.dumps(payload, indent=2, ensure_ascii=False) + "\n")


# ─── L1 관찰 로그 ───────────────────────────────────────────────────────────


def load_ai_context(root: Path) -> dict:
    p = root / ".ai" / "context.json"
    if not p.exists():
        return {}
    try:
        return json.loads(read_text(p))
    except json.JSONDecodeError:
        return {}


def yaml_scalar(value: str | None) -> str:
    if value is None:
        return "null"
    escaped = value.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


# repeat_of 허용 형식: null | 관찰 session_id(YYYY-MM-DD_slug) | 마찰 앵커 슬러그 | C-NNN
# (METH-121 — 자유 텍스트·"repeat_of:" 접두 오염을 차단해야 thinktank ≥2 집계가 기계적으로 가능)
REPEAT_OF_RE = re.compile(r"^(?:\d{4}-\d{2}-\d{2}_)?[a-z0-9]+(?:-[a-z0-9]+)*$|^C-\d{3}$")


# «반복 아님»의 표기들 — null 로 정규화. ai-icons 실측: 형식 밖 값 12건이 "new"·"first-seen"
# 이었고, 이것들이 kebab 슬러그로 통과해 thinktank ≥2 집계에서 가짜 앵커가 됐다(METH-149).
REPEAT_OF_NULLS: frozenset[str] = frozenset({
    "", "null", "none", "no", "-", "new", "first", "first-seen", "firstseen", "initial", "n/a", "na",
})


def normalize_repeat_of(raw: str) -> str | None:
    """repeat_of 값 정규화 — 접두 오염 제거 후 형식 검증. 위반 시 ValueError."""
    value = raw.strip().strip('"')
    while value.startswith("repeat_of:"):
        value = value[len("repeat_of:"):].strip()
    if value in REPEAT_OF_NULLS:
        return None
    if value in {"yes", "repeat", "true"}:
        raise ValueError(
            "repeat_of에는 '반복이다'가 아니라 *무엇의* 반복인지를 적습니다 — "
            "이전 관찰 session_id(YYYY-MM-DD_slug) 또는 마찰 앵커 슬러그(kebab-case)")
    if not REPEAT_OF_RE.match(value):
        raise ValueError(
            f"repeat_of 형식 위반: '{value}' — null 또는 session_id/kebab-슬러그/C-NNN만 허용"
            " (자유 서술은 resolution에)")
    return value


def parse_prompting_item(raw: str) -> dict:
    """--prompting 'intent|rounds|모호발췌|교정안|용어(콤마)|상황태그' 파싱 (METH-118).

    모호발췌·교정안·용어·상황태그는 빈칸 허용. 발췌는 200자 상한(원문 덤프 금지).
    """
    parts = raw.split("|")
    if len(parts) != 6:
        raise ValueError("--prompting 형식은 'intent|rounds|모호발췌|교정안|용어(콤마)|상황태그' 입니다")
    intent, rounds, vague, correction, terms, situation = [p.strip() for p in parts]
    if not intent:
        raise ValueError("prompting intent는 비울 수 없습니다")
    try:
        rounds_n = int(rounds)
    except ValueError as exc:
        raise ValueError("prompting rounds는 정수여야 합니다") from exc
    if len(vague) > PROMPTING_VAGUE_MAX:
        raise ValueError(
            f"모호 지시 발췌가 {len(vague)}자 — {PROMPTING_VAGUE_MAX}자 상한(원문 전체 저장 금지, 핵심 구절만)")
    if situation and not SLUG_RE.match(situation):
        raise ValueError("상황태그는 kebab-case (예: webpage-design-choice)")
    return {
        "intent": intent,
        "rounds": rounds_n,
        "vague": vague or None,
        "correction": correction or None,
        "terms": [t.strip() for t in terms.split(",") if t.strip()],
        "situation": situation or None,
    }


# friction 의 단계 — 선택 필드, 닫힌 5값 (METH-148 판단 ①).
# 회고에서 «진단·확정 비용이 수정 비용을 넘었다»를 키워드 추정 없이 재려고 둔다(cafe24-renewal:
# 마찰 4,684분 중 약 49% 가 «무엇이 실렸는지 확정»하는 비용). 선택이라 기존 로그는 그대로 유효하고,
# thinktank 가 기입률을 함께 보고해 비어 있음이 숨지 않게 한다.
FRICTION_PHASES: tuple[str, ...] = ("diagnose", "fix", "deploy", "verify", "communicate")


def parse_friction_item(raw: str, index: int) -> dict:
    # 선택 5번째 필드 phase — 마지막 토큰이 닫힌 5값 중 하나일 때만 phase 로 읽는다.
    phase = None
    if raw.count("|") >= 4:
        _rest, _last = raw.rsplit("|", 1)
        if _last.strip() in FRICTION_PHASES:
            phase, raw = _last.strip(), _rest
        elif re.fullmatch(r"[a-z]+", _last.strip()) and _last.strip() not in REPEAT_OF_NULLS:
            # 5필드인데 마지막이 닫힌 5값 밖의 «한 단어» — phase 오기다(METH-149, cafe24 실측
            # `execute`·`investigate`). 그대로 두면 그 단어가 repeat_of 로, 진짜 repeat_of 가
            # resolution 꼬리로 밀려 들어가 오류 없이 저장됐다(무음 오파싱). 슬러그·session_id 는
            # 하이픈·숫자를 품으므로 한 단어 소문자만 phase 시도로 본다.
            raise ValueError(
                f"friction phase '{_last.strip()}' 는 허용값이 아니다 — "
                f"{', '.join(FRICTION_PHASES)} 중 하나이거나 생략")
    # 세로줄 4필드 — resolution 본문의 `|`(grep 인용문 등)가 형식 오류를 내던 결함(METH-147 #9).
    # 마지막 구분자 → repeat_of, 앞 두 구분자 → where·cost. 가운데 resolution 은 세로줄 허용.
    if raw.count("|") >= 3:
        _head, _repeat = raw.rsplit("|", 1)
        _where, _cost, _resolution = _head.split("|", 2)
        parts = [_where, _cost, _resolution, _repeat]
    else:
        parts = raw.split("|")
    if len(parts) != 4:
        raise ValueError("--friction 형식은 'where|cost_minutes|resolution|repeat_of' 입니다")
    where, cost, resolution, repeat_of = [p.strip() for p in parts]
    try:
        cost_minutes = int(cost)
    except ValueError as exc:
        raise ValueError("friction cost_minutes는 정수여야 합니다") from exc
    item = {
        "id": f"F-{index:03d}",
        "where": where,
        "cost_minutes": cost_minutes,
        "resolution": resolution,
        "repeat_of": normalize_repeat_of(repeat_of),
    }
    if phase:
        item["phase"] = phase
    return item


def render_observation(payload: dict) -> str:
    lines = [
        "---",
        f"session_id: {payload['session_id']}",
        "authored_by:",
        f"  agent: {yaml_scalar(payload['agent'])}",
        f"  tool: {yaml_scalar(payload['tool'])}",
        f"  host_os: {yaml_scalar(payload['host_os'])}",
        f"domain: {payload['domain']}",
        f"task_type: {payload['task_type']}",
        "stack_used:",
    ]
    for stack in payload["stack_used"]:
        lines.append(f"  - {yaml_scalar(stack)}")
    lines.append(f"flow_used: {payload['flow_used']}")

    friction = payload["friction"]
    if friction:
        lines.append("friction:")
        for item in friction:
            lines.extend([
                f"  - id: {item['id']}",
                f"    where: {yaml_scalar(item['where'])}",
                f"    cost_minutes: {item['cost_minutes']}",
                f"    resolution: {yaml_scalar(item['resolution'])}",
                f"    repeat_of: {item['repeat_of'] or 'null'}",
            ])
            if item.get("phase"):
                lines.append(f"    phase: {item['phase']}")
    else:
        lines.append("friction: []")

    patterns = payload["prompt_patterns"]
    if patterns:
        lines.append("prompt_patterns:")
        for index, intent in enumerate(patterns, start=1):
            lines.extend([
                f"  - intent: {yaml_scalar(intent)}",
                "    success: true",
                f"    rounds: {payload['rounds'][index - 1]}",
            ])
    else:
        lines.append("prompt_patterns: []")

    # METH-118 프롬프팅 코칭 블록 — 판단(교정안·용어·상황)은 wrap 시 그 세션 AI가 생성
    prompting = payload.get("prompting") or {}
    if prompting.get("rounds_total") is not None or prompting.get("exchanges"):
        lines.append("prompting:")
        if prompting.get("rounds_total") is not None:
            lines.append(f"  rounds_total: {prompting['rounds_total']}")
        exchanges = prompting.get("exchanges") or []
        if exchanges:
            lines.append("  exchanges:")
            for ex in exchanges:
                lines.append(f"    - intent: {yaml_scalar(ex['intent'])}")
                lines.append(f"      rounds: {ex['rounds']}")
                if ex.get("vague"):
                    lines.append(f"      vague: {yaml_scalar(ex['vague'])}")
                if ex.get("correction"):
                    lines.append(f"      correction: {yaml_scalar(ex['correction'])}")
                if ex.get("terms"):
                    lines.append("      terms:")
                    lines.extend(f"        - {yaml_scalar(t)}" for t in ex["terms"])
                if ex.get("situation"):
                    lines.append(f"      situation: {ex['situation']}")

    lines.extend([
        "---",
        "",
        payload["summary"].strip(),
        "",
    ])
    return "\n".join(lines)


def validate_observation_file(path: Path) -> list[str]:
    errors: list[str] = []
    if not path.exists():
        return [f"파일 없음: {path}"]
    if not OBSERVATION_FILE_RE.match(path.name):
        errors.append("파일명은 YYYY-MM-DD_<kebab-slug>.md 형식이어야 합니다")
    text = read_text(path)
    if "/Users/" in text or "\\Users\\" in text:
        errors.append("절대 사용자 경로가 포함되어 있습니다")
    if not text.startswith("---\n"):
        errors.append("YAML frontmatter 시작 마커가 없습니다")
        return errors
    try:
        _, frontmatter, body = text.split("---", 2)
    except ValueError:
        errors.append("YAML frontmatter 종료 마커가 없습니다")
        return errors

    required_snippets = [
        "session_id:",
        "authored_by:",
        "  agent:",
        "  tool:",
        "  host_os:",
        "domain:",
        "task_type:",
        "stack_used:",
        "flow_used:",
        "friction:",
        "prompt_patterns:",
    ]
    for snippet in required_snippets:
        if snippet not in frontmatter:
            errors.append(f"필수 필드 누락: {snippet.strip()}")

    session_match = re.search(r"^session_id:\s*([^\s]+)\s*$", frontmatter, flags=re.MULTILINE)
    if session_match and session_match.group(1) != path.stem:
        errors.append("session_id는 파일명(.md 제외)과 같아야 합니다")
    task_match = re.search(r"^task_type:\s*([^\s]+)\s*$", frontmatter, flags=re.MULTILINE)
    if task_match and task_match.group(1) not in OBSERVATION_TASK_TYPES:
        errors.append(f"task_type은 {', '.join(sorted(OBSERVATION_TASK_TYPES))} 중 하나여야 합니다")
    # METH-121: repeat_of 형식 강제 — 오염되면 thinktank 반복 집계가 기계적으로 불가
    for m in re.finditer(r"^\s+phase:\s*(.+?)\s*$", frontmatter, flags=re.MULTILINE):
        if m.group(1).strip().strip('"') not in FRICTION_PHASES:
            errors.append(f"friction phase 는 {', '.join(FRICTION_PHASES)} 중 하나여야 합니다 (선택 필드)")
    for m in re.finditer(r"^\s+repeat_of:\s*(.+?)\s*$", frontmatter, flags=re.MULTILINE):
        try:
            normalize_repeat_of(m.group(1))
        except ValueError as exc:
            errors.append(str(exc))
    if re.search(r"^\s*-\s*\[?None\]?\s*$", frontmatter, flags=re.MULTILINE):
        errors.append("빈 배열은 [None] 대신 []로 기록해야 합니다")
    # 본문(body) 검증:
    # 옛 정책 — 1단락 ≤ 220자. 실제 사용은 multi-section markdown 이 압도적이고
    # CLI 도 입력 길이 강제 안 해서 정책-현실 괴리. body 는 markdown 자유 형식으로 허용.
    # 핵심 정보 (session_id, task_type 등) 은 frontmatter 가 강제하므로 정합성 유지.
    # 본문이 완전히 비어있는 경우만 잡음.
    if not body.strip():
        errors.append("본문이 비어있습니다 — 최소 한 줄 작성 필요")
    return errors


def observation_quality_warnings(path: Path) -> list[str]:
    """미기입·상용구 경고 (METH-121) — 차단하지 않되 신호 부재를 드러낸다."""
    warnings: list[str] = []
    text = read_text(path)
    if re.search(r'^\s+(agent|tool):\s*"?unknown"?\s*$', text, flags=re.MULTILINE):
        warnings.append("authored_by가 unknown — --agent/--tool 로 명시하면 L3 귀속 분석 가능")
    if re.search(r'^domain:\s*meta\s*$', text, flags=re.MULTILINE):
        warnings.append("domain=meta — 방법론 repo 자신이 아니면 실제 도메인(fullstack 등)을 지정")
    if 'intent: "l1 observation capture"' in text:
        warnings.append("prompt_patterns가 상용구 — 실측 아니면 비워두는 편이 정직(METH-118 예정)")
    if "\nprompting:" not in text:
        warnings.append("prompting 미기록 — 세션 라운드 수(--rounds-total)는 상시 기록 의무(METH-118), "
                        "교정 가치 있으면 --prompting 'intent|rounds|모호발췌|교정안|용어|상황태그'")
    return warnings


def parse_observation_frontmatter(path: Path) -> dict[str, Any]:
    text = read_text(path)
    if not text.startswith("---\n"):
        return {}
    try:
        _, frontmatter, _body = text.split("---", 2)
    except ValueError:
        return {}
    try:
        rel = str(path.relative_to(METHODOLOGY_ROOT))
    except ValueError:
        rel = path.name
    out: dict[str, Any] = {"path": rel}
    current = None
    for raw in frontmatter.splitlines():
        line = raw.rstrip()
        if not line.strip():
            continue
        top = re.match(r"^([a-z_]+):\s*(.*)$", line)
        if top:
            current = top.group(1)
            value = top.group(2).strip()
            out[current] = value.strip('"') if value else []
            continue
        item = re.match(r"^\s+-\s+(.+)$", line)
        if item and current:
            out.setdefault(current, [])
            if isinstance(out[current], list):
                out[current].append(item.group(1).strip().strip('"'))
    return out


def cmd_observe(args: argparse.Namespace) -> int:
    if args.validate:
        path = Path(args.validate)
        errors = validate_observation_file(path)
        if errors:
            for item in errors:
                err(item)
            return 1
        ok(f"observation valid: {path}")
        for w in observation_quality_warnings(path):
            warn(w)
        return 0

    if not args.slug or not args.summary:
        err("observe 생성에는 --slug 와 --summary 가 필요합니다")
        return 2
    if not SLUG_RE.match(args.slug):
        err("--slug 는 영문 소문자/숫자/kebab-case 여야 합니다")
        return 2
    if args.task_type not in OBSERVATION_TASK_TYPES:
        err(f"--task-type 은 {', '.join(sorted(OBSERVATION_TASK_TYPES))} 중 하나여야 합니다")
        return 2

    ctx = load_ai_context(METHODOLOGY_ROOT)

    def _ctx_value(*keys: str) -> str | None:
        node: Any = ctx
        for key in keys:
            node = node.get(key, {}) if isinstance(node, dict) else {}
        return None if not isinstance(node, str) or node in {"", "unknown"} else node

    # METH-121: 메타 자동 채움 — "unknown" 상수가 900+건 쌓인 결함의 근본 수정.
    # ctx의 "unknown"은 미기입으로 취급하고, 환경에서 실측·추정한다.
    agent = args.agent or _ctx_value("last_session", "agent", "model") \
        or os.environ.get("ANTHROPIC_MODEL") or os.environ.get("CLAUDE_MODEL") \
        or ("claude" if os.environ.get("CLAUDECODE") else None) \
        or ("codex" if os.environ.get("CODEX_SANDBOX") else None) or "unknown"
    # METH-149: Claude Code 는 모델 환경변수를 두지 않아 METH-121 이후에도 unknown 이 73~100%
    # (5개 repo 실측). 모델명을 모르면 계열이라도 남긴다 — unknown 보다 집계에 쓸모 있다.
    agent = agent.strip().lower() if agent != "unknown" else agent
    tool = args.tool or _ctx_value("last_session", "agent", "tool") \
        or ("claude-code" if os.environ.get("CLAUDECODE") else None) \
        or ("codex" if os.environ.get("CODEX_SANDBOX") else None) or "unknown"
    host_os = args.host_os or _ctx_value("last_session", "host_os") or host_os_label()
    # METH-121: domain 기본값 "meta" 금지 — 전 repo 로그가 meta 상수로 분류 무력화됐던 결함.
    domain = args.domain or _ctx_value("project", "domain")
    if not domain:
        err("--domain 이 필요합니다 (.ai/context.json project.domain 미설정) — "
            "예: fullstack, webapp, planning, meta(방법론 repo 자신일 때만)")
        return 2
    stack_used = args.stack or ["python3", f"methodology@{METHODOLOGY_VERSION}"]
    # METH-121: prompt_patterns 상용구 자동 주입 제거 — 실측 없으면 빈 배열이 정직하다.
    # (프롬프팅 실측 블록은 METH-118에서 설계)
    intents = args.intent or []
    rounds = args.rounds or [1 for _ in intents]
    if len(rounds) != len(intents):
        err("--rounds 개수는 --intent 개수와 같아야 합니다")
        return 2

    try:
        friction = [parse_friction_item(raw, i) for i, raw in enumerate(args.friction or [], start=1)]
    except ValueError as exc:
        err(str(exc))
        return 2

    try:
        exchanges = [parse_prompting_item(raw) for raw in (args.prompting or [])]
    except ValueError as exc:
        err(str(exc))
        return 2
    prompting = {"rounds_total": args.rounds_total, "exchanges": exchanges}

    date_part = args.date or utc_date()
    session_id = f"{date_part}_{args.slug}"
    output = _observation_dir(METHODOLOGY_ROOT) / f"{session_id}.md"
    if output.exists() and not args.force:
        err(f"이미 존재합니다: {output.relative_to(METHODOLOGY_ROOT)} (--force 로 덮어쓰기)")
        return 1

    payload = {
        "session_id": session_id,
        "agent": agent,
        "tool": tool,
        "host_os": host_os,
        "domain": domain,
        "task_type": args.task_type,
        "stack_used": stack_used,
        "flow_used": args.flow_used,
        "friction": friction,
        "prompt_patterns": intents,
        "rounds": rounds,
        "prompting": prompting,
        "summary": args.summary,
        "created_at": utc_stamp(),
    }
    content = render_observation(payload)
    if args.dry_run:
        print(content)
        return 0
    write_text(output, content)
    errors = validate_observation_file(output)
    if errors:
        for item in errors:
            err(item)
        return 1
    ok(f"observation created: {output.relative_to(METHODOLOGY_ROOT)}")
    for w in observation_quality_warnings(output):
        warn(w)
    return 0


# ─── L2 Catalog / Pending Lesson ────────────────────────────────────────────


def catalog_dirs() -> dict[str, Path]:
    base = METHODOLOGY_ROOT / CATALOG_DIR
    return {
        "base": base,
        "pending": base / "_pending",
        "archived": base / "archived",
    }


def ensure_catalog_dirs() -> None:
    for p in catalog_dirs().values():
        p.mkdir(parents=True, exist_ok=True)
    for p in [catalog_dirs()["pending"] / ".gitkeep", catalog_dirs()["archived"] / ".gitkeep"]:
        if not p.exists():
            write_text(p, "")


def count_markdown(path: Path, prefix: str | None = None) -> int:
    if not path.exists():
        return 0
    files = [p for p in path.glob("*.md") if p.name != "_README.md"]
    if prefix:
        files = [p for p in files if p.name.startswith(prefix)]
    return len(files)


def cmd_catalog(args: argparse.Namespace) -> int:
    ensure_catalog_dirs()
    dirs = catalog_dirs()
    if args.catalog_cmd == "init":
        ok("catalog dirs ready: 50_resources/catalog/{_pending,archived}")
        return 0
    if args.catalog_cmd == "status":
        print(f"pending {count_markdown(dirs['pending'])}")
        print(f"active  {count_markdown(dirs['base'], 'C-')}")
        print(f"archive {count_markdown(dirs['archived'])}")
        return 0
    if args.catalog_cmd == "seed-pending":
        target = dirs["pending"] / "P-001_example-friction.md"
        if target.exists() and not args.force:
            warn(f"exists: {target.relative_to(METHODOLOGY_ROOT)}")
            return 0
        # 메타-방법론(본 저장소)의 실제 마찰이 아니라, 이 프로젝트가
        # 자신의 첫 Pending Lesson을 쓸 때 채워야 할 자리표시 예시다.
        # (ADR-002: 메타 운영 기록은 적용 프로젝트로 새면 안 된다)
        content = """---
id: P-001
title: "<반복될 수 있는 마찰을 한 줄로 요약>"
domain: <skeleton과 일치하는 도메인 식별자>
status: pending
source_observations:
  - <이 마찰을 처음 기록한 관찰 로그 파일명(확장자 제외)>
signature: "<L3 마이닝이 검색할 정규식 키>"
created: <YYYY-MM-DD>
last_seen: <YYYY-MM-DD>
promotion_rule: "Promote to active Catalog after N>=2 observations or explicit human approval."
---

## 증상 (Symptom)

(재현 가능한 에러 메시지·관찰 가능한 동작을 적는다)

## 임시 해결 (Current Workaround)

(지금 당장 우회하는 방법을 적는다)

## 승급 조건

동일 마찰이 다른 L1 관찰에서 재현되거나, 사람이 명시적으로 active Catalog 승급을 승인하면 승급한다.
"""
        write_text(target, content)
        ok(f"pending lesson seeded (example placeholder — 실제 마찰로 교체할 것): {target.relative_to(METHODOLOGY_ROOT)}")
        return 0
    err("unknown catalog command")
    return 2


# ─── L2 Skeleton ────────────────────────────────────────────────────────────


def skeleton_domain_dir(domain: str) -> Path:
    return METHODOLOGY_ROOT / SKELETONS_DIR / domain


def list_base_files(base_dir: Path) -> list[str]:
    if not base_dir.exists():
        return []
    return [
        str(p.relative_to(base_dir))
        for p in sorted(base_dir.rglob("*"))
        if p.is_file()
    ]


def load_catalog_entry(entry_id: str) -> dict[str, str]:
    base = METHODOLOGY_ROOT / CATALOG_DIR
    matches = list(base.glob(f"{entry_id}_*.md"))
    if not matches:
        return {"id": entry_id, "status": "missing", "path": ""}
    p = matches[0]
    text = read_text(p)
    title_match = re.search(r"^title:\s*\"?(.+?)\"?\s*$", text, flags=re.MULTILINE)
    return {
        "id": entry_id,
        "status": "found",
        "path": str(p.relative_to(METHODOLOGY_ROOT)),
        "title": title_match.group(1) if title_match else entry_id,
    }


def cmd_skeleton(args: argparse.Namespace) -> int:
    if not SLUG_RE.match(args.domain):
        err("domain은 영문 소문자/숫자/kebab-case 여야 합니다")
        return 2
    domain_dir = skeleton_domain_dir(args.domain)
    base_dir = domain_dir / "base"
    bakes_in = domain_dir / "bakes-in.json"
    lock_path = domain_dir / "skeleton.lock.json"

    if args.skeleton_cmd == "init":
        base_dir.mkdir(parents=True, exist_ok=True)
        readme = base_dir / "README.md"
        if not readme.exists():
            write_text(readme, f"# {args.domain} base\n\nMinimal portable base for `{args.domain}` skeleton.\n")
        if not bakes_in.exists():
            payload = {
                "schema_version": "1.0",
                "domain": args.domain,
                "base_version": "v0",
                "catalog_entries": [],
                "verified_with": [],
            }
            write_text(bakes_in, json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
        ok(f"skeleton initialized: {domain_dir.relative_to(METHODOLOGY_ROOT)}")
        return 0

    if args.skeleton_cmd == "build":
        if not bakes_in.exists():
            err(f"missing {bakes_in.relative_to(METHODOLOGY_ROOT)} — run skeleton init first")
            return 1
        config = json.loads(read_text(bakes_in))
        entries = [load_catalog_entry(e) for e in config.get("catalog_entries", [])]
        lock = {
            "schema_version": "1.0",
            "domain": args.domain,
            "base_version": config.get("base_version", "v0"),
            "built_at": utc_stamp(),
            "base_files": list_base_files(base_dir),
            "catalog_entries": entries,
        }
        write_text(lock_path, json.dumps(lock, indent=2, ensure_ascii=False) + "\n")
        readme_lines = [
            f"# Skeleton: {args.domain}",
            "",
            f"- Base version: `{lock['base_version']}`",
            f"- Base files: {len(lock['base_files'])}",
            f"- Catalog entries: {len(entries)}",
            "",
            "## Prevented Problems",
            "",
        ]
        if entries:
            readme_lines.extend(f"- `{e['id']}`: {e.get('title', e['status'])}" for e in entries)
        else:
            readme_lines.append("- No active Catalog entries baked in yet.")
        write_text(domain_dir / "README.md", "\n".join(readme_lines) + "\n")
        ok(f"skeleton built: {lock_path.relative_to(METHODOLOGY_ROOT)}")
        return 0

    if args.skeleton_cmd == "apply":
        if not lock_path.exists():
            err(f"missing {lock_path.relative_to(METHODOLOGY_ROOT)} — run skeleton build first")
            return 1
        target = Path(args.target).resolve()
        if target.exists() and any(target.iterdir()) and not args.force:
            err(f"target {target} is not empty (--force to apply anyway)")
            return 1
        target.mkdir(parents=True, exist_ok=True)
        n = copy_path(base_dir, target, dry_run=False)
        write_text(target / ".methodology-skeleton.json", read_text(lock_path))
        ok(f"skeleton applied: {args.domain} -> {target} ({n} base files)")
        return 0

    err("unknown skeleton command")
    return 2


# ─── L3 Thinktank v0 ────────────────────────────────────────────────────────


def observation_files(root: Path | None = None) -> list[Path]:
    base = (root or METHODOLOGY_ROOT) / OBSERVATION_DIR
    if not base.exists():
        return []
    return sorted(p for p in base.glob("*.md") if OBSERVATION_FILE_RE.match(p.name))


def cmd_thinktank(args: argparse.Namespace) -> int:
    """L3 Thinktank v0 — L1 관찰 로그 집계 리포트.

    **수동 승급이 정식이다.** 이 명령은 관찰 로그에서 (1) 백서 §7-근접 지표를 집계하고
    (2) 반복 마찰을 승급 *후보*로 마킹할 뿐, 아무것도 자동 승급하지 않는다.
    승급은 사람이 PR로 한다(백서 §8-2, `50_resources/catalog/_README.md` §3).
    분기 회고(`70_meta/retrospectives`) §1 지표의 소스로 회고 직전 실행한다.
    """
    root = Path(args.path).resolve() if getattr(args, "path", None) else METHODOLOGY_ROOT
    files = observation_files(root)
    observations = [parse_observation_frontmatter(p) for p in files]

    friction_lines: list[str] = []
    repeat_hits = 0
    for p in files:
        text = read_text(p)
        for match in re.finditer(r"where:\s*\"?(.+?)\"?\s*$", text, flags=re.MULTILINE):
            friction_lines.append(match.group(1))
        for match in re.finditer(r"repeat_of:\s*(.+?)\s*$", text, flags=re.MULTILINE):
            val = match.group(1).strip().strip('"')
            if val and val.lower() not in {"null", "none", "-"}:
                repeat_hits += 1
    counts: dict[str, int] = {}
    for item in friction_lines:
        counts[item] = counts.get(item, 0) + 1
    promote_candidates = sum(1 for c in counts.values() if c >= 2)

    task_counts: dict[str, int] = {}
    for obs in observations:
        t = (obs.get("task_type") or "?") if isinstance(obs.get("task_type"), str) else "?"
        task_counts[t] = task_counts.get(t, 0) + 1

    dates: list[date] = []
    for p in files:
        m = re.match(r"(\d{4})-(\d{2})-(\d{2})_", p.name)
        if m:
            try:
                dates.append(date(int(m.group(1)), int(m.group(2)), int(m.group(3))))
            except ValueError:
                pass
    span_days = (max(dates) - min(dates)).days if len(dates) >= 2 else 0
    per_week = round(len(files) / (span_days / 7), 1) if span_days >= 7 else None
    obs_threshold = "충족" if len(files) >= 100 else "미달(권장 100+)"

    now = datetime.now(timezone.utc)
    iso_year, iso_week, _ = now.isocalendar()
    out_dir = METHODOLOGY_ROOT / INSIGHTS_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    suffix = "" if root == METHODOLOGY_ROOT else f"_{root.name}"
    out = out_dir / f"{iso_year}-W{iso_week:02d}_thinktank{suffix}.md"
    task_dist = ", ".join(f"{k} {v}" for k, v in sorted(task_counts.items(), key=lambda kv: -kv[1])) or "없음"
    lines = [
        f"# Thinktank v0 — {iso_year}-W{iso_week:02d}" + (f" · {root.name}" if suffix else ""),
        "",
        "> **수동 승급이 정식.** 이 리포트는 지표 집계 + 승급 *후보* 마킹만 한다 — 자동 승급 없음.",
        "> 승급은 사람이 PR로(백서 §8-2). 분기 회고 §1 지표의 소스 — 회고 직전 실행.",
        f"> Generated at: {utc_stamp()}",
        "",
        "## 지표 (Metrics)",
        "",
        f"- 관찰 로그: **{len(files)}건** ({obs_threshold})",
        f"- 기간: {min(dates).isoformat() if dates else '?'} ~ {max(dates).isoformat() if dates else '?'} ({span_days}일)",
        "- 케이던스: " + (f"주당 약 {per_week}건" if per_week is not None else "산출 불가(기간 부족)"),
        f"- task_type 분포: {task_dist}",
        f"- 마찰 총계: {len(friction_lines)}건 · Catalog 재적중(repeat_of): {repeat_hits}건 · 승급 후보(≥2회): {promote_candidates}건",
        "",
        "## Repeated Friction Candidates",
        "",
    ]
    if counts:
        for name, count in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])):
            marker = "PROMOTE-CANDIDATE" if count >= 2 else "watch"
            lines.append(f"- `{marker}` x{count}: {name}")
    else:
        lines.append("- No friction entries yet.")
    lines.extend(_friction_retro_section(files))
    lines.extend([
        "",
        "## Observations",
        "",
    ])
    for obs in observations:
        lines.append(f"- `{obs.get('session_id', 'unknown')}` — domain `{obs.get('domain', '?')}`, task `{obs.get('task_type', '?')}`")
    write_text(out, "\n".join(lines) + "\n")

    capsule_lines = _thinktank_capsule_section() if root == METHODOLOGY_ROOT else []
    if capsule_lines:
        with out.open("a", encoding="utf-8") as fh:
            fh.write("\n".join(capsule_lines) + "\n")

    ok(f"thinktank report: {out.relative_to(METHODOLOGY_ROOT)}")
    info("수동 승급이 정식 — 승급 후보(≥2회)는 사람이 검토·PR로 승급(백서 §8-2).")
    return 0


def _parse_friction_items(text: str) -> list[dict[str, Any]]:
    """관찰 로그 frontmatter 의 friction 항목 — where·cost_minutes·repeat_of·phase·resolution."""
    m = re.search(r"^friction:\s*\n((?:[ \t]+.*\n?)*)", text, flags=re.MULTILINE)
    if not m:
        return []
    items: list[dict[str, Any]] = []
    cur: dict[str, Any] | None = None
    for line in m.group(1).splitlines():
        s = line.strip()
        if s.startswith("- "):
            cur = {}
            items.append(cur)
            s = s[2:]
        if cur is None or ":" not in s:
            continue
        k, v = s.split(":", 1)
        v = v.strip().strip('"')
        if k == "cost_minutes":
            try:
                cur[k] = int(v)
            except ValueError:
                cur[k] = 0
        else:
            cur[k] = None if v.lower() in {"null", "none", ""} else v
    return items


def _friction_retro_section(files: list[Path], top_n: int = 5) -> list[str]:
    """마찰 비용 회고 — 합계·월별·재발 비중·phase 분포·상위 사례 (METH-148, 캡슐 retro-friction-aggregate).

    cafe24-renewal 은 842건에서 마찰 204건·4,684분·재발 21% 를 임시 파서로 뽑았다. 같은 척도를
    표준 명령으로 두면 프로젝트 종료·분기 회고를 반복하고 repo 간 비교가 된다.
    """
    rows: list[dict[str, Any]] = []
    for p in files:
        mm = re.match(r"(\d{4}-\d{2})-\d{2}_", p.name)
        month = mm.group(1) if mm else "?"
        for it in _parse_friction_items(read_text(p)):
            it["month"], it["file"] = month, p.stem
            rows.append(it)
    out = ["", "## 마찰 비용 회고 (Retro)", ""]
    if not rows:
        return out + ["- friction 기록 없음."]
    total = sum(r.get("cost_minutes", 0) for r in rows)
    rep_rows = [r for r in rows if r.get("repeat_of")]
    rep_cost = sum(r.get("cost_minutes", 0) for r in rep_rows)
    phased = [r for r in rows if r.get("phase")]
    out.append(f"- 마찰 **{len(rows)}건 · {total}분** · 재발(repeat_of) {len(rep_rows)}건 {rep_cost}분"
               f" (**{round(100 * rep_cost / total) if total else 0}%**)")
    out.append(f"- phase 기입률: **{len(phased)}/{len(rows)}**"
               + (" — 기입률이 낮으면 아래 분포는 표본 편향이다" if len(phased) < len(rows) else ""))
    if phased:
        by_phase: dict[str, list[int]] = {}
        for r in phased:
            by_phase.setdefault(r["phase"], []).append(r.get("cost_minutes", 0))
        out.append("- phase 분포: " + " · ".join(
            f"{ph} {len(v)}건 {sum(v)}분" for ph, v in sorted(by_phase.items(), key=lambda kv: -sum(kv[1]))))
    out += ["", "| 월 | 건수 | 분 | 재발 분 |", "|---|---|---|---|"]
    months: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        months.setdefault(r["month"], []).append(r)
    for mo in sorted(months):
        rs = months[mo]
        out.append(f"| {mo} | {len(rs)} | {sum(r.get('cost_minutes', 0) for r in rs)} | "
                   f"{sum(r.get('cost_minutes', 0) for r in rs if r.get('repeat_of'))} |")
    out += ["", f"**비용 상위 {top_n}**", ""]
    for r in sorted(rows, key=lambda r: -r.get("cost_minutes", 0))[:top_n]:
        tag = " · 재발" if r.get("repeat_of") else ""
        out.append(f"- {r.get('cost_minutes', 0)}분 · `{r.get('where') or '?'}`{tag} — {r['file']}")
    return out


def _thinktank_capsule_section() -> list[str]:
    """_inbox 수거 캡슐의 target별 집계 — 교차-repo 중복 제안 마킹(METH-117).

    마킹까지만 한다. 분배·승급은 사람(백서 §8-2).
    """
    inbox = METHODOLOGY_ROOT / INBOX_DIR
    if not inbox.is_dir():
        return []
    capsules = sorted(p for p in inbox.glob("*.md") if not p.name.startswith("_"))
    if not capsules:
        return []
    by_target: dict[str, list[dict]] = {}
    for p in capsules:
        meta = parse_capsule_frontmatter(read_text(p))
        target = str(meta.get("target") or "?")
        by_target.setdefault(target, []).append(
            {"repo": str(meta.get("origin_repo") or "?"), "file": p.name})
    lines = ["", "## Collected Capsules (_inbox)", ""]
    for target, items in sorted(by_target.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        repos = sorted({i["repo"] for i in items})
        marker = "CROSS-REPO" if len(repos) >= 2 else ("DUP-TARGET" if len(items) >= 2 else "single")
        lines.append(f"- `{marker}` x{len(items)}: target `{target}` — repo {', '.join(repos)}")
    lines.append("")
    lines.append("> 트리아지 판정(유효/이미 반영/만료)·분배는 사람 — `50_resources/meth_inbox/_README.md`.")
    return lines


# ─── METH-118 프롬프팅 코칭 — 집계·리포트 ───────────────────────────────────
# 판단 시점 정의: 질적 판단(모호 발췌·교정안·용어·상황 태그)은 wrap 시 *그 세션의 AI*가
# 생성한다 — 대화 맥락이 있는 유일한 시점이기 때문. 뒷단 배치가 아니다.
# 이 모듈은 그 기록의 *결정적 집계*만 담당한다. 리포트는 wrap 이 자동 재생성한다.


def parse_prompting_block(text: str) -> dict | None:
    """관찰 파일에서 prompting 블록 파싱 — render_observation 이 쓰는 형식 전제."""
    m = re.search(r"^prompting:\s*$\n(.*?)(?=^[a-z_]+:|^---)", text, re.MULTILINE | re.DOTALL)
    if not m:
        return None
    block = m.group(1)
    out: dict = {"rounds_total": None, "exchanges": []}
    rt = re.search(r"^\s{2}rounds_total:\s*(\d+)", block, re.MULTILINE)
    if rt:
        out["rounds_total"] = int(rt.group(1))
    for ex_raw in re.split(r"(?=^\s{4}- intent:)", block, flags=re.MULTILINE):
        im = re.search(r"^\s{4}- intent:\s*\"?(.*?)\"?\s*$", ex_raw, re.MULTILINE)
        if not im:
            continue
        ex = {"intent": im.group(1), "rounds": 1, "vague": None, "correction": None,
              "terms": [], "situation": None}
        for key in ("rounds", "vague", "correction", "situation"):
            km = re.search(rf"^\s{{6}}{key}:\s*\"?(.*?)\"?\s*$", ex_raw, re.MULTILINE)
            if km:
                ex[key] = int(km.group(1)) if key == "rounds" else km.group(1)
        ex["terms"] = re.findall(r"^\s{8}-\s*\"?(.*?)\"?\s*$", ex_raw, re.MULTILINE)
        out["exchanges"].append(ex)
    return out


def collect_prompting_entries(target: Path) -> list[dict]:
    entries: list[dict] = []
    for rel in list_observation_files(target):
        p = target / rel
        text = read_text(p)
        block = parse_prompting_block(text)
        if not block:
            continue
        dm = re.match(r"(\d{4}-\d{2}-\d{2})_", p.name)
        entries.append({"session_id": p.stem, "date": dm.group(1) if dm else "?", **block})
    return sorted(entries, key=lambda e: e["date"])


def build_prompt_report(entries: list[dict], generated_at: str) -> str:
    """프롬프팅 코칭 리포트 생성 — 살아있는 파일(wrap 이 재생성). 결정적 집계만."""
    sessions = len(entries)
    totals = [e["rounds_total"] for e in entries if e.get("rounds_total") is not None]
    exchanges = [ex for e in entries for ex in e["exchanges"]]
    corrections = [ex for ex in exchanges if ex.get("vague") or ex.get("correction")]
    terms: dict[str, int] = {}
    for ex in exchanges:
        for t in ex.get("terms") or []:
            terms[t] = terms.get(t, 0) + 1
    situations: dict[str, list[dict]] = {}
    for ex in exchanges:
        if ex.get("situation"):
            situations.setdefault(ex["situation"], []).append(ex)
    redo = [ex for ex in exchanges if (ex.get("rounds") or 1) >= 3]
    avg = f"{sum(totals) / len(totals):.1f}" if totals else "-"

    lines = [
        "# 프롬프팅 코칭 리포트",
        "",
        f"> 생성: {generated_at} — **wrap 이 자동 재생성하는 살아있는 파일**(직접 편집 금지).",
        "> 판단(발췌·교정안·용어·상황)은 각 세션 AI가 wrap 시 기록, 여기서는 결정적 집계만.",
        "> v1 스코프: 토큰은 프록시(라운드·재지시 수), 교차-repo 통합 제외(repo 로컬).",
        "",
        f"> 요지: 기록 세션 {sessions}건 · 평균 라운드 {avg} · 교정 사례 {len(corrections)}건 · 용어 {len(terms)}개 · 재지시(3라운드+) {len(redo)}건",
        "",
        "## 라운드 추이 (세션별)",
        "",
    ]
    by_date: dict[str, list[int]] = {}
    for e in entries:
        if e.get("rounds_total") is not None:
            by_date.setdefault(e["date"], []).append(e["rounds_total"])
    if by_date:
        lines.append("| 날짜 | 세션 | 평균 라운드 |")
        lines.append("|---|---:|---:|")
        for d in sorted(by_date)[-14:]:
            vals = by_date[d]
            lines.append(f"| {d} | {len(vals)} | {sum(vals) / len(vals):.1f} |")
    else:
        lines.append("(rounds_total 기록 없음 — wrap 시 `--rounds-total` 로 기록)")
    lines += ["", "## 모호 지시 → 교정안 (최근순)", ""]
    if corrections:
        for ex in corrections[-20:][::-1]:
            lines.append(f"- **{ex['intent']}** ({ex.get('rounds', '?')}라운드"
                         + (f", `{ex['situation']}`" if ex.get("situation") else "") + ")")
            if ex.get("vague"):
                lines.append(f"  - 모호: “{ex['vague']}”")
            if ex.get("correction"):
                lines.append(f"  - 교정: {ex['correction']}")
    else:
        lines.append("(아직 없음)")
    lines += ["", "## 배우면 좋은 용어 사전", ""]
    if terms:
        for t, c in sorted(terms.items(), key=lambda kv: (-kv[1], kv[0])):
            lines.append(f"- **{t}** — {c}회 등장")
    else:
        lines.append("(아직 없음)")
    lines += ["", "## 상황별 플레이북", ""]
    if situations:
        for tag, exs in sorted(situations.items(), key=lambda kv: -len(kv[1])):
            lines.append(f"### `{tag}` ({len(exs)}회)")
            for ex in exs[-5:]:
                if ex.get("correction"):
                    lines.append(f"- {ex['correction']}")
            lines.append("")
    else:
        lines.append("(아직 없음)")
    lines += [
        "## 토큰 적정성 (v1 프록시)",
        "",
        f"- 총 라운드 {sum(totals) if totals else 0} · 세션 평균 {avg} · 재지시(3라운드+) {len(redo)}건",
        "- 프록시 한계: 세션 내 AI는 토큰 실측 불가 — 라운드·재지시 수가 대리 지표.",
        "- 확장 포인트: PostHog LLM Analytics(`llma-cc-setup`) 연동 시 이 섹션이 실측 토큰을 읽도록 교체(METH-118 AC ④).",
        "",
    ]
    return "\n".join(lines) + "\n"


def _regenerate_prompt_report(target: Path) -> bool:
    """prompting 기록이 있으면 리포트 재생성. 갱신 여부 반환 — wrap 파이프라인용."""
    entries = collect_prompting_entries(target)
    if not entries:
        return False
    content = build_prompt_report(entries, utc_stamp())
    out = target / PROMPT_REPORT_PATH
    if out.exists() and read_text(out) == content:
        return False
    write_text(out, content)
    return True


def cmd_prompt_report(args: argparse.Namespace) -> int:
    target = Path(args.path or ".").resolve()
    entries = collect_prompting_entries(target)
    if not entries:
        warn("prompting 기록이 없음 — wrap 시 observe --rounds-total/--prompting 으로 기록하면 쌓인다.")
        return 0
    content = build_prompt_report(entries, utc_stamp())
    write_text(target / PROMPT_REPORT_PATH, content)
    ok(f"prompting report: {PROMPT_REPORT_PATH} (세션 {len(entries)}건 집계)")
    return 0


# ─── METH-117 역방향 루프 — 캡슐 outbox / collect ───────────────────────────
# 다운스트림이 방법론 업데이트 *제안*을 1제안=1캡슐=1파일로 outbox에 적재하고,
# 상류가 수동 트리거 `collect`로 일괄 수거한다. 수거 상태는 상류 원장(_ledger.json)
# 으로만 관리 — 다운스트림 캡슐은 절대 변경하지 않는다(읽기 전용).
# 자동화는 적재·수거·집계·마킹까지. 분배·PR 머지는 사람(백서 §8-2).


def _repo_name(target: Path) -> str:
    """repo 이름 — 워크트리에서도 주 체크아웃 이름을 준다.

    디렉터리명만 쓰면 워크트리에서 발행한 캡슐이 워크트리명(`icons-wt-hub`,
    `.claude/worktrees/<임시명>`)을 origin_repo·id 로 갖는다. 캡슐 id 는 상류
    `_collect_plan` 의 **중복 수거 방지 키**라서, 같은 제안이 워크트리마다 다른
    id 로 갈라져 중복 적재된다(원장 실사례: `gamblescan-p0-pr__...` — METH-137
    에서 경고만 남기고 원인 미해소였던 그 건).
    git 공통 디렉터리(.git 본체)의 위치가 주 체크아웃이므로 그것을 이름으로 쓴다.
    """
    fallback = target.resolve().name
    try:
        out = subprocess.check_output(
            ["git", "-C", str(target), "rev-parse", "--git-common-dir"],
            text=True, stderr=subprocess.DEVNULL).strip()
    except Exception:  # noqa: BLE001 — git 없음·非 repo 모두 폴백
        return fallback
    if not out:
        return fallback
    common = Path(out)
    if not common.is_absolute():
        common = target / common
    common = common.resolve()
    # 통상 <repo>/.git · bare 는 <repo>.git — 어느 쪽이든 repo 이름으로 환원
    name = common.parent.name if common.name == ".git" else common.name
    if name.endswith(".git"):
        name = name[:-4]
    return name or fallback


def _capsule_policy(target: Path) -> str:
    """캡슐 발신 정책 — .methodology-version 의 capsule_policy 키.

    "restricted": 민감 도메인 repo(예: Class C 확장 repo) — 캡슐 발신 차단.
    기본 "open".
    """
    vinfo = load_version_file(target) or {}
    return str(vinfo.get("capsule_policy") or "open")


def capsule_files(base: Path) -> list[Path]:
    d = base / OUTBOX_DIR
    if not d.is_dir():
        return []
    return sorted(p for p in d.glob("*.md")
                  if not p.name.startswith("_") and CAPSULE_FILE_RE.match(p.name))


def parse_capsule_frontmatter(text: str) -> dict[str, Any]:
    """캡슐 frontmatter 파싱 — 관찰 로그와 동일한 단순 YAML 서브셋."""
    if not text.startswith("---\n"):
        return {}
    try:
        _, frontmatter, _body = text.split("---", 2)
    except ValueError:
        return {}
    out: dict[str, Any] = {}
    current = None
    for raw in frontmatter.splitlines():
        line = raw.rstrip()
        if not line.strip():
            continue
        top = re.match(r"^([a-z_]+):\s*(.*)$", line)
        if top:
            current = top.group(1)
            value = top.group(2).strip()
            out[current] = value.strip('"') if value else []
            continue
        item = re.match(r"^\s+-\s+(.+)$", line)
        if item and current and isinstance(out.get(current), list):
            out[current].append(item.group(1).strip().strip('"'))
    return out


def render_capsule(payload: dict) -> str:
    lines = [
        "---",
        f"id: {payload['id']}",
        f"origin_repo: {payload['origin_repo']}",
        f"type: {payload['type']}",
        f"target: {yaml_scalar(payload['target'])}",
        "refs:",
    ]
    if payload["refs"]:
        for ref in payload["refs"]:
            lines.append(f"  - {yaml_scalar(ref)}")
    else:
        lines[-1] = "refs: []"
    lines.extend([
        f"friction_ref: {payload.get('friction_ref') or 'null'}",
        f"created: {payload['created']}",
        "---",
        "",
        "## 제안",
        payload["summary"],
        "",
        "## 근거",
    ])
    evidence = payload.get("evidence") or []
    if evidence:
        lines.extend(f"- {e}" for e in evidence)
    else:
        lines.append("- (refs 참조 — 원문 정본은 이 repo)")
    lines.append("")
    return "\n".join(lines) + "\n"


def validate_capsule_text(text: str, filename: str, repo: str) -> list[str]:
    """캡슐 형식 검증. filename 은 'YYYY-MM-DD_<slug>.md'."""
    errors: list[str] = []
    meta = parse_capsule_frontmatter(text)
    if not meta:
        return ["frontmatter 없음 — capsule CLI로 생성해야 합니다"]
    for field in ("id", "origin_repo", "type", "target", "created"):
        if not meta.get(field):
            errors.append(f"필수 필드 누락: {field}")
    if meta.get("type") and meta["type"] not in CAPSULE_TYPES:
        errors.append(f"type은 {', '.join(sorted(CAPSULE_TYPES))} 중 하나여야 합니다")
    stem = filename[:-3] if filename.endswith(".md") else filename
    expected_id = f"{repo}__{stem}"
    if meta.get("id") and repo and meta["id"] != expected_id:
        errors.append(f"id는 '<origin_repo>__<파일명 stem>' ({expected_id}) 이어야 합니다")
    try:
        body = text.split("---", 2)[2]
    except IndexError:
        body = ""
    if not body.strip():
        errors.append("본문이 비어있습니다 — 제안 요지 필요")
    if len(body.splitlines()) > CAPSULE_BODY_MAX_LINES:
        errors.append(
            f"본문 {len(body.splitlines())}줄 > {CAPSULE_BODY_MAX_LINES}줄 — "
            "포인터+요약 원칙 위반(원문 덤프 금지). refs로 가리키고 요지만 남기세요")
    return errors


def cmd_capsule(args: argparse.Namespace) -> int:
    """상류행 제안 캡슐 생성 — 1 제안 = 1 캡슐 = 1 파일.

    트리거 규칙(outbox _README): 사용자 명시 요청("방법론에 반영해줘")=의무,
    AI 자발=근거 있을 때만 권장. friction=막힌 사실 / 캡슐=변경 제안.
    """
    repo = _repo_name(METHODOLOGY_ROOT)

    if args.validate:
        path = Path(args.validate)
        errors = validate_capsule_text(read_text(path), path.name, repo)
        if errors:
            for item in errors:
                err(item)
            return 1
        ok(f"capsule valid: {path}")
        return 0

    if not args.slug or not args.summary or not args.target:
        err("capsule 생성에는 --slug, --target, --summary 가 필요합니다")
        return 2
    if not SLUG_RE.match(args.slug):
        err("--slug 는 영문 소문자/숫자/kebab-case 여야 합니다")
        return 2
    if args.type not in CAPSULE_TYPES:
        err(f"--type 은 {', '.join(sorted(CAPSULE_TYPES))} 중 하나여야 합니다")
        return 2

    policy = _capsule_policy(METHODOLOGY_ROOT)
    if policy == "restricted" and not args.allow_restricted:
        err("이 repo는 캡슐 발신 제한(capsule_policy: restricted) — 민감 도메인.")
        err("사람 승인 후 --allow-restricted 로 재호출하되, 민감 내용은 refs로만 가리킬 것.")
        return 1

    date_part = args.date or utc_date()
    stem = f"{date_part}_{args.slug}"
    output = METHODOLOGY_ROOT / OUTBOX_DIR / f"{stem}.md"
    if output.exists() and not args.force:
        err(f"이미 존재합니다: {output.relative_to(METHODOLOGY_ROOT)} (--force 로 덮어쓰기)")
        return 1

    payload = {
        "id": f"{repo}__{stem}",
        "origin_repo": repo,
        "type": args.type,
        "target": args.target,
        "refs": args.ref or [],
        "friction_ref": args.friction_ref,
        "created": utc_stamp(),
        "summary": args.summary,
        "evidence": args.evidence or [],
    }
    content = render_capsule(payload)
    errors = validate_capsule_text(content, output.name, repo)
    if errors:
        for item in errors:
            err(item)
        return 1
    if args.dry_run:
        print(content)
        return 0
    write_text(output, content)
    ok(f"capsule created: {output.relative_to(METHODOLOGY_ROOT)}")
    info("수거는 상류에서 `methodology collect` — 이 파일은 커밋·push까지 해야 origin 경유 수거가 됩니다.")
    return 0


def _ledger_path() -> Path:
    return METHODOLOGY_ROOT / INBOX_DIR / "_ledger.json"


def load_ledger() -> dict:
    p = _ledger_path()
    if not p.exists():
        return {"collected": {}}
    try:
        data = json.loads(read_text(p))
        if isinstance(data, dict) and isinstance(data.get("collected"), dict):
            return data
    except json.JSONDecodeError:
        pass
    return {"collected": {}}


def save_ledger(ledger: dict) -> None:
    p = _ledger_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    write_text(p, json.dumps(ledger, ensure_ascii=False, indent=2, sort_keys=True) + "\n")


def _git_remote_default_ref(path: Path) -> str | None:
    """origin/main 또는 origin/master — 없으면 None."""
    for branch in ("main", "master"):
        try:
            subprocess.check_output(
                ["git", "-C", str(path), "rev-parse", "--verify", "--quiet", f"origin/{branch}"],
                stderr=subprocess.DEVNULL,
            )
            return f"origin/{branch}"
        except subprocess.CalledProcessError:
            continue
        except Exception:
            return None
    return None


def _origin_capsules(path: Path, fetch: bool) -> tuple[dict[str, str], str | None]:
    """origin 기본 브랜치 트리의 outbox 캡슐 {파일명: 내용}. 실패 시 사유 반환."""
    try:
        remotes = subprocess.check_output(
            ["git", "-C", str(path), "remote"], text=True, stderr=subprocess.DEVNULL
        ).split()
    except Exception:
        return {}, "git repo 아님"
    if not remotes:
        return {}, "원격 없음 — 로컬 스캔만"
    if fetch:
        try:
            subprocess.run(
                ["git", "-C", str(path), "fetch", "-q", "origin"],
                check=True, capture_output=True, timeout=60,
            )
        except Exception:
            return {}, "origin fetch 실패 — 로컬 스캔만"
    ref = _git_remote_default_ref(path)
    if ref is None:
        return {}, "origin main/master 없음 — 로컬 스캔만"
    try:
        listed = subprocess.check_output(
            ["git", "-C", str(path), "ls-tree", "-r", "--name-only", ref, "--", str(OUTBOX_DIR)],
            text=True, stderr=subprocess.DEVNULL,
        ).splitlines()
    except subprocess.CalledProcessError:
        return {}, None
    out: dict[str, str] = {}
    for rel in listed:
        name = rel.rsplit("/", 1)[-1]
        if name.startswith("_") or not CAPSULE_FILE_RE.match(name):
            continue
        try:
            out[name] = subprocess.check_output(
                ["git", "-C", str(path), "show", f"{ref}:{rel}"],
                text=True, stderr=subprocess.DEVNULL,
            )
        except subprocess.CalledProcessError:
            continue
    return out, None


def _collect_plan(capsules: dict[str, str], repo: str, ledger: dict) -> tuple[list[tuple[str, str, str]], int]:
    """수거 계획 — (파일명, id, 내용) 신규 목록과 중복 skip 수.

    id 는 frontmatter 우선, 없으면 repo__stem 폴백. 원장에 있으면 skip.
    """
    new_items: list[tuple[str, str, str]] = []
    dup = 0
    for name in sorted(capsules):
        text = capsules[name]
        meta = parse_capsule_frontmatter(text)
        cid = str(meta.get("id") or f"{repo}__{name[:-3]}")
        if cid in ledger.get("collected", {}):
            dup += 1
            continue
        new_items.append((name, cid, text))
    return new_items, dup


def cmd_collect(args: argparse.Namespace) -> int:
    """다운스트림 outbox 캡슐 일괄 수거 — 수동 트리거(상류 전용).

    다운스트림 무변경(읽기 전용). 수거 상태는 상류 원장(_ledger.json)으로만.
    기본 dry-run — --apply 로 실제 적재.
    """
    root = Path(args.root).resolve() if args.root else METHODOLOGY_ROOT.parent
    projects = _discover_downstreams(root)
    if not projects:
        warn(f"다운스트림 없음 — {root} 아래 {VERSION_FILE_NAME} 보유 폴더가 없습니다.")
        return 0
    apply = args.apply
    fetch = not args.no_fetch
    ledger = load_ledger()
    inbox = METHODOLOGY_ROOT / INBOX_DIR

    info(f"collect — root: {root}  ({len(projects)}개)  "
         f"{'APPLY' if apply else 'DRY-RUN'}  {'fetch' if fetch else 'no-fetch(로컬만)'}")
    print()
    print(f"  {'project':22s} {'capsules':>8s} {'new':>4s} {'dup':>4s}  note")
    print(f"  {'-'*22} {'-'*8} {'-'*4} {'-'*4}  {'-'*24}")

    total_new = 0
    coverage_out: list[str] = []
    for p in projects:
        name = p.name
        if _capsule_policy(p) == "restricted":
            print(f"  {name:22.22s} {'-':>8s} {'-':>4s} {'-':>4s}  발신 제한(restricted) — skip")
            continue
        local = {f.name: read_text(f) for f in capsule_files(p)}
        origin, note = _origin_capsules(p, fetch)
        merged = dict(origin)
        merged.update(local)  # 작업트리 우선
        new_items, dup = _collect_plan(merged, name, ledger)
        if note:
            coverage_out.append(f"{name}: {note}")
        print(f"  {name:22.22s} {len(merged):>8d} {len(new_items):>4d} {dup:>4d}  {note or ''}")
        if not apply:
            total_new += len(new_items)
            continue
        for fname, cid, text in new_items:
            dest = inbox / f"{name}__{fname}"
            errors = validate_capsule_text(text, fname, name)
            if errors:
                warn(f"  형식 오류 — 적재하되 트리아지에서 확인: {name}/{fname} ({errors[0]})")
            inbox.mkdir(parents=True, exist_ok=True)
            write_text(dest, text)
            ledger["collected"][cid] = {
                "repo": name, "file": fname, "collected_at": utc_stamp(),
            }
            total_new += 1

    print()
    if apply and total_new:
        save_ledger(ledger)
    if coverage_out:
        for line in coverage_out:
            warn(f"커버리지: {line}")
    ok(f"collect 완료 — 신규 {total_new}건" + ("" if apply else " (dry-run — --apply 로 적재)"))
    if apply and total_new:
        info(f"적재: {INBOX_DIR}/ — 트리아지(유효/이미 반영/만료)·분배는 사람. "
             "커밋은 ship 으로.")
    return 0


def cmd_maincheck(args: argparse.Namespace) -> int:
    """커밋의 기본 브랜치(main) 도달 검증 — METH-120 (전수조사 P1).

    스택-PR이 중간 브랜치로 머지되면 "PR 머지됨"이어도 main에는 코드가 없다
    (6개 repo 실사고: insta-toon 13일 미도달·구버전 배포 등). TODO Done 전이·배포
    판정 전에 이 명령으로 실제 도달을 확인한다. exit 0=전부 도달, 1=미도달 존재.
    """
    target = Path(args.path or ".").resolve()
    if not args.no_fetch:
        try:
            subprocess.run(["git", "-C", str(target), "fetch", "-q", "origin"],
                           check=True, capture_output=True, timeout=60)
        except Exception:
            warn("origin fetch 실패 — 로컬에 캐시된 원격 참조 기준으로 검사(신선도 주의)")
    ref = _git_remote_default_ref(target)
    if ref is None:
        err("origin main/master 참조를 찾을 수 없음 — 원격 미설정이거나 fetch 필요")
        return 1
    shas = args.sha or ["HEAD"]
    failed = 0
    for s in shas:
        try:
            resolved = subprocess.check_output(
                ["git", "-C", str(target), "rev-parse", "--verify", "--quiet", s],
                text=True, stderr=subprocess.DEVNULL).strip()
        except subprocess.CalledProcessError:
            err(f"  {s}: 해석 불가한 커밋/참조")
            failed += 1
            continue
        reached = subprocess.run(
            ["git", "-C", str(target), "merge-base", "--is-ancestor", resolved, ref],
            capture_output=True).returncode == 0
        if reached:
            ok(f"  {s} ({resolved[:8]}) → {ref} 도달 ✓")
        else:
            err(f"  {s} ({resolved[:8]}) → {ref} 미도달 ✗")
            failed += 1
    if failed:
        err(f"maincheck 실패 — {failed}건 미도달. PR이 main으로 머지됐는지 `gh pr view`로 확인.")
        err("스택-PR 금지 — 앞 PR 머지 후 main에서 새로 분기(CLAUDE.md §2). "
            "미도달 상태로 TODO Done 처리 금지.")
        return 1
    ok(f"maincheck 통과 — {len(shas)}건 전부 {ref} 도달.")
    return 0


# ─── land — 머지 착지 (METH-133) ────────────────────────────────────────────

# Class B/C 자동 트리거 경로·패턴 (CLAUDE.md §3). fail-closed:
# 하나라도 걸리면 자동 머지를 *거부*하고 사람을 부른다.
# 오탐(사람 호출)은 싸고, 미탐(무검토 머지)은 비싸다 — 비대칭을 그대로 반영.
# 판정은 **경로만** 본다 — 파일 내용은 스캔하지 않는다(METH-142 에서 명시 결정).
# 캡슐 `icons__2026-08-22_land-classifier-cries-wolf` 가 «용어별 순증(added−removed)
# 기준 콘텐츠 판정»을 제안했다. 근거는 강했다 — 개행 0개 단일 라인 JSON 산출물이
# 한 글자 변경에도 전 코퍼스가 추가된 줄로 잡혀 PR #355·#356·#381 에서 3연속 오탐했고,
# 그 «또 오탐» 학습 때문에 #381 의 진짜 신규 가격(유상 럭키드로우 12,000원)을 통과시킬
# 뻔했다. **그래도 채택하지 않는다**: 이 판정기의 신뢰는 단순함에서 나온다 — 경로 목록은
# 사람이 눈으로 검증할 수 있지만, 내용 판정은 임계값·토큰화·예외의 축을 새로 만들고
# 그 축이 틀리면 «조용한 미탐»이 된다. 내용 판단은 Class B/C 로 올려 **사람이 보는**
# 현 설계가 이미 맡고 있다. 오탐은 여기서 줄이되(METH-138·139 의 `plan` 정련,
# METH-141 의 자산 제외) 방식은 경로에 머문다. 이 결정을 뒤집으려면 ADR 을 먼저 쓴다.
BACKGROUND_LABEL = "백그라운드 작업·스케줄러·큐"
CLASS_BC_PATTERNS: list[tuple[str, str]] = [
    # (설명, 정규식 — repo 상대경로에 대해 검사)
    ("DB 마이그레이션·스키마", r"(^|/)(migrations?|prisma)/|\.sql$|schema\.(prisma|sql)$"),
    ("인증·인가", r"(^|/)(auth|authz|authentication|authorization|session|middleware|permissions?|rbac|roles?)[./_-]"),
    # `plan` 만 규칙이 다르다 — 나머지 여섯 낱말과 달리 요금제 밖에서도 흔한 수식어라,
    # 같은 경계 `[./_-]` 를 주면 기획 낱말을 통째로 문다. icons 실측: 단독 `plan` 으로
    # 2502 경로 중 **824개** 오탐(레포의 1/3) — `50_apps/plan-viewer/` 아래 모든 변경이
    # Class B 로 걸려 그 앱은 자동 머지가 영구 불가능했다. 판별자로서 죽은 상태였다.
    # 그래서 plan 은 셋 중 하나일 때만 건다.
    #   ① 과금 낱말과 붙은 복합어 — `plan_pricing`·`plan-tier`(다른 대안은 못 잡는다)
    #   ② **복수형** 파일명·세그먼트 — `plans.ts`·`plans/`(요금제 목록의 관용 표기)
    # 단수 `plan.md`·`app/plan/` 은 뺀다 — 기획 용법이 지배적이다(실측 2건 전부 기획).
    # 이 조합이 icons 에서 824 → 2 로 줄고, 남은 2건은 전부 진짜 `checkout/` 이다.
    ("과금·결제·가격",
     r"(^|/)(billing|payment|pricing|checkout|invoice|subscription)s?[./_-]"
     r"|(^|/)plans?[._-](pricing|price|billing|tier|quota)"
     r"|(^|/)plans[./]"),
    ("외부 API 계약", r"(^|/)(openapi|swagger)|\.proto$|(^|/)api[-_]?contract"),
    (BACKGROUND_LABEL, r"(^|/)(cron|scheduler|queue|worker|job)s?[./_-]"),
    ("CI·배포 파이프라인", r"^\.github/workflows/|(^|/)(Dockerfile|docker-compose|vercel\.json|fly\.toml)$"),
    ("법무·정책·공개 메시지", r"(^|/)(legal|policy|privacy|terms|compliance)[./_-]"),
]


# 표현용 바이너리 자산 — 경로 트리거에서 제외한다.
# 트리거는 «경로 단어»로 위험을 추정하는데, 이미지·영상·폰트는 그 경로에 놓여 있어도
# 스키마·인증·과금·계약 «로직»을 바꿀 수 없다. icons 실측: 인증 트리거 적중 25건 중
# 16건이 `public/gallery/auth-*.jpg` 갤러리 스크린샷이었다 — 재촬영 PR 마다 Class B.
# **문서 확장자(.pdf·.md·.docx·.json 등)는 일부러 넣지 않는다** — `legal/terms.pdf`
# 처럼 정책·약관·가격을 실제로 담는 파일이라 Class C 판정 대상으로 남아야 한다.
ASSET_EXTS: frozenset[str] = frozenset({
    ".jpg", ".jpeg", ".png", ".gif", ".webp", ".avif", ".bmp", ".tiff", ".ico", ".svg",
    ".mp4", ".webm", ".mov", ".avi", ".mp3", ".wav", ".ogg",
    ".woff", ".woff2", ".ttf", ".otf", ".eot",
})


# 날짜 산출물·관찰 로그 — 실행되는 코드도, 배포되는 정책도 아니다. ai-icons 실측:
# 스냅샷에 둔 `worker.py` 가 «백그라운드 작업» 트리거에 걸려 Class B 로 거부됐다(METH-149).
CLASS_SCAN_EXCLUDED_PREFIXES: tuple[str, ...] = ("40_dev/snapshots/", "50_resources/ai_observations/")


# 화면 라우트 세그먼트 — «백그라운드» 트리거에서만 제외한다.
# App Router 는 폴더 이름이 곧 URL 이라 `app/budget/reviews/queue/page.tsx` 의 `queue` 는
# 작업 큐가 아니라 «검토 대기 목록» 화면 주소다. lifeManager 실측(PR #324): 그 화면의
# 저장 버튼만 바꾼 PR 이 Class B 로 거부됐다. 제외 조건은 전부 맞아야 한다(하나라도 아니면 건다):
#   ① 낱말이 `app/` 아래 **폴더 세그먼트**에서만 걸린다 — `app/` 앞 경로·파일명에서 걸리면 그대로 건다
#   ② `app/api/` 밖이고 파일이 `route.*` 가 아니다 — `app/api/cron/route.ts` 는 진짜 스케줄 진입점
#   ③ 그 폴더에 `page.*` 가 실제로 있다 — 화면이라는 증거. 못 찾으면(삭제 포함) 건다(fail-closed)
_APP_ROUTE_RE = re.compile(r"^(?P<head>(?:.*/)?app/)(?!api/)(?:.*/)(?P<file>[^/]+)$")
_PAGE_FILES: tuple[str, ...] = ("page.tsx", "page.jsx", "page.ts", "page.js", "page.mdx")


def _is_screen_route_segment(target: Path, path: str, pattern: str) -> bool:
    """`path` 가 건 낱말이 화면 라우트 폴더 이름일 뿐인가 — 위 주석의 ①②③."""
    m = _APP_ROUTE_RE.match(path)
    if not m:
        return False
    head, name = m.group("head"), m.group("file")
    if re.match(r"route\.[cm]?[jt]sx?$", name, re.IGNORECASE):
        return False
    if re.search(pattern, head, re.IGNORECASE) or re.search(pattern, name, re.IGNORECASE):
        return False
    folder = (target / path).parent
    return any((folder / page).is_file() for page in _PAGE_FILES)


def _is_asset(path: str) -> bool:
    """표현용 바이너리 자산인가 — 확장자만 본다(경로 위치와 무관)."""
    return Path(path).suffix.lower() in ASSET_EXTS


def _classify_change(target: Path, base_ref: str, head_ref: str = "HEAD") -> list[tuple[str, str]]:
    """base..head 변경 경로에서 Class B/C 트리거를 찾는다.

    반환: [(트리거 설명, 걸린 경로), ...] — 비어 있으면 Class A로 간주.
    """
    try:
        out = subprocess.check_output(
            ["git", "-C", str(target), "diff", "--name-only", f"{base_ref}...{head_ref}"],
            text=True, stderr=subprocess.DEVNULL,
        )
    except subprocess.CalledProcessError:
        return [("변경 경로 조회 실패 — 자동 판정 불가", "(unknown)")]
    hits: list[tuple[str, str]] = []
    for path in (p.strip() for p in out.splitlines() if p.strip()):
        if _is_asset(path):
            continue  # 자산은 로직을 바꾸지 않는다 — ASSET_EXTS 주석 참조
        if path.startswith(CLASS_SCAN_EXCLUDED_PREFIXES):
            continue  # 날짜 산출물·관찰 로그 — CLASS_SCAN_EXCLUDED_PREFIXES 주석 참조
        for label, pattern in CLASS_BC_PATTERNS:
            if not re.search(pattern, path, re.IGNORECASE):
                continue
            if label == BACKGROUND_LABEL and _is_screen_route_segment(target, path, pattern):
                continue  # 화면 주소일 뿐 — _is_screen_route_segment 주석 참조
            hits.append((label, path))
            break
    return hits


def _excluded_assets(target: Path, base_ref: str, head_ref: str = "HEAD") -> list[str]:
    """트리거 검사에서 자산으로 제외된 경로 — land 가 «무엇을 안 봤는지» 밝히기 위함."""
    try:
        out = subprocess.check_output(
            ["git", "-C", str(target), "diff", "--name-only", f"{base_ref}...{head_ref}"],
            text=True, stderr=subprocess.DEVNULL,
        )
    except subprocess.CalledProcessError:
        return []
    return [p.strip() for p in out.splitlines()
            if p.strip() and _is_asset(p.strip())
            and any(re.search(pat, p.strip(), re.IGNORECASE) for _, pat in CLASS_BC_PATTERNS)]


def _todo_change_class(target: Path, ids: set[str]) -> list[tuple[str, str]]:
    """PR 이 가리키는 TODO 항목 중 change-class 가 B/C 인 것 — [(ID, 클래스)] (METH-149).

    경로 트리거는 영문 경로 단어만 본다. drip-chat-planning 실측: TODO change-class C 항목을
    담은 기획 PR 다수가 한글 파일명이라 전부 Class A 로 자동 머지됐다. 사람이 TODO 에 적어 둔 클래스가 경로 추정보다 정확하다.
    """
    texts = []
    for src in (["show", "origin/main:TODO.md"], ["show", "origin/master:TODO.md"]):
        try:
            texts.append(subprocess.check_output(["git", "-C", str(target), *src], text=True,
                                                 stderr=subprocess.DEVNULL))
            break
        except Exception:  # noqa: BLE001
            continue
    tp = target / "TODO.md"
    if tp.exists():
        texts.append(read_text(tp))
    hits: dict[str, str] = {}
    for text in texts:
        for block in re.split(r"(?=^###\s)", text, flags=re.MULTILINE):
            m = re.match(r"^###\s+(?:~~)?([A-Z][A-Z0-9]*-\d+)\b", block)
            if not m or m.group(1).upper() not in ids:
                continue
            cm = re.search(r"change-class\W*([ABC])\b", block)
            if cm and cm.group(1) in "BC":
                hits[m.group(1).upper()] = cm.group(1)
    return sorted(hits.items())


def _pr_todo_ids(pr: dict, branch: str) -> set[str]:
    """PR 제목·브랜치 이름에 적힌 TODO ID — 커밋 본문은 보지 않는다(기록 PR 의 언급까지 막지 않도록)."""
    text = f"{pr.get('title', '')} {branch}"
    return {f"{a.upper()}-{b}" for a, b in re.findall(r"(?<![A-Za-z0-9])([A-Za-z][A-Za-z0-9]*)-(\d+)\b", text)}


def _pr_for_branch(target: Path, branch: str) -> dict | None:
    """현재 브랜치의 열린 PR 정보 — gh 없거나 PR 없으면 None."""
    try:
        out = subprocess.check_output(
            ["gh", "pr", "view", branch, "--json",
             "number,state,mergeable,baseRefName,title,url"],
            cwd=str(target), text=True, stderr=subprocess.DEVNULL,
        )
        return json.loads(out)
    except Exception:  # noqa: BLE001 — gh 미설치·PR 없음 모두 "판정 불가"
        return None


def _failed_jobs_zero_steps(target: Path, pr_number: int) -> tuple[int, int, bool]:
    """실패 체크 중 «잡 스텝 0개»인 것의 수와 billing 사유 여부 — (0스텝 수, 실패 수, billing).

    러너가 잡을 집기 전에 PR 머지 참조가 사라지면(main 이 1~2분마다 움직이는 병렬 환경)
    잡은 스텝 0개·로그 없음으로 실패한다 — 내용 오류가 아니라 경합이다(icons #907: 6회 연속).
    CI 결제가 끊겨 아예 안 돌 때도 같은 모양이고 annotations 에 billing 이 찍힌다(#8).
    """
    try:
        out = subprocess.check_output(
            ["gh", "pr", "checks", str(pr_number), "--json", "name,state,link"],
            cwd=str(target), text=True, stderr=subprocess.DEVNULL)
        rows = json.loads(out)
    except Exception:  # noqa: BLE001
        return (0, 0, False)
    bad = {"FAILURE", "ERROR", "CANCELLED", "TIMED_OUT", "ACTION_REQUIRED"}
    failed = [r for r in rows if str(r.get("state", "")).upper() in bad]
    zero = 0
    billing = False
    for r in failed:
        m = re.search(r"/job/(\d+)", r.get("link") or "")
        if not m:
            continue
        try:
            job = json.loads(subprocess.check_output(
                ["gh", "api", f"repos/{{owner}}/{{repo}}/actions/jobs/{m.group(1)}"],
                cwd=str(target), text=True, stderr=subprocess.DEVNULL))
        except Exception:  # noqa: BLE001
            continue
        if not job.get("steps"):
            zero += 1
        try:
            ann = subprocess.check_output(
                ["gh", "api", f"repos/{{owner}}/{{repo}}/check-runs/{m.group(1)}/annotations"],
                cwd=str(target), text=True, stderr=subprocess.DEVNULL)
            if re.search(r"billing|payment|spending limit", ann, re.IGNORECASE):
                billing = True
        except Exception:  # noqa: BLE001
            pass
    return (zero, len(failed), billing)


def _blocked_has_ci_decision(target: Path) -> bool:
    """TODO `## Blocked` 에 CI 결제·인프라 사유의 PM 판정 항목이 있는가 (local-ci 의 전제)."""
    tp = target / "TODO.md"
    if not tp.exists():
        return False
    m = re.search(r"^##\s+Blocked\s*$\n(.*?)(?=^##\s|\Z)", read_text(tp), re.MULTILINE | re.DOTALL)
    body = m.group(1) if m else ""
    return bool(re.search(r"CI.*(결제|billing|인프라|infra)|(결제|billing).*CI", body, re.IGNORECASE))


def _local_ci_replicate(target: Path) -> list[str]:
    """CI 단계를 로컬에서 그대로 재현 — 실패 목록 반환(빈 목록 = 통과)."""
    fails: list[str] = []
    meth = target / "60_tools" / "methodology.py"
    def run(label: str, cmd: list[str]) -> None:
        rc = subprocess.run(cmd, cwd=str(target), capture_output=True).returncode
        print(f"  local-ci · {label}: {'통과' if rc == 0 else f'실패(rc={rc})'}")
        if rc != 0:
            fails.append(label)
    run("manifest-check", ["python3", str(meth), "manifest-check"])
    run("wrap --strict --read-only", ["python3", str(meth), "wrap", "--strict", "--read-only"])
    for f in sorted((target / "50_resources" / "ai_observations").glob("*.md")):
        if f.name.startswith("_"):
            continue
        errs = validate_observation_file(f)
        if errs:
            fails.append(f"observe validate: {f.name}")
            print(f"  local-ci · observe validate {f.name}: 실패 — {errs[0]}")
    tests = sorted((target / "tests").glob("test_*.py"))
    for f in tests:
        run(f"tests/{f.name}", ["python3", str(f)])
    return fails


def _pr_checks_failing(target: Path, pr_number: int) -> list[str] | None:
    """실패한 CI 체크 이름 목록. None = 체크 정보 조회 불가(판정 불가)."""
    try:
        out = subprocess.check_output(
            ["gh", "pr", "checks", str(pr_number), "--json", "name,state"],
            cwd=str(target), text=True, stderr=subprocess.DEVNULL,
        )
        rows = json.loads(out)
    except Exception:  # noqa: BLE001
        return None
    bad = {"FAILURE", "ERROR", "CANCELLED", "TIMED_OUT", "ACTION_REQUIRED"}
    return [r.get("name", "?") for r in rows if str(r.get("state", "")).upper() in bad]


def _required_checks(target: Path) -> list[str]:
    """`.methodology-version` 의 `required_checks` — land 가 반드시 통과를 볼 체크 이름 (METH-151 D5)."""
    vf = target / VERSION_FILE_NAME
    try:
        data = json.loads(read_text(vf)) if vf.exists() else {}
    except Exception:  # noqa: BLE001
        return []
    req = data.get("required_checks") or []
    return [str(r) for r in req if str(r).strip()]


def _required_checks_missing(target: Path, pr_number: int, required: list[str]) -> list[str] | None:
    """필수 체크 중 SUCCESS 가 아닌(없음 포함) 것. None = 조회 불가."""
    try:
        out = subprocess.check_output(
            ["gh", "pr", "checks", str(pr_number), "--json", "name,state"],
            cwd=str(target), text=True, stderr=subprocess.DEVNULL)
        rows = json.loads(out)
    except Exception:  # noqa: BLE001
        return None
    return _missing_required(rows, required)


def _missing_required(rows: list[dict], required: list[str]) -> list[str]:
    """순수 판정 — 체크 행 목록에서 필수 이름이 전부 SUCCESS 인지."""
    ok_states = {"SUCCESS", "PASS"}
    passed = {r.get("name") for r in rows if str(r.get("state", "")).upper() in ok_states}
    return [name for name in required if name not in passed]


def _pr_checks_pending(target: Path, pr_number: int) -> list[str]:
    """아직 끝나지 않은 체크 이름 목록."""
    try:
        out = subprocess.check_output(
            ["gh", "pr", "checks", str(pr_number), "--json", "name,state"],
            cwd=str(target), text=True, stderr=subprocess.DEVNULL,
        )
        rows = json.loads(out)
    except Exception:  # noqa: BLE001
        return []
    pend = {"PENDING", "QUEUED", "IN_PROGRESS", "WAITING", "REQUESTED"}
    return [r.get("name", "?") for r in rows if str(r.get("state", "")).upper() in pend]


def _pr_merge_info(target: Path, pr_num: int | str) -> tuple[str | None, str | None]:
    """PR 의 (state, merge commit SHA) — gh 조회 실패 시 (None, None).

    squash 머지는 새 SHA 를 만들므로 브랜치 원본 SHA 로는 maincheck 가 영원히
    미도달이다. 머지 판정·도달 확인은 이 API 값으로 한다(METH-137).
    """
    try:
        out = subprocess.check_output(
            ["gh", "pr", "view", str(pr_num), "--json", "state,mergeCommit"],
            cwd=str(target), text=True, stderr=subprocess.DEVNULL,
        )
        data = json.loads(out)
        commit = data.get("mergeCommit") or {}
        state = str(data.get("state") or "").upper() or None
        return state, (commit.get("oid") or None)
    except Exception:  # noqa: BLE001 — gh 미설치·네트워크 모두 "판정 불가"
        return None, None


def cmd_land(args: argparse.Namespace) -> int:
    """PR 머지 → main 도달 확인 → 브랜치 정리까지의 '착지' — METH-133.

    ship 이 *떠나보냄*(commit·push)이라면 land 는 *착지*다. 수거 캡슐
    invest-ops__2026-07-31_land-command-post-merge 의 설계를 채택했다.

    단계:
      1) 현재 브랜치의 PR 식별
      2) Class 판정 — Class B/C 트리거 경로면 자동 머지 거부(사람 호출)
      3) CI green 기계 확인 — 실패 0건, 진행 중 0건
      4) gh pr merge --squash --delete-branch
      5) 기본 브랜치 체크아웃 + pull
      6) maincheck — main 도달 기계 확인
    어느 단계든 판정 불가면 *진행하지 않는다*(fail-closed).
    """
    target = Path(args.path or ".").resolve()

    branch = subprocess.check_output(
        ["git", "-C", str(target), "branch", "--show-current"], text=True
    ).strip()
    if not branch:
        err("DETACHED HEAD — land 불가.")
        return 1

    base_ref = _git_remote_default_ref(target)
    if base_ref is None:
        err("origin main/master 참조를 찾을 수 없음.")
        return 1
    default_branch = base_ref.rsplit("/", 1)[-1]
    if branch == default_branch:
        err(f"현재 브랜치가 기본 브랜치({default_branch}) — land 는 작업 브랜치에서 실행한다.")
        return 1

    # 1) PR 식별
    info("land: 1/6 — PR 식별")
    pr = _pr_for_branch(target, branch)
    if pr is None:
        err(f"브랜치 {branch} 의 PR 을 찾을 수 없음(gh 미설치이거나 PR 미생성).")
        err("`gh pr create` 로 PR 을 먼저 연 뒤 재실행.")
        return 1
    pr_num = pr.get("number")
    if str(pr.get("state", "")).upper() == "MERGED":
        ok(f"  PR #{pr_num} 이미 머지됨 — 머지 단계 skip, 도달 확인만 진행")
    else:
        print(f"  PR #{pr_num} · base={pr.get('baseRefName')} · {pr.get('url')}")
    if pr.get("baseRefName") and pr["baseRefName"] != default_branch:
        err(f"PR base 가 {pr['baseRefName']} — 기본 브랜치({default_branch})가 아니다. "
            "스택-PR 금지(METH-120): 중간 브랜치로 머지되면 main 미도달이 된다.")
        return 1

    # 2) Class 판정 — fail-closed. 이미 머지된 PR 이면 판정 대상이 없다 — 게이트는 «자동 머지»를
    # 막는 장치이고, 사람이 머지한 Class B/C PR 도 도달 확인·기록(ADR-006 D2)은 받아야 한다(METH-151).
    already_merged = str(pr.get("state", "")).upper() == "MERGED"
    info("land: 2/6 — Class 판정 (Class B/C 자동 머지 금지)" + (" — skip (이미 머지됨)" if already_merged else ""))
    hits = [] if already_merged else _classify_change(target, base_ref)
    if hits:
        err(f"Class B/C 트리거 {len(hits)}건 — 자동 머지 거부. 사람 검토가 필요하다.")
        seen: set[str] = set()
        for label, path in hits:
            if label not in seen:
                err(f"  - {label}")
                seen.add(label)
            err(f"      {path}")
        err("CLAUDE.md §3: 근거·영향 범위·롤백 계획·리스크를 PR 에 남기고 사람이 머지한다.")
        return 2
    todo_hits = [] if already_merged else _todo_change_class(target, _pr_todo_ids(pr, branch))
    if todo_hits:
        err(f"TODO change-class B/C 항목을 가리키는 PR — 자동 머지 거부: "
            + ", ".join(f"{i}(Class {c})" for i, c in todo_hits))
        err("경로 트리거가 비어도 사람이 TODO 에 적은 클래스가 우선한다. 승인 근거를 PR 에 남기고 사람이 머지한다.")
        return 2
    skipped = [] if already_merged else _excluded_assets(target, base_ref)
    if skipped:
        print(f"  · 자산 {len(skipped)}건은 트리거 검사 제외(이미지·영상·폰트) — "
              f"예: {skipped[0]}")
    if not already_merged:
        print("  ✓ Class B/C 트리거 없음 — Class A")

    if str(pr.get("state", "")).upper() != "MERGED":
        # 2b) DIRTY — main 이 움직여 머지 참조를 못 만드는 상태. 1회 자동 해소 (METH-147 #1③).
        # 병렬 세션이 몇 분 간격으로 머지하면 열린 PR 이 매번 DIRTY 가 되고 CI 가 시작조차 안 된다
        # (icons #687: 리베이스 4회, 50분). origin/base 를 머지해 재푸시하고 CI 를 다시 돈다.
        if str(pr.get("mergeable", "")).upper() == "CONFLICTING" and not args.dry_run:
            base = pr.get("baseRefName") or "main"
            warn(f"PR 이 DIRTY(base 와 충돌) — origin/{base} 자동 머지 1회 시도")
            subprocess.run(["git", "-C", str(target), "fetch", "-q", "origin", base], capture_output=True)
            mg = subprocess.run(["git", "-C", str(target), "merge", "--no-edit", f"origin/{base}"],
                                capture_output=True, text=True)
            if mg.returncode != 0:
                subprocess.run(["git", "-C", str(target), "merge", "--abort"], capture_output=True)
                err("자동 머지 충돌 — 사람이 해소해야 한다(라이브 파일이면 지침 30 §6: 일괄 ours 금지, checkpoint 는 prepend).")
                return 1
            ps = subprocess.run(["git", "-C", str(target), "push", "-q"], capture_output=True, text=True)
            if ps.returncode != 0:
                # 결과를 버리면 «재푸시 완료» 거짓 보고 뒤 같은 DIRTY 를 무한 반복한다(ai-icons 로컬 패치
                # b71ff23b3 의 상류 반영, METH-149). pre-push 훅이 막은 경우가 흔하다.
                err(f"머지 커밋 push 실패 — 로컬에만 머지됐다: {(ps.stderr or '').strip()[:300]}")
                err("훅 거부면 그 메시지대로 고친 뒤 `git push` 후 land 재실행.")
                return 1
            err("origin 머지·재푸시 완료 — CI 가 새로 돈다. 한 사이클(≥2분) 뒤 land 를 재실행하라.")
            return 1
        # 3) CI green
        info("land: 3/6 — CI green 확인")
        if args.local_ci:
            # CI 가 결제·인프라 사유로 아예 안 돌 때의 규율화된 경로 (METH-147 #8).
            # `--no-ci-check` 와 달리 (a) PM 판정 증거(TODO Blocked) (b) CI 단계 로컬 재현 통과를 요구한다.
            if not _blocked_has_ci_decision(target):
                err("--local-ci 는 TODO `## Blocked` 에 CI 결제·인프라 사유의 PM 판정 항목이 있을 때만 — 없으면 거부.")
                return 1
            zero, nfail, billing = _failed_jobs_zero_steps(target, pr_num)
            print(f"  CI 상태: 실패 {nfail}건 중 스텝 0개 {zero}건 · billing annotation {'있음' if billing else '없음'}")
            fails = _local_ci_replicate(target)
            if fails:
                err(f"로컬 재현 실패 {len(fails)}건 — 머지 거부: {', '.join(fails[:5])}")
                return 1
            print("  ✓ 로컬 재현 전부 통과 — CI 없이 머지(근거는 PR 코멘트에 남긴다)")
            subprocess.run(["gh", "pr", "comment", str(pr_num), "--body",
                            "land --local-ci: CI 미실행(결제·인프라, PM 판정 TODO Blocked) — 로컬 재현 통과: manifest-check · wrap --strict --read-only · observe validate 전수 · tests/*.py"],
                           cwd=str(target), capture_output=True)
        elif not args.no_ci_check:
            pending = _pr_checks_pending(target, pr_num)
            if pending:
                err(f"진행 중인 체크 {len(pending)}건 — 완료 후 재실행: {', '.join(pending[:5])}")
                return 1
            failing = _pr_checks_failing(target, pr_num)
            if failing is None:
                err("CI 체크 정보를 읽을 수 없음 — 판정 불가라 머지하지 않는다. "
                    "`gh pr checks` 로 수동 확인 후 --no-ci-check 로 재실행.")
                return 1
            if failing:
                zero, nfail, billing = _failed_jobs_zero_steps(target, pr_num)
                if nfail and zero == nfail:
                    # 내용 오류가 아니다 — 러너가 잡기 전에 머지 참조가 사라진 경합(또는 CI 부재).
                    err(f"실패 체크 {nfail}건이 전부 «잡 스텝 0개·로그 없음» — 내용 오류가 아니라 **경합/CI 부재**다.")
                    if billing:
                        err("  annotations 에 billing — CI 가 안 도는 상태. PM 판정을 TODO Blocked 에 박제한 뒤 `land --local-ci`.")
                    else:
                        err("  main 이 움직여 머지 참조가 사라졌을 가능성 — 재푸시하지 말고 CI 한 사이클(≥2분) 뒤 재실행. "
                            "푸시 간격이 CI 1회보다 짧으면 매 푸시가 앞 실행을 죽인다.")
                    return 1
                err(f"실패한 체크 {len(failing)}건 — 머지 거부: {', '.join(failing)}")
                err("가드의 '통과'는 약해도 '거부'는 강하다 — 고치고 재실행.")
                return 1
            print("  ✓ 실패 체크 0건")
            required = _required_checks(target)
            if required:
                missing = _required_checks_missing(target, pr_num, required)
                if missing is None:
                    err("필수 체크 조회 불가 — 판정 불가라 머지하지 않는다.")
                    return 1
                if missing:
                    # icons-ax 실측: 테스트 CI 없이 프리뷰 배포 체크만 있어도 «실패 0» 이었다(METH-151 D5).
                    err(f"필수 체크 미통과·부재 {len(missing)}건 — 머지 거부: {', '.join(missing)}")
                    return 1
                print(f"  ✓ 필수 체크 {len(required)}건 전부 통과")
            else:
                warn("  required_checks 미지정 — 체크 종류를 가리지 않고 «실패 0» 만 봤다. "
                     "`.methodology-version` 에 테스트 체크 이름을 등록하라(METH-151 D5).")
        else:
            warn("  --no-ci-check — CI 검증 생략(무검증 머지)")

        # 4) 머지
        info("land: 4/6 — merge")
        if args.dry_run:
            ok(f"  DRY-RUN — 여기서 `gh pr merge {pr_num} --squash --delete-branch` 를 실행한다.")
            return 0
        # CI 가 검사한 커밋 = 머지되는 커밋. 체크 확인 뒤 누가 push 하면 검사 안 된 커밋이 섞인다
        # (팀 repo 관행 `--match-head-commit`, METH-149). 로컬에 미푸시 커밋이 있어도 여기서 멈춘다.
        head_sha = subprocess.check_output(["git", "-C", str(target), "rev-parse", "HEAD"], text=True).strip()
        rc = subprocess.call(
            ["gh", "pr", "merge", str(pr_num), "--squash", "--delete-branch", "--match-head-commit", head_sha],
            cwd=str(target),
        )
        if rc != 0:
            # gh 종료코드만으로는 '머지 실패'와 '머지 성공 + 로컬 정리 실패'를 구분할
            # 수 없다 — --delete-branch 의 로컬 checkout 이 worktree 점유 등으로
            # 죽어도 rc≠0 이다. 오진 상태로 재시도하면 이중 머지를 부른다.
            # (캡슐 gamblescan__2026-08-18_land-merge-error-misreport)
            state, _sha = _pr_merge_info(target, pr_num)
            if state != "MERGED":
                err(f"머지 실패 — 충돌·권한·보호 규칙을 확인. (PR 상태: {state or '조회 불가'})")
                err(f"  PR head 가 로컬 HEAD({head_sha[:8]})와 다르면(미푸시·타인 push) 동기화 후 CI 를 다시 기다린다.")
                return 1
            warn("  머지는 성공 — 로컬 정리(브랜치 삭제·체크아웃)만 실패. 재머지 금지, 동기화로 진행.")
    else:
        info("land: 3/6 — CI green 확인 — skip (이미 머지됨)")
        info("land: 4/6 — merge — skip (이미 머지됨)")

    # 5) 기본 브랜치 동기화 — checkout 실패(worktree 점유 등)를 침묵시키지 않는다
    if getattr(args, "no_sync", False):
        info(f"land: 5/6 — {default_branch} 동기화 skip (--no-sync)")
    else:
        info(f"land: 5/6 — {default_branch} 동기화")
        rc = subprocess.call(["git", "-C", str(target), "checkout", "-q", default_branch])
        if rc != 0:
            warn(f"{default_branch} 체크아웃 실패 — 다른 worktree 가 점유 중일 수 있다.")
            warn(f"  점유 worktree 에서 `git pull --ff-only` 로 동기화하거나 land --no-sync 로 재실행.")
        else:
            rc = subprocess.call(["git", "-C", str(target), "pull", "--ff-only", "-q"])
            if rc != 0:
                warn("pull --ff-only 실패 — 로컬 기본 브랜치가 갈라져 있을 수 있음. 수동 확인.")

    # 6) main 도달 기계 확인 — squash 머지는 새 SHA 를 만들므로 원본 브랜치 SHA 가
    # 아니라 merge commit SHA 로 판정한다 (maincheck 의 fetch 가 해당 오브젝트를 가져온다)
    info("land: 6/6 — maincheck (main 도달)")
    _state, merge_sha = _pr_merge_info(target, pr_num)
    check_sha = merge_sha or subprocess.check_output(
        ["git", "-C", str(target), "rev-parse", "HEAD"], text=True
    ).strip()
    if merge_sha is None:
        warn("merge commit SHA 조회 불가 — HEAD 로 대체 판정(동기화 실패 상태면 미도달로 나올 수 있음).")
    rc = subprocess.call([sys.executable, str(Path(__file__).resolve()),
                          "maincheck", check_sha, "--path", str(target)])
    if rc != 0:
        err("main 도달 미확인 — TODO Done 전이 금지.")
        return 1

    # 머지 기록 커밋은 만들지 않는다 — Done 전이·HANDOFF 한 줄은 그 PR 안에 실려 함께 도달한다
    # (METH-152 D1, ADR-007 — ADR-006 D2 대체). main 의 TODO 만 사실이다.
    ok(f"land 완료 — PR #{pr_num} 이 {default_branch} 에 도달(squash {check_sha[:8]}). "
       "PR 에 실린 TODO Done 표기도 함께 도달했다.")
    return 0


def _pending_capsule_counts(root: Path) -> tuple[int, int]:
    """다운스트림 outbox의 미수거(원장 기준) 캡슐 총계 — (건수, repo 수). 로컬 스캔만."""
    ledger = load_ledger()
    total = 0
    repos = 0
    for p in _discover_downstreams(root):
        merged = {f.name: read_text(f) for f in capsule_files(p)}
        new_items, _dup = _collect_plan(merged, p.name, ledger)
        if new_items:
            total += len(new_items)
            repos += 1
    return total, repos


# ─── 마이그레이션 ───────────────────────────────────────────────────────────


def list_migrations() -> list[tuple[str, str, Path]]:
    """(from_version, to_version, path) 리스트, 버전 순서로 정렬."""
    mig_dir = METHODOLOGY_ROOT / "migrations"
    if not mig_dir.exists():
        return []
    out = []
    for p in mig_dir.glob("v*_to_v*.py"):
        m = re.match(r"^(v[\d.]+)_to_(v[\d.]+)\.py$", p.name)
        if m:
            out.append((m.group(1), m.group(2), p))
    out.sort(key=lambda x: _ver_key(x[0]))
    return out


def _ver_key(v: str) -> tuple[int, ...]:
    return tuple(int(x) for x in v.lstrip("v").split("."))


def find_migration_chain(from_v: str, to_v: str) -> list[tuple[str, str, Path]]:
    """from_v → to_v로 가는 마이그레이션 체인."""
    all_mig = list_migrations()
    chain = []
    cur = from_v
    while cur != to_v:
        nxt = next(((f, t, p) for f, t, p in all_mig if f == cur), None)
        if not nxt:
            break
        chain.append(nxt)
        cur = nxt[1]
        if _ver_key(cur) >= _ver_key(to_v):
            break
    return chain


def run_migration(target: Path, mig_path: Path, dry_run: bool) -> None:
    spec = importlib.util.spec_from_file_location(mig_path.stem, mig_path)
    if not spec or not spec.loader:
        err(f"failed to load migration {mig_path}")
        return
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    if not hasattr(mod, "migrate"):
        err(f"migration {mig_path.name} has no migrate(target, dry_run) function")
        return
    mod.migrate(target, dry_run=dry_run)


# ─── 동작: copy_path / merge_path ───────────────────────────────────────────

# 재귀 복사에서 항상 제외 — 생성/캐시 산출물 (방법론 자산이 아님).
# _start 가 shared_paths 라 _start/.cache/dashboard.html 같은 빌드 캐시가
# 프로젝트로 전파되어 추적되면 dashboard 서버 재생성 → git pull 영구 차단됨.
COPY_EXCLUDE_DIRS = {".cache", "__pycache__", ".git"}
COPY_EXCLUDE_FILES = {".DS_Store"}
COPY_EXCLUDE_SUFFIXES = {".pyc"}


def _excluded_from_copy(rel: Path) -> bool:
    if any(part in COPY_EXCLUDE_DIRS for part in rel.parts):
        return True
    if rel.name in COPY_EXCLUDE_FILES:
        return True
    return rel.suffix in COPY_EXCLUDE_SUFFIXES


_INIT_PATH_EXCLUDE_RE = [re.compile(p) for p in MANIFEST.get("init_path_excludes", [])]


def _init_meta_leak_skip(base_rel: str) -> Callable[[Path], bool] | None:
    """init_paths 항목(base_rel) 복사 시 메타-방법론 실 운영 기록을 걸러내는 skip 함수.

    MANIFEST.init_path_excludes 패턴을 "{base_rel}/{file_rel}" 전체 경로에 매칭한다.
    패턴이 하나도 없으면 None (필터 없이 전체 복사).
    """
    if not _INIT_PATH_EXCLUDE_RE:
        return None

    def _skip(rel: Path) -> bool:
        full = f"{base_rel}/{rel.as_posix()}"
        return any(p.match(full) for p in _INIT_PATH_EXCLUDE_RE)

    return _skip


def copy_path(
    src: Path,
    dst: Path,
    dry_run: bool,
    *,
    prune: bool = False,
    skip: Callable[[Path], bool] | None = None,
    prune_report: list[Path] | None = None,
) -> int:
    """src → dst 재귀 복사. prune=True면 src에 없는 파일을 dst에서 제거.

    skip(rel) 이 True를 반환하는 파일(rel은 src 기준 상대 경로)은 복사·prune 모두에서 제외.

    prune_report 가 주어지면, *상류(src)에 없는* dst 파일(= prune 후보)의 상대 경로를 거기에
    append 한다. prune=False 여도 후보는 수집만 하고 삭제하지 않는다 — 다운스트림 고유 파일을
    조용히 지우지 않고 호출자가 경고·결정하게 하기 위함(METH-046).

    반환: 변경된 파일 수 (생성/덮어쓰기/삭제 모두 포함)
    """
    changes = 0
    if src.is_file():
        if not dst.exists() or read_text(src) != read_text(dst) if src.suffix in {".md", ".json", ".py", ".yaml", ".yml", ".sh"} else (not dst.exists() or src.read_bytes() != dst.read_bytes()):
            changes = 1
            if not dry_run:
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)
        return changes

    if not src.is_dir():
        return 0

    for sp in src.rglob("*"):
        if sp.is_dir():
            continue
        rel = sp.relative_to(src)
        if _excluded_from_copy(rel):
            continue
        if skip and skip(rel):
            continue
        dp = dst / rel
        same = dp.exists() and dp.is_file() and sp.read_bytes() == dp.read_bytes()
        if not same:
            changes += 1
            if not dry_run:
                dp.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(sp, dp)

    # prune 후보 = dst 에 있으나 src(상류)에 없는 파일. prune=True면 삭제, 아니면 보존(보고만).
    if dst.is_dir() and (prune or prune_report is not None):
        src_files = {
            sp.relative_to(src)
            for sp in src.rglob("*")
            if sp.is_file() and not _excluded_from_copy(sp.relative_to(src))
        }
        for dp in dst.rglob("*"):
            if not dp.is_file():
                continue
            rel = dp.relative_to(dst)
            if _excluded_from_copy(rel):
                continue  # 캐시/생성물은 방법론이 관리 안 함 — prune 대상 제외
            if skip and skip(rel):
                continue  # init-path-exclude 대상도 prune 제외
            if rel not in src_files:
                if prune_report is not None:
                    prune_report.append(rel)
                if prune:
                    changes += 1
                    if not dry_run:
                        dp.unlink()
    return changes


def merge_managed_file(src: Path, dst: Path, dry_run: bool) -> dict:
    if not dst.exists():
        # 프로젝트에 아예 없으면 통째로 복사
        if not dry_run:
            shutil.copy2(src, dst)
        return {"copied_new": True, "replaced": 0, "untouched": 0, "deprecated": [], "added": []}
    src_text = read_text(src)
    dst_text = read_text(dst)
    new_text, stats = merge_managed(src_text, dst_text)
    if new_text != dst_text and not dry_run:
        write_text(dst, new_text)
    stats["changed"] = new_text != dst_text
    return stats


# ─── 안전망: excluded_paths 검증 ────────────────────────────────────────────


def assert_excluded_paths_safe() -> None:
    """MANIFEST.excluded_paths가 shared/init_paths/init_files와 겹치지 않는지 검증.

    겹치면 즉시 fail — 메타-방법론 등 격리되어야 하는 경로가
    실수로 주입 대상에 추가된 사고를 차단한다.
    """
    excluded = set(MANIFEST.get("excluded_paths", []))
    if not excluded:
        return

    def violates(path: str) -> str | None:
        for ex in excluded:
            if path == ex or path.startswith(ex + "/"):
                return ex
        return None

    offenders: list[tuple[str, str]] = []
    for rel in MANIFEST["shared_paths"]:
        ex = violates(rel)
        if ex:
            offenders.append((f"shared_paths:{rel}", ex))
    for rel in MANIFEST["init_paths"]:
        ex = violates(rel)
        if ex:
            offenders.append((f"init_paths:{rel}", ex))
    for src_rel, dst_rel, _ in MANIFEST["init_files"]:
        for tag, p in (("init_files.src", src_rel), ("init_files.dst", dst_rel)):
            ex = violates(p)
            if ex:
                offenders.append((f"{tag}:{p}", ex))

    if offenders:
        err("MANIFEST excluded_paths 위반 — 다음 경로가 격리 디렉터리 안에 있습니다:")
        for where, ex in offenders:
            err(f"  {where}  ⊂  {ex}/")
        err("70_meta/ 같은 메타-방법론 자산이 외부 프로젝트에 주입되면 안 됩니다.")
        raise SystemExit(3)


# ─── .gitignore 전파 ────────────────────────────────────────────────────────
#
# .gitignore 는 MANIFEST 자산이 아니라서 init/sync 가 프로젝트로 전파하지 않았다.
# 그 결과 적용 프로젝트가 방법론 생성물(dashboard.html, _start/.cache/ 등)을
# 추적하게 되고, dashboard 서버가 그 파일을 재생성하면 git pull 이 영구 차단됐다.
# 아래 블록은 마커 사이만 idempotent 하게 갱신/추가하므로 앱 고유 규칙은 보존된다.
#
# 주의: .ai/wrap-state.json 은 설계상 *추적 대상* (라이브 파일 sha256 baseline 을
# 동일 commit 에 패키징해야 wrap 콘텐츠 해시 검증이 성립) — 무시 목록에 넣지 않는다.

GITIGNORE_BLOCK_START = "# >>> methodology managed (마커 사이 수정 금지) >>>"
GITIGNORE_BLOCK_END = "# <<< methodology managed <<<"
GITIGNORE_MANAGED_LINES = [
    "# 방법론 생성 산출물 — 추적 금지 (대시보드/캐시는 로컬 자동 재생성)",
    "dashboard.html",
    "_start/.cache/",
    "__pycache__/",
    "*.pyc",
    ".DS_Store",
]


def ensure_gitignore(target: Path, dry_run: bool) -> bool:
    """프로젝트 .gitignore 에 방법론 생성물 무시 블록을 idempotent 하게 보장.

    앱 고유 규칙은 건드리지 않고 마커 블록만 갱신/추가. 반환: 변경 여부.
    """
    gi = target / ".gitignore"
    block = "\n".join([GITIGNORE_BLOCK_START, *GITIGNORE_MANAGED_LINES, GITIGNORE_BLOCK_END])
    if gi.exists():
        text = read_text(gi)
        if GITIGNORE_BLOCK_START in text and GITIGNORE_BLOCK_END in text:
            pre = text.split(GITIGNORE_BLOCK_START, 1)[0]
            post = text.split(GITIGNORE_BLOCK_END, 1)[1]
            new_text = pre + block + post
        else:
            sep = "" if text == "" or text.endswith("\n") else "\n"
            new_text = text + sep + "\n" + block + "\n"
        if new_text == text:
            return False
    else:
        new_text = block + "\n"
    if not dry_run:
        write_text(gi, new_text)
    return True


# ─── 명령: init ─────────────────────────────────────────────────────────────


def cmd_init(args: argparse.Namespace) -> int:
    assert_excluded_paths_safe()
    target = Path(args.path).resolve()
    label = args.label or target.name
    mode = args.type
    today = str(date.today())

    dry_run = bool(getattr(args, "dry_run", False))
    if getattr(args, "into_existing", False):
        return _init_into_existing(target, label, mode, today, dry_run)
    if dry_run:
        err("--dry-run 은 --into-existing 과 함께만 쓴다.")
        return 1

    if target.exists() and any(target.iterdir()):
        err(f"target {target} is not empty")
        err("이미 코드가 있는 저장소면: init <path> --into-existing  (먼저 --dry-run 으로 계획 확인)")
        err("이미 방법론을 적용한 곳이면: sync")
        return 1

    target.mkdir(parents=True, exist_ok=True)
    info(f"init: {target}  label={label}  type={mode}")

    # 1) shared_paths 복사
    for rel in MANIFEST["shared_paths"]:
        src = METHODOLOGY_ROOT / rel
        dst = target / rel
        if src.exists():
            n = copy_path(src, dst, dry_run=False)
            ok(f"shared    {rel}  ({n} files)")

    # 2) init_paths 복사 (v0 스켈레톤)
    # — init_path_excludes로 본 저장소 자신의 메타 운영 기록(domain: meta)은
    #   걸러낸다. 그 기록은 v0 스켈레톤이 아니라 ADR-002가 격리 대상으로
    #   규정한 "메타-방법론 자산"이며, 적용 프로젝트로 새면 안 된다.
    for rel in MANIFEST["init_paths"]:
        src = METHODOLOGY_ROOT / rel
        dst = target / rel
        if src.exists():
            n = copy_path(src, dst, dry_run=False, skip=_init_meta_leak_skip(rel))
            ok(f"scaffold  {rel}  ({n} files)")

    # 3) init_files (치환 적용)
    for src_rel, dst_rel, sub in MANIFEST["init_files"]:
        src = METHODOLOGY_ROOT / src_rel
        dst = target / dst_rel
        if not src.exists():
            warn(f"init_file missing in source: {src_rel}")
            continue
        content = read_text(src)
        if sub:
            content = substitute(content, label, mode, today)
        write_text(dst, content)
        ok(f"file      {dst_rel}")

    # 4) .github/PULL_REQUEST_TEMPLATE.md (있으면)
    pr_src = METHODOLOGY_ROOT / ".github" / "PULL_REQUEST_TEMPLATE.md"
    if pr_src.exists():
        write_text(target / ".github" / "PULL_REQUEST_TEMPLATE.md", read_text(pr_src))
        ok("file      .github/PULL_REQUEST_TEMPLATE.md")

    # 5) fullstack 시 src/, tests/
    if mode == "fullstack":
        (target / "src").mkdir(exist_ok=True)
        (target / "tests" / "unit").mkdir(parents=True, exist_ok=True)
        (target / "tests" / "integration").mkdir(parents=True, exist_ok=True)
        ok("dir       src/, tests/")

    # 6) .gitignore — 방법론 생성물 무시 블록 보장
    if ensure_gitignore(target, dry_run=False):
        ok("gitignore .gitignore  (방법론 생성물 무시 블록)")

    # 7) .methodology-version
    write_version_file(target, label)
    ok(f"version   {VERSION_FILE_NAME} → {METHODOLOGY_VERSION}")

    info("done. 다음:")
    print("  cd", target)
    print("  python3 60_tools/generate-dashboard.py --serve   # 대시보드 확인")
    print(f"  방법론 갱신 시: python3 {METHODOLOGY_ROOT}/60_tools/methodology.py sync --apply")
    return 0


# ─── 명령: init --into-existing (METH-113) ──────────────────────────────────
#
# 이미 코드가 있는 저장소에 방법론을 얹는다. 원칙은 하나다. 있던 파일은 덮어쓰지 않는다.
# 예외는 둘이다. 규칙 문서(CLAUDE.md, AGENTS.md)는 옮긴 뒤 새 파일에서 연결하고,
# .gitignore 는 관리 블록만 덧붙인다.

EXISTING_RULES_DIR = "00_briefs/reference"
EXISTING_RULES_NAMES = {"CLAUDE.md": "project-rules", "AGENTS.md": "project-rules-agents"}
PROJECT_RULES_HEADING = "## Project Rules"
CODE_DIR_NAMES = (
    "src", "app", "apps", "packages", "lib", "libs", "cmd", "internal", "pkg",
    "server", "client", "backend", "frontend", "web", "api", "services",
)
TEST_DIR_NAMES = ("tests", "test", "__tests__", "e2e", "spec", "specs")


def _existing_dirs(target: Path, names: tuple[str, ...]) -> list[str]:
    return [n for n in names if (target / n).is_dir()]


def _copy_keep_existing(
    src: Path,
    dst: Path,
    dry_run: bool,
    skip: Callable[[Path], bool] | None = None,
) -> tuple[int, list[Path]]:
    """src 를 dst 로 복사하되 이미 있는 파일은 건드리지 않는다.

    반환: (새로 만든 파일 수, 내용이 달라서 그대로 둔 dst 파일 목록)
    """
    if src.is_file():
        pairs = [(src, dst)]
    else:
        pairs = []
        for sp in sorted(src.rglob("*")):
            rel = sp.relative_to(src)
            if sp.is_dir() or _excluded_from_copy(rel) or (skip and skip(rel)):
                continue
            pairs.append((sp, dst / rel))
    created, kept = 0, []
    for sp, dp in pairs:
        if dp.exists() or dp.is_symlink():
            if not dp.is_file() or sp.read_bytes() != dp.read_bytes():
                kept.append(dp)
            continue
        created += 1
        if not dry_run:
            dp.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(sp, dp)
    return created, kept


def _free_rules_path(target: Path, stem: str, taken: set[Path]) -> Path:
    base = target / EXISTING_RULES_DIR
    cand, n = base / f"{stem}.md", 2
    while cand.exists() or cand in taken:
        cand, n = base / f"{stem}-{n}.md", n + 1
    return cand


def _relocate_existing_rules(target: Path, dry_run: bool) -> list[tuple[str, str]]:
    """기존 CLAUDE.md, AGENTS.md 를 참고 폴더로 옮긴다. 반환: (원래 이름, 옮긴 상대 경로)."""
    moved: list[tuple[str, str]] = []
    taken: set[Path] = set()
    for name, stem in EXISTING_RULES_NAMES.items():
        old = target / name
        if old.is_symlink():
            warn(f"rules     {name} 는 심볼릭 링크({os.readlink(old)}). 링크를 풀고 새 파일로 바꾼다")
            if not dry_run:
                old.unlink()
            continue
        if not old.is_file():
            continue
        dst = _free_rules_path(target, stem, taken)
        taken.add(dst)
        if not dry_run:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(old), str(dst))
        rel = dst.relative_to(target).as_posix()
        moved.append((name, rel))
        ok(f"rules     {name} → {rel}  (내용 그대로 옮김)")
    return moved


def _project_rules_section(moved: list[tuple[str, str]]) -> str:
    lines = [
        "",
        PROJECT_RULES_HEADING,
        "",
        "방법론 적용 전부터 이 저장소에서 쓰던 규칙이다. 작업 전에 아래 파일을 읽는다.",
        "위 운영 규칙과 어긋나는 내용이 있으면 임의로 고르지 말고 사용자에게 확인한다.",
        "",
    ]
    lines += [f"@{rel}" for _, rel in moved]
    return "\n".join(lines) + "\n"


def _write_init_files_into_existing(
    target: Path, label: str, mode: str, today: str,
    moved: list[tuple[str, str]], dry_run: bool,
) -> list[Path]:
    """init_files 를 쓴다. 규칙 문서는 새로 쓰고 옮긴 문서를 연결한다. 나머지는 있으면 둔다."""
    kept: list[Path] = []
    for src_rel, dst_rel, sub in MANIFEST["init_files"]:
        src, dst = METHODOLOGY_ROOT / src_rel, target / dst_rel
        if not src.exists():
            warn(f"init_file missing in source: {src_rel}")
            continue
        is_rules = dst_rel in EXISTING_RULES_NAMES
        if not is_rules and (dst.exists() or dst.is_symlink()):
            kept.append(dst)
            continue
        content = substitute(read_text(src), label, mode, today) if sub else read_text(src)
        if is_rules and moved:
            content = content.rstrip("\n") + "\n" + _project_rules_section(moved)
        if not dry_run:
            write_text(dst, content)
        ok(f"file      {dst_rel}" + ("  (기존 규칙 연결)" if is_rules and moved else ""))
    return kept


def _make_code_dirs_into_existing(target: Path, mode: str, dry_run: bool) -> None:
    if mode != "fullstack":
        return
    code = _existing_dirs(target, CODE_DIR_NAMES)
    tests = _existing_dirs(target, TEST_DIR_NAMES)
    if code:
        info(f"dir       src/ 생략 (이미 있는 코드 폴더: {', '.join(code)})")
    else:
        if not dry_run:
            (target / "src").mkdir(exist_ok=True)
        ok("dir       src/")
    if tests:
        info(f"dir       tests/ 생략 (이미 있는 테스트 폴더: {', '.join(tests)})")
    else:
        if not dry_run:
            (target / "tests" / "unit").mkdir(parents=True, exist_ok=True)
            (target / "tests" / "integration").mkdir(parents=True, exist_ok=True)
        ok("dir       tests/")


def _report_into_existing(target: Path, kept: list[Path], moved: list[tuple[str, str]], dry_run: bool) -> None:
    if kept:
        warn(f"그대로 둔 기존 파일 {len(kept)}개. 방법론 파일과 자리가 겹친다:")
        for p in kept[:20]:
            warn(f"  {p.relative_to(target).as_posix()}")
        if len(kept) > 20:
            warn(f"  ... 외 {len(kept) - 20}개")
        warn("shared 경로와 겹친 파일은 다음 sync 가 덮어쓴다. 지킬 내용이면 먼저 다른 자리로 옮긴다.")
    if dry_run:
        info("dry-run. 아무것도 쓰지 않았다. 적용하려면 --dry-run 을 뺀다.")
        return
    info("done. 다음:")
    print("  1. CLAUDE.md, AGENTS.md 맨 위 Project Settings 를 채운다")
    if moved:
        print(f"  2. 옮긴 규칙 문서({', '.join(rel for _, rel in moved)})에서 운영 규칙과 겹치는 내용을 줄인다")
    print("  3. 브랜치에서 PR 로 올린다. CI 워크플로가 새로 들어가므로 Class B, 사람이 머지한다")
    print("  4. 격리 워크트리에서 ship 하려면 그 워크트리에 의존성을 먼저 설치한다 (타입 검사가 돈다)")


def _init_into_existing(target: Path, label: str, mode: str, today: str, dry_run: bool) -> int:
    if not target.is_dir():
        err(f"{target} 폴더가 없다. 새 프로젝트면 --into-existing 없이 init 한다.")
        return 1
    if (target / VERSION_FILE_NAME).exists():
        err(f"{VERSION_FILE_NAME} 가 이미 있다. 적용된 저장소는 sync 로 갱신한다.")
        return 1

    info(f"init --into-existing: {target}  label={label}  type={mode}  {'DRY-RUN' if dry_run else 'APPLY'}")
    kept: list[Path] = []

    # 1) 규칙 문서를 먼저 옮긴다. 아래 복사 단계가 참고 폴더를 채우기 전에 자리를 잡는다.
    moved = _relocate_existing_rules(target, dry_run)

    # 2) shared_paths, init_paths. 없는 파일만 만든다.
    for kind, key in (("shared", "shared_paths"), ("scaffold", "init_paths")):
        for rel in MANIFEST[key]:
            src = METHODOLOGY_ROOT / rel
            if not src.exists():
                continue
            skip = _init_meta_leak_skip(rel) if key == "init_paths" else None
            n, k = _copy_keep_existing(src, target / rel, dry_run, skip)
            kept += k
            ok(f"{kind:9s} {rel}  ({n} new, {len(k)} kept)")

    # 3) init_files
    kept += _write_init_files_into_existing(target, label, mode, today, moved, dry_run)

    # 4) PR 템플릿
    pr_src = METHODOLOGY_ROOT / ".github" / "PULL_REQUEST_TEMPLATE.md"
    if pr_src.exists():
        n, k = _copy_keep_existing(pr_src, target / ".github" / "PULL_REQUEST_TEMPLATE.md", dry_run)
        kept += k
        if n:
            ok("file      .github/PULL_REQUEST_TEMPLATE.md")

    # 5) 코드 폴더, 6) .gitignore, 7) 버전 파일
    _make_code_dirs_into_existing(target, mode, dry_run)
    if ensure_gitignore(target, dry_run=dry_run):
        ok("gitignore .gitignore  (기존 규칙 유지, 관리 블록만 추가)")
    if not dry_run:
        write_version_file(target, label)
    ok(f"version   {VERSION_FILE_NAME} → {METHODOLOGY_VERSION}")

    _report_into_existing(target, kept, moved, dry_run)
    return 0


# ─── 명령: sync ─────────────────────────────────────────────────────────────


def cmd_sync(args: argparse.Namespace) -> int:
    assert_excluded_paths_safe()
    target = Path(args.path or ".").resolve()
    apply = args.apply
    dry = not apply

    vinfo = load_version_file(target)
    if not vinfo:
        err(f"{VERSION_FILE_NAME} 없음 — 이 폴더는 methodology init으로 만든 프로젝트가 아닙니다.")
        err("처음 적용한다면: 60_tools/methodology.py init <path> 또는 빈 .methodology-version 파일 만들고 재시도")
        return 2

    cur_v = vinfo.get("methodology_version", "v0.0")
    target_v = args.target or METHODOLOGY_VERSION
    info(f"sync: {target}  ({cur_v} → {target_v})  {'DRY-RUN' if dry else 'APPLY'}")

    # 1) 마이그레이션 실행
    chain = find_migration_chain(cur_v, target_v)
    if cur_v != target_v and not chain:
        warn(f"마이그레이션 경로 없음: {cur_v} → {target_v}. 직접 적용으로 진행.")
    for f, t, p in chain:
        info(f"migrate   {f} → {t}  ({p.name})")
        run_migration(target, p, dry_run=dry)

    # 2) shared_paths: 항상 덮어쓰기.
    #    단, 상류에 없는 다운스트림 고유 파일은 *기본 보존* — `--prune` 명시 시에만 삭제(METH-046).
    #    (예전엔 shared 디렉터리를 무조건 mirror 해서 적용 프로젝트의 고유 지침/문서가 조용히 삭제됐다.)
    total_changes = 0
    do_prune = getattr(args, "prune", False)
    preserved: list[str] = []
    for rel in MANIFEST["shared_paths"]:
        src = METHODOLOGY_ROOT / rel
        dst = target / rel
        if not src.exists():
            continue
        report: list[Path] = [] if src.is_dir() else None
        n = copy_path(
            src, dst, dry_run=dry,
            prune=(do_prune and src.is_dir()),
            prune_report=report,
        )
        if n:
            total_changes += n
            tag = "would update" if dry else "updated"
            ok(f"shared    {tag:13s} {rel}  ({n} files)")
        for r in report or []:
            line = f"{rel}/{r.as_posix()}"
            if do_prune:
                warn(f"shared    {'would delete' if dry else 'deleted':13s} {line}  (상류에 없음 — prune)")
            else:
                preserved.append(line)
    if preserved:
        warn(f"보존: 상류에 없는 다운스트림 고유 파일 {len(preserved)}개 — 삭제 안 함 (정리하려면 --prune):")
        for line in preserved[:15]:
            warn(f"  {line}")
        if len(preserved) > 15:
            warn(f"  ... 외 {len(preserved) - 15}개")

    # 3) managed_files: 마커 머지
    for rel in MANIFEST["managed_files"]:
        src = METHODOLOGY_ROOT / rel
        dst = target / rel
        if not src.exists():
            continue
        stats = merge_managed_file(src, dst, dry_run=dry)
        if stats.get("copied_new"):
            ok(f"managed   created {rel}")
            total_changes += 1
        elif stats.get("changed"):
            tag = "would merge" if dry else "merged"
            msg = f"managed   {tag:13s} {rel}  (replaced={stats['replaced']}, added={len(stats['added'])}, deprecated={len(stats['deprecated'])})"
            ok(msg)
            if stats["deprecated"]:
                warn(f"          deprecated 블록 (확인 필요): {', '.join(stats['deprecated'])}")
            total_changes += 1
        else:
            info(f"managed   unchanged   {rel}")

    # 4) .gitignore — 방법론 생성물 무시 블록 보장 (마커 블록만 갱신)
    if ensure_gitignore(target, dry_run=dry):
        total_changes += 1
        tag = "would update" if dry else "updated"
        ok(f"gitignore {tag:13s} .gitignore  (방법론 생성물 무시 블록)")

    # 5) 버전 파일 갱신
    if not dry:
        write_version_file(target, vinfo.get("project_label"))
        ok(f"version   {VERSION_FILE_NAME} → {target_v}")
    else:
        info(f"version   would set {VERSION_FILE_NAME} → {target_v}")

    if dry:
        info(f"총 {total_changes}개 변경 예정. 적용하려면 --apply")
    else:
        ok(f"sync 완료. 총 {total_changes}개 파일 변경.")

    # 5) sibling worktree 처리
    # 구조 마이그레이션이 있었거나 명시적 --include-worktrees 면 같은 repo 의
    # 다른 worktree 에도 sync 를 자동 전파. 그렇지 않으면 *경고만* 표시.
    siblings = _git_sibling_worktrees(target)
    if siblings:
        has_migration = bool(chain)
        include_wt = (
            args.include_worktrees
            if getattr(args, "include_worktrees", None) is not None
            else has_migration  # 마이그레이션 시 기본 True
        )
        if getattr(args, "main_only", False):
            include_wt = False

        force_wt_migration = getattr(args, "force_worktree_migration", False)
        if include_wt:
            info(f"sibling worktree {len(siblings)}개 검토 ({'마이그레이션 자동' if has_migration else '명시 --include-worktrees'})")
            synced, skipped = 0, []
            for wt in siblings:
                safe, reason = _worktree_sync_safety(wt, target_v, force_wt_migration)
                if not safe:
                    skipped.append((wt, reason))
                    continue
                info(f"  → sync worktree: {wt}")
                sub_args = argparse.Namespace(
                    apply=apply,
                    target=args.target,
                    path=str(wt),
                    include_worktrees=False,
                    main_only=True,
                    force_worktree_migration=force_wt_migration,
                    prune=do_prune,
                )
                cmd_sync(sub_args)
                synced += 1
            if skipped:
                warn(f"worktree {len(skipped)}개 skip (안전 가드):")
                for wt, reason in skipped:
                    warn(f"  {Path(wt).name}: {reason}")
                if any("마이그레이션" in r for _, r in skipped):
                    warn("  강제 마이그레이션: --force-worktree-migration "
                         "(stale 브랜치 폴더 구조까지 변경 — 권장 안 함)")
            ok(f"worktree 처리 완료 — sync {synced}, skip {len(skipped)}")
        else:
            warn(f"sibling worktree {len(siblings)}개 발견 — sync 미적용:")
            for wt in siblings[:5]:
                warn(f"  {wt}")
            if len(siblings) > 5:
                warn(f"  ... 외 {len(siblings)-5}개")
            warn("일괄 적용: --include-worktrees (마이그레이션 있으면 기본 True)")
    return 0


def _worktree_sync_safety(
    wt: Path, target_v: str, force_migration: bool
) -> tuple[bool, str]:
    """worktree 에 sync 를 적용해도 안전한지 판정.

    skip 조건 (churn·데이터 꼬임 방지):
      1. 미커밋 변경 존재 → sync churn 이 진행 중 작업 위에 쌓임
      2. 구조 마이그레이션 유발 (worktree 버전 < target) → stale feature
         브랜치에 폴더 rename 강제. --force-worktree-migration 으로만 허용.
    """
    # 1) dirty 검사
    try:
        st = subprocess.check_output(
            ["git", "-C", str(wt), "status", "--porcelain"],
            text=True, stderr=subprocess.DEVNULL,
        ).strip()
        if st:
            n = len(st.splitlines())
            return False, f"미커밋 {n}건 — 진행 중 작업 위에 sync 안 함"
    except Exception:
        return False, "git status 실패 — 안전상 skip"

    # 2) 구조 마이그레이션 유발 검사
    vinfo = load_version_file(wt)
    cur_v = (vinfo or {}).get("methodology_version", "v0.0")
    if cur_v != target_v:
        chain = find_migration_chain(cur_v, target_v)
        if chain and not force_migration:
            return False, (
                f"마이그레이션 유발 ({cur_v}→{target_v}) — "
                f"stale 브랜치 폴더 구조 변경 위험"
            )
    return True, ""


def _git_sibling_worktrees(target: Path) -> list[Path]:
    """target 이 속한 git repo 의 다른 worktree 들 (target 자신 제외)."""
    try:
        out = subprocess.check_output(
            ["git", "-C", str(target), "worktree", "list", "--porcelain"],
            text=True,
            stderr=subprocess.DEVNULL,
        )
    except Exception:
        return []
    paths: list[Path] = []
    for line in out.splitlines():
        if line.startswith("worktree "):
            wt = Path(line[len("worktree "):].strip()).resolve()
            if wt != target.resolve() and (wt / VERSION_FILE_NAME).exists():
                paths.append(wt)
    return paths


# ─── 명령: sync-all (관리 다운스트림 일괄) ───────────────────────────────────

DEFAULT_BRANCHES = {"main", "master"}


def _git_current_branch(path: Path) -> str | None:
    """path 의 현재 브랜치. git repo 가 아니면 None."""
    try:
        out = subprocess.check_output(
            ["git", "-C", str(path), "rev-parse", "--abbrev-ref", "HEAD"],
            text=True, stderr=subprocess.DEVNULL,
        ).strip()
        return out or None
    except Exception:
        return None


def _git_dirty_count(path: Path) -> int:
    """미커밋 변경 개수. git repo 가 아니거나 실패 시 0."""
    try:
        out = subprocess.check_output(
            ["git", "-C", str(path), "status", "--porcelain"],
            text=True, stderr=subprocess.DEVNULL,
        ).strip()
        return len(out.splitlines()) if out else 0
    except Exception:
        return 0


def _discover_downstreams(root: Path) -> list[Path]:
    """root 바로 아래에서 .methodology-version 을 가진 프로젝트 폴더 수집.

    방법론 원본(METHODOLOGY_ROOT) 자신은 제외한다. 이름순 정렬.
    버전 파일에 `"retired": true` 가 있는 폴더는 목록에서 뺀다 — 원격이 사라졌거나
    더는 관리하지 않는 프로젝트. 폴더 자신이 표시를 갖고 있어 상류에 이름을 적지 않는다.
    """
    found: list[Path] = []
    try:
        children = sorted(root.iterdir())
    except OSError:
        return found
    for child in children:
        if not child.is_dir() or child.resolve() == METHODOLOGY_ROOT:
            continue
        if (child / VERSION_FILE_NAME).exists() and not _is_retired(child):
            found.append(child)
    return found


def _is_retired(path: Path) -> bool:
    """버전 파일의 `"retired": true` 여부. 파일이 깨졌으면 퇴역으로 보지 않는다(목록에 남겨 드러낸다)."""
    try:
        data = json.loads((path / VERSION_FILE_NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return isinstance(data, dict) and data.get("retired") is True


SYNC_ACTIVE_DAYS = 30
_SYNC_SUBJECT_RE = re.compile(r"방법론 sync|methodology sync", re.IGNORECASE)


def _recent_work_commits(path: Path, days: int = SYNC_ACTIVE_DAYS) -> int | None:
    """최근 days 일 내 «작업» 커밋 수 — 방법론 sync 커밋은 활동으로 치지 않는다 (METH-152 D2, ADR-007).

    모든 브랜치·원격 추적 ref 를 본다(피처 브랜치 작업도 활동). git repo 가 아니면 None.
    """
    try:
        out = subprocess.check_output(
            ["git", "-C", str(path), "log", "--all", f"--since={days} days ago", "--pretty=%s"],
            text=True, stderr=subprocess.DEVNULL,
        )
    except Exception:
        return None
    return sum(1 for line in out.splitlines() if line.strip() and not _SYNC_SUBJECT_RE.search(line))


def _dormant_reason(state: dict, args: argparse.Namespace) -> str | None:
    """휴면 다운스트림이면 건너뛸 이유 — 읽는 세션이 없는 repo 에 전파하지 않는다 (METH-152 D2).

    휴면 repo 는 다음 세션의 boot 가 버전 차이를 알릴 때 그 repo 에서 sync 한다.
    """
    if getattr(args, "include_dormant", False):
        return None
    if state.get("active") == 0:
        days = getattr(args, "active_days", None) or SYNC_ACTIVE_DAYS
        return f"휴면 — 최근 {days}일 작업 커밋 0 (--include-dormant 로 강제)"
    return None


def _find_upstream_root(target: Path) -> Path | None:
    """다운스트림에서 방법론 원본 폴더를 찾는다 — 환경변수, 없으면 형제·사촌 `methodology/`."""
    env = os.environ.get("METHODOLOGY_UPSTREAM")
    cands: list[Path] = [Path(env).expanduser()] if env else []
    for base in (target.parent, target.parent.parent):
        cands.append(base / "methodology")
        try:
            cands.extend(sorted(c / "methodology" for c in base.iterdir() if c.is_dir()))
        except OSError:
            pass
    for c in cands:
        if (c / "60_tools" / "methodology.py").exists() and (c / META_ROOT).is_dir() \
                and not (c / VERSION_FILE_NAME).exists() and c.resolve() != target.resolve():
            return c.resolve()
    return None


def _upstream_behind_notice(target: Path) -> str | None:
    """이 다운스트림이 상류보다 뒤처졌으면 알림 문구 (boot 용, METH-152 D2). 판정 불가면 None."""
    applied = (load_version_file(target) or {}).get("upstream_commit")
    if not applied or applied == "unknown":
        return None
    up = _find_upstream_root(target)
    if up is None:
        return None
    try:
        head = subprocess.check_output(["git", "-C", str(up), "rev-parse", "HEAD"],
                                       text=True, stderr=subprocess.DEVNULL).strip()
    except Exception:
        return None
    if head.startswith(applied):
        return None
    return (f"방법론 상류가 앞서 있다 (적용 {applied} → 상류 {head[:7]}) — "
            f"이 repo 에서 `python3 {up}/60_tools/methodology.py sync --apply --path .`")


def _downstream_state(path: Path) -> dict:
    """한 다운스트림의 sync 판단에 필요한 상태 스냅샷."""
    vinfo = load_version_file(path) or {}
    return {
        "path": path,
        "version": vinfo.get("methodology_version", "?"),
        "applied_commit": vinfo.get("upstream_commit") or "unknown",
        "branch": _git_current_branch(path),
        "dirty": _git_dirty_count(path),
        "outbox": len(capsule_files(path)),
        "active": _recent_work_commits(path),
    }


def _is_behind(state: dict, up_commit: str) -> bool:
    """적용 버전/커밋이 업스트림에 뒤처졌는지."""
    if state["version"] != METHODOLOGY_VERSION:
        return True
    applied = state["applied_commit"]
    return applied != "unknown" and up_commit != "unknown" and applied != up_commit


def _sync_all_skip_reason(state: dict, args: argparse.Namespace) -> str | None:
    """--apply 시 이 다운스트림을 건너뛸 이유. 없으면 None.

    오늘의 교훈 2개를 가드로 박제:
      1. dirty → 진행 중 작업 위에 sync churn 을 쌓지 않는다.
      2. 비-main 브랜치 → 피처 브랜치에 방법론을 흩뿌리는 함정(METH-106) 방지.
    """
    if state["branch"] is None:
        return "git repo 아님 — 안전상 skip"
    if state["dirty"] and not args.include_dirty:
        return f"미커밋 {state['dirty']}건 — 진행 중 작업 보호 (--include-dirty 로 강제)"
    if state["branch"] not in DEFAULT_BRANCHES and not args.allow_nonmain:
        return (f"기본 브랜치 아님 (현재 {state['branch']}) — "
                f"main 체크아웃 후 sync (--allow-nonmain 로 강제)")
    return None


def _print_downstream_table(states: list[dict], up_commit: str) -> None:
    """사전 스캔 표 — 버전·브랜치·dirty·outbox 캡슐·업스트림 대비."""
    print()
    print(f"  {'project':22s} {'version':7s} {'branch':26s} {'dirty':>5s} {'outbox':>6s} {'30d':>4s}  vs-upstream")
    print(f"  {'-'*22} {'-'*7} {'-'*26} {'-'*5} {'-'*6} {'-'*4}  {'-'*11}")
    for s in states:
        state = "behind" if _is_behind(s, up_commit) else "최신 ✓"
        print(f"  {s['path'].name:22.22s} {s['version']:7s} "
              f"{(s['branch'] or '?'):26.26s} {s['dirty']:>5d} {s.get('outbox', 0):>6d} "
              f"{('?' if s.get('active') is None else str(s['active'])):>4s}  {state}")
    total_outbox = sum(s.get("outbox", 0) for s in states)
    if total_outbox:
        warn(f"outbox 캡슐 {total_outbox}건 발견 — 수거는 `methodology collect` (METH-117)")
    print()


def cmd_sync_all(args: argparse.Namespace) -> int:
    root = Path(args.root).resolve() if args.root else METHODOLOGY_ROOT.parent
    apply = args.apply
    projects = _discover_downstreams(root)
    if not projects:
        warn(f"다운스트림 없음 — {root} 아래 {VERSION_FILE_NAME} 보유 폴더가 없습니다.")
        return 0

    up_commit = upstream_commit()
    info(f"sync-all — root: {root}  ({len(projects)}개)  "
         f"{'APPLY' if apply else 'DRY-RUN'}")
    states = [_downstream_state(p) for p in projects]
    days = getattr(args, "active_days", None) or SYNC_ACTIVE_DAYS
    if days != SYNC_ACTIVE_DAYS:
        for s in states:
            s["active"] = _recent_work_commits(s["path"], days)
    _print_downstream_table(states, up_commit)

    processed, skipped = [], []
    for s in states:
        name = s["path"].name
        dormant = _dormant_reason(s, args)   # dry-run 에서도 건너뛴다 — 미리보기가 실제와 같게
        if dormant:
            warn(f"skip  {name}: {dormant}")
            skipped.append((name, dormant))
            continue
        if apply:
            reason = _sync_all_skip_reason(s, args)
            if reason:
                warn(f"skip  {name}: {reason}")
                skipped.append((name, reason))
                continue
        info(f"──── {name} ────")
        sub = argparse.Namespace(
            apply=apply, target=args.target, path=str(s["path"]),
            include_worktrees=False, main_only=True,
            force_worktree_migration=False, prune=args.prune,
        )
        rc = cmd_sync(sub)
        (processed if rc == 0 else skipped).append(
            name if rc == 0 else (name, f"sync 실패 rc={rc}"))

    print()
    ok(f"sync-all 완료 — 대상 {len(projects)}, 처리 {len(processed)}, skip {len(skipped)}")
    for item in skipped:
        name, reason = item if isinstance(item, tuple) else (item, "?")
        warn(f"  skip {name}: {reason}")
    if not apply:
        info("실제 적용: methodology sync-all --apply "
             "(각 repo commit/push 는 개별 수행 — git add -A 금지, 타깃 스테이징)")
    else:
        info("파일 적용됨 — 각 다운스트림 리뷰 후 개별 commit/push "
             "(git add -A 금지, 방법론 경로만 타깃 스테이징)")
    return 0


# ─── 명령: status ───────────────────────────────────────────────────────────


def cmd_status(args: argparse.Namespace) -> int:
    target = Path(args.path or ".").resolve()
    vinfo = load_version_file(target)
    if not vinfo:
        err(f"{VERSION_FILE_NAME} 없음 — methodology 적용 안 된 폴더")
        return 2
    cur_v = vinfo.get("methodology_version", "?")
    applied_commit = vinfo.get("upstream_commit") or "unknown"
    up_commit = upstream_commit()
    print(f"project          {target}")
    print(f"applied version  {cur_v}  (commit: {applied_commit})")
    print(f"upstream version {METHODOLOGY_VERSION}  (commit: {up_commit})")
    if cur_v != METHODOLOGY_VERSION:
        chain = find_migration_chain(cur_v, METHODOLOGY_VERSION)
        if chain:
            print(f"migrations needed: {len(chain)}")
            for f, t, p in chain:
                print(f"  {f} → {t}  ({p.name})")
        else:
            print("migrations:      (직접 동기화)")
    else:
        # 같은 버전 — upstream commit 격차도 확인 (RFC-001 / MP-001)
        if applied_commit != "unknown" and up_commit != "unknown" and applied_commit != up_commit:
            print(f"status:          behind upstream — {applied_commit} → {up_commit}")
            print("                 (실측 격차 확인: methodology sync --path <project> 로 dry-run)")
        else:
            print("status:          최신 ✓")
    return 0


# ─── 명령: diff ─────────────────────────────────────────────────────────────


def cmd_diff(args: argparse.Namespace) -> int:
    target = Path(args.path or ".").resolve()
    rel = args.file
    src = METHODOLOGY_ROOT / rel
    dst = target / rel
    if not src.exists():
        err(f"upstream에 없음: {rel}")
        return 1
    if not dst.exists():
        info(f"{rel} 은 새 파일 — 전체가 추가될 예정")
        print(read_text(src))
        return 0

    if rel in MANIFEST["managed_files"]:
        new_text, stats = merge_managed(read_text(src), read_text(dst))
        old_text = read_text(dst)
        info(f"managed merge: replaced={stats['replaced']}, added={len(stats['added'])}, deprecated={len(stats['deprecated'])}")
    else:
        old_text = read_text(dst)
        new_text = read_text(src)
        info("shared overwrite (전체 교체)")

    if old_text == new_text:
        ok("동일 — 변경 없음")
        return 0

    diff = unified_diff(old_text.splitlines(keepends=True), new_text.splitlines(keepends=True),
                        fromfile=f"a/{rel}", tofile=f"b/{rel}")
    sys.stdout.writelines(diff)
    return 0


# ─── 명령: version ──────────────────────────────────────────────────────────


def cmd_version(args: argparse.Namespace) -> int:
    print(f"methodology {METHODOLOGY_VERSION}  ({upstream_commit()})  @ {METHODOLOGY_ROOT}")
    return 0


_SENSITIVE_PATTERNS = [".env", "credential", "secret", ".pem", ".key", ".p12", ".pfx"]


_CAPSULE_SECRET_RES = [
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY"),
    re.compile(r"(?i)\b(api[_-]?key|secret|token|passwd|password)\b\s*[:=]\s*['\"]?[A-Za-z0-9_\-/+]{16,}"),
    re.compile(r"(?i)\baws_(access_key_id|secret_access_key)\b"),
]


def _capsule_content_hits(target: Path, path: str) -> bool:
    """outbox 캡슐 *내용*의 시크릿 의심 패턴 검사 (METH-117 — 캡슐은 원격으로 이동하므로)."""
    f = target / path
    if not f.is_file():
        return False
    try:
        text = read_text(f)
    except (OSError, UnicodeDecodeError):
        return False
    return any(r.search(text) for r in _CAPSULE_SECRET_RES)


def _detect_sensitive(target: Path) -> list[str]:
    """git status에서 sensitive 파일 패턴 탐지 (+ outbox 캡슐은 내용까지)."""
    try:
        out = subprocess.check_output(
            ["git", "-C", str(target), "status", "--porcelain"], text=True
        )
    except Exception:
        return []
    hits: list[str] = []
    for line in out.splitlines():
        if not line.strip():
            continue
        path = line[3:].strip().strip('"')
        low = path.lower()
        for pat in _SENSITIVE_PATTERNS:
            if pat in low and not low.endswith(".sample") and not low.endswith(".example"):
                hits.append(path)
                break
        else:
            content_scanned = (
                low.startswith(str(OUTBOX_DIR).lower() + "/")
                or low.startswith(str(OBSERVATION_DIR).lower() + "/")  # METH-118: 발췌 포함 가능
            )
            if content_scanned and low.endswith(".md") and _capsule_content_hits(target, path):
                hits.append(f"{path} (내용에 시크릿 의심 패턴)")
    return hits


def _todo_done_ids(text: str) -> set[str]:
    """TODO.md 본문에서 `## Done` 섹션에 있는 항목 ID 집합."""
    ids: set[str] = set()
    in_done = False
    for line in text.splitlines():
        if line.startswith("## "):
            in_done = line.strip() == "## Done"
            continue
        if in_done and line.startswith("### "):
            m = re.match(r"###\s+([A-Z][A-Z0-9]*-\d+)", line)
            if m:
                ids.add(m.group(1))
    return ids


def _warn_premature_done(target: Path) -> None:
    """작업 브랜치의 Done 신규 진입을 알린다 — PR 에 싣는 것이 정상 경로다 (METH-152 D1, ADR-007)."""
    todo = target / "TODO.md"
    if not todo.exists():
        return
    try:
        branch = subprocess.check_output(
            ["git", "-C", str(target), "branch", "--show-current"], text=True).strip()
        default_ref = _git_remote_default_ref(target)
    except Exception:  # noqa: BLE001
        return
    if not branch or default_ref is None:
        return
    default_branch = default_ref.rsplit("/", 1)[-1]
    if branch == default_branch:
        return  # 기본 브랜치면 이미 도달한 상태
    try:
        before = subprocess.check_output(
            ["git", "-C", str(target), "show", f"{default_ref}:TODO.md"],
            text=True, stderr=subprocess.DEVNULL)
    except Exception:  # noqa: BLE001
        return
    new_done = _todo_done_ids(read_text(todo)) - _todo_done_ids(before)
    if not new_done:
        return
    info(f"Done 전이 {len(new_done)}건이 이 PR 에 실린다: {', '.join(sorted(new_done))} "
         f"— {default_branch} 에 도달하기 전까지는 예정이다(ADR-007).")
    info("  push 후 `methodology.py land` 로 착지시켜 maincheck 를 통과시킬 것.")


def cmd_ship(args: argparse.Namespace) -> int:
    """작업 종료 흐름을 단일 명령으로 통합.

    단계:
      1) wrap --strict — 4 라이브 파일 갱신 검증
      2) manifest-check — 70_meta 격리 안전망
      3) sensitive 파일 검사 — .env/credentials/keys 차단
      4) (선택) pnpm test / pnpm build — package.json 있으면
      5) git add -A (--no-add-all 면 staged만)
      6) git commit -m <message>
      7) git push origin <current-branch> (--no-push 면 생략)
    """
    target = Path(args.path or ".").resolve()
    message: str | None = args.message
    if not message and not args.no_commit:
        err("--message 필수 (또는 --no-commit 으로 commit 단계 skip)")
        return 2

    self_py = METHODOLOGY_ROOT / "60_tools" / "methodology.py"
    if not self_py.exists():
        self_py = target / "60_tools" / "methodology.py"

    # 1) wrap --strict
    info("ship: 1/7 — wrap --strict")
    rc = subprocess.call([sys.executable, str(self_py), "wrap", "--path", str(target), "--strict"])
    if rc != 0:
        err("wrap 실패 — 4 라이브 파일을 갱신한 뒤 ship 재호출.")
        return 1

    # 2) manifest-check (본 저장소만 의미 있음 — MANIFEST 파일 존재 시)
    info("ship: 2/7 — manifest-check")
    if (METHODOLOGY_ROOT / "60_tools" / "methodology.py").resolve() == self_py.resolve():
        rc = subprocess.call([sys.executable, str(self_py), "manifest-check"])
        if rc != 0:
            err("manifest-check 실패.")
            return 1
    else:
        print("  (적용 프로젝트 — skip)")

    # 3) sensitive 파일 검사
    info("ship: 3/7 — sensitive 파일 검사")
    if not args.allow_sensitive:
        hits = _detect_sensitive(target)
        if hits:
            err("sensitive 의심 파일 발견:")
            for h in hits:
                err(f"  - {h}")
            err("의도된 것이면 --allow-sensitive 로 재호출.")
            return 1
        print("  ✓ 매칭 없음")

    # 4) test / build (있을 때만)
    pkg = target / "package.json"
    # 매니저는 단계 밖에서 한 번 정한다 — test·build 블록 안에서만 정하면
    # --no-test --no-build 조합에서 tsc 단계가 NameError 로 죽는다.
    manager = _pkg_manager(target)
    if pkg.exists() and not args.no_test:
        info("ship: 4/7 — pnpm test (있으면)")
        # test 스크립트 있는지 확인
        try:
            pkg_data = json.loads(pkg.read_text(encoding="utf-8"))
            scripts = pkg_data.get("scripts", {})
        except Exception:
            scripts = {}
        if "test" in scripts:
            rc = subprocess.call([manager, "run", "test"], cwd=str(target))
            if rc != 0:
                err("테스트 실패 — push 중단.")
                return 1
        else:
            print("  (package.json scripts.test 없음 — skip)")
    else:
        info("ship: 4/7 — test (package.json 없음 또는 --no-test) — skip")

    if pkg.exists() and not args.no_build:
        info("ship: 5/7 — pnpm build (있으면)")
        try:
            pkg_data = json.loads(pkg.read_text(encoding="utf-8"))
            scripts = pkg_data.get("scripts", {})
        except Exception:
            scripts = {}
        if "build" in scripts:
            dev = _dev_server_running(target)
            if dev:
                err(f"dev 서버 실행 중 감지 (이 프로젝트): {dev}")
                err("dev 중 build 는 .next 를 파괴한다(전수조사 P6 — 7회 재발). "
                    "dev 를 중지(preview_stop)하고 재시도하거나 --no-build 로 건너뛸 것.")
                return 1
            rc = subprocess.call([manager, "run", "build"], cwd=str(target))
            if rc != 0:
                err("빌드 실패 — push 중단.")
                return 1
        else:
            print("  (package.json scripts.build 없음 — skip)")
    elif pkg.exists() and args.no_build:
        # --no-build 우회 시 최소한의 타입 검증은 남긴다
        # (캡슐 ship-no-build-bypass-masked-break: 우회가 상습화되면 빌드 파손이
        #  로컬에서 전혀 안 잡히고 배포에서만 드러난다. playwright 미선언 타입에러
        #  → Vercel 전 배포 Error 실사례.)
        info("ship: 5/7 — build (--no-build) — skip")
        warn("빌드 미검증 상태로 push 한다 — 파손이 배포에서만 드러날 수 있다.")
        if (target / "tsconfig.json").exists():
            info("  최소 검증: tsc --noEmit")
            rc = subprocess.call(_typecheck_cmd(manager), cwd=str(target))
            if rc != 0:
                err("타입 검사 실패 — push 중단. (--no-build 여도 타입은 본다)")
                err("정말 건너뛰려면 원인을 고치거나 tsconfig 를 조정할 것.")
                return 1
            print("  ✓ 타입 검사 통과")
        else:
            warn("  tsconfig.json 없음 — 타입 검증도 불가. 배포 전 수동 확인 권장.")
    else:
        info("ship: 5/7 — build (package.json 없음) — skip")

    # 6) commit
    if args.no_commit:
        ok("ship: 6/7 — commit (--no-commit) — skip")
        ok("ship: 7/7 — push — skip (--no-commit)")
        return 0

    # Done 주장 감지 — 캡슐 invest-ops__2026-07-31_done-claim-guard-ship-boot
    # 트리거를 'push'가 아니라 'Done 주장'에 둔다. maincheck 를 push 게이트로 넣는
    # 안은 반대 — branch-first repo 에서 push 시점 커밋은 정의상 main 미도달이라
    # 100% fail 하고 상시 우회를 학습시킨다(캡슐이 직접 지적).
    # 차단이 아니라 *경고* 인 이유도 같다: 머지 후 Done 만 별도 커밋하게 강제하면
    # 그 마찰로 우회한다. METH-133 land 도입으로 정상 경로(ship→land→Done)는 이미
    # 닫혔고, 여기서 잡는 것은 '머지 전에 Done 부터 찍는' 이탈 경로다.
    _warn_premature_done(target)

    info("ship: 6/7 — commit")
    # commit 직전에 wrap-state.json 을 *현재 라이브 파일 상태* 로 재생성.
    # 이렇게 해야 wrap-state 와 라이브 파일이 동일 commit 에 패키징되어
    # 새 clone/pull 후의 wrap 검증이 일관됨 (sha matches → 다음 ship 은 *진짜
    # 변경*만 통과).
    # wrap-state.json 은 더 이상 커밋하지 않는다 — baseline 은 HEAD 에서 재계산(METH-147).
    # 생성물 2종이 추적 중이면 인덱스에서 뺀다(파일은 남긴다). 한 번 빠지면 .gitignore 가 막는다.
    _ensure_generated_ignored(target)
    for rel in GENERATED_PATHS:
        subprocess.run(["git", "-C", str(target), "rm", "-q", "--cached", "--ignore-unmatch", rel],
                       capture_output=True)
    shared_block = _shared_checkout_foreign_files(target)
    if shared_block and not args.allow_shared:
        err(f"공유 체크아웃이다(워크트리 {shared_block[0]}개) — `git add -A` 가 남의 미커밋 파일을 담을 수 있다 "
            f"(icons 실사고 2건: 다른 세션의 회색상자가 main 에 올라감). 커밋 대상 후보:")
        for path in shared_block[1][:12]:
            err(f"    {path}")
        if len(shared_block[1]) > 12:
            err(f"    … 외 {len(shared_block[1]) - 12}건")
        err("전부 이 세션 것이면 --allow-shared 로 진행. 아니면 지침 30 §1 — 격리 워크트리에서 다시 시작.")
        return 1
    if args.no_add_all:
        # 인덱스를 그대로 커밋하는 경로 — 무엇이 담겼는지 밝힌다(METH-142).
        external = _externally_staged(target)
        if external and not args.index_verified:
            err("인덱스에 이 세션이 만들지 않았을 수 있는 스테이징이 있다 "
                f"({len(external)}건) — 공유 체크아웃이면 남의 미완성 작업이 함께 커밋된다:")
            for path in external[:10]:
                err(f"    {path}")
            if len(external) > 10:
                err(f"    … 외 {len(external) - 10}건")
            err("인덱스를 확인했고 전부 이 작업의 것이면 --index-verified 로 진행하거나, "
                "격리 워크트리에서 다시 시작한다(지침 08 §9).")
            return 1
    else:
        rc = subprocess.call(["git", "-C", str(target), "add", "-A"])
        if rc != 0:
            err("git add 실패.")
            return 1
        big = _large_new_files(target)
        if big and not getattr(args, "allow_large", False):
            err(f"`git add -A` 가 새 대용량 파일 {len(big)}건을 담았다 — 이 작업의 것인지 확인하라:")
            for path, size in big[:10]:
                err(f"    {size / 1_048_576:.1f}MB  {path}")
            err("lifeManager 실사고: 무관한 문서 pptx·pdf 2.4MB 가 다른 기능 커밋에 섞여 main 에 남았다.")
            err("이 작업의 산출물이면 --allow-large, 아니면 `git reset -q <path>` 후 .gitignore 또는 다른 위치로.")
            subprocess.run(["git", "-C", str(target), "reset", "-q"], capture_output=True)
            return 1
    # 변경이 staged 됐는지 확인
    diff_rc = subprocess.call(
        ["git", "-C", str(target), "diff", "--cached", "--quiet"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    if diff_rc == 0:
        warn("staged 변경 없음 — commit/push skip")
        return 0
    rc = subprocess.call(["git", "-C", str(target), "commit", "-m", message])
    if rc != 0:
        err("commit 실패.")
        return 1

    # 7) push
    if args.no_push:
        ok("ship: 7/7 — push (--no-push) — skip")
        return 0
    info("ship: 7/7 — push")
    branch = subprocess.check_output(
        ["git", "-C", str(target), "branch", "--show-current"], text=True
    ).strip()
    if not branch:
        err("DETACHED HEAD — push 안 함.")
        return 1
    # ship 은 step 1 에서 이미 wrap --strict 통과 + step 6 직전 wrap-state 동기화.
    # → pre-push hook 의 wrap 재호출은 이 시점에서 항상 fail (sha 동일).
    # 환경변수로 hook 에게 "wrap 건너뛰고 manifest-check 만" 알림.
    env = os.environ.copy()
    env["METHODOLOGY_SHIP_IN_PROGRESS"] = "1"
    rc = subprocess.call(
        ["git", "-C", str(target), "push", "origin", branch], env=env
    )
    if rc != 0:
        err(f"push 실패 (branch: {branch}) — 원격이 앞서 있으면 "
            f"`git pull --rebase origin {branch}` 후 재-ship.")
        return 1
    # push 반영 검증 — rc 0 이어도 실제 origin 반영을 대조한다.
    # (비-패스트포워드 거부·pre-push hook 차단·부분 push 를 git exit code 만으로
    #  놓칠 수 있어, 원격 HEAD 를 직접 조회해 로컬 HEAD 와 일치하는지 확인.
    #  2026-07-24 ai-icons push 유실 사고(ICONS-365) 재발 방지 — 다운스트림 ICONS-366 패치 이식.)
    try:
        local_head = subprocess.check_output(
            ["git", "-C", str(target), "rev-parse", "HEAD"], text=True
        ).strip()
        ls = subprocess.check_output(
            ["git", "-C", str(target), "ls-remote", "origin", branch],
            text=True, stderr=subprocess.DEVNULL,
        ).strip()
        remote_head = ls.split()[0] if ls else None
    except Exception as e:  # noqa: BLE001 — 원격 조회 실패는 검증 불가로 경고
        warn(f"push 반영 검증 생략(원격 조회 오류: {e}) — `git rev-parse origin/{branch}` 로 수동 확인.")
        ok(f"ship 완료. branch: {branch} (반영 미검증)")
        return 0
    if remote_head is None:
        err(f"push 미반영 — origin 에 {branch} 가 없습니다. 수동 확인 필요.")
        return 1
    if remote_head != local_head:
        err(f"push 미반영 — origin/{branch}({remote_head[:8]}) ≠ 로컬 HEAD({local_head[:8]}). "
            f"원격이 앞서 있을 수 있음 → `git pull --rebase origin {branch}` 후 재-ship.")
        return 1
    ok(f"ship 완료. branch: {branch} (origin 반영 확인: {remote_head[:8]})")

    # 8) (선택) land — 머지 착지까지 이어서
    if getattr(args, "land", False):
        info("ship: 8/8 — land (머지 착지)")
        if _pr_for_branch(target, branch) is None:
            # invest-ops 실측: `ship --land` 가 «PR 없음»에서 멈추고 다음 명령을 몰라 8분 — land 는
            # PR 을 전제하므로, 착지를 요청한 ship 이 PR 을 연다(제목·본문 = 커밋 메시지, METH-149).
            base = (_git_remote_default_ref(target) or "origin/main").rsplit("/", 1)[-1]
            cr = subprocess.run(["gh", "pr", "create", "--fill", "--base", base],
                                cwd=str(target), capture_output=True, text=True)
            if cr.returncode != 0:
                err(f"PR 생성 실패 — `gh pr create --fill --base {base}` 후 `methodology land`: "
                    f"{(cr.stderr or '').strip()[:200]}")
                return 1
            ok(f"  PR 생성: {cr.stdout.strip()}")
        land_args = argparse.Namespace(
            path=str(target), dry_run=False,
            no_ci_check=getattr(args, "no_ci_check", False),
            local_ci=False, no_sync=False, no_record=False,
        )
        return cmd_land(land_args)
    return 0


def cmd_hooks(args: argparse.Namespace) -> int:
    """git hook 자동 설치/제거/점검.

    pre-push: methodology manifest-check + wrap --strict
    """
    target = Path(args.path or ".").resolve()
    # .git이 디렉터리 또는 파일(worktree) 일 수 있음 → git CLI로 hooks 경로 조회
    try:
        hooks_path = Path(subprocess.check_output(
            ["git", "-C", str(target), "rev-parse", "--git-path", "hooks"],
            text=True,
        ).strip())
    except subprocess.CalledProcessError:
        err("git 저장소가 아닙니다.")
        return 2
    if not hooks_path.is_absolute():
        hooks_path = (target / hooks_path).resolve()
    hooks_path.mkdir(parents=True, exist_ok=True)

    pre_push = hooks_path / "pre-push"
    hook_body = """#!/bin/sh
# methodology pre-push hook — installed by `methodology hooks install`
# push 직전 4 라이브 파일 갱신 + 격리 안전망 검증.
# 우회: git push --no-verify (사람 승인 + 사유를 관찰로그 --friction 으로 기록)

set -e
METH=""
if   [ -f "60_tools/methodology.py" ]; then METH="60_tools/methodology.py"
elif [ -f "50_tools/methodology.py" ]; then METH="50_tools/methodology.py"
elif [ -f "methodology.py" ];           then METH="methodology.py"
fi

if [ -z "$METH" ]; then
  echo "[methodology hook] methodology.py 미발견 — 검증 skip"
  exit 0
fi

# 검증은 결정적으로 끝난다 — 행이면 타임아웃으로 fail-closed 차단(무한 대기 금지).
# macOS 에 GNU timeout 이 없어 1초 폴링 감시자로 구현: 대상이 먼저 끝나면 감시자는
# 1초 내 자기소멸(무관 프로세스 오살 방지 — 지침 07 부작용 범위 봉쇄).
# (캡슐 gamblescan__2026-08-13_observe-timeout-approved-fallback)
run_guarded() {
  GUARD_LABEL=$1; GUARD_SECS=$2; shift 2
  "$@" &
  GUARD_PID=$!
  ( GUARD_T=0
    while [ "$GUARD_T" -lt "$GUARD_SECS" ]; do
      sleep 1
      kill -0 "$GUARD_PID" 2>/dev/null || exit 0
      GUARD_T=$((GUARD_T+1))
    done
    kill -TERM "$GUARD_PID" 2>/dev/null ) >/dev/null 2>&1 </dev/null &
  GUARD_RC=0
  wait "$GUARD_PID" || GUARD_RC=$?
  if [ "$GUARD_RC" -ge 128 ]; then
    echo "[methodology hook] $GUARD_LABEL — ${GUARD_SECS}s 타임아웃, fail-closed 차단." >&2
    echo "  검증이 끝나지 않는 상태다. 원인(권한 프롬프트·행)을 해소해 재시도하라." >&2
    echo "  사람 승인 우회 시: git push --no-verify 후 사유를 관찰로그 --friction 으로 기록." >&2
    exit 1
  fi
  if [ "$GUARD_RC" -ne 0 ]; then
    exit "$GUARD_RC"
  fi
}

run_guarded "manifest-check" 120 python3 "$METH" manifest-check

# 참조만 바꾸는 push 면제 (캡슐 invest-ops__2026-07-31_prepush-hook-blocks-ref-delete):
# 브랜치 삭제(local sha = zero)와 tag push 는 *콘텐츠를 올리지 않는다*. 그런데도
# wrap --strict 가 '4/4 라이브 파일 미갱신'으로 막아, 무관한 참조 정리에조차
# --no-verify 를 쓰게 만든다 → 우회 습관화로 가드 자체가 무력해진다.
# stdin 형식: <local ref> <local sha> <remote ref> <remote sha>
# 푸시되는 ref 가 *전부* 삭제이거나 tag 이면 wrap skip (하나라도 콘텐츠 push 면 검증).
REFS=$(cat)
if [ -n "$REFS" ]; then
  CONTENT_PUSH=0
  while read -r LREF LSHA RREF RSHA; do
    [ -z "$LREF" ] && continue
    case "$LSHA" in
      # zero-sha = 삭제 push
      0000000000000000000000000000000000000000) continue ;;
    esac
    case "$LREF" in
      refs/tags/*) continue ;;
    esac
    CONTENT_PUSH=1
  done <<EOF_REFS
$REFS
EOF_REFS
  if [ "$CONTENT_PUSH" = "0" ]; then
    echo "[methodology hook] 참조 전용 push(브랜치 삭제·tag) 감지 — wrap skip"
    exit 0
  fi
fi

# 이 push 가 올리는 커밋 범위 — sync 경로 판정에 쓴다(METH-142).
# 원격에 없는 브랜치(RSHA=0)면 범위를 못 잡으므로 HEAD 단일 커밋으로 본다.
PUSH_RANGE="HEAD~1..HEAD"
if [ -n "$REFS" ]; then
  while read -r LREF LSHA RREF RSHA; do
    [ -z "$LREF" ] && continue
    case "$RSHA" in
      0000000000000000000000000000000000000000|"") continue ;;
    esac
    PUSH_RANGE="$RSHA..$LSHA"
    break
  done <<EOF_RANGE
$REFS
EOF_RANGE
fi

# ship 이 호출한 push 인 경우 wrap 재실행 skip
# (ship step 1 에서 이미 wrap --strict 통과 + step 6 직전 wrap-state 동기화 →
#  이 시점 wrap 은 항상 sha 일치 = fail. 직접 git push 시는 env 미설정으로 정상 실행).
if [ -n "$METHODOLOGY_SHIP_IN_PROGRESS" ]; then
  echo "[methodology hook] ship 호출 감지 — wrap 재검증 skip (step 1 에서 통과됨)"
  exit 0
fi

# 방법론 sync commit 면제 (METH-022 · 판정 방식 METH-142):
# 본 저장소의 방법론 자산을 적용 프로젝트로 전파하는 commit 은 라이브 파일
# (HANDOFF/TODO/checkpoint/observation) 갱신을 동반하지 않으므로 wrap --strict
# 가 정당하게 실패한다. 매번 --no-verify 수동 우회는 마찰 + 우회 습관화 위험.
#
# 판정은 **변경 경로**로 한다 — 예전엔 커밋 메시지 접두어 목록으로만 판정해서
# `chore: 방법론 sync …`(실제로 쓰이는 한국어 메시지)가 목록에 없어 push 가 막혔다.
# 같은 마찰이 3회 재발했다(METH-142 전파 중 2 repo). 메시지는 사람이 매번 다르게 쓰고
# 경로는 도구가 정한다 — 판정은 도구가 정하는 쪽에 건다.
# 조건 둘 다 만족해야 skip: ① 푸시되는 변경 경로가 *전부* 방법론 관리 경로
# ② 커밋 메시지에 sync 의도 표시(chore + sync). ②는 사람이 손으로 고친 지침 편집이
# 조용히 wrap 을 건너뛰지 않게 하는 잠금장치다.
HEAD_MSG=$(git log -1 --pretty=%s 2>/dev/null || echo "")
case "$HEAD_MSG" in
  "chore(methodology): v"*"마이그레이션"*)
    echo "[methodology hook] 방법론 마이그레이션 commit 감지 — wrap skip"
    exit 0
    ;;
esac

case "$HEAD_MSG" in
  chore*sync*|chore*Sync*|chore*SYNC*)
    SYNC_INTENT=1 ;;
  *)
    SYNC_INTENT=0 ;;
esac

if [ "$SYNC_INTENT" = "1" ]; then
  # core.quotePath=false — 기본값이면 한글 경로가 "20_guides/30_\353\217\231..." 로
  # 따옴표+8진 이스케이프되어 관리 경로 패턴에 안 걸린다(ai-icons·lifeManager push 차단 실사고,
  # 상류 sync 검증에서도 같은 함정이 이미 한 번 기록됨). 경로를 비교할 땐 항상 끈다.
  CHANGED=$(git -c core.quotePath=false diff --name-only "$PUSH_RANGE" 2>/dev/null)
  if [ -n "$CHANGED" ]; then
    SHARED=$(python3 "$METH" shared-paths 2>/dev/null)
    OUTSIDE=0
    if [ -z "$SHARED" ]; then
      OUTSIDE=1   # 목록을 못 얻으면 판정 불가 — 안전측(검증 진행)
    else
      for F in $CHANGED; do
        MATCHED=0
        for S in $SHARED; do
          case "$F" in
            "$S"|"$S"/*) MATCHED=1; break ;;
          esac
        done
        [ "$MATCHED" = "0" ] && { OUTSIDE=1; break; }
      done
    fi
    if [ "$OUTSIDE" = "0" ]; then
      echo "[methodology hook] 방법론 sync push 감지 — 변경이 전부 관리 경로 → wrap skip (manifest-check 는 통과함)"
      echo "  ($HEAD_MSG)"
      exit 0
    fi
    echo "[methodology hook] sync 메시지지만 관리 경로 밖 변경이 있다 — wrap 검증 진행"
  fi
fi

# --read-only (METH-146): 훅은 검사만 한다. 예전엔 여기서 wrap 이 프롬프팅 리포트를
# 재생성하고 wrap-state 를 부트스트랩해 *push 가 실패해도* repo 가 dirty 로 남았다 —
# 다음 sync-all 이 그것을 «진행 중 작업»으로 보고 skip 하는 오판이 하루 2회 났다.
run_guarded "wrap --strict" 300 python3 "$METH" wrap --strict --read-only
"""

    if args.action == "install":
        if pre_push.exists() and not args.force:
            warn(f"이미 존재: {pre_push}  (--force 로 덮어쓰기)")
            return 1
        pre_push.write_text(hook_body, encoding="utf-8")
        pre_push.chmod(0o755)
        ok(f"pre-push hook 설치: {pre_push}")
        print("  검증 우회 (예외 상황): git push --no-verify — 사람 승인 + 사유를 관찰로그 --friction 으로 기록")
        return 0
    elif args.action == "uninstall":
        if pre_push.exists():
            pre_push.unlink()
            ok(f"pre-push hook 제거: {pre_push}")
        else:
            warn("설치된 pre-push hook 없음.")
        return 0
    elif args.action == "status":
        if pre_push.exists():
            ok(f"pre-push hook 활성: {pre_push}")
        else:
            warn(f"pre-push hook 비활성. install: methodology hooks install")
        return 0
    err(f"unknown action: {args.action}")
    return 2


def _build_graph_viz(build_root: Path, out_dir: Path) -> None:
    """methodology-graph.json → 지식그래프 시각화 HTML 을 대시보드와 함께 빌드.

    generate-graph-viz.py 가 없거나(미sync 다운스트림) 실패해도 대시보드 빌드를
    막지 않는다 — 경고만 남기고 넘어간다(부수 산출물).
    """
    gen = build_root / "60_tools" / "generate-graph-viz.py"
    if not gen.exists():
        gen = METHODOLOGY_ROOT / "60_tools" / "generate-graph-viz.py"
    if not gen.exists():
        return
    out = out_dir / "methodology-graph-viz.html"
    try:
        subprocess.check_call(
            [sys.executable, str(gen), "--standalone", "--out", str(out)],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        ok(f"graph-viz built: {out}")
    except subprocess.CalledProcessError as e:
        warn(f"graph-viz 빌드 실패 (대시보드는 계속): {e}")


def cmd_dashboard(args: argparse.Namespace) -> int:
    """대시보드 빌드 + 서빙 + URL 출력.

    동작 (v2):
    - 포트 자동 할당 (8765~8799 빈 포트) — 여러 dashboard 동시 운영
    - --branch <name> 지정 시 git worktree 로 그 브랜치 추출 → 캐시 디렉터리에서 빌드 (working tree 안 건드림)
    - 같은 (root, branch) 가 이미 떠 있으면 그 URL 재사용
    - 레지스트리(~/.methodology-dashboards.json)에 등록
    """
    import time as _time
    target = Path(args.path or ".").resolve()
    branch_arg: str | None = args.branch
    explicit_port: int | None = args.port if args.port else None
    serve = not args.no_serve

    builder = METHODOLOGY_ROOT / "60_tools" / "generate-dashboard.py"
    if not builder.exists():
        builder = target / "60_tools" / "generate-dashboard.py"
    if not builder.exists():
        err(f"generate-dashboard.py 미발견 ({builder})")
        return 2

    # 1) 빌드 root 결정 — branch 지정 시 worktree
    build_root: Path
    worktree_to_cleanup: Path | None = None
    branch_label: str
    if branch_arg:
        # git worktree 로 임시 추출
        cache_dir = _cache_dir_for(target, branch_arg)
        cache_dir.parent.mkdir(parents=True, exist_ok=True)
        # 기존 cache_dir 정리 (이전 worktree 가 남아 있을 수 있음)
        if cache_dir.exists():
            subprocess.call(
                ["git", "-C", str(target), "worktree", "remove", "--force", str(cache_dir)],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            shutil.rmtree(cache_dir, ignore_errors=True)
        info(f"git worktree add (branch={branch_arg}) → {cache_dir}")
        try:
            subprocess.check_call(
                ["git", "-C", str(target), "worktree", "add", "--detach", str(cache_dir), branch_arg],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
        except subprocess.CalledProcessError:
            err(f"git worktree add 실패 — branch '{branch_arg}' 존재 확인.")
            return 1
        build_root = cache_dir
        worktree_to_cleanup = cache_dir
        branch_label = branch_arg
        out_path = cache_dir / "dashboard.html"
    else:
        build_root = target
        # 기본 빌드 위치: _start/.cache/ (사용자가 직접 dashboard.html 더블클릭하는 휴먼에러 차단)
        # fallback: 루트 (legacy)
        if args.out:
            out_path = Path(args.out)
        else:
            start_cache = target / "_start" / ".cache"
            if (target / "_start").exists():
                start_cache.mkdir(parents=True, exist_ok=True)
                out_path = start_cache / "dashboard.html"
                # 옛 루트 dashboard.html 정리 (있으면)
                legacy = target / "dashboard.html"
                if legacy.exists():
                    try:
                        legacy.unlink()
                        info(f"옛 루트 dashboard.html 제거 (cache 로 이동)")
                    except Exception:
                        pass
            else:
                out_path = target / "dashboard.html"  # _start 없는 환경 fallback
        try:
            branch_label = subprocess.check_output(
                ["git", "-C", str(target), "branch", "--show-current"],
                text=True, stderr=subprocess.DEVNULL,
            ).strip() or "DETACHED"
        except Exception:
            branch_label = "unknown"

    # 2) 빌드
    info(f"dashboard 빌드: {build_root}  (branch: {branch_label})")
    try:
        subprocess.check_call(
            [sys.executable, str(builder), "--root", str(build_root), "--out", str(out_path)],
        )
    except subprocess.CalledProcessError as e:
        err(f"빌드 실패: {e}")
        if worktree_to_cleanup:
            subprocess.call(
                ["git", "-C", str(target), "worktree", "remove", "--force", str(worktree_to_cleanup)],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
        return 1

    # 2b) 지식그래프 시각화 동반 빌드 (methodology-graph.json → viz HTML)
    _build_graph_viz(build_root, out_path.parent)

    # commit 정보
    commit = "unknown"
    try:
        commit = subprocess.check_output(
            ["git", "-C", str(build_root), "rev-parse", "--short", "HEAD"],
            text=True, stderr=subprocess.DEVNULL,
        ).strip()
    except Exception:
        pass

    if not serve:
        ok(f"dashboard built: {out_path}  (branch: {branch_label}, commit: {commit})")
        print(f"  파일 열기: open {out_path}")
        return 0

    # 3) 레지스트리 정리 + 재사용 점검
    registry = _registry_cleanup()
    reused_entry: dict | None = None
    for e in registry:
        same_root = Path(e.get("root", "")).resolve() == target.resolve()
        same_branch = (e.get("branch") or "") == branch_label
        if same_root and same_branch:
            # 이미 떠 있음 — 재사용
            reused_entry = e
            break

    if reused_entry:
        port = reused_entry["port"]
        url = f"http://localhost:{port}"
        ok(f"dashboard already serving: {url}  (root: {target.name}, branch: {branch_label}, commit: {commit})")
        print(f"  ⌘+클릭으로 열기: {url}  (새로고침하면 방금 빌드 반영)")
        if args.open:
            try:
                if sys.platform == "darwin":
                    subprocess.Popen(["open", url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                else:
                    import webbrowser
                    webbrowser.open(url)
            except Exception as e:
                warn(f"브라우저 자동 열기 실패: {e}")
        if worktree_to_cleanup:
            # 재사용 시 새 worktree 는 불필요 — 정리. 단 *기존 dashboard 서버*가 그
            # worktree 경로를 root 로 떠 있는지 확인하고, 그렇다면 정리 안 함.
            existing_root = Path(reused_entry.get("root_at_serve", "")) if reused_entry.get("root_at_serve") else None
            if not existing_root or existing_root.resolve() != worktree_to_cleanup.resolve():
                subprocess.call(
                    ["git", "-C", str(target), "worktree", "remove", "--force", str(worktree_to_cleanup)],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                )
        return 0

    # 4) 포트 할당
    if explicit_port:
        if _port_in_use(explicit_port):
            err(f"--port {explicit_port} 이미 점유됨. 자동 할당을 원하면 --port 생략.")
            if worktree_to_cleanup:
                subprocess.call(
                    ["git", "-C", str(target), "worktree", "remove", "--force", str(worktree_to_cleanup)],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                )
            return 1
        port = explicit_port
    else:
        port = _find_free_dashboard_port(registry)
        if port is None:
            err(f"포트 {DASHBOARD_PORT_START}-{DASHBOARD_PORT_END} 모두 점유. methodology dashboard list 로 확인.")
            if worktree_to_cleanup:
                subprocess.call(
                    ["git", "-C", str(target), "worktree", "remove", "--force", str(worktree_to_cleanup)],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                )
            return 1

    # 5) 백그라운드 서빙
    url = f"http://localhost:{port}"
    serve_cmd = [
        sys.executable, str(builder),
        "--root", str(build_root),
        "--out", str(out_path),
        "--serve", "--port", str(port),
    ]
    info(f"serving at {url} (background, root: {build_root})")
    proc = subprocess.Popen(
        serve_cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True,
    )
    _time.sleep(0.6)

    # 6) 레지스트리 등록
    entry = {
        "port": port,
        "root": str(target),
        "root_at_serve": str(build_root),
        "branch": branch_label,
        "commit": commit,
        "pid": proc.pid,
        "started_at": __import__("datetime").datetime.now().isoformat(timespec="seconds"),
        "is_worktree": worktree_to_cleanup is not None,
    }
    registry.append(entry)
    _save_registry(registry)

    ok(f"dashboard serving: {url}  (root: {target.name}, branch: {branch_label}, commit: {commit}, pid: {proc.pid})")
    print(f"  ⌘+클릭으로 열기: {url}")
    print(f"  종료: methodology dashboard stop --port {port}  또는  kill {proc.pid}")
    if worktree_to_cleanup:
        print(f"  worktree: {worktree_to_cleanup}  (서버 종료 후 'methodology dashboard stop' 으로 정리)")
    # --open: 자동 브라우저 실행 (macOS: open / 기타: webbrowser 표준 모듈)
    if args.open:
        try:
            if sys.platform == "darwin":
                subprocess.Popen(["open", url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            else:
                import webbrowser
                webbrowser.open(url)
            info(f"브라우저로 {url} 열기")
        except Exception as e:
            warn(f"브라우저 자동 열기 실패: {e}")
    return 0


def cmd_dashboard_list(args: argparse.Namespace) -> int:
    """떠 있는 모든 dashboard 목록 출력."""
    registry = _registry_cleanup()
    if not registry:
        info("실행 중인 dashboard 없음.")
        return 0
    print(f"{'PORT':<6}  {'PROJECT':<18}  {'BRANCH':<28}  {'COMMIT':<10}  {'PID':<8}  STARTED")
    print("─" * 100)
    for e in registry:
        proj = Path(e.get("root", "?")).name[:18]
        branch = (e.get("branch") or "?")[:28]
        commit = (e.get("commit") or "?")[:10]
        pid = str(e.get("pid", "?"))[:8]
        started = e.get("started_at", "?")
        print(f"{e.get('port', '?'):<6}  {proj:<18}  {branch:<28}  {commit:<10}  {pid:<8}  {started}")
    return 0


def cmd_dashboard_stop(args: argparse.Namespace) -> int:
    """특정 dashboard 또는 모두 종료."""
    import signal as _signal
    registry = _registry_cleanup()
    if not registry:
        info("실행 중인 dashboard 없음.")
        return 0

    targets: list[dict] = []
    if args.all:
        targets = list(registry)
    elif args.port:
        targets = [e for e in registry if e.get("port") == args.port]
        if not targets:
            err(f"port {args.port} 에 dashboard 없음.")
            return 1
    else:
        err("--port <N> 또는 --all 명시 필요.")
        return 2

    stopped = 0
    for e in targets:
        pid = e.get("pid")
        port = e.get("port")
        is_worktree = e.get("is_worktree", False)
        root_at_serve = e.get("root_at_serve")
        try:
            if pid:
                try:
                    os.killpg(os.getpgid(pid), _signal.SIGTERM)
                except ProcessLookupError:
                    pass
        except Exception as ex:
            warn(f"port {port} pid {pid} 종료 실패: {ex}")
        # worktree 정리
        if is_worktree and root_at_serve:
            target = Path(e.get("root", "."))
            subprocess.call(
                ["git", "-C", str(target), "worktree", "remove", "--force", str(root_at_serve)],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
        stopped += 1
        ok(f"stopped: port {port}, pid {pid}, branch {e.get('branch')}")

    # registry 갱신 (정지된 것 제외)
    remaining = [e for e in registry if e not in targets]
    _save_registry(remaining)
    return 0


# ─── 대시보드 레지스트리 ───────────────────────────────────────────────────
# ~/.methodology-dashboards.json 에 떠 있는 dashboard 들의 (port, root, branch, pid) 기록.
# 여러 프로젝트·브랜치 dashboard 를 동시 운영하기 위함.

DASHBOARD_REGISTRY_FILE = Path.home() / ".methodology-dashboards.json"
DASHBOARD_PORT_START = 8765
DASHBOARD_PORT_END = 8799


def _load_registry() -> list[dict]:
    if not DASHBOARD_REGISTRY_FILE.exists():
        return []
    try:
        return json.loads(DASHBOARD_REGISTRY_FILE.read_text(encoding="utf-8"))
    except Exception:
        return []


def _save_registry(entries: list[dict]) -> None:
    try:
        DASHBOARD_REGISTRY_FILE.write_text(
            json.dumps(entries, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
    except Exception:
        pass


def _registry_cleanup() -> list[dict]:
    """죽은 PID·안 떠 있는 포트 제거. 반환: 살아있는 entries."""
    entries = _load_registry()
    alive: list[dict] = []
    for e in entries:
        pid = e.get("pid")
        port = e.get("port")
        is_alive = False
        if pid:
            try:
                os.kill(pid, 0)
                is_alive = True
            except ProcessLookupError:
                pass
            except PermissionError:
                is_alive = _port_in_use(port) if port else False
        elif port:
            is_alive = _port_in_use(port)
        if is_alive:
            alive.append(e)
    if len(alive) != len(entries):
        _save_registry(alive)
    return alive


def _find_free_dashboard_port(registry: list[dict]) -> int | None:
    """레지스트리·실제 점유를 모두 고려해 빈 포트 반환."""
    used = {e["port"] for e in registry if e.get("port")}
    for p in range(DASHBOARD_PORT_START, DASHBOARD_PORT_END + 1):
        if p in used:
            continue
        if _port_in_use(p):
            continue
        return p
    return None


def _slugify_branch(branch: str) -> str:
    return re.sub(r"[^a-zA-Z0-9._-]+", "-", branch).strip("-") or "branch"


def _cache_dir_for(target: Path, branch: str) -> Path:
    """브랜치별 dashboard 빌드 캐시 위치 — 프로젝트 폴더 안 어지럽히지 않음."""
    return Path.home() / ".methodology-cache" / target.name / _slugify_branch(branch)


def _port_in_use(port: int) -> bool:
    import socket
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.2)
        try:
            s.connect(("127.0.0.1", port))
            return True
        except OSError:
            return False


def _running_dashboard_root(port: int) -> str | None:
    """포트에 떠 있는 dashboard 서버가 서빙하는 root 경로를 반환 (없으면 None)."""
    import urllib.request
    for name in ("dashboard.html", ""):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/{name}", timeout=0.6) as r:
                html = r.read().decode("utf-8", errors="ignore")
            m = re.search(r'"root":\s*"([^"]*)"', html)
            if m:
                return m.group(1)
        except Exception:
            continue
    return None


def _kill_port_listeners(port: int) -> None:
    """해당 포트의 LISTEN 프로세스를 SIGTERM."""
    import signal
    try:
        out = subprocess.check_output(
            ["lsof", "-ti", f":{port}", "-sTCP:LISTEN"],
            text=True, stderr=subprocess.DEVNULL,
        ).strip()
    except subprocess.CalledProcessError:
        return
    for pid_str in out.splitlines():
        try:
            os.kill(int(pid_str.strip()), signal.SIGTERM)
        except (ValueError, ProcessLookupError, PermissionError):
            pass


# ─── wrap-state: 콘텐츠 해시 기반 변경 검증 ─────────────────────────────────
# 동일 날짜 다중 ship 오탐(false-positive) 방지.
# mtime("오늘 변경됨")만으로는 *콘텐츠가 실제로 갱신됐는가*를 보장하지 못함.
# → 라이브 파일의 sha256 을 wrap-state.json 에 저장, 다음 wrap 에서 변경 여부 검증.

_WRAP_STATE_VERSION = 1
_WRAP_TRACKED: list[tuple[str, str]] = [
    # (display name, relative path under target)
    ("HANDOFF.md",         "HANDOFF.md"),
    ("TODO.md",            "TODO.md"),
    (".ai/checkpoint.md",  ".ai/checkpoint.md"),
]
def _wrap_obs_dirs(target: Path) -> tuple[str, ...]:
    """관찰 로그 디렉터리 (v4.0 고정).

    50_resources/ai_observations — 적용 프로젝트·source 공통.
    70_meta/observations — source 저장소 전용(메타-방법론 격리).
    """
    return ("50_resources/ai_observations", "70_meta/observations")


def wrap_state_path(target: Path) -> Path:
    return target / ".ai" / "wrap-state.json"


def load_wrap_state(target: Path) -> dict[str, Any] | None:
    p = wrap_state_path(target)
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


def save_wrap_state(target: Path, state: dict[str, Any]) -> None:
    p = wrap_state_path(target)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(
        json.dumps(state, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def file_sha256(p: Path) -> str | None:
    if not p.exists() or not p.is_file():
        return None
    h = hashlib.sha256()
    with p.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def current_git_head(target: Path) -> str | None:
    try:
        return subprocess.check_output(
            ["git", "-C", str(target), "rev-parse", "HEAD"],
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
    except Exception:
        return None


def _observations_updated_today(target: Path, cur_obs: list[str]) -> list[str]:
    """오늘(UTC·로컬) 날짜 파일명의 관찰로그 중 HEAD 대비 내용이 바뀐 것 (METH-151 D3)."""
    days = {datetime.now(timezone.utc).strftime("%Y-%m-%d"), datetime.now().strftime("%Y-%m-%d")}
    out = []
    for rel in cur_obs:
        if not Path(rel).name[:10] in days:
            continue
        head = _git_blob_sha256(target, rel)
        if head is not None and head != file_sha256(target / rel):
            out.append(rel)
    return out


def list_observation_files(target: Path) -> list[str]:
    """관찰 로그 파일들의 relative path 리스트 (정렬됨).

    구조 탐지: layout 기반 + 마이그레이션 중간 양쪽 모두 검사.
    """
    out: list[str] = []
    for d in _wrap_obs_dirs(target):
        dp = target / d
        if dp.is_dir():
            for f in dp.glob("*.md"):
                if f.name.startswith("_"):
                    continue
                out.append(str(f.relative_to(target)))
    return sorted(out)


def _git_blob_sha256(target: Path, rel: str, ref: str = "HEAD") -> str | None:
    """`ref:rel` 블롭의 sha256 — 없으면 None."""
    try:
        data = subprocess.check_output(
            ["git", "-C", str(target), "show", f"{ref}:{rel}"], stderr=subprocess.DEVNULL)
    except Exception:  # noqa: BLE001
        return None
    return hashlib.sha256(data).hexdigest()


def head_wrap_state(target: Path) -> dict[str, Any] | None:
    """wrap baseline 을 **HEAD 에서 재계산** — wrap-state.json 을 커밋하지 않는다 (METH-147 판단 ①).

    예전엔 ship 이 커밋 직전 `.ai/wrap-state.json` 을 써서 같은 커밋에 실었다. 병렬 세션이
    늘자 그 파일이 모든 PR 에 실려 **PR 13건 중 11건이 이 파일과 라이브 파일 충돌로
    리베이스**됐다(icons 2026-09-07~09, 내용 충돌 0). baseline 은 «마지막 커밋의 라이브
    파일»이라는 뜻이고, 그것은 git 이 이미 갖고 있다 — HEAD 의 블롭 sha 를 읽으면 같은 값이다.
    non-git 디렉터리에서는 None → 호출부가 json 폴백을 쓴다.
    """
    head = current_git_head(target)
    if head is None:
        return None
    files: dict[str, Any] = {}
    for name, rel in _WRAP_TRACKED:
        files[name] = {"sha256": _git_blob_sha256(target, rel)}
    try:
        tracked = subprocess.check_output(
            ["git", "-C", str(target), "-c", "core.quotePath=false", "ls-tree", "-r", "--name-only", "HEAD"],
            text=True, stderr=subprocess.DEVNULL).splitlines()
    except Exception:  # noqa: BLE001
        tracked = []
    obs_dirs = tuple(d.rstrip("/") + "/" for d in _wrap_obs_dirs(target))
    validated = sorted(
        f for f in tracked
        if f.startswith(obs_dirs) and f.endswith(".md") and not Path(f).name.startswith("_"))
    return {
        "version": _WRAP_STATE_VERSION,
        "source": "HEAD",
        "last_validated_commit": head,
        "files": files,
        "observations": {"validated_files": validated},
    }


def bootstrap_wrap_state(target: Path) -> dict[str, Any]:
    """최초 1회 — 현재 파일 상태를 baseline 으로 저장."""
    state: dict[str, Any] = {
        "version": _WRAP_STATE_VERSION,
        "bootstrapped_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "last_validated_commit": current_git_head(target),
        "last_validated_at": None,
        "files": {},
        "observations": {"validated_files": list_observation_files(target)},
    }
    for name, rel in _WRAP_TRACKED:
        sha = file_sha256(target / rel)
        state["files"][name] = {"sha256": sha}
    save_wrap_state(target, state)
    return state


def commit_wrap_state(target: Path) -> None:
    """ship 의 push 단계 성공 후 호출 — 새 baseline 으로 wrap-state 갱신."""
    state = load_wrap_state(target) or {
        "version": _WRAP_STATE_VERSION,
        "files": {},
        "observations": {"validated_files": []},
    }
    state["version"] = _WRAP_STATE_VERSION
    state["last_validated_commit"] = current_git_head(target)
    state["last_validated_at"] = datetime.now(timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%SZ"
    )
    state.setdefault("files", {})
    for name, rel in _WRAP_TRACKED:
        sha = file_sha256(target / rel)
        state["files"][name] = {"sha256": sha}
    state["observations"] = {"validated_files": list_observation_files(target)}
    save_wrap_state(target, state)


# 라이브 파일 사이즈 규정 (줄수) — 비대화 방지.
# HANDOFF/checkpoint 는 부팅 프라이머·인계서라 *꽉 짜인* 상태여야 부팅 컨텍스트로 작동한다.
# 초과 시 "기본 부팅 컨텍스트 = CLAUDE.md + HANDOFF" 설계가 무력화(현재 포커스가 노이즈에 묻힘).
LIVE_FILE_LINE_LIMITS = {
    "HANDOFF.md": 150,          # 템플릿 규정: ≤150줄
    ".ai/checkpoint.md": 200,   # 백서 §2-2: ≤200줄
}
TODO_DONE_SOFT_CAP = 6          # 템플릿 규정: 최근 완료 ~4건만 유지
# METH-149 (전수조사 2026-11): 줄수 한도는 «긴 줄»로 우회된다 — gamblescan HANDOFF 149줄/70KB
# (줄당 470B)·cafe24 148줄/92KB(최장 23,885자)·drip-chat-planning checkpoint 70KB·icons-ax
# CLAUDE.md 88줄/47KB. 6개 repo 가 줄수만 지키며 비대해졌다. 글자 수(한글 1자=1)와 줄 길이를
# 함께 본다. **경고만** 낸다 — rotate 가 아직 긴 줄·서사를 자동 회전하지 못하므로 경성 fail 은
# 탈출구 없는 차단이 된다(METH-122 원칙: fail-closed 에는 기계 탈출구가 있어야 한다).
LIVE_FILE_CHAR_LIMITS = {
    "HANDOFF.md": 12_000,
    ".ai/checkpoint.md": 16_000,
    "CLAUDE.md": 20_000,
    "AGENTS.md": 20_000,
}
LIVE_FILE_MAX_LINE_CHARS = 1_000    # 상태 보드 한 줄 — Working-on 1,516자·Recent 23,885자 실측
HANDOFF_RECENT_SOFT_CAP = 10        # Recent Changes 불릿 — drip-chat-planning 71건 실측 (rotate 는 5건 유지)
# METH-122 (전수조사 P3): 경고만으로는 안 지켜졌다 — cafe24 checkpoint 345줄/342KB·
# gamblescan TODO 761줄 실증. 규정의 2배(경성 한도) 초과 시 wrap --strict 가 fail —
# `methodology rotate` 로 기계 회전하면 즉시 해소되므로 fail-closed 의 탈출구가 있다.
LIVE_FILE_HARD_MULTIPLIER = 2
TODO_DONE_HARD_CAP = 20
ROTATE_KEEP_DONE = 4            # rotate 후 Done 유지 건수
ROTATE_KEEP_RECENT = 5          # rotate 후 HANDOFF Recent Changes 유지 건수
LIVE_ARCHIVE_DIR = Path("40_dev/snapshots/live-archive")
STALE_DAYS = 7                  # 신선도 경고 임계 (HANDOFF 날짜·wrap 미실행 vs 최근 커밋)


# `## Done (최근 6건 …)`·`## Blocked — 외부 게이트` 처럼 제목 뒤 부연을 단 repo 가 많다(gamblescan).
# 완전일치로 찾으면 Done 상한이 무력해지고 칸반 섹션이 «부재»로 오판된다(METH-149).
DONE_SECTION_RE = r"^##\s+Done\b[^\n]*$(.*?)(?=^##\s|\Z)"


def _kanban_heading(line: str, sec: str) -> bool:
    """`## Done`·`## Done (최근 6건)`·`## Blocked — 외부 게이트` 를 같은 섹션으로 본다."""
    t = line.strip()
    return t == sec or bool(re.match(rf"^{re.escape(sec)}(?:\s+[\(\[—–:-]|\s*$)", t))


def _todo_done_count(text: str) -> int:
    section = re.search(DONE_SECTION_RE, text, re.MULTILINE | re.DOTALL)
    return len(re.findall(r"^###\s+", section.group(1), re.MULTILINE)) if section else 0


def live_file_hard_violations(target: Path) -> list[str]:
    """경성 한도(규정 2배·Done 20건) 위반 — wrap --strict 를 fail 시키는 수준 (METH-122)."""
    violations: list[str] = []
    for rel, limit in LIVE_FILE_LINE_LIMITS.items():
        p = target / rel
        if p.exists():
            n = len(read_text(p).splitlines())
            if n > limit * LIVE_FILE_HARD_MULTIPLIER:
                violations.append(f"{rel}: {n}줄 — 경성 한도(≤{limit * LIVE_FILE_HARD_MULTIPLIER}줄) 초과")
    todo_p = target / "TODO.md"
    if todo_p.exists():
        done = _todo_done_count(read_text(todo_p))
        if done > TODO_DONE_HARD_CAP:
            violations.append(f"TODO.md Done {done}건 — 경성 한도(≤{TODO_DONE_HARD_CAP}건) 초과")
    return violations


# ─── 라이브 파일 구조 검증 (METH-142) ──────────────────────────────────────
# 사이즈 린트가 «너무 큰가»를 본다면 이것은 «파싱 가능한가»를 본다.
# 계기(상류 실사고 2026-09-02): 라이브 파일을 인덱스 기반으로 편집하다 `# HANDOFF.md`
# 제목 줄을 덮어썼고, 그 뒤 Working-on 갱신이 그 자리에 쌓여 **원래 Working-on 이
# 스테일인 채 둘이 공존**했다. boot 파서는 첫 매치를 읽으므로 출력은 정상으로 보였고,
# PR 6개를 지나도록 아무도 못 봤다. 지침 19 §8b.3(편집 후 구조 검증)의 기계화다.
#
# **판정 경계**: 모호성(중복)만 error 로 막고, 부재·형식 드리프트는 warn 이다.
# 다운스트림 12곳 실측 결과 Working-on 부재 7곳·H1 부재 1곳·칸반 섹션 부재 2곳이라,
# 이것들을 fail 로 잡으면 가드가 매 push 를 막아 곧 무시당한다(지침 23 §4-3: 규칙을
# 넓히기 전에 신규 적중분을 전수 재측정). 중복은 실측 0건 — 즉 오탐 없이 사고만 잡는다.

WORKING_ON_RE = r"^-\s+(?:\*\*)?Working on(?:\*\*)?[ \t]*:"
KANBAN_SECTIONS = ("## Backlog", "## Ready", "## InProgress", "## Blocked", "## Done")


def live_file_structure_issues(target: Path) -> tuple[list[str], list[str]]:
    """라이브 파일 구조 검사 — (errors, warnings).

    errors = 파서가 «조용히 하나를 골라야 하는» 모호성. warnings = 부재·드리프트.
    """
    errors: list[str] = []
    warnings: list[str] = []

    h = target / "HANDOFF.md"
    if h.exists():
        lines = read_text(h).splitlines()
        working = [i + 1 for i, l in enumerate(lines) if re.match(WORKING_ON_RE, l)]
        if len(working) > 1:
            errors.append(
                f"HANDOFF.md: 'Working on' 불릿이 {len(working)}개다(행 {working}) — "
                "boot 는 첫 줄만 읽으므로 나머지는 스테일인 채 숨는다. 한 줄만 남겨라")
        elif not working:
            warnings.append("HANDOFF.md: 'Working on' 불릿이 없다 — boot 가 현재 포커스를 못 보여준다")
        first = next((l for l in lines if l.strip()), "")
        if not first.startswith("# "):
            warnings.append(
                f"HANDOFF.md: 첫 내용 줄이 제목(`# `)이 아니다 — 편집 사고로 제목이 덮였을 수 있다: {first[:40]!r}")
        for sec in ("## Active Links", "## Recent Changes"):
            if sum(1 for l in lines if l.strip() == sec) > 1:
                errors.append(f"HANDOFF.md: '{sec}' 섹션이 중복이다 — 어느 쪽이 정본인지 파서가 모른다")

    todo = target / "TODO.md"
    if todo.exists():
        lines = read_text(todo).splitlines()
        for i, l in enumerate(lines):
            # ai-icons 실측: 머리 주석 속 백틱이 분절돼 «## InProgress`, `## Blocked`, `## Done» 한 줄이
            # 됐고, «Done 으로 이동» 편집이 그 아래 가짜 구획으로 들어가 완료 6건이 Done 밖에 숨었다.
            if l.startswith("## ") and l.count("## ") > 1:
                errors.append(f"TODO.md: {i + 1}행이 여러 섹션 제목을 한 줄에 품었다 — 깨진 헤더다: {l[:60]!r}")
        for sec in KANBAN_SECTIONS:
            n = sum(1 for l in lines if _kanban_heading(l, sec))
            if n > 1:
                errors.append(f"TODO.md: 칸반 섹션 '{sec}' 이 {n}개다 — 대시보드 파싱이 갈린다")
            elif n == 0:
                warnings.append(f"TODO.md: 칸반 섹션 '{sec}' 이 없다 — 대시보드에서 그 칼럼이 비어 보인다")

    return errors, warnings


class RotateOrderError(Exception):
    """Done 문서 순서가 최신-우선 관례를 어겼다 — 조용한 아카이브 대신 중단(METH-142).

    캡슐 `icons__2026-08-22_rotate-assumes-sorted-done`: `items[:keep]` 는 «문서 상위
    N건»인데 docstring 은 «최신 keep건»이라 주장했다. 순서가 어긋나면 최신 항목이
    조용히 아카이브된다(지침 23 §1-1 무음 실패). 상류 TODO 에서도 재현 — METH-116
    (2026-07-25)이 131·136·135(2026-08-07)보다 위에 있었다.
    """


def _item_date(item: str) -> str | None:
    """Done 항목에서 대표 날짜(ISO) — 없으면 None.

    날짜 필드가 없는 항목이 흔해서(상류 실측 9건 중 6건) *정렬 키*로는 못 쓴다.
    읽어낼 수 있는 날짜들의 **최대값**을 그 항목의 시점으로 본다 — 착수일이 아니라
    가장 최근 활동일이 완료 시점에 가깝기 때문(METH-116 은 07-25 착수·08-22 완료).
    """
    dates = re.findall(r"\d{4}-\d{2}-\d{2}", item)
    return max(dates) if dates else None


def _assert_done_order(kept: list[str], moved: list[str]) -> None:
    """아카이브 경계가 날짜를 역전시키면 RotateOrderError.

    검사 범위는 **경계를 넘는 역전**뿐이다 — 유지 항목 사이의 순서는 피해가 없다.
    날짜가 없는 항목은 판정 대상에서 빠진다(지침 23 §1-2: 검사 못 함 ≠ 깨끗함 —
    호출부가 미판정 건수를 보고한다).
    """
    kept_dates = [d for d in (_item_date(i) for i in kept) if d]
    if not kept_dates:
        return
    oldest_kept = min(kept_dates)
    for item in moved:
        d = _item_date(item)
        if d and d > oldest_kept:
            title = item.splitlines()[0].lstrip("# ").strip()
            return _raise_order_error(title, d, oldest_kept)


def _raise_order_error(title: str, moved_date: str, oldest_kept: str) -> None:
    raise RotateOrderError(
        f"아카이브 대상 «{title}»({moved_date})이 유지 대상 최고참({oldest_kept})보다 최신이다 — "
        "Done 순서가 최신-우선이 아니다. TODO 를 재정렬한 뒤 다시 실행하거나, "
        "순서가 의도된 것이면 --force-order 로 진행한다."
    )


def _rotate_todo_done(text: str, keep: int = ROTATE_KEEP_DONE,
                      force_order: bool = False) -> tuple[str, str, int, int]:
    """TODO Done 섹션에서 최신 keep건만 남기고 나머지를 아카이브 블록으로 분리.

    반환: (새 TODO 텍스트, 아카이브 md, 이관 건수, 날짜 미판정 건수).
    Done 항목 순서는 최신-우선 관례를 따르며, **그 가정을 검사한다**(METH-142).
    """
    m = re.search(r"^##\s+Done\b[^\n]*$\n(.*?)(?=^##\s|\Z)", text, re.MULTILINE | re.DOTALL)
    if not m:
        return text, "", 0, 0
    body = m.group(1)
    parts = re.split(r"(?=^###\s+)", body, flags=re.MULTILINE)
    head = parts[0] if parts and not parts[0].startswith("### ") else ""
    items = [p for p in parts if p.startswith("### ")]
    if len(items) <= keep:
        return text, "", 0, 0
    kept, moved = items[:keep], items[keep:]
    if not force_order:
        _assert_done_order(kept, moved)
    undated = sum(1 for i in items if _item_date(i) is None)
    # 항목 이후의 꼬리 주석(> ...)은 head/kept 에 안 섞이도록 마지막 항목에서 분리하지 않고 그대로 둔다
    new_body = head + "".join(kept)
    new_text = text[:m.start(1)] + new_body + text[m.end(1):]
    archive = "".join(moved).rstrip() + "\n"
    return new_text, archive, len(moved), undated


def _rotate_recent_changes(text: str, keep: int = ROTATE_KEEP_RECENT) -> tuple[str, str, int]:
    """HANDOFF Recent Changes 불릿을 최신 keep건만 유지, 초과분 아카이브 분리."""
    m = re.search(r"^##\s+Recent Changes\s*$\n(.*?)(?=^##\s|\Z)", text, re.MULTILINE | re.DOTALL)
    if not m:
        return text, "", 0
    body = m.group(1)
    lines = body.splitlines(keepends=True)
    bullets: list[int] = [i for i, ln in enumerate(lines) if ln.startswith("- ")]
    if len(bullets) <= keep:
        return text, "", 0
    cut = bullets[keep]
    kept_lines, moved_lines = lines[:cut], lines[cut:]
    new_text = text[:m.start(1)] + "".join(kept_lines) + text[m.end(1):]
    archive = "".join(moved_lines).rstrip() + "\n"
    return new_text, archive, len(bullets) - keep


# 날짜 지난 줄 회전. 줄수 상한은 긴 줄과 누적된 «이전 업데이트» 불릿으로 우회됐다.
# 2026-12 실측: 3개 repo 의 HANDOFF 가 40,000~56,000자였고, 그중 75~88% 가 60일 넘은 날짜만 가진 줄이었다.
# 요약하지 않는다. 줄에 적힌 가장 늦은 날짜가 기준일보다 오래됐으면 줄을 통째로 보관함으로 옮긴다.
# 남기는 것: 제목, 인용, 표, 빈 줄, 날짜 없는 줄, 상태 키 줄, 그리고 아직 살아 있을 수 있는 절 전체.
STALE_KEEP_KEY_RE = re.compile(
    r"^\s*[-*]?\s*\*\*(Working on|Current Focus|Current mode|Next TODO|Blockers?|Mode)\*\*", re.IGNORECASE)
# «**이름**: 값» 꼴은 상태를 적은 줄로 보고 남긴다. 확정한 날짜가 오래됐어도 내용은 지금 상태다.
# 이름에 날짜나 괄호가 들어간 줄(«**Previous update (2026-08-31)**:»)은 이력이라 여기 걸리지 않는다.
STALE_KEEP_LABEL_RE = re.compile(r"^\s*(?:[-*]\s+)?\*\*[^*()0-9]{1,30}\*\*\s*[:：]")
STALE_PROTECT_SECTION_RE = re.compile(
    r"blocker|open issue|open decision|active link|verified|next best|recent change", re.IGNORECASE)
_STALE_DATE_RE = re.compile(r"(?<![\d.])(?:(20\d\d)-)?(\d{1,2})-(\d{2})(?![\d-])")


def _latest_date_in(line: str, today: date) -> date | None:
    """줄에 적힌 날짜 가운데 가장 늦은 것. 연도 없는 MM-DD 는 오늘 이전의 가장 가까운 해로 본다."""
    best = None
    for y, mo, d in _STALE_DATE_RE.findall(line):
        try:
            c = date(int(y) if y else today.year, int(mo), int(d))
        except ValueError:
            continue
        if not y and c > today:
            c = c.replace(year=today.year - 1)
        if c <= today and (best is None or c > best):
            best = c
    return best


def _rotate_stale_lines(text: str, days: int, today: date) -> tuple[str, str, int]:
    """HANDOFF 에서 가장 늦은 날짜가 days 일보다 오래된 줄을 보관용으로 분리한다. (새 본문, 보관분, 줄 수)"""
    kept: list[str] = []
    moved: list[str] = []
    section = ""
    marker_at = None
    gap = False
    for ln in text.split("\n"):
        if ln.startswith("## "):
            section = ln
        stay = (not ln.strip() or ln.startswith("#") or ln.startswith(">") or ln.lstrip().startswith("|")
                or STALE_PROTECT_SECTION_RE.search(section) or STALE_KEEP_KEY_RE.match(ln)
                or STALE_KEEP_LABEL_RE.match(ln))
        if not stay:
            d = _latest_date_in(ln, today)
            if d is not None and (today - d).days > days:
                if marker_at is None:
                    marker_at = len(kept)
                    kept.append("")  # 안내 줄 자리
                moved.append(ln)
                gap = True
                continue
        if not ln.strip() and gap and kept and not kept[-1].strip():
            continue  # 줄이 빠진 자리에 빈 줄이 겹치면 하나만 남긴다
        if ln.strip():
            gap = False
        kept.append(ln)
    if not moved:
        return text, "", 0
    kept[marker_at] = (f"> 날짜가 {days}일 넘은 줄 {len(moved)}개는 `{LIVE_ARCHIVE_DIR}/` 의 handoff-stale 파일로 옮겼다. "
                       "지금도 유효한 내용이면 오늘 날짜로 다시 적는다.")
    return "\n".join(kept), "\n".join(moved).rstrip() + "\n", len(moved)


# ship 이 커밋하지 않는 생성물 — 관찰로그·HEAD 에서 언제든 재계산된다 (METH-147 판단 ①).
GENERATED_PATHS: tuple[str, ...] = (".ai/wrap-state.json", "50_resources/prompting-report.md")
_GENERATED_IGNORE_BLOCK = (
    "\n# methodology 생성물 — 커밋하지 않는다 (METH-147: PR 충돌의 절반이 이 두 파일이었다)\n"
    ".ai/wrap-state.json\n50_resources/prompting-report.md\n")


def _ensure_generated_ignored(target: Path) -> bool:
    """`.gitignore` 에 생성물 제외 블록이 없으면 추가(멱등). 추가했으면 True."""
    gi = target / ".gitignore"
    cur = read_text(gi) if gi.exists() else ""
    if all(rel in cur for rel in GENERATED_PATHS):
        return False
    write_text(gi, cur.rstrip("\n") + "\n" + _GENERATED_IGNORE_BLOCK)
    return True


def _shared_checkout_foreign_files(target: Path) -> tuple[int, list[str]] | None:
    """공유 체크아웃(워크트리 ≥2, 현재가 주 체크아웃)이면 (워크트리 수, 커밋 후보 경로) — 아니면 None.

    ship 은 «누구 파일인지» 알 수 없다. 그래서 감지 + 열거 + 확인으로 간다(METH-147, 지침 30 §1
    의 마지막 방어선). 격리 워크트리 안에서 ship 하면 걸리지 않는다 — 그것이 정본 절차다.
    """
    try:
        wts = subprocess.check_output(["git", "-C", str(target), "worktree", "list", "--porcelain"],
                                      text=True, stderr=subprocess.DEVNULL)
        common = subprocess.check_output(["git", "-C", str(target), "rev-parse", "--git-common-dir"],
                                         text=True, stderr=subprocess.DEVNULL).strip()
        gitdir = subprocess.check_output(["git", "-C", str(target), "rev-parse", "--git-dir"],
                                         text=True, stderr=subprocess.DEVNULL).strip()
    except Exception:  # noqa: BLE001
        return None
    n = sum(1 for l in wts.splitlines() if l.startswith("worktree "))
    is_main = (target / common).resolve() == (target / gitdir).resolve() if common and gitdir else False
    if n < 2 or not is_main:
        return None
    try:
        st = subprocess.check_output(
            ["git", "-C", str(target), "-c", "core.quotePath=false", "status", "--porcelain", "-uall"],
            text=True, stderr=subprocess.DEVNULL)
    except Exception:  # noqa: BLE001
        return None
    # METH-151 판단 D4: 추적 파일 수정은 열거하지 않는다 — 워크트리가 있기만 하면 매 ship 에
    # 발동해 165회 중 91회 우회 학습됐고, 실사고(남의 미커밋 관찰로그 4건 흡수)는 못 막았다
    # (drip-chat-planning e231a62). 실사고 유형은 «남이 만든 새 파일»이다 — 미추적 신규만 본다.
    # 이 세션의 관찰로그 1건(가장 최근 것)은 정상 산출물이라 제외하고, 2건 이상이면 전부 보인다.
    untracked = [l[3:].strip().strip('"') for l in st.splitlines() if l.startswith("?? ")]
    obs = sorted((u for u in untracked if "/ai_observations/" in f"/{u}"),
                 key=lambda u: (target / u).stat().st_mtime if (target / u).exists() else 0)
    if len(obs) == 1:
        untracked = [u for u in untracked if u != obs[0]]
    return (n, untracked) if untracked else None


LARGE_NEW_FILE_BYTES = 1_048_576


def _large_new_files(target: Path) -> list[tuple[str, int]]:
    """인덱스에 새로 추가된(A) 1MB 이상 파일 — [(경로, 바이트)] (METH-149)."""
    try:
        out = subprocess.check_output(
            ["git", "-C", str(target), "-c", "core.quotePath=false", "diff", "--cached",
             "--name-only", "--diff-filter=A"], text=True, stderr=subprocess.DEVNULL)
    except Exception:  # noqa: BLE001
        return []
    big = []
    for rel in (l.strip() for l in out.splitlines() if l.strip()):
        fp = target / rel
        try:
            size = fp.stat().st_size
        except OSError:
            continue
        if size >= LARGE_NEW_FILE_BYTES:
            big.append((rel, size))
    return big


def _externally_staged(target: Path) -> list[str]:
    """인덱스에 있는데 작업트리 변경이 아닌 경로 — 남이 스테이징해 둔 것 (METH-142).

    공유 체크아웃에서 `--no-add-all` 로 ship 하면 **인덱스를 그대로 커밋**한다.
    다른 세션이 자기 작업을 스테이징해 두었으면 그것이 함께 커밋된다 — 실사고:
    미완성 참조가 섞여 프로덕션이 깨졌다(캡슐 icons__2026-08-27_ship-add-all-on-shared-checkout).
    staged 집합에서 «작업트리에서도 수정 중»인 경로를 뺀 나머지를 외부분으로 본다.
    """
    def _names(*args: str) -> set[str]:
        try:
            out = subprocess.check_output(
                ["git", "-C", str(target), *args], text=True, stderr=subprocess.DEVNULL)
        except subprocess.CalledProcessError:
            return set()
        return {l.strip() for l in out.splitlines() if l.strip()}

    staged = _names("diff", "--cached", "--name-only")
    dirty = _names("diff", "--name-only")            # 작업트리 미스테이징 변경
    untracked = _names("ls-files", "--others", "--exclude-standard")
    return sorted(staged - dirty - untracked)


def _max_todo_id(text: str, prefix: str) -> int:
    nums = [int(n) for n in re.findall(rf"\b{re.escape(prefix)}-(\d+)\b", text)]
    return max(nums) if nums else 0


def _infer_todo_prefix(text: str) -> str | None:
    """TODO 항목 제목(`### PREFIX-N`)의 최빈 접두어 — reserve 기본값 (METH-149).

    기본값이 METH 고정이라 lifeManager 에서 3회 `id/METH-1·2·3` 이 원격에 만들어졌다.
    """
    found = re.findall(r"^###\s+(?:~~)?([A-Z][A-Z0-9]*)-\d+\b", text, re.MULTILINE)
    if not found:
        return None
    counts: dict[str, int] = {}
    for f in found:
        counts[f] = counts.get(f, 0) + 1
    return max(counts.items(), key=lambda kv: kv[1])[0]


def _todo_id_width(text: str, prefix: str) -> int:
    """기존 ID 의 0 채움 폭 — `I18N-002` 류 repo 에 `id/I18N-2` 를 발급하던 불일치 (gamblescan)."""
    widths = [len(n) for n in re.findall(rf"\b{re.escape(prefix)}-(\d+)\b", text) if n.startswith("0")]
    return max(widths) if widths else 0


def _todo_archive_texts(target: Path) -> list[str]:
    """회전된 TODO 아카이브 — 여기 있는 번호도 «쓴 번호»다(gamblescan I18N-002·NEWS-005 재발급)."""
    out: list[str] = []
    for pattern in ("40_dev/snapshots/live-archive/*", "40_dev/snapshots/*todo*archive*", "docs/snapshots/*todo*archive*"):
        for f in target.glob(pattern):
            if f.is_file() and f.suffix == ".md":
                try:
                    out.append(read_text(f))
                except Exception:  # noqa: BLE001
                    continue
    return out


def cmd_reserve(args: argparse.Namespace) -> int:
    """TODO ID 원자적 예약 — 원격 태그 `id/<PREFIX>-N` (METH-147 판단 ③).

    병렬 세션이 같은 번호를 선점해 충돌·커밋 혼입이 월 3건 이상(cafe24-renewal·icons).
    세션 접미사 ID 는 안정 ID 원칙(지침 02)과 대시보드 파싱을 흔든다. 대신 **원격 태그
    생성의 원자성**을 쓴다 — 같은 이름의 태그 push 는 둘 중 하나만 성공한다. 번호는
    origin/main·로컬 TODO·기존 예약 태그의 최댓값 + 1 부터 시도하고, 선점당하면 다음 번호.
    """
    target = Path(args.path or ".").resolve()
    tp0 = target / "TODO.md"
    prefix = args.prefix or (_infer_todo_prefix(read_text(tp0)) if tp0.exists() else None)
    if not prefix:
        err("ID 접두어를 TODO.md 에서 추론하지 못했다 — `--prefix <PREFIX>` 로 지정하라.")
        return 1
    if not args.prefix:
        info(f"접두어 {prefix} — TODO.md 최빈 접두어에서 추론 (다르면 --prefix)")
    subprocess.run(["git", "-C", str(target), "fetch", "-q", "origin", "--tags"], capture_output=True)
    texts = []
    for src in (["show", "origin/main:TODO.md"], ["show", "origin/master:TODO.md"]):
        try:
            texts.append(subprocess.check_output(["git", "-C", str(target), *src], text=True, stderr=subprocess.DEVNULL))
            break
        except Exception:  # noqa: BLE001
            continue
    tp = target / "TODO.md"
    if tp.exists():
        texts.append(read_text(tp))
    try:
        tags = subprocess.check_output(["git", "-C", str(target), "tag", "-l", f"id/{prefix}-*"],
                                       text=True, stderr=subprocess.DEVNULL)
    except Exception:  # noqa: BLE001
        tags = ""
    texts.extend(_todo_archive_texts(target))
    n = max([_max_todo_id(x, prefix) for x in texts] + [_max_todo_id(tags, prefix)]) + 1
    width = max([_todo_id_width(x, prefix) for x in texts] + [0])
    for _ in range(8):
        num = str(n).zfill(width)
        tag = f"id/{prefix}-{num}"
        mk = subprocess.run(["git", "-C", str(target), "tag", tag], capture_output=True)
        if mk.returncode != 0:
            n += 1
            continue
        push = subprocess.run(["git", "-C", str(target), "push", "-q", "origin", f"refs/tags/{tag}"],
                              capture_output=True, text=True)
        if push.returncode == 0:
            ok(f"예약: {prefix}-{num}  (원격 태그 {tag})")
            print(f"{prefix}-{num}")
            return 0
        subprocess.run(["git", "-C", str(target), "tag", "-d", tag], capture_output=True)
        if "already exists" in (push.stderr or "") or "rejected" in (push.stderr or ""):
            n += 1   # 다른 세션이 먼저 잡았다
            continue
        err(f"태그 push 실패: {push.stderr.strip()[:200]}")
        return 1
    err("8회 시도 내 예약 실패 — 원격 태그 상태를 확인하라(`git ls-remote --tags origin 'id/*'`)")
    return 1


def cmd_shared_paths(args: argparse.Namespace) -> int:
    """sync 가 덮어쓰는 방법론 관리 경로 목록 출력 — 훅의 sync 판정 단일 소스 (METH-142).

    pre-push 훅이 «이 push 가 방법론 sync 인가»를 커밋 메시지가 아니라 **변경 경로**로
    판정하려면 이 목록이 필요하다. 셸에 한 벌 더 복사하면 MANIFEST 가 바뀔 때 갈라진다
    (지침 19 §8b.1). 한 줄에 하나씩, repo 상대경로.
    """
    for rel in MANIFEST["shared_paths"]:
        print(rel)
    # managed_files(CLAUDE.md·AGENTS.md 등 마커 머지 파일)도 sync 가 갱신한다 — 빠지면 CLAUDE.md
    # 한 줄이 바뀐 sync push 가 «관리 경로 밖 변경»으로 wrap 검증에 걸린다(METH-147 전파에서
    # 훅 설치 3 repo 전부 차단 실사고).
    for item in MANIFEST.get("managed_files", []):
        rel = item[1] if isinstance(item, (list, tuple)) and len(item) > 1 else (item if isinstance(item, str) else None)
        if rel:
            print(rel)
    print(".methodology-version")   # sync 가 함께 갱신하는 버전 파일
    return 0


def cmd_dev_check(args: argparse.Namespace) -> int:
    """이 프로젝트에서 뜬 dev 서버 감지 — build 충돌 가드의 단일 판정 지점 (METH-142).

    `60_tools/build-guard.sh` 가 이 명령을 호출한다. 같은 판정을 셸에 한 벌 더 두면
    한쪽만 고쳐진다 — 실제로 METH-131 의 cwd 스코프가 파이썬 경로에만 들어가고
    사람이 지나는 셸 경로는 머신 전역 `pgrep` 인 채로 남았다(캡슐
    `icons__2026-08-27_build-guard-judge-by-cwd`). 지침 19 §8b.1 의 자기적용.

    exit 0 = 뜬 서버 없음, 1 = 이 프로젝트의 dev 서버 실행 중.
    """
    target = Path(args.path or ".").resolve()
    found = _dev_server_running(target)
    if found is None:
        return 0
    print(found)
    return 1


def cmd_rotate(args: argparse.Namespace) -> int:
    """라이브 파일 기계 회전 — 초과분을 40_dev/snapshots/live-archive/ 로 이관 (METH-122).

    삭제하지 않는다 — 아카이브로 옮기고 라이브에는 요지만 남긴다.
    TODO Done(최신 4건 유지)·HANDOFF Recent Changes(5건 유지)·checkpoint(--checkpoint 시
    전체 사본 아카이브 후 상단 요지만 유지). 기본 dry-run, --apply 로 실행.
    """
    target = Path(args.path or ".").resolve()
    today = utc_date()
    arch_dir = target / LIVE_ARCHIVE_DIR
    actions: list[tuple[Path, str, Path, str]] = []  # (라이브 파일, 새 내용, 아카이브 파일, 아카이브 내용)

    todo_p = target / "TODO.md"
    if todo_p.exists():
        try:
            new_text, archive, moved, undated = _rotate_todo_done(
                read_text(todo_p), force_order=args.force_order)
        except RotateOrderError as e:
            err(f"TODO.md 회전 중단 — {e}")
            return 1
        if moved:
            header = f"# TODO Done 아카이브 — {today} rotate ({moved}건)\n\n> 정본 이력은 git log·PR. 이 파일은 열람용 사본.\n\n"
            actions.append((todo_p, new_text, arch_dir / f"{today}_todo-done.md", header + archive))
            info(f"TODO.md: Done {moved}건 이관 예정 (최신 {ROTATE_KEEP_DONE}건 유지)")
            if undated:
                warn(f"TODO.md: Done {undated}건은 날짜가 없어 순서 검사 대상에서 빠졌다 "
                     "— 통과가 «순서가 옳다»는 뜻은 아니다(지침 23 §1-2)")

    ho_p = target / "HANDOFF.md"
    if ho_p.exists():
        ho_text = read_text(ho_p)
        new_text, archive, moved = _rotate_recent_changes(ho_text)
        if moved:
            header = f"# HANDOFF Recent Changes 아카이브 — {today} rotate ({moved}건)\n\n"
            actions.append((ho_p, new_text, arch_dir / f"{today}_handoff-recent.md", header + archive))
            info(f"HANDOFF.md: Recent Changes {moved}건 이관 예정 (최신 {ROTATE_KEEP_RECENT}건 유지)")
            ho_text = new_text
        stale_days = getattr(args, "stale_days", None)
        if stale_days:
            before = len(ho_text)
            new_text, archive, moved = _rotate_stale_lines(ho_text, stale_days, date.fromisoformat(today))
            if moved:
                header = (f"# HANDOFF 날짜 지난 줄 보관 ({today} rotate, {stale_days}일 기준, {moved}줄)\n\n"
                          "> 원문 그대로 옮긴 사본이다. 요약하거나 고치지 않았다.\n\n")
                actions.append((ho_p, new_text, arch_dir / f"{today}_handoff-stale.md", header + archive))
                info(f"HANDOFF.md: {stale_days}일 넘은 줄 {moved}개 이관 예정 ({before:,}자 → {len(new_text):,}자)")

    cp_p = target / ".ai" / "checkpoint.md"
    if args.checkpoint and cp_p.exists():
        cp_text = read_text(cp_p)
        cp_lines = cp_text.splitlines(keepends=True)
        limit = LIVE_FILE_LINE_LIMITS[".ai/checkpoint.md"]
        kept, archived, n_moved = _rotate_checkpoint_sessions(cp_text)
        if n_moved:
            header = f"# checkpoint 세션 절 아카이브 — {today} rotate ({n_moved}절)\n\n"
            actions.append((cp_p, kept, arch_dir / f"{today}_checkpoint.md", header + archived))
            info(f"checkpoint: 세션 절 {n_moved}개 이관 예정 (최신 {CHECKPOINT_KEEP_SESSIONS}절 유지)")
        elif len(cp_lines) > limit:
            keep_n = 40
            stub = "".join(cp_lines[:keep_n]) + (
                f"\n> (이하 {len(cp_lines) - keep_n}줄은 {LIVE_ARCHIVE_DIR}/{today}_checkpoint.md 로 "
                "rotate 아카이브 — 다음 세션은 이 파일을 새로 덮어쓴다)\n")
            actions.append((cp_p, stub, arch_dir / f"{today}_checkpoint.md", cp_text))
            info(f"checkpoint: {len(cp_lines)}줄 → 상단 {keep_n}줄 + 전체 사본 아카이브 예정")

    if not actions:
        ok("회전 대상 없음 — 라이브 파일이 규정 이내이거나 초과분 없음.")
        return 0
    if not args.apply:
        info("dry-run — 실제 이관은 --apply")
        return 0
    arch_dir.mkdir(parents=True, exist_ok=True)
    for live, new_text, arch, arch_text in actions:
        if arch.exists():
            arch_text = read_text(arch).rstrip() + "\n\n---\n\n" + arch_text
        write_text(arch, arch_text)
        write_text(live, new_text)
        ok(f"{live.relative_to(target)} → {arch.relative_to(target)}")
    info("커밋은 ship 으로. wrap 은 회전된 콘텐츠 변경을 갱신으로 인정한다.")
    return 0


# METH-151 판단 D1 (ADR-006): checkpoint = **세션별 절**, 최신이 맨 위. 동시 세션 4개 repo 가 이미
# 이렇게 적응했고(ai-icons 절 30개), «매 세션 덮어씀» 규칙과 지침 30 §6 «맨 위 prepend» 가 서로
# 어긋나 있었다. 절 = 날짜를 품은 H2(`## 2026-11-09 · slug`). 최신 N절만 남기고 나머지는 아카이브.
CHECKPOINT_KEEP_SESSIONS = 3
_CHECKPOINT_SESSION_RE = re.compile(r"^##\s+.*\b\d{4}-\d{2}-\d{2}\b", re.MULTILINE)


def _checkpoint_session_count(text: str) -> int:
    return len(_CHECKPOINT_SESSION_RE.findall(text))


def _rotate_checkpoint_sessions(text: str, keep: int = CHECKPOINT_KEEP_SESSIONS) -> tuple[str, str, int]:
    """(유지 텍스트, 아카이브 텍스트, 이관 절 수). 절이 keep 이하이면 (text, "", 0)."""
    starts = [m.start() for m in _CHECKPOINT_SESSION_RE.finditer(text)]
    if len(starts) <= keep:
        return text, "", 0
    cut = starts[keep]
    return text[:cut].rstrip("\n") + "\n", text[cut:], len(starts) - keep


def _latest_commit_date(target: Path) -> str | None:
    try:
        out = subprocess.check_output(
            ["git", "-C", str(target), "log", "-1", "--format=%cs"],
            text=True, stderr=subprocess.DEVNULL).strip()
        return out or None
    except Exception:
        return None


def staleness_warnings(target: Path) -> list[str]:
    """HANDOFF 날짜·wrap 미실행이 최근 커밋 대비 STALE_DAYS 이상 뒤처졌는지 (METH-122).

    전수조사 실증: insta-toon HANDOFF 13일 stale·invest-ops wrap 5일 미실행 — 무경고였다.
    """
    warnings: list[str] = []
    commit_date = _latest_commit_date(target)
    if not commit_date:
        return warnings
    try:
        commit_d = date.fromisoformat(commit_date)
    except ValueError:
        return warnings

    ho = target / "HANDOFF.md"
    if ho.exists():
        m = re.search(r"Working on.*?\((\d{4}-\d{2}-\d{2})\)", read_text(ho))
        if m:
            try:
                gap = (commit_d - date.fromisoformat(m.group(1))).days
                if gap > STALE_DAYS:
                    warnings.append(
                        f"HANDOFF 신선도: Working on 날짜({m.group(1)})가 최근 커밋({commit_date})보다 "
                        f"{gap}일 뒤처짐 — 실태와 어긋난 부팅 프라이머는 오독을 만든다")
            except ValueError:
                pass

    state = load_wrap_state(target)
    last = (state or {}).get("last_validated_at") or ""
    if last:
        try:
            last_d = date.fromisoformat(last[:10])
            gap = (commit_d - last_d).days
            if gap > STALE_DAYS:
                warnings.append(
                    f"wrap 미실행 감지: 마지막 검증({last[:10]}) 이후 커밋({commit_date})까지 {gap}일 — "
                    "세션 종료 규율이 끊겼다(라이브 파일 갱신 없이 커밋 진행 중)")
        except ValueError:
            pass
    return warnings


def _pkg_manager(target: Path) -> str:
    """lock 파일로 패키지 매니저를 단순 추정한다 (pnpm > yarn > npm)."""
    if (target / "pnpm-lock.yaml").exists():
        return "pnpm"
    if (target / "yarn.lock").exists():
        return "yarn"
    return "npm"


def _typecheck_cmd(manager: str) -> list[str]:
    """`tsc --noEmit` 실행 명령. npm 은 `--` 가 없으면 --noEmit 을 자기 옵션으로 삼킨다."""
    if manager == "npm":
        return ["npm", "exec", "--", "tsc", "--noEmit"]
    return [manager, "exec", "tsc", "--noEmit"]


def _dev_server_running(target: Path | None = None) -> str | None:
    """실행 중인 next dev 서버 감지 — build 충돌 가드 (METH-122, P6 7회 재발).

    target 이 주어지면 **그 프로젝트에서 뜬 dev 서버만** 본다.
    (캡슐 gamblescan__2026-07-31_ship-no-build-bypass-masked-break: 전역 pgrep 이
     타 프로젝트 dev 서버를 오탐 → 매번 --no-build 우회 → 빌드 파손이 은폐돼
     Vercel 전 배포가 Error. 오탐이 우회를 학습시키면 가드는 사라진 것과 같다.)
    """
    try:
        out = subprocess.run(["pgrep", "-fl", "next dev"], capture_output=True, text=True, timeout=10)
    except Exception:
        return None
    if out.returncode != 0 or not out.stdout.strip():
        return None
    # 자기적중 배제 — `pkill -f "next dev"`·이 가드 자신처럼 *명령 문자열에* 그 낱말을
    # 담고 있을 뿐인 프로세스(캡슐 build-guard-judge-by-cwd: 오탐 4회 중 1회가 이것).
    lines = [l for l in out.stdout.strip().splitlines()
             if l.strip() and not re.search(r"\b(pkill|pgrep|build-guard|methodology\.py)\b", l)]
    if not lines:
        return None
    if target is None:
        return lines[0]
    target = target.resolve()
    for line in lines:
        pid = line.split(None, 1)[0]
        cwd = _process_cwd(pid)
        if cwd is None:
            # cwd 판정 불가 → 안전하게 '이 프로젝트일 수 있다'로 본다(가드 유지)
            return f"{line}  (cwd 판정 불가 — 안전측 차단)"
        if cwd == target or target in cwd.parents or cwd in target.parents:
            return line
    return None


def _process_cwd(pid: str) -> Path | None:
    """PID 의 작업 디렉터리 — macOS/Linux 공통(lsof). 실패 시 None."""
    try:
        out = subprocess.run(["lsof", "-a", "-p", str(pid), "-d", "cwd", "-Fn"],
                             capture_output=True, text=True, timeout=10)
    except Exception:
        return None
    if out.returncode != 0:
        return None
    for line in out.stdout.splitlines():
        if line.startswith("n/"):
            return Path(line[1:]).resolve()
    return None


def _live_file_char_warnings(target: Path) -> list[str]:
    """글자 수·줄 길이·Recent 건수·Done 밖 완료 표기 — 줄수 한도 우회 탐지 (METH-149)."""
    out: list[str] = []
    for rel, limit in LIVE_FILE_CHAR_LIMITS.items():
        p = target / rel
        if not p.exists():
            continue
        text = read_text(p)
        if len(text) > limit:
            out.append(f"{rel}: {len(text):,}자 (규정 ≤{limit:,}자, {len(text)/limit:.1f}×) — 줄수는 지켜도 "
                       "내용이 쌓였다. 서사·완료 이력은 snapshots/live-archive 로 옮기고 요지만 남긴다. "
                       "기계 회전은 `methodology rotate --stale-days 60` 으로 먼저 본다.")
        if rel in LIVE_FILE_LINE_LIMITS:
            long_lines = [(i + 1, len(l)) for i, l in enumerate(text.splitlines())
                          if len(l) > LIVE_FILE_MAX_LINE_CHARS]
            if long_lines:
                worst = max(long_lines, key=lambda t: t[1])
                out.append(f"{rel}: {LIVE_FILE_MAX_LINE_CHARS:,}자 넘는 줄 {len(long_lines)}개(최장 {worst[0]}행 "
                           f"{worst[1]:,}자) — 상태 보드는 terse 1줄. 덧붙이기 대신 교체한다.")
    cp = target / ".ai" / "checkpoint.md"
    if cp.exists():
        n = _checkpoint_session_count(read_text(cp))
        if n > CHECKPOINT_KEEP_SESSIONS:
            out.append(f".ai/checkpoint.md: 세션 절 {n}개 (유지 {CHECKPOINT_KEEP_SESSIONS}절) — "
                       "`methodology rotate --checkpoint --apply` 로 오래된 절을 이관.")
    h = target / "HANDOFF.md"
    if h.exists():
        m = re.search(r"^##\s+Recent Changes[^\n]*\n(.*?)(?=^##\s|\Z)", read_text(h), re.MULTILINE | re.DOTALL)
        if m:
            n = len(re.findall(r"^-\s+", m.group(1), re.MULTILINE))
            if n > HANDOFF_RECENT_SOFT_CAP:
                out.append(f"HANDOFF.md: Recent Changes {n}건 (권장 5건) — `methodology rotate --apply` 로 회전.")
    t = target / "TODO.md"
    if t.exists():
        done_outside = 0
        current = None
        for line in read_text(t).splitlines():
            if line.startswith("## "):
                current = next((sec for sec in KANBAN_SECTIONS if _kanban_heading(line, sec)), line)
            elif line.startswith("### ") and current in ("## Backlog", "## Ready", "## InProgress", "## Blocked"):
                if "✅" in line or re.search(r"~~.+~~", line):
                    done_outside += 1
        if done_outside:
            out.append(f"TODO.md: Done 밖에 완료 표기(✅·취소선) 항목 {done_outside}건 — Done 집계를 우회한다. "
                       "Done 으로 옮기거나 rotate 로 아카이브(cafe24 실측: Ready 96건 중 93건 ✅).")
    return out


def live_file_size_warnings(target: Path) -> list[str]:
    """라이브 파일 비대화 경고 목록 — wrap·boot 공용.

    HANDOFF/checkpoint 줄수 초과 + TODO Done 아카이브 과다를 탐지.
    경고만 반환(실패 아님) — 이미 초과된 다운스트림의 ship 을 즉시 막지 않기 위함.
    """
    warnings: list[str] = []
    for rel, limit in LIVE_FILE_LINE_LIMITS.items():
        p = target / rel
        if not p.exists():
            continue
        n = len(read_text(p).splitlines())
        if n > limit:
            warnings.append(
                f"{rel}: {n}줄 (규정 ≤{limit}줄, {n/limit:.1f}×) — 트리밍 필요. "
                "오래된 내용은 git·40_dev/snapshots 로 이관하고 요지만 남긴다."
            )
    warnings.extend(_live_file_char_warnings(target))
    todo_p = target / "TODO.md"
    if todo_p.exists():
        try:
            section = re.search(
                DONE_SECTION_RE,
                read_text(todo_p), re.MULTILINE | re.DOTALL,
            )
            done = len(re.findall(r"^###\s+", section.group(1), re.MULTILINE)) if section else 0
            if done > TODO_DONE_SOFT_CAP:
                warnings.append(
                    f"TODO.md Done {done}건 (권장 ~4건) — 완료 아카이브 과다. "
                    "이전 완료는 git log·snapshots 로 이관."
                )
        except Exception:
            pass
    return warnings


def cmd_wrap(args: argparse.Namespace) -> int:
    """세션·작업 종료 검증 — 4개 라이브 파일 *실제 콘텐츠 갱신* 점검.

    동작 (v4.1+): wrap-state.json 의 sha256 과 비교하여 콘텐츠 변경 여부를 검증.
    동일 날짜에 ship 을 여러 번 해도 매번 *실제 내용 갱신* 없이는 통과 못 함.

    bootstrap: wrap-state.json 이 없으면 현재 상태를 baseline 으로 1회 저장 후 pass.
    --strict: 미갱신 1건이라도 있으면 exit code 1 (CI / pre-push hook 용).
    """
    target = Path(args.path or ".").resolve()
    today = datetime.now(timezone.utc).date().isoformat()
    info(f"wrap check: {target}  (today={today} UTC)")
    print()

    # baseline = HEAD (git 이면). json 은 non-git 폴백·과거 호환 (METH-147 판단 ①).
    state = head_wrap_state(target) or load_wrap_state(target)
    bootstrapped = False
    if state is None and getattr(args, "read_only", False):
        # 훅 경로(METH-146): 검사만 하고 아무것도 쓰지 않는다. baseline 이 없으면
        # 판정 불가이므로 pass 시키되 그 사실을 밝힌다 — 부트스트랩은 ship/wrap 몫.
        warn(".ai/wrap-state.json 없음 — read-only 라 부트스트랩하지 않고 pass (다음 ship 이 baseline 저장)")
        return 0
    if state is None:
        warn(".ai/wrap-state.json 없음 — 현재 파일 상태를 baseline 으로 부트스트랩.")
        warn("다음 wrap부터는 라이브 파일이 *실제로 변경*되어야 통과합니다.")
        state = bootstrap_wrap_state(target)
        bootstrapped = True

    checks: list[tuple[str, bool, str]] = []
    missing = 0

    # ── 1-3) 콘텐츠 해시 비교 ────────────────────────────────────────────────
    stored_files = state.get("files", {})
    for name, rel in _WRAP_TRACKED:
        p = target / rel
        if not p.exists():
            checks.append((name, False, "파일 없음 — 생성 필요"))
            missing += 1
            continue
        cur = file_sha256(p)
        old = (stored_files.get(name) or {}).get("sha256")
        if bootstrapped:
            checks.append((name, True, "bootstrapped (baseline 저장)"))
        elif old is None:
            checks.append((name, True, "신규 추적 (sha 등록)"))
        elif cur != old:
            checks.append((name, True, "콘텐츠 변경 확인 (sha 갱신)"))
        else:
            checks.append((
                name,
                False,
                "콘텐츠 미변경 (sha 동일) — 실제 내용 갱신 필요",
            ))
            missing += 1

    # ── 4) ai_observations — 직전 검증 이후 *새 파일* 1건 이상 + frontmatter 형식 검증 ─
    seen = set((state.get("observations") or {}).get("validated_files", []))
    cur_obs = list_observation_files(target)
    new_obs = [f for f in cur_obs if f not in seen]
    if not new_obs and not bootstrapped:
        # METH-151 판단 D3: 같은 세션의 연속 PR·land 재시도는 **오늘 날짜 관찰로그의 갱신**을
        # 인정한다(`observe --slug <같은> --force`). PR 마다 새 로그를 강제하자 마감·재시도용
        # 마이크로 로그가 9% 쌓였다(ai-icons). 새 작업 단위는 여전히 새 로그.
        updated = _observations_updated_today(target, cur_obs)
        if updated:
            new_obs = updated
    if bootstrapped:
        checks.append(("ai_observations/", True, "bootstrapped"))
    elif not new_obs:
        checks.append((
            "ai_observations/",
            False,
            f"신규 .md 없음 — `methodology observe --slug <s> --task-type <t> --summary <m>` 로 생성 필요",
        ))
        missing += 1
    else:
        # 새 파일들의 frontmatter 선행 검증 — CI 까지 안 가도 wrap 에서 즉시 fail
        invalid: list[tuple[str, list[str]]] = []
        for rel in new_obs:
            p = target / rel
            errs = validate_observation_file(p)
            if errs:
                invalid.append((rel, errs))
        if invalid:
            checks.append((
                "ai_observations/",
                False,
                f"신규 {len(new_obs)}건 중 {len(invalid)}건 형식 오류 — `methodology observe new ...` 사용 권장",
            ))
            for rel, errs in invalid:
                print(f"    \033[31m·\033[0m {rel}:")
                for e in errs:
                    print(f"        {e}")
            missing += 1
        else:
            checks.append((
                "ai_observations/",
                True,
                f"새 관찰 로그 {len(new_obs)}건 (형식 검증 통과)",
            ))

    # 출력
    for name, ok_flag, hint in checks:
        mark = "\033[32m✓\033[0m" if ok_flag else "\033[31m✗\033[0m"
        print(f"  {mark} {name:<28} — {hint}")

    # git status 요약
    print()
    info("git status 요약:")
    try:
        out = subprocess.check_output(
            ["git", "-C", str(target), "status", "--short"], text=True
        )
        if out.strip():
            for line in out.strip().split("\n")[:15]:
                print(f"    {line}")
            count = len(out.strip().split("\n"))
            if count > 15:
                print(f"    ... 총 {count}건")
        else:
            print("    (변경 없음)")
    except Exception as e:
        warn(f"git status 실패: {e}")

    # ── WIP 캡 린트 (METH-086) — TODO ## InProgress 최대 3 (경고, 실패 아님) ──
    todo_p = target / "TODO.md"
    if todo_p.exists():
        try:
            section = re.search(
                r"^##\s+InProgress\s*$(.*?)(?=^##\s|\Z)",
                read_text(todo_p), re.MULTILINE | re.DOTALL,
            )
            wip = len(re.findall(r"^###\s+", section.group(1), re.MULTILINE)) if section else 0
            if wip > 3:
                warn(f"WIP 캡 초과: InProgress {wip}건 (권장 ≤3) — 미완결 누적·AI 팬아웃 신호. 완료 처리하거나 Blocked/Ready로 이동 검토.")
        except Exception:
            pass

    # ── 라이브 파일 사이즈 린트 (METH-101) — 비대화 방지 (경고, 실패 아님) ──
    # 비대한 HANDOFF/checkpoint 는 부팅 프라이머로 무력 → 새 세션이 '프로세스를 모른 채' 시작하는 주원인.
    size_warns = live_file_size_warnings(target)
    for w in size_warns:
        warn(f"사이즈: {w}")

    # ── 프롬프팅 리포트 자동 갱신 (METH-118) — 기록이 있으면 wrap 마다 최신화 ──
    # read-only(훅 경로, METH-146)에서는 건너뛴다: 훅이 남긴 리포트 갱신이 repo 를
    # dirty 로 만들어 다음 sync-all 이 «진행 중 작업»으로 오인해 skip 했다(하루 2회 실사고).
    try:
        if not getattr(args, "read_only", False) and _regenerate_prompt_report(target):
            info(f"prompting report 갱신: {PROMPT_REPORT_PATH}")
    except Exception as exc:  # 리포트 실패가 wrap 을 막으면 안 됨
        warn(f"prompting report 갱신 실패(무시): {exc}")

    # ── ADR 인용 검사 (METH-147 #11) — 없는 조항을 인용한 문서는 경고(설계 왜곡의 씨앗) ──
    for doc, cite in _adr_citations_missing(target)[:10]:
        warn(f"ADR 인용: {doc} 가 {cite} 를 인용하지만 40_dev/adr/ 에 그 파일이 없다 — 원문 §번호로 바꾸거나 인용을 지운다")

    # ── 구조 검증 (METH-142) — 중복(모호성)은 --strict fail, 부재는 경고 ──
    struct_errors, struct_warns = live_file_structure_issues(target)
    for w in struct_warns:
        warn(f"구조: {w}")
    for e in struct_errors:
        err(f"구조(경성): {e}")
    if struct_errors and args.strict:
        missing += len(struct_errors)

    # ── 경성 한도 (METH-122) — 규정 2배 초과는 --strict fail (탈출구: rotate) ──
    hard = live_file_hard_violations(target)
    for v in hard:
        err(f"사이즈(경성): {v} — `methodology rotate --apply` 로 회전 후 재시도")
    if hard and args.strict:
        missing += len(hard)

    print()
    if missing == 0:
        ok(
            "4/4 라이브 파일 콘텐츠 갱신 확인됨. "
            "ship 의 commit 직전 wrap-state 가 새 baseline 으로 저장됩니다."
        )
        return 0
    else:
        err(
            f"{missing}/4 라이브 파일 콘텐츠 미갱신 — *실제 내용*을 갱신한 뒤 wrap 재호출. "
            "(mtime 만 갱신해서는 통과 안 됨)"
        )
        return 1 if args.strict else 0


def _handoff_working_on(txt: str) -> str | None:
    """HANDOFF.md 에서 'Working on' 값 추출.

    본 저장소 관례는 `- **Working on**:` (볼드)이지만, init 스캐폴드 이력상
    `- Working on:` (비볼드)로 시작한 다운스트림이 있어 양쪽 다 허용한다.
    """
    m = re.search(r"^-\s+(?:\*\*)?Working on(?:\*\*)?[ \t]*:[ \t]*(.+)$", txt, re.MULTILINE)
    if not m:
        return None
    return m.group(1).strip() or None


def _required_local_files_missing(target: Path) -> list[str]:
    """`.methodology-version` 의 `required_local_files` 중 없는 경로 (METH-147 #19).

    gitignore 된 배포 접속 파일이 새 체크아웃·원격 세션에 없어 **수정·검증을 끝낸 뒤에야**
    배포가 막히는 일이 월 4회(cafe24-renewal, 마지막은 반나절 미배포). 그 파일은 비밀이라
    AI 가 재생성할 수 없고 사용자 개입이 필요하므로 착수 시점에 알리는 것이 가장 싸다.
    **존재만 검사한다 — 내용은 읽지 않는다.**
    """
    vf = target / VERSION_FILE_NAME
    if not vf.exists():
        return []
    try:
        req = json.loads(read_text(vf)).get("required_local_files") or []
    except Exception:  # noqa: BLE001
        return []
    return [rel for rel in req if isinstance(rel, str) and not (target / rel).exists()]


def _adr_citations_missing(target: Path) -> list[tuple[str, str]]:
    """변경 중인 문서가 인용한 `ADR-NNNN` 중 파일이 없는 것 — (문서, 인용) (METH-147 #11).

    AI 가 쓴 부연이 다음 문서에서 ADR 조항처럼 재인용되고, 존재하지 않는 조항이 원문과
    정반대 뜻으로 설계 결론을 떠받친 사고(icons 2026-09-02, 한 세션 3건). 인용 문자열이
    실제 ADR 파일을 가리키는지만 기계로 본다 — 오탐은 싸고 미탐은 설계를 왜곡한다.
    """
    adr_dir = target / "40_dev" / "adr"
    if not adr_dir.is_dir():
        return []
    try:
        changed = subprocess.check_output(
            ["git", "-C", str(target), "-c", "core.quotePath=false", "diff", "--name-only", "HEAD"],
            text=True, stderr=subprocess.DEVNULL).splitlines()
        untracked = subprocess.check_output(
            ["git", "-C", str(target), "-c", "core.quotePath=false", "ls-files", "--others", "--exclude-standard"],
            text=True, stderr=subprocess.DEVNULL).splitlines()
    except Exception:  # noqa: BLE001
        return []
    # 파일명 두 형식 모두 인정 — `ADR-NNN-*.md`(상류·지침 02)와 `NNNN-*.md`(adr/README 구 규정).
    # drip-chat-planning 은 README 대로 `0001-…` 로 지었다가 ship 마다 오경고 10건을 받았다(METH-149).
    existing = {m.group(1) for f in adr_dir.glob("*.md")
                for m in [re.match(r"(?:ADR-)?(\d{3,4})[-_.]", f.name)] if m}
    out: list[tuple[str, str]] = []
    for rel in changed + untracked:
        if not rel.endswith(".md") or rel.startswith("40_dev/adr/"):
            continue
        fp = target / rel
        if not fp.is_file():
            continue
        # `<repo>:ADR-NNNN` 은 다른 repo 의 ADR — 이 저장소 파일과 대조하지 않는다(METH-148).
        # 공유 지침이 하류 사고 사례를 인용할 때 모든 repo 에서 오경고가 나던 것을 막는다.
        # 코드 블록·인라인 코드 안은 인용이 아니라 형식 예시다(지침 02 «`ADR-001`», 지침 18 YAML 예시).
        body = re.sub(r"```.*?```", "", read_text(fp), flags=re.DOTALL)
        body = re.sub(r"`[^`\n]*`", "", body)
        for num in sorted(set(re.findall(r"(?<![\w:])ADR-(\d{3,4})", body))):
            if num not in existing and num.lstrip("0") not in {e.lstrip("0") for e in existing}:
                out.append((rel, f"ADR-{num}"))
    return out


def cmd_boot(args: argparse.Namespace) -> int:
    """세션 시작 브리핑 — 부팅 계약(CLAUDE.md §2)을 한 번에 실행·점검.

    서술 의무였던 부팅 절차를 *실행 가능한 명령*으로 격상. 출력:
      [1] 00_briefs/current 브리프 로드 목록 (날짜순 — 본문은 AI가 직접 읽음)
      [2] HANDOFF 현재 포커스 + 최근 변경 1건
      [3] checkpoint 최신 인계 요지
      [4] 라이브 파일 사이즈 경고 (비대화 탐지 — 비대하면 부팅 프라이머로 무력)
      [5] dashboard 빌드·서빙 URL
    새 세션은 `methodology boot` 로 시작해 IR 질문에 바로 뛰어드는 실수를 방지.
    """
    def _clip(s: str, n: int) -> str:
        s = s.strip()
        return s if len(s) <= n else s[:n] + "…"

    target = Path(args.path or ".").resolve()
    print()
    ok("methodology boot — 세션 시작 브리핑")
    print()

    # [1] 브리프 로드 목록 — 유형 폴더별 그룹 (standing ★ 최상단, archived 제외)
    print("\033[1m[1] 부팅 브리프\033[0m (전부 읽고 반영 보고, 옛 브리프 충돌 시 사용자 확인)")
    briefs_root = target / "00_briefs"
    # 표시 순서·라벨 (정의 안 된 폴더는 이름 그대로, 맨 뒤)
    BRIEF_LABELS = {
        "standing": "★ 상시 SOP (반복작업 — 착수 전 확인)",
        "meetings": "회의록", "research": "리서치", "reference": "참고자료",
        "ideas": "아이디어·방향", "current": "현재·미분류",
    }
    order = ["standing", "meetings", "research", "reference", "ideas", "current"]
    found_any = False
    if briefs_root.is_dir():
        subs = [p for p in briefs_root.iterdir() if p.is_dir() and p.name != "archived"]
        subs.sort(key=lambda p: (order.index(p.name) if p.name in order else len(order), p.name))
        for sub in subs:
            files = sorted(
                p for p in sub.glob("*.md")
                if p.name != "_README.md" and "template" not in p.name.lower()
            )
            if not files:
                continue
            found_any = True
            star = sub.name == "standing"
            print(f"  \033[1m{BRIEF_LABELS.get(sub.name, sub.name)} ({sub.name}/):\033[0m")
            for p in files:
                print(f"    {'★' if star else '·'} {p.relative_to(target)}")
    if not found_any:
        print("    (브리프 없음)")
    print()

    # [2] HANDOFF 현재 포커스
    print("\033[1m[2] HANDOFF 현재 포커스\033[0m")
    hp = target / "HANDOFF.md"
    if hp.exists():
        txt = read_text(hp)
        working = _handoff_working_on(txt)
        print(f"    Working on: {_clip(working, 500) if working else '(미기재)'}")
        rc = re.search(r"^##\s+Recent Changes.*?\n(.*?)(?=^##\s|\Z)", txt, re.MULTILINE | re.DOTALL)
        first = re.search(r"^-\s+(.+)$", rc.group(1), re.MULTILINE) if rc else None
        if first:
            print(f"    최근 변경: {_clip(first.group(1), 300)}")
    else:
        print("    (HANDOFF.md 없음)")
    print()

    # [3] checkpoint 최신 인계 요지 (상단 헤딩 + 요지 블록)
    print("\033[1m[3] checkpoint 인계 요지\033[0m")
    cp = target / ".ai" / "checkpoint.md"
    if cp.exists():
        shown = 0
        for ln in read_text(cp).splitlines():
            if ln.strip():
                print(f"    {_clip(ln, 180)}")
                shown += 1
            if shown >= 4:
                break
    else:
        print("    (.ai/checkpoint.md 없음)")
    print()

    # [4] 라이브 파일 사이즈
    print("\033[1m[4] 라이브 파일 사이즈\033[0m")
    missing_req = _required_local_files_missing(target)
    if missing_req:
        print()
        for rel in missing_req:
            warn(f"preflight: 선언된 로컬 파일 없음 — {rel} (배포 접속 정보 등; 비밀이라 AI 가 만들 수 없다 → 착수 전에 사용자에게 요청)")
    sw = live_file_size_warnings(target)
    if sw:
        for w in sw:
            warn(f"사이즈: {w}")
    else:
        print("    ✓ 규정 이내 (HANDOFF ≤150 · checkpoint ≤200 · TODO Done ~4)")
    print()

    # [4a] 신선도 (METH-122 — HANDOFF 날짜·wrap 미실행 vs 최근 커밋)
    for w in staleness_warnings(target):
        warn(w)

    # [4a-2] 프롬프팅 코칭 헤드라인 (METH-118)
    pr = target / PROMPT_REPORT_PATH
    if pr.exists():
        hm = re.search(r"^> 요지: (.+)$", read_text(pr), re.MULTILINE)
        if hm:
            print(f"    프롬프팅: {hm.group(1)} → {PROMPT_REPORT_PATH}")

    # [4b] 캡슐 outbox 가시성 (METH-117 — 수거 잊음 방지)
    own_capsules = capsule_files(target)
    if own_capsules:
        warn(f"outbox: 상류행 캡슐 {len(own_capsules)}건 — 커밋·push 필요, 수거는 상류 collect")
    if (target / META_ROOT).is_dir():  # 상류(방법론 원본)에서만 다운스트림 스캔
        pending, repos = _pending_capsule_counts(METHODOLOGY_ROOT.parent)
        if pending:
            warn(f"미수거 캡슐 {pending}건 / {repos}개 repo — `methodology collect` 실행 고려")

    # [4c] 상류 버전 차이 — 휴면 repo 는 전파를 받지 않으므로 세션이 열릴 때 알린다 (METH-152 D2)
    behind = _upstream_behind_notice(target)
    if behind:
        warn(behind)

    # [5] dashboard
    print("\033[1m[5] 대시보드\033[0m")
    if not args.no_dashboard:
        dash_ns = argparse.Namespace(
            path=str(target), branch=args.branch, port=None,
            no_serve=False, out=None, open=False, dashboard_cmd=None,
        )
        cmd_dashboard(dash_ns)
    else:
        print("    (--no-dashboard: skip)")
    print()

    info("다음: 브리프 본문을 직접 읽고 반영 내역 보고 → 옛 브리프 충돌 시 사용자 확인 → 작업 착수(branch-first).")
    return 0


# ─── 외주 인계용 export ─────────────────────────────────────────────────────
# 코드만 추출, 방법론·메타 자산 제외.

# 디렉터리·파일 패턴 (root 기준 상대경로)
EXPORT_EXCLUDE_DIRS: set[str] = {
    # 방법론 NN_ 폴더 (현재 + 예약 슬롯)
    "00_briefs", "10_foundation", "20_guides", "30_planning",
    "40_dev", "50_resources", "60_tools", "70_meta",
    "80_reserved", "90_archive",
    # 진입점·캐시·메타
    "_start", ".ai", ".methodology-cache",
    # 본 저장소 전용
    "migrations",
    # 로컬 도구
    ".claude", ".codex",
    # 빌드 산출물·캐시 (Next.js / Node / Python / 기타)
    "node_modules", ".next", ".nuxt", ".svelte-kit", ".vercel", ".turbo",
    "dist", "build", "out", "coverage", ".cache",
    "__pycache__", ".venv", "venv", ".pytest_cache", ".mypy_cache",
    ".parcel-cache", ".angular",
}

# 루트 한정 파일 (방법론 파일)
EXPORT_EXCLUDE_FILES: set[str] = {
    "CLAUDE.md", "AGENTS.md", "HANDOFF.md", "TODO.md", "ONBOARDING.md",
    "AI-LOG.md", "dashboard.html", ".methodology-version",
    "open-dashboard.command",
}

# 어느 깊이든 매칭되는 파일명 (OS·에디터 메타·빌드 캐시)
EXPORT_EXCLUDE_BASENAMES: set[str] = {
    ".DS_Store", "Thumbs.db", ".eslintcache", ".tsbuildinfo",
    "npm-debug.log", "yarn-error.log", "pnpm-debug.log",
}

# .github/workflows 안에서 제외 패턴
EXPORT_EXCLUDE_WORKFLOW_PREFIX = "methodology-"

# sensitive 파일 패턴 (인계 차단)
EXPORT_SENSITIVE = [".env", "credential", "secret", ".pem", ".key", ".p12", ".pfx"]


def _export_should_skip(rel: str) -> bool:
    """rel은 source 기준 상대경로 (POSIX 슬래시)."""
    parts = rel.split("/")
    if not parts:
        return False
    top = parts[0]
    # 디렉터리 패턴 — 어느 깊이든 제외
    for d in EXPORT_EXCLUDE_DIRS:
        if d in parts:
            return True
    # 루트 파일 (방법론 파일은 루트에만 있음)
    if len(parts) == 1 and top in EXPORT_EXCLUDE_FILES:
        return True
    # 어느 깊이든 — OS·에디터·빌드 캐시 basename
    if parts[-1] in EXPORT_EXCLUDE_BASENAMES:
        return True
    # .github/workflows/methodology-* 제외
    if (
        len(parts) >= 3 and parts[0] == ".github" and parts[1] == "workflows"
        and parts[-1].startswith(EXPORT_EXCLUDE_WORKFLOW_PREFIX)
    ):
        return True
    # 빌드 산출물 (캐시)
    if ".methodology-cache" in parts or "_start" in parts:
        return True
    return False


def _export_is_sensitive(rel: str) -> bool:
    low = rel.lower()
    if low.endswith(".sample") or low.endswith(".example"):
        return False
    return any(pat in low for pat in EXPORT_SENSITIVE)


def cmd_export(args: argparse.Namespace) -> int:
    """외주 인계용 — 코드만 추출, 방법론·메타 자산 제외.

    동작:
      1) source 트리 walk, 제외 패턴 매칭 시 skip
      2) sensitive 파일 검사 (.env/credentials/keys 등) — 발견 시 차단
      3) 결과 검증 — 방법론 흔적 잔존 시 fail
      4) --dry-run: 무엇이 포함·제외되는지만 출력
      5) --zip: tar.gz 생성

    출력:
      <parent>/<project>-handover/   (기본)
      또는 --target <path>
    """
    import time as _time
    source = Path(args.path or ".").resolve()
    if not source.exists():
        err(f"source 미존재: {source}")
        return 1

    # 본 저장소(methodology-source) export 차단 — 의미 없음 + 위험
    if (source / "60_tools" / "methodology.py").exists() and (source / "70_meta").exists():
        warn("source 가 methodology-source 자체로 보입니다. export 는 *적용 프로젝트* 용입니다.")
        if not args.force:
            err("--force 없이는 진행 안 함.")
            return 2

    target = Path(args.target).resolve() if args.target else (source.parent / f"{source.name}-handover")
    dry = args.dry_run

    info(f"export: {source}  →  {target}")
    if dry:
        info("(dry-run) 실제 복사 안 함")

    if target.exists() and not args.force:
        err(f"target 이미 존재: {target}  (--force 로 덮어쓰기)")
        return 1
    if not dry and target.exists() and args.force:
        shutil.rmtree(target)

    # 1) walk + filter
    included: list[str] = []
    excluded: list[str] = []
    sensitive_hits: list[str] = []

    for src_path in sorted(source.rglob("*")):
        if src_path.is_dir():
            continue
        if ".git" in src_path.relative_to(source).parts and not args.include_git:
            excluded.append(str(src_path.relative_to(source)))
            continue
        rel = str(src_path.relative_to(source)).replace("\\", "/")
        if _export_should_skip(rel):
            excluded.append(rel)
            continue
        if _export_is_sensitive(rel):
            sensitive_hits.append(rel)
            continue
        included.append(rel)

    # 2) sensitive 차단
    if sensitive_hits and not args.allow_sensitive:
        err("sensitive 의심 파일 발견 — export 차단:")
        for s in sensitive_hits[:20]:
            err(f"  {s}")
        if len(sensitive_hits) > 20:
            err(f"  ... 외 {len(sensitive_hits) - 20}건")
        err("의도된 것이면 --allow-sensitive 로 재호출.")
        return 1
    elif sensitive_hits:
        warn(f"sensitive 의심 파일 {len(sensitive_hits)}건 — --allow-sensitive 로 포함됨")
        included.extend(sensitive_hits)

    # 3) dry-run 보고
    print()
    ok(f"포함 {len(included):,} 파일")
    ok(f"제외 {len(excluded):,} 파일")
    if args.verbose or dry:
        print("\n=== 포함 (최대 30개 미리보기) ===")
        for r in included[:30]:
            print(f"  ✓ {r}")
        if len(included) > 30:
            print(f"  ... 외 {len(included) - 30}건")
        print("\n=== 제외 (최대 20개 미리보기) ===")
        for r in excluded[:20]:
            print(f"  ✗ {r}")
        if len(excluded) > 20:
            print(f"  ... 외 {len(excluded) - 20}건")

    if dry:
        info("(dry-run) target 생성 안 함. --dry-run 빼고 재호출하면 실제 export.")
        return 0

    # 4) 복사
    info(f"복사 중: {target}")
    for rel in included:
        src = source / rel
        dst = target / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)

    # 5) 결과 검증 — 방법론 흔적 잔존 검사
    leaked: list[str] = []
    for p in target.rglob("*"):
        if p.is_dir():
            continue
        rel = str(p.relative_to(target)).replace("\\", "/")
        if _export_should_skip(rel):
            leaked.append(rel)
    if leaked:
        err("⚠ 방법론 흔적이 export 결과에 남아 있습니다:")
        for l in leaked[:10]:
            err(f"  {l}")
        err("export 로직 점검 필요 — 본 결과 외주 인계 금지.")
        return 3

    # 6) zip (선택)
    if args.zip:
        archive_base = str(target)
        archive_path = shutil.make_archive(archive_base, "gztar", root_dir=target.parent, base_dir=target.name)
        ok(f"archive: {archive_path}")

    print()
    ok(f"export 완료: {target}")
    ok(f"  포함 파일: {len(included):,}")
    ok(f"  방법론 흔적 잔존: 0 (검증 통과)")
    if sensitive_hits:
        warn(f"  sensitive 파일 {len(sensitive_hits)}건 포함됨 (--allow-sensitive)")
    return 0


def cmd_manifest_check(args: argparse.Namespace) -> int:
    """MANIFEST excluded_paths 안전망을 명시적으로 검증.

    겹침이 있으면 SystemExit(3)으로 fail. CI에서 호출 권장.
    """
    excluded = MANIFEST.get("excluded_paths", [])
    info(f"checking MANIFEST safety net — excluded_paths: {excluded or '(empty)'}")
    assert_excluded_paths_safe()
    ok("excluded_paths 검증 통과 — 격리된 경로가 주입 대상에 포함되어 있지 않음.")
    # 추가 정보 — 격리 디렉터리 실제 존재 여부
    for ex in excluded:
        p = METHODOLOGY_ROOT / ex
        marker = "✓ 존재" if p.exists() else "○ 미존재(선택)"
        print(f"  {ex}: {marker}")
    return 0


# ─── main ──────────────────────────────────────────────────────────────────


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="methodology", description="방법론 배포·갱신 CLI")
    sub = p.add_subparsers(dest="cmd", required=True)

    pi = sub.add_parser("init", help="새 프로젝트에 방법론 주입")
    pi.add_argument("path", help="대상 디렉터리 (없으면 생성)")
    pi.add_argument("--type", choices=["fullstack", "planning-only"], default="fullstack")
    pi.add_argument("--label", help="프로젝트 라벨 (기본: 디렉터리명)")
    pi.add_argument(
        "--into-existing",
        action="store_true",
        help="이미 코드가 있는 저장소에 얹는다. 있던 파일은 덮어쓰지 않고, 기존 CLAUDE.md 는 옮겨서 연결한다.",
    )
    pi.add_argument("--dry-run", action="store_true", help="--into-existing 계획만 출력 (쓰지 않음)")
    pi.set_defaults(func=cmd_init)

    ps = sub.add_parser("sync", help="현재 폴더를 업스트림과 동기화")
    ps.add_argument("--apply", action="store_true", help="실제 적용 (없으면 dry-run)")
    ps.add_argument("--target", help="목표 버전 (기본: 최신)")
    ps.add_argument("--path", help="대상 폴더 (기본: 현재 디렉터리)")
    ps.add_argument(
        "--include-worktrees",
        dest="include_worktrees",
        action="store_true",
        default=None,
        help="sibling worktree 도 일괄 sync (마이그레이션 있으면 기본 True)",
    )
    ps.add_argument(
        "--main-only",
        action="store_true",
        help="sibling worktree 무시. 마이그레이션 있어도 main 만 처리.",
    )
    ps.add_argument(
        "--force-worktree-migration",
        dest="force_worktree_migration",
        action="store_true",
        help="안전 가드 무시 — stale worktree 에도 구조 마이그레이션 강제 (권장 안 함)",
    )
    ps.add_argument(
        "--prune",
        action="store_true",
        help="shared 디렉터리에서 상류에 없는 다운스트림 고유 파일을 삭제 (기본: 보존). "
        "삭제 대상은 적용 전 목록으로 표시됨.",
    )
    ps.set_defaults(func=cmd_sync)

    psa = sub.add_parser(
        "sync-all",
        help="관리 다운스트림 전체 일괄 sync (발견→표→dry-run/적용→요약)",
    )
    psa.add_argument(
        "--root",
        help=f"탐색 루트 (기본: 방법론 상위 = {METHODOLOGY_ROOT.parent})",
    )
    psa.add_argument("--apply", action="store_true", help="실제 적용 (없으면 dry-run)")
    psa.add_argument("--target", help="목표 버전 (기본: 최신)")
    psa.add_argument(
        "--prune",
        action="store_true",
        help="상류에 없는 다운스트림 고유 파일 삭제 (기본: 보존)",
    )
    psa.add_argument(
        "--include-dirty",
        dest="include_dirty",
        action="store_true",
        help="--apply 시 미커밋 있는 repo 도 sync (기본: skip)",
    )
    psa.add_argument(
        "--allow-nonmain",
        dest="allow_nonmain",
        action="store_true",
        help="--apply 시 기본 브랜치(main/master) 아니어도 sync (기본: skip)",
    )
    psa.add_argument(
        "--include-dormant",
        dest="include_dormant",
        action="store_true",
        help="휴면 repo(최근 작업 커밋 0)도 sync (기본: skip — METH-152 D2·ADR-007)",
    )
    psa.add_argument(
        "--active-days",
        dest="active_days",
        type=int,
        default=SYNC_ACTIVE_DAYS,
        help=f"활동 판정 기간(일, 기본 {SYNC_ACTIVE_DAYS}) — 방법론 sync 커밋은 활동에서 제외",
    )
    psa.set_defaults(func=cmd_sync_all)

    pst = sub.add_parser("status", help="버전 비교")
    pst.add_argument("--path", help="대상 폴더 (기본: 현재)")
    pst.set_defaults(func=cmd_status)

    pd = sub.add_parser("diff", help="단일 파일이 어떻게 갱신되는지 표시")
    pd.add_argument("file", help="대상 폴더 기준 상대 경로")
    pd.add_argument("--path", help="대상 폴더 (기본: 현재)")
    pd.set_defaults(func=cmd_diff)

    pv = sub.add_parser("version", help="메소돌로지 버전 출력")
    pv.set_defaults(func=cmd_version)

    pmc = sub.add_parser("manifest-check", help="MANIFEST excluded_paths 안전망 검증")
    pmc.set_defaults(func=cmd_manifest_check)

    pex = sub.add_parser("export", help="외주 인계용 — 코드만 추출 (방법론·메타 자산 제외)")
    pex.add_argument("--path", help="source 프로젝트 (기본: 현재)")
    pex.add_argument("--target", help="export 출력 위치 (기본: <source>-handover)")
    pex.add_argument("--dry-run", action="store_true", help="실제 복사 안 함, 포함·제외 미리보기")
    pex.add_argument("--zip", action="store_true", help="tar.gz 압축")
    pex.add_argument("--include-git", action="store_true", help=".git/ 도 포함 (기본 제외)")
    pex.add_argument("--allow-sensitive", action="store_true", help=".env/credentials 등 sensitive 차단 우회")
    pex.add_argument("--force", action="store_true", help="target 덮어쓰기 / methodology-source 도 export")
    pex.add_argument("--verbose", "-v", action="store_true", help="포함·제외 파일 목록 출력")
    pex.set_defaults(func=cmd_export)

    pb = sub.add_parser("boot", help="세션 시작 브리핑 — 브리프 목록·HANDOFF 포커스·checkpoint·사이즈 경고·dashboard URL을 한 번에")
    pb.add_argument("--path", help="대상 폴더 (기본: 현재)")
    pb.add_argument("--branch", help="dashboard 대상 브랜치 (기본: 현재 working tree)")
    pb.add_argument("--no-dashboard", action="store_true", help="dashboard 빌드/서빙 skip")
    pb.set_defaults(func=cmd_boot)

    pw = sub.add_parser("wrap", help="작업·세션 종료 검증 — 4개 라이브 파일(HANDOFF/TODO/checkpoint/observation) 갱신 누락 점검")
    pw.add_argument("--path", help="대상 폴더 (기본: 현재)")
    pw.add_argument("--strict", action="store_true", help="누락 시 exit 1 (CI/hook용)")
    pw.add_argument("--read-only", dest="read_only", action="store_true",
                    help="검사만 — wrap-state 부트스트랩·프롬프팅 리포트 재생성 등 파일 쓰기 없음 (pre-push 훅용, METH-146)")
    pw.set_defaults(func=cmd_wrap)

    psh = sub.add_parser("ship", help="작업 종료 통합 — wrap+manifest-check+sensitive 검사+(test/build)+commit+push")
    psh.add_argument("--message", "-m", help="commit 메시지 (필수, --no-commit 면 생략)")
    psh.add_argument("--path", help="대상 폴더 (기본: 현재)")
    psh.add_argument("--no-test", action="store_true", help="test 단계 skip")
    psh.add_argument("--no-build", action="store_true", help="build 단계 skip")
    psh.add_argument("--no-add-all", action="store_true", help="git add -A 안 함 (사용자가 미리 staging)")
    psh.add_argument("--allow-shared", dest="allow_shared", action="store_true",
                     help="공유 체크아웃(워크트리 2개 이상) 경고를 통과 — 커밋 대상이 전부 이 세션 것임을 확인했을 때만 (METH-147)")
    psh.add_argument("--index-verified", dest="index_verified", action="store_true",
                     help="--no-add-all 시 스테이징 확인 경고를 통과 — 인덱스 내용을 직접 확인했을 때만")
    psh.add_argument("--allow-large", dest="allow_large", action="store_true",
                     help="새 1MB+ 파일 커밋 허용 — 이 작업의 산출물임을 확인했을 때만 (METH-149)")
    psh.add_argument("--no-commit", action="store_true", help="commit 단계 skip (검증만)")
    psh.add_argument("--no-push", action="store_true", help="push 단계 skip (commit까지만)")
    psh.add_argument("--allow-sensitive", action="store_true", help="sensitive 파일 의심 패턴 차단 우회")
    psh.add_argument("--land", action="store_true",
                     help="push 후 land 까지 이어서 — PR 머지+main 도달 확인 (Class A·CI green 일 때만)")
    psh.add_argument("--no-ci-check", dest="no_ci_check", action="store_true",
                     help="--land 시 CI green 검증 생략 (무검증 머지 — 기본 금지)")
    psh.set_defaults(func=cmd_ship)

    phk = sub.add_parser("hooks", help="git hook 자동 설치 (pre-push 검증)")
    phk.add_argument("action", choices=["install", "uninstall", "status"], help="동작")
    phk.add_argument("--path", help="대상 저장소 (기본: 현재)")
    phk.add_argument("--force", action="store_true", help="기존 hook 덮어쓰기")
    phk.set_defaults(func=cmd_hooks)

    pdb = sub.add_parser("dashboard", help="대시보드 빌드 + 서빙 + URL 출력 (자동 포트, --branch 지원)")
    pdbsub = pdb.add_subparsers(dest="dashboard_cmd")
    pdb.add_argument("--path", help="대상 프로젝트 폴더 (기본: 현재)")
    pdb.add_argument("--out", help="출력 HTML 경로 (--branch 미지정 시. 기본: <path>/dashboard.html)")
    pdb.add_argument("--port", type=int, default=None, help="서빙 포트 (기본: 자동 8765-8799)")
    pdb.add_argument("--branch", help="다른 브랜치 dashboard (worktree 로 추출, working tree 안 건드림)")
    pdb.add_argument("--no-serve", action="store_true", help="빌드만, 서빙 안 함")
    pdb.add_argument("--open", action="store_true", help="기동 후 브라우저로 자동 열기 (macOS: open, 기타: webbrowser)")
    pdb.set_defaults(func=cmd_dashboard)
    pdb_list = pdbsub.add_parser("list", help="실행 중인 모든 dashboard 목록")
    pdb_list.set_defaults(func=cmd_dashboard_list)
    pdb_stop = pdbsub.add_parser("stop", help="dashboard 종료 (worktree 정리 포함)")
    pdb_stop.add_argument("--port", type=int, help="해당 포트 dashboard 만 종료")
    pdb_stop.add_argument("--all", action="store_true", help="모든 dashboard 종료")
    pdb_stop.set_defaults(func=cmd_dashboard_stop)

    po = sub.add_parser("observe", help="L1 AI 관찰 로그 생성·검증")
    po.add_argument("--slug", help="파일명 slug (영문 소문자/숫자/kebab-case)")
    po.add_argument("--summary", help="자유서술 1단락")
    po.add_argument("--task-type", choices=sorted(OBSERVATION_TASK_TYPES), default="docs")
    po.add_argument("--domain", help="도메인 식별자 (기본: .ai/context.json project.domain)")
    po.add_argument("--agent", help="작성 AI 모델 (기본: .ai/context.json last_session.agent.model)")
    po.add_argument("--tool", help="호스팅 도구 (기본: .ai/context.json last_session.agent.tool)")
    po.add_argument("--host-os", help="호스트 OS 라벨 (기본: .ai/context.json 또는 uname)")
    po.add_argument("--stack", action="append", help="사용한 스택/도구. 여러 번 지정 가능")
    po.add_argument("--flow-used", default="ad-hoc", help="skeleton:<id>-<version> 또는 ad-hoc")
    po.add_argument("--intent", action="append", help="프롬프트 intent. 여러 번 지정 가능")
    po.add_argument("--rounds", action="append", type=int, help="각 intent의 turn 수. --intent와 같은 개수")
    po.add_argument("--friction", action="append",
                    help="'where|cost_minutes|resolution|repeat_of[|phase]' 형식. phase(선택) = diagnose|fix|deploy|verify|communicate. 여러 번 지정 가능")
    po.add_argument("--rounds-total", dest="rounds_total", type=int,
                    help="세션 총 핑퐁 라운드 수 — 상시 기록 의무 (METH-118)")
    po.add_argument("--prompting", action="append",
                    help="'intent|rounds|모호발췌|교정안|용어(콤마)|상황태그' — 교정 가치 있는 교환별 기록, 여러 번 가능")
    po.add_argument("--date", help="UTC 날짜 YYYY-MM-DD (기본: 오늘 UTC)")
    po.add_argument("--force", action="store_true", help="동일 파일이 있으면 덮어쓰기")
    po.add_argument("--dry-run", action="store_true", help="파일을 쓰지 않고 출력")
    po.add_argument("--validate", help="기존 observation 파일 검증")
    po.set_defaults(func=cmd_observe)

    pc = sub.add_parser("catalog", help="Catalog/Pending Lesson 흐름 관리")
    csub = pc.add_subparsers(dest="catalog_cmd", required=True)
    ci = csub.add_parser("init", help="catalog 하위 디렉터리 생성")
    ci.set_defaults(func=cmd_catalog)
    cs = csub.add_parser("status", help="pending/active/archive 개수 출력")
    cs.set_defaults(func=cmd_catalog)
    cp = csub.add_parser("seed-pending", help="첫 Pending Lesson seed 생성")
    cp.add_argument("--force", action="store_true")
    cp.set_defaults(func=cmd_catalog)

    psk = sub.add_parser("skeleton", help="Skeleton build/apply v0")
    sksub = psk.add_subparsers(dest="skeleton_cmd", required=True)
    ski = sksub.add_parser("init", help="도메인 skeleton 초기화")
    ski.add_argument("domain")
    ski.set_defaults(func=cmd_skeleton)
    skb = sksub.add_parser("build", help="bakes-in.json 기준 lock/README 생성")
    skb.add_argument("domain")
    skb.set_defaults(func=cmd_skeleton)
    ska = sksub.add_parser("apply", help="skeleton base와 lock을 대상 폴더에 적용")
    ska.add_argument("domain")
    ska.add_argument("target")
    ska.add_argument("--force", action="store_true")
    ska.set_defaults(func=cmd_skeleton)

    pt = sub.add_parser("thinktank", help="L3 관찰 집계 — §7 지표 + 승급 후보 마킹 + 마찰 비용 회고 (수동 승급 정식, 회고 소스)")
    pt.add_argument("--path", help="다른 repo 의 관찰 로그를 집계 (기본: 이 repo). 리포트는 이 repo insights 에 <주>_thinktank_<repo>.md 로")
    pt.set_defaults(func=cmd_thinktank)

    pc = sub.add_parser(
        "capsule",
        help="상류행 제안 캡슐 생성 — 1제안=1캡슐=1파일, outbox 적재 (METH-117 역방향 루프)",
    )
    pc.add_argument("--slug", help="kebab-case 슬러그 (파일명·id에 사용)")
    pc.add_argument("--type", default="guide-update",
                    help=f"캡슐 유형: {', '.join(sorted(CAPSULE_TYPES))} (기본 guide-update)")
    pc.add_argument("--target", help="반영 목표 (예: guide-22, catalog, skeleton/<도메인>)")
    pc.add_argument("--summary", help="제안 요지 (50~300자 권장)")
    pc.add_argument("--ref", action="append",
                    help="근거 포인터 — 커밋 SHA·PR URL·repo 상대경로 (반복 가능). 원문 덤프 금지")
    pc.add_argument("--evidence", action="append", help="근거 발췌 한 줄 (반복 가능, 선택)")
    pc.add_argument("--friction-ref", dest="friction_ref",
                    help="마찰 파생 캡슐이면 해당 관찰로그 session_id")
    pc.add_argument("--date", help="날짜 강제 (기본: 오늘 UTC)")
    pc.add_argument("--force", action="store_true", help="동일 파일 덮어쓰기")
    pc.add_argument("--dry-run", dest="dry_run", action="store_true", help="파일 생성 없이 출력만")
    pc.add_argument("--validate", help="기존 캡슐 파일 형식 검증")
    pc.add_argument("--allow-restricted", dest="allow_restricted", action="store_true",
                    help="발신 제한(restricted) repo에서 사람 승인 하에 강제 발신")
    pc.set_defaults(func=cmd_capsule)

    pcl = sub.add_parser(
        "collect",
        help="다운스트림 outbox 캡슐 일괄 수거 → _inbox 적재 (수동 트리거·상류 전용·다운스트림 무변경)",
    )
    pcl.add_argument("--root", help=f"탐색 루트 (기본: 방법론 상위 = {METHODOLOGY_ROOT.parent})")
    pcl.add_argument("--apply", action="store_true", help="실제 적재 (없으면 dry-run)")
    pcl.add_argument("--no-fetch", dest="no_fetch", action="store_true",
                     help="origin fetch 생략 — 로컬 작업트리만 스캔")
    pcl.set_defaults(func=cmd_collect)

    pmk = sub.add_parser(
        "maincheck",
        help="커밋의 main 도달 검증 — Done 전이·배포 판정 전 필수 (스택-PR 미도달 사고 방지, METH-120)",
    )
    pmk.add_argument("sha", nargs="*", help="검사할 커밋/참조 (기본: HEAD, 여러 개 가능)")
    pmk.add_argument("--path", help="대상 repo (기본: 현재 디렉터리)")
    pmk.add_argument("--no-fetch", dest="no_fetch", action="store_true", help="origin fetch 생략")
    pmk.set_defaults(func=cmd_maincheck)

    pld = sub.add_parser(
        "land",
        help="머지 착지 — PR 머지+main 도달 확인+브랜치 정리 (Class A·CI green 일 때만, METH-133)",
    )
    pld.add_argument("--path", help="대상 repo (기본: 현재 디렉터리)")
    pld.add_argument("--dry-run", dest="dry_run", action="store_true",
                     help="머지 직전까지만 — Class 판정·CI 확인 결과만 보고")
    pld.add_argument("--no-ci-check", dest="no_ci_check", action="store_true",
                     help="CI green 검증 생략 (무검증 머지 — 기본 금지)")
    pld.add_argument("--local-ci", dest="local_ci", action="store_true",
                     help="CI 가 결제·인프라로 안 돌 때 — TODO Blocked 의 PM 판정 + CI 단계 로컬 재현 통과 시에만 머지 (METH-147)")
    pld.add_argument("--no-record", dest="no_record", action="store_true",
                     help="(폐기 — 무동작) land 는 더 이상 기록 커밋을 만들지 않는다 (METH-152 D1·ADR-007)")
    pld.add_argument("--no-sync", dest="no_sync", action="store_true",
                     help="기본 브랜치 로컬 동기화 생략 — main 이 다른 worktree 에 점유된 경우")
    pld.set_defaults(func=cmd_land)

    prt = sub.add_parser(
        "rotate",
        help="라이브 파일 기계 회전 — TODO Done·HANDOFF Recent 초과분을 snapshots/live-archive 로 이관 (METH-122)",
    )
    prt.add_argument("--path", help="대상 폴더 (기본: 현재)")
    prt.add_argument("--apply", action="store_true", help="실제 이관 (없으면 dry-run)")
    prt.add_argument("--checkpoint", action="store_true",
                     help="checkpoint 도 회전(전체 사본 아카이브 + 상단 요지 유지)")
    prt.add_argument("--stale-days", dest="stale_days", type=int, default=None, metavar="N",
                     help="HANDOFF 에서 가장 늦은 날짜가 N일보다 오래된 줄을 보관함으로 옮긴다(요약 없음, 기본 꺼짐)")
    prt.add_argument("--force-order", dest="force_order", action="store_true",
                     help="Done 순서 검사를 건너뛴다 — 문서 순서가 최신-우선이 아닌 것이 의도된 경우만")
    prt.set_defaults(func=cmd_rotate)

    prv = sub.add_parser(
        "reserve",
        help="TODO ID 원자적 예약 — 원격 태그 id/<PREFIX>-N (병렬 세션 번호 충돌 방지, METH-147)",
    )
    prv.add_argument("--path", help="대상 폴더 (기본: 현재)")
    prv.add_argument("--prefix", default=None, help="ID 접두어 (기본: TODO.md 최빈 접두어 추론)")
    prv.set_defaults(func=cmd_reserve)

    psp = sub.add_parser(
        "shared-paths",
        help="sync 가 덮어쓰는 방법론 관리 경로 목록 — pre-push 훅의 sync 판정 단일 소스 (METH-142)",
    )
    psp.set_defaults(func=cmd_shared_paths)

    pdc = sub.add_parser(
        "dev-check",
        help="이 프로젝트의 dev 서버 실행 감지 — build-guard.sh 가 호출하는 단일 판정 지점 (exit 1 = 실행 중)",
    )
    pdc.add_argument("--path", help="대상 폴더 (기본: 현재)")
    pdc.set_defaults(func=cmd_dev_check)

    ppr = sub.add_parser(
        "prompt-report",
        help="프롬프팅 코칭 리포트 재생성 (METH-118) — wrap 이 자동 호출, 수동 재생성용",
    )
    ppr.add_argument("--path", help="대상 폴더 (기본: 현재)")
    ppr.set_defaults(func=cmd_prompt_report)

    args = p.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
