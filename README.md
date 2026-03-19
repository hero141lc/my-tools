# Web2PDF 批量网页转 PDF 工具（含爬虫）

基于 Python 和 Playwright，支持：1) 手动输入 URL 列表  2) 从 ctext.org 等目录页爬取链接后批量转 PDF。所有 PDF 保存到指定目录。

## 环境要求
- Python 3.8+
- Windows / macOS / Linux

## 安装步骤

### 1. 安装 Python 依赖
```bash
pip install -r requirements.txt
```

### 2. 安装浏览器内核
```bash
python -m playwright install chromium
```

## 使用说明

### 方式一：爬虫模式（从目录页自动爬取链接）
从 ctext.org 史记等目录页爬取所有章节链接并转为 PDF：

```bash
python web2pdf.py.py -c https://ctext.org/shiji/zhs -o shiji_pdfs
```

- `-c URL`：爬虫种子 URL
- `-o DIR`：PDF 输出目录（默认 `output_pdfs`）
- `--max N`：最多爬取链接数（默认 500）
- `--timeout N`：页面加载超时秒数（默认 30）

### 方式二：从文件读取 URL
```bash
python web2pdf.py.py -f urls.txt -o my_pdfs
```

### 方式三：交互式输入 URL
```bash
python web2pdf.py.py -o output
# 然后输入 URL（每行一个），输入完成后输入 ok 结束
```

### 其他参数
- `--no-ctext`：爬虫使用通用链接提取（非 ctext 专用）
- `--filter STR`：通用模式下，只保留 URL 包含该字符串的链接

## 常见问题

### 报错：Timeout 60000ms exceeded / networkidle
已修复。脚本改为使用 `domcontentloaded`，避免 ctext.org 等站点因持续网络请求导致超时。

### 报错：无法将“playwright”项识别为...
使用 `python -m playwright install chromium` 代替 `playwright install`。

### 网页图片加载不全
可适当增加 `--timeout`，或在脚本中调大 `EXTRA_WAIT_MS` 以延长渲染等待时间。
