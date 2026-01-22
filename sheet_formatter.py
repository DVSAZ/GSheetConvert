#!/usr/bin/env python3
"""
Social Content → Google Sheets TSV Formatter

Features:
- Default headers (customizable)
- Custom headers via --headers "A,B,C" (comma) or tab-separated
- Interactive header editor via --edit-headers
- Generate 3 rows per post (Facebook, Buckeye FB Group, Instagram) or select platforms
- Interactive row editor via --edit-rows
- Preview mode via --preview
- Save/load templates via --save-template / --load-template
- TSV output optimized for Google Sheets paste
- Optional clipboard copy (pip install pyperclip)

Input markers supported:
Post 1:
Facebook: ...
Buckeye: ...
Instagram: ...
Image Title: ...
Alt Text: ...
Image size: 1080x1080 (optional)
Image Filename: something.jpg (optional)

Run examples:
  python sheet_formatter.py < input.txt
  python sheet_formatter.py --preview < input.txt
  python sheet_formatter.py --edit-rows --preview < input.txt
  python sheet_formatter.py --save-template wtw.json < input.txt
  python sheet_formatter.py --load-template wtw.json --edit-rows < input.txt
"""

import sys
import re
import argparse
import json
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

# ---------- Defaults ----------
DEFAULT_HEADERS = [
    "Post #",
    "Platform",
    "Caption",
    "Image size",
    "Image Title",
    "Image Filename",
    "Alt Text",
]

DEFAULT_PLATFORM_ORDER: List[Tuple[str, str]] = [
    ("Facebook", "facebook"),
    ("Buckeye Facebook Group", "buckeye"),
    ("Instagram", "instagram"),
]

DEFAULT_IMAGE_SIZE = "1080x1080"

PLATFORM_MAP = {
    "fb": ("Facebook", "facebook"),
    "facebook": ("Facebook", "facebook"),
    "buckeye": ("Buckeye Facebook Group", "buckeye"),
    "buckeye facebook group": ("Buckeye Facebook Group", "buckeye"),
    "group": ("Buckeye Facebook Group", "buckeye"),
    "ig": ("Instagram", "instagram"),
    "instagram": ("Instagram", "instagram"),
}

MARKER_RE = re.compile(
    r"^\s*(post\s*#?|facebook|buckeye(?:\s+facebook\s+group)?|instagram|alt\s*text|image\s*title|image\s*size|image\s*filename)\s*:\s*(.*)$",
    re.IGNORECASE
)
POST_RE = re.compile(r"^\s*post\s*#?\s*(\d+)\s*:?\s*$", re.IGNORECASE)


@dataclass
class PostBlock:
    post_num: int
    fields: Dict[str, str] = field(default_factory=dict)


# ---------- Helpers ----------
def normalize_cell(text: str) -> str:
    """Safe for TSV paste: no tabs; convert newlines to literal \\n."""
    if not text:
        return ""
    text = text.replace("\t", " ")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace("\n", r"\n")
    return text.strip()


def slugify_filename(title: str) -> str:
    title = (title or "").strip().lower()
    title = re.sub(r"[^a-z0-9\s-]", "", title)
    title = re.sub(r"\s+", "-", title).strip("-")
    return f"{title}.jpg" if title else ""


def parse_blocks(raw: str) -> List[PostBlock]:
    blocks: List[PostBlock] = []
    current: Optional[PostBlock] = None
    current_key: Optional[str] = None

    def start_post(num: int):
        nonlocal current, current_key
        if current:
            blocks.append(current)
        current = PostBlock(post_num=num)
        current_key = None

    for line in raw.splitlines():
        mpost = POST_RE.match(line)
        if mpost:
            start_post(int(mpost.group(1)))
            continue

        m = MARKER_RE.match(line)
        if m:
            key_raw = m.group(1).strip().lower()
            val = m.group(2).strip()

            if key_raw.startswith("post"):
                nums = re.findall(r"\d+", val)
                if nums:
                    start_post(int(nums[0]))
                continue

            if current is None:
                start_post(1)

            if key_raw.startswith("buckeye"):
                key_raw = "buckeye"

            key = key_raw.replace(" ", "_")
            current.fields[key] = val
            current_key = key
            continue

        # continuation line
        if current and current_key:
            existing = current.fields.get(current_key, "")
            current.fields[current_key] = (existing + "\n" + line).strip()

    if current:
        blocks.append(current)

    return blocks


