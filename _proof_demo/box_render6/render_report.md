# HWPX Render Report

- Status: `passed`
- Input: `C:\Users\user\Desktop\개인사항\구글드라이브\250529 권익위\보고서 작성 실습\멀티에이전트_v15_codex\_proof_demo\box_test6.hwpx`
- PDF: `C:\Users\user\Desktop\개인사항\구글드라이브\250529 권익위\보고서 작성 실습\멀티에이전트_v15_codex\_proof_demo\box_render6\box_test6.pdf`
- Images: 1

## Attempts
- PASS `ensure airun-hwp`: import ok: airun_hwp
- PASS `render PDF/SVG with rhwp-python`: rhwp-python rendered PDF/SVG: pages=1, pdf_size=40342, svg_count=1
- PASS `render PDF pages to PNG`: rendered 1 page images

## Validation
```json
{
  "pdf_exists": true,
  "pdf_size": 40342,
  "pdf_page_count": 1,
  "image_count": 1,
  "images": [
    {
      "path": "C:\\Users\\user\\Desktop\\개인사항\\구글드라이브\\250529 권익위\\보고서 작성 실습\\멀티에이전트_v15_codex\\_proof_demo\\box_render6\\pages\\page_0001.png",
      "exists": true,
      "width": 1764,
      "height": 2495,
      "mean": 252.34381075075322,
      "stddev": 23.438058035193308,
      "nonblank": true
    }
  ],
  "nonblank_images": 1,
  "passed": true,
  "pdf_magic_ok": true
}
```