#!/usr/bin/env python3
"""
批量网页转 PDF 工具（含爬虫）
支持：1) 手动输入 URL 列表  2) 从 ctext.org 等目录页爬取链接后批量转 PDF
"""

import argparse
import asyncio
import re
from pathlib import Path
from urllib.parse import urlparse

from playwright.async_api import async_playwright, Page


# ============ 配置 ============
DEFAULT_OUTPUT_DIR = "output_pdfs"
PAGE_LOAD_WAIT = "domcontentloaded"  # 改用 domcontentloaded，避免 networkidle 超时
EXTRA_WAIT_MS = 2000         # 额外等待渲染的时间（毫秒）
MAX_RETRIES = 2
REQUEST_DELAY = 1.0          # 请求间隔（秒），避免过快


def sanitize_filename(url: str, max_len: int = 80) -> str:
    """将 URL 转换为合法的文件名"""
    name = re.sub(r"https?://", "", url)
    name = re.sub(r"[^\w\s\-\.]", "_", name).strip().lower()
    name = re.sub(r"_+", "_", name)  # 合并多余下划线
    return name[:max_len].rstrip("_")


async def extract_links_from_ctext(page: Page, base_url: str) -> list[str]:
    """
    从 ctext.org 目录页提取章节链接（简体 zhs 版本）
    链接格式: https://ctext.org/书名/章节/zhs 或 /书名/shiji/章节/zhs
    """
    links = await page.evaluate(
        """
        () => {
            const anchors = document.querySelectorAll('a[href*="/zhs"]');
            const seen = new Set();
            const result = [];
            for (const a of anchors) {
                let href = a.href;
                if (!href || seen.has(href)) continue;
                // 排除：搜索、讨论、图书馆、账户、帮助等非内容页
                if (href.includes('search') || href.includes('discuss') ||
                    href.includes('library') || href.includes('account') ||
                    href.includes('help') || href.includes('resource') ||
                    href.includes('faq') || href.includes('instructions') ||
                    href.includes('dictionary') || href.includes('text.pl'))
                    continue;
                // 只要以 /zhs 结尾的内容页
                if (href.endsWith('/zhs') || href.split('?')[0].endsWith('/zhs')) {
                    seen.add(href);
                    result.push(href.split('?')[0]);
                }
            }
            return result;
        }
        """
    )
    # 去重并按 base 过滤（只保留同书下的章节）
    base_domain = urlparse(base_url).netloc
    base_path = urlparse(base_url).path.strip("/")  # 如 shiji/zhs 或 shiji
    path_prefix = base_path.split("/")[0] if base_path else ""  # 如 shiji
    result = []
    seen = set()
    for href in links:
        if href in seen:
            continue
        parsed = urlparse(href)
        if parsed.netloc != base_domain:
            continue
        path = parsed.path.strip("/")
        # 只保留与种子同书的链接（path 以书名开头，如 shiji）
        if path_prefix and not (path == path_prefix or path.startswith(path_prefix + "/")):
            continue
        seen.add(href)
        result.append(href)
    return result


async def extract_links_generic(page: Page, url_filter: str | None) -> list[str]:
    """通用链接提取：获取页面中所有以 http 开头的链接"""
    links = await page.evaluate(
        """
        (filter) => {
            const anchors = document.querySelectorAll('a[href^="http"]');
            const result = [];
            const seen = new Set();
            for (const a of anchors) {
                const href = a.href.split('?')[0];
                if (seen.has(href)) continue;
                if (!filter || href.includes(filter)) {
                    seen.add(href);
                    result.push(href);
                }
            }
            return result;
        }
        """,
        url_filter or "",
    )
    return links


async def crawl_urls(
    browser,
    seed_url: str,
    *,
    ctext_mode: bool = True,
    url_filter: str | None = None,
    max_pages: int = 500,
    timeout_ms: int = 30000,
) -> list[str]:
    """
    从种子 URL 爬取链接
    - ctext_mode: 针对 ctext.org 的提取逻辑
    - url_filter: 通用模式下只保留包含该字符串的链接
    - max_pages: 最多爬取链接数量
    """
    page = await browser.new_page()
    urls = []
    try:
        await page.goto(seed_url, wait_until=PAGE_LOAD_WAIT, timeout=timeout_ms)
        await page.wait_for_timeout(EXTRA_WAIT_MS)
        if ctext_mode and "ctext.org" in seed_url:
            urls = await extract_links_from_ctext(page, seed_url)
        else:
            urls = await extract_links_generic(page, url_filter)
        urls = urls[:max_pages]
    except Exception as e:
        print(f"[!] 爬取失败 ({seed_url}): {e}")
    finally:
        await page.close()
    return urls


