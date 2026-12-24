import os
import sys
from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.enum.shapes import MSO_SHAPE

# ---------------------------------------------------------------------------
# COLOR PALETTE: Enterprise Tech Blue
# ---------------------------------------------------------------------------
COLOR_BG = RGBColor(15, 23, 42)          # Deep Slate #0F172A
COLOR_CARD = RGBColor(30, 41, 59)        # Card Slate #1E293B
COLOR_CARD_BORDER = RGBColor(51, 65, 85) # Subtle Border #334155
COLOR_PRIMARY_AZURE = RGBColor(2, 132, 199) # Azure Blue #0284C7
COLOR_ACCENT_SKY = RGBColor(56, 189, 248)   # Sky Blue #38BDF8
COLOR_TEXT_HEAD = RGBColor(248, 250, 252)  # White Slate #F8FAFC
COLOR_TEXT_BODY = RGBColor(226, 232, 240)  # Light Slate #E2E8F0
COLOR_TEXT_MUTED = RGBColor(148, 163, 184) # Muted Gray #94A3B8
COLOR_SUCCESS = RGBColor(16, 185, 129)     # Emerald #10B981
COLOR_WARNING = RGBColor(245, 158, 11)     # Amber #F59E0B
COLOR_CHIP_BG = RGBColor(14, 116, 144)     # Dark Cyan #0E7490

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

    # Kicker / Category chip
    kicker_box = slide.shapes.add_textbox(Inches(0.8), Inches(0.55), Inches(8.0), Inches(0.35))
    ktf = kicker_box.text_frame
    ktf.margin_left = ktf.margin_top = ktf.margin_right = ktf.margin_bottom = 0
    kp = ktf.paragraphs[0]
    kp.text = kicker.upper()
    kp.font.name = "Segoe UI"
    kp.font.size = Pt(11)
    kp.font.bold = True
    kp.font.color.rgb = COLOR_ACCENT_SKY

    # Main Title & Subtitle
    title_box = slide.shapes.add_textbox(Inches(0.8), Inches(0.85), Inches(10.0), Inches(0.9))
    ttf = title_box.text_frame
    ttf.margin_left = ttf.margin_top = ttf.margin_right = ttf.margin_bottom = 0
    ttf.word_wrap = True

    tp = ttf.paragraphs[0]
    tp.text = title
    tp.font.name = "Segoe UI"
    tp.font.size = Pt(26)
    tp.font.bold = True
    tp.font.color.rgb = COLOR_TEXT_HEAD

    sp = ttf.add_paragraph()
    sp.text = subtitle
    sp.font.name = "Segoe UI"
    sp.font.size = Pt(13)
    sp.font.color.rgb = COLOR_TEXT_MUTED
    sp.space_before = Pt(4)

    # Slide Number / Indicator
    num_box = slide.shapes.add_textbox(Inches(11.0), Inches(0.6), Inches(1.5), Inches(0.5))
    ntf = num_box.text_frame
    ntf.margin_left = ntf.margin_top = ntf.margin_right = ntf.margin_bottom = 0
    np = ntf.paragraphs[0]
    np.alignment = PP_ALIGN.RIGHT
    np.text = f"{slide_num:02d} / {total_slides:02d}"
    np.font.name = "Segoe UI"
    np.font.size = Pt(12)
    np.font.bold = True
    np.font.color.rgb = COLOR_TEXT_MUTED

    # Footer
    footer_box = slide.shapes.add_textbox(Inches(0.8), Inches(7.05), Inches(11.733), Inches(0.35))
    ftf = footer_box.text_frame
    ftf.margin_left = ftf.margin_top = ftf.margin_right = ftf.margin_bottom = 0
    fp = ftf.paragraphs[0]
    fp.text = "Enterprise RAG Ingestion Pipeline  |  Weekly Status Report  |  Confidential — Internal Team Use"
    fp.font.name = "Segoe UI"
    fp.font.size = Pt(9.5)
    fp.font.color.rgb = COLOR_TEXT_MUTED

def add_card(slide, x, y, w, h, title: str, badge_text: str = None, badge_color: RGBColor = None):
    # Card surface
    card = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, x, y, w, h)
    card.fill.solid()
    card.fill.fore_color.rgb = COLOR_CARD
    card.line.color.rgb = COLOR_CARD_BORDER
    card.line.width = Pt(1)

    # Top accent bar on card
    bar = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, x + Inches(0.15), y + Inches(0.12), Inches(0.3), Inches(0.04))
    bar.fill.solid()
    bar.fill.fore_color.rgb = COLOR_ACCENT_SKY
    bar.line.fill.background()

    # Title box
    tb = slide.shapes.add_textbox(x + Inches(0.2), y + Inches(0.22), w - Inches(0.4), Inches(0.45))
    tbf = tb.text_frame
    tbf.margin_left = tbf.margin_top = tbf.margin_right = tbf.margin_bottom = 0
    p = tbf.paragraphs[0]
    p.text = title
    p.font.name = "Segoe UI"
    p.font.size = Pt(17)
    p.font.bold = True
    p.font.color.rgb = COLOR_TEXT_HEAD

    if badge_text:
        badge = slide.shapes.add_shape(
            MSO_SHAPE.ROUNDED_RECTANGLE,
            x + w - Inches(1.5), y + Inches(0.2), Inches(1.3), Inches(0.32)
        )
        badge.fill.solid()
        badge.fill.fore_color.rgb = badge_color if badge_color else COLOR_CHIP_BG
        badge.line.fill.background()
        btf = badge.text_frame
        btf.margin_left = btf.margin_top = btf.margin_right = btf.margin_bottom = 0
        bp = btf.paragraphs[0]
        bp.alignment = PP_ALIGN.CENTER
        bp.text = badge_text
        bp.font.name = "Segoe UI"
        bp.font.size = Pt(9.5)
        bp.font.bold = True
        bp.font.color.rgb = RGBColor(255, 255, 255)

    return card

def add_bullet(tf, title: str, desc: str, bullet_char: str = "▪", title_color: RGBColor = COLOR_ACCENT_SKY, space_before: int | None = None, font_size: float = 11.5):
    p = tf.add_paragraph()
    p.space_before = Pt(space_before if space_before is not None else 8)
    p.space_after = Pt(4)
    p.line_spacing = 1.15

    # Bullet & Title run
    run_t = p.add_run()
    run_t.text = f"{bullet_char} {title}: "
    run_t.font.name = "Segoe UI"
    run_t.font.size = Pt(font_size)
    run_t.font.bold = True
    run_t.font.color.rgb = title_color

    # Description run
    run_d = p.add_run()
    run_d.text = desc
    run_d.font.name = "Segoe UI"
    run_d.font.size = Pt(font_size)
    run_d.font.color.rgb = COLOR_TEXT_BODY

# ---------------------------------------------------------------------------
# PRESENTATION 1: WEEK 1 PROGRESS REPORT
# ---------------------------------------------------------------------------
def build_week_1_presentation(output_path: str):
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank_layout = prs.slide_layouts[6]

    # ---------------- SLIDE 1: Cover Slide ----------------
    s1 = prs.slides.add_slide(blank_layout)
    set_slide_background(s1, prs)

    # Decorative left accent block
    side_bar = s1.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(1.0), Inches(1.8), Inches(0.12), Inches(3.8))
    side_bar.fill.solid()
    side_bar.fill.fore_color.rgb = COLOR_PRIMARY_AZURE
    side_bar.line.fill.background()

    # Kicker
    k_box = s1.shapes.add_textbox(Inches(1.4), Inches(1.75), Inches(10), Inches(0.4))
    ktf = k_box.text_frame
    kp = ktf.paragraphs[0]
    kp.text = "PROJECT STATUS REPORT  |  MILESTONE 1A"
    kp.font.name = "Segoe UI"
    kp.font.size = Pt(13)
    kp.font.bold = True
    kp.font.color.rgb = COLOR_ACCENT_SKY

    # Title & Subtitle Box
    t_box = s1.shapes.add_textbox(Inches(1.4), Inches(2.2), Inches(10.5), Inches(3.2))
    ttf = t_box.text_frame
    ttf.word_wrap = True

    p1 = ttf.paragraphs[0]
    p1.text = "Data Ingestion & Retrieval (RAG)"
    p1.font.name = "Segoe UI"
    p1.font.size = Pt(40)
    p1.font.bold = True
    p1.font.color.rgb = COLOR_TEXT_HEAD
    p1.space_after = Pt(10)

    p2 = ttf.add_paragraph()
    p2.text = "Week 1: Source System Simulation & MCP Architecture Exploration"
    p2.font.name = "Segoe UI"
    p2.font.size = Pt(22)
    p2.font.color.rgb = COLOR_ACCENT_SKY
    p2.space_after = Pt(22)

    # Meta tags
    meta_box = s1.shapes.add_textbox(Inches(1.4), Inches(4.3), Inches(10), Inches(1.2))
    mtf = meta_box.text_frame
    mp1 = mtf.paragraphs[0]
    mp1.text = "• Core Focus: Simulated Corporate Sources (Email, Messaging, Tickets, Wiki, Knowledge Base)"
    mp1.font.name = "Segoe UI"
    mp1.font.size = Pt(13)
    mp1.font.color.rgb = COLOR_TEXT_BODY

    mp2 = mtf.add_paragraph()
    mp2.text = "• Architectural Mechanism: Model Context Protocol (MCP) Ingestion & Pipeline Auditing"
    mp2.font.name = "Segoe UI"
    mp2.font.size = Pt(13)
    mp2.font.color.rgb = COLOR_TEXT_BODY
    mp2.space_before = Pt(4)

    mp3 = mtf.add_paragraph()
    mp3.text = "• Period: Week 1  |  Team: Core Ingestion Platform Team 1a"
    mp3.font.name = "Segoe UI"
    mp3.font.size = Pt(12)
    mp3.font.color.rgb = COLOR_TEXT_MUTED
    mp3.space_before = Pt(8)

    # ---------------- SLIDE 2: Objectives & Technical Progress ----------------
    s2 = prs.slides.add_slide(blank_layout)
    set_slide_background(s2, prs)
    add_header(s2, "Work Tracking & Execution", "Work Planned vs. Technical Implementation", 
               "Establishing simulated enterprise data sources and architecting MCP ingestion pipelines", 2, 4)

    # Card 1: Work Planned vs Completed (Left)
    c1_x, c1_y, c_w, c_h = Inches(0.8), Inches(1.85), Inches(5.7), Inches(4.9)
    add_card(s2, c1_x, c1_y, c_w, c_h, "1. Objectives & Delivery", "IN PROGRESS", COLOR_PRIMARY_AZURE)
    
    t_box1 = s2.shapes.add_textbox(c1_x + Inches(0.25), c1_y + Inches(0.75), c_w - Inches(0.5), c_h - Inches(0.9))
    tf1 = t_box1.text_frame
    tf1.word_wrap = True

    add_bullet(tf1, "Work Planned for Week 1", 
               "Set up simulated corporate data sources covering Email, Microsoft Azure messaging, Ticketing, ClickUp wiki, and Knowledge database; explore MCP as the unified connection mechanism.")
    add_bullet(tf1, "Work Completed & Progress", 
               "Finalized the initial multi-source data strategy. Identified MCP connectivity and ingestion auditing as primary architectural focus areas.")
    add_bullet(tf1, "Source Scope Finalized", 
               "Mapped 5 core enterprise modalities: asynchronous messages, ticket lifecycle events, structured wiki pages, emails, and static doc repositories.")

    # Card 2: Technical Architecture & Improvements (Right)
    c2_x = Inches(6.833)
    add_card(s2, c2_x, c1_y, c_w, c_h, "2. Technical Work & Improvements", "ARCHITECTURE", COLOR_SUCCESS)
    
    t_box2 = s2.shapes.add_textbox(c2_x + Inches(0.25), c1_y + Inches(0.75), c_w - Inches(0.5), c_h - Inches(0.9))
    tf2 = t_box2.text_frame
    tf2.word_wrap = True

    add_bullet(tf2, "MCP Access Mechanism Design", 
               "Formulated architectural specifications on how each simulated source connects via Model Context Protocol (MCP) tools and feeds into the Team 1a ingestion pipeline.")
    add_bullet(tf2, "Standardized Ingestion Contracts", 
               "Established standardized schema abstractions for connecting disparate data sources, decoupling ingestion receivers from source formats.")
    add_bullet(tf2, "Integrity & Validation Layer", 
               "Introduced pre-ingestion validation criteria to verify that ingested records precisely preserve source metadata (timestamps, author, source IDs).")

    # ---------------- SLIDE 3: Challenges, Guidance & Support Matrix ----------------
    s3 = prs.slides.add_slide(blank_layout)
    set_slide_background(s3, prs)
    add_header(s3, "Engineering Governance", "Challenges, Guidance & Support Requirements", 
               "Navigating multi-source structural variance, MCP tooling contracts, and external environments", 3, 4)

    # 3 Column Cards
    col_w = Inches(3.72)
    gap = Inches(0.28)
    row_y = Inches(1.85)
    row_h = Inches(4.9)

    # Col 1: Challenges
    add_card(s3, Inches(0.8), row_y, col_w, row_h, "Challenges Faced", "RISK ANALYSIS", COLOR_WARNING)
    tb_c1 = s3.shapes.add_textbox(Inches(0.95), row_y + Inches(0.75), col_w - Inches(0.3), row_h - Inches(0.9))
    tfc1 = tb_c1.text_frame
    tfc1.word_wrap = True
    add_bullet(tfc1, "Structural Heterogeneity", 
               "Different source platforms (Email vs. ClickUp vs. Azure Messaging) feature disparate payload structures, requiring robust normalization rules.", "⚠", COLOR_WARNING)
    add_bullet(tfc1, "Access Protocol Variance", 
               "Varied access methods across simulated systems require a resilient adapter pattern to maintain pipeline consistency.", "⚠", COLOR_WARNING)
    add_bullet(tfc1, "Normalization Friction", 
               "Preserving full context and metadata without losing modality-specific attributes during transformation.", "⚠", COLOR_WARNING)

    # Col 2: Guidance Needed
    add_card(s3, Inches(0.8) + col_w + gap, row_y, col_w, row_h, "Guidance Required", "ADVISORY", COLOR_PRIMARY_AZURE)
    tb_c2 = s3.shapes.add_textbox(Inches(0.8) + col_w + gap + Inches(0.15), row_y + Inches(0.75), col_w - Inches(0.3), row_h - Inches(0.9))
    tfc2 = tb_c2.text_frame
    tfc2.word_wrap = True
    add_bullet(tfc2, "MCP Server Architecture", 
               "Architectural guidance on standardizing MCP server definitions across source environments.", "ℹ", COLOR_ACCENT_SKY)
    add_bullet(tfc2, "Source-Specific MCP Tools", 
               "Recommendations on tool interface design and error handling contracts for simulated source endpoints.", "ℹ", COLOR_ACCENT_SKY)
    add_bullet(tfc2, "Simulation Harness", 
               "Target expectations for running simulated corporate environments in isolated test containers.", "ℹ", COLOR_ACCENT_SKY)

    # Col 3: Support Needed
    add_card(s3, Inches(0.8) + (col_w + gap)*2, row_y, col_w, row_h, "Support Needed", "COLLABORATION", COLOR_SUCCESS)
    tb_c3 = s3.shapes.add_textbox(Inches(0.8) + (col_w + gap)*2 + Inches(0.15), row_y + Inches(0.75), col_w - Inches(0.3), row_h - Inches(0.9))
    tfc3 = tb_c3.text_frame
    tfc3.word_wrap = True
    add_bullet(tfc3, "Platform Credentials", 
               "Support required in configuring access keys and sandbox environments for Microsoft Azure messaging.", "✔", COLOR_SUCCESS)
    add_bullet(tfc3, "ClickUp Configuration", 
               "Assistance in setting up ClickUp API access or export schemas for simulated wiki structures.", "✔", COLOR_SUCCESS)
    add_bullet(tfc3, "Scope Finalization", 
               "Formal stakeholder sign-off on the definitive list of simulated corporate sources for Phase 1.", "✔", COLOR_SUCCESS)

    # ---------------- SLIDE 4: Blockers & Next Week Roadmap ----------------
    s4 = prs.slides.add_slide(blank_layout)
    set_slide_background(s4, prs)
    add_header(s4, "Roadmap & Next Milestones", "Pending Deliverables & Week 2 Execution Plan", 
               "Transitioning from architectural conceptualization to codebase scaffolding and tech baseline", 4, 4)

    # Card 1: Pending Work / Blockers (Left)
    c4_w = Inches(5.7)
    add_card(s4, Inches(0.8), Inches(1.85), c4_w, Inches(4.9), "Current Blockers & Pending Work", "PENDING", COLOR_WARNING)
    tb_p1 = s4.shapes.add_textbox(Inches(1.05), Inches(2.6), c4_w - Inches(0.5), Inches(4.0))
    tfp1 = tb_p1.text_frame
    tfp1.word_wrap = True
    add_bullet(tfp1, "Project Repository Scaffolding", 
               "Establishment of standardized folder structure, packaging conventions, and configuration entry points.", "⏳", COLOR_WARNING)
    add_bullet(tfp1, "Simulated Database Mocking", 
               "Simulated corporate storage environments remain pending implementation and end-to-end data seeding.", "⏳", COLOR_WARNING)
    add_bullet(tfp1, "MCP Live Integration", 
               "Live connection testing between simulated sources and MCP client tools awaiting environment setup.", "⏳", COLOR_WARNING)
    add_bullet(tfp1, "Ingestion Auditing Engine", 
               "Audit trail logging, delivery guarantees, and verification mechanisms pending core service creation.", "⏳", COLOR_WARNING)

    # Card 2: Plan for Next Week (Right)
    add_card(s4, Inches(6.833), Inches(1.85), c4_w, Inches(4.9), "Plan for Next Week (Week 2 Roadmap)", "ACTION PLAN", COLOR_SUCCESS)
    tb_p2 = s4.shapes.add_textbox(Inches(7.083), Inches(2.6), c4_w - Inches(0.5), Inches(4.0))
    tfp2 = tb_p2.text_frame
    tfp2.word_wrap = True
    add_bullet(tfp2, "Establish Project Scaffolding", 
               "Create clean directory structure (`src/rag/api`, `services`, `workers`, `models`, `db`).", "🎯", COLOR_ACCENT_SKY)
    add_bullet(tfp2, "Lock Technology Stack", 
               "Select and pin production-grade versions for FastAPI, Celery, Redis, Qdrant, PostgreSQL, and SQLAlchemy.", "🎯", COLOR_ACCENT_SKY)
    add_bullet(tfp2, "Evaluate Database Architecture", 
               "Evaluate SQLAlchemy ORM vs. raw SQL, finalize psycopg2 driver setup, and configure Alembic migrations.", "🎯", COLOR_ACCENT_SKY)
    add_bullet(tfp2, "Environment Hermeticity", 
               "Initialize isolated Python virtual environment, resolve dependency constraints, and prepare Docker recipes.", "🎯", COLOR_ACCENT_SKY)

    prs.save(output_path)
    print(f"[OK] Week 1 presentation generated successfully: {output_path}")

