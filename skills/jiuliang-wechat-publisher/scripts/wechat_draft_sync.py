#!/usr/bin/env python3
"""
Minimal WeChat Official Account draft sync tool.

Purpose:
- read a local Markdown article or a pre-rendered WeChat HTML body
- convert Markdown into basic WeChat-friendly HTML when no pre-rendered body is provided
- upload a cover image for `thumb_media_id`
- optionally upload a header image for the article body
- create a draft in the WeChat draft box

Environment variables:
- WX_APP_ID
- WX_APP_SECRET
- WX_TOKEN_CACHE_PATH (optional)
- WECHAT_IP_WHITELIST_BIND_VALUE / WECHAT_IP_WHITELIST_BIND_VALUES (optional)

Usage example:
python3 wechat_draft_sync.py create-draft \
  --markdown "/abs/path/article.md" \
  --cover "/abs/path/cover.svg" \
  --header-image "/abs/path/cover.svg" \
  --author "半斤九两科技" \
  --digest "外贸企业真正该补的不是工具，而是工作流。"
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import mimetypes
import os
import re
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Iterable


TOKEN_URL = "https://api.weixin.qq.com/cgi-bin/token"
GET_CALLBACK_IP_URL = "https://api.weixin.qq.com/cgi-bin/getcallbackip"
ADD_DRAFT_URL = "https://api.weixin.qq.com/cgi-bin/draft/add"
UPDATE_DRAFT_URL = "https://api.weixin.qq.com/cgi-bin/draft/update"
UPLOAD_MATERIAL_URL = "https://api.weixin.qq.com/cgi-bin/material/add_material"
UPLOAD_ARTICLE_IMAGE_URL = "https://api.weixin.qq.com/cgi-bin/media/uploadimg"
SCRIPT_DIR = Path(__file__).resolve().parent
HTTP_TIMEOUT_SECONDS = float(os.getenv("WECHAT_HTTP_TIMEOUT_SECONDS", "120"))
DEFAULT_CTA_TEMPLATE_PATH = SCRIPT_DIR / "公众号文末CTA模板.md"
DEFAULT_EXCLUDED_HEADINGS = {
    "发布标题备选",
    "标题备选",
    "备选标题",
}


def eprint(*parts: object) -> None:
    print(*parts, file=sys.stderr)


def require_env(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise SystemExit(f"Missing environment variable: {name}")
    return value


def safe_url_for_log(url: str) -> str:
    parsed = urllib.parse.urlsplit(url)
    query = urllib.parse.parse_qsl(parsed.query, keep_blank_values=True)
    redacted = [
        (key, "***" if key.lower() in {"secret", "access_token"} else value)
        for key, value in query
    ]
    return urllib.parse.urlunsplit(
        (
            parsed.scheme,
            parsed.netloc,
            parsed.path,
            urllib.parse.urlencode(redacted),
            parsed.fragment,
        )
    )


def token_cache_path() -> Path:
    raw = os.getenv("WX_TOKEN_CACHE_PATH", "").strip()
    if raw:
        return Path(raw).expanduser()
    return Path(tempfile.gettempdir()) / "wechat_official_account_token.json"


def http_json(
    url: str,
    method: str = "GET",
    data: bytes | None = None,
    headers: dict[str, str] | None = None,
    allow_api_error: bool = False,
) -> dict:
    req = urllib.request.Request(url=url, method=method, data=data, headers=headers or {})
    safe_url = safe_url_for_log(url)
    try:
        with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT_SECONDS) as resp:
            body = resp.read()
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise SystemExit(f"HTTP {exc.code} for {safe_url}\n{detail}") from exc
    except urllib.error.URLError as exc:
        raise SystemExit(f"Network error for {safe_url}: {exc}") from exc

    try:
        payload = json.loads(body.decode("utf-8"))
    except json.JSONDecodeError as exc:
        raise SystemExit(f"Invalid JSON response from {safe_url}\n{body[:500]!r}") from exc

    if payload.get("errcode", 0) not in (0, None) and not allow_api_error:
        raise SystemExit(f"WeChat API error for {safe_url}: {json.dumps(payload, ensure_ascii=False)}")
    return payload


def load_cached_token() -> str | None:
    path = token_cache_path()
    if not path.exists():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    expires_at = payload.get("expires_at", 0)
    if time.time() >= expires_at:
        return None
    return payload.get("access_token")


def save_cached_token(access_token: str, expires_in: int) -> None:
    path = token_cache_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "access_token": access_token,
        "expires_at": int(time.time()) + max(300, expires_in - 300),
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def request_new_access_token(allow_api_error: bool = False) -> dict:
    params = urllib.parse.urlencode(
        {
            "grant_type": "client_credential",
            "appid": require_env("WX_APP_ID"),
            "secret": require_env("WX_APP_SECRET"),
        }
    )
    return http_json(f"{TOKEN_URL}?{params}", allow_api_error=allow_api_error)


def get_access_token() -> str:
    cached = load_cached_token()
    if cached:
        return cached

    payload = request_new_access_token()
    access_token = payload["access_token"]
    save_cached_token(access_token, int(payload.get("expires_in", 7200)))
    return access_token


def known_wechat_whitelist_ips() -> set[str]:
    values: list[str] = []
    for env_name in ("WECHAT_IP_WHITELIST_BIND_VALUE", "WECHAT_IP_WHITELIST_BIND_VALUES"):
        raw = os.getenv(env_name, "").strip()
        if raw:
            values.extend(part for part in re.split(r"[,;\s]+", raw) if part)
    return set(values)


def extract_invalid_ip(payload: dict) -> str | None:
    errmsg = str(payload.get("errmsg", ""))
    match = re.search(r"invalid ip\s+([0-9.]+)", errmsg)
    return match.group(1) if match else None


def is_token_expired_or_invalid(payload: dict) -> bool:
    return int(payload.get("errcode", 0) or 0) in {40001, 40014, 41001, 42001}


def format_ip_preflight_error(payload: dict) -> str:
    invalid_ip = extract_invalid_ip(payload)
    known_ips = known_wechat_whitelist_ips()
    details = json.dumps(payload, ensure_ascii=False)
    if not invalid_ip:
        return f"WeChat IP preflight failed: {details}"

    if invalid_ip in known_ips:
        hint = (
            f"WeChat saw outbound IP {invalid_ip}, and it is recorded in "
            "WECHAT_IP_WHITELIST_BIND_VALUES. If the API still rejects it, "
            "check whether the Official Account backend has finished syncing the whitelist."
        )
    else:
        known = ", ".join(sorted(known_ips)) if known_ips else "(none recorded)"
        hint = (
            f"WeChat saw outbound IP {invalid_ip}, but this IP is not recorded in "
            f"WECHAT_IP_WHITELIST_BIND_VALUES. Recorded whitelist: {known}."
        )
    return f"WeChat IP preflight failed before uploading images. {hint}\nRaw response: {details}"


def validate_access_token_ip(access_token: str) -> dict:
    params = urllib.parse.urlencode({"access_token": access_token})
    return http_json(f"{GET_CALLBACK_IP_URL}?{params}", allow_api_error=True)


def preflight_wechat_api_access() -> tuple[str, dict]:
    """Return a usable access token after a lightweight whitelist/API check."""
    cached = load_cached_token()
    if cached:
        payload = validate_access_token_ip(cached)
        if payload.get("errcode", 0) in (0, None):
            return cached, payload
        if not is_token_expired_or_invalid(payload):
            raise SystemExit(format_ip_preflight_error(payload))

    token_payload = request_new_access_token(allow_api_error=True)
    if token_payload.get("errcode", 0) not in (0, None):
        raise SystemExit(format_ip_preflight_error(token_payload))

    access_token = token_payload["access_token"]
    save_cached_token(access_token, int(token_payload.get("expires_in", 7200)))

    callback_payload = validate_access_token_ip(access_token)
    if callback_payload.get("errcode", 0) not in (0, None):
        raise SystemExit(format_ip_preflight_error(callback_payload))
    return access_token, callback_payload


def encode_multipart(fields: dict[str, str], files: list[tuple[str, Path, str]]) -> tuple[bytes, str]:
    boundary = "----CodexWeChatBoundary" + hashlib.md5(str(time.time()).encode("utf-8")).hexdigest()
    chunks: list[bytes] = []

    for name, value in fields.items():
        chunks.extend(
            [
                f"--{boundary}\r\n".encode("utf-8"),
                f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode("utf-8"),
                value.encode("utf-8"),
                b"\r\n",
            ]
        )

    for field_name, path, content_type in files:
        filename = path.name
        chunks.extend(
            [
                f"--{boundary}\r\n".encode("utf-8"),
                (
                    f'Content-Disposition: form-data; name="{field_name}"; '
                    f'filename="{filename}"\r\n'
                ).encode("utf-8"),
                f"Content-Type: {content_type}\r\n\r\n".encode("utf-8"),
                path.read_bytes(),
                b"\r\n",
            ]
        )

    chunks.append(f"--{boundary}--\r\n".encode("utf-8"))
    body = b"".join(chunks)
    return body, boundary


def guess_mime(path: Path) -> str:
    mime, _ = mimetypes.guess_type(path.name)
    return mime or "application/octet-stream"


def upload_cover_material(access_token: str, image_path: Path) -> str:
    params = urllib.parse.urlencode({"access_token": access_token, "type": "image"})
    body, boundary = encode_multipart({}, [("media", image_path, guess_mime(image_path))])
    payload = http_json(
        f"{UPLOAD_MATERIAL_URL}?{params}",
        method="POST",
        data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
    )
    media_id = payload.get("media_id")
    if not media_id:
        raise SystemExit(f"Missing media_id from cover upload: {json.dumps(payload, ensure_ascii=False)}")
    return media_id


def upload_article_image(access_token: str, image_path: Path) -> str:
    params = urllib.parse.urlencode({"access_token": access_token})
    body, boundary = encode_multipart({}, [("media", image_path, guess_mime(image_path))])
    payload = http_json(
        f"{UPLOAD_ARTICLE_IMAGE_URL}?{params}",
        method="POST",
        data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
    )
    url = payload.get("url")
    if not url:
        raise SystemExit(f"Missing url from article image upload: {json.dumps(payload, ensure_ascii=False)}")
    return url


def parse_markdown_title(markdown_text: str, fallback: str) -> str:
    for line in markdown_text.splitlines():
        if line.startswith("# "):
            return line[2:].strip()
    return fallback


def load_cta_template(path: Path | None = None) -> str:
    candidate = path or DEFAULT_CTA_TEMPLATE_PATH
    if not candidate.exists():
        return ""
    return candidate.read_text(encoding="utf-8").strip()


def strip_excluded_sections(markdown_text: str, excluded_headings: set[str] | None = None) -> str:
    headings = excluded_headings or DEFAULT_EXCLUDED_HEADINGS
    lines = markdown_text.splitlines()
    kept: list[str] = []
    skip_level: int | None = None

    for line in lines:
        heading_match = re.match(r"^(#{1,6})\s+(.*)$", line.strip())
        if heading_match:
            level = len(heading_match.group(1))
            title = heading_match.group(2).strip()
            if skip_level is not None and level <= skip_level:
                skip_level = None
            if title in headings:
                skip_level = level
                continue
        if skip_level is not None:
            continue
        kept.append(line)

    return "\n".join(kept).strip() + "\n"


def strip_frontmatter(markdown_text: str) -> str:
    lines = markdown_text.splitlines()
    if not lines or lines[0].strip() != "---":
        return markdown_text

    for index, line in enumerate(lines[1:], start=1):
        if line.strip() == "---":
            return "\n".join(lines[index + 1 :]).lstrip() + "\n"
    return markdown_text


def prepare_markdown_for_publish(markdown_text: str, append_cta: bool = True) -> str:
    cleaned = strip_excluded_sections(strip_frontmatter(markdown_text))
    cta = load_cta_template()
    if append_cta and cta and cta not in cleaned:
        cleaned = cleaned.rstrip() + "\n\n---\n\n" + cta.strip() + "\n"
    return cleaned


def inline_format(text: str) -> str:
    escaped = html.escape(text, quote=False)
    escaped = re.sub(r"`([^`]+)`", r"<code>\1</code>", escaped)
    escaped = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", escaped)
    escaped = re.sub(r"\*([^*]+)\*", r"<em>\1</em>", escaped)
    return escaped


def markdown_to_blocks(markdown_text: str, inline_image_urls: list[str] | None = None) -> list[tuple[str, str]]:
    lines = markdown_text.splitlines()
    blocks: list[tuple[str, str]] = []
    paragraph: list[str] = []
    list_items: list[str] = []
    ordered_items: list[str] = []
    image_queue = list(inline_image_urls or [])

    def flush_paragraph() -> None:
        if paragraph:
            text = " ".join(part.strip() for part in paragraph if part.strip())
            if text:
                blocks.append(("p", inline_format(text)))
            paragraph.clear()

    def flush_lists() -> None:
        if list_items:
            items = "".join(f"<li>{inline_format(item)}</li>" for item in list_items)
            blocks.append(("ul", items))
            list_items.clear()
        if ordered_items:
            items = "".join(f"<li>{inline_format(item)}</li>" for item in ordered_items)
            blocks.append(("ol", items))
            ordered_items.clear()

    for raw in lines:
        line = raw.rstrip()
        stripped = line.strip()

        if not stripped:
            flush_paragraph()
            continue

        if stripped.startswith("（头图建议："):
            flush_paragraph()
            flush_lists()
            continue

        if stripped.startswith("（配图建议："):
            flush_paragraph()
            flush_lists()
            if image_queue:
                blocks.append(("image", image_queue.pop(0)))
            else:
                blocks.append(("note", inline_format(stripped)))
            continue

        if stripped.startswith(("（配图：", "（尾图：")):
            flush_paragraph()
            flush_lists()
            if image_queue:
                blocks.append(("image", image_queue.pop(0)))
            else:
                blocks.append(("p", inline_format(stripped)))
            continue

        quote_match = re.match(r"^>\s?(.*)$", stripped)
        if quote_match:
            flush_paragraph()
            flush_lists()
            blocks.append(("blockquote", inline_format(quote_match.group(1).strip())))
            continue

        if stripped.startswith("![[") and stripped.endswith("]]"):
            continue

        if stripped == "---":
            flush_paragraph()
            flush_lists()
            blocks.append(("hr", ""))
            continue

        heading_match = re.match(r"^(#{1,3})\s+(.*)$", stripped)
        if heading_match:
            flush_paragraph()
            flush_lists()
            level = len(heading_match.group(1))
            text = inline_format(heading_match.group(2).strip())
            if level == 1:
                continue
            blocks.append((f"h{level}", text))
            continue

        bullet_match = re.match(r"^[-*]\s+(.*)$", stripped)
        if bullet_match:
            flush_paragraph()
            if ordered_items:
                flush_lists()
            list_items.append(bullet_match.group(1).strip())
            continue

        ordered_match = re.match(r"^\d+\.\s+(.*)$", stripped)
        if ordered_match:
            flush_paragraph()
            if list_items:
                flush_lists()
            ordered_items.append(ordered_match.group(1).strip())
            continue

        if list_items or ordered_items:
            flush_lists()
        paragraph.append(stripped)

    flush_paragraph()
    flush_lists()
    return blocks


def render_html(
    markdown_text: str,
    header_image_url: str | None = None,
    inline_image_urls: list[str] | None = None,
) -> str:
    blocks = markdown_to_blocks(markdown_text, inline_image_urls=inline_image_urls)
    fragments: list[str] = []
    if header_image_url:
        fragments.append(
            '<p style="margin:0 0 24px;">'
            f'<img src="{html.escape(header_image_url, quote=True)}" '
            'style="width:100%;height:auto;border-radius:8px;" />'
            "</p>"
        )

    for block_type, content in blocks:
        if block_type == "p":
            fragments.append(
                '<p style="margin:0 0 18px;line-height:1.85;font-size:16px;color:#262626;">'
                f"{content}</p>"
            )
        elif block_type == "blockquote":
            fragments.append(
                '<blockquote style="margin:0 0 22px;padding:12px 16px;'
                'border-left:4px solid #2f6fed;background:#f6f8fb;'
                'color:#4f5f72;line-height:1.8;font-size:16px;">'
                f"{content}</blockquote>"
            )
        elif block_type == "note":
            fragments.append(
                '<p style="margin:0 0 22px;padding:12px 14px;'
                'background:#f7f3ee;border-radius:8px;line-height:1.75;'
                'font-size:16px;color:#6f6257;">'
                f"{content}</p>"
            )
        elif block_type == "image":
            fragments.append(
                '<p style="margin:0 0 24px;">'
                f'<img src="{html.escape(content, quote=True)}" '
                'style="width:100%;height:auto;border-radius:8px;" />'
                "</p>"
            )
        elif block_type == "h2":
            fragments.append(
                '<h2 style="margin:34px 0 16px;font-size:24px;line-height:1.45;'
                'font-weight:700;color:#d66a1f;">'
                f"{content}</h2>"
            )
        elif block_type == "h3":
            fragments.append(
                '<h3 style="margin:26px 0 14px;font-size:20px;line-height:1.45;'
                'font-weight:700;color:#d66a1f;">'
                f"{content}</h3>"
            )
        elif block_type == "ul":
            fragments.append(
                '<ul style="margin:0 0 20px 1.2em;padding:0;line-height:1.85;'
                'font-size:16px;color:#262626;">'
                f"{content}</ul>"
            )
        elif block_type == "ol":
            fragments.append(
                '<ol style="margin:0 0 20px 1.2em;padding:0;line-height:1.85;'
                'font-size:16px;color:#262626;">'
                f"{content}</ol>"
            )
        elif block_type == "hr":
            fragments.append('<hr style="margin:32px 0;border:none;border-top:1px solid #d9cfc2;" />')

    return (
        '<section style="font-family:-apple-system,BlinkMacSystemFont,'
        '\'PingFang SC\',\'Hiragino Sans GB\',\'Microsoft YaHei\',sans-serif;'
        'padding:0;margin:0 auto;max-width:677px;font-size:16px;">'
        + "".join(fragments)
        + "</section>"
    )


def render_raw_html(
    html_path: Path,
    header_image_url: str | None = None,
    inline_image_urls: list[str] | None = None,
) -> str:
    """Use a validated article HTML body while replacing local image sources.

    The gzh-design skill produces a complete inline-style section. Image sources
    are local paths in the preview, so replace each image tag in document order
    with the corresponding URL returned by WeChat's media upload endpoint.
    """
    content = html_path.read_text(encoding="utf-8")
    image_urls = list(inline_image_urls or [])
    image_index = 0

    def replace_image(match: re.Match[str]) -> str:
        nonlocal image_index
        if image_index >= len(image_urls):
            return match.group(0)
        replacement = f'{match.group(1)}{html.escape(image_urls[image_index], quote=True)}{match.group(2)}'
        image_index += 1
        return replacement

    content = re.sub(r'(<img\b[^>]*\bsrc=")[^"]*(")', replace_image, content, flags=re.I)
    if image_index != len(image_urls):
        raise SystemExit(
            f"Pre-rendered HTML image count mismatch: found {image_index}, "
            f"uploaded {len(image_urls)}"
        )

    if header_image_url:
        header = (
            '<section style="border:1px solid #E4E4E7;padding:4px;margin:0 10px 28px;">'
            '<section style="margin:0;overflow:hidden;">'
            f'<span leaf=""><img src="{html.escape(header_image_url, quote=True)}" '
            'style="max-width:100%;height:auto;display:block;margin:0 auto;"></span>'
            '</section></section>'
        )
        root_end = content.find(">")
        if root_end < 0:
            raise SystemExit(f"Pre-rendered HTML has no root element: {html_path}")
        content = content[: root_end + 1] + header + content[root_end + 1 :]

    return content


def create_draft(
    markdown_path: Path,
    html_path: Path | None,
    cover_path: Path,
    header_image_path: Path | None,
    body_image_paths: list[Path] | None,
    author: str,
    digest: str,
    content_source_url: str,
    need_open_comment: int,
    only_fans_can_comment: int,
    skip_ip_preflight: bool,
    dry_run: bool,
) -> dict:
    markdown_text = prepare_markdown_for_publish(markdown_path.read_text(encoding="utf-8"))
    title = parse_markdown_title(markdown_text, markdown_path.stem)

    access_token = get_access_token() if skip_ip_preflight else preflight_wechat_api_access()[0]
    thumb_media_id = upload_cover_material(access_token, cover_path)
    header_image_url = upload_article_image(access_token, header_image_path) if header_image_path else None
    inline_image_urls = [upload_article_image(access_token, path) for path in body_image_paths or []]
    content_html = (
        render_raw_html(
            html_path,
            header_image_url=header_image_url,
            inline_image_urls=inline_image_urls,
        )
        if html_path
        else render_html(
            markdown_text,
            header_image_url=header_image_url,
            inline_image_urls=inline_image_urls,
        )
    )

    payload = {
        "articles": [
            {
                "title": title,
                "author": author,
                "digest": digest,
                "content": content_html,
                "content_source_url": content_source_url,
                "thumb_media_id": thumb_media_id,
                "need_open_comment": need_open_comment,
                "only_fans_can_comment": only_fans_can_comment,
            }
        ]
    }

    if dry_run:
        return payload

    params = urllib.parse.urlencode({"access_token": access_token})
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    return http_json(
        f"{ADD_DRAFT_URL}?{params}",
        method="POST",
        data=body,
        headers={"Content-Type": "application/json; charset=utf-8"},
    )


def update_draft(
    media_id: str,
    markdown_path: Path,
    html_path: Path | None,
    cover_path: Path,
    header_image_path: Path | None,
    body_image_paths: list[Path] | None,
    author: str,
    digest: str,
    content_source_url: str,
    need_open_comment: int,
    only_fans_can_comment: int,
    index: int,
    skip_ip_preflight: bool,
    dry_run: bool,
) -> dict:
    markdown_text = prepare_markdown_for_publish(markdown_path.read_text(encoding="utf-8"))
    title = parse_markdown_title(markdown_text, markdown_path.stem)

    access_token = get_access_token() if skip_ip_preflight else preflight_wechat_api_access()[0]
    thumb_media_id = upload_cover_material(access_token, cover_path)
    header_image_url = upload_article_image(access_token, header_image_path) if header_image_path else None
    inline_image_urls = [upload_article_image(access_token, path) for path in body_image_paths or []]
    content_html = (
        render_raw_html(
            html_path,
            header_image_url=header_image_url,
            inline_image_urls=inline_image_urls,
        )
        if html_path
        else render_html(
            markdown_text,
            header_image_url=header_image_url,
            inline_image_urls=inline_image_urls,
        )
    )

    payload = {
        "media_id": media_id,
        "index": index,
        "articles": {
            "title": title,
            "author": author,
            "digest": digest,
            "content": content_html,
            "content_source_url": content_source_url,
            "thumb_media_id": thumb_media_id,
            "need_open_comment": need_open_comment,
            "only_fans_can_comment": only_fans_can_comment,
        },
    }

    if dry_run:
        return payload

    params = urllib.parse.urlencode({"access_token": access_token})
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    return http_json(
        f"{UPDATE_DRAFT_URL}?{params}",
        method="POST",
        data=body,
        headers={"Content-Type": "application/json; charset=utf-8"},
    )


def cmd_render_html(args: argparse.Namespace) -> int:
    markdown_text = prepare_markdown_for_publish(Path(args.markdown).read_text(encoding="utf-8"))
    html_text = render_html(markdown_text)
    if args.output:
        Path(args.output).write_text(html_text, encoding="utf-8")
    else:
        print(html_text)
    return 0


def cmd_preflight_ip(args: argparse.Namespace) -> int:
    access_token, payload = preflight_wechat_api_access()
    token_prefix = access_token[:8] + "..." if access_token else ""
    result = {
        "status": "ok",
        "token": token_prefix,
        "known_whitelist_ips": sorted(known_wechat_whitelist_ips()),
        "wechat_callback_ip_result": payload,
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


def cmd_create_draft(args: argparse.Namespace) -> int:
    result = create_draft(
        markdown_path=Path(args.markdown),
        html_path=Path(args.html) if args.html else None,
        cover_path=Path(args.cover),
        header_image_path=Path(args.header_image) if args.header_image else None,
        body_image_paths=[Path(path) for path in (args.body_image or [])],
        author=args.author,
        digest=args.digest,
        content_source_url=args.content_source_url,
        need_open_comment=args.need_open_comment,
        only_fans_can_comment=args.only_fans_can_comment,
        skip_ip_preflight=args.skip_ip_preflight,
        dry_run=args.dry_run,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


def cmd_update_draft(args: argparse.Namespace) -> int:
    result = update_draft(
        media_id=args.media_id,
        markdown_path=Path(args.markdown),
        html_path=Path(args.html) if args.html else None,
        cover_path=Path(args.cover),
        header_image_path=Path(args.header_image) if args.header_image else None,
        body_image_paths=[Path(path) for path in (args.body_image or [])],
        author=args.author,
        digest=args.digest,
        content_source_url=args.content_source_url,
        need_open_comment=args.need_open_comment,
        only_fans_can_comment=args.only_fans_can_comment,
        index=args.index,
        skip_ip_preflight=args.skip_ip_preflight,
        dry_run=args.dry_run,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Sync Markdown articles into WeChat Official Account drafts.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    render_parser = subparsers.add_parser("render-html", help="Render Markdown into WeChat-friendly HTML.")
    render_parser.add_argument("--markdown", required=True, help="Absolute path to the Markdown article.")
    render_parser.add_argument("--output", help="Optional path to write rendered HTML.")
    render_parser.set_defaults(func=cmd_render_html)

    preflight_parser = subparsers.add_parser("preflight-ip", help="Check WeChat API/IP whitelist before uploading assets.")
    preflight_parser.set_defaults(func=cmd_preflight_ip)

    draft_parser = subparsers.add_parser("create-draft", help="Create a WeChat draft from Markdown.")
    draft_parser.add_argument("--markdown", required=True, help="Absolute path to the Markdown article.")
    draft_parser.add_argument("--html", help="Optional pre-rendered WeChat HTML body. Overrides Markdown rendering.")
    draft_parser.add_argument("--cover", required=True, help="Absolute path to the cover image.")
    draft_parser.add_argument("--header-image", help="Optional image inserted at the start of article body.")
    draft_parser.add_argument("--body-image", action="append", help="Optional image inserted into matching 配图/尾图占位行.")
    draft_parser.add_argument("--author", default="", help="Displayed article author.")
    draft_parser.add_argument("--digest", default="", help="Article summary.")
    draft_parser.add_argument("--content-source-url", default="", help="Optional source URL.")
    draft_parser.add_argument("--need-open-comment", type=int, default=0, choices=(0, 1))
    draft_parser.add_argument("--only-fans-can-comment", type=int, default=0, choices=(0, 1))
    draft_parser.add_argument("--skip-ip-preflight", action="store_true", help="Skip the lightweight WeChat IP whitelist preflight.")
    draft_parser.add_argument("--dry-run", action="store_true", help="Print the payload without calling add_draft.")
    draft_parser.set_defaults(func=cmd_create_draft)

    update_parser = subparsers.add_parser("update-draft", help="Update an existing WeChat draft from Markdown.")
    update_parser.add_argument("--media-id", required=True, help="Existing draft media_id.")
    update_parser.add_argument("--markdown", required=True, help="Absolute path to the Markdown article.")
    update_parser.add_argument("--html", help="Optional pre-rendered WeChat HTML body. Overrides Markdown rendering.")
    update_parser.add_argument("--cover", required=True, help="Absolute path to the cover image.")
    update_parser.add_argument("--header-image", help="Optional image inserted at the start of article body.")
    update_parser.add_argument("--body-image", action="append", help="Optional image inserted into matching 配图/尾图占位行.")
    update_parser.add_argument("--author", default="", help="Displayed article author.")
    update_parser.add_argument("--digest", default="", help="Article summary.")
    update_parser.add_argument("--content-source-url", default="", help="Optional source URL.")
    update_parser.add_argument("--need-open-comment", type=int, default=0, choices=(0, 1))
    update_parser.add_argument("--only-fans-can-comment", type=int, default=0, choices=(0, 1))
    update_parser.add_argument("--index", type=int, default=0, help="Article index within multi-article draft.")
    update_parser.add_argument("--skip-ip-preflight", action="store_true", help="Skip the lightweight WeChat IP whitelist preflight.")
    update_parser.add_argument("--dry-run", action="store_true", help="Print the payload without calling update_draft.")
    update_parser.set_defaults(func=cmd_update_draft)

    return parser


def main(argv: Iterable[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