def parse_headers_arg(headers_arg: str) -> List[str]:
    if not headers_arg or not headers_arg.strip():
        return DEFAULT_HEADERS[:]
    if "\t" in headers_arg:
        return [h.strip() for h in headers_arg.split("\t") if h.strip()]
    return [h.strip() for h in headers_arg.split(",") if h.strip()]


def edit_headers_interactive(headers: List[str]) -> List[str]:
    h = headers[:]

    def show():
        print("\nCurrent headers:", file=sys.stderr)
        for i, name in enumerate(h, 1):
            print(f"  {i}. {name}", file=sys.stderr)
        print(
            "\nCommands:\n"
            "  rename <n> <new name>\n"
            "  add <name>\n"
            "  del <n>\n"
            "  move <from> <to>\n"
            "  done\n",
            file=sys.stderr
        )

    show()
    while True:
        cmd = input("header-edit> ").strip()
        if not cmd:
            continue
        if cmd.lower() == "done":
            break

        parts = cmd.split()
        action = parts[0].lower()
        try:
            if action == "rename" and len(parts) >= 3:
                idx = int(parts[1]) - 1
                new_name = " ".join(parts[2:]).strip()
                if 0 <= idx < len(h) and new_name:
                    h[idx] = new_name
            elif action == "add" and len(parts) >= 2:
                name = " ".join(parts[1:]).strip()
                if name:
                    h.append(name)
            elif action == "del" and len(parts) == 2:
                idx = int(parts[1]) - 1
                if 0 <= idx < len(h):
                    h.pop(idx)
            elif action == "move" and len(parts) == 3:
                frm = int(parts[1]) - 1
                to = int(parts[2]) - 1
                if 0 <= frm < len(h) and 0 <= to < len(h):
                    item = h.pop(frm)
                    h.insert(to, item)
            else:
                print("Unknown command.", file=sys.stderr)
        except Exception:
            print("Command failed. Try again.", file=sys.stderr)

        show()

    return h


def resolve_platforms(only_platforms: Optional[str], template_platforms: Optional[List[str]] = None) -> List[Tuple[str, str]]:
    """
    Platforms can be controlled by:
    - CLI --only-platforms fb,buckeye,ig
    - Template platforms list (stored as tokens)
    - Default order
    """
    tokens: List[str] = []
    if only_platforms:
        tokens = [t.strip().lower() for t in only_platforms.split(",") if t.strip()]
    elif template_platforms:
        tokens = [t.strip().lower() for t in template_platforms if t.strip()]

    if not tokens:
        return DEFAULT_PLATFORM_ORDER[:]

    out: List[Tuple[str, str]] = []
    for tok in tokens:
        if tok in PLATFORM_MAP:
            out.append(PLATFORM_MAP[tok])
        else:
            # allow full names too
            tok2 = tok.replace("_", " ").strip().lower()
            if tok2 in PLATFORM_MAP:
                out.append(PLATFORM_MAP[tok2])

    return out or DEFAULT_PLATFORM_ORDER[:]


def row_value_map(block: PostBlock, platform_name: str, caption_key: str, default_image_size: str) -> Dict[str, str]:
    image_title = (block.fields.get("image_title", "") or "").strip()

    image_size = (block.fields.get("image_size", "") or "").strip()
    if not image_size:
        image_size = default_image_size or DEFAULT_IMAGE_SIZE

    image_filename = (block.fields.get("image_filename", "") or "").strip()
    if not image_filename:
        image_filename = slugify_filename(image_title)

    return {
        "Post #": str(block.post_num),
        "Platform": platform_name,
        "Caption": normalize_cell(block.fields.get(caption_key, "")),
        "Image size": normalize_cell(image_size),
        "Image Title": normalize_cell(image_title),
        "Image Filename": normalize_cell(image_filename),
        "Alt Text": normalize_cell(block.fields.get("alt_text", "")),
    }