# ---------------------------------------------------------------------------
# PRESENTATION 2: WEEK 2 PROGRESS REPORT
# ---------------------------------------------------------------------------
def build_week_2_presentation(output_path: str):
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank_layout = prs.slide_layouts[6]

    # ---------------- SLIDE 1: Cover Slide ----------------
    s1 = prs.slides.add_slide(blank_layout)
    set_slide_background(s1, prs)

    # Decorative left accent block
    side_bar = s1.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(1.0), Inches(1.8), Inches(0.12), Inches(3.8))
    side_bar.fill.solid()
    side_bar.fill.fore_color.rgb = COLOR_PRIMARY_AZURE
    side_bar.line.fill.background()

    # Kicker
    k_box = s1.shapes.add_textbox(Inches(1.4), Inches(1.75), Inches(10), Inches(0.4))
    ktf = k_box.text_frame
    kp = ktf.paragraphs[0]
    kp.text = "PROJECT STATUS REPORT  |  MILESTONE 1A"
    kp.font.name = "Segoe UI"
    kp.font.size = Pt(13)
    kp.font.bold = True
    kp.font.color.rgb = COLOR_ACCENT_SKY

    # Title & Subtitle Box
    t_box = s1.shapes.add_textbox(Inches(1.4), Inches(2.2), Inches(10.5), Inches(3.2))
    ttf = t_box.text_frame
    ttf.word_wrap = True

    p1 = ttf.paragraphs[0]
    p1.text = "Data Ingestion & Retrieval (RAG)"
    p1.font.name = "Segoe UI"
    p1.font.size = Pt(40)
    p1.font.bold = True
    p1.font.color.rgb = COLOR_TEXT_HEAD
    p1.space_after = Pt(10)

    p2 = ttf.add_paragraph()
    p2.text = "Week 2: Technology Stack Baseline & Database Layer Architecture"
    p2.font.name = "Segoe UI"
    p2.font.size = Pt(22)
    p2.font.color.rgb = COLOR_ACCENT_SKY
    p2.space_after = Pt(22)

    # Meta tags
    meta_box = s1.shapes.add_textbox(Inches(1.4), Inches(4.3), Inches(10), Inches(1.2))
    mtf = meta_box.text_frame
    mp1 = mtf.paragraphs[0]
    mp1.text = "• Core Focus: Python 3.13 Runtime, Dependency Baseline, and SQLAlchemy vs. Raw SQL Evaluation"
    mp1.font.name = "Segoe UI"
    mp1.font.size = Pt(13)
    mp1.font.color.rgb = COLOR_TEXT_BODY

    mp2 = mtf.add_paragraph()
    mp2.text = "• Architectural Decision: SQLAlchemy ORM + psycopg2 driver + Alembic schema migrations"
    mp2.font.name = "Segoe UI"
    mp2.font.size = Pt(13)
    mp2.font.color.rgb = COLOR_TEXT_BODY
    mp2.space_before = Pt(4)

    mp3 = mtf.add_paragraph()
    mp3.text = "• Period: Week 2  |  Team: Core Ingestion Platform Team 1a"
    mp3.font.name = "Segoe UI"
    mp3.font.size = Pt(12)
    mp3.font.color.rgb = COLOR_TEXT_MUTED
    mp3.space_before = Pt(8)

    # ---------------- SLIDE 2: Work Planned vs. Completed & Tech Baseline ----------------
    s2 = prs.slides.add_slide(blank_layout)
    set_slide_background(s2, prs)
    add_header(s2, "Engineering Milestones", "Technology Baseline & Environment Scaffolding", 
               "Hermetic runtime initialization, dependency locking, and database layer evaluation", 2, 4)

    c1_x, c1_y, c_w, c_h = Inches(0.8), Inches(1.85), Inches(5.7), Inches(4.9)
    add_card(s2, c1_x, c1_y, c_w, c_h, "1. Work Planned vs. Progress", "COMPLETED", COLOR_SUCCESS)
    
    tb1 = s2.shapes.add_textbox(c1_x + Inches(0.25), c1_y + Inches(0.75), c_w - Inches(0.5), c_h - Inches(0.9))
    tf1 = tb1.text_frame
    tf1.word_wrap = True

    add_bullet(tf1, "Work Planned for Week 2", 
               "Simulate ingestion database, review database ingestion techniques, and establish an uncompromised project development foundation.")
    add_bullet(tf1, "Environment Scaffolding Completed", 
               "Created and verified hermetic Python 3.13.3 virtual environment (`.venv`), upgraded pip, and pinned dependency versions in `requirements.txt`.")
    add_bullet(tf1, "Database Access Evaluation", 
               "Conducted comparative architectural evaluation of SQLAlchemy ORM vs. direct SQL queries for PostgreSQL database access.")

    # Right Card: Locked Technology Stack
    c2_x = Inches(6.833)
    add_card(s2, c2_x, c1_y, c_w, c_h, "2. Locked Technology Baseline", "BASELINE", COLOR_PRIMARY_AZURE)
    
    tb2 = s2.shapes.add_textbox(c2_x + Inches(0.25), c1_y + Inches(0.75), c_w - Inches(0.5), c_h - Inches(0.9))
    tf2 = tb2.text_frame
    tf2.word_wrap = True

    add_bullet(tf2, "Core Framework & Worker", 
               "FastAPI & Uvicorn for asynchronous REST APIs; Celery 5.x with Redis 7 for distributed asynchronous ETL task execution.")
    add_bullet(tf2, "Vector & Relational Storage", 
               "Qdrant vector database (384-dim COSINE index); PostgreSQL 16 for documents, chunks, task audits, and webhook subscriber records.")
    add_bullet(tf2, "Data Modeling & Parsing", 
               "Pydantic v2 & Pydantic-Settings for schema validation; sentence-transformers (all-MiniLM-L6-v2) for embeddings; BeautifulSoup4 & tiktoken for cleaning and tokenization.")

    # ---------------- SLIDE 3: Architectural Decisions & Governance ----------------
    s3 = prs.slides.add_slide(blank_layout)
    set_slide_background(s3, prs)
    add_header(s3, "Architecture & Improvements", "Database Architecture Decisions & Project Improvements", 
               "Clear separation of concerns across database access layers and risk reduction", 3, 4)

    # 2 Wide Cards
    add_card(s3, Inches(0.8), Inches(1.85), c_w, Inches(4.9), "Database Layer Decision Framework", "DECISION", COLOR_PRIMARY_AZURE)
    tb_d1 = s3.shapes.add_textbox(Inches(1.05), Inches(2.6), c_w - Inches(0.5), Inches(4.0))
    tfd1 = tb_d1.text_frame
    tfd1.word_wrap = True

    add_bullet(tfd1, "Layer 1: SQLAlchemy (Application ORM)", 
               "Serves as the high-level database abstraction layer, guaranteeing type-safe document metadata modeling, query building, and relational integrity.", "🔹", COLOR_ACCENT_SKY)
    add_bullet(tfd1, "Layer 2: psycopg2-binary (Network Driver)", 
               "Handles high-performance PostgreSQL network wire connectivity, connection pooling, and binary protocol execution.", "🔹", COLOR_ACCENT_SKY)
    add_bullet(tfd1, "Layer 3: Alembic (Schema Migrations)", 
               "Provides version-controlled, auditable, and automated DDL schema migrations across local and production database instances.", "🔹", COLOR_ACCENT_SKY)

    # Right Card: Value & Improvements
    add_card(s3, Inches(6.833), Inches(1.85), c_w, Inches(4.9), "Engineering Improvements & Governance", "IMPACT", COLOR_SUCCESS)
    tb_d2 = s3.shapes.add_textbox(Inches(7.083), Inches(2.6), c_w - Inches(0.5), Inches(4.0))
    tfd2 = tb_d2.text_frame
    tfd2.word_wrap = True

    add_bullet(tfd2, "Elimination of Version Incompatibility", 
               "Pre-emptive version resolution eliminated runtime friction between Pydantic v2, Python 3.13, and Celery worker threads.", "✔", COLOR_SUCCESS)
    add_bullet(tfd2, "Strict Separation of Concerns", 
               "Decoupled data model specifications from raw SQL strings, enabling maintainable schema evolution without fragile queries.", "✔", COLOR_SUCCESS)
    add_bullet(tfd2, "Governance & Issues Status", 
               "Challenges: None (NA)  |  Technical Guidance Required: None (NA)  |  External Support Blockers: None (NA). Development pace is fully on track.", "✔", COLOR_SUCCESS)

    # ---------------- SLIDE 4: Next Week Roadmap (Week 3 Execution) ----------------
    s4 = prs.slides.add_slide(blank_layout)
    set_slide_background(s4, prs)
    add_header(s4, "Roadmap & Implementation", "Pending Infrastructure & Week 3 Pipeline Plan", 
               "Launching multi-container infrastructure and implementing the core Celery ingestion pipeline", 4, 4)

    add_card(s4, Inches(0.8), Inches(1.85), c_w, Inches(4.9), "Pending Infrastructure Tracks", "PENDING", COLOR_WARNING)
    tb_r1 = s4.shapes.add_textbox(Inches(1.05), Inches(2.6), c_w - Inches(0.5), Inches(4.0))
    tfr1 = tb_r1.text_frame
    tfr1.word_wrap = True

    add_bullet(tfr1, "Docker Compose Multi-Service Recipe", 
               "Orchestrating 5 core services: app (FastAPI), celery-worker, redis, qdrant, and postgres.", "⏳", COLOR_WARNING)
    add_bullet(tfr1, "Database Schemas & Migrations", 
               "Generating Alembic initial migration for DocumentRecord, ChunkDBRecord, TaskRecord, and Webhook models.", "⏳", COLOR_WARNING)
    add_bullet(tfr1, "Qdrant Vector Store Setup", 
               "Initializing 384-dimensional collection with COSINE distance and payload indexing for source filtering.", "⏳", COLOR_WARNING)
    add_bullet(tfr1, "MCP Simulated Data Sources", 
               "Finalizing simulated corporate databases and MCP connectors for live extraction testing.", "⏳", COLOR_WARNING)

    add_card(s4, Inches(6.833), Inches(1.85), c_w, Inches(4.9), "Week 3 Execution Roadmap", "EXECUTION", COLOR_SUCCESS)
    tb_r2 = s4.shapes.add_textbox(Inches(7.083), Inches(2.6), c_w - Inches(0.5), Inches(4.0))
    tfr2 = tb_r2.text_frame
    tfr2.word_wrap = True

    add_bullet(tfr2, "Implement FastAPI Ingestion API", 
               "Build `POST /api/v1/documents` submission endpoint with API key verification, request size limiting, and deduplication.", "🚀", COLOR_ACCENT_SKY)
    add_bullet(tfr2, "Implement Celery ETL Task Chain", 
               "Wire the full ingestion lifecycle: Extracting -> Transforming -> Chunking -> Embedding -> Indexing.", "🚀", COLOR_ACCENT_SKY)
    add_bullet(tfr2, "Task Status Tracking Service", 
               "Implement asynchronous task status recording and `GET /api/v1/tasks/{task_id}` polling endpoint.", "🚀", COLOR_ACCENT_SKY)
    add_bullet(tfr2, "End-to-End Pipeline Smoke Test", 
               "Submit sample documents and verify vector indexing in Qdrant and relational chunk storage in PostgreSQL.", "🚀", COLOR_ACCENT_SKY)

    prs.save(output_path)
    print(f"[OK] Week 2 presentation generated successfully: {output_path}")

