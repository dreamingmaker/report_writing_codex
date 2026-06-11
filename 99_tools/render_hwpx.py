#!/usr/bin/env python
"""
Render HWPX to PDF and page images, then validate the rendered artifacts.

This script is intentionally strict:
- A Markdown extraction is not treated as rendering.
- Rendering passes only when a PDF is created and at least one non-blank page
  image is generated from that PDF.
- Vision review is optional and runs only after image rendering succeeds.
- OpenAI and Claude Vision are supported.
"""

from __future__ import annotations

import argparse
import base64
import getpass
import json
import os
import shutil
import subprocess
import sys
import traceback
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any


def _run(args: list[str], timeout: int = 120) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        args,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        timeout=timeout,
    )


_AUTO_INSTALL_ENABLED = False  # HWPX-062 / P-015 SoR: 기본 비활성. --auto-install 명시 시만 활성.
_NO_VISION_PROMPT = False  # HWPX-065 SoR: --no-vision-prompt 명시 시 True
_API_KEY_FROM_ENV_ONLY = False  # HWPX-065 SoR: --api-key-from-env 명시 시 True
_SKIP_ON_MISSING_DEPS = False  # P-033 SoR: --skip-on-missing-deps 명시 시 즉시 XML fallback
_MISSING_DEPS: list[str] = []  # P-033 SoR: 누락 의존성 누적 (exit 4 시 stderr 보고)


def ensure_package(import_name: str, package_name: str | None = None) -> tuple[bool, str]:
    """HWPX-062 / P-015 SoR + P-033 SoR: 자동 pip install은 옵션. 기본은 누락 보고만.

    이전 결함: import 실패 시 무조건 `pip install` 시도 → v17+ 정책 위반(컨테이너/잠금 환경에서 위험).
    수정: 기본은 누락 패키지명 + 설치 명령어를 stderr에 출력하고 False 반환. --auto-install 시만 시도.

    P-033 SoR (v18+ 렌더링 기본 가동):
      - 의존성 누락 시 패키지명을 `_MISSING_DEPS`에 누적.
      - main()에서 누락 1건 이상이고 `--skip-on-missing-deps` 미지정이면 exit 4로 종료.
        통합오케스트레이터가 exit 4 감지 시 AskUserQuestion (설치/건너뛰기/중단) 발의.
    """
    package_name = package_name or import_name
    try:
        __import__(import_name)
        return True, f"import ok: {import_name}"
    except ImportError:
        if not _AUTO_INSTALL_ENABLED:
            msg = (
                f"missing package: {import_name} (install with: pip install {package_name}). "
                f"Re-run with --auto-install to attempt automatic installation."
            )
            print(f"[render_hwpx] {msg}", file=sys.stderr)
            # P-033 SoR: 누락 의존성 누적
            if package_name not in _MISSING_DEPS:
                _MISSING_DEPS.append(package_name)
            return False, msg
        install = _run([sys.executable, "-m", "pip", "install", package_name], timeout=240)
        if install.returncode != 0:
            return False, f"pip install failed for {package_name}: {install.stderr.strip()}"
        try:
            __import__(import_name)
            return True, f"installed and imported: {package_name}"
        except ImportError as exc:
            return False, f"installed but import still failed for {import_name}: {exc}"


