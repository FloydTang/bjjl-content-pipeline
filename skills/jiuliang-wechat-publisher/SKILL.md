---
name: jiuliang-wechat-publisher
description: End-to-end 半斤九两微信公众号文章发布 workflow. Use when Codex needs to plan, draft, review, illustrate, package, format, or sync a 半斤九两 / 汤九两 Chinese公众号文章 to the WeChat Official Account draft box, including DeepSeek/92code drafting handoff, jiuliang-scenes image planning, ImageGen asset handling, article_wechat.md/package.json creation, QR/logo asset discipline, WeChat HTML rendering, IP whitelist preflight, create-draft/update-draft, and draft_sync_result.md writeback.
---

# 九两公众号发布链路

## Core Contract

Turn a topic or rough source into a ready WeChat draft package:

```text
事实依据 -> 公众号正文 -> 排版主题与 HTML -> jiuliang-scenes 图位 -> images/ 正式图
-> article_wechat.md + 可选 htmlPath + package.json -> preflight-ip -> 微信草稿箱
-> draft_sync_result.md + package.json.draftSync
```

Do not treat this as a generic article-writing skill. This is for 半斤九两公众号 content with brand assets, image slots, package conventions, and WeChat draft sync.

Hard rule for WeChat API sync: do not upload from a dynamic local network出口. Use the configured fixed VPS route via `scripts/wechat_sync_via_fixed_vps.sh`. Direct local preflight is allowed only for diagnosis; official material upload and draft create/update should go through the fixed route unless the user explicitly asks for manual web-backend publishing.

## Required Companions

