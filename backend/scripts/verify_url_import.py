"""URL 导入链接提取回归（BUG-BASE-03）：arXiv abs 页面等无 .pdf 后缀的下载链接。

修复点：app/core/url_guard.py 的 HTML 链接提取不再要求链接以 .pdf 结尾，
改为按 citation_pdf_url meta → .pdf 链接 → /pdf/<id> 路径的顺序取候选，
每个候选仍走 SSRF 校验与内容类型白名单。

用法（在 backend 目录执行）：
    .venv\\Scripts\\python.exe scripts\\verify_url_import.py          # 离线 fixture 用例，不联网
    .venv\\Scripts\\python.exe scripts\\verify_url_import.py --live   # 额外抓一次真实 arXiv 页面

--live 需要外网；DSH 终端会往 NO_PROXY 里注入 [::1]，httpx 0.29 建 Client 会抛
InvalidURL。脚本会在自身进程内把 NO_PROXY 清理成 localhost,127.0.0.1,::1（不改
系统环境/项目配置），所以 --live 可以直接运行。
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

# DSH 终端会往 NO_PROXY 注入 [::1]，httpx 0.29 建 Client 会抛 InvalidURL。
# 只清理本进程环境（不改系统/项目配置），保证 --live 能跑。
_proxy = os.environ.get("NO_PROXY") or os.environ.get("no_proxy") or ""
if "[::1]" in _proxy:
    os.environ["NO_PROXY"] = "localhost,127.0.0.1,::1"
    os.environ["no_proxy"] = "localhost,127.0.0.1,::1"

from app.core.errors import AppError  # noqa: E402
from app.core.url_guard import (  # noqa: E402
    UrlFetchError, _download_direct, extract_pdf_candidates, fetch_url, validate_url,
)

ARXIV_ABS_HTML = """<!doctype html>
<html><head>
  <meta name="citation_title" content="Attention Is All You Need" />
  <meta name="citation_pdf_url" content="https://arxiv.org/pdf/1706.03762" />
</head><body>
  <a class="mobile-submission-download" href="/pdf/1706.03762v7">PDF</a>
  <a href="/pdf/1706.03762v7" class="abs-button download-pdf">PDF</a>
</body></html>
"""

PDF_HREF_HTML = """<html><body>
  <a href="/files/paper.pdf#page=2">paper</a>
  <a href="/download/other.PDF?token=1">other</a>
</body></html>
"""

NO_LINK_HTML = "<html><body><h1>No document here</h1></body></html>"

MANY_LINKS_HTML = "<html><body>" + "".join(
    f'<a href="/files/p{index}.pdf">p{index}</a>' for index in range(10)
) + "</body></html>"


class Checker:
    def __init__(self) -> None:
        self.passed = 0
        self.failures: list[str] = []

    def check(self, name: str, cond: bool, detail: str = "") -> None:
        if cond:
            self.passed += 1
            print(f"  PASS  {name}")
        else:
            self.failures.append(name)
            print(f"  FAIL  {name}" + (f"  {detail}" if detail else ""))


def offline_checks(check: Checker) -> None:
    print("[1] arXiv abs 页面（citation_pdf_url 无 .pdf 后缀）")
    candidates = extract_pdf_candidates(
        ARXIV_ABS_HTML, base_url="https://arxiv.org/abs/1706.03762v7"
    )
    print("      候选：", candidates)
    check.check("meta citation_pdf_url 被提取且排第一",
                candidates[:1] == ["https://arxiv.org/pdf/1706.03762"])
    check.check("/pdf/<id> 路径链接被提取",
                "https://arxiv.org/pdf/1706.03762v7" in candidates)
    check.check("重复链接已去重",
                candidates.count("https://arxiv.org/pdf/1706.03762v7") == 1)

    print("[2] 传统 .pdf 链接（含查询串/大写后缀）")
    candidates = extract_pdf_candidates(
        PDF_HREF_HTML, base_url="https://example.org/abs/1"
    )
    check.check(".pdf#page=2 链接被提取",
                "https://example.org/files/paper.pdf#page=2" in candidates)
    check.check(".PDF?token=1 链接被提取",
                "https://example.org/download/other.PDF?token=1" in candidates)

    print("[3] 无链接页面与候选数量上限")
    check.check("无 PDF 链接返回空列表",
                extract_pdf_candidates(NO_LINK_HTML, base_url="https://example.org/") == [])
    many = extract_pdf_candidates(MANY_LINKS_HTML, base_url="https://example.org/")
    check.check("候选数量不超过 5 个", len(many) == 5, f"count={len(many)}")

    print("[4] SSRF 防护不受影响")
    try:
        _download_direct("http://127.0.0.1/private.pdf")
        denied = False
        code = None
    except UrlFetchError as exc:
        denied = True
        code = exc.code
    check.check("候选链接指向回环地址时被拒绝", denied and code == "URL_ACCESS_DENIED",
                f"code={code}")

    try:
        validate_url("http://192.168.1.10/paper.pdf")
        rejected = False
        status = None
    except AppError as exc:
        rejected = True
        status = exc.status_code
    check.check("同步预检拒绝私网 URL（400）", rejected and status == 400,
                f"status={status}")


def live_checks(check: Checker) -> None:
    print("[5] 真实 arXiv abs 页面（联网）")
    try:
        data, content_type, final_url = fetch_url(
            "https://arxiv.org/abs/1706.03762v7"
        )
    except UrlFetchError as exc:
        check.check("真实 arXiv abs 页面抓取成功", False, f"{exc.code}: {exc.message}")
        return
    check.check("下载内容以 %PDF- 开头", data[:5] == b"%PDF-",
                f"type={content_type} head={data[:16]!r}")
    check.check("最终 URL 指向 PDF 资源",
                "/pdf/" in final_url or final_url.endswith(".pdf"), final_url)

    print("[6] 真实无文档页面（联网，失败路径）")
    try:
        fetch_url("https://example.com/")
        raised = False
        code = None
    except UrlFetchError as exc:
        raised = True
        code = exc.code
    check.check("无 PDF 链接的页面返回 URL_FETCH_FAILED",
                raised and code == "URL_FETCH_FAILED", f"code={code}")


def main() -> int:
    live = "--live" in sys.argv
    check = Checker()
    if live:
        proxy = (os.environ.get("NO_PROXY") or os.environ.get("no_proxy") or "")
        if "[::1]" in proxy:
            print("NO_PROXY 含 [::1]，httpx 会建连失败。请先执行："
                  "$env:NO_PROXY='localhost,127.0.0.1,::1'")
            return 2
    offline_checks(check)
    if live:
        live_checks(check)
    else:
        print("[5]/[6] 已跳过真实网络用例（加 --live 运行）")

    print(f"\n结果：通过 {check.passed} 项，失败 {len(check.failures)} 项")
    if check.failures:
        print("失败项：" + "；".join(check.failures))
        return 1
    print("全部通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