def xml_fallback_review(hwpx_path: Path) -> dict:
    """HWPX-062 / P-015 SoR: 모든 렌더러 실패 시 XML 기반 검수 fallback.

    PDF/이미지 렌더 없이 HWPX(zip) 내부 section*.xml을 직접 파싱해
    단락/표 수 + 비어있는 단락 + 차트 binItem 참조를 점검.
    """
    import zipfile
    import xml.etree.ElementTree as _ET
    report = {
        "status": "xml_fallback",
        "warning": "렌더링 미수행 (모든 렌더러 실패). XML 파싱 기반 검수만 수행.",
        "paragraphs": 0,
        "tables": 0,
        "empty_paragraphs": 0,
        "binary_refs": [],
        "sections": [],
    }
    try:
        with zipfile.ZipFile(hwpx_path) as zf:
            for name in zf.namelist():
                if not (name.startswith("Contents/section") and name.endswith(".xml")):
                    continue
                report["sections"].append(name)
                root = _ET.fromstring(zf.read(name))
                for elem in root.iter():
                    tag = elem.tag.rsplit("}", 1)[-1]
                    if tag == "p":
                        report["paragraphs"] += 1
                        text = "".join((e.text or "") for e in elem.iter())
                        if not text.strip():
                            report["empty_paragraphs"] += 1
                    elif tag == "tbl":
                        report["tables"] += 1
                    ref = elem.attrib.get("binaryItemIDRef")
                    if ref:
                        report["binary_refs"].append(ref)
    except (zipfile.BadZipFile, OSError, _ET.ParseError) as exc:
        report["status"] = "xml_fallback_failed"
        report["error"] = str(exc)
    return report


def find_libreoffice() -> str | None:
    """LibreOffice 실행 파일을 탐색.

    HWPX-064 SoR: 검색 우선순위
      1. 환경변수 LIBREOFFICE_PATH (사용자 명시 경로 — 최우선)
      2. shutil.which("soffice") / shutil.which("libreoffice") (PATH 등록)
      3. Windows 기본 설치 경로 3종 (legacy)
    """
    # 1. 환경변수 우선
    env_path = os.environ.get("LIBREOFFICE_PATH", "").strip()
    if env_path:
        p = Path(env_path).expanduser()
        if p.exists() and p.is_file():
            return str(p)
        # 폴더가 지정된 경우 그 안의 soffice 탐색
        if p.exists() and p.is_dir():
            for name in ("soffice.exe", "soffice", "libreoffice"):
                cand = p / name
                if cand.exists():
                    return str(cand)
    # 2. PATH 탐색
    for exe in ("soffice", "libreoffice"):
        found = shutil.which(exe)
        if found:
            return found
    # 3. Windows 기본 설치 경로 (legacy fallback)
    candidates = [
        Path(r"C:\Program Files\LibreOffice\program\soffice.exe"),
        Path(r"C:\Program Files (x86)\LibreOffice\program\soffice.exe"),
        Path(r"C:\Program Files\LibreOffice\program\libreoffice.exe"),
    ]
    for candidate in candidates:
        if candidate.exists():
            return str(candidate)
    return None


def convert_with_rhwp(hwpx: Path, pdf: Path, output_dir: Path) -> tuple[bool, str]:
    ok, msg = ensure_package("rhwp", "rhwp-python")
    if not ok:
        return False, msg
    try:
        import rhwp

        doc = rhwp.parse(str(hwpx))
        size = doc.export_pdf(str(pdf))

        svg_dir = output_dir / "svg"
        svg_dir.mkdir(parents=True, exist_ok=True)
        svg_paths = doc.export_svg(str(svg_dir), prefix="page")

        if pdf.exists() and pdf.stat().st_size > 0:
            return (
                True,
                "rhwp-python rendered PDF/SVG: "
                f"pages={getattr(doc, 'page_count', 'unknown')}, "
                f"pdf_size={size}, svg_count={len(svg_paths)}",
            )
        return False, "rhwp-python returned but did not create a usable PDF"
    except Exception:
        return False, traceback.format_exc()


@dataclass
class Attempt:
    name: str
    ok: bool
    detail: str


@dataclass
class RenderReport:
    input: str
    output_dir: str
    started_at: str
    finished_at: str | None = None
    pdf_path: str | None = None
    image_paths: list[str] = field(default_factory=list)
    attempts: list[Attempt] = field(default_factory=list)
    validation: dict[str, Any] = field(default_factory=dict)
    vision: dict[str, Any] | None = None
    status: str = "failed"

    def add(self, name: str, ok: bool, detail: str) -> None:
        self.attempts.append(Attempt(name=name, ok=ok, detail=detail))

    def as_dict(self) -> dict[str, Any]:
        return {
            "input": self.input,
            "output_dir": self.output_dir,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "pdf_path": self.pdf_path,
            "image_paths": self.image_paths,
            "attempts": [a.__dict__ for a in self.attempts],
            "validation": self.validation,
            "vision": self.vision,
            "status": self.status,
        }