# ---------------------------------------------------------------------------
# PRESENTATION 3: WEEKS 3 & 4 PROGRESS REPORT (CHECKPOINT A)
# ---------------------------------------------------------------------------
def build_week_3_and_4_presentation(output_path: str):
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank_layout = prs.slide_layouts[6]
    total_slides = 5

    # ---------------- SLIDE 1: Cover Slide ----------------
    s1 = prs.slides.add_slide(blank_layout)
    set_slide_background(s1, prs)

    # Decorative left accent block
    side_bar = s1.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(1.0), Inches(1.8), Inches(0.12), Inches(3.8))
    side_bar.fill.solid()
    side_bar.fill.fore_color.rgb = COLOR_PRIMARY_AZURE
    side_bar.line.fill.background()

    # Kicker
    k_box = s1.shapes.add_textbox(Inches(1.4), Inches(1.75), Inches(10), Inches(0.4))
    ktf = k_box.text_frame
    kp = ktf.paragraphs[0]
    kp.text = "PROJECT STATUS REPORT  |  MILESTONE 1A"
    kp.font.name = "Segoe UI"
    kp.font.size = Pt(13)
    kp.font.bold = True
    kp.font.color.rgb = COLOR_ACCENT_SKY

    # Title & Subtitle Box
    t_box = s1.shapes.add_textbox(Inches(1.4), Inches(2.2), Inches(10.5), Inches(3.2))
    ttf = t_box.text_frame
    ttf.word_wrap = True

    p1 = ttf.paragraphs[0]
    p1.text = "Data Ingestion & Retrieval (RAG)"
    p1.font.name = "Segoe UI"
    p1.font.size = Pt(40)
    p1.font.bold = True
    p1.font.color.rgb = COLOR_TEXT_HEAD
    p1.space_after = Pt(10)

    p2 = ttf.add_paragraph()
    p2.text = "Weeks 3 & 4: Asynchronous Extraction, Transformation & Token Chunking"
    p2.font.name = "Segoe UI"
    p2.font.size = Pt(22)
    p2.font.color.rgb = COLOR_ACCENT_SKY
    p2.space_after = Pt(22)

    # Meta tags
    meta_box = s1.shapes.add_textbox(Inches(1.4), Inches(4.3), Inches(10), Inches(1.2))
    mtf = meta_box.text_frame
    mp1 = mtf.paragraphs[0]
    mp1.text = "• Core Focus: Celery Priority Queues, Task Lifecycle Machine, and Multi-Source Extraction Connectors"
    mp1.font.name = "Segoe UI"
    mp1.font.size = Pt(13)
    mp1.font.color.rgb = COLOR_TEXT_BODY

    mp2 = mtf.add_paragraph()
    mp2.text = "• Major Milestone: Checkpoint A Delivery — HTML/MD Sanitization, SHA-256 Hashing & tiktoken Chunker"
    mp2.font.name = "Segoe UI"
    mp2.font.size = Pt(13)
    mp2.font.color.rgb = COLOR_TEXT_BODY
    mp2.space_before = Pt(4)

    mp3 = mtf.add_paragraph()
    mp3.text = "• Period: Weeks 3 & 4  |  Team: Core Ingestion Platform Team 1a  |  Status: 11 Days Ahead of Schedule"
    mp3.font.name = "Segoe UI"
    mp3.font.size = Pt(12)
    mp3.font.color.rgb = COLOR_TEXT_MUTED
    mp3.space_before = Pt(8)

    # ---------------- SLIDE 2: Week 3 Milestones (Celery & Source Extraction) ----------------
    s2 = prs.slides.add_slide(blank_layout)
    set_slide_background(s2, prs)
    add_header(s2, "Engineering Milestones (Week 3)", "Asynchronous Pipeline & Multi-Source Extraction", 
               "3-tier priority queues, resilient worker acknowledgments, and unified source normalization", 2, total_slides)

    c1_x, c1_y, c_w, c_h = Inches(0.8), Inches(1.85), Inches(5.7), Inches(4.9)
    add_card(s2, c1_x, c1_y, c_w, c_h, "1. Asynchronous Celery Pipeline", "DELIVERED", COLOR_SUCCESS)
    
    tb1 = s2.shapes.add_textbox(c1_x + Inches(0.25), c1_y + Inches(0.75), c_w - Inches(0.5), c_h - Inches(0.9))
    tf1 = tb1.text_frame
    tf1.word_wrap = True

    add_bullet(tf1, "Work Planned & Delivered", 
               "Established Celery 5.6 distributed task processing with Redis 8 broker and FIFO priority queue semantics.")
    add_bullet(tf1, "3-Tier Dedicated Queues", 
               "Configured `high_priority` (urgent tickets/queries), `default` (standard uploads), and `low_priority` (bulk email/wiki archives).")
    add_bullet(tf1, "Worker Durability Guarantees", 
               "Enforced `task_acks_late=True`, `worker_prefetch_multiplier=1` (fair queueing), and `task_reject_on_worker_lost=True`.")
    add_bullet(tf1, "7-Stage State Machine", 
               "Implemented `TaskService` tracking document states (`QUEUED` → `EXTRACTING` → ... → `COMPLETED`/`FAILED`) in PostgreSQL.")

    # Right Card: Multi-Source Extraction Layer
    c2_x = Inches(6.833)
    add_card(s2, c2_x, c1_y, c_w, c_h, "2. Multi-Source Connectors", "CONNECTORS", COLOR_PRIMARY_AZURE)
    
    tb2 = s2.shapes.add_textbox(c2_x + Inches(0.25), c1_y + Inches(0.75), c_w - Inches(0.5), c_h - Inches(0.9))
    tf2 = tb2.text_frame
    tf2.word_wrap = True

    add_bullet(tf2, "Email Connector", 
               "Parses raw MIME/RFC-822 email payloads, extracting headers, body content, sender, and thread timestamps.")
    add_bullet(tf2, "Messaging Connector", 
               "Parses Slack and Microsoft Teams JSON transcripts, resolving multi-party thread structures and channel metadata.")
    add_bullet(tf2, "Ticketing Connector", 
               "Extracts Jira and Zendesk incident tickets, preserving ticket ID, priority, author, tags, and lifecycle events.")
    add_bullet(tf2, "Wiki Connector & Resilient Retries", 
               "Extracts Confluence and Notion documents; wrapped with `@retry_with_backoff(max_retries=3)` for network fault tolerance.")

    # ---------------- SLIDE 3: Week 4 Milestones (Transformation & Chunking) ----------------
    s3 = prs.slides.add_slide(blank_layout)
    set_slide_background(s3, prs)
    add_header(s3, "Engineering Milestones (Week 4)", "Data Transformation, Hashing & Token Chunking", 
               "Reaching Milestone Checkpoint A with strict sentence boundary integrity and content deduplication", 3, total_slides)

    add_card(s3, Inches(0.8), Inches(1.85), c_w, Inches(4.9), "1. Transformation & Sanitization", "SANITIZATION", COLOR_PRIMARY_AZURE)
    tb_t1 = s3.shapes.add_textbox(Inches(1.05), Inches(2.6), c_w - Inches(0.5), Inches(4.0))
    tft1 = tb_t1.text_frame
    tft1.word_wrap = True

    add_bullet(tft1, "HTML & Markup Stripping", 
               "BeautifulSoup-powered sanitizer stripping boilerplate tags (`<script>`, `<style>`, `<nav>`, `<header>`, `<footer>`, etc.).", "🔹", COLOR_ACCENT_SKY)
    add_bullet(tft1, "Inline HTML & Bullet Cleaning", 
               "Strips inline markup (`<mark style='...'>`, `<span>`, `<br>`) and bullet symbols (`•`), preserving clean semantic prose.", "🔹", COLOR_ACCENT_SKY)
    add_bullet(tft1, "SHA-256 Deduplication Digest", 
               "Computes deterministic 64-character hex digest (`raw_content_hash`) for document change detection and deduplication.", "🔹", COLOR_ACCENT_SKY)
    add_bullet(tft1, "Multimodal Asset Extraction", 
               "Parses embedded images into `ImageReference` records supporting standard markdown and Wiki/Obsidian `![[image.jpg]]` syntax.", "🔹", COLOR_ACCENT_SKY)

    # Right Card: Token-Aware Chunking Engine
    add_card(s3, Inches(6.833), Inches(1.85), c_w, Inches(4.9), "2. Token-Aware Chunking Engine", "CHECKPOINT A", COLOR_SUCCESS)
    tb_t2 = s3.shapes.add_textbox(Inches(7.083), Inches(2.6), c_w - Inches(0.5), Inches(4.0))
    tft2 = tb_t2.text_frame
    tft2.word_wrap = True

    add_bullet(tft2, "Tokenizer Configuration", 
               "Integrated `tiktoken` (`cl100k_base`) with default 512 token ceiling and 50 token overlap.", "✔", COLOR_SUCCESS)
    add_bullet(tft2, "Sentence Boundary Integrity", 
               "Regex protection for abbreviations (`Dr.`, `Inc.`, `e.g.`, `3.14`) prevents mid-sentence truncation across all chunks.", "✔", COLOR_SUCCESS)
    add_bullet(tft2, "Positional Chunk Metadata", 
               "Every chunk is enriched with `chunk_id`, parent `document_id`, `chunk_index`, `total_chunks`, and `char_offset`.", "✔", COLOR_SUCCESS)
    add_bullet(tft2, "Multimodal Chunk Generation", 
               "Emits dedicated `IMAGE_DERIVED` chunks for image alt-text and captions, enabling unified cross-modal semantic search.", "✔", COLOR_SUCCESS)

    # ---------------- SLIDE 4: Architecture Improvements & Solved Challenges ----------------
    s4 = prs.slides.add_slide(blank_layout)
    set_slide_background(s4, prs)
    add_header(s4, "Engineering Governance", "Architectural Improvements & Challenge Resolution", 
               "Eliminating token overflow, handling irregular markdown syntax, and defining deduplication scopes", 4, total_slides)

    add_card(s4, Inches(0.8), Inches(1.85), c_w, Inches(4.9), "Technical Improvements & Fallbacks", "OPTIMIZATION", COLOR_SUCCESS)
    tb_g1 = s4.shapes.add_textbox(Inches(1.05), Inches(2.6), c_w - Inches(0.5), Inches(4.0))
    tfg1 = tb_g1.text_frame
    tfg1.word_wrap = True

    add_bullet(tfg1, "Line-Break Boundary Recognition", 
               "Enhanced sentence splitting regex to `r'(?<=[.!?])\\s+|\\n+'` so Markdown headings and bullet items without periods are naturally partitioned.", "⚡", COLOR_ACCENT_SKY)
    add_bullet(tfg1, "3-Tier Hierarchical Fallback", 
               "Sub-clause punctuation (`;`, `:`, `,`) → word boundaries → direct token slicing guarantees no chunk ever exceeds 512 tokens.", "⚡", COLOR_ACCENT_SKY)
    add_bullet(tfg1, "Space-Safe Token Validation", 
               "Candidate joined tokens are validated directly in the sliding window loop, preventing token merge overflows.", "⚡", COLOR_ACCENT_SKY)
    add_bullet(tfg1, "Short Document Optimization", 
               "Documents with total tokens ≤ 512 bypass sliding window overhead and emit exactly one unified chunk.", "⚡", COLOR_ACCENT_SKY)

    add_card(s4, Inches(6.833), Inches(1.85), c_w, Inches(4.9), "Challenges Faced & Architectural Mitigation", "RESOLVED", COLOR_PRIMARY_AZURE)
    tb_g2 = s4.shapes.add_textbox(Inches(7.083), Inches(2.6), c_w - Inches(0.5), Inches(4.0))
    tfg2 = tb_g2.text_frame
    tfg2.word_wrap = True

    add_bullet(tfg2, "Markdown Line-End Anomalies", 
               "Unpunctuated lines initially grouped into massive segments (>1,000 tokens). Resolved by treating line breaks as first-class boundaries.", "✔", COLOR_SUCCESS)
    add_bullet(tfg2, "Syntactic vs. Semantic Hashing", 
               "SHA-256 is strictly syntactic; word order shifts alter the hash. Scoped SHA-256 to document change detection, delegating semantic deduplication to dense vectors.", "✔", COLOR_SUCCESS)
    add_bullet(tfg2, "Extraction Format Heterogeneity", 
               "Disparate payload formats from 4 source channels normalized into consistent `DocumentMetadata` schemas.", "✔", COLOR_SUCCESS)
    add_bullet(tfg2, "Project Governance Status", 
               "Current Blockers: None (NA)  |  Technical Guidance Required: None (NA)  |  Support Blockers: None (NA). All systems operational.", "✔", COLOR_SUCCESS)

    # ---------------- SLIDE 5: Roadmap & Next Milestones (Sprint 4 Execution) ----------------
    s5 = prs.slides.add_slide(blank_layout)
    set_slide_background(s5, prs)
    add_header(s5, "Roadmap & Next Milestones", "Delivery Verification & Sprint 4 Execution Plan", 
               "All Checkpoint A criteria achieved; transitioning to Vector Store and Embedding generation", 5, total_slides)

    add_card(s5, Inches(0.8), Inches(1.85), c_w, Inches(4.9), "Checkpoint A Verification Status", "VERIFIED", COLOR_SUCCESS)
    tb_m1 = s5.shapes.add_textbox(Inches(1.05), Inches(2.6), c_w - Inches(0.5), Inches(4.0))
    tfm1 = tb_m1.text_frame
    tfm1.word_wrap = True

    add_bullet(tfm1, "Checkpoint A Officially Delivered", 
               "Data extraction, HTML/Markdown transformation, SHA-256 hashing, and token chunking are fully implemented.", "✅", COLOR_SUCCESS)
    add_bullet(tfm1, "Comprehensive Test Suite", 
               "38 unit tests passing across all components (Sprints 1, 2, and 3) in under 1 second with zero regressions.", "✅", COLOR_SUCCESS)
    add_bullet(tfm1, "Schedule Health", 
               "Delivered on September 16, 2026 — 11 days ahead of the September 27 deadline.", "✅", COLOR_SUCCESS)
    add_bullet(tfm1, "Visual Inspector Verification", 
               "Built-in browser-based interactive verification tool validated against complex enterprise documents.", "✅", COLOR_SUCCESS)

    add_card(s5, Inches(6.833), Inches(1.85), c_w, Inches(4.9), "Sprint 4 Roadmap (Vector DB & Embeddings)", "UP NEXT", COLOR_ACCENT_SKY)
    tb_m2 = s5.shapes.add_textbox(Inches(7.083), Inches(2.6), c_w - Inches(0.5), Inches(4.0))
    tfm2 = tb_m2.text_frame
    tfm2.word_wrap = True

    add_bullet(tfm2, "Sentence-Transformers Pipeline", 
               "Implement `all-MiniLM-L6-v2` generating 384-dimensional dense vectors with L2 unit-norm normalization.", "🎯", COLOR_ACCENT_SKY)
    add_bullet(tfm2, "Batched Embedding Inference", 
               "Configure chunk batching (up to 32 chunks) with fallback to per-chunk generation upon batch failure.", "🎯", COLOR_ACCENT_SKY)
    add_bullet(tfm2, "Qdrant Vector Database Setup", 
               "Initialize collection with COSINE distance and payload indexing on `source_type` and `document_id`.", "🎯", COLOR_ACCENT_SKY)
    add_bullet(tfm2, "End-to-End ETL Chain", 
               "Wire Celery worker task chain from extraction through transformation to vector store upsertion.", "🎯", COLOR_ACCENT_SKY)

    prs.save(output_path)
    print(f"[OK] Weeks 3 & 4 presentation generated successfully: {output_path}")

