"""
Script to generate executive light-themed presentation for Sprint 4 (Week 5).
Saved to: project_details/progress_reports/decks/week5.pptx
"""
import os
import sys
from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN
from pptx.enum.shapes import MSO_SHAPE

# ---------------------------------------------------------------------------
# COLOR PALETTE: Executive Modern Light Theme
# ---------------------------------------------------------------------------
COLOR_BG = RGBColor(248, 250, 252)          # Slate 50 (#F8FAFC) - crisp light canvas
COLOR_CARD = RGBColor(255, 255, 255)        # Pure White (#FFFFFF) - elevated surface
COLOR_CARD_BORDER = RGBColor(226, 232, 240) # Slate 200 (#E2E8F0) - subtle outline
COLOR_TEXT_HEAD = RGBColor(15, 23, 42)      # Slate 900 (#0F172A) - rich primary title
COLOR_TEXT_BODY = RGBColor(51, 65, 85)      # Slate 700 (#334155) - readable body
COLOR_TEXT_MUTED = RGBColor(100, 116, 139)  # Slate 500 (#64748B) - secondary text
COLOR_PRIMARY_AZURE = RGBColor(2, 132, 199) # Azure Blue (#0284C7)
COLOR_ACCENT_SKY = RGBColor(3, 105, 161)    # Sky 700 (#0369A1)

COLOR_SUCCESS = RGBColor(16, 185, 129)      # Emerald (#10B981)
COLOR_SUCCESS_BG = RGBColor(236, 253, 245)  # Emerald 50 (#ECFDF5)
COLOR_SUCCESS_TEXT = RGBColor(4, 120, 87)   # Emerald 700 (#047857)

COLOR_WARNING = RGBColor(217, 119, 6)       # Amber 600 (#D97706)
COLOR_WARNING_BG = RGBColor(254, 243, 199)  # Amber 100 (#FEF3C7)
COLOR_WARNING_TEXT = RGBColor(180, 83, 9)   # Amber 700 (#B45309)

COLOR_CHIP_BG = RGBColor(224, 242, 254)     # Sky 100 (#E0F2FE)
COLOR_CHIP_TEXT = RGBColor(3, 105, 161)     # Sky 700 (#0369A1)


def set_slide_background(slide, prs):
    bg = slide.shapes.add_shape(
        MSO_SHAPE.RECTANGLE, Inches(0), Inches(0), prs.slide_width, prs.slide_height
    )
    bg.fill.solid()
    bg.fill.fore_color.rgb = COLOR_BG
    bg.line.fill.background()
    return bg


