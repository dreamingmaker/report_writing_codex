#!/usr/bin/env python3
"""check_converter_args.py — 컨버터 호출 직전 인자 검증 헬퍼 (ORCH-015).

본 헬퍼는 통합오케스트레이터 §28에서 컨버터 호출 직전에 실행되어, `--style-json`
및 `--style-preset` 인자가 누락되지 않았는지 사전 검증한다.

검증 규칙 (ORCH-015 SoR):
  1. `02_agent_notes/*_style.json` (스타일러 산출물) 존재 시 → `--style-json` 필수.
     누락 시 warning + 권고 명령 출력 + exit 2.
  2. `--template-hwpx`도 함께 권고 (스타일러가 샘플 HWPX를 기준으로 만들었으므로).
  3. 스타일러 산출물이 없으면 `--style-preset reference_decision` 최소 요구.
  4. `--style-json`이 명시되었으나 실제 파일이 없으면 → exit 1 (오류).

사용법
------
사전 검증 (인자 점검):
    python check_converter_args.py --report-dir "<보고서폴더>" \\
        --converter-args "--json final.json --output out.hwpx --style-preset reference_decision"

dry-run (권고 명령만 출력):
    python check_converter_args.py --report-dir "<보고서폴더>" --suggest

종료 코드
---------
  0 = 검증 통과
  1 = 일반 오류 (인자 파싱 실패, 파일 누락 등)
  2 = 스타일러 산출물이 있으나 --style-json 누락 (블로킹)
  3 = warning만 (계속 진행 가능)
"""
from __future__ import annotations

import argparse
import glob
import os
import shlex
import sys

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, OSError):
        pass  # 드문 환경 안전


def find_style_json(report_dir):
    """02_agent_notes/*_style.json 검색. 가장 최근 파일 반환 (없으면 None)."""
    notes_dir = os.path.join(report_dir, "02_agent_notes")
    if not os.path.isdir(notes_dir):
        return None
    candidates = glob.glob(os.path.join(notes_dir, "*_style.json"))
    if not candidates:
        return None
    return max(candidates, key=os.path.getmtime)


def find_template_hwpx(report_dir):
    """샘플 HWPX 후보 검색 (00_user_materials 또는 01_requirements). 없으면 None."""
    for sub in ("00_user_materials", "01_requirements"):
        d = os.path.join(report_dir, sub)
        if not os.path.isdir(d):
            continue
        hwpx_files = glob.glob(os.path.join(d, "*.hwpx"))
        if hwpx_files:
            return max(hwpx_files, key=os.path.getmtime)
    return None


def check_args(report_dir, converter_args_str):
    """컨버터 인자 검증 (ORCH-015).

    Args:
      report_dir: 보고서 작업 폴더
      converter_args_str: 컨버터에 전달될 전체 인자 문자열

    Returns:
      (exit_code, warnings: list[str], suggestions: list[str])
    """
    warnings = []
    suggestions = []
    try:
        argv = shlex.split(converter_args_str or "")
    except ValueError as e:
        return 1, [f"인자 파싱 실패: {e}"], []

    has_style_json = "--style-json" in argv
    has_style_preset = "--style-preset" in argv
    has_template = "--template-hwpx" in argv

    style_json_path = find_style_json(report_dir)
    template_hwpx = find_template_hwpx(report_dir)

    # Rule 1: 스타일러 산출물 존재 시 --style-json 필수
    if style_json_path and not has_style_json:
        warnings.append(
            f"스타일러 산출물 존재({os.path.basename(style_json_path)})하나 --style-json 누락. "
            "본문 prefix 공백이 0으로 출력되어 의결서 양식과 불일치 발생 위험."
        )
        cmd_parts = [
            "python converter.py",
            *argv,
            f'--style-json "{style_json_path}"',
        ]
        if template_hwpx and not has_template:
            cmd_parts.append(f'--template-hwpx "{template_hwpx}"')
        if not has_style_preset:
            cmd_parts.append("--style-preset reference_decision")
        suggestions.append(" ".join(cmd_parts))
        return 2, warnings, suggestions

    # Rule 4: --style-json 명시되었으나 실제 파일 없음
    if has_style_json:
        try:
            idx = argv.index("--style-json")
            sj_path = argv[idx + 1] if idx + 1 < len(argv) else None
            if sj_path and not os.path.exists(sj_path):
                warnings.append(f"--style-json 경로 미존재: {sj_path}")
                return 1, warnings, suggestions
        except (ValueError, IndexError):
            warnings.append("--style-json 인자 파싱 실패 (값 누락)")
            return 1, warnings, suggestions

    # Rule 3: 스타일러 산출물 없음 + --style-preset 누락 → warning
    if not style_json_path and not has_style_preset:
        warnings.append("--style-preset 누락. 기본 preset 'reference_decision' 사용 권장.")
        return 3, warnings, ["--style-preset reference_decision 추가"]

    return 0, warnings, suggestions


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--report-dir", required=True)
    parser.add_argument("--converter-args", default="",
                        help="컨버터에 전달될 전체 인자 문자열 (shlex로 파싱)")
    parser.add_argument("--suggest", action="store_true",
                        help="검증 대신 권고 인자 출력")
    args = parser.parse_args(argv)

    if not os.path.isdir(args.report_dir):
        sys.stderr.write(f"❌ 보고서 폴더 미존재: {args.report_dir}\n")
        return 1

    if args.suggest:
        sj = find_style_json(args.report_dir)
        tpl = find_template_hwpx(args.report_dir)
        print("# ORCH-015 권고 컨버터 인자")
        if sj:
            print(f'  --style-json "{sj}"')
        if tpl:
            print(f'  --template-hwpx "{tpl}"')
        print("  --style-preset reference_decision")
        return 0

    code, warnings, suggestions = check_args(args.report_dir, args.converter_args)
    for w in warnings:
        sys.stderr.write(f"⚠ {w}\n")
    for s in suggestions:
        sys.stderr.write(f"💡 권고: {s}\n")
    if code == 0:
        print("✅ 컨버터 인자 검증 통과")
    return code


if __name__ == "__main__":
    sys.exit(main())