def convert_with_airun(hwpx: Path, pdf: Path, engine: str, timeout: int) -> tuple[bool, str]:
    try:
        if engine == "weasyprint":
            try:
                import weasyprint  # noqa: F401
            except Exception:
                return False, "WeasyPrint import failed:\n" + traceback.format_exc()

        from airun_hwp import convert_hwpx_to_pdf

        ok = convert_hwpx_to_pdf(str(hwpx), str(pdf), engine=engine, options={"timeout": timeout})
        if ok and pdf.exists() and pdf.stat().st_size > 0:
            return True, f"{engine} created PDF: {pdf} ({pdf.stat().st_size} bytes)"
        return False, f"{engine} did not create a usable PDF"
    except Exception:
        return False, traceback.format_exc()


def render_pdf_to_images(pdf: Path, output_dir: Path, dpi: int) -> tuple[list[Path], str]:
    ok, msg = ensure_package("fitz", "pymupdf")
    if not ok:
        return [], msg

    import fitz

    images_dir = output_dir / "pages"
    images_dir.mkdir(parents=True, exist_ok=True)

    doc = fitz.open(str(pdf))
    image_paths: list[Path] = []
    zoom = dpi / 72.0
    matrix = fitz.Matrix(zoom, zoom)
    for idx in range(doc.page_count):
        page = doc.load_page(idx)
        pix = page.get_pixmap(matrix=matrix, alpha=False)
        out = images_dir / f"page_{idx + 1:04d}.png"
        pix.save(str(out))
        image_paths.append(out)
    doc.close()
    return image_paths, f"rendered {len(image_paths)} page images"


def validate_pdf_and_images(pdf: Path | None, images: list[Path]) -> dict[str, Any]:
    result: dict[str, Any] = {
        "pdf_exists": False,
        "pdf_size": 0,
        "pdf_page_count": 0,
        "image_count": len(images),
        "images": [],
        "nonblank_images": 0,
        "passed": False,
    }

    if pdf and pdf.exists():
        result["pdf_exists"] = True
        result["pdf_size"] = pdf.stat().st_size
        try:
            import fitz

            doc = fitz.open(str(pdf))
            result["pdf_page_count"] = doc.page_count
            doc.close()
        except Exception as exc:
            result["pdf_error"] = str(exc)

    ok, msg = ensure_package("PIL", "pillow")
    if not ok:
        result["image_error"] = msg
        return result

    from PIL import Image, ImageStat

    for image in images:
        item: dict[str, Any] = {"path": str(image), "exists": image.exists()}
        if image.exists():
            with Image.open(image) as im:
                item["width"], item["height"] = im.size
                gray = im.convert("L")
                stat = ImageStat.Stat(gray)
                item["mean"] = stat.mean[0]
                item["stddev"] = stat.stddev[0]
                # A blank white page has very high mean and near-zero stddev.
                item["nonblank"] = bool(stat.stddev[0] > 1.0)
                if item["nonblank"]:
                    result["nonblank_images"] += 1
        result["images"].append(item)

    # v15+ HWPX-078: 임계 100바이트 + %PDF- 마법바이트 검사 (false negative 해소)
    pdf_magic_ok = False
    if result["pdf_exists"]:
        try:
            with open(pdf, "rb") as f:
                head = f.read(8)
            pdf_magic_ok = head.startswith(b"%PDF-")
        except Exception:
            pdf_magic_ok = False
    result["pdf_magic_ok"] = pdf_magic_ok

    result["passed"] = bool(
        result["pdf_exists"]
        and result["pdf_size"] > 100
        and pdf_magic_ok
        and result["pdf_page_count"] > 0
        and result["image_count"] > 0
        and result["nonblank_images"] > 0
    )
    return result


def ask_yes_no(prompt: str, default: bool = True) -> bool:
    if not sys.stdin.isatty():
        return default
    suffix = " [Y/n] " if default else " [y/N] "
    answer = input(prompt + suffix).strip().lower()
    if not answer:
        return default
    return answer in {"y", "yes", "예", "네"}