def build_rows(blocks: List[PostBlock], headers: List[str], platforms: List[Tuple[str, str]], default_image_size: str) -> List[List[str]]:
    rows: List[List[str]] = []
    for block in blocks:
        for platform_name, caption_key in platforms:
            values = row_value_map(block, platform_name, caption_key, default_image_size)
            rows.append([values.get(h, "") for h in headers])
    return rows


def preview_rows(headers: List[str], rows: List[List[str]], max_cell_chars: int = 80):
    """
    Prints a readable preview to stderr (so it doesn't corrupt TSV stdout),
    with row numbers and column numbers.
    """
    if not rows:
        print("\n[Preview] No rows.\n", file=sys.stderr)
        return

    def clip(s: str) -> str:
        s = s or ""
        if len(s) <= max_cell_chars:
            return s
        return s[: max_cell_chars - 1] + "…"

    print("\n" + "=" * 80, file=sys.stderr)
    print("PREVIEW (not TSV) — use --edit-rows to change values", file=sys.stderr)
    print("=" * 80, file=sys.stderr)

    header_line = " | ".join([f"[{i+1}] {h}" for i, h in enumerate(headers)])
    print(header_line, file=sys.stderr)
    print("-" * 80, file=sys.stderr)

    for r_i, row in enumerate(rows, 1):
        pretty = " | ".join([clip(c) for c in row])
        print(f"Row {r_i}: {pretty}", file=sys.stderr)

    print("=" * 80 + "\n", file=sys.stderr)


def edit_rows_interactive(headers: List[str], rows: List[List[str]]) -> List[List[str]]:
    idx = 0

    def show_row(i: int):
        print("\n" + "=" * 60, file=sys.stderr)
        print(f"Row {i+1}/{len(rows)}", file=sys.stderr)
        for c, h in enumerate(headers):
            print(f"[{c+1}] {h}: {rows[i][c]}", file=sys.stderr)
        print(
            "\nCommands:\n"
            "  set <col#> <value>\n"
            "  setn <col#>   (multiline; end with single '.' line)\n"
            "  next | prev | goto <row#>\n"
            "  show\n"
            "  done\n",
            file=sys.stderr
        )

    if not rows:
        return rows

    show_row(idx)

    while True:
        cmd = input("row-edit> ").strip()
        if not cmd:
            continue
        parts = cmd.split()
        action = parts[0].lower()

        try:
            if action == "done":
                break
            elif action == "show":
                show_row(idx)
            elif action == "next":
                idx = min(idx + 1, len(rows) - 1)
                show_row(idx)
            elif action == "prev":
                idx = max(idx - 1, 0)
                show_row(idx)
            elif action == "goto" and len(parts) == 2:
                target = int(parts[1]) - 1
                if 0 <= target < len(rows):
                    idx = target
                show_row(idx)
            elif action == "set" and len(parts) >= 3:
                col = int(parts[1]) - 1
                value = " ".join(parts[2:])
                if 0 <= col < len(headers):
                    rows[idx][col] = normalize_cell(value)
                show_row(idx)
            elif action == "setn" and len(parts) == 2:
                col = int(parts[1]) - 1
                if not (0 <= col < len(headers)):
                    show_row(idx)
                    continue
                print("Enter multi-line value. End with a single '.' line:", file=sys.stderr)
                buf = []
                while True:
                    line = input()
                    if line.strip() == ".":
                        break
                    buf.append(line)
                rows[idx][col] = normalize_cell("\n".join(buf))
                show_row(idx)
            else:
                print("Unknown command.", file=sys.stderr)
        except Exception:
            print("Command failed. Try again.", file=sys.stderr)

    return rows


def to_tsv(headers: List[str], rows: List[List[str]]) -> str:
    lines = ["\t".join(headers)]
    for r in rows:
        safe = [(c or "").replace("\t", " ") for c in r]
        lines.append("\t".join(safe))
    return "\n".join(lines) + "\n"


def try_copy(text: str) -> bool:
    try:
        import pyperclip  # type: ignore
        pyperclip.copy(text)
        return True
    except Exception:
        return False