# ---------------------------------------------------------------------------
# PRESENTATION 4: WEEK 3 PROGRESS REPORT (CELERY & SOURCE EXTRACTION)
# ---------------------------------------------------------------------------
def build_week_3_presentation(output_path: str):
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank_layout = prs.slide_layouts[6]
    total_slides = 4

    # ---------------- SLIDE 1: Cover Slide ----------------
    s1 = prs.slides.add_slide(blank_layout)
    set_slide_background(s1, prs)

    side_bar = s1.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(1.0), Inches(1.8), Inches(0.12), Inches(3.8))
    side_bar.fill.solid()
    side_bar.fill.fore_color.rgb = COLOR_PRIMARY_AZURE
    side_bar.line.fill.background()

    k_box = s1.shapes.add_textbox(Inches(1.4), Inches(1.75), Inches(10), Inches(0.4))
    ktf = k_box.text_frame
    kp = ktf.paragraphs[0]
    kp.text = "PROJECT STATUS REPORT  |  MILESTONE 1A"
    kp.font.name = "Segoe UI"
    kp.font.size = Pt(13)
    kp.font.bold = True
    kp.font.color.rgb = COLOR_ACCENT_SKY

    t_box = s1.shapes.add_textbox(Inches(1.4), Inches(2.2), Inches(10.5), Inches(3.2))
    ttf = t_box.text_frame
    ttf.word_wrap = True

    p1 = ttf.paragraphs[0]
    p1.text = "Data Ingestion & Retrieval (RAG)"
    p1.font.name = "Segoe UI"
    p1.font.size = Pt(40)
    p1.font.bold = True
    p1.font.color.rgb = COLOR_TEXT_HEAD
    p1.space_after = Pt(10)

    p2 = ttf.add_paragraph()
    p2.text = "Week 3: Asynchronous Task Processing & Source Extraction Architecture"
    p2.font.name = "Segoe UI"
    p2.font.size = Pt(22)
    p2.font.color.rgb = COLOR_ACCENT_SKY
    p2.space_after = Pt(22)

    meta_box = s1.shapes.add_textbox(Inches(1.4), Inches(4.3), Inches(10), Inches(1.2))
    mtf = meta_box.text_frame
    mp1 = mtf.paragraphs[0]
    mp1.text = "• Core Focus: Celery & Redis Priority Queues, 7-Stage PostgreSQL Task State Machine"
    mp1.font.name = "Segoe UI"
    mp1.font.size = Pt(13)
    mp1.font.color.rgb = COLOR_TEXT_BODY

    mp2 = mtf.add_paragraph()
    mp2.text = "• Architectural Mechanism: Multi-Source Connectors (Email, Messaging, Ticketing, Wiki) with Backoff Retries"
    mp2.font.name = "Segoe UI"
    mp2.font.size = Pt(13)
    mp2.font.color.rgb = COLOR_TEXT_BODY
    mp2.space_before = Pt(4)

    mp3 = mtf.add_paragraph()
    mp3.text = "• Period: Week 3  |  Team: Core Ingestion Platform Team 1a  |  Status: Completed & Verified"
    mp3.font.name = "Segoe UI"
    mp3.font.size = Pt(12)
    mp3.font.color.rgb = COLOR_TEXT_MUTED
    mp3.space_before = Pt(8)

    # ---------------- SLIDE 2: Work Planned vs. Progress & Extraction Layer ----------------
    s2 = prs.slides.add_slide(blank_layout)
    set_slide_background(s2, prs)
    add_header(s2, "Work Tracking & Execution", "Work Planned vs. Technical Implementation", 
               "Establishing asynchronous Celery workers, priority queues, and multi-source extractors", 2, total_slides)

    c1_x, c1_y, c_w, c_h = Inches(0.8), Inches(1.85), Inches(5.7), Inches(4.9)
    add_card(s2, c1_x, c1_y, c_w, c_h, "1. Objectives & Execution", "COMPLETED", COLOR_SUCCESS)
    
    tb1 = s2.shapes.add_textbox(c1_x + Inches(0.25), c1_y + Inches(0.75), c_w - Inches(0.5), c_h - Inches(0.9))
    tf1 = tb1.text_frame
    tf1.word_wrap = True

    add_bullet(tf1, "Work Planned for Week 3", 
               "Set up Celery asynchronous worker infrastructure with Redis priority queues, implement 7-stage task state tracking in PostgreSQL, and build multi-source extraction connectors.")
    add_bullet(tf1, "Work Completed & Progress", 
               "Delivered the asynchronous execution engine. Configured 3 dedicated priority queues (`high_priority`, `default`, `low_priority`), built audit state machine, and created extractors for Email, Slack, Jira, and Wikis.")
    add_bullet(tf1, "Queue Durability Guarantees", 
               "Enforced `task_acks_late=True`, `worker_prefetch_multiplier=1` (fair queueing), and `task_reject_on_worker_lost=True`.")

    c2_x = Inches(6.833)
    add_card(s2, c2_x, c1_y, c_w, c_h, "2. Technical Work & Architecture", "ARCHITECTURE", COLOR_PRIMARY_AZURE)
    
    tb2 = s2.shapes.add_textbox(c2_x + Inches(0.25), c1_y + Inches(0.75), c_w - Inches(0.5), c_h - Inches(0.9))
    tf2 = tb2.text_frame
    tf2.word_wrap = True

    add_bullet(tf2, "Celery Application (`celery_app.py`, `tasks.py`)", 
               "Initialized Celery with Redis broker, mapping high-priority tasks (urgent tickets/queries), default uploads, and low-priority bulk syncs.")
    add_bullet(tf2, "Task State Machine (`task_service.py`)", 
               "Implemented database operations tracking the 7-stage lifecycle (`QUEUED` → `EXTRACTING` → ... → `COMPLETED`/`FAILED`) in PostgreSQL with timestamped JSON audit entries.")
    add_bullet(tf2, "Source Extractor Engine (`extraction.py`)", 
               "Created specialized parsers extracting text, author, timestamps, and thread IDs across all 4 channels, protected by a `@retry_with_backoff` decorator (max 3 retries).")

    # ---------------- SLIDE 3: Governance, Challenges & Support Matrix ----------------
    s3 = prs.slides.add_slide(blank_layout)
    set_slide_background(s3, prs)
    add_header(s3, "Engineering Governance", "Challenges, Guidance & Support Requirements", 
               "Navigating multi-source structural variance, error backoff strategies, and worker lifecycle", 3, total_slides)

    col_w = Inches(3.72)
    gap = Inches(0.28)
    row_y = Inches(1.85)
    row_h = Inches(4.9)

    add_card(s3, Inches(0.8), row_y, col_w, row_h, "Challenges Faced", "RISK ANALYSIS", COLOR_WARNING)
    tb_c1 = s3.shapes.add_textbox(Inches(0.95), row_y + Inches(0.75), col_w - Inches(0.3), row_h - Inches(0.9))
    tfc1 = tb_c1.text_frame
    tfc1.word_wrap = True
    add_bullet(tfc1, "Heterogeneous Payloads", 
               "Inconsistent structures between nested chat transcripts (JSON) and email archives (MIME headers) required normalization.", "⚠", COLOR_WARNING)
    add_bullet(tfc1, "Extraction Timeouts", 
               "Transient network delays during source fetching mitigated via exponential backoff ($1.0 \\times 2^{\\text{attempt}}$s).", "⚠", COLOR_WARNING)
    add_bullet(tfc1, "Worker Starvation Risk", 
               "Bulk historical jobs could starve interactive queries; resolved via dedicated queues and `prefetch=1`.", "⚠", COLOR_WARNING)

    add_card(s3, Inches(0.8) + col_w + gap, row_y, col_w, row_h, "Technical Guidance", "STATUS: CLEAR", COLOR_PRIMARY_AZURE)
    tb_c2 = s3.shapes.add_textbox(Inches(0.8) + col_w + gap + Inches(0.15), row_y + Inches(0.75), col_w - Inches(0.3), row_h - Inches(0.9))
    tfc2 = tb_c2.text_frame
    tfc2.word_wrap = True
    add_bullet(tfc2, "Metadata Standard", 
               "Normalized all extracted source payloads into strict Pydantic `DocumentMetadata` contracts.", "ℹ", COLOR_ACCENT_SKY)
    add_bullet(tfc2, "Task Routing Matrix", 
               "Validated Celery task routing configurations mapping priority flags to queue targets.", "ℹ", COLOR_ACCENT_SKY)
    add_bullet(tfc2, "Guidance Required", 
               "None (NA) — Architecture strictly aligned with project specifications and requirements.", "ℹ", COLOR_ACCENT_SKY)

    add_card(s3, Inches(0.8) + (col_w + gap)*2, row_y, col_w, row_h, "Support Requirements", "COLLABORATION", COLOR_SUCCESS)
    tb_c3 = s3.shapes.add_textbox(Inches(0.8) + (col_w + gap)*2 + Inches(0.15), row_y + Inches(0.75), col_w - Inches(0.3), row_h - Inches(0.9))
    tfc3 = tb_c3.text_frame
    tfc3.word_wrap = True
    add_bullet(tfc3, "Infrastructure Health", 
               "Local Redis and PostgreSQL containers executing hermetically with zero external network dependencies.", "✔", COLOR_SUCCESS)
    add_bullet(tfc3, "Support Blockers", 
               "None (NA) — Development environment and container orchestration running without blockers.", "✔", COLOR_SUCCESS)
    add_bullet(tfc3, "Hand-off Status", 
               "Clean extracted payloads successfully handed off to the transformation and sanitization layer.", "✔", COLOR_SUCCESS)

    # ---------------- SLIDE 4: Blockers & Next Week Roadmap ----------------
    s4 = prs.slides.add_slide(blank_layout)
    set_slide_background(s4, prs)
    add_header(s4, "Roadmap & Next Milestones", "Pending Deliverables & Week 4 Execution Plan", 
               "Transitioning from extraction infrastructure to transformation, sanitization, and token chunking", 4, total_slides)

    add_card(s4, Inches(0.8), Inches(1.85), c_w, Inches(4.9), "Current Blockers & Pending Work", "PENDING", COLOR_WARNING)
    tb_p1 = s4.shapes.add_textbox(Inches(1.05), Inches(2.6), c_w - Inches(0.5), Inches(4.0))
    tfp1 = tb_p1.text_frame
    tfp1.word_wrap = True
    add_bullet(tfp1, "Data Transformation Pipeline", 
               "HTML boilerplate stripping, Markdown delimiter cleaning, and whitespace normalization pending Week 4.", "⏳", COLOR_WARNING)
    add_bullet(tfp1, "Content Deduplication Hashing", 
               "Deterministic SHA-256 digest computation (`raw_content_hash`) scheduled for Week 4 implementation.", "⏳", COLOR_WARNING)
    add_bullet(tfp1, "Token-Aware Chunking Engine", 
               "Tokenizer integration (`tiktoken` `cl100k_base`) with sentence-boundary preservation awaiting transformation layer.", "⏳", COLOR_WARNING)
    add_bullet(tfp1, "Milestone Checkpoint A", 
               "Full transformation and chunking validation scheduled for completion at the close of Week 4.", "⏳", COLOR_WARNING)

    add_card(s4, Inches(6.833), Inches(1.85), c_w, Inches(4.9), "Plan for Next Week (Week 4 Roadmap)", "ACTION PLAN", COLOR_SUCCESS)
    tb_p2 = s4.shapes.add_textbox(Inches(7.083), Inches(2.6), c_w - Inches(0.5), Inches(4.0))
    tfp2 = tb_p2.text_frame
    tfp2.word_wrap = True
    add_bullet(tfp2, "Build Transformation Service", 
               "Develop `TransformationService` with BeautifulSoup parser to strip scripts, styles, and unwanted markup tags.", "🎯", COLOR_ACCENT_SKY)
    add_bullet(tfp2, "Implement SHA-256 Hashing", 
               "Calculate cryptographic content hash for document change detection and duplicate prevention.", "🎯", COLOR_ACCENT_SKY)
    add_bullet(tfp2, "Token Chunking Engine", 
               "Implement `TokenChunker` with 512 token ceiling, 50 token overlap, and abbreviation-safe sentence splitting.", "🎯", COLOR_ACCENT_SKY)
    add_bullet(tfp2, "Achieve Checkpoint A", 
               "Validate end-to-end extraction through transformation and chunking with comprehensive TDD unit test suites.", "🎯", COLOR_ACCENT_SKY)

    prs.save(output_path)
    print(f"[OK] Week 3 presentation generated successfully: {output_path}")

