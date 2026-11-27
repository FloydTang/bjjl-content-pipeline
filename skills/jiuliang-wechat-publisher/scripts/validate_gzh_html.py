#!/usr/bin/env python3
"""Validate a pre-rendered WeChat article HTML body."""

from __future__ import annotations

import argparse
import re
import sys
from html.parser import HTMLParser
from pathlib import Path


FORBIDDEN = [
    (r"<\s*/?\s*(style|script|div|link)\b", "forbidden document tag"),
    (r"\s(class|id)\s*=", "class/id attribute is not paste-safe"),
    (r"position\s*:\s*(fixed|absolute|sticky)", "fixed/absolute/sticky positioning"),
    (r"\bfloat\s*:", "float layout"),
    (r"@(?:media|keyframes|import)", "unsupported CSS rule"),
    (r"display\s*:\s*grid", "display:grid"),
    (r"var\s*\(\s*--", "CSS variable"),
]
CJK = re.compile(r"[一-鿿㐀-䶿]")
HALF_PUNCT = re.compile(r"[一-鿿㐀-䶿][,;!?]")
ASCII_QUOTE = re.compile(r"[\"']")
CODE_STYLE = re.compile(r"monospace|pre", re.I)


class LeafChecker(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.stack: list[tuple[str, bool, bool]] = []
        self.leaf_depth = 0
        self.code_depth = 0
        self.leaf_count = 0
        self.unwrapped: list[str] = []
        self.half_punct: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = dict(attrs)
        is_leaf = tag == "span" and "leaf" in attr_map
        is_code = bool(CODE_STYLE.search(attr_map.get("style", "") or ""))
        if is_leaf:
            self.leaf_depth += 1
            self.leaf_count += 1
        if is_code:
            self.code_depth += 1
        self.stack.append((tag, is_leaf, is_code))

    def handle_endtag(self, tag: str) -> None:
        for index in range(len(self.stack) - 1, -1, -1):
            if self.stack[index][0] == tag:
                for _, was_leaf, was_code in self.stack[index:]:
                    self.leaf_depth -= int(was_leaf)
                    self.code_depth -= int(was_code)
                del self.stack[index:]
                return

    def handle_data(self, data: str) -> None:
        text = data.strip()
        if not text or not CJK.search(text):
            return
        if self.leaf_depth == 0:
            self.unwrapped.append(text[:30])
        if self.code_depth == 0 and (HALF_PUNCT.search(text) or ASCII_QUOTE.search(text)):
            self.half_punct.append(text[:30])


def validate(path: Path) -> tuple[list[str], list[str], int]:
    html = path.read_text(encoding="utf-8")
    errors: list[str] = []
    warnings: list[str] = []

    if html.count("<section") < 1:
        errors.append("HTML must contain one outer section")
    if html.count("<section") != html.count("</section>"):
        errors.append("section tags are unbalanced")
    for pattern, message in FORBIDDEN:
        if re.search(pattern, html, re.I):
            errors.append(message)

    checker = LeafChecker()
    checker.feed(html)
    if checker.leaf_count == 0 and CJK.search(html):
        errors.append('no <span leaf=""> text wrappers found')
    if checker.unwrapped:
        warnings.append(f"{len(checker.unwrapped)} Chinese text nodes are outside leaf spans")
    if checker.half_punct:
        warnings.append(f"{len(checker.half_punct)} Chinese text nodes contain half-width punctuation or quotes")

    return errors, warnings, checker.leaf_count


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("html", type=Path)
    args = parser.parse_args()
    errors, warnings, leaf_count = validate(args.html)
    print(f"Rich WeChat HTML validation: {args.html}")
    print(f"span leaf wrappers: {leaf_count}")
    for error in errors:
        print(f"ERROR: {error}")
    for warning in warnings:
        print(f"WARNING: {warning}")
    if errors or warnings:
        return 1
    print("OK: 0 errors, 0 warnings")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