def add_header(slide, kicker: str, title: str, subtitle: str, slide_num: int, total_slides: int = 4):
    # Top accent line
    top_line = slide.shapes.add_shape(
        MSO_SHAPE.RECTANGLE, Inches(0.8), Inches(0.4), Inches(11.733), Inches(0.04)
    )
    top_line.fill.solid()
    top_line.fill.fore_color.rgb = COLOR_PRIMARY_AZURE
    top_line.line.fill.background()

    # Kicker / Category
    kicker_box = slide.shapes.add_textbox(Inches(0.8), Inches(0.52), Inches(8.5), Inches(0.32))
    ktf = kicker_box.text_frame
    ktf.margin_left = ktf.margin_top = ktf.margin_right = ktf.margin_bottom = 0
    kp = ktf.paragraphs[0]
    kp.text = kicker.upper()
    kp.font.name = "Segoe UI"
    kp.font.size = Pt(10.5)
    kp.font.bold = True
    kp.font.color.rgb = COLOR_ACCENT_SKY

    # Main Title & Subtitle
    title_box = slide.shapes.add_textbox(Inches(0.8), Inches(0.82), Inches(10.2), Inches(0.88))
    ttf = title_box.text_frame
    ttf.margin_left = ttf.margin_top = ttf.margin_right = ttf.margin_bottom = 0
    ttf.word_wrap = True

    tp = ttf.paragraphs[0]
    tp.text = title
    tp.font.name = "Segoe UI"
    tp.font.size = Pt(24)
    tp.font.bold = True
    tp.font.color.rgb = COLOR_TEXT_HEAD

    sp = ttf.add_paragraph()
    sp.text = subtitle
    sp.font.name = "Segoe UI"
    sp.font.size = Pt(12)
    sp.font.color.rgb = COLOR_TEXT_MUTED
    sp.space_before = Pt(3)

    # Slide Number Indicator
    num_box = slide.shapes.add_textbox(Inches(11.0), Inches(0.52), Inches(1.533), Inches(0.45))
    ntf = num_box.text_frame
    ntf.margin_left = ntf.margin_top = ntf.margin_right = ntf.margin_bottom = 0
    np = ntf.paragraphs[0]
    np.alignment = PP_ALIGN.RIGHT
    np.text = f"{slide_num:02d} / {total_slides:02d}"
    np.font.name = "Segoe UI"
    np.font.size = Pt(11.5)
    np.font.bold = True
    np.font.color.rgb = COLOR_TEXT_MUTED

    # Bottom Divider Line
    bot_line = slide.shapes.add_shape(
        MSO_SHAPE.RECTANGLE, Inches(0.8), Inches(6.98), Inches(11.733), Inches(0.015)
    )
    bot_line.fill.solid()
    bot_line.fill.fore_color.rgb = COLOR_CARD_BORDER
    bot_line.line.fill.background()

    # Footer
    footer_box = slide.shapes.add_textbox(Inches(0.8), Inches(7.05), Inches(11.733), Inches(0.32))
    ftf = footer_box.text_frame
    ftf.margin_left = ftf.margin_top = ftf.margin_right = ftf.margin_bottom = 0
    fp = ftf.paragraphs[0]
    fp.text = "Enterprise RAG Ingestion Pipeline  |  Sprint 4 Status Report  |  Confidential — Academic Capstone"
    fp.font.name = "Segoe UI"
    fp.font.size = Pt(9)
    fp.font.color.rgb = COLOR_TEXT_MUTED


def add_card(
    slide,
    x,
    y,
    w,
    h,
    title: str,
    badge_text: str | None = None,
    badge_bg: RGBColor = COLOR_CHIP_BG,
    badge_text_color: RGBColor = COLOR_CHIP_TEXT,
    accent_color: RGBColor = COLOR_PRIMARY_AZURE,
):
    # Card surface
    card = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, x, y, w, h)
    card.fill.solid()
    card.fill.fore_color.rgb = COLOR_CARD
    card.line.color.rgb = COLOR_CARD_BORDER
    card.line.width = Pt(1)

    # Accent bar
    bar = slide.shapes.add_shape(
        MSO_SHAPE.RECTANGLE, x + Inches(0.18), y + Inches(0.16), Inches(0.32), Inches(0.04)
    )
    bar.fill.solid()
    bar.fill.fore_color.rgb = accent_color
    bar.line.fill.background()

    # Title box
    tb = slide.shapes.add_textbox(x + Inches(0.20), y + Inches(0.24), w - Inches(1.8), Inches(0.42))
    tbf = tb.text_frame
    tbf.margin_left = tbf.margin_top = tbf.margin_right = tbf.margin_bottom = 0
    p = tbf.paragraphs[0]
    p.text = title
    p.font.name = "Segoe UI"
    p.font.size = Pt(15.5)
    p.font.bold = True
    p.font.color.rgb = COLOR_TEXT_HEAD

    if badge_text:
        badge = slide.shapes.add_shape(
            MSO_SHAPE.ROUNDED_RECTANGLE,
            x + w - Inches(1.60),
            y + Inches(0.20),
            Inches(1.42),
            Inches(0.32),
        )
        badge.fill.solid()
        badge.fill.fore_color.rgb = badge_bg
        badge.line.color.rgb = COLOR_CARD_BORDER
        badge.line.width = Pt(0.75)
        btf = badge.text_frame
        btf.margin_left = btf.margin_top = btf.margin_right = btf.margin_bottom = 0
        bp = btf.paragraphs[0]
        bp.alignment = PP_ALIGN.CENTER
        bp.text = badge_text
        bp.font.name = "Segoe UI"
        bp.font.size = Pt(9.5)
        bp.font.bold = True
        bp.font.color.rgb = badge_text_color

    return card