# ---------------------------------------------------------------------------
# PRESENTATION 5: WEEK 4 PROGRESS REPORT (TRANSFORMATION & CHUNKING - CHECKPOINT A)
# ---------------------------------------------------------------------------
def build_week_4_presentation(output_path: str):
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank_layout = prs.slide_layouts[6]
    total_slides = 4

    # ---------------- SLIDE 1: Cover Slide ----------------
    s1 = prs.slides.add_slide(blank_layout)
    set_slide_background(s1, prs)

    side_bar = s1.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(1.0), Inches(1.8), Inches(0.12), Inches(3.8))
    side_bar.fill.solid()
    side_bar.fill.fore_color.rgb = COLOR_PRIMARY_AZURE
    side_bar.line.fill.background()

    k_box = s1.shapes.add_textbox(Inches(1.4), Inches(1.75), Inches(10), Inches(0.4))
    ktf = k_box.text_frame
    kp = ktf.paragraphs[0]
    kp.text = "PROJECT STATUS REPORT  |  MILESTONE 1A"
    kp.font.name = "Segoe UI"
    kp.font.size = Pt(13)
    kp.font.bold = True
    kp.font.color.rgb = COLOR_ACCENT_SKY

    t_box = s1.shapes.add_textbox(Inches(1.4), Inches(2.2), Inches(10.5), Inches(3.2))
    ttf = t_box.text_frame
    ttf.word_wrap = True

    p1 = ttf.paragraphs[0]
    p1.text = "Data Ingestion & Retrieval (RAG)"
    p1.font.name = "Segoe UI"
    p1.font.size = Pt(40)
    p1.font.bold = True
    p1.font.color.rgb = COLOR_TEXT_HEAD
    p1.space_after = Pt(10)

    p2 = ttf.add_paragraph()
    p2.text = "Week 4: Data Transformation, Markup Sanitization & Token Chunking"
    p2.font.name = "Segoe UI"
    p2.font.size = Pt(22)
    p2.font.color.rgb = COLOR_ACCENT_SKY
    p2.space_after = Pt(22)

    meta_box = s1.shapes.add_textbox(Inches(1.4), Inches(4.3), Inches(10), Inches(1.2))
    mtf = meta_box.text_frame
    mp1 = mtf.paragraphs[0]
    mp1.text = "• Core Focus: BeautifulSoup HTML Sanitization, Markdown Normalization, SHA-256 Content Hashing"
    mp1.font.name = "Segoe UI"
    mp1.font.size = Pt(13)
    mp1.font.color.rgb = COLOR_TEXT_BODY

    mp2 = mtf.add_paragraph()
    mp2.text = "• Major Milestone: Checkpoint A Delivery — Token-Aware Chunking, Sentence Boundary Preservation & Sub-Clause Fallback"
    mp2.font.name = "Segoe UI"
    mp2.font.size = Pt(13)
    mp2.font.color.rgb = COLOR_TEXT_BODY
    mp2.space_before = Pt(4)

    mp3 = mtf.add_paragraph()
    mp3.text = "• Period: Week 4  |  Team: Core Ingestion Platform Team 1a  |  Status: Checkpoint A 100% Green (11 Days Early)"
    mp3.font.name = "Segoe UI"
    mp3.font.size = Pt(12)
    mp3.font.color.rgb = COLOR_TEXT_MUTED
    mp3.space_before = Pt(8)

    # ---------------- SLIDE 2: Work Planned vs. Progress & Checkpoint A Delivery ----------------
    s2 = prs.slides.add_slide(blank_layout)
    set_slide_background(s2, prs)
    add_header(s2, "Work Tracking & Execution", "Work Planned vs. Technical Implementation", 
               "Sanitizing multi-modal markup and delivering token-bounded sentence-preserving chunks", 2, total_slides)

    c1_x, c1_y, c_w, c_h = Inches(0.8), Inches(1.85), Inches(5.7), Inches(4.9)
    add_card(s2, c1_x, c1_y, c_w, c_h, "1. Objectives & Checkpoint A Delivery", "DELIVERED", COLOR_SUCCESS)
    
    tb1 = s2.shapes.add_textbox(c1_x + Inches(0.25), c1_y + Inches(0.75), c_w - Inches(0.5), c_h - Inches(0.9))
    tf1 = tb1.text_frame
    tf1.word_wrap = True

    add_bullet(tf1, "Work Planned for Week 4", 
               "Implement Transformation Service (HTML/MD stripping, SHA-256 hashing) and develop token-aware sentence-boundary chunker to reach Checkpoint A.")
    add_bullet(tf1, "Checkpoint A Officially Delivered", 
               "Fully implemented `TransformationService` and `TokenChunker`. Achieved **Checkpoint A** ahead of schedule with **38 unit tests passing (100% green)**.")
    add_bullet(tf1, "Multimodal Content Support", 
               "Extracted image references (standard markdown and Wiki/Obsidian `![[image.jpg]]` syntax) into dedicated `IMAGE_DERIVED` chunks.")

    c2_x = Inches(6.833)
    add_card(s2, c2_x, c1_y, c_w, c_h, "2. Technical Architecture & Implementation", "CHECKPOINT A", COLOR_PRIMARY_AZURE)
    
    tb2 = s2.shapes.add_textbox(c2_x + Inches(0.25), c1_y + Inches(0.75), c_w - Inches(0.5), c_h - Inches(0.9))
    tf2 = tb2.text_frame
    tf2.word_wrap = True

    add_bullet(tf2, "Transformation Service (`transformation.py`)", 
               "Built BeautifulSoup sanitizer stripping boilerplate (`<script>`, `<style>`, `<nav>`, `<header>`, `<footer>`), inline `<mark>` tags, and Unicode bullets.")
    add_bullet(tf2, "SHA-256 Content Hashing", 
               "Computes deterministic 64-character digest (`raw_content_hash`) for document change detection and deduplication.")
    add_bullet(tf2, "Token Chunking Engine (`chunking.py`)", 
               "Integrated `tiktoken` (`cl100k_base`, 512 token limit, 50 token overlap) with sentence-boundary preservation and positional metadata.")

    # ---------------- SLIDE 3: Governance, Challenges & Fallback Architecture ----------------
    s3 = prs.slides.add_slide(blank_layout)
    set_slide_background(s3, prs)
    add_header(s3, "Engineering Governance", "Technical Improvements, Fallback Architecture & Challenges", 
               "Overcoming token boundary overflows, irregular markdown syntax, and deduplication models", 3, total_slides)

    add_card(s3, Inches(0.8), Inches(1.85), c_w, Inches(4.9), "Technical Improvements & Fallbacks", "OPTIMIZATION", COLOR_SUCCESS)
    tb_g1 = s3.shapes.add_textbox(Inches(1.05), Inches(2.6), c_w - Inches(0.5), Inches(4.0))
    tfg1 = tb_g1.text_frame
    tfg1.word_wrap = True

    add_bullet(tfg1, "Line-Break Boundary Recognition", 
               "Enhanced sentence splitting regex to `r'(?<=[.!?])\\s+|\\n+'` so Markdown headings and bullet items without periods are naturally partitioned.", "⚡", COLOR_ACCENT_SKY)
    add_bullet(tfg1, "3-Tier Hierarchical Fallback", 
               "Sub-clause punctuation (`;`, `:`, `,`) → word boundaries → direct token slicing guarantees no chunk ever exceeds 512 tokens.", "⚡", COLOR_ACCENT_SKY)
    add_bullet(tfg1, "Space-Safe Token Validation", 
               "Candidate joined tokens are validated directly in the sliding window loop, preventing token merge overflows.", "⚡", COLOR_ACCENT_SKY)
    add_bullet(tfg1, "Short Document Optimization", 
               "Documents with total tokens ≤ 512 bypass sliding window overhead and emit exactly one unified chunk.", "⚡", COLOR_ACCENT_SKY)

    add_card(s3, Inches(6.833), Inches(1.85), c_w, Inches(4.9), "Challenges Faced & Architectural Mitigation", "RESOLVED", COLOR_PRIMARY_AZURE)
    tb_g2 = s3.shapes.add_textbox(Inches(7.083), Inches(2.6), c_w - Inches(0.5), Inches(4.0))
    tfg2 = tb_g2.text_frame
    tfg2.word_wrap = True

    add_bullet(tfg2, "Markdown Line-End Anomalies", 
               "Unpunctuated lines initially grouped into massive segments (>1,000 tokens). Resolved by treating line breaks as first-class boundaries.", "✔", COLOR_SUCCESS)
    add_bullet(tfg2, "Syntactic vs. Semantic Hashing", 
               "SHA-256 is strictly syntactic; word order shifts alter the hash. Scoped SHA-256 to document change detection, delegating semantic deduplication to dense vectors.", "✔", COLOR_SUCCESS)
    add_bullet(tfg2, "Inline HTML Contamination", 
               "Markdown documents embedded `<mark style='...'>` tags needing sanitization without text loss; resolved via regex stripping.", "✔", COLOR_SUCCESS)
    add_bullet(tfg2, "Project Governance Status", 
               "Current Blockers: None (NA)  |  Technical Guidance Required: None (NA)  |  Support Blockers: None (NA). All systems operational.", "✔", COLOR_SUCCESS)

    # ---------------- SLIDE 4: Checkpoint A Verification & Sprint 4 Roadmap ----------------
    s4 = prs.slides.add_slide(blank_layout)
    set_slide_background(s4, prs)
    add_header(s4, "Roadmap & Next Milestones", "Checkpoint A Verification & Sprint 4 Execution Plan", 
               "All transformation & chunking complete; transitioning to Vector Store and Embedding Pipeline", 4, total_slides)

    add_card(s4, Inches(0.8), Inches(1.85), c_w, Inches(4.9), "Checkpoint A Verification Status", "VERIFIED", COLOR_SUCCESS)
    tb_m1 = s4.shapes.add_textbox(Inches(1.05), Inches(2.6), c_w - Inches(0.5), Inches(4.0))
    tfm1 = tb_m1.text_frame
    tfm1.word_wrap = True

    add_bullet(tfm1, "Checkpoint A Officially Delivered", 
               "Data extraction, HTML/Markdown transformation, SHA-256 hashing, and token chunking are fully implemented.", "✅", COLOR_SUCCESS)
    add_bullet(tfm1, "Comprehensive Test Suite", 
               "38 unit tests passing across all components (Sprints 1, 2, and 3) in under 1 second with zero regressions.", "✅", COLOR_SUCCESS)
    add_bullet(tfm1, "Schedule Health", 
               "Delivered on September 16, 2026 — 11 days ahead of the September 27 deadline.", "✅", COLOR_SUCCESS)
    add_bullet(tfm1, "Visual Inspector Verification", 
               "Built-in browser-based interactive verification tool validated against complex enterprise documents.", "✅", COLOR_SUCCESS)

    add_card(s4, Inches(6.833), Inches(1.85), c_w, Inches(4.9), "Plan for Next Week (Sprint 4 Roadmap)", "ACTION PLAN", COLOR_ACCENT_SKY)
    tb_m2 = s4.shapes.add_textbox(Inches(7.083), Inches(2.6), c_w - Inches(0.5), Inches(4.0))
    tfm2 = tb_m2.text_frame
    tfm2.word_wrap = True

    add_bullet(tfm2, "Sentence-Transformers Pipeline", 
               "Implement `all-MiniLM-L6-v2` generating 384-dimensional dense vectors with L2 unit-norm normalization.", "🎯", COLOR_ACCENT_SKY)
    add_bullet(tfm2, "Batched Embedding Inference", 
               "Configure chunk batching (up to 32 chunks) with fallback to per-chunk generation upon batch failure.", "🎯", COLOR_ACCENT_SKY)
    add_bullet(tfm2, "Qdrant Vector Database Setup", 
               "Initialize collection with COSINE distance and payload indexing on `source_type` and `document_id`.", "🎯", COLOR_ACCENT_SKY)
    add_bullet(tfm2, "End-to-End ETL Chain", 
               "Wire Celery worker task chain from extraction through transformation to vector store upsertion.", "🎯", COLOR_ACCENT_SKY)

    prs.save(output_path)
    print(f"[OK] Week 4 presentation generated successfully: {output_path}")