# ---------- Templates ----------
def load_template(path: str) -> dict:
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, dict):
        raise ValueError("Template must be a JSON object.")
    return data


def save_template(path: str, template: dict):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(template, f, indent=2, ensure_ascii=False)


def template_from_settings(headers: List[str], platforms_tokens: List[str], default_image_size: str) -> dict:
    return {
        "headers": headers,
        # store as tokens so it's stable (fb, buckeye, ig)
        "platforms": platforms_tokens,
        "default_image_size": default_image_size,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--headers", default=None, help='Custom headers (comma or tab separated).')
    ap.add_argument("--edit-headers", action="store_true", help="Interactively edit headers before generating rows.")
    ap.add_argument("--edit-rows", action="store_true", help="Interactively edit generated rows before export.")
    ap.add_argument("--preview", action="store_true", help="Show a preview of the generated rows.")
    ap.add_argument("--only-platforms", default=None, help="Comma list: fb,buckeye,ig (any order).")
    ap.add_argument("--default-image-size", default=None, help='Default image size (ex: "1080x1080").')
    ap.add_argument("--save-template", default=None, help="Save current settings (headers/platforms/default size) to JSON.")
    ap.add_argument("--load-template", default=None, help="Load settings from a template JSON.")
    ap.add_argument("--no-clipboard", action="store_true", help="Print TSV instead of copying to clipboard.")
    args = ap.parse_args()

    raw = sys.stdin.read()
    if not raw.strip():
        print("No input detected. Pipe in a text file or paste into stdin.", file=sys.stderr)
        sys.exit(1)

    # Start with defaults
    headers = DEFAULT_HEADERS[:]
    template_platform_tokens: Optional[List[str]] = None
    default_image_size = DEFAULT_IMAGE_SIZE

    # Load template if provided
    if args.load_template:
        try:
            t = load_template(args.load_template)
            if isinstance(t.get("headers"), list):
                headers = [str(x) for x in t["headers"] if str(x).strip()]
            if isinstance(t.get("platforms"), list):
                template_platform_tokens = [str(x) for x in t["platforms"]]
            if isinstance(t.get("default_image_size"), str) and t["default_image_size"].strip():
                default_image_size = t["default_image_size"].strip()
        except Exception as e:
            print(f"Template load failed: {e}", file=sys.stderr)
            sys.exit(1)

    # CLI overrides template
    if args.headers:
        headers = parse_headers_arg(args.headers)
    if args.default_image_size:
        default_image_size = args.default_image_size.strip() or default_image_size

    # Optional interactive header edits
    if args.edit_headers:
        headers = edit_headers_interactive(headers)

    # Parse posts
    blocks = parse_blocks(raw)
    if not blocks:
        print("No posts detected. Use 'Post 1:' and 'Facebook:' etc.", file=sys.stderr)
        sys.exit(1)

    platforms = resolve_platforms(args.only_platforms, template_platform_tokens)

    rows = build_rows(blocks, headers, platforms, default_image_size)

    if args.preview:
        preview_rows(headers, rows)

    if args.edit_rows:
        rows = edit_rows_interactive(headers, rows)
        if args.preview:
            preview_rows(headers, rows)

    # Save template if requested (store platform tokens based on selection)
    if args.save_template:
        # pick tokens from CLI if provided, else from template, else defaults
        if args.only_platforms:
            platform_tokens = [t.strip().lower() for t in args.only_platforms.split(",") if t.strip()]
        elif template_platform_tokens:
            platform_tokens = template_platform_tokens
        else:
            platform_tokens = ["fb", "buckeye", "ig"]

        template_obj = template_from_settings(headers, platform_tokens, default_image_size)
        try:
            save_template(args.save_template, template_obj)
            print(f"✅ Template saved to {args.save_template}", file=sys.stderr)
        except Exception as e:
            print(f"Template save failed: {e}", file=sys.stderr)
            sys.exit(1)

    tsv = to_tsv(headers, rows)

    if not args.no_clipboard and try_copy(tsv):
        print("✅ TSV copied to clipboard. Paste into Google Sheets.")
    else:
        print(tsv)


if __name__ == "__main__":
    main()