def add_bullet(
    tf,
    title: str,
    desc: str,
    bullet_char: str = "▪",
    title_color: RGBColor = COLOR_ACCENT_SKY,
    space_before: int = 7,
    font_size: float = 11.0,
):
    p = tf.add_paragraph()
    p.space_before = Pt(space_before)
    p.space_after = Pt(2)
    p.line_spacing = 1.15

    run_t = p.add_run()
    run_t.text = f"{bullet_char} {title}: "
    run_t.font.name = "Segoe UI"
    run_t.font.size = Pt(font_size)
    run_t.font.bold = True
    run_t.font.color.rgb = title_color

    run_d = p.add_run()
    run_d.text = desc
    run_d.font.name = "Segoe UI"
    run_d.font.size = Pt(font_size)
    run_d.font.color.rgb = COLOR_TEXT_BODY


def add_metric_tile(slide, x, y, w, h, value: str, label: str, subtext: str, val_color: RGBColor = COLOR_PRIMARY_AZURE):
    tile = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, x, y, w, h)
    tile.fill.solid()
    tile.fill.fore_color.rgb = COLOR_CARD
    tile.line.color.rgb = COLOR_CARD_BORDER
    tile.line.width = Pt(1)

    tb = slide.shapes.add_textbox(x + Inches(0.18), y + Inches(0.16), w - Inches(0.36), h - Inches(0.32))
    tf = tb.text_frame
    tf.margin_left = tf.margin_top = tf.margin_right = tf.margin_bottom = 0
    tf.word_wrap = True

    p_val = tf.paragraphs[0]
    p_val.text = value
    p_val.font.name = "Segoe UI"
    p_val.font.size = Pt(22)
    p_val.font.bold = True
    p_val.font.color.rgb = val_color

    p_lbl = tf.add_paragraph()
    p_lbl.text = label
    p_lbl.font.name = "Segoe UI"
    p_lbl.font.size = Pt(10.5)
    p_lbl.font.bold = True
    p_lbl.font.color.rgb = COLOR_TEXT_HEAD
    p_lbl.space_before = Pt(3)

    p_sub = tf.add_paragraph()
    p_sub.text = subtext
    p_sub.font.name = "Segoe UI"
    p_sub.font.size = Pt(9.0)
    p_sub.font.color.rgb = COLOR_TEXT_MUTED
    p_sub.space_before = Pt(2)