def ask_secret(prompt: str) -> str:
    if not sys.stdin.isatty():
        return ""
    return getpass.getpass(prompt).strip()


def resolve_vision_key(provider: str) -> tuple[str | None, str | None, str]:
    """HWPX-124 SoR (--vision auto 모드 우선순위):

    `--vision-provider auto` (기본값) 사용 시 환경변수 우선순위:
      1순위: OPENAI_API_KEY (OpenAI Vision — gpt-4.1-mini/gpt-4o 등)
      2순위: ANTHROPIC_API_KEY 또는 CLAUDE_API_KEY (Claude Vision — claude-sonnet-4-6)
      둘 다 없으면: 대화형 콘솔이면 사용자 입력 요청, 비대화형이면 Vision skip.

    OpenAI 우선 이유:
      - 비용: OpenAI Vision이 일반적으로 토큰당 단가가 낮음 (gpt-4.1-mini 기준)
      - 응답 속도: OpenAI가 평균 응답 시간이 짧음
      - 정밀도 차이는 본 작업(레이아웃·글자 겹침 검수)에서 미미함
      - 복잡 검수 필요 시: --vision-complex + Claude 우선 (HWPX-100, P-007 SoR)

    `--vision-provider openai/claude` 명시 시: 해당 provider만 사용. auto 우회.
    """
    openai_key = os.environ.get("OPENAI_API_KEY")
    claude_key = os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("CLAUDE_API_KEY")

    # HWPX-065 SoR: --api-key-from-env 또는 --no-vision-prompt 시 환경변수만 확인
    # HWPX-124: auto 모드에서 OpenAI > Claude 순서로 1회만 확인 (early return)
    if _API_KEY_FROM_ENV_ONLY or _NO_VISION_PROMPT:
        if provider in {"auto", "openai"} and openai_key:
            return "openai", openai_key, "OPENAI_API_KEY (env-only mode, HWPX-124 auto 1순위)"
        if provider in {"auto", "claude"} and claude_key:
            return "claude", claude_key, "ANTHROPIC_API_KEY/CLAUDE_API_KEY (env-only mode, HWPX-124 auto 2순위)"
        return None, None, "no API key in env (HWPX-065 --api-key-from-env/--no-vision-prompt)"

    # HWPX-124: 대화형 모드도 동일 OpenAI > Claude 우선순위
    if provider in {"auto", "openai"} and openai_key:
        if ask_yes_no("환경변수 OPENAI_API_KEY가 있습니다. 이 키로 OpenAI Vision 검토를 수행할까요?", True):
            return "openai", openai_key, "OPENAI_API_KEY (HWPX-124 auto 1순위)"

    if provider in {"auto", "claude"} and claude_key:
        if ask_yes_no("환경변수 ANTHROPIC_API_KEY/CLAUDE_API_KEY가 있습니다. 이 키로 Claude Vision 검토를 수행할까요?", True):
            return "claude", claude_key, "ANTHROPIC_API_KEY/CLAUDE_API_KEY (HWPX-124 auto 2순위)"

    if not sys.stdin.isatty():
        return None, None, "no accepted API key was available in the non-interactive environment"

    if provider == "openai":
        key = ask_secret("OpenAI API 키를 입력하세요(비우면 Vision 검토 생략): ")
        return ("openai", key, "prompt") if key else (None, None, "OpenAI API key was not provided")

    if provider == "claude":
        key = ask_secret("Claude API 키를 입력하세요(비우면 Vision 검토 생략): ")
        return ("claude", key, "prompt") if key else (None, None, "Claude API key was not provided")

    choice = input("Vision AI 공급자를 선택하세요(openai/claude, 비우면 생략): ").strip().lower()
    if choice in {"openai", "o"}:
        key = ask_secret("OpenAI API 키를 입력하세요(비우면 Vision 검토 생략): ")
        return ("openai", key, "prompt") if key else (None, None, "OpenAI API key was not provided")
    if choice in {"claude", "anthropic", "c"}:
        key = ask_secret("Claude API 키를 입력하세요(비우면 Vision 검토 생략): ")
        return ("claude", key, "prompt") if key else (None, None, "Claude API key was not provided")
    return None, None, "Vision provider was not selected"


