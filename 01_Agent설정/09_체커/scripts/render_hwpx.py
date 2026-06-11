#!/usr/bin/env python
"""
render_hwpx.py — 체커 폴더 wrapper.

실제 구현은 `99_tools/render_hwpx.py` 한 곳에만 둠 (단일 진실원본).
본 wrapper는 두 가지 호환성을 보장:

1. **CLI 호환**: 기존에 `python 01_Agent설정/09_체커/scripts/render_hwpx.py …`로
   호출하던 스크립트나 문서가 그대로 동작.
2. **import 호환**: `from render_hwpx import …` 형태의 import가 가능
   (이 폴더가 sys.path에 있어도 99_tools 본체에 위임).

수정이 필요하면 **99_tools/render_hwpx.py** 한 곳만 수정. 본 파일은 변경할 필요 없음.
"""
from __future__ import annotations

import os
import runpy
import sys

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, OSError):
        pass  # 드문 환경 안전

_HERE = os.path.dirname(os.path.abspath(__file__))


def _resolve_canonical():
    """
    canonical render_hwpx.py 경로 해석. v15+ HWPX-077: 다중 검색 전략.

    우선순위:
    1. RENDER_HWPX_PATH 환경변수 (운영자가 명시한 경로)
    2. 상대경로 (체커 폴더 → 프로젝트 루트 99_tools)
    3. sys.path 모든 경로 안의 99_tools/render_hwpx.py
    4. 작업 디렉토리(cwd) 기준 99_tools/render_hwpx.py
    """
    # 1. 환경변수
    env_path = os.environ.get("RENDER_HWPX_PATH", "").strip()
    if env_path and os.path.exists(env_path):
        return env_path

    # 2. 상대경로 (체커 폴더 기준)
    rel = os.path.abspath(os.path.join(_HERE, "..", "..", "..", "99_tools", "render_hwpx.py"))
    if os.path.exists(rel):
        return rel

    # 3. sys.path 검색
    for base in sys.path:
        cand = os.path.join(base, "99_tools", "render_hwpx.py")
        if os.path.exists(cand):
            return os.path.abspath(cand)

    # 4. cwd 기준
    cwd_cand = os.path.abspath(os.path.join(os.getcwd(), "99_tools", "render_hwpx.py"))
    if os.path.exists(cwd_cand):
        return cwd_cand

    return None


_CANONICAL = _resolve_canonical()

if not _CANONICAL:
    sys.stderr.write(
        "❌ canonical render_hwpx.py를 찾지 못했습니다.\n"
        "   해결: (a) RENDER_HWPX_PATH 환경변수에 절대 경로 지정, "
        "(b) 99_tools/render_hwpx.py 파일 복원, "
        "(c) sys.path에 프로젝트 루트 추가.\n"
    )
    sys.exit(2)

if __name__ != "__main__":
    # import 호환 — 본체의 모든 public symbol을 본 모듈에 export
    # dataclass 등이 cls.__module__로 sys.modules 조회하므로 사전 등록 필요
    import importlib.util
    _MOD_NAME = "_render_hwpx_canonical"
    _spec = importlib.util.spec_from_file_location(_MOD_NAME, _CANONICAL)
    _mod = importlib.util.module_from_spec(_spec)
    sys.modules[_MOD_NAME] = _mod
    _spec.loader.exec_module(_mod)
    for _name in dir(_mod):
        if not _name.startswith("_"):
            globals()[_name] = getattr(_mod, _name)

if __name__ == "__main__":
    # CLI 호환 — 99_tools/render_hwpx.py를 그대로 실행 (sys.argv 그대로 전달)
    runpy.run_path(_CANONICAL, run_name="__main__")
