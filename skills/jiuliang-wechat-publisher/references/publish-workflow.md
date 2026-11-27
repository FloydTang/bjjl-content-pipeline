# 半斤九两公众号发布工作流

## Article Package

Default location:

```text
<工作区>/品牌工作间/02_分发稿/公众号/<主题名>/
```

Required files:

```text
article_wechat.md
package.json
draft_sync_result.md
images/
```

最终成稿建议额外生成排版 HTML：

```text
article_wechat_排版_主题.html
```

当 `package.json.htmlPath` 存在时，固定出口发布链会先校验并同步这份 HTML；`article_wechat.md` 保留为事实稿、标题来源和 Markdown 回退稿。

`article_wechat.md` rules:

- Include exactly one `#` title.
- Keep final article body only; remove task briefs, title-option lists, and hidden prompts.
- Use short image slot lines:
  - `（配图建议：...）`
  - `（尾图：固定公众号尾部引流二维码）`
- The sync script strips the `#` title from body HTML because WeChat already has a title field.
- When `htmlPath` is present, the sync script reads the validated HTML body and uses `articlePath` for title compatibility and Markdown fallback.

## package.json

Minimal shape:

```json
{
  "itemId": "主题名",
  "channel": "wechat",
  "title": "公众号标题",
  "author": "半斤九两科技",
  "digest": "公众号摘要",
  "articlePath": "article_wechat.md",
  "htmlPath": "article_wechat_排版_石墨极简风(graphite-minimal).html",
  "coverAssetPath": "/abs/path/images/cover.png",
  "headerImagePath": "/abs/path/images/cover.png",
  "qrTailPath": "images/公众号尾部引流二维码.png",
  "bodyImagePaths": [
    "/abs/path/images/body_01.png",
    "/abs/path/images/body_02.png",
    "images/公众号尾部引流二维码.png"
  ]
}
```

After syncing, add or update:

```json
{
  "draftSync": {
    "status": "success",
    "checkedAt": "YYYY-MM-DD HH:MM:SS CST",
    "mediaId": "...",
    "verifiedCloudDraft": true,
    "verifiedTitle": "..."
  }
}
```

## Rich HTML Layout Standard

当前最终排版标准为 `jiuliang-rich-html-v1`，采用克制的编辑部式版式：

- AI、科技、专业观点和系统方法论优先使用 `石墨极简风`；深度强观点可用 `红白色系`；教程和工具清单可用 `摸鱼绿`；内刊手记和案例复盘可用 `橄榄手记`。
- 阅读骨架：定调图（默认候选） -> 原文开场与故事 -> 按观点／案例／动作配置图位 -> 结语 -> `END` -> 一个作者签名区 -> 官方二维码。主题标签、引言卡与三项看点不再固定叠加；教程确需导航时可按需使用。
- `##`／`###` 转为简洁章节与子标题，取消默认巨型水印编号；正文15px、行距1.8，按语义拆段，仅少量关键句强调。
- 核心结论使用左竖条金句，章节过渡可用居中金句，流程内容使用 `STEP 01` 标签，正文图片使用细线框自适应显示。
- 主色只用于少数锚点，正文以灰阶和留白承重；不把每段做成卡片，不使用四周虚线框或 PPT 式信息图。

HTML 平台安全要求：

- 只有一个最外层 `<section>`，不包含文档外壳。
- 样式全部内联；禁止 `<style>`、`<script>`、`<div>`、`class`、`id`、固定/绝对定位、浮动和网格布局。
- 中文文字节点全部放入 `<span leaf="">`，正文使用全角标点。
- 图片使用 `max-width:100%;height:auto;display:block;margin:0 auto`，不强制 `width:100%`。
- HTML 中的 `<img>` 数量必须与 `bodyImagePaths` 一致，发布脚本按出现顺序替换为微信素材 URL，最后一张为官方尾部二维码。

校验命令：

```bash
python3 scripts/validate_gzh_html.py "/abs/path/to/article_wechat_排版_主题.html"
```