async def save_url_as_pdf(
    browser,
    url: str,
    index: int,
    output_dir: Path,
    *,
    retries: int = MAX_RETRIES,
    timeout_ms: int = 30000,
) -> bool:
    """将单个 URL 转为 PDF 并保存到 output_dir"""
    page = await browser.new_page()
    base_name = sanitize_filename(url)
    filename = output_dir / f"{index:04d}_{base_name}.pdf"

    try:
        for attempt in range(retries + 1):
            try:
                print(f"[*] 正在处理 ({index}): {url}" + (f" (重试 {attempt})" if attempt else ""))
                # 使用 domcontentloaded 避免 networkidle 超时（ctext 等站点常有持续请求）
                await page.goto(url, wait_until=PAGE_LOAD_WAIT, timeout=timeout_ms)
                await page.wait_for_timeout(EXTRA_WAIT_MS)
                await page.emulate_media(media="print")
                await page.pdf(
                    path=str(filename),
                    format="A4",
                    print_background=True,
                    margin={"top": "1cm", "right": "1cm", "bottom": "1cm", "left": "1cm"},
                )
                print(f"[+] 成功保存: {filename.name}")
                return True
            except Exception as e:
                print(f"[!] 失败 ({url}): {e}")
                if attempt < retries:
                    await asyncio.sleep(REQUEST_DELAY * 2)
        return False
    finally:
        await page.close()


async def main():
    parser = argparse.ArgumentParser(
        description="批量网页转 PDF（支持爬虫）",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
  # 从 ctext 史记目录页爬取所有章节并转 PDF
  python web2pdf.py.py -c https://ctext.org/shiji/zhs -o shiji_pdfs

  # 手动传入 URL 文件
  python web2pdf.py.py -f urls.txt -o my_pdfs

  # 交互式输入 URL（每行一个，输入 ok 结束）
  python web2pdf.py.py -o output
        """,
    )
    parser.add_argument("-c", "--crawl", metavar="URL", help="爬虫模式：从该 URL 爬取链接后再转 PDF")
    parser.add_argument(
        "-f",
        "--file",
        metavar="FILE",
        help="从文件中读取 URL 列表（每行一个）",
    )
    parser.add_argument(
        "-o",
        "--output",
        default=DEFAULT_OUTPUT_DIR,
        metavar="DIR",
        help=f"PDF 输出目录（默认: {DEFAULT_OUTPUT_DIR}）",
    )
    parser.add_argument(
        "--no-ctext",
        action="store_true",
        help="爬虫时使用通用链接提取（非 ctext 专用）",
    )
    parser.add_argument(
        "--filter",
        metavar="STR",
        help="通用爬虫模式下，只保留 URL 中包含该字符串的链接",
    )
    parser.add_argument(
        "--max",
        type=int,
        default=500,
        metavar="N",
        help="爬虫最多抓取链接数（默认 500）",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=30,
        metavar="SEC",
        help="页面加载超时秒数（默认 30）",
    )
    args = parser.parse_args()

    output_dir = Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)
    print(f"[*] 输出目录: {output_dir.absolute()}\n")

    urls: list[str] = []

    if args.crawl:
        print("=== 爬虫模式 ===\n")
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            urls = await crawl_urls(
                browser,
                args.crawl,
                ctext_mode=not args.no_ctext,
                url_filter=args.filter,
                max_pages=args.max,
                timeout_ms=args.timeout * 1000,
            )
            await browser.close()
        if not urls:
            print("未获取到任何链接，退出。")
            return
        print(f"\n爬取到 {len(urls)} 个链接，开始转 PDF...\n")

    elif args.file:
        if not Path(args.file).exists():
            print(f"文件不存在: {args.file}")
            return
        with open(args.file, "r", encoding="utf-8") as f:
            urls = [line.strip() for line in f if line.strip().startswith("http")]
        print(f"从文件读取 {len(urls)} 个 URL\n")

    else:
        print("=== 批量网页转 PDF 工具 ===\n")
        print("请输入 URL 地址（每行一个）。输入完成后输入 ok 结束：\n")
        urls = []
        while True:
            line = input().strip()
            if line.lower() == "ok":
                break
            if line.startswith("http"):
                urls.append(line)
        print()

    if not urls:
        print("未检测到有效的 URL。")
        return

    print(f"共 {len(urls)} 个链接，准备开始转换...\n")

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        success = 0
        for i, url in enumerate(urls, 1):
            if await save_url_as_pdf(browser, url, i, output_dir, timeout_ms=args.timeout * 1000):
                success += 1
            await asyncio.sleep(REQUEST_DELAY)
        await browser.close()

    print(f"\n完成。成功 {success}/{len(urls)}，文件保存在: {output_dir.absolute()}")


if __name__ == "__main__":
    asyncio.run(main())