def openai_vision_review(images: list[Path], model: str, max_images: int, api_key: str) -> dict[str, Any]:
    ok, msg = ensure_package("openai")
    if not ok:
        return {"skipped": True, "reason": msg}

    from openai import OpenAI

    client = OpenAI(api_key=api_key)
    content: list[dict[str, Any]] = [
        {
            "type": "input_text",
            "text": (
                "Review these rendered HWPX page images. Answer in Korean. "
                "Check for blank pages, severe clipping, overlapping text, table overflow, "
                "and obvious layout failures. Return concise PASS/FAIL with reasons."
            ),
        }
    ]
    for image in images[:max_images]:
        data = base64.b64encode(image.read_bytes()).decode("ascii")
        content.append(
            {
                "type": "input_image",
                "image_url": f"data:image/png;base64,{data}",
            }
        )

    response = client.responses.create(
        model=model,
        input=[{"role": "user", "content": content}],
    )
    return {
        "skipped": False,
        "provider": "openai",
        "model": model,
        "image_count": min(len(images), max_images),
        "text": response.output_text,
    }


def claude_vision_review(images: list[Path], model: str, max_images: int, api_key: str) -> dict[str, Any]:
    ok, msg = ensure_package("anthropic")
    if not ok:
        return {"skipped": True, "reason": msg}

    from anthropic import Anthropic

    client = Anthropic(api_key=api_key)
    content: list[dict[str, Any]] = [
        {
            "type": "text",
            "text": (
                "렌더링된 HWPX 페이지 이미지를 검토하세요. "
                "빈 페이지, 심한 잘림, 텍스트 겹침, 표 넘침, 명백한 레이아웃 실패를 확인하고 "
                "한국어로 간결한 PASS/FAIL과 사유를 반환하세요."
            ),
        }
    ]
    for image in images[:max_images]:
        data = base64.b64encode(image.read_bytes()).decode("ascii")
        content.append(
            {
                "type": "image",
                "source": {
                    "type": "base64",
                    "media_type": "image/png",
                    "data": data,
                },
            }
        )

    message = client.messages.create(
        model=model,
        max_tokens=800,
        messages=[{"role": "user", "content": content}],
    )
    text_parts = [block.text for block in message.content if getattr(block, "type", "") == "text"]
    return {
        "skipped": False,
        "provider": "claude",
        "model": model,
        "image_count": min(len(images), max_images),
        "text": "\n".join(text_parts),
    }


def vision_review(
    images: list[Path],
    provider: str,
    model: str | None,
    openai_model: str,
    claude_model: str,
    max_images: int,
) -> dict[str, Any]:
    selected_provider, api_key, key_source = resolve_vision_key(provider)
    if not selected_provider or not api_key:
        return {"skipped": True, "reason": key_source}

    selected_model = model or (openai_model if selected_provider == "openai" else claude_model)
    if selected_provider == "openai":
        result = openai_vision_review(images, selected_model, max_images, api_key)
    else:
        result = claude_vision_review(images, selected_model, max_images, api_key)
    result["key_source"] = key_source
    return result


