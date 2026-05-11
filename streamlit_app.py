"""Ana Blur Web — Editor de PDF para Streamlit Cloud."""
import io
import streamlit as st
import fitz
from PIL import Image, ImageDraw, ImageFilter
from streamlit_drawable_canvas import st_canvas

# ── Config ────────────────────────────────────────────────────────────────────
ZOOM       = 1.5
BLUR_SCALE = 2
MAX_W      = 860   # max canvas display width

st.set_page_config(
    page_title="Ana Blur",
    page_icon="🎨",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown("""
<style>
[data-testid="stAppViewContainer"] { background:#f5f5f7; }
[data-testid="stSidebar"]           { background:#ffffff; }
.ana-logo  { font-size:2rem; font-weight:800; color:#B40A64; letter-spacing:-1px; }
.ana-sub   { color:#6f6f74; font-size:.9rem; margin-top:-6px; }
.stButton > button[kind="primary"] {
    background:#B40A64 !important; color:#fff !important;
    border:none !important; border-radius:10px !important;
    padding:8px 22px !important; font-weight:600 !important;
}
.stButton > button { border-radius:8px !important; }
footer { visibility:hidden; }
</style>
""", unsafe_allow_html=True)

# ── Utilities ─────────────────────────────────────────────────────────────────

def load_pdf(file_bytes: bytes) -> list[Image.Image]:
    doc = fitz.open(stream=file_bytes, filetype="pdf")
    pages = []
    for page in doc:
        pix = page.get_pixmap(matrix=fitz.Matrix(ZOOM, ZOOM), alpha=False)
        pages.append(Image.frombytes("RGB", (pix.width, pix.height), pix.samples))
    doc.close()
    return pages


def apply_blur(img: Image.Image, objects: list, shape: str,
               force: int, layers: int, inv_scale: float) -> Image.Image:
    img = img.copy()
    strength = force * BLUR_SCALE
    iw, ih = img.size

    for obj in objects:
        otype = obj.get("type", "")
        if otype not in ("rect", "circle"):
            continue

        # fabric.js stores left/top as the shape origin; scale with scaleX/scaleY
        sx = obj.get("scaleX", 1)
        sy = obj.get("scaleY", 1)
        x1 = int(obj["left"]  * inv_scale)
        y1 = int(obj["top"]   * inv_scale)
        x2 = int((obj["left"]  + obj["width"]  * sx) * inv_scale)
        y2 = int((obj["top"]   + obj["height"] * sy) * inv_scale)
        x1, y1 = max(0, x1), max(0, y1)
        x2, y2 = min(iw, x2), min(ih, y2)
        if x2 <= x1 or y2 <= y1:
            continue

        region  = img.crop((x1, y1, x2, y2))
        blurred = region
        for _ in range(layers):
            blurred = blurred.filter(ImageFilter.GaussianBlur(radius=strength))

        w, h = region.size
        mask = Image.new("L", (w, h), 0)
        dr   = ImageDraw.Draw(mask)
        if shape == "Quadrado":
            dr.rectangle([0, 0, w-1, h-1], fill=255)
        elif shape == "Círculo":
            dr.ellipse([0, 0, w-1, h-1], fill=255)
        elif shape == "Diamante":
            cx, cy = w//2, h//2
            dr.polygon([(cx, 0), (w-1, cy), (cx, h-1), (0, cy)], fill=255)

        res = region.copy()
        res.paste(blurred, mask=mask)
        img.paste(res, (x1, y1))

    return img


def export_pdf(pages: list[Image.Image]) -> bytes:
    doc = fitz.open()
    for img in pages:
        iw, ih = img.size
        pw, ph = iw / ZOOM, ih / ZOOM
        pg  = doc.new_page(width=pw, height=ph)
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=95)
        pg.insert_image(fitz.Rect(0, 0, pw, ph), stream=buf.getvalue())
    out = io.BytesIO()
    doc.save(out, deflate=True)
    doc.close()
    return out.getvalue()


# ── Sidebar ───────────────────────────────────────────────────────────────────
with st.sidebar:
    st.markdown("## ⚙️ Configurações")
    shape  = st.radio("Forma do desfoque", ["Círculo", "Quadrado", "Diamante"])
    force  = st.slider("Força", 1, 10, 5)
    layers = st.slider("Camadas", 1, 10, 3)
    st.divider()
    st.caption("🔒 Seus arquivos são processados na memória do servidor e não são salvos em disco.")

