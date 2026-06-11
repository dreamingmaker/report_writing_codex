#!/usr/bin/env python3
"""verify_agent_registry.py — Codex CLI agent registry 정합성 검증 헬퍼.

`.codex/config.toml`의 `[agents.<name>]` 키와 `AGENTS.md` §1.1 + §1.2 표의
영문 subagent 이름을 1:1 비교하여 누락·잉여 항목을 검출한다.
또한 각 agent의 `instructions_file` 경로 실재성과 UTF-8 디코딩을 검증한다.

검증 항목
---------
1. config.toml의 모든 `[agents.<name>]` 키 추출 (단, `[agents.<name>.mcp_servers...]`
   nested sub-section은 제외).
2. AGENTS.md §1.1 + §1.2 markdown 표에서 `` `<name>` `` 형태 영문 에이전트
   이름 추출.
3. 두 목록 1:1 비교 → `config_only`, `agents_md_only` 보고.
4. 모든 `instructions_file` 경로 실재성 검증 → `missing_instructions_file`.
5. UTF-8 디코딩 검증 (instructions_file 본문) → `non_utf8`.

CLI
---
    python verify_agent_registry.py \\
        --config .codex/config.toml \\
        --agents-md AGENTS.md \\
        [--strict] [--quiet]

옵션:
    --strict    warning(불일치 0건 외에) 발생 시에도 exit 2
    --quiet     정상 통과 시 stdout 출력 생략

종료 코드:
    0 = ok (모든 항목 일치)
    2 = 불일치 또는 경로/디코딩 오류
    3 = 입력 파일 부재
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, OSError):
        pass  # 드문 환경 안전


# ---------------------------------------------------------------------------
# TOML 로딩 (3.11+ tomllib → tomli fallback → raw parse)
# ---------------------------------------------------------------------------
def _load_toml(path):
    try:
        import tomllib  # Python 3.11+
        with open(path, "rb") as f:
            return tomllib.load(f)
    except ImportError:
        try:
            import tomli  # type: ignore
            with open(path, "rb") as f:
                return tomli.load(f)
        except ImportError:
            return _raw_parse_toml(path)


def _raw_parse_toml(path):
    """tomllib·tomli 모두 없을 때 [agents.<name>] 헤더만 raw 파싱.

    완전한 TOML parser가 아니며 instructions_file은 단순 정규식으로 추출.
    """
    data = {"agents": {}}
    current = None
    section_re = re.compile(r"^\s*\[agents\.([A-Za-z0-9_\-]+)\]\s*$")
    nested_re = re.compile(r"^\s*\[agents\.[A-Za-z0-9_\-]+\..+\]\s*$")
    kv_re = re.compile(r'^\s*([A-Za-z0-9_]+)\s*=\s*"([^"]*)"\s*$')
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            if nested_re.match(line):
                current = None  # nested sub-section 무시
                continue
            m = section_re.match(line)
            if m:
                current = m.group(1)
                data["agents"][current] = {}
                continue
            if current is None:
                continue
            kv = kv_re.match(line)
            if kv:
                data["agents"][current][kv.group(1)] = kv.group(2)
    return data


# ---------------------------------------------------------------------------
# config.toml에서 agent 키 추출
# ---------------------------------------------------------------------------
def extract_config_agents(config_path):
    data = _load_toml(config_path)
    agents = data.get("agents", {}) if isinstance(data, dict) else {}
    # nested sub-section은 dict이지만 instructions_file·model 등 필드가 없는
    # 순수 컨테이너인 경우 제외. mcp_servers 자체를 그대로 들고 있는 경우는
    # 정상 agent. → "최소한 instructions_file 또는 model 키가 있는 항목"만 채택.
    result = {}
    for name, meta in agents.items():
        if not isinstance(meta, dict):
            continue
        if "instructions_file" in meta or "model" in meta:
            result[name] = meta
    return result


# ---------------------------------------------------------------------------
# AGENTS.md §1.1 / §1.2 표에서 영문 이름 추출
# ---------------------------------------------------------------------------
SECTION_HEADER_RE = re.compile(r"^###\s+1\.[12]\s+")
NEXT_HEADER_RE = re.compile(r"^###\s+1\.[3-9]|^##\s+\d")
BACKTICK_NAME_RE = re.compile(r"`([A-Za-z][A-Za-z0-9_\-]*)`")


def extract_agents_md_agents(agents_md_path):
    with open(agents_md_path, "r", encoding="utf-8") as f:
        lines = f.readlines()
    names = []
    in_section = False
    for line in lines:
        if SECTION_HEADER_RE.match(line):
            in_section = True
            continue
        if in_section and NEXT_HEADER_RE.match(line):
            in_section = False
            continue
        if not in_section:
            continue
        # markdown 표 행만 처리
        stripped = line.strip()
        if not stripped.startswith("|"):
            continue
        # separator 행(---) 제외
        if re.match(r"^\|[\s\-\|:]+\|?\s*$", stripped):
            continue
        # 표 본문에서 두 번째 컬럼 ` `name` ` 패턴 우선 추출
        cols = [c.strip() for c in stripped.strip("|").split("|")]
        if len(cols) >= 2:
            m = BACKTICK_NAME_RE.search(cols[1])
            if m:
                candidate = m.group(1)
                # 모델 명(gpt-5.5 등)·헤더(`subagent`)·기타 식별자 배제
                if candidate.lower() in {"subagent", "name", "agent"}:
                    continue
                if candidate.startswith("gpt-") or candidate.startswith("claude-"):
                    continue
                names.append(candidate)
    return names


# ---------------------------------------------------------------------------
# instructions_file 검증
# ---------------------------------------------------------------------------
def check_instructions_files(config_agents, base_dir):
    missing = []
    non_utf8 = []
    for name, meta in config_agents.items():
        path = meta.get("instructions_file")
        if not path:
            continue
        full = path if os.path.isabs(path) else os.path.join(base_dir, path)
        if not os.path.exists(full):
            missing.append({"agent": name, "path": path})
            continue
        try:
            with open(full, "rb") as f:
                raw = f.read()
            raw.decode("utf-8")
        except UnicodeDecodeError as e:
            non_utf8.append({"agent": name, "path": path, "error": str(e)})
        except OSError as e:
            missing.append({"agent": name, "path": path, "error": str(e)})
    return missing, non_utf8


# ---------------------------------------------------------------------------
# 메인
# ---------------------------------------------------------------------------
def main():
    parser = argparse.ArgumentParser(
        description="Codex CLI agent registry 정합성 검증 (config.toml ↔ AGENTS.md)",
    )
    parser.add_argument("--config", default=".codex/config.toml",
                        help="Codex CLI config.toml 경로 (기본: .codex/config.toml)")
    parser.add_argument("--agents-md", default="AGENTS.md",
                        help="AGENTS.md 경로 (기본: AGENTS.md)")
    parser.add_argument("--strict", action="store_true",
                        help="warning도 exit 2 처리")
    parser.add_argument("--quiet", action="store_true",
                        help="pass 시 stdout 출력 생략")
    args = parser.parse_args()

    if not os.path.exists(args.config):
        print(f"[ERROR] config 파일 없음: {args.config}", file=sys.stderr)
        return 3
    if not os.path.exists(args.agents_md):
        print(f"[ERROR] AGENTS.md 없음: {args.agents_md}", file=sys.stderr)
        return 3

    config_agents = extract_config_agents(args.config)
    md_agents_list = extract_agents_md_agents(args.agents_md)

    config_names = sorted(config_agents.keys())
    # AGENTS.md 표는 중복이 있을 수 있으므로 dedupe (순서 유지)
    seen = set()
    md_names = []
    for n in md_agents_list:
        if n not in seen:
            seen.add(n)
            md_names.append(n)

    config_set = set(config_names)
    md_set = set(md_names)

    config_only = sorted(config_set - md_set)
    agents_md_only = sorted(md_set - config_set)
    matched = sorted(config_set & md_set)

    # instructions_file 실재성 + UTF-8 검증
    base_dir = os.path.dirname(os.path.abspath(args.config))
    # config.toml이 .codex/ 하위면 instructions_file은 프로젝트 루트 기준
    project_root = os.path.dirname(base_dir) if base_dir.rstrip(os.sep).endswith(".codex") else base_dir
    missing_files, non_utf8 = check_instructions_files(config_agents, project_root)

    ok = (not config_only) and (not agents_md_only) and (not missing_files) and (not non_utf8)

    result = {
        "ok": ok,
        "config_agents": config_names,
        "agents_md_agents": md_names,
        "matched": len(matched),
        "config_only": config_only,
        "agents_md_only": agents_md_only,
        "missing_instructions_file": missing_files,
        "non_utf8": non_utf8,
    }

    output = json.dumps(result, ensure_ascii=False, indent=2)

    if not ok:
        print(output)
        if config_only:
            print(f"[WARN] config.toml에만 존재: {config_only}", file=sys.stderr)
        if agents_md_only:
            print(f"[WARN] AGENTS.md에만 존재: {agents_md_only}", file=sys.stderr)
        if missing_files:
            print(f"[WARN] instructions_file 부재: {missing_files}", file=sys.stderr)
        if non_utf8:
            print(f"[WARN] UTF-8 디코딩 실패: {non_utf8}", file=sys.stderr)
        return 2

    if not args.quiet:
        print(output)
    if args.strict and (config_only or agents_md_only or missing_files or non_utf8):
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
