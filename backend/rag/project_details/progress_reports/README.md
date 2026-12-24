# Project Progress Reports & Presentation Decks

This directory contains the weekly executive progress reports and automated presentation generator scripts for the **Enterprise RAG Data Ingestion Pipeline (Team 1a)** project.

> **Note**: This entire folder is ignored by git (`.gitignore`) to retain progress decks locally without polluting the production repository.

---

## 📁 Directory Structure

```text
progress_reports/
├── README.md                      # Documentation & instructions for weekly reports
├── generate_progress_reports.py   # Python automation script to generate PPTX decks
└── decks/                         # Generated PowerPoint (.pptx) presentations
    ├── Week_1_Progress_Report.pptx
    └── Week_2_Progress_Report.pptx
```

---

## 🎨 Presentation Design Specification

- **Aspect Ratio**: 16:9 Widescreen (`13.333"` × `7.5"`)
- **Theme**: Enterprise Tech Blue
  - **Background**: Deep Slate (`#0F172A`)
  - **Card Surface**: Dark Slate (`#1E293B`) with subtle border (`#334155`)
  - **Primary Brand Accent**: Azure Blue (`#0284C7`)
  - **Highlight Accent**: Sky Blue (`#38BDF8`)
  - **Typography**: Segoe UI (Headings: White `#F8FAFC`, Body: Slate `#E2E8F0`, Muted: `#94A3B8`)
  - **Status Badges**: Emerald Green (`#10B981`) for completed, Amber (`#F59E0B`) for blockers/pending

---

## 📊 Slide Structure (Condensed 4-Slide Executive Layout)

Each weekly presentation follows an executive 4-slide structure:
1. **Slide 1 — Cover Page**: Project title, milestone code, reporting week, primary focus areas, and team metadata.
2. **Slide 2 — Objectives & Technical Implementation**:
   - Work Planned vs. Progress Achieved
   - Technical Architecture & Core Implementations
3. **Slide 3 — Engineering Governance & Architecture Decisions**:
   - Improvements Made & Separation of Concerns
   - Challenges, Technical Guidance, and Support Matrix
4. **Slide 4 — Pending Deliverables & Next Week Roadmap**:
   - Active Blockers / Pending Infrastructure
   - Specific Action Items for the upcoming week

---

## 🚀 How to Run or Add New Reports

### Prerequisites
Run within the project's local virtual environment:
```bash
.venv\Scripts\python -m pip install python-pptx
```

### Regenerating Existing Decks
From the project root:
```bash
.venv\Scripts\python progress_reports/generate_progress_reports.py
```

### Adding New Weekly Reports (e.g., Week 3)
1. Open `progress_reports/generate_progress_reports.py`.
2. Define a new builder function `build_week_3_presentation(output_path)` using the reusable `add_header`, `add_card`, and `add_bullet` helpers.
3. Call the builder in `__main__` and point the output to `os.path.join(decks_dir, "Week_3_Progress_Report.pptx")`.
