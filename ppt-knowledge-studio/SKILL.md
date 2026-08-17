---
name: ppt-knowledge-studio
description: "Create PowerPoint presentations through three routed workflows: retrieve and review private Alibaba Bailian knowledge to generate sourced image-based slides; rebuild screenshots, scanned pages, image PDFs, or image-based PPT/PPTX files into object-level editable PowerPoint; or combine both by preserving a reference page's layout while replacing its native text with reviewed knowledge-backed content and citations. Use for short PPT briefs, rough deck outlines, image-to-editable-PPT requests, and reference-image-plus-new-content requests."
---

# PPT Knowledge Studio

## Overview

Use one entry point for three distinct PowerPoint jobs. Route first, then keep the selected output model and compiler fixed. Do not merge the full-slide image compiler with the editable-object compiler inside one page.

## Route The Request

Choose exactly one mode:

- `knowledge-generate`: The input is a brief, outline, report, or topic that should be completed from Alibaba Bailian. Produce visually unified full-slide images and a sourced PPTX.
- `image-rebuild`: The input is a screenshot, scan, image, image PDF, or image-based PPT/PPTX. Rebuild visible text, basic geometry, curves, and complex visuals as editable PowerPoint objects. Do not query knowledge unless the user asks.
- `knowledge-rebuild`: The user supplies a reference page or deck and asks for new or enriched content. Rebuild the page as editable objects, retrieve and review knowledge, then bind approved claims to native text elements while preserving the element map.

When unclear, run:

```powershell
python {skill_root}/scripts/workflow_controller.py route --source <optional-path> --knowledge auto --editable auto
```

Read [references/routing-and-project-contract.md](references/routing-and-project-contract.md) before initializing a project.

## Hard Constraints

- Preserve secrets outside the installed skill and project artifacts. Load knowledge configuration only from process variables or `${PPT_KNOWLEDGE_STUDIO_HOME:-~/.ppt-knowledge-studio}/knowledge.env`.
- Retrieve raw knowledge fragments before using knowledge-backed claims. Review every used item and retain evidence and source ids.
- Keep facts, inferences, and proposals distinct. Do not invent missing evidence or silently resolve conflicts.
- For editable rebuild modes, use `page_element_map.json` as the only source of coordinates, visible text lines, geometry, generated assets, and z-order.
- Keep every visible source text line as one native text element. Do not replace a page with one full-slide bitmap in editable modes.
- In `knowledge-rebuild`, validate and apply `content_binding.json` before recompiling the page. Do not alter element ids or boxes while binding content unless the user explicitly approves a layout change.
- Use the image backend only for complex visual assets or full-slide image pages according to the selected route. Do not switch output models mid-run.
- Keep citations in speaker notes by default. Never write API keys, signed source URLs, or raw private fragments into slide prompts or PPT notes.
- Respect content, style, backend, and sample approval gates described by the selected workflow.

## Initialize And Inspect State

Create the project contract:

```powershell
python {skill_root}/scripts/workflow_controller.py init <project-dir> `
  --mode auto `
  --source <optional-path> `
  --topic "Topic" `
  --audience "Audience" `
  --goal "Outcome"
```

Inspect state:

```powershell
python {skill_root}/scripts/workflow_controller.py status <project-dir>
```

The controller creates separate `knowledge/`, `pages/`, `origin_image/`, `prompts/`, and `final/` areas. Never store secrets in them.

## Knowledge-Generate Workflow

Read these before retrieval and content planning:

- [references/knowledge-knowledge-retrieval.md](references/knowledge-knowledge-retrieval.md)
- [references/knowledge-evidence-validation.md](references/knowledge-evidence-validation.md)
- [references/knowledge-workflow-gates-and-progress.md](references/knowledge-workflow-gates-and-progress.md)
- [references/knowledge-citation-policy.md](references/knowledge-citation-policy.md)

Run configuration checks through the unified controller:

```powershell
python {skill_root}/scripts/workflow_controller.py knowledge-doctor
python {skill_root}/scripts/workflow_controller.py retrieve <project-dir>
```

Then follow the knowledge outline, style, image backend, slide-state, QA, notes, and assembly contracts. Save knowledge artifacts under `<project-dir>/knowledge/`.

## Image-Rebuild Workflow

Read these before creating or compiling a page element map:

- [references/rebuild-workflow.md](references/rebuild-workflow.md)
- [references/rebuild-page-element-map-schema.md](references/rebuild-page-element-map-schema.md)
- [references/rebuild-ppt-pixel-contract.md](references/rebuild-ppt-pixel-contract.md)

Prepare a page:

```powershell
python {skill_root}/scripts/workflow_controller.py prepare-page <source-image> <project-dir>/pages/page_001
```

After filling `page_element_map.json`, use only the routed rebuild controller:

```powershell
python {skill_root}/scripts/workflow_controller.py rebuild compile <page-dir>
python {skill_root}/scripts/workflow_controller.py rebuild next-job <page-dir>
python {skill_root}/scripts/workflow_controller.py rebuild record <page-dir> <generated-image>
python {skill_root}/scripts/workflow_controller.py rebuild finish <page-dir>
```

## Knowledge-Rebuild Workflow

Read [references/hybrid-content-binding.md](references/hybrid-content-binding.md). Complete both evidence review and the page element map before binding content.

Required order:

1. Prepare and review the reference page element maps.
2. Retrieve and review the knowledge evidence pack.
3. Create `<project-dir>/content_binding.json` from the provided template.
4. Validate the bindings:

   ```powershell
   python {skill_root}/scripts/workflow_controller.py binding validate <project-dir>
   ```

5. Ask the user to approve the mapped content and source assignments.
6. Apply bindings without changing coordinates:

   ```powershell
   python {skill_root}/scripts/workflow_controller.py binding apply <project-dir>
   ```

7. Re-run editable rebuild `compile`, asset generation, `finish`, and multi-page `merge` as required.

The binding step writes per-page `speaker-notes.txt` with a `[Sources]` block. The editable compiler includes those notes in the PPTX.

## Configuration Isolation

Read [references/configuration.md](references/configuration.md) when setting up or troubleshooting credentials and dependencies.

- Runtime home: `${PPT_KNOWLEDGE_STUDIO_HOME:-~/.ppt-knowledge-studio}`
- Knowledge config: `<runtime-home>/knowledge.env`
- Image fallback config: `<runtime-home>/.env`
- Editable rebuild Node dependency: installed from the pinned root `package.json`; never distribute `node_modules/`.

Do not reuse or overwrite `~/.codex-ppt-skill` automatically. Use the migration command only when explicitly intended.

## Validate

Run structural and runtime checks:

```powershell
python {skill_root}/scripts/workflow_controller.py doctor
python {skill_root}/scripts/workflow_controller.py validate <project-dir>
```

Before delivery, render every final slide, inspect it at full size, verify citations and knowledge claims, and report whether the output is image-based or object-level editable.

## Acceptance Criteria

- One route is recorded in `studio_project.json` and remains fixed.
- Secrets are absent from the skill and project artifacts.
- Knowledge modes contain raw retrieval results, a reviewed evidence pack, and a source manifest.
- Editable modes contain valid page element maps, page-level validation, rendered comparisons, and object manifests.
- Hybrid mode has a passing binding validation report and preserves evidence ids on every knowledge-backed replacement.
- Speaker notes contain complete source titles and stable source/evidence ids without secrets.
- The final PPTX opens, renders, and matches the selected output model.
