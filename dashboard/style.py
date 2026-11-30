"""Atlas dashboard theme.

Research-terminal visual system: editorial dark hero, glass cards, hairline
borders, Manrope display type, tabular monospace numbers and Atlas red/gold
accents. ``theme_css("auto")`` follows the OS light/dark preference via
``prefers-color-scheme``; ``light``/``dark`` are manual overrides.
"""

CSS = """
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Manrope:wght@400;500;600;700;800&family=Inter:wght@300;400;500;600;700&family=JetBrains+Mono:wght@400;500;600&display=swap" rel="stylesheet">

<style>
:root {
  --js-bg:        #f6f7f9;
  --js-panel:     #ffffff;
  --js-panel-2:   #eef1f5;
  --js-panel-3:   #f9fafb;
  --js-border:    #e2e6ec;
  --js-border-2:  #d2d8e1;
  --js-text:      #12161d;
  --js-muted:     #6b7280;
  --js-red:       #d0001d;
  --js-red-dim:   #950014;
  --js-red-soft:  #fff1f3;
  --js-green:     #0f9d58;
  --js-gold:      #c9a227;
  --js-blue:      #2563eb;
  --js-mono: "JetBrains Mono", "SFMono-Regular", Menlo, Consolas, monospace;
  --js-sans: "Inter", -apple-system, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
  --js-display: "Manrope", "Inter", -apple-system, "Segoe UI", sans-serif;
  --js-radius: 12px;
  --js-shadow: 0 2px 10px rgba(16, 24, 40, .045);
  --js-shadow-hover: 0 12px 30px rgba(16, 24, 40, .10);
}

/* ---------- base ---------- */
html { scroll-behavior: smooth; }
html, body, [class*="css"], .stMarkdown, .stText { font-family: var(--js-sans); }
.stApp {
  background:
    radial-gradient(1100px 520px at 12% -8%, #fff1f2 0%, transparent 58%),
    radial-gradient(900px 460px at 96% 0%, #f4f0e2 0%, transparent 55%),
    var(--js-bg);
  color: var(--js-text);
}
.block-container { padding-top: 2.0rem; padding-bottom: 4rem; max-width: 1280px; }

p, li, span, label { color: var(--js-text); }
[data-testid="stCaption"], .stCaption, small { color: var(--js-muted); }
a { color: var(--js-red); }
a:hover { color: var(--js-red-dim); }

/* anchor targets clear the fixed top rule */
[id^="atlas-"] { scroll-margin-top: 84px; }

/* ---------- hero ---------- */
.atlas-hero {
  position: relative; overflow: hidden;
  display: flex; justify-content: space-between; align-items: flex-end; gap: 28px;
  padding: 30px 34px 28px;
  border-radius: 20px;
  border: 1px solid rgba(255, 255, 255, .10);
  color: #fff;
  background:
    radial-gradient(860px 420px at 92% -30%, rgba(208, 0, 29, .55), transparent 62%),
    radial-gradient(720px 360px at 2% 130%, rgba(201, 162, 39, .20), transparent 58%),
    linear-gradient(132deg, #090e16 0%, #111a26 54%, #1c0a10 100%);
  box-shadow: 0 26px 70px rgba(9, 15, 24, .22), inset 0 1px 0 rgba(255,255,255,.06);
}
.atlas-hero::after {
  content: ""; position: absolute; inset: 0; pointer-events: none; opacity: .34;
  background-image:
    linear-gradient(rgba(255,255,255,.055) 1px, transparent 1px),
    linear-gradient(90deg, rgba(255,255,255,.055) 1px, transparent 1px);
  background-size: 42px 42px;
  mask-image: linear-gradient(125deg, #000 0%, transparent 72%);
  -webkit-mask-image: linear-gradient(125deg, #000 0%, transparent 72%);
}
.atlas-hero > * { position: relative; z-index: 1; }
.atlas-hero-main { min-width: 0; }
.atlas-eyebrow {
  display: flex; align-items: center; gap: 9px;
  font: 600 .67rem/1 var(--js-sans); letter-spacing: .22em; text-transform: uppercase;
  color: rgba(255,255,255,.60);
}
.atlas-dot {
  width: 7px; height: 7px; border-radius: 50%; background: #ff4d5f;
  box-shadow: 0 0 0 4px rgba(255,77,95,.16);
  animation: atlasPulse 2.4s ease-in-out infinite;
}
.atlas-title {
  font-family: var(--js-display);
  font-size: 2.45rem; font-weight: 800; letter-spacing: -.035em; line-height: 1.02;
  color: #fff; margin: 12px 0 8px;
}
.atlas-sub {
  max-width: 690px; color: rgba(255,255,255,.74);
  font-size: .94rem; line-height: 1.62;
}
.atlas-sub strong { color: #fff; font-weight: 600; }
.atlas-desc {
  margin-top: 3px; color: rgba(255,255,255,.64) !important;
  font-size: .88rem; line-height: 1.58; max-width: 720px;
}
.atlas-badges { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 18px; }
.atlas-badge {
  display: inline-flex; align-items: center; gap: 5px;
  padding: 6px 11px; border-radius: 999px;
  border: 1px solid rgba(255,255,255,.14);
  background: rgba(255,255,255,.065);
  color: rgba(255,255,255,.88);
  font-size: .72rem; font-weight: 600; letter-spacing: .025em;
  backdrop-filter: blur(8px); -webkit-backdrop-filter: blur(8px);
}
.atlas-badge b { color: #ffd166; font-weight: 700; }
.atlas-hero-side { flex: none; text-align: right; padding-bottom: 2px; }
.atlas-mark { width: 58px; height: 64px; display: inline-block;
  filter: drop-shadow(0 10px 22px rgba(208,0,29,.40)); }
.atlas-side-label {
  margin-top: 12px; color: rgba(255,255,255,.50);
  font: 600 .60rem/1.5 var(--js-sans); letter-spacing: .18em; text-transform: uppercase;
}
.atlas-side-label strong { display: block; color: #fff; font-size: .80rem; letter-spacing: .08em; }
.atlas-lang-label {
  text-align: right; padding-bottom: .55rem;
  font: 700 .66rem/1 var(--js-sans); letter-spacing: .14em;
  text-transform: uppercase; color: var(--js-muted);
}
@media (max-width: 860px) {
  .atlas-hero { flex-direction: column; align-items: flex-start; padding: 24px; gap: 16px; }
  .atlas-hero-side { display: none; }
  .atlas-title { font-size: 2.0rem; }
  .atlas-sub { font-size: .90rem; }
}
@keyframes atlasPulse {
  0%, 100% { box-shadow: 0 0 0 4px rgba(255,77,95,.14); opacity: .88; }
  50%      { box-shadow: 0 0 0 7px rgba(255,77,95,.04); opacity: 1; }
}
@media (prefers-reduced-motion: reduce) {
  .atlas-dot { animation: none; }
  html { scroll-behavior: auto; }
}

/* ---------- headers ---------- */
h1, h2, h3, h4 {
  font-family: var(--js-display); color: var(--js-text);
  letter-spacing: -.02em;
}
h1 { font-weight: 800; font-size: 2.05rem; }
h2 { font-weight: 700; }
h3 { font-weight: 650; }
.stSubheader {
  font-family: var(--js-sans);
  font-size: .78rem; font-weight: 700; letter-spacing: .145em; text-transform: uppercase;
  color: var(--js-text); padding-bottom: .55rem; margin-bottom: 1.0rem;
  border-bottom: 1px solid var(--js-border); position: relative;
}
.stSubheader::before {
  content: ""; display: inline-block; width: 10px; height: 10px;
  background: linear-gradient(135deg, var(--js-red), #ff5a6b);
  margin-right: .60rem; vertical-align: -1px;
  clip-path: polygon(25% 0, 75% 0, 100% 50%, 75% 100%, 25% 100%, 0 50%);
  box-shadow: 0 0 0 3px var(--js-red-soft);
}

/* ---------- metric cards ---------- */
[data-testid="stMetric"] {
  position: relative; overflow: hidden;
  background: linear-gradient(180deg, #fff 0%, #fcfcfd 100%);
  border: 1px solid var(--js-border);
  border-radius: var(--js-radius);
  padding: 17px 18px 15px;
  box-shadow: var(--js-shadow);
  transition: transform .16s ease, box-shadow .16s ease, border-color .16s ease;
}
[data-testid="stMetric"]::before {
  content: ""; position: absolute; top: 0; left: 0; right: 0; height: 3px;
  background: linear-gradient(90deg, var(--js-red) 0%, #ff5a6b 45%, var(--js-gold) 100%);
  opacity: .85;
}
[data-testid="stMetric"]:hover {
  transform: translateY(-2px); border-color: var(--js-border-2);
  box-shadow: var(--js-shadow-hover);
}
[data-testid="stMetricLabel"] {
  color: var(--js-muted); font-size: .68rem; font-weight: 700;
  text-transform: uppercase; letter-spacing: .10em;
}
[data-testid="stMetricValue"] {
  font-family: var(--js-mono); font-size: 1.52rem; font-weight: 600;
  color: var(--js-text); font-variant-numeric: tabular-nums; letter-spacing: -.03em;
}
[data-testid="stMetricDelta"] { font-family: var(--js-mono); font-size: .80rem; }
[data-testid="stMetricDelta"] svg { display: none; }

/* ---------- tables ---------- */
[data-testid="stDataFrame"] {
  border: 1px solid var(--js-border); border-radius: var(--js-radius);
  overflow: hidden; box-shadow: var(--js-shadow); background: #fff;
}
[data-testid="stDataFrame"] [role="columnheader"] {
  background: #f3f5f8 !important; color: #59616d !important;
  text-transform: uppercase; letter-spacing: .055em; font-size: .67rem !important;
  font-weight: 700 !important;
}
[data-testid="stDataFrame"] [role="gridcell"] {
  font-family: var(--js-mono); font-size: .79rem;
  font-variant-numeric: tabular-nums;
}
[data-testid="stDataFrame"] [role="row"]:nth-child(even) [role="gridcell"] {
  background: #fafbfc;
}
[data-testid="stTable"] th {
  color: var(--js-muted); font-weight: 700; text-transform: uppercase;
  font-size: .68rem; letter-spacing: .06em; font-family: var(--js-sans);
}

/* Markdown report: keep tables and chart images in the same visual language. */
.stMarkdown table {
  width: 100%; border-collapse: collapse; margin: 12px 0 18px;
  font-size: .82rem; border: 1px solid var(--js-border);
  border-radius: 10px; overflow: hidden;
}
.stMarkdown table th {
  background: #f3f5f8; color: #59616d; font-weight: 700;
  text-transform: uppercase; letter-spacing: .05em; font-size: .67rem;
  padding: 8px 10px; text-align: right; border-bottom: 1px solid var(--js-border);
}
.stMarkdown table td {
  padding: 7px 10px; border-bottom: 1px solid #eef1f5;
  font-family: var(--js-mono); font-variant-numeric: tabular-nums;
  text-align: right;
}
.stMarkdown table th:first-child, .stMarkdown table td:first-child { text-align: left; }
.stMarkdown table tr:nth-child(even) td { background: #fafbfc; }
.stMarkdown img {
  display: block; max-width: 100%; height: auto; margin: 16px auto;
  border: 1px solid var(--js-border); border-radius: 10px;
  box-shadow: 0 4px 16px rgba(16,24,40,.055); background: #fff;
}
.stMarkdown blockquote {
  border-left: 3px solid var(--js-gold); background: #fffdf6;
  padding: 8px 14px; color: #555d69; border-radius: 0 8px 8px 0;
}
[data-testid="stVegaLiteChart"], .stVegaLiteChart {
  background: #fff; border: 1px solid var(--js-border);
  border-radius: 10px; padding: 8px; box-shadow: var(--js-shadow);
}

/* ---------- buttons ---------- */
.stButton > button, .stDownloadButton > button {
  border-radius: 9px; min-height: 2.35rem;
  background: #fff; color: var(--js-text);
  border: 1px solid var(--js-border-2);
  font-weight: 600; font-size: .84rem; letter-spacing: .005em;
  box-shadow: 0 1px 2px rgba(16,24,40,.035);
  transition: transform .14s ease, border-color .14s ease, box-shadow .14s ease,
              background .14s ease, color .14s ease;
}
.stButton > button:hover, .stDownloadButton > button:hover {
  border-color: var(--js-red); color: var(--js-red);
  transform: translateY(-1px); box-shadow: 0 6px 16px rgba(208,0,29,.10);
}
.stButton > button:focus-visible, .stDownloadButton > button:focus-visible,
input:focus-visible, textarea:focus-visible,
[data-baseweb="select"] > div:focus-within {
  outline: 3px solid rgba(208, 0, 29, .16); outline-offset: 1px;
}
.stButton > button[kind="primary"], button[data-testid="baseButton-primary"] {
  background: linear-gradient(135deg, #e00020 0%, #a60016 100%);
  color: #fff; border-color: transparent;
  box-shadow: 0 8px 22px rgba(208,0,29,.22);
}
.stButton > button[kind="primary"]:hover {
  background: linear-gradient(135deg, #f00024 0%, #b80019 100%);
  color: #fff; box-shadow: 0 10px 26px rgba(208,0,29,.28);
}
.stDownloadButton > button::before {
  content: "↓"; display: inline-block; margin-right: 6px;
  font-family: var(--js-mono); font-weight: 600; color: var(--js-red);
}

/* ---------- inputs ---------- */
.stTextInput input, .stNumberInput input, .stTextArea textarea,
[data-baseweb="select"] > div, [data-baseweb="input"] {
  background: #fff; border: 1px solid var(--js-border-2);
  border-radius: 8px; color: var(--js-text);
  transition: border-color .14s ease, box-shadow .14s ease;
}
.stTextInput input:focus, .stNumberInput input:focus, .stTextArea textarea:focus {
  border-color: var(--js-red); box-shadow: 0 0 0 3px rgba(208,0,29,.10);
}
label, .stSlider label {
  color: #555d69; font-size: .78rem; font-weight: 600; letter-spacing: .01em;
}
[data-baseweb="slider"] [role="slider"] { box-shadow: 0 0 0 3px rgba(208,0,29,.12); }

/* ---------- sidebar ---------- */
[data-testid="stSidebar"] {
  background:
    radial-gradient(420px 260px at 50% 0%, #ffffff 0%, transparent 75%),
    linear-gradient(180deg, #f0f3f7 0%, #e9edf3 100%);
  border-right: 1px solid var(--js-border);
}
[data-testid="stSidebar"] .block-container { padding-top: 1.5rem; }
[data-testid="stSidebar"] hr { margin: 1.2rem 0; }
[data-testid="stSidebar"] a[href^="#atlas-"] {
  display: flex; align-items: center; gap: 8px;
  padding: 8px 11px; margin: 4px 0;
  border: 1px solid var(--js-border); border-radius: 9px;
  background: rgba(255,255,255,.72);
  color: #3d4550; text-decoration: none;
  font-size: .79rem; font-weight: 600;
  transition: all .14s ease;
}
[data-testid="stSidebar"] a[href^="#atlas-"]::before {
  content: "→"; color: var(--js-red); font-family: var(--js-mono); font-size: .72rem;
}
[data-testid="stSidebar"] a[href^="#atlas-"]:hover {
  border-color: rgba(208,0,29,.35); color: var(--js-red);
  background: #fff; transform: translateX(2px);
  box-shadow: 0 4px 12px rgba(16,24,40,.06);
}
[data-testid="stSidebar"] .stButton > button { width: 100%; }

/* ---------- expander ---------- */
[data-testid="stExpander"] {
  background: #fff; border: 1px solid var(--js-border);
  border-radius: var(--js-radius); box-shadow: var(--js-shadow);
  overflow: hidden; margin-bottom: .5rem;
  transition: border-color .14s ease, box-shadow .14s ease;
}
[data-testid="stExpander"]:hover {
  border-color: var(--js-border-2); box-shadow: 0 8px 24px rgba(16,24,40,.06);
}
[data-testid="stExpander"] summary {
  color: var(--js-text); font-weight: 650; font-size: .86rem;
  padding: .78rem .95rem;
}
[data-testid="stExpander"] summary:hover { color: var(--js-red); }
[data-testid="stExpander"] summary svg { color: var(--js-muted); }

/* ---------- alerts ---------- */
[data-testid="stAlert"] {
  border-radius: 10px; border: 1px solid var(--js-border);
  border-left: 4px solid var(--js-border-2);
  box-shadow: 0 1px 3px rgba(16,24,40,.04);
}
[data-testid="stAlert"]:has([data-testid="stAlertContentWarning"]) {
  border-left-color: var(--js-gold); background: #fffdf5;
}
[data-testid="stAlert"]:has([data-testid="stAlertContentError"]) {
  border-left-color: var(--js-red); background: #fff8f9;
}
[data-testid="stAlert"]:has([data-testid="stAlertContentSuccess"]) {
  border-left-color: var(--js-green); background: #f7fdf9;
}
[data-testid="stAlert"]:has([data-testid="stAlertContentInfo"]) {
  border-left-color: var(--js-blue); background: #f7faff;
}

/* ---------- misc ---------- */
hr { border: none; border-top: 1px solid var(--js-border); margin: 1.7rem 0; opacity: 1; }
.stApp::before {
  content: ""; display: block; height: 3px; width: 100%;
  background: linear-gradient(90deg, var(--js-red) 0%, #ff5a6b 42%, var(--js-gold) 100%);
  position: fixed; top: 0; left: 0; z-index: 999;
}
::-webkit-scrollbar { width: 9px; height: 9px; }
::-webkit-scrollbar-track { background: transparent; }
::-webkit-scrollbar-thumb { background: #cfd5de; border-radius: 6px; border: 2px solid var(--js-bg); }
::-webkit-scrollbar-thumb:hover { background: #aeb6c2; }

/* Streamlit toolbar/header should not compete with the hero */
[data-testid="stHeader"] { background: transparent; }
[data-testid="stDeployButton"],
[data-testid="stHeader"] button[kind="header"],
[data-testid="stBaseButton-header"] { display: none !important; }

@media (max-width: 760px) {
  .block-container { padding-left: 1rem; padding-right: 1rem; padding-top: 1.2rem; }
  [data-testid="stMetricValue"] { font-size: 1.28rem; }
  [data-testid="stMetric"] { padding: 14px 14px 12px; }
}
</style>
"""