def write_markdown_report(path: Path, report: RenderReport) -> None:
    lines = [
        f"# HWPX Render Report",
        "",
        f"- Status: `{report.status}`",
        f"- Input: `{report.input}`",
        f"- PDF: `{report.pdf_path}`",
        f"- Images: {len(report.image_paths)}",
        "",
        "## Attempts",
    ]
    for attempt in report.attempts:
        lines.append(f"- {'PASS' if attempt.ok else 'FAIL'} `{attempt.name}`: {attempt.detail}")
    lines.extend(["", "## Validation", "```json", json.dumps(report.validation, ensure_ascii=False, indent=2), "```"])
    if report.vision is not None:
        lines.extend(["", "## Vision Review", "```json", json.dumps(report.vision, ensure_ascii=False, indent=2), "```"])
    path.write_text("\n".join(lines), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Render HWPX to PDF/images and validate outputs.")
    parser.add_argument("input", help="Input .hwpx path")
    parser.add_argument("-o", "--output-dir", default=None, help="Output directory")
    parser.add_argument("--dpi", type=int, default=160, help="Image DPI")
    parser.add_argument("--timeout", type=int, default=60, help="Conversion timeout seconds")
    parser.add_argument("--vision", action="store_true", help="Run vision review after image rendering succeeds")
    parser.add_argument("--vision-provider", choices=["auto", "openai", "claude"], default=os.environ.get("VISION_PROVIDER", "auto"))
    parser.add_argument("--vision-model", default=None, help="Override the selected provider's vision model")
    parser.add_argument("--openai-vision-model", default=os.environ.get("OPENAI_VISION_MODEL", "gpt-4.1-mini"))
    # HWPX-100 (P-007 SoR): Claude Vision 모델은 기본 sonnet-4-6 (단순 vision).
    # 복잡 검수 (다중 페이지 + 자세한 결함 분류)는 --vision-complex 옵션으로 opus-4-7 선택.
    # 환경변수 CLAUDE_VISION_MODEL > ANTHROPIC_VISION_MODEL > 본 기본값 순서로 우선순위.
    parser.add_argument(
        "--claude-vision-model",
        default=os.environ.get("CLAUDE_VISION_MODEL") or os.environ.get("ANTHROPIC_VISION_MODEL", "claude-sonnet-4-6"),
        help="Claude Vision 모델 (P-007 SoR). 기본 claude-sonnet-4-6. CLAUDE_VISION_MODEL 환경변수 > ANTHROPIC_VISION_MODEL > 본 기본값.",
    )
    parser.add_argument(
        "--vision-complex", action="store_true",
        help="HWPX-100 / P-007 SoR: 복잡 검수 모드 → Claude opus-4-7 자동 선택 (--claude-vision-model 미명시일 때만 적용)",
    )
    parser.add_argument("--vision-max-images", type=int, default=3)
    parser.add_argument(
        "--report-dir", default="",
        help="P-013 (SCHEMA-016): 보고서별 작업 폴더. 지정 시 출력은 <report-dir>/05_final/render_output. --output-dir이 명시되면 그 값이 우선.",
    )
    parser.add_argument(
        "--auto-install", action="store_true",
        help="HWPX-062 / P-015 SoR: 누락 패키지 자동 pip install 활성화 (기본: 비활성).",
    )
    parser.add_argument(
        "--skip-on-missing-deps", action="store_true",
        help=(
            "P-033 SoR: 의존성 누락 시 exit 4 발의(기본) 대신 즉시 XML fallback 수행. "
            "오케스트레이터의 AskUserQuestion에서 '건너뛰기'를 사용자가 선택한 경우 본 플래그로 재호출."
        ),
    )
    parser.add_argument(
        "--api-key-from-env", action="store_true",
        help=(
            "HWPX-065 SoR: Vision API 키를 환경변수에서만 읽음. "
            "OPENAI_API_KEY / ANTHROPIC_API_KEY / CLAUDE_API_KEY 확인 후 미설정 시 "
            "Vision 검토 자동 skip. non-tty 환경에서 getpass 무한 대기 방지."
        ),
    )
    parser.add_argument(
        "--no-vision-prompt", action="store_true",
        help=(
            "HWPX-065 SoR: Vision 키 입력 프롬프트 완전 비활성. "
            "환경변수 없으면 Vision 검토 skip. 자동화 파이프라인용."
        ),
    )
    parser.add_argument(
        "--vision-affects-status", action="store_true",
        help=(
            "HWPX-079 SoR: Vision 검토 결과(FAIL/PASS)를 전체 status에 반영. "
            "기본은 vision_review 결과가 status에 영향을 주지 않음(advisory). "
            "이 플래그가 지정되면 vision verdict가 'fail'/'FAIL'이면 status를 failed로 변경."
        ),
    )
    args = parser.parse_args()
    # HWPX-065 SoR: getpass 우회 플래그 전역 변수로 노출
    global _NO_VISION_PROMPT, _API_KEY_FROM_ENV_ONLY
    _NO_VISION_PROMPT = bool(args.no_vision_prompt)
    _API_KEY_FROM_ENV_ONLY = bool(args.api_key_from_env)

    # HWPX-062 / P-015 SoR: --auto-install 명시 시만 자동 설치
    global _AUTO_INSTALL_ENABLED, _SKIP_ON_MISSING_DEPS
    _AUTO_INSTALL_ENABLED = bool(args.auto_install)
    _SKIP_ON_MISSING_DEPS = bool(args.skip_on_missing_deps)

    hwpx = Path(args.input).expanduser().resolve()
    if not hwpx.exists():
        print(f"Input not found: {hwpx}", file=sys.stderr)
        return 2

    # P-033 SoR: 렌더링 의존성 사전 점검. 누락 + --skip-on-missing-deps 미지정 + --auto-install 미지정 → exit 4.
    # 오케스트레이터가 exit 4 감지 시 AskUserQuestion(설치/건너뛰기/중단) 발의 후 사용자 결정에 따라 재호출.
    if not _AUTO_INSTALL_ENABLED and not _SKIP_ON_MISSING_DEPS:
        # 핵심 의존성 사전 import 시도 (실제 렌더링에 진입하기 전에 누락 보고)
        for _imp, _pkg in (("rhwp", "rhwp-python"), ("fitz", "pymupdf"), ("PIL", "pillow")):
            ensure_package(_imp, _pkg)
        if _MISSING_DEPS:
            print(
                "[render_hwpx] P-033 SoR: 의존성 누락. 오케스트레이터는 AskUserQuestion 발의 필요.",
                file=sys.stderr,
            )
            print(
                "[render_hwpx] missing_packages=" + ",".join(_MISSING_DEPS),
                file=sys.stderr,
            )
            print(
                "[render_hwpx] resolution_options=install|skip|abort",
                file=sys.stderr,
            )
            return 4

    # P-013 (SCHEMA-016): --output-dir 우선 → --report-dir 다음 → 기존 fallback.
    if args.output_dir:
        output_dir = Path(args.output_dir).resolve()
    elif args.report_dir:
        output_dir = (Path(args.report_dir).expanduser().resolve() / "05_final" / "render_output").resolve()
    else:
        output_dir = (hwpx.parent / f"{hwpx.stem}_rendered").resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    pdf = output_dir / f"{hwpx.stem}.pdf"

    report = RenderReport(
        input=str(hwpx),
        output_dir=str(output_dir),
        started_at=datetime.now().isoformat(timespec="seconds"),
    )

    ok, msg = ensure_package("airun_hwp", "airun-hwp")
    report.add("ensure airun-hwp", ok, msg)

    ok, detail = convert_with_rhwp(hwpx, pdf, output_dir)
    report.add("render PDF/SVG with rhwp-python", ok, detail)

    if not pdf.exists() or pdf.stat().st_size == 0:
        libreoffice = find_libreoffice()
        if libreoffice:
            ok, detail = convert_with_airun(hwpx, pdf, "libreoffice", args.timeout)
            report.add("render PDF with LibreOffice", ok, detail)
        else:
            report.add("render PDF with LibreOffice", False, "LibreOffice/soffice was not found")

    if not pdf.exists() or pdf.stat().st_size == 0:
        ok, detail = convert_with_airun(hwpx, pdf, "weasyprint", args.timeout)
        report.add("render PDF with WeasyPrint", ok, detail)

    image_paths: list[Path] = []
    if pdf.exists() and pdf.stat().st_size > 0:
        image_paths, detail = render_pdf_to_images(pdf, output_dir, args.dpi)
        report.add("render PDF pages to PNG", bool(image_paths), detail)
        report.pdf_path = str(pdf)
        report.image_paths = [str(p) for p in image_paths]
    else:
        report.add("render PDF pages to PNG", False, "skipped because PDF was not created")

    report.validation = validate_pdf_and_images(pdf if pdf.exists() else None, image_paths)
    report.status = "passed" if report.validation.get("passed") else "failed"

    # HWPX-062 / P-015 SoR + HWPX-063 SoR: 모든 렌더러 실패 시 XML fallback 검수.
    # HWPX-063: PDF/이미지 미생성 시 status=partial 로 표기 + fallback 결과를 보고서에 저장.
    # 단락·표 수만 검증 가능. 시각 결함(글자 겹침·페이지 오버플로우)은 미검출 — 사용자
    # 한컴/PDF 뷰어 수동 확인 필요. failed 와 구분되어 호출자가 검수 진행 여부 결정 가능.
    if not pdf.exists() or pdf.stat().st_size == 0:
        fallback = xml_fallback_review(hwpx)
        report.add(
            "xml_fallback_review",
            fallback.get("status") == "xml_fallback",
            f"paragraphs={fallback.get('paragraphs')}, tables={fallback.get('tables')}, "
            f"empty_paragraphs={fallback.get('empty_paragraphs')}, "
            f"binary_refs={len(fallback.get('binary_refs', []))} -- {fallback.get('warning', '')}",
        )
        # HWPX-063 SoR: validation에 fallback 결과 첨부 + status=partial
        report.validation["xml_fallback"] = fallback
        if fallback.get("status") == "xml_fallback" and fallback.get("paragraphs", 0) > 0:
            # 본문 단락이 존재하면 partial (XML 검증만 통과) 로 표시.
            # 호출자(체커)는 partial을 "렌더링 미수행 — 사용자 수동 확인 필요"로 해석.
            report.status = "partial"

    if args.vision and image_paths and report.validation.get("passed"):
        # HWPX-100 / P-007 SoR: --vision-complex 명시 시 Claude opus-4-7 자동 선택.
        # 단 사용자가 --claude-vision-model 또는 환경변수로 명시 override한 경우엔 그 값 유지.
        _claude_model = args.claude_vision_model
        if args.vision_complex and not (os.environ.get("CLAUDE_VISION_MODEL") or os.environ.get("ANTHROPIC_VISION_MODEL")):
            # default가 그대로 sonnet-4-6 이면 복잡 모드로 opus-4-7로 격상
            if _claude_model == "claude-sonnet-4-6":
                _claude_model = "claude-opus-4-7"
        try:
            report.vision = vision_review(
                image_paths,
                args.vision_provider,
                args.vision_model,
                args.openai_vision_model,
                _claude_model,
                args.vision_max_images,
            )
        except Exception:
            report.vision = {"skipped": False, "error": traceback.format_exc()}
    elif args.vision:
        report.vision = {"skipped": True, "reason": "image rendering did not pass"}

    # v15+ HWPX-079: --vision-affects-status 명시 시 vision FAIL → status failed 강제
    if args.vision_affects_status and report.vision and not report.vision.get("skipped"):
        vision_text = json.dumps(report.vision, ensure_ascii=False).lower()
        # 명시적 fail 키워드 (각 vision provider 결과의 'overall'/'verdict' 필드 등)
        verdict = (report.vision.get("verdict") or report.vision.get("overall") or "").lower()
        if verdict in ("fail", "failed", "ng") or '"verdict":"fail"' in vision_text.replace(" ", ""):
            report.status = "failed"
            report.vision["status_override"] = "vision FAIL → status failed (HWPX-079)"

    report.finished_at = datetime.now().isoformat(timespec="seconds")

    json_path = output_dir / "render_report.json"
    md_path = output_dir / "render_report.md"
    json_path.write_text(json.dumps(report.as_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
    write_markdown_report(md_path, report)

    print(f"status={report.status}")
    print(f"report={md_path}")
    if report.pdf_path:
        print(f"pdf={report.pdf_path}")
    for image in report.image_paths:
        print(f"image={image}")
    # HWPX-063 SoR + P-033 SoR: 종료 코드 매핑.
    #   0 — passed (정상 렌더링)
    #   1 — failed (렌더링 시도 후 실패 — 환경 점검 필요)
    #   4 — partial (XML fallback) OR 의존성 누락 (P-033 — main 초입에서도 사용)
    if report.status == "passed":
        return 0
    if report.status == "partial":
        return 4
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
