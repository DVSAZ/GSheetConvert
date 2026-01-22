import json
import os
import streamlit as st

# Import the functions from sheet_formatter.py
# (This assumes your sheet_formatter.py contains these functions.)
from sheet_formatter import (
    parse_blocks,
    build_rows,
    to_tsv,
    preview_rows,  # used for display; we'll implement our own preview table too
    DEFAULT_HEADERS,
    DEFAULT_IMAGE_SIZE,
    resolve_platforms,
)

st.set_page_config(page_title="Sheets Formatter", layout="wide")

st.title("Social Content → Google Sheets Formatter")

# ---------- Template utilities ----------
TEMPLATE_DIR = "templates"
os.makedirs(TEMPLATE_DIR, exist_ok=True)

def list_templates():
    return sorted([f for f in os.listdir(TEMPLATE_DIR) if f.lower().endswith(".json")])

def load_template(filename):
    path = os.path.join(TEMPLATE_DIR, filename)
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)

def save_template(filename, data):
    path = os.path.join(TEMPLATE_DIR, filename)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)

# ---------- Sidebar controls ----------
st.sidebar.header("Settings")

templates = ["(none)"] + list_templates()
selected_template = st.sidebar.selectbox("Template", templates)

# Defaults
headers = DEFAULT_HEADERS[:]
platform_tokens = ["fb", "buckeye", "ig"]
default_image_size = DEFAULT_IMAGE_SIZE

# Load template if chosen
if selected_template != "(none)":
    t = load_template(selected_template)
    if isinstance(t.get("headers"), list):
        headers = [str(x) for x in t["headers"]]
    if isinstance(t.get("platforms"), list):
        platform_tokens = [str(x) for x in t["platforms"]]
    if isinstance(t.get("default_image_size"), str) and t["default_image_size"].strip():
        default_image_size = t["default_image_size"].strip()

# Controls
platform_choice = st.sidebar.multiselect(
    "Platforms",
    options=["fb", "buckeye", "ig"],
    default=platform_tokens,
    help="Controls which rows are generated per post."
)

default_image_size = st.sidebar.text_input("Default image size", value=default_image_size)

# Header editor (simple)
st.sidebar.subheader("Headers (output columns & order)")
header_text = st.sidebar.text_area(
    "Edit headers (one per line)",
    value="\n".join(headers),
    height=180
)
headers = [h.strip() for h in header_text.splitlines() if h.strip()]

# Save template UI
st.sidebar.subheader("Save Template")
new_template_name = st.sidebar.text_input("Template name (e.g., wtw-social.json)", value="")
if st.sidebar.button("Save current settings as template"):
    if not new_template_name.lower().endswith(".json"):
        new_template_name += ".json"
    save_template(new_template_name, {
        "headers": headers,
        "platforms": platform_choice,
        "default_image_size": default_image_size
    })
    st.sidebar.success(f"Saved to templates/{new_template_name}")

# ---------- Main input/output ----------
st.subheader("Paste your raw content")
raw = st.text_area(
    "Input",
    height=260,
    placeholder="Post 1:\nFacebook: ...\nBuckeye: ...\nInstagram: ...\nImage Title: ...\nAlt Text: ..."
)

col1, col2, col3 = st.columns([1,1,1])
do_preview = col1.checkbox("Preview rows", value=True)
generate = col2.button("Generate TSV")
col3.caption("Tip: Install pyperclip for clipboard copy (you already did).")

tsv_out = ""
rows = []

if generate:
    if not raw.strip():
        st.warning("Paste content first.")
    else:
        blocks = parse_blocks(raw)
        if not blocks:
            st.error("No posts detected. Use 'Post 1:' then 'Facebook:' etc.")
        else:
            platforms = resolve_platforms(",".join(platform_choice) if platform_choice else None, None)
            rows = build_rows(blocks, headers, platforms, default_image_size)
            tsv_out = to_tsv(headers, rows)

            st.success("TSV generated.")

# Preview table
if do_preview and rows:
    st.subheader("Preview (rows that will paste into Google Sheets)")
    # Build a table-like view
    preview_data = [dict(zip(headers, r)) for r in rows]
    st.dataframe(preview_data, use_container_width=True)

# TSV output + copy
if tsv_out:
    st.subheader("TSV Output (copy/paste into Google Sheets)")
    st.text_area("TSV", value=tsv_out, height=240)

    try:
        import pyperclip
        if st.button("Copy TSV to clipboard"):
            pyperclip.copy(tsv_out)
            st.success("Copied to clipboard ✅")
    except Exception:
        st.info("Clipboard copy not available. Install pyperclip or copy from the box above.")