# ---------------------------------------------------------------------------
# PRESENTATION 6: WEEK 5 PROGRESS REPORT (FULL CELERY ETL WIRE-UP & INGESTION API)
# ---------------------------------------------------------------------------
def build_week_5_presentation(output_path: str):
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank_layout = prs.slide_layouts[6]
    total_slides = 4

    # ---------------- SLIDE 1: Cover Slide ----------------
    s1 = prs.slides.add_slide(blank_layout)
    set_slide_background(s1, prs)

    side_bar = s1.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(1.0), Inches(1.8), Inches(0.12), Inches(3.8))
    side_bar.fill.solid()
    side_bar.fill.fore_color.rgb = COLOR_PRIMARY_AZURE
    side_bar.line.fill.background()

    k_box = s1.shapes.add_textbox(Inches(1.4), Inches(1.75), Inches(10), Inches(0.4))
    ktf = k_box.text_frame
    kp = ktf.paragraphs[0]
    kp.text = "PROJECT STATUS REPORT  |  SPRINT 5 (WEEK 5)"
    kp.font.name = "Segoe UI"
    kp.font.size = Pt(13)
    kp.font.bold = True
    kp.font.color.rgb = COLOR_ACCENT_SKY

    t_box = s1.shapes.add_textbox(Inches(1.4), Inches(2.15), Inches(10.5), Inches(1.2))
    ttf = t_box.text_frame
    ttf.word_wrap = True
    tp = ttf.paragraphs[0]
    tp.text = "Data Ingestion & Retrieval Pipeline (Service 1A)"
    tp.font.name = "Segoe UI"
    tp.font.size = Pt(36)
    tp.font.bold = True
    tp.font.color.rgb = COLOR_TEXT_HEAD

    sub_box = s1.shapes.add_textbox(Inches(1.4), Inches(3.35), Inches(10.5), Inches(0.8))
    stf = sub_box.text_frame
    stf.word_wrap = True
    sp = stf.paragraphs[0]
    sp.text = "Sprint 5: Full Celery ETL Task Chain, FastAPI Ingestion API & Interactive Pipeline Visualizer"
    sp.font.name = "Segoe UI"
    sp.font.size = Pt(18)
    sp.font.color.rgb = COLOR_TEXT_MUTED

    m_box = s1.shapes.add_textbox(Inches(1.4), Inches(4.25), Inches(10.5), Inches(1.5))
    mtf = m_box.text_frame
    mtf.word_wrap = True

    add_bullet(mtf, "Core Focus", "End-to-End Asynchronous Workflow, Priority Queue Dispatching, REST Ingestion Endpoints & Task Status Polling.", "⚡", COLOR_ACCENT_SKY, space_before=6)
    add_bullet(mtf, "Major Milestone", "Full Asynchronous Pipeline Operational (HTTP Ingestion to PostgreSQL & Qdrant Storage) + Live Visualisation Dashboard.", "🎯", COLOR_PRIMARY_AZURE, space_before=4)
    add_bullet(mtf, "Period & Health", "Sprint 5 (Oct 5–11, 2026)  |  Team 1a (Core Ingestion)  |  Status: 100% Verified & Green (62/62 Unit & E2E Tests Passing).", "✅", COLOR_SUCCESS, space_before=4)

    # ---------------- SLIDE 2: Work Planned vs. Technical Implementation ----------------
    s2 = prs.slides.add_slide(blank_layout)
    set_slide_background(s2, prs)
    add_header(s2, "Work Tracking & Architecture", "Work Planned vs. Technical Implementation", 
               "Connecting Celery asynchronous ETL, FastAPI REST routes, and real-time state polling", 2, total_slides)

    c1_x, c1_y, c_w, c_h = Inches(0.8), Inches(1.85), Inches(5.7), Inches(4.9)
    add_card(s2, c1_x, c1_y, c_w, c_h, "1. Objectives & Work Completed", "DELIVERED", COLOR_SUCCESS)
    
    tb1 = s2.shapes.add_textbox(c1_x + Inches(0.25), c1_y + Inches(0.75), c_w - Inches(0.5), c_h - Inches(0.9))
    tf1 = tb1.text_frame
    tf1.word_wrap = True

    add_bullet(tf1, "Work Planned for Sprint 5", 
               "Wire end-to-end Celery ETL pipeline connecting Extract -> Transform -> Chunk -> Persist -> Embed -> Qdrant Index; expose FastAPI `POST /api/v1/documents` and polling `GET /api/v1/tasks/{task_id}`; enforce API key auth and 50MB payload limits; deliver interactive demo dashboard.")
    add_bullet(tf1, "Work Completed & Progress", 
               "Delivered 100% of planned Sprint 5 capabilities. End-to-end task chain operational across all 7 lifecycle stages (`QUEUED` to `COMPLETED`). Ingestion and polling endpoints live. Interactive visualization dashboard completed and connected to live services.")
    add_bullet(tf1, "Test & Verification Coverage", 
               "62 unit, integration, and E2E tests passing 100% green across Celery queues, database models, embedding, chunking, and API endpoints.")

    c2_x = Inches(6.833)
    add_card(s2, c2_x, c1_y, c_w, c_h, "2. Technical Work & Architecture", "CORE ETL & API", COLOR_PRIMARY_AZURE)
    
    tb2 = s2.shapes.add_textbox(c2_x + Inches(0.25), c1_y + Inches(0.75), c_w - Inches(0.5), c_h - Inches(0.9))
    tf2 = tb2.text_frame
    tf2.word_wrap = True

    add_bullet(tf2, "Celery Worker Task Chain (`tasks.py`)", 
               "Built `process_document_pipeline` executing extraction, HTML/MD cleaning, 512-token chunking, PostgreSQL chunk persistence (`ChunkDBRecord`), batch embedding (384-dim), and Qdrant vector upserting with automatic rollback on error.")
    add_bullet(tf2, "FastAPI Ingestion & Polling (`ingestion.py`)", 
               "Implemented `POST /api/v1/documents` returning `HTTP 202 Accepted` with `task_id` and status URL, with duplicate prevention and priority-based queue routing (`high_priority` vs `default`). Implemented `GET /api/v1/tasks/{task_id}` for real-time lifecycle tracking.")
    add_bullet(tf2, "Security & Size Limiter (`auth.py`)", 
               "Implemented `verify_api_key` dependency validating against `settings.API_KEYS` (HTTP 401) and `PayloadSizeLimitMiddleware` strictly rejecting requests >50MB with HTTP 413.")
    add_bullet(tf2, "Interactive Visualizer (`visualizer.py` & HTML)", 
               "Built live 4-stage pipeline inspection dashboard (`pipeline_visualisation.html`) with token heatmaps, cosine similarity matrices, live Qdrant health probes, and live PostgreSQL table viewer.")

    # ---------------- SLIDE 3: Engineering Governance & Architecture Decisions ----------------
    s3 = prs.slides.add_slide(blank_layout)
    set_slide_background(s3, prs)
    add_header(s3, "Engineering Governance", "Improvements Made, Challenges Faced & Guidance Matrix", 
               "Architectural optimizations, execution isolation, and cross-team dependencies", 3, total_slides)

    add_card(s3, Inches(0.8), Inches(1.85), c_w, Inches(4.9), "Technical Improvements Made", "OPTIMIZATION", COLOR_SUCCESS)
    tb_g1 = s3.shapes.add_textbox(Inches(1.05), Inches(2.6), c_w - Inches(0.5), Inches(4.0))
    tfg1 = tb_g1.text_frame
    tfg1.word_wrap = True

    add_bullet(tfg1, "Dynamic Priority Queue Dispatch", 
               "Submissions with `priority=high` are automatically routed to the Celery `high_priority` queue for strict SLA isolation.", "⚡", COLOR_ACCENT_SKY)
    add_bullet(tfg1, "Idempotent Storage & Relational Sync", 
               "Document re-ingestion atomically clears old chunk records in PostgreSQL and overwrites vector points in Qdrant, preventing orphaned records.", "⚡", COLOR_ACCENT_SKY)
    add_bullet(tfg1, "Lifespan Model Pre-Warming", 
               "Added background pre-warming thread during FastAPI app startup to eliminate initial inference latency spikes for live demos.", "⚡", COLOR_ACCENT_SKY)
    add_bullet(tfg1, "Dual-Mode Visualizer Architecture", 
               "Created unified browser UI that works seamlessly both standalone (client-side fallback) and live-connected via REST to FastAPI.", "⚡", COLOR_ACCENT_SKY)

    add_card(s3, Inches(6.833), Inches(1.85), c_w, Inches(4.9), "Challenges Faced & Governance Matrix", "RESOLVED", COLOR_PRIMARY_AZURE)
    tb_g2 = s3.shapes.add_textbox(Inches(7.083), Inches(2.6), c_w - Inches(0.5), Inches(4.0))
    tfg2 = tb_g2.text_frame
    tfg2.word_wrap = True

    add_bullet(tfg2, "Windows Celery Process Isolation", 
               "Celery prefork is unsupported on Windows; configured worker with `-P solo` pool for robust local daemon execution.", "✔", COLOR_SUCCESS)
    add_bullet(tfg2, "Model Caching & Unit Test Isolation", 
               "Global caching in `EmbeddingService` interfered with lazy-load test mocks; resolved by isolating mock detection and properties cleanly.", "✔", COLOR_SUCCESS)
    add_bullet(tfg2, "Technical Guidance Required", 
               "None (NA) — Architecture and API contracts with upstream teams are fully stabilized and compliant with specifications.", "✔", COLOR_SUCCESS)
    add_bullet(tfg2, "Suggestions & Support Required", 
               "Upstream Teams 1b (Multi-Agent Orchestration) and 1c (Interface Governance) sample schemas for joint contract rehearsal ahead of Checkpoint B.", "✔", COLOR_SUCCESS)

    # ---------------- SLIDE 4: Blockers & Next Week Roadmap ----------------
    s4 = prs.slides.add_slide(blank_layout)
    set_slide_background(s4, prs)
    add_header(s4, "Roadmap & Next Milestones", "Pending Deliverables & Sprint 6 Execution Plan", 
               "Zero open blockers; transitioning to Semantic Search API (<2s SLA) and Webhook Dispatch Engine", 4, total_slides)

    add_card(s4, Inches(0.8), Inches(1.85), c_w, Inches(4.9), "Pending Work & Active Blockers", "ZERO BLOCKERS", COLOR_SUCCESS)
    tb_m1 = s4.shapes.add_textbox(Inches(1.05), Inches(2.6), c_w - Inches(0.5), Inches(4.0))
    tfm1 = tb_m1.text_frame
    tfm1.word_wrap = True

    add_bullet(tfm1, "Zero Critical Defects", 
               "All Sprint 5 milestones (ETL wire-up, REST ingestion, task state polling, visualizer dashboard, and persistence) verified green.", "✅", COLOR_SUCCESS)
    add_bullet(tfm1, "Pending Work Status", 
               "None for Sprint 5. All scheduled work for Week 5 is 100% complete and verified against live services.", "✅", COLOR_SUCCESS)
    add_bullet(tfm1, "System Health", 
               "Docker containers (PostgreSQL, Qdrant, Redis), Celery worker, and FastAPI Uvicorn running live with healthy status probes.", "✅", COLOR_SUCCESS)

    add_card(s4, Inches(6.833), Inches(1.85), c_w, Inches(4.9), "Plan for Next Week (Sprint 6 Roadmap)", "CHECKPOINT B", COLOR_ACCENT_SKY)
    tb_m2 = s4.shapes.add_textbox(Inches(7.083), Inches(2.6), c_w - Inches(0.5), Inches(4.0))
    tfm2 = tb_m2.text_frame
    tfm2.word_wrap = True

    add_bullet(tfm2, "Unified Semantic Search Route (`search.py`)", 
               "Implement `POST /api/v1/search` with cosine similarity lookup, metadata filtering (source, author, date, modality), and <2s latency SLA.", "🎯", COLOR_ACCENT_SKY)
    add_bullet(tfm2, "Outbound Webhook Engine (`webhooks.py`)", 
               "Build Webhook registration CRUD and asynchronous HMAC-SHA256 event dispatch service for `document.completed` and `document.failed`.", "🎯", COLOR_ACCENT_SKY)
    add_bullet(tfm2, "Resilient Webhook Dispatch", 
               "Implement exponential backoff retry mechanism (up to 5 attempts) with delivery audit logging in PostgreSQL.", "🎯", COLOR_ACCENT_SKY)
    add_bullet(tfm2, "Deliver Milestone Checkpoint B", 
               "Complete all requirements for Checkpoint B (Semantic Search & Outbound Event Webhooks Operational).", "🎯", COLOR_ACCENT_SKY)

    prs.save(output_path)
    print(f"[OK] Week 5 presentation generated successfully: {output_path}")

