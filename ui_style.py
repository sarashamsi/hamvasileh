"""Visual layer of the Streamlit prototype: theme CSS and small HTML
components (page header, cards, chips). Kept apart from ``ui.py`` so the
pages only describe *what* to show."""
from html import escape

import streamlit as st

CSS = """
<style>
@import url('https://cdn.jsdelivr.net/gh/rastikerdar/vazirmatn@v33.003/Vazirmatn-font-face.css');

html, body, [class*="st-"], .stMarkdown, button, input, textarea, select {
  font-family: Vazirmatn, Tahoma, sans-serif !important;
}
[role="dialog"] { direction: rtl; text-align: right; }
/* keep Streamlit's icon font (otherwise icon names show up as text) */
[data-testid="stIconMaterial"], .material-symbols-rounded, [class*="material-symbols"] {
  font-family: "Material Symbols Rounded" !important;
}
[data-testid="stMainBlockContainer"], [data-testid="stSidebarContent"] {
  direction: rtl; text-align: right;
}
[data-testid="stMainBlockContainer"] { padding-top: 2rem; max-width: 1200px; }
code, pre { direction: ltr; text-align: left; }
h1, h2, h3, h4 { font-weight: 700 !important; letter-spacing: 0; }

/* ---------- sidebar ---------- */
[data-testid="stSidebar"] { background: #ffffff; border-left: 1px solid #e5e7eb; }
.hv-brand { display: flex; align-items: center; gap: .6rem; margin: -.5rem 0 1rem; }
.hv-brand .logo { font-size: 1.9rem; background: #ccfbf1; border-radius: 14px;
  width: 52px; height: 52px; display: grid; place-items: center; }
.hv-brand .name { font-size: 1.2rem; font-weight: 800; color: #0f766e; }
.hv-brand .tag { font-size: .78rem; color: #6b7280; }
[data-testid="stSidebar"] .stElementContainer:has(.stRadio),
[data-testid="stSidebar"] .stRadio,
[data-testid="stSidebar"] [data-testid="stRadioGroup"],
[data-testid="stSidebar"] [data-testid="stRadioGroup"] > div { width: 100% !important; }
[data-testid="stSidebar"] [data-testid="stRadioGroup"] { align-items: stretch !important; }
[data-testid="stSidebar"] [data-testid="stRadioGroup"] > div { gap: 2px; }
[data-testid="stSidebar"] label[data-testid="stRadioOption"] {
  width: 100% !important; margin: 0 !important; padding: .5rem .8rem;
  border-radius: 10px; cursor: pointer; transition: background .15s;
}
[data-testid="stSidebar"] label[data-testid="stRadioOption"]:hover { background: #f0fdfa; }
[data-testid="stSidebar"] label[data-testid="stRadioOption"][data-selected="true"] {
  background: #0f766e;
}
[data-testid="stSidebar"] label[data-testid="stRadioOption"][data-selected="true"] p {
  color: #fff !important; font-weight: 700;
}
[data-testid="stSidebar"] label[data-testid="stRadioOption"] > div > div:not([data-testid]) {
  display: none;            /* hide the radio circle: the menu row itself shows selection */
}
[data-testid="stSidebar"] label[data-testid="stRadioOption"] p { font-size: .95rem; }
.hv-user { background: #f9fafb; border: 1px solid #e5e7eb; border-radius: 12px;
  padding: .6rem .8rem; margin: .4rem 0 .8rem; font-size: .85rem; color: #4b5563; }

/* ---------- page header ---------- */
.hv-header { background: linear-gradient(120deg, #0f766e 0%, #14b8a6 100%);
  color: #fff; border-radius: 18px; padding: 1.3rem 1.6rem; margin-bottom: 1.4rem;
  box-shadow: 0 6px 20px rgba(15, 118, 110, .18); }
.hv-header h2 { color: #fff !important; margin: 0; font-size: 1.55rem; padding: 0; }
.hv-header p { margin: .35rem 0 0; opacity: .92; font-size: .95rem; }

/* ---------- section title ---------- */
.hv-section { font-weight: 700; font-size: 1.08rem; margin: 1.4rem 0 .6rem;
  padding-right: .6rem; border-right: 4px solid #14b8a6; }

/* ---------- cards ---------- */
[data-testid="stVerticalBlockBorderWrapper"] {
  background: #fff; border-radius: 16px !important; border-color: #e5e7eb !important;
  box-shadow: 0 1px 3px rgba(0,0,0,.04);
}
.hv-item-top { display: flex; justify-content: space-between; align-items: center; }
.hv-item-icon { font-size: 1.7rem; background: #f0fdfa; border-radius: 12px; width: 48px;
  height: 48px; display: grid; place-items: center; }
.hv-item-title { font-weight: 700; font-size: 1.05rem; margin: .6rem 0 .15rem;
  white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.hv-item-meta { color: #6b7280; font-size: .82rem; margin-bottom: .55rem; }
.hv-price { font-size: 1.15rem; font-weight: 800; color: #0f766e; }
.hv-price small { font-size: .75rem; font-weight: 400; color: #6b7280; }
.hv-muted { color: #6b7280; font-size: .85rem; }
.hv-desc { color: #374151; font-size: .88rem; min-height: 2.6em; line-height: 1.6; }

/* ---------- chips ---------- */
.hv-chip { display: inline-block; padding: .12rem .6rem; border-radius: 999px;
  font-size: .75rem; font-weight: 600; margin-left: .25rem; white-space: nowrap; }
.hv-chip.teal { background: #ccfbf1; color: #115e59; }
.hv-chip.green { background: #dcfce7; color: #166534; }
.hv-chip.amber { background: #fef3c7; color: #92400e; }
.hv-chip.red { background: #fee2e2; color: #991b1b; }
.hv-chip.blue { background: #dbeafe; color: #1e40af; }
.hv-chip.gray { background: #f3f4f6; color: #374151; }
.hv-chip.purple { background: #ede9fe; color: #5b21b6; }

/* ---------- metrics ---------- */
[data-testid="stMetric"] { background: #fff; border: 1px solid #e5e7eb; border-radius: 14px;
  padding: .8rem 1rem; }
[data-testid="stMetricLabel"] p { color: #6b7280 !important; font-size: .82rem !important; }
[data-testid="stMetricValue"] { font-size: 1.35rem !important; font-weight: 800;
  color: #111827; }
[data-testid="stMetricValue"] p, [data-testid="stMetricValue"] > div {
  white-space: normal !important; overflow: visible !important; text-overflow: clip !important;
  word-break: keep-all; line-height: 1.35; }

/* ---------- misc ---------- */
.stButton button, .stDownloadButton button, .stFormSubmitButton button {
  border-radius: 10px; font-weight: 600; }
.hv-empty { text-align: center; color: #9ca3af; padding: 1.6rem 0; font-size: .95rem; }
.hv-empty .big { font-size: 2.2rem; display: block; margin-bottom: .3rem; }
.hv-row { display: flex; justify-content: space-between; align-items: center;
  padding: .55rem 0; border-bottom: 1px dashed #e5e7eb; font-size: .92rem; }
.hv-row:last-child { border-bottom: none; }
.hv-cal { display: flex; gap: 3px; flex-wrap: wrap; direction: rtl; }
.hv-cal span { width: 30px; height: 30px; border-radius: 8px; display: grid;
  place-items: center; font-size: .72rem; }
.hv-cal .free { background: #dcfce7; } .hv-cal .booked { background: #fecaca; }
.hv-cal .blackout { background: #e5e7eb; }
.hv-badge { text-align: center; padding: .7rem .4rem; border-radius: 14px;
  border: 1px solid #e5e7eb; background: #fff; height: 100%; }
.hv-badge.locked { opacity: .45; filter: grayscale(1); }
.hv-badge .icon { font-size: 1.8rem; }
.hv-badge .name { font-weight: 700; font-size: .9rem; margin-top: .2rem; }
.hv-badge .desc { color: #6b7280; font-size: .74rem; }
.hv-msg { padding: .45rem .75rem; border-radius: 12px; margin: .25rem 0; max-width: 85%;
  font-size: .9rem; }
.hv-msg.me { background: #ccfbf1; margin-right: auto; }
.hv-msg.other { background: #f3f4f6; margin-left: auto; }
.hv-rank { display: flex; align-items: center; gap: .6rem; padding: .45rem 0;
  border-bottom: 1px solid #f3f4f6; }
.hv-rank .pos { width: 28px; height: 28px; border-radius: 50%; background: #f0fdfa;
  color: #0f766e; display: grid; place-items: center; font-weight: 800; font-size: .85rem; }
.hv-rank .who { flex: 1; } .hv-rank .score { color: #0f766e; font-weight: 700; }
</style>
"""


def apply_theme() -> None:
    st.markdown(CSS, unsafe_allow_html=True)


def html(markup: str) -> None:
    st.markdown(markup, unsafe_allow_html=True)


def page_header(title: str, subtitle: str = "") -> None:
    sub = f"<p>{escape(subtitle)}</p>" if subtitle else ""
    html(f'<div class="hv-header"><h2>{escape(title)}</h2>{sub}</div>')


def section(title: str) -> None:
    html(f'<div class="hv-section">{escape(title)}</div>')


def chip(text: str, color: str = "gray") -> str:
    return f'<span class="hv-chip {color}">{escape(text)}</span>'


def empty(message: str, icon: str = "📭") -> None:
    html(f'<div class="hv-empty"><span class="big">{icon}</span>{escape(message)}</div>')


def row(left: str, right: str = "") -> str:
    """One list line; arguments are already-escaped HTML."""
    return f'<div class="hv-row"><span>{left}</span><span>{right}</span></div>'


def brand() -> None:
    html('<div class="hv-brand"><div class="logo">🧰</div><div>'
         '<div class="name">هم وسیله هست</div>'
         '<div class="tag">اجارهٔ وسایل دسته‌دوم در دانشگاه</div></div></div>')