必须达到 `0 ERROR / 0 WARNING` 才允许正式上传。没有 `htmlPath` 时，才回退到 Markdown 自动渲染。

## 阅读图位与素材

- 1封面＋2正文图为短稿起点；长文按关键概念、真实案例和操作结果增加，不固定配额。约300–500字检查一次视觉停顿，连续长文优先检查图位、拆段与引用。
- 正文开场可复用现有封面；若已在HTML内嵌，计入bodyImagePaths且headerImagePath设为null，禁止重复注入。
- 真实截图／实拍承接事实；生成插画承接思想。截图不强加卡通IP或16:9比例，不用ImageGen仿造已完成结果。按授权裁切源像素并保留原图、处理坐标和必要说明。
- 入口、待审核、定时排期、已发布必须按可见状态配图注；设计稿与合成验收图保留性质标识。文件名与UI按钮不能替代事实验收。
- 正式HTML不出现配图建议等制作提示；截图可有一句事实图注。手机验收必须检查开场图＋原文进入、关键概念图、截图可读性及单一尾码，不只看HTML合规。

## Image Discipline

Use `jiuliang-scenes` 的默认「九两·微缩实物讲解风」：人物保持卡通识别，实物有真实材质与柔和光影，随行业变化场景和主色；文字按需，不固定标签数量或手写字。

```text
卡通九两 + 有真实质感的主题物件 + 一个有意义的动作 + 一个核心观点 + 简洁文字与充足留白
```

Do not generate logos or QR codes. Use official assets:

- Tail QR: `images/公众号尾部引流二维码.png`
- Logo assets live under:
  `使用新设备的品牌素材目录`

## WeChat Sync

Default rule: WeChat Official Account API sync must use a configured fixed VPS出口. Do not create/upload drafts from a local dynamic network出口. Direct calls to `wechat_draft_sync.py` are for diagnosis only, not for normal publishing.

Environment file:

```text
~/.openclaw/workspace/.env.wechat
```

Expected variables:

```text
WX_APP_ID
WX_APP_SECRET
WX_TOKEN_CACHE_PATH
WECHAT_IP_WHITELIST_OK
WECHAT_IP_WHITELIST_BIND_VALUES
```

Standard preflight:

```bash
scripts/wechat_sync_via_fixed_vps.sh "/abs/path/to/article-package" --preflight-only
```

Create draft:

```bash
scripts/wechat_sync_via_fixed_vps.sh "/abs/path/to/article-package" --create-new
```

Update existing draft:

```bash
scripts/wechat_sync_via_fixed_vps.sh "/abs/path/to/article-package" --media-id "<existing media_id>"
```

The wrapper:

- Starts a temporary `ssh -D 127.0.0.1:9910` tunnel to the configured fixed VPS SSH endpoint.
- Runs `wechat_package_sync.py` through `proxychains4`.
- Sets `NO_PROXY=*` and injects a temporary `sitecustomize.py` so Python `urllib` does not read macOS / Shadowrocket system proxy settings or redirect traffic back to `127.0.0.1:1082`.
- Closes the local SOCKS tunnel after the sync finishes.

Diagnostic-only direct preflight, when debugging the environment:

```bash
set -a; source ~/.openclaw/workspace/.env.wechat; set +a
python3 "scripts/wechat_draft_sync.py" preflight-ip
```

## IP Whitelist Policy

Always run preflight before upload. If WeChat returns `errcode=40164 invalid ip`, stop immediately and report the rejected IP. Do not keep uploading images or retry blindly.

Stable long-term rule:

- The backend whitelist should include the fixed outbound IP.
- `~/.openclaw/workspace/.env.wechat` should record the fixed outbound IP in `WECHAT_IP_WHITELIST_BIND_VALUE(S)`.
- Do not keep adding temporary dynamic IPs returned by home/office/hotspot networks.
- If the fixed route fails, fix the fixed route or the backend whitelist. Do not bypass it with `--skip-ip-preflight` unless the user explicitly asks.
