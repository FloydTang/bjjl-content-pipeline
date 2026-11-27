#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path


DEFAULT_ENV_PATH = Path("~/.openclaw/workspace/.env.wechat").expanduser()
DEFAULT_SYNC_SCRIPT = Path(__file__).with_name("wechat_draft_sync.py")


def load_env_file(path: Path) -> dict[str, str]:
    env = os.environ.copy()
    if not path.exists():
        raise SystemExit(f"Missing env file: {path}")
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip().strip('"').strip("'")
        env[key.strip()] = value
    return env


def resolve_package_path(package_dir: Path, raw: str | None, required: bool = True) -> Path | None:
    if not raw:
        if required:
            raise SystemExit("Missing required path in package.json")
        return None
    path = Path(raw).expanduser()
    if not path.is_absolute():
        path = package_dir / path
    return path


def run_command(cmd: list[str], env: dict[str, str], dry_run: bool = False) -> subprocess.CompletedProcess[str] | None:
    printable = " ".join(repr(part) if " " in part else part for part in cmd)
    if dry_run:
        print(printable)
        return None
    result = subprocess.run(cmd, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
    if result.returncode != 0:
        if result.stdout:
            print(result.stdout, file=sys.stderr)
        if result.stderr:
            print(result.stderr, file=sys.stderr)
        raise SystemExit(result.returncode)
    return result


def load_package(package_dir: Path) -> tuple[Path, dict]:
    package_path = package_dir / "package.json"
    if not package_path.exists():
        raise SystemExit(f"Missing package.json: {package_path}")
    return package_path, json.loads(package_path.read_text(encoding="utf-8"))


def validate_html_body(html_body: Path) -> None:
    validator = Path(__file__).with_name("validate_gzh_html.py")
    if not validator.exists():
        raise SystemExit(f"Missing rich HTML validator: {validator}")
    if not html_body.exists():
        raise SystemExit(f"Missing htmlPath file: {html_body}")
    result = subprocess.run(
        [sys.executable, str(validator), str(html_body)],
        text=True,
        env=os.environ.copy(),
    )
    if result.returncode != 0:
        raise SystemExit("Rich HTML validation failed; upload stopped.")


def cached_access_token(env: dict[str, str]) -> str | None:
    raw = env.get("WX_TOKEN_CACHE_PATH", "").strip()
    if not raw:
        return None
    path = Path(raw).expanduser()
    if not path.exists():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    if time.time() >= payload.get("expires_at", 0):
        return None
    return payload.get("access_token")


def verify_draft(media_id: str, env: dict[str, str]) -> dict:
    token = cached_access_token(env)
    if not token:
        return {"verifiedCloudDraft": False, "reason": "missing cached access token"}
    url = "https://api.weixin.qq.com/cgi-bin/draft/get?" + urllib.parse.urlencode({"access_token": token})
    req = urllib.request.Request(
        url,
        data=json.dumps({"media_id": media_id}, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json; charset=utf-8"},
        method="POST",
    )
    payload = json.loads(urllib.request.urlopen(req, timeout=30).read().decode("utf-8"))
    if payload.get("errcode"):
        return {"verifiedCloudDraft": False, "verifyResponse": payload}
    articles = payload.get("news_item", [])
    title = articles[0].get("title") if articles else None
    return {
        "verifiedCloudDraft": True,
        "verifiedTitle": title,
        "verifiedArticleCount": len(articles),
        "verifiedContentLength": len(articles[0].get("content", "")) if articles else 0,
    }


def write_sync_result(package_dir: Path, package: dict, media_id: str, mode: str, verify: dict) -> None:
    checked_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S %Z").strip()
    package["draftSync"] = {
        "status": "success",
        "checkedAt": checked_at,
        "syncMode": mode,
        "mediaId": media_id,
        "layoutMode": "jiuliang-rich-html-v1" if package.get("htmlPath") else "markdown-fallback",
        **verify,
    }
    (package_dir / "package.json").write_text(
        json.dumps(package, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    title = package.get("title", "")
    body_count = max(0, len(package.get("bodyImagePaths", [])) - 1)
    lines = [
        "---",
        "title: 公众号草稿同步结果",
        "type: publish_result",
        "status: success",
        "area: brand",
        f"updated: {datetime.now().strftime('%Y-%m-%d')}",
        "---",
        "",
        "# 公众号草稿同步结果",
        "",
        f"- 同步时间：{checked_at}",
        f"- 同步状态：成功{('更新' if mode == 'update' else '创建')}公众号草稿箱草稿",
        f"- 文章标题：{title}",
        f"- 排版模式：`{package['draftSync']['layoutMode']}`",
        "- 本地内容校验：通过 package.json 读取",
        f"- 正文图：`{body_count}` 张，按正文配图占位顺序插入",
        f"- 成功返回：`media_id={media_id}`",
    ]
    if verify.get("verifiedCloudDraft"):
        lines.append(f"- 云端验证：已读回草稿，标题 `{verify.get('verifiedTitle', '')}`")
    else:
        lines.append(f"- 云端验证：未完成，{verify.get('reason') or verify.get('verifyResponse')}")
    (package_dir / "draft_sync_result.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def build_sync_command(args: argparse.Namespace, package_dir: Path, package: dict) -> tuple[str, list[str]]:
    article = resolve_package_path(package_dir, package.get("articlePath", "article_wechat.md"))
    html_body = resolve_package_path(package_dir, package.get("htmlPath"), required=False)
    cover = resolve_package_path(package_dir, package.get("coverAssetPath"))
    header = resolve_package_path(package_dir, package.get("headerImagePath"), required=False)
    body_images = [resolve_package_path(package_dir, path) for path in package.get("bodyImagePaths", [])]

    existing_media_id = args.media_id or package.get("draftSync", {}).get("mediaId")
    mode = "create" if args.create_new or not existing_media_id else "update"

    cmd = [sys.executable, str(args.sync_script)]
    if mode == "update":
        cmd += ["update-draft", "--media-id", existing_media_id]
    else:
        cmd += ["create-draft"]
    cmd += [
        "--markdown",
        str(article),
        "--cover",
        str(cover),
        "--author",
        package.get("author", "半斤九两科技"),
        "--digest",
        package.get("digest", ""),
    ]
    if html_body:
        cmd += ["--html", str(html_body)]
    if header:
        cmd += ["--header-image", str(header)]
    for image in body_images:
        cmd += ["--body-image", str(image)]
    if args.skip_ip_preflight:
        cmd.append("--skip-ip-preflight")
    return mode, cmd


def main() -> int:
    parser = argparse.ArgumentParser(description="Sync a 半斤九两 WeChat article package to the Official Account draft box.")
    parser.add_argument("--package", required=True, help="Article package directory containing package.json.")
    parser.add_argument("--env", type=Path, default=DEFAULT_ENV_PATH, help="Path to .env.wechat.")
    parser.add_argument("--sync-script", type=Path, default=DEFAULT_SYNC_SCRIPT, help="Path to wechat_draft_sync.py.")
    parser.add_argument("--media-id", help="Existing draft media_id. Overrides package.json draftSync.mediaId.")
    parser.add_argument("--create-new", action="store_true", help="Force create-draft even if package.json has a mediaId.")
    parser.add_argument("--preflight-only", action="store_true", help="Only run WeChat IP preflight.")
    parser.add_argument("--skip-ip-preflight", action="store_true", help="Pass through to wechat_draft_sync.py.")
    parser.add_argument("--dry-run", action="store_true", help="Print command without syncing.")
    parser.add_argument("--no-write", action="store_true", help="Do not write package.json or draft_sync_result.md.")
    args = parser.parse_args()

    package_dir = Path(args.package).expanduser().resolve()
    package_path, package = load_package(package_dir)
    env = load_env_file(args.env)

    html_body = resolve_package_path(package_dir, package.get("htmlPath"), required=False)
    if html_body:
        validate_html_body(html_body)

    if args.preflight_only:
        result = run_command([sys.executable, str(args.sync_script), "preflight-ip"], env=env)
        if result and result.stdout:
            print(result.stdout, end="")
        return 0

    mode, cmd = build_sync_command(args, package_dir, package)
    result = run_command(cmd, env=env, dry_run=args.dry_run)
    if args.dry_run or result is None:
        return 0

    print(result.stdout, end="")
    payload = json.loads(result.stdout)
    media_id = payload.get("media_id") or args.media_id or package.get("draftSync", {}).get("mediaId")
    if not media_id:
        raise SystemExit(f"Could not determine media_id from sync response: {result.stdout}")

    verify = verify_draft(media_id, env)
    if not args.no_write:
        write_sync_result(package_dir, package, media_id, mode, verify)
        print(f"Wrote sync status to {package_path} and {package_dir / 'draft_sync_result.md'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