DARK_CSS = """
<style>
:root {
  --js-bg:        #070b12;
  --js-panel:     #0e1622;
  --js-panel-2:   #090e16;
  --js-panel-3:   #121c2a;
  --js-border:    #1c2939;
  --js-border-2:  #2c3d54;
  --js-text:      #e7eef9;
  --js-muted:     #8a98ac;
  --js-red:       #ff3b4f;
  --js-red-dim:   #d31b31;
  --js-red-soft:  rgba(255, 59, 79, .12);
  --js-green:     #2dd4bf;
  --js-gold:      #ffd166;
  --js-blue:      #4cc9f0;
  --js-shadow:    0 6px 24px rgba(0, 0, 0, .28);
  --js-shadow-hover: 0 18px 48px rgba(0, 0, 0, .42);
}

/* ambient tech canvas */
.stApp {
  background:
    radial-gradient(1100px 620px at 12% -10%, rgba(255, 59, 79, .12) 0%, transparent 60%),
    radial-gradient(1000px 540px at 98% -5%, rgba(76, 201, 240, .09) 0%, transparent 58%),
    radial-gradient(800px 500px at 0% 105%, rgba(255, 209, 102, .045) 0%, transparent 60%),
    linear-gradient(rgba(255,255,255,.022) 1px, transparent 1px),
    linear-gradient(90deg, rgba(255,255,255,.022) 1px, transparent 1px),
    #070b12;
  background-size: auto, auto, auto, 46px 46px, 46px 46px, auto;
  color: var(--js-text);
}
p, li, span, label { color: var(--js-text); }
[data-testid="stCaption"], .stCaption, small { color: var(--js-muted); }
a { color: #ff6575; }
a:hover { color: #ffd166; }

h1, h2, h3, h4 { color: #f3f7fd; }
.stSubheader { color: #eef4fc; border-bottom-color: var(--js-border); }

/* glass metric cards */
[data-testid="stMetric"] {
  background:
    linear-gradient(180deg, rgba(255,255,255,.045), rgba(255,255,255,.012)),
    rgba(12, 19, 30, .74);
  border: 1px solid rgba(120, 160, 210, .16);
  box-shadow: 0 1px 0 rgba(255,255,255,.05) inset, var(--js-shadow);
  backdrop-filter: blur(12px);
  -webkit-backdrop-filter: blur(12px);
}
[data-testid="stMetric"]::before {
  background: linear-gradient(90deg, #ff3b4f 0%, #ff7a8a 38%, #4cc9f0 100%);
}
[data-testid="stMetric"]:hover { border-color: rgba(255, 59, 79, .45); box-shadow: var(--js-shadow-hover); }
[data-testid="stMetricLabel"] { color: #93a1b5; }
[data-testid="stMetricValue"] { color: #f8fbff; }

/* tables / data grid */
[data-testid="stDataFrame"] {
  background: transparent;
  border: 0 !important;
  box-shadow: none !important;
  filter: invert(.92) hue-rotate(180deg);
}
[data-testid="stDataFrame"] [role="columnheader"] {
  background: #121d2b !important; color: #9fb0c6 !important;
}
[data-testid="stDataFrame"] [role="gridcell"] { color: #d9e4f2; }
[data-testid="stDataFrame"] [role="row"]:nth-child(even) [role="gridcell"] {
  background: #0a111b;
}
[data-testid="stTable"] th { color: #9fb0c6; }

/* controls */
.stButton > button, .stDownloadButton > button {
  background: rgba(17, 27, 41, .88); color: #e8eef8;
  border-color: #2c3d54;
  box-shadow: 0 1px 0 rgba(255,255,255,.05) inset;
}
.stButton > button:hover, .stDownloadButton > button:hover {
  color: #ff8c98; border-color: rgba(255, 59, 79, .6);
  box-shadow: 0 8px 22px rgba(255, 59, 79, .12);
}
.stButton > button[kind="primary"], button[data-testid="baseButton-primary"] {
  background: linear-gradient(135deg, #ff3b4f 0%, #9e0c22 100%);
  color: #fff;
  box-shadow: 0 10px 30px rgba(255, 59, 79, .28);
}
.stButton > button[kind="primary"]:hover {
  background: linear-gradient(135deg, #ff5567 0%, #bd1129 100%);
  color: #fff;
}
.stDownloadButton > button::before { color: #ff7a8a; }

.stTextInput input, .stNumberInput input, .stTextArea textarea,
[data-baseweb="select"] > div, [data-baseweb="input"] {
  background: #0b131e; color: #e8eef8; border-color: #26374d;
}
[data-testid="stNumberInput"] button,
[data-testid="stNumberInputStepDown"],
[data-testid="stNumberInputStepUp"] {
  background: #0b131e !important; color: #dfe8f4 !important;
  border-color: #26374d !important;
}
[data-testid="stNumberInput"] button:hover {
  background: #17263a !important; color: #fff !important;
}
[data-testid="stNumberInputContainer"] > div > div {
  background: #0b131e !important; color: #e8eef8 !important;
  border-color: #26374d !important;
}
[data-testid="stNumberInputContainer"] input {
  background: transparent !important; color: #e8eef8 !important;
}
.stTextInput input:focus, .stNumberInput input:focus, .stTextArea textarea:focus {
  border-color: rgba(255, 59, 79, .8);
  box-shadow: 0 0 0 3px rgba(255, 59, 79, .14);
}
label, .stSlider label { color: #a7b6ca; }
[data-baseweb="select"] [role="button"] { color: #e8eef8; }
[data-baseweb="popover"] [role="listbox"],
[data-baseweb="menu"] {
  background: #0e1825; border-color: #26374d;
}
[data-baseweb="menu"] [role="option"] { color: #dfe8f4; }
[data-baseweb="menu"] [role="option"]:hover { background: #18283b; }

/* sidebar */
[data-testid="stSidebar"] {
  background:
    radial-gradient(420px 260px at 50% 0%, rgba(255, 59, 79, .10) 0%, transparent 75%),
    linear-gradient(180deg, #0b121d 0%, #080d15 100%);
  border-right-color: rgba(120, 160, 210, .14);
}
[data-testid="stSidebar"] h1,
[data-testid="stSidebar"] h2,
[data-testid="stSidebar"] h3,
[data-testid="stSidebar"] .stSubheader { color: #f3f7fd !important; }
[data-testid="stSidebar"] p,
[data-testid="stSidebar"] li,
[data-testid="stSidebar"] label { color: #dbe6f3; }
[data-testid="stSidebar"] a[href^="#atlas-"] {
  background: rgba(14, 23, 36, .72); border-color: #223247; color: #c3d0e0;
}
[data-testid="stSidebar"] a[href^="#atlas-"]:hover {
  background: #111d2c; border-color: rgba(255, 59, 79, .5); color: #ff8c98;
  box-shadow: 0 6px 18px rgba(0,0,0,.22);
}

/* expander shells */
[data-testid="stExpander"] {
  background: rgba(13, 21, 33, .72);
  border-color: rgba(120, 160, 210, .16);
  box-shadow: 0 1px 0 rgba(255,255,255,.035) inset, var(--js-shadow);
  backdrop-filter: blur(10px);
  -webkit-backdrop-filter: blur(10px);
}
[data-testid="stExpander"]:hover { border-color: rgba(120, 160, 210, .30); }
[data-testid="stExpander"] summary { color: #e6edf7; }
[data-testid="stExpander"] summary:hover { color: #ff8c98; }
[data-testid="stExpander"] summary svg { color: #8a98ac; }

/* alerts */
[data-testid="stAlert"] {
  background: rgba(13, 21, 33, .82); border-color: rgba(120,160,210,.16);
  color: #e6edf7; box-shadow: 0 1px 0 rgba(255,255,255,.035) inset;
}
[data-testid="stAlert"]:has([data-testid="stAlertContentWarning"]) {
  border-left-color: #ffd166; background: rgba(60, 48, 12, .28);
}
[data-testid="stAlert"]:has([data-testid="stAlertContentError"]) {
  border-left-color: #ff3b4f; background: rgba(66, 12, 22, .30);
}
[data-testid="stAlert"]:has([data-testid="stAlertContentSuccess"]) {
  border-left-color: #2dd4bf; background: rgba(8, 46, 43, .28);
}
[data-testid="stAlert"]:has([data-testid="stAlertContentInfo"]) {
  border-left-color: #4cc9f0; background: rgba(9, 36, 52, .30);
}
[data-testid="stAlertContainer"] {
  background: transparent !important; color: #e6edf7 !important;
}
[data-testid^="stAlertContent"] { color: #e6edf7 !important; }
[data-testid^="stAlertContent"] * { color: #e6edf7 !important; }

/* markdown report on dark canvas */
.stMarkdown { color: #dfe8f4; }
.stMarkdown p, .stMarkdown li { color: #dfe8f4; }
.stMarkdown table {
  border-color: rgba(120,160,210,.18); background: rgba(12,19,30,.62);
}
.stMarkdown table th {
  background: #121e2d; color: #a9b9cd; border-bottom-color: #223247;
}
.stMarkdown table td { color: #dbe6f3; border-bottom-color: #1a2738; }
.stMarkdown table tr:nth-child(even) td { background: rgba(255,255,255,.025); }
.stMarkdown img {
  background: #fff; border-color: rgba(120,160,210,.22);
  box-shadow: 0 10px 30px rgba(0,0,0,.35);
}
.stMarkdown blockquote {
  background: rgba(50, 40, 12, .24); border-left-color: #ffd166; color: #cbd7e6;
}
.stMarkdown code { background: #111c2a; color: #ffb3bc; }
.stMarkdown pre { background: #0b131e; border: 1px solid #223247; }
.stImage img { border-radius: 10px; border: 1px solid rgba(120,160,210,.22); background: #fff; }

/* upload / toggles / misc */
[data-testid="stFileUploaderDropzone"] {
  background: rgba(13,21,33,.72); border-color: #26374d; color: #cbd7e6;
}
[data-testid="stFileUploaderDropzone"] button { color: #e8eef8; }
hr { border-top-color: #1c2939; }
::-webkit-scrollbar-thumb { background: #26374d; border-color: #070b12; }
::-webkit-scrollbar-thumb:hover { background: #3a4f68; }
.stApp::before {
  background: linear-gradient(90deg, #ff3b4f 0%, #ff7a8a 38%, #4cc9f0 72%, #ffd166 100%);
  box-shadow: 0 0 22px rgba(255, 59, 79, .35);
}
[data-testid="stHeader"] { background: transparent; }
</style>
"""


AUTO_DARK_CSS = DARK_CSS.replace(
    "<style>", "<style>@media (prefers-color-scheme: dark) {", 1
).replace("</style>", "}</style>", 1)


def theme_css(theme: str = "auto") -> str:
    """Return light base plus dark overrides (fixed or system-following)."""
    if theme == "dark":
        return CSS + DARK_CSS
    if theme == "auto":
        return CSS + AUTO_DARK_CSS
    return CSS