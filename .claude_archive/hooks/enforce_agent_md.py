#!/usr/bin/env python3
"""PreToolUse hook: 서브에이전트 호출 시 역할별 Agent.md 본문을 prompt에 강제 주입.

동작 흐름:
  1) tool_name != "Agent" → no-op (통과).
  2) description / prompt 첫 300자에서 13개 역할 키워드를 탐색하여 target 역할 식별.
  3) 역할 식별 안 됨 → no-op (일반 Agent 호출).
  4) 역할 식별 됨:
       a) 해당 Agent.md 파일을 읽어 prompt 첫머리에 배너 + 본문을 PREPEND.
       b) hookSpecificOutput.updatedInput.prompt 로 반환.
       c) 파일 누락/읽기 실패 시 fallback: 차단(exit 2) + 에러 메시지.
  5) `[skip-agent-md-enforce]` 토큰이 description/prompt 에 있으면 검사 우회.

서브에이전트는 별도 Read 도구 호출 없이 Agent.md 본문을 초기 컨텍스트로 받음.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROLE_TO_AGENT_MD: dict[str, str] = {
    "스타일러":         "01_Agent설정/00_스타일러/Agent.md",
    "통합오케스트레이터": "01_Agent설정/00_통합오케스트레이터/Agent.md",
    "자료 분석가":      "01_Agent설정/01_자료분석가/Agent.md",
    "자료분석가":       "01_Agent설정/01_자료분석가/Agent.md",
    "리서처":          "01_Agent설정/01b_리서처/Agent.md",
    "플래너":          "01_Agent설정/02_플래너/Agent.md",
    "작성자":          "01_Agent설정/03_작성자/Agent.md",
    "수정자":          "01_Agent설정/04_수정자/Agent.md",
    "리뷰어":          "01_Agent설정/05_리뷰어/Agent.md",
    "팩트체커":        "01_Agent설정/06_팩트체커/Agent.md",
    "컨버터":          "01_Agent설정/07_컨버터/Agent.md",
    "그래퍼":          "01_Agent설정/08_그래퍼/Agent.md",
    "체커":            "01_Agent설정/09_체커/Agent.md",
}

SKIP_TOKEN = "[skip-agent-md-enforce]"
INJECT_MARKER = "[AGENT-MD-INJECTED]"  # 이중 주입 방지용

PROJECT_DIR = Path(
    os.environ.get("CLAUDE_PROJECT_DIR")
    or Path(__file__).resolve().parent.parent.parent
)


def find_target_role(description: str, prompt: str) -> tuple[str, str] | None:
    for role, md in ROLE_TO_AGENT_MD.items():
        if role in description:
            return role, md
    head = prompt[:300]
    best: tuple[int, str, str] | None = None
    for role, md in ROLE_TO_AGENT_MD.items():
        idx = head.find(role)
        if idx >= 0 and (best is None or idx < best[0]):
            best = (idx, role, md)
    return (best[1], best[2]) if best else None


def build_injected_prompt(role: str, md_path: str, md_content: str, original_prompt: str) -> str:
    banner_top = (
        "===============================================================\n"
        f"{INJECT_MARKER} 본 서브에이전트는 [{role}] 역할 전담 에이전트입니다.\n"
        f"아래 Agent.md 지침을 100% 준수하여 이하의 작업 prompt를 수행하세요.\n"
        f"원본 파일: {md_path}\n"
        "==============================================================="
    )
    banner_mid = (
        "===============================================================\n"
        f"[AGENT-MD-INJECT 종료] — 이하 오케스트레이터가 전달한 원본 prompt\n"
        "==============================================================="
    )
    return f"{banner_top}\n\n{md_content.rstrip()}\n\n{banner_mid}\n\n{original_prompt}"


def emit_block(message: str) -> int:
    sys.stderr.write(message)
    return 2


def emit_allow_with_updated_prompt(new_prompt: str) -> int:
    payload = {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "allow",
            "updatedInput": {"prompt": new_prompt},
        }
    }
    sys.stdout.write(json.dumps(payload, ensure_ascii=False))
    return 0


def main() -> int:
    try:
        sys.stdin.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
        sys.stderr.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except Exception:
        pass

    raw = sys.stdin.read()
    if not raw.strip():
        return 0
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        return 0

    if payload.get("tool_name") != "Agent":
        return 0

    tool_input = payload.get("tool_input", {}) or {}
    description = tool_input.get("description", "") or ""
    prompt = tool_input.get("prompt", "") or ""

    if SKIP_TOKEN in description or SKIP_TOKEN in prompt:
        return 0

    # 이미 주입된 prompt 재호출 보호
    if INJECT_MARKER in prompt:
        return 0

    target = find_target_role(description, prompt)
    if target is None:
        return 0

    role, md_path = target
    md_full = PROJECT_DIR / md_path

    if not md_full.is_file():
        return emit_block(
            f"[Agent.md 주입 실패]\n"
            f"역할: {role}\n"
            f"기대 경로: {md_full}\n"
            f"파일이 존재하지 않습니다. 경로를 확인하거나, 이 호출이 의도된 게 아니라면\n"
            f"prompt/description 에 `{SKIP_TOKEN}` 토큰을 추가하세요.\n"
        )

    try:
        md_content = md_full.read_text(encoding="utf-8")
    except Exception as e:
        return emit_block(
            f"[Agent.md 주입 실패]\n"
            f"역할: {role}\n"
            f"경로: {md_full}\n"
            f"읽기 오류: {e!r}\n"
        )

    new_prompt = build_injected_prompt(role, md_path, md_content, prompt)
    return emit_allow_with_updated_prompt(new_prompt)


if __name__ == "__main__":
    sys.exit(main())
