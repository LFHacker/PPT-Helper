---
name: designer-aesthetics
description: Create an original, high-quality PPT by studying this designer's reference slides and design language. Use when a presentation should feel like the work of this designer rather than a generic template.
---

# Designer Aesthetics

Read [AESTHETIC_SKILL.md](AESTHETIC_SKILL.md) before creating any slides. It contains the design language, creative workflow, online research policy, and delivery requirements.

Before making the deck, inspect the relevant pages in `references/pages/`. First create `references/page_blueprints.json` from `references/visual_grammar_catalog.json`, then run `python scripts/validate_page_blueprints.py references/page_blueprints.json`; do not make slides until it passes. For every approved page blueprint, use `references/reference_atlas/atlas_guide.md` and `retrieval_index.json` to retrieve 3–5 real reference pages with a matching information relation or page role. Learn their design decisions, not their coordinates or assets. For a stronger starting point, read `references/curated_aesthetic_analysis.md` if present; use `references/cover_critique_protocol.md` to review the cover before producing the remaining slides. Before delivery, read `references/authorship_audit_guide.md` and use it on the rendered thumbnail view. Return the deck to this project for `audit_pptx.py`; it is only deliverable after a `PASS` report.

Create original content for the user's topic. Learn the designer's decisions, not the exact words, pictures, coordinates, or a single page layout from the references.