def build_week_5_presentation(output_path: str):
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank_layout = prs.slide_layouts[6]
    total_slides = 4

    # =========================================================================
    # SLIDE 1: Executive Title & Sprint 4 Status Overview
    # =========================================================================
    s1 = prs.slides.add_slide(blank_layout)
    set_slide_background(s1, prs)

    # Top accent bar
    top_line = s1.shapes.add_shape(
        MSO_SHAPE.RECTANGLE, Inches(0.8), Inches(0.4), Inches(11.733), Inches(0.04)
    )
    top_line.fill.solid()
    top_line.fill.fore_color.rgb = COLOR_PRIMARY_AZURE
    top_line.line.fill.background()

    # Left accent vertical bar
    vbar = s1.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0.8), Inches(0.65), Inches(0.08), Inches(1.4))
    vbar.fill.solid()
    vbar.fill.fore_color.rgb = COLOR_PRIMARY_AZURE
    vbar.line.fill.background()

    k_box = s1.shapes.add_textbox(Inches(1.05), Inches(0.65), Inches(10.5), Inches(0.3))
    ktf = k_box.text_frame
    ktf.margin_left = ktf.margin_top = ktf.margin_right = ktf.margin_bottom = 0
    kp = ktf.paragraphs[0]
    kp.text = "PROJECT STATUS REPORT  |  SPRINT 4 (WEEK 5)"
    kp.font.name = "Segoe UI"
    kp.font.size = Pt(11)
    kp.font.bold = True
    kp.font.color.rgb = COLOR_ACCENT_SKY

    t_box = s1.shapes.add_textbox(Inches(1.05), Inches(0.95), Inches(11.2), Inches(1.1))
    ttf = t_box.text_frame
    ttf.margin_left = ttf.margin_top = ttf.margin_right = ttf.margin_bottom = 0
    ttf.word_wrap = True

    p1 = ttf.paragraphs[0]
    p1.text = "Data Ingestion & Retrieval Pipeline"
    p1.font.name = "Segoe UI"
    p1.font.size = Pt(32)
    p1.font.bold = True
    p1.font.color.rgb = COLOR_TEXT_HEAD

    p2 = ttf.add_paragraph()
    p2.text = "Sprint 4: Vector Store & Embedding Pipeline (Sentence-Transformers & Qdrant Integration)"
    p2.font.name = "Segoe UI"
    p2.font.size = Pt(17)
    p2.font.color.rgb = COLOR_ACCENT_SKY
    p2.space_before = Pt(4)

    # Executive Overview Card
    add_card(
        s1,
        Inches(0.8),
        Inches(2.25),
        Inches(11.733),
        Inches(2.45),
        "Executive Summary & Sprint 4 Sign-Off",
        badge_text="100% VERIFIED",
        badge_bg=COLOR_SUCCESS_BG,
        badge_text_color=COLOR_SUCCESS_TEXT,
    )

    tb_s1 = s1.shapes.add_textbox(Inches(1.02), Inches(2.88), Inches(11.25), Inches(1.7))
    tfs1 = tb_s1.text_frame
    tfs1.margin_left = tfs1.margin_top = tfs1.margin_right = tfs1.margin_bottom = 0
    tfs1.word_wrap = True

    add_bullet(
        tfs1,
        "Primary Goal Achieved",
        "Implemented high-throughput batch vector generation via `sentence-transformers` (`all-MiniLM-L6-v2`) and complete Qdrant vector database persistence with Cosine distance indexing.",
        "✔",
        COLOR_SUCCESS_TEXT,
        space_before=0,
        font_size=11.2,
    )
    add_bullet(
        tfs1,
        "Core Deliverables",
        "Delivered `EmbeddingService` (`src/rag/services/embedding.py`) with 32-chunk batching & fallback, and `QdrantVectorStore` (`src/rag/services/vector_store.py`) with idempotent replacement.",
        "✔",
        COLOR_ACCENT_SKY,
        space_before=6,
        font_size=11.2,
    )
    add_bullet(
        tfs1,
        "Quality & Regression Suite",
        "14 new unit tests added across embedding and vector store modules. Total test suite expanded to 52 tests passing 100% green with zero regressions.",
        "✔",
        COLOR_ACCENT_SKY,
        space_before=6,
        font_size=11.2,
    )
    add_bullet(
        tfs1,
        "Governance & Timeline",
        "Period: Sep 28 – Oct 4, 2026 | Milestone M4 Complete | On track for strict November 1 Code Freeze prior to university examinations.",
        "ℹ",
        COLOR_TEXT_MUTED,
        space_before=6,
        font_size=11.0,
    )

    # 4 Metric Tiles across the bottom
    tile_w = Inches(2.75)
    gap = Inches(0.244)
    y_tiles = Inches(4.90)
    h_tiles = Inches(1.85)

    add_metric_tile(
        s1,
        Inches(0.8),
        y_tiles,
        tile_w,
        h_tiles,
        "384 Dims",
        "Dense Vector Space",
        "all-MiniLM-L6-v2 sentence model with lazy initialization",
        val_color=COLOR_PRIMARY_AZURE,
    )
    add_metric_tile(
        s1,
        Inches(0.8) + tile_w + gap,
        y_tiles,
        tile_w,
        h_tiles,
        "1.0 ± 1e-5",
        "L2 Unit-Norm Length",
        "Strict mathematical normalization for exact Cosine similarity",
        val_color=COLOR_SUCCESS_TEXT,
    )
    add_metric_tile(
        s1,
        Inches(0.8) + (tile_w + gap) * 2,
        y_tiles,
        tile_w,
        h_tiles,
        "32 Chunks",
        "Batch Inference Window",
        "High-throughput encoding with single-chunk fault fallback",
        val_color=COLOR_ACCENT_SKY,
    )
    add_metric_tile(
        s1,
        Inches(0.8) + (tile_w + gap) * 3,
        y_tiles,
        tile_w,
        h_tiles,
        "52 / 52",
        "Unit Tests Passing",
        "100% green test suite across all 4 pipeline sprints",
        val_color=COLOR_PRIMARY_AZURE,
    )

    # Footer
    bot_line = s1.shapes.add_shape(
        MSO_SHAPE.RECTANGLE, Inches(0.8), Inches(6.98), Inches(11.733), Inches(0.015)
    )
    bot_line.fill.solid()
    bot_line.fill.fore_color.rgb = COLOR_CARD_BORDER
    bot_line.line.fill.background()

    footer_box = s1.shapes.add_textbox(Inches(0.8), Inches(7.05), Inches(11.733), Inches(0.32))
    ftf = footer_box.text_frame
    ftf.margin_left = ftf.margin_top = ftf.margin_right = ftf.margin_bottom = 0
    fp = ftf.paragraphs[0]
    fp.text = "Enterprise RAG Ingestion Pipeline  |  Sprint 4 Status Report  |  Confidential — Academic Capstone"
    fp.font.name = "Segoe UI"
    fp.font.size = Pt(9)
    fp.font.color.rgb = COLOR_TEXT_MUTED

    # =========================================================================
    # SLIDE 2: Work Planned vs. Technical Implementation
    # =========================================================================
    s2 = prs.slides.add_slide(blank_layout)
    set_slide_background(s2, prs)
    add_header(
        s2,
        "Work Tracking & Architecture",
        "Work Planned vs. Technical Implementation",
        "Dense embedding batching pipeline and Qdrant vector database integration",
        2,
        total_slides,
    )

    c_w = Inches(5.7)
    c_h = Inches(4.88)
    row_y = Inches(1.85)

    # Left Card: Objectives & Delivery
    add_card(s2, Inches(0.8), row_y, c_w, c_h, "1. Objectives & Execution Scope", "COMPLETED", COLOR_SUCCESS_BG, COLOR_SUCCESS_TEXT)
    tb2_left = s2.shapes.add_textbox(Inches(1.02), row_y + Inches(0.72), c_w - Inches(0.44), c_h - Inches(0.85))
    tf2_left = tb2_left.text_frame
    tf2_left.margin_left = tf2_left.margin_top = tf2_left.margin_right = tf2_left.margin_bottom = 0
    tf2_left.word_wrap = True

    add_bullet(
        tf2_left,
        "Work Planned for Sprint 4",
        "Implement `SentenceTransformer` vector encoder (`all-MiniLM-L6-v2`), configure 32-item batch inference with L2 unit-norm enforcement, and build Qdrant vector store adapter.",
        "🎯",
        COLOR_PRIMARY_AZURE,
        space_before=0,
    )
    add_bullet(
        tf2_left,
        "Work Delivered & Completed",
        "Delivered both core services ahead of schedule. Verified 384-dimensional dense vectors with strict unit-length normalization ($||v||_2 = 1.0$) and automated per-chunk error recovery.",
        "✔",
        COLOR_SUCCESS_TEXT,
    )
    add_bullet(
        tf2_left,
        "Idempotent Document Replacement",
        "Engineered automated deletion of pre-existing vectors by `document_id` filter prior to upserting new chunks, preventing duplicate and orphaned vector drift upon document updates.",
        "✔",
        COLOR_ACCENT_SKY,
    )
    add_bullet(
        tf2_left,
        "TDD Test Coverage Expansion",
        "Implemented 14 tests in `tests/test_embedding.py` and `tests/test_vector_store.py`. Validated collection creation, payload indexing, batching, and cosine similarity querying.",
        "✔",
        COLOR_ACCENT_SKY,
    )

    # Right Card: Deep Technical Architecture
    add_card(s2, Inches(6.833), row_y, c_w, c_h, "2. Deep Technical Architecture", "ARCHITECTURE", COLOR_CHIP_BG, COLOR_CHIP_TEXT)
    tb2_right = s2.shapes.add_textbox(Inches(7.05), row_y + Inches(0.72), c_w - Inches(0.44), c_h - Inches(0.85))
    tf2_right = tb2_right.text_frame
    tf2_right.margin_left = tf2_right.margin_top = tf2_right.margin_right = tf2_right.margin_bottom = 0
    tf2_right.word_wrap = True

    add_bullet(
        tf2_right,
        "EmbeddingService (`embedding.py`)",
        "Encapsulates `all-MiniLM-L6-v2` with lazy singleton loading on first property access. Encodes text slices up to 32 items with `normalize_embeddings=True`.",
        "⚡",
        COLOR_PRIMARY_AZURE,
        space_before=0,
    )
    add_bullet(
        tf2_right,
        "RuntimeError Fallback Mechanism",
        "Guards batch inference with automatic fallback: if a batch encounters memory pressure or corrupted input, it decomposes into single-chunk encoding without failing the job.",
        "⚡",
        COLOR_ACCENT_SKY,
    )
    add_bullet(
        tf2_right,
        "QdrantVectorStore (`vector_store.py`)",
        "Manages `corporate_knowledge` collection with Cosine distance and 384 dimensions. Configures keyword and datetime payload schema indexes for fast filtered lookups.",
        "⚡",
        COLOR_ACCENT_SKY,
    )
    add_bullet(
        tf2_right,
        "Deterministic Point IDs & Search",
        "Generates reproducible UUID5 hashes from `chunk_id` for Qdrant compatibility. `search_similar()` supports cosine ranking with source, document, modality, and date filters.",
        "⚡",
        COLOR_ACCENT_SKY,
    )

    # =========================================================================
    # SLIDE 3: Engineering Governance, Technical Challenges & Mitigations
    # =========================================================================
    s3 = prs.slides.add_slide(blank_layout)
    set_slide_background(s3, prs)
    add_header(
        s3,
        "Engineering Governance",
        "Technical Challenges, Mitigations & Governance Health",
        "Overcoming vector ID constraints, batch inference failures, and re-indexing consistency",
        3,
        total_slides,
    )

    col_w = Inches(3.72)
    gap3 = Inches(0.28)
    row3_y = Inches(1.85)
    row3_h = Inches(4.88)

    # Column 1: Challenges Faced
    add_card(s3, Inches(0.8), row3_y, col_w, row3_h, "Challenges Faced", "RISK ANALYSIS", COLOR_WARNING_BG, COLOR_WARNING_TEXT, accent_color=COLOR_WARNING)
    tb3_c1 = s3.shapes.add_textbox(Inches(0.96), row3_y + Inches(0.72), col_w - Inches(0.32), row3_h - Inches(0.85))
    tfc1 = tb3_c1.text_frame
    tfc1.margin_left = tfc1.margin_top = tfc1.margin_right = tfc1.margin_bottom = 0
    tfc1.word_wrap = True

    add_bullet(
        tfc1,
        "Qdrant Point ID Format",
        "Qdrant strictly requires UUID strings or unsigned 64-bit integers. Raw natural string IDs (`doc-1_chunk_0`) triggered schema rejections.",
        "⚠",
        COLOR_WARNING_TEXT,
        space_before=0,
    )
    add_bullet(
        tfc1,
        "Batch Failure Poisoning",
        "A single corrupt text string or OOM exception in a 32-chunk batch could abort the entire batch inference call, risking task churn.",
        "⚠",
        COLOR_WARNING_TEXT,
    )
    add_bullet(
        tfc1,
        "Orphaned Vector Drift",
        "Re-ingesting an updated document with fewer chunks would leave stale vectors active in Qdrant, polluting semantic search recall.",
        "⚠",
        COLOR_WARNING_TEXT,
    )
    add_bullet(
        tfc1,
        "Memory vs Server Indexes",
        "In-memory Qdrant client emitted payload index warnings in local unit tests, requiring resilient exception suppression during test setup.",
        "⚠",
        COLOR_WARNING_TEXT,
    )

    # Column 2: Architectural Solutions
    add_card(s3, Inches(0.8) + col_w + gap3, row3_y, col_w, row3_h, "Architectural Solutions", "RESOLVED", COLOR_CHIP_BG, COLOR_CHIP_TEXT)
    tb3_c2 = s3.shapes.add_textbox(Inches(0.8) + col_w + gap3 + Inches(0.16), row3_y + Inches(0.72), col_w - Inches(0.32), row3_h - Inches(0.85))
    tfc2 = tb3_c2.text_frame
    tfc2.margin_left = tfc2.margin_top = tfc2.margin_right = tfc2.margin_bottom = 0
    tfc2.word_wrap = True

    add_bullet(
        tfc2,
        "Deterministic UUID5 Hashes",
        "Applied `uuid5(NAMESPACE_DNS, chunk_id)` to deterministically map natural chunk identifiers into valid, collision-free UUID strings.",
        "✔",
        COLOR_SUCCESS_TEXT,
        space_before=0,
    )
    add_bullet(
        tfc2,
        "Two-Tier Batch Fallback",
        "Wrapped batch encoding in `try-except RuntimeError` that automatically falls back to single-chunk encoding, skipping only unrecoverable chunks.",
        "✔",
        COLOR_SUCCESS_TEXT,
    )
    add_bullet(
        tfc2,
        "Pre-Upsert Filter Deletion",
        "Implemented `client.delete()` targeting `FieldCondition(key='document_id')` prior to upserting, guaranteeing exact idempotent updates.",
        "✔",
        COLOR_SUCCESS_TEXT,
    )
    add_bullet(
        tfc2,
        "Resilient Index Handler",
        "Protected `create_payload_index` with exception catch blocks to cleanly support both production server Qdrant and fast in-memory fixtures.",
        "✔",
        COLOR_SUCCESS_TEXT,
    )

    # Column 3: Governance & Health Matrix
    add_card(s3, Inches(0.8) + (col_w + gap3) * 2, row3_y, col_w, row3_h, "Governance & Health", "VERIFIED", COLOR_SUCCESS_BG, COLOR_SUCCESS_TEXT, accent_color=COLOR_SUCCESS)
    tb3_c3 = s3.shapes.add_textbox(Inches(0.8) + (col_w + gap3) * 2 + Inches(0.16), row3_y + Inches(0.72), col_w - Inches(0.32), row3_h - Inches(0.85))
    tfc3 = tb3_c3.text_frame
    tfc3.margin_left = tfc3.margin_top = tfc3.margin_right = tfc3.margin_bottom = 0
    tfc3.word_wrap = True

    add_bullet(
        tfc3,
        "Regression Suite Benchmark",
        "All 52 unit tests pass in 40.77s. Clean test passes across schemas, models, extraction, celery, transformation, chunking, and vectors.",
        "✔",
        COLOR_SUCCESS_TEXT,
        space_before=0,
    )
    add_bullet(
        tfc3,
        "Hermetic Container Parity",
        "Tested against in-memory Qdrant and containerized environments. Zero external network dependencies during build and test runs.",
        "✔",
        COLOR_SUCCESS_TEXT,
    )
    add_bullet(
        tfc3,
        "Academic Timeline Health",
        "Sprint 4 delivered on September 28, 2026. Codebase is 100% on track for the strict November 1 Code Freeze prior to semester exams.",
        "✔",
        COLOR_SUCCESS_TEXT,
    )
    add_bullet(
        tfc3,
        "Support & Blockers",
        "Current Blockers: None (NA)  |  Technical Guidance: None (NA)  |  External Blockers: None (NA). All systems fully operational.",
        "ℹ",
        COLOR_TEXT_MUTED,
    )

    # =========================================================================
    # SLIDE 4: Milestone Sign-Off & Sprint 5 Roadmap
    # =========================================================================
    s4 = prs.slides.add_slide(blank_layout)
    set_slide_background(s4, prs)
    add_header(
        s4,
        "Roadmap & Next Milestones",
        "Sprint 4 Sign-Off & Sprint 5 Execution Roadmap",
        "Transitioning from vector storage to Celery ETL task chaining and FastAPI endpoints",
        4,
        total_slides,
    )

    # Left Card: Sprint 4 Milestone Sign-Off
    add_card(s4, Inches(0.8), row_y, c_w, c_h, "Sprint 4 Milestone Sign-Off", "DELIVERED", COLOR_SUCCESS_BG, COLOR_SUCCESS_TEXT)
    tb4_left = s4.shapes.add_textbox(Inches(1.02), row_y + Inches(0.72), c_w - Inches(0.44), c_h - Inches(0.85))
    tf4_left = tb4_left.text_frame
    tf4_left.margin_left = tf4_left.margin_top = tf4_left.margin_right = tf4_left.margin_bottom = 0
    tf4_left.word_wrap = True

    add_bullet(
        tf4_left,
        "Milestone M4 Officially Complete",
        "Sentence-Transformers batch embedding and Qdrant vector database persistence verified with 100% test pass rate.",
        "✅",
        COLOR_SUCCESS_TEXT,
        space_before=0,
    )
    add_bullet(
        tf4_left,
        "Knowledge Graph Synchronized",
        "Updated `graphify` knowledge graph: 563 files, 11,779 nodes, 28,703 edges, and 514 communities indexed in `graphify-out/`.",
        "✅",
        COLOR_SUCCESS_TEXT,
    )
    add_bullet(
        tf4_left,
        "Cross-Team Integration Ready",
        "Vector output shapes and retrieval query interfaces strictly aligned with upstream Team 1b (Multi-Agent Orchestrator) contracts.",
        "✅",
        COLOR_SUCCESS_TEXT,
    )
    add_bullet(
        tf4_left,
        "Zero Open Critical Defects",
        "All data transformations, token chunking, unit embeddings, and idempotent upserts verified under synthetic enterprise payloads.",
        "✅",
        COLOR_SUCCESS_TEXT,
    )

    # Right Card: Sprint 5 Roadmap
    add_card(s4, Inches(6.833), row_y, c_w, c_h, "Sprint 5 Execution Plan (Full ETL Wire-Up)", "ACTION PLAN", COLOR_CHIP_BG, COLOR_CHIP_TEXT)
    tb4_right = s4.shapes.add_textbox(Inches(7.05), row_y + Inches(0.72), c_w - Inches(0.44), c_h - Inches(0.85))
    tf4_right = tb4_right.text_frame
    tf4_right.margin_left = tf4_right.margin_top = tf4_right.margin_right = tf4_right.margin_bottom = 0
    tf4_right.word_wrap = True

    add_bullet(
        tf4_right,
        "Celery ETL Task Chaining (`tasks.py`)",
        "Wire unified pipeline task chain connecting Extract $\\to$ Transform $\\to$ Chunk $\\to$ Embed $\\to$ Index into an automated Celery workflow.",
        "🎯",
        COLOR_PRIMARY_AZURE,
        space_before=0,
    )
    add_bullet(
        tf4_right,
        "FastAPI Ingestion Endpoint (`ingestion.py`)",
        "Build `POST /api/v1/documents` returning `HTTP 202 Accepted` with `task_id` and status URL for asynchronous document submission.",
        "🎯",
        COLOR_ACCENT_SKY,
    )
    add_bullet(
        tf4_right,
        "Real-Time Task Polling (`ingestion.py`)",
        "Expose `GET /api/v1/tasks/{task_id}` for real-time document processing lifecycle inspection backed by PostgreSQL Task state machine.",
        "🎯",
        COLOR_ACCENT_SKY,
    )
    add_bullet(
        tf4_right,
        "API Security & Rate Limits (`auth.py`)",
        "Implement `X-API-Key` header authentication dependency and enforce 50MB maximum request payload size limit middleware.",
        "🎯",
        COLOR_ACCENT_SKY,
    )

    prs.save(output_path)
    print(f"[OK] Sprint 4 (Week 5) light-themed presentation successfully generated: {output_path}")


if __name__ == "__main__":
    script_dir = os.path.dirname(os.path.abspath(__file__))
    output_dir = os.path.join(script_dir, "decks")
    os.makedirs(output_dir, exist_ok=True)
    out_file = os.path.join(output_dir, "week5.pptx")
    build_week_5_presentation(out_file)