- Use [`jiuliang-scenes`](https://github.com/FloydTang/jiuliang-scenes) for 公众号头图/正文图 planning or generation. Load its current planning rules and examples before drafting image suggestions. Default to 九两·微缩实物讲解风: tactile realistic objects, dimensional cartoon Jiuliang, one explanatory action, soft light and whitespace; adapt materials and scenes to the industry.
- Use official logo and QR assets only; never ask ImageGen to redraw logos or QR codes.
- Use the local WeChat sync script:
  `scripts/wechat_draft_sync.py`
- For polished final layouts, use the `jiuliang-rich-html-v1` contract in `references/publish-workflow.md` and validate with `scripts/validate_gzh_html.py` before upload.
- For actual API draft sync, wrap the package helper with the fixed VPS route:
  `scripts/wechat_sync_via_fixed_vps.sh "/abs/path/to/article-package" --create-new`
- Read `references/publish-workflow.md` before packaging or syncing.

## Workflow

### 1. Establish Source Truth

Read the user-provided source files, prior public articles, article package files, or bluebook/materials. Keep the article grounded in those facts.

If the user asks for DeepSeek/92code drafting, prepare a tight task brief and use the available 92code/DeepSeek entry when exposed. If no callable entry is available, say so and either prepare the prompt package or draft directly only with user approval.

### 2. Draft and Review

Keep the writing natural and article-like, not fragmented slogan blocks. For 汤九两/半斤九两 voice:

- Prefer calm, diary-like paragraphs.
- Put benefits/领取方式 early when the user asks.
- Avoid overpromising: no “用了就出单”, no fake official claims, no invented numbers.
- Keep CTA concrete: comment keyword, contact assistant, homepage contact, or PDF领取, only when user provided that route.

### 排版标准：先选主题，再装配稳定版式

公众号文章不再默认使用简单的 Markdown 自动渲染。完成正文审核后，先判断文章类型，再选择一套固定主题和组件配方：

- AI 产品、科技评论、专业观点、系统方法论：默认使用 `石墨极简风`。
- 深度分析、强观点、力量感话题：可使用 `红白色系`。
- 教程、操作指南、清单、工具盘点：可使用 `摸鱼绿`。
- 内刊手记、深度评测、案例复盘：可使用 `橄榄手记`。

当前 AI + 外贸内容默认优先 `石墨极简风`。它的版式原则是：

- 开场按文章叙事选择，默认一张定调图后直接接原文开场，不叠加主题标签、引言卡和三项预告。已有封面可作为开场图候选；正文不重复公众号原生标题。
- 本文看点仅在教程或需要导航的长稿中按需使用，不是每篇固定模块。
- 章节标题简洁，取消默认大号水印编号；小标题承接观点和动作，不制造空白首屏。
- 正文15px、行距1.8；按语义拆长段，只强调少量承重句，不强制每段下划线。
- 观点承重：核心金句使用左竖条引用或居中金句；流程内容使用 `STEP 01` 等步骤标签。
- 图片容器：正文图片使用细线框、居中、自适应，不强制拉伸；不把文章内容塞进图片。
- 收尾结构：只保留一个 `END`、一个作者签名区和一个官方二维码区。

版式要克制，避免每段都做卡片、避免彩色标题泛滥、避免四周虚线框和 PPT 式信息图。正文的可读性优先于装饰数量。

### `jiuliang-rich-html-v1` 产物要求

需要最终排版时，在文章包内额外生成一个纯正文 HTML 文件，并在 `package.json` 写入 `htmlPath`。`article_wechat.md` 仍然保留，作为事实稿、回退稿和标题来源；存在 `htmlPath` 时，发布脚本优先同步 HTML。

HTML 必须满足：

- 只有一个最外层 `<section>`，不包含 `<!DOCTYPE>`、`<html>`、`<head>`、`<body>`。
- 样式全部内联；禁止 `<style>`、`<script>`、`<div>`、`class`、`id`、`position:fixed/absolute/sticky`、`float`、`display:grid`。
- 中文文字节点全部放在 `<span leaf="">` 内，中文正文使用全角标点。
- 图片使用 `<img style="max-width:100%;height:auto;display:block;margin:0 auto;">`，不使用 `width:100%` 强制拉伸。
- HTML 中的图片数量必须和 `bodyImagePaths` 数量一致，发布脚本按出现顺序替换为微信素材 URL；最后一张仍为官方尾部二维码。
- 不在 HTML 内生成或嵌入 SVG、脚本制图、Logo 或二维码。Logo 和二维码只使用官方素材，正文视觉仍使用 ImageGen 位图。

生成完成后必须运行：

```bash
python3 scripts/validate_gzh_html.py "/abs/path/to/article_wechat_排版_主题.html"
```

必须达到 `0 ERROR / 0 WARNING` 才允许同步。没有 `htmlPath` 时，才回退到原有 Markdown 渲染链路。

### 3. Plan Images

For each image slot, produce a short `（配图建议：...）` line in the article body. The sync script replaces these lines with images by order.

Default image set:

- `images/cover.png`: header/cover image, often 2:1.
- `images/body_01.png`, `images/body_02.png`:正文图 in article order.
- Tail QR: `images/公众号尾部引流二维码.png`

1 cover + 2 body images is a starting point for short articles, not a quota for long articles. Map visual slots to ideas, cases, and actions. For a 2,500–4,000-character article, review roughly 6–8 useful visuals (including the opening image, excluding the tail QR), adjusted to the actual material. Around 300–500 characters is a prompt to check reading rhythm; never fill a quota with decorative images.

Use real photos, recordings, and screenshots for real cases and system behavior; use Jiuliang scenes to explain abstract ideas. Real screenshots do not need a cartoon overlay or a forced 16:9 ratio. Preserve dates, statuses, failures, and design/synthetic labels. Crop/redact from source pixels when authorized, never regenerate a fake system result. An entry screen is not a completed answer; a schedule is not a published post; a design mockup is not a deployed product.

If the opening image is embedded in rich HTML, include it once in bodyImagePaths and set headerImagePath to null to avoid duplicate injection. Keep image descriptions in Markdown only; render short factual captions for screenshots, not production prompts. Before upload, inspect the first screen and key concept/screenshot sections at phone width in addition to HTML validation.

### 4. Package

Create or update:

- `article_wechat.md`: final publish text only, with one `#` title and short image placeholder lines.
- `package.json`: paths for Markdown article, optional rich HTML, cover, header image, body images, digest, author, and `draftSync`.
- `images/`: only final chosen assets, not prompt drafts.
- `draft_sync_result.md`: after syncing.

Use the package schema in `references/publish-workflow.md`.

### 5. Sync Safely

Before any upload, run WeChat IP preflight through the fixed VPS route:

```bash
scripts/wechat_sync_via_fixed_vps.sh "/abs/path/to/article-package" --preflight-only
```

`create-draft` and `update-draft` already run the same preflight by default. Do not use `--skip-ip-preflight` unless the user explicitly asks.

If a complete `package.json` exists, create a new draft through the fixed route. When `htmlPath` exists, the helper validates and uploads the pre-rendered HTML body; otherwise it renders `articlePath` Markdown:

```bash
scripts/wechat_sync_via_fixed_vps.sh "/abs/path/to/article-package" --create-new
```

To update an existing draft, omit `--create-new` or pass the existing media id through the helper options:

```bash
scripts/wechat_sync_via_fixed_vps.sh "/abs/path/to/article-package" --media-id "<existing media_id>"
```

The wrapper opens a temporary SSH SOCKS tunnel to `WECHAT_FIXED_VPS_HOST`, clears macOS/Shadowrocket proxy interference with `NO_PROXY=*` plus a temporary `sitecustomize.py` that disables Python `urllib` system proxy lookup, runs `wechat_package_sync.py`, verifies the cloud draft when possible, writes back package sync status, and closes the tunnel.

If WeChat still returns `errcode=40164 invalid ip`, stop. Do not keep adding temporary home/office/hotspot IPs to the backend whitelist. Fix the fixed route or confirm the fixed VPS IP is present in the Official Account backend whitelist.

### 6. Report

Final response should include:

- Whether the draft was created or updated.
- `media_id`.
- The package files changed.
- Any remaining manual review needs.

If blocked by IP whitelist, report the `invalid ip` from WeChat and confirm no assets were uploaded after preflight failure.