# ── Header ────────────────────────────────────────────────────────────────────
st.markdown('<div class="ana-logo">Ana Blur</div>', unsafe_allow_html=True)
st.markdown('<div class="ana-sub">Selecione uma região no PDF e clique em Aplicar Desfoque</div>',
            unsafe_allow_html=True)
st.divider()

# ── Upload ────────────────────────────────────────────────────────────────────
uploaded = st.file_uploader("Selecione um PDF", type=["pdf"], label_visibility="collapsed")

if not uploaded:
    st.info("📄 Arraste um arquivo PDF aqui ou clique para selecionar")
    st.stop()

# ── Load / cache pages ────────────────────────────────────────────────────────
file_key = f"{uploaded.name}_{uploaded.size}"
if st.session_state.get("pdf_key") != file_key:
    with st.spinner("Carregando PDF…"):
        st.session_state.pages      = load_pdf(uploaded.read())
        st.session_state.undo       = []
        st.session_state.current    = 0
        st.session_state.canvas_ver = 0
        st.session_state.pdf_key    = file_key

pages = st.session_state.pages
n     = len(pages)
pg    = st.session_state.current

# ── Navigation bar ────────────────────────────────────────────────────────────
c1, c2, c3, c4, c5 = st.columns([1, 1, 2, 1, 1])
with c1:
    if st.button("◀ Anterior", disabled=(pg == 0), use_container_width=True):
        st.session_state.current -= 1
        st.session_state.canvas_ver += 1
        st.rerun()
with c2:
    if st.button("Próxima ▶", disabled=(pg == n-1), use_container_width=True):
        st.session_state.current += 1
        st.session_state.canvas_ver += 1
        st.rerun()
with c3:
    st.markdown(
        f"<div style='text-align:center;padding-top:8px;color:#6f6f74'>"
        f"<b>{pg+1}</b> / {n} páginas — {uploaded.name}</div>",
        unsafe_allow_html=True)
with c4:
    if st.button("↩ Desfazer", disabled=(len(st.session_state.undo) == 0),
                 use_container_width=True):
        pi, snap = st.session_state.undo.pop()
        st.session_state.pages[pi] = snap
        st.session_state.current   = pi
        st.session_state.canvas_ver += 1
        st.rerun()
with c5:
    pdf_bytes = export_pdf(pages)
    st.download_button(
        "💾 Baixar PDF", data=pdf_bytes,
        file_name=f"blur_{uploaded.name}", mime="application/pdf",
        use_container_width=True)

st.divider()

# ── Canvas ────────────────────────────────────────────────────────────────────
img   = pages[pg]
scale = min(1.0, MAX_W / img.width)
dw    = int(img.width  * scale)
dh    = int(img.height * scale)
disp  = img.resize((dw, dh), Image.LANCZOS) if scale < 1.0 else img

draw_mode = "circle" if shape == "Círculo" else "rect"

canvas_result = st_canvas(
    fill_color  ="rgba(180, 10, 100, 0.18)",
    stroke_width=2,
    stroke_color="#B40A64",
    background_image=disp,
    update_streamlit=True,
    width =dw,
    height=dh,
    drawing_mode=draw_mode,
    key=f"cv_{pg}_{st.session_state.canvas_ver}",
)

st.markdown("<br>", unsafe_allow_html=True)
col_apply, col_hint = st.columns([1, 4])
with col_apply:
    apply_clicked = st.button("✨ Aplicar Desfoque", type="primary", use_container_width=True)
with col_hint:
    st.markdown(
        "<span style='color:#a1a1a6;font-size:.85rem'>"
        "Desenhe uma ou mais regiões no PDF acima, depois clique em Aplicar Desfoque.</span>",
        unsafe_allow_html=True)

if apply_clicked:
    objs = (canvas_result.json_data or {}).get("objects", [])
    if not objs:
        st.warning("Desenhe pelo menos uma região no PDF antes de aplicar.")
    else:
        inv = 1.0 / scale if scale < 1.0 else 1.0
        snap = (pg, pages[pg].copy())
        st.session_state.undo.append(snap)
        if len(st.session_state.undo) > 50:
            st.session_state.undo.pop(0)
        st.session_state.pages[pg] = apply_blur(pages[pg], objs, shape, force, layers, inv)
        st.session_state.canvas_ver += 1
        st.success("Desfoque aplicado! Desenhe mais regiões ou baixe o PDF.")
        st.rerun()