# ---------------------------------------------------------------------------
# PRESENTATION 7: WEEK 7 PROGRESS REPORT (COMPREHENSIVE TEST AUDIT & SEMANTIC API)
# ---------------------------------------------------------------------------
def build_week_7_presentation(output_path: str):
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank_layout = prs.slide_layouts[6]
    total_slides = 6

    # ---------------- SLIDE 1: Cover Slide ----------------
    s1 = prs.slides.add_slide(blank_layout)
    set_slide_background(s1, prs)

    side_bar = s1.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(1.0), Inches(1.8), Inches(0.12), Inches(3.8))
    side_bar.fill.solid()
    side_bar.fill.fore_color.rgb = COLOR_PRIMARY_AZURE
    side_bar.line.fill.background()

    k_box = s1.shapes.add_textbox(Inches(1.4), Inches(1.75), Inches(10), Inches(0.4))
    ktf = k_box.text_frame
    kp = ktf.paragraphs[0]
    kp.text = "PROJECT STATUS REPORT  |  WEEK 7 (SPRINT 6 KICKOFF)"
    kp.font.name = "Segoe UI"
    kp.font.size = Pt(13)
    kp.font.bold = True
    kp.font.color.rgb = COLOR_ACCENT_SKY

    t_box = s1.shapes.add_textbox(Inches(1.4), Inches(2.15), Inches(10.5), Inches(1.2))
    ttf = t_box.text_frame
    ttf.word_wrap = True
    tp = ttf.paragraphs[0]
    tp.text = "Data Ingestion & Retrieval Pipeline (Service 1A)"
    tp.font.name = "Segoe UI"
    tp.font.size = Pt(36)
    tp.font.bold = True
    tp.font.color.rgb = COLOR_TEXT_HEAD

    sub_box = s1.shapes.add_textbox(Inches(1.4), Inches(3.35), Inches(10.5), Inches(0.8))
    stf = sub_box.text_frame
    stf.word_wrap = True
    sp = stf.paragraphs[0]
    sp.text = "Comprehensive Test Verification Audit & Transition to Unified Semantic Search API"
    sp.font.name = "Segoe UI"
    sp.font.size = Pt(18)
    sp.font.color.rgb = COLOR_TEXT_MUTED

    m_box = s1.shapes.add_textbox(Inches(1.4), Inches(4.25), Inches(10.5), Inches(1.5))
    mtf = m_box.text_frame
    mtf.word_wrap = True

    add_bullet(mtf, "Core Focus", "Rigorous Test Verification Across All Previous Phases, Regression Hardening & Advancing Test Progression.", "⚡", COLOR_ACCENT_SKY, space_before=6)
    add_bullet(mtf, "Next Major Milestone", "Sprint 6 Semantic Search API (POST /api/v1/search with <2s SLA) & HMAC-SHA256 Webhook Engine.", "🎯", COLOR_PRIMARY_AZURE, space_before=4)
    add_bullet(mtf, "Period & System Health", "Week 7 (Oct 12–18, 2026)  |  Team 1a (Core Ingestion)  |  Status: 100% Verified (62/62 Unit & E2E Tests Passing Green).", "✅", COLOR_SUCCESS, space_before=4)

    # ---------------- SLIDE 2: Test Verification & Audit Scorecard ----------------
    s2 = prs.slides.add_slide(blank_layout)
    set_slide_background(s2, prs)
    add_header(s2, "Quality Assurance & System Verification", "Comprehensive Test Audit & Quality Scorecard", 
               "Thorough multi-tier validation across all pipeline components confirms zero defects and 100% green pass rate", 2, total_slides)

    c1_x, c1_y, c_w, c_h = Inches(0.8), Inches(1.85), Inches(5.7), Inches(5.0)
    add_card(s2, c1_x, c1_y, c_w, c_h, "1. Full Test Suite Audit & Metrics", "62/62 PASSED", COLOR_SUCCESS)
    
    tb1 = s2.shapes.add_textbox(c1_x + Inches(0.25), c1_y + Inches(0.75), c_w - Inches(0.5), c_h - Inches(0.9))
    tf1 = tb1.text_frame
    tf1.word_wrap = True

    add_bullet(tf1, "100% Test Pass Rate", 
               "All 62 unit, integration, and end-to-end tests passing green across 7 core phases with zero failures, zero skips, and zero broken contracts.", "✔", COLOR_SUCCESS, space_before=4)
    add_bullet(tf1, "Rapid Test Execution", 
               "Full regression test suite executes in ~58 seconds, including cold ML model pre-warming (sentence-transformers) and local Qdrant vector operations.", "⚡", COLOR_ACCENT_SKY, space_before=6)
    add_bullet(tf1, "Zero Regressions Detected", 
               "Extensive boundary testing verifies zero regressions across data extraction, sanitization, chunking, embedding, database storage, and REST API handlers.", "🛡", COLOR_PRIMARY_AZURE, space_before=6)
    add_bullet(tf1, "Test Progression Strategy", 
               "All completed phases are permanently locked behind automated CI/PyTest gates. Testing progresses next week with retrieval SLA benchmarks (<2s) and HMAC webhook signing verification.", "📈", COLOR_ACCENT_SKY, space_before=6)

    c2_x = Inches(6.833)
    add_card(s2, c2_x, c1_y, c_w, c_h, "2. Quality Verification Across Phases", "100% VERIFIED", COLOR_PRIMARY_AZURE)
    
    tb2 = s2.shapes.add_textbox(c2_x + Inches(0.25), c1_y + Inches(0.75), c_w - Inches(0.5), c_h - Inches(0.9))
    tf2 = tb2.text_frame
    tf2.word_wrap = True

    add_bullet(tf2, "Phases 1-3: Ingestion & Text Processing", 
               "Verified robust extraction across 4 corporate data formats (Email, Messaging, Jira, Wiki), HTML/Markdown sanitization, and 512-token sentence-bounded chunking with 19 passed tests.", "▪", COLOR_ACCENT_SKY, space_before=4)
    add_bullet(tf2, "Phases 4-5: Embedding & Vector Storage", 
               "Verified dense 384-dimensional vector embedding with L2 unit norm, batch fallbacks, and Qdrant collection upserts, payload filters, and idempotent replacement with 14 passed tests.", "▪", COLOR_ACCENT_SKY, space_before=6)
    add_bullet(tf2, "Phase 6: Relational Persistence & State", 
               "Verified PostgreSQL schema models, cascading foreign keys, Pydantic schemas, and 7-stage task state transitions (`QUEUED` to `COMPLETED`) with 16 passed tests.", "▪", COLOR_ACCENT_SKY, space_before=6)
    add_bullet(tf2, "Phase 7: Celery Queues & Ingestion API", 
               "Verified Redis priority queues, API Key security, 50MB payload limits, REST ingestion endpoints, and full asynchronous ETL task chain with 13 passed tests.", "▪", COLOR_ACCENT_SKY, space_before=6)

    # ---------------- SLIDE 3: Phase-by-Phase Tests (Part 1: Extraction, Transform & Chunking) ----------------
    s3 = prs.slides.add_slide(blank_layout)
    set_slide_background(s3, prs)
    add_header(s3, "Phase-by-Phase Verification (Part 1)", "Passed Tests: Extraction, Transformation & Chunking", 
               "Granular breakdown of 19 verified test cases across Phase 1, Phase 2, and Phase 3", 3, total_slides)

    add_card(s3, c1_x, c1_y, c_w, c_h, "Phase 1: Multi-Source Extraction", "6/6 PASSED", COLOR_SUCCESS)
    tb_p1 = s3.shapes.add_textbox(c1_x + Inches(0.25), c1_y + Inches(0.75), c_w - Inches(0.5), c_h - Inches(0.9))
    tf_p1 = tb_p1.text_frame
    tf_p1.word_wrap = True

    add_bullet(tf_p1, "test_extract_email", "Validates raw RFC email parsing, sender/recipient capture, and message body extraction.", "✔", COLOR_SUCCESS, space_before=2, font_size=9.5)
    add_bullet(tf_p1, "test_extract_messaging", "Verifies Slack/Teams chat payload parsing and thread conversation metadata capture.", "✔", COLOR_SUCCESS, space_before=2, font_size=9.5)
    add_bullet(tf_p1, "test_extract_ticketing", "Validates Jira issue parsing, ticket keys, summary, description, and status tags.", "✔", COLOR_SUCCESS, space_before=2, font_size=9.5)
    add_bullet(tf_p1, "test_extract_wiki", "Validates Confluence/Wiki page extraction, headers, links, and markdown structure.", "✔", COLOR_SUCCESS, space_before=2, font_size=9.5)
    add_bullet(tf_p1, "test_retry_with_backoff_success", "Verifies exponential backoff decorator recovers on transient API errors.", "✔", COLOR_SUCCESS, space_before=2, font_size=9.5)
    add_bullet(tf_p1, "test_retry_with_backoff_exhaustion", "Confirms graceful error propagation after 3 failed network retries.", "✔", COLOR_SUCCESS, space_before=2, font_size=9.5)

    add_card(s3, c2_x, c1_y, c_w, c_h, "Phases 2 & 3: Transformation & Chunking", "13/13 PASSED", COLOR_SUCCESS)
    tb_p2 = s3.shapes.add_textbox(c2_x + Inches(0.25), c1_y + Inches(0.75), c_w - Inches(0.5), c_h - Inches(0.9))
    tf_p2 = tb_p2.text_frame
    tf_p2.word_wrap = True

    add_bullet(tf_p2, "test_clean_html_strips_boilerplate", "Strips <script>, <style>, <nav>, <header>, and <footer> tags.", "✔", COLOR_ACCENT_SKY, space_before=1, font_size=9.0)
    add_bullet(tf_p2, "test_clean_html_extracts_images", "Parses embedded <img> tags and generates ImageReference objects.", "✔", COLOR_ACCENT_SKY, space_before=1, font_size=9.0)
    add_bullet(tf_p2, "test_clean_markdown", "Cleans Markdown formatting, code blocks, tables, and frontmatter.", "✔", COLOR_ACCENT_SKY, space_before=1, font_size=9.0)
    add_bullet(tf_p2, "test_compute_content_hash", "Computes deterministic 64-char SHA-256 digest for deduplication.", "✔", COLOR_ACCENT_SKY, space_before=1, font_size=9.0)
    add_bullet(tf_p2, "test_normalize_document", "Converts raw payloads to strongly typed NormalizedDocument schema.", "✔", COLOR_ACCENT_SKY, space_before=1, font_size=9.0)
    add_bullet(tf_p2, "test_clean_markdown_strips_inline_html", "Sanitizes inline HTML tags and Obsidian ![[image]] wiki syntax.", "✔", COLOR_ACCENT_SKY, space_before=1, font_size=9.0)
    add_bullet(tf_p2, "test_split_into_sentences_abbreviations", "Sentence splitter preserves titles (Dr., e.g., Inc.) without splitting.", "✔", COLOR_PRIMARY_AZURE, space_before=2, font_size=9.0)
    add_bullet(tf_p2, "test_chunk_short_document", "Short-doc optimization: total tokens ≤ 512 emit single unified chunk.", "✔", COLOR_PRIMARY_AZURE, space_before=1, font_size=9.0)
    add_bullet(tf_p2, "test_chunk_long_document_boundaries", "512-token chunks with 50-token overlap preserving sentence bounds.", "✔", COLOR_PRIMARY_AZURE, space_before=1, font_size=9.0)
    add_bullet(tf_p2, "test_chunk_with_multimodal_images", "Generates dedicated IMAGE_DERIVED chunks for extracted media.", "✔", COLOR_PRIMARY_AZURE, space_before=1, font_size=9.0)
    add_bullet(tf_p2, "test_chunk_markdown_newline_splits", "Splits unpunctuated Markdown headings cleanly on newline boundaries.", "✔", COLOR_PRIMARY_AZURE, space_before=1, font_size=9.0)
    add_bullet(tf_p2, "test_hierarchical_clause_fallback", "Recursively slices oversized sentences across punctuation (;, :, ,).", "✔", COLOR_PRIMARY_AZURE, space_before=1, font_size=9.0)

    # ---------------- SLIDE 4: Phase-by-Phase Tests (Part 2: Embeddings & Vector DB) ----------------
    s4 = prs.slides.add_slide(blank_layout)
    set_slide_background(s4, prs)
    add_header(s4, "Phase-by-Phase Verification (Part 2)", "Passed Tests: Dense Embeddings & Vector Database", 
               "Granular breakdown of 14 verified test cases across Phase 4 and Phase 5", 4, total_slides)

    add_card(s4, c1_x, c1_y, c_w, c_h, "Phase 4: Dense Vector Embeddings", "7/7 PASSED", COLOR_SUCCESS)
    tb_p4 = s4.shapes.add_textbox(c1_x + Inches(0.25), c1_y + Inches(0.75), c_w - Inches(0.5), c_h - Inches(0.9))
    tf_p4 = tb_p4.text_frame
    tf_p4.word_wrap = True

    add_bullet(tf_p4, "test_embed_texts_empty", "Returns empty vector list for zero-length inputs without invoking model.", "✔", COLOR_SUCCESS, space_before=2, font_size=9.5)
    add_bullet(tf_p4, "test_embed_texts_dimension_and_unit_norm", "Generates 384-dimensional dense vectors with strict L2 unit norm (||v||₂ = 1.0).", "✔", COLOR_SUCCESS, space_before=2, font_size=9.5)
    add_bullet(tf_p4, "test_embed_texts_batches_up_to_32", "Validates chunk batching loop efficiently slices inputs into batches of 32.", "✔", COLOR_SUCCESS, space_before=2, font_size=9.5)
    add_bullet(tf_p4, "test_embed_texts_batch_fallback_on_error", "Catches batch inference errors and gracefully falls back to per-chunk inference.", "✔", COLOR_SUCCESS, space_before=2, font_size=9.5)
    add_bullet(tf_p4, "test_embed_texts_skips_irrecoverable_chunks", "Isolates corrupt text chunks and continues processing remainder of batch.", "✔", COLOR_SUCCESS, space_before=2, font_size=9.5)
    add_bullet(tf_p4, "test_embed_chunks_returns_records", "Outputs structured EmbeddingRecord objects with vector & document metadata.", "✔", COLOR_SUCCESS, space_before=2, font_size=9.5)
    add_bullet(tf_p4, "test_model_lazy_load", "Confirms SentenceTransformer model loads lazily on first access to save memory.", "✔", COLOR_SUCCESS, space_before=2, font_size=9.5)

    add_card(s4, c2_x, c1_y, c_w, c_h, "Phase 5: Qdrant Vector DB & Indexing", "7/7 PASSED", COLOR_SUCCESS)
    tb_p5 = s4.shapes.add_textbox(c2_x + Inches(0.25), c1_y + Inches(0.75), c_w - Inches(0.5), c_h - Inches(0.9))
    tf_p5 = tb_p5.text_frame
    tf_p5.word_wrap = True

    add_bullet(tf_p5, "test_init_collection_creates_collection", "Creates corporate_knowledge collection with 384-dim Cosine distance metric.", "✔", COLOR_PRIMARY_AZURE, space_before=2, font_size=9.5)
    add_bullet(tf_p5, "test_init_collection_idempotent", "Verifies repeated collection initialization safely preserves existing vectors.", "✔", COLOR_PRIMARY_AZURE, space_before=2, font_size=9.5)
    add_bullet(tf_p5, "test_upsert_and_search_similar", "Upserts vectors and validates Cosine similarity search returns ranked results.", "✔", COLOR_PRIMARY_AZURE, space_before=2, font_size=9.5)
    add_bullet(tf_p5, "test_upsert_replaces_existing_points", "Confirms idempotent deletion of prior document points before re-indexing.", "✔", COLOR_PRIMARY_AZURE, space_before=2, font_size=9.5)
    add_bullet(tf_p5, "test_search_similar_with_filters", "Verifies payload filtering by source_type, document_id, and content modality.", "✔", COLOR_PRIMARY_AZURE, space_before=2, font_size=9.5)
    add_bullet(tf_p5, "test_upsert_retries_transient_errors", "Verifies automatic 3-retry loop with exponential backoff on connection glitches.", "✔", COLOR_PRIMARY_AZURE, space_before=2, font_size=9.5)
    add_bullet(tf_p5, "test_upsert_raises_after_max_retries", "Confirms unrecoverable vector store errors fail fast with detailed logging.", "✔", COLOR_PRIMARY_AZURE, space_before=2, font_size=9.5)

    # ---------------- SLIDE 5: Phase-by-Phase Tests (Part 3: Persistence, Celery & API) ----------------
    s5 = prs.slides.add_slide(blank_layout)
    set_slide_background(s5, prs)
    add_header(s5, "Phase-by-Phase Verification (Part 3)", "Passed Tests: Relational Storage, Celery & Ingestion API", 
               "Granular breakdown of 29 verified test cases across Phase 6 and Phase 7", 5, total_slides)

    add_card(s5, c1_x, c1_y, c_w, c_h, "Phase 6: Persistence, Schemas & Task State", "16/16 PASSED", COLOR_SUCCESS)
    tb_p6 = s5.shapes.add_textbox(c1_x + Inches(0.25), c1_y + Inches(0.75), c_w - Inches(0.5), c_h - Inches(0.9))
    tf_p6 = tb_p6.text_frame
    tf_p6.word_wrap = True

    add_bullet(tf_p6, "Database Models (3 Tests)", 
               "test_document_and_chunk_creation (PostgreSQL cascading foreign keys), test_task_record_lifecycle (7 lifecycle stages), test_webhook_subscriber_and_log.", "▪", COLOR_ACCENT_SKY, space_before=1, font_size=9.0)
    add_bullet(tf_p6, "Document & Task Schemas (5 Tests)", 
               "test_document_metadata_defaults, test_normalized_document_creation, test_chunk_record_validation, test_embedding_record, test_api_models.", "▪", COLOR_ACCENT_SKY, space_before=2, font_size=9.0)
    add_bullet(tf_p6, "Enums & State Models (4 Tests)", 
               "test_source_type_values (4 sources), test_content_modality_values (TEXT/IMAGE), test_webhook_event_type_values, test_task_stage_lifecycle.", "▪", COLOR_ACCENT_SKY, space_before=2, font_size=9.0)
    add_bullet(tf_p6, "Task Service State Machine (4 Tests)", 
               "test_create_task, test_update_stage_transitions (QUEUED -> COMPLETED), test_mark_failed (trace logging), test_get_task_status (polling metrics).", "▪", COLOR_ACCENT_SKY, space_before=2, font_size=9.0)

    add_card(s5, c2_x, c1_y, c_w, c_h, "Phase 7: Celery Queues & Ingestion API", "13/13 PASSED", COLOR_SUCCESS)
    tb_p7 = s5.shapes.add_textbox(c2_x + Inches(0.25), c1_y + Inches(0.75), c_w - Inches(0.5), c_h - Inches(0.9))
    tf_p7 = tb_p7.text_frame
    tf_p7.word_wrap = True

    add_bullet(tf_p7, "Celery Priority Queue Architecture (3 Tests)", 
               "test_celery_app_initialization (Redis broker setup), test_celery_priority_queues_defined (high/default/low queues), test_celery_task_routes.", "▪", COLOR_PRIMARY_AZURE, space_before=1, font_size=9.0)
    add_bullet(tf_p7, "API Security & Request Limiting (3 Tests)", 
               "test_auth_missing_api_key_returns_401, test_auth_invalid_api_key_returns_401, test_payload_too_large_returns_413 (50MB threshold enforcement).", "▪", COLOR_PRIMARY_AZURE, space_before=2, font_size=9.0)
    add_bullet(tf_p7, "Ingestion & Task Polling Endpoints (4 Tests)", 
               "test_submit_document_success (202 Accepted + task_id), test_submit_document_priority_queue, test_submit_document_deduplication, test_get_task_status_success/404.", "▪", COLOR_PRIMARY_AZURE, space_before=2, font_size=9.0)
    add_bullet(tf_p7, "End-to-End Pipeline Execution (2 Tests)", 
               "test_process_document_pipeline_e2e (Full Extract -> Transform -> Chunk -> Embed -> Index flow), test_process_document_pipeline_failure_handling.", "▪", COLOR_PRIMARY_AZURE, space_before=2, font_size=9.0)

    # ---------------- SLIDE 6: Next Phase Roadmap (Semantic Search API) ----------------
    s6 = prs.slides.add_slide(blank_layout)
    set_slide_background(s6, prs)
    add_header(s6, "Next Phase Roadmap", "Upcoming Milestone: Unified Semantic Search API (Sprint 6)", 
               "Transitioning from thoroughly verified ingestion core to low-latency retrieval & HMAC event dispatch", 6, total_slides)

    add_card(s6, c1_x, c1_y, c_w, c_h, "1. Core Implementation: Semantic Search API", "NEXT WEEK TARGET", COLOR_ACCENT_SKY)
    tb_m1 = s6.shapes.add_textbox(c1_x + Inches(0.25), c1_y + Inches(0.75), c_w - Inches(0.5), c_h - Inches(0.9))
    tf_m1 = tb_m1.text_frame
    tf_m1.word_wrap = True

    add_bullet(tf_m1, "Production Endpoint (POST /api/v1/search)", 
               "Implement unified semantic search endpoint accepting query string, metadata filter dict, and top_k parameter (1–100, default 10).", "🎯", COLOR_ACCENT_SKY, space_before=4)
    add_bullet(tf_m1, "Sub-2-Second Latency SLA (<2.0s)", 
               "Ensure query vectorization and Qdrant approximate nearest neighbor search return in <2s (live benchmarked at <35ms in test environment).", "⚡", COLOR_ACCENT_SKY, space_before=6)
    add_bullet(tf_m1, "Rich Multi-Modal & Metadata Filtering", 
               "Translate incoming search filters into native Qdrant Match/Range conditions for source_type, author, date range, and modality (text vs image_derived).", "🔍", COLOR_ACCENT_SKY, space_before=6)
    add_bullet(tf_m1, "High-Availability Fault Tolerance", 
               "Return HTTP 503 Service Unavailable with Retry-After header when Qdrant vector database is unreachable or recovering.", "🛡", COLOR_ACCENT_SKY, space_before=6)

    add_card(s6, c2_x, c1_y, c_w, c_h, "2. Outbound Webhooks & Checkpoint B Delivery", "CHECKPOINT B", COLOR_PRIMARY_AZURE)
    tb_m2 = s6.shapes.add_textbox(c2_x + Inches(0.25), c1_y + Inches(0.75), c_w - Inches(0.5), c_h - Inches(0.9))
    tf_m2 = tb_m2.text_frame
    tf_m2.word_wrap = True

    add_bullet(tf_m2, "Webhook Management Endpoints (/api/v1/webhooks)", 
               "Implement REST CRUD endpoints for subscriber registration, URL updates, and event filtering (document.completed, document.failed).", "🎯", COLOR_PRIMARY_AZURE, space_before=4)
    add_bullet(tf_m2, "HMAC-SHA256 Cryptographic Signing", 
               "Sign outgoing HTTP POST event payloads with HMAC-SHA256 signature in X-Hub-Signature-256 header for recipient authentication.", "🔒", COLOR_PRIMARY_AZURE, space_before=6)
    add_bullet(tf_m2, "Resilient Async Dispatcher & Circuit Breaker", 
               "Asynchronous HTTPX worker with exponential backoff (up to 5 retries, 10s timeout), audit logging in PostgreSQL, and subscriber health tracking.", "⚡", COLOR_PRIMARY_AZURE, space_before=6)
    add_bullet(tf_m2, "Milestone Checkpoint B Official Delivery", 
               "Deliver Checkpoint B (Semantic Search & Outbound Event Webhooks fully operational) ahead of schedule.", "🏆", COLOR_PRIMARY_AZURE, space_before=6)

    prs.save(output_path)
    print(f"[OK] Week 7 presentation generated successfully: {output_path}")

if __name__ == "__main__":
    script_dir = os.path.dirname(os.path.abspath(__file__))
    decks_dir = os.path.join(script_dir, "decks")
    os.makedirs(decks_dir, exist_ok=True)

    out_w1 = os.path.join(decks_dir, "Week_1_Progress_Report.pptx")
    out_w2 = os.path.join(decks_dir, "Week_2_Progress_Report.pptx")
    out_w3 = os.path.join(decks_dir, "Week_3_Progress_Report.pptx")
    out_w4 = os.path.join(decks_dir, "Week_4_Progress_Report.pptx")
    out_w5 = os.path.join(decks_dir, "Week_5_Progress_Report.pptx")
    out_w3_4 = os.path.join(decks_dir, "Week_3_and_4_Progress_Report.pptx")
    out_w7 = os.path.join(decks_dir, "Week_7_Progress_Report.pptx")
    
    print("Generating Week 7 Progress Report...")
    build_week_7_presentation(out_w7)
    
    print("\nPresentation successfully created in project_details/progress_reports/decks/!")


