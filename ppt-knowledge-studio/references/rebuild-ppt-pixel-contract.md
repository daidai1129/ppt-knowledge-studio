# PptxGenJS Pixel Contract

The page agent does not hand-write a page generator. `page_element_map.json` is
compiled directly into PowerPoint by the bundled deterministic PptxGenJS backend.
Invoke that backend only through `workflow_controller.py finish` for one page or
`workflow_controller.py merge` for multiple pages. The command sequence in
`SKILL.md` is authoritative. Do not call the backend, renderer, comparison tool,
or validator directly.

Mapping:

- `kind=text` → exactly one visually rendered source line in one zero-margin,
  no-wrap, no-auto-shrink native text box.
- `kind=shape` → one PowerPoint preset shape; optional `dash` controls its
  editable outline.
- `kind=line` → one PowerPoint solid, dotted, dashed, or arrow line; map
  `dash` directly to PptxGenJS `line.dashType`.
- `kind=path` → one editable PowerPoint Freeform path, including cubic and
  quadratic curves; optional `dash` controls its editable outline.
- `kind=image` → one `assets/<id>.png` image placed into the map `box_px`.
- `kind=omit` → no page object; it is valid only for a documented
  non-semantic micro-decoration.

Coordinates remain in source pixels. The backend alone converts pixels to
PowerPoint units. Text uses the complete `box_px`; `anchor=start|middle|end`
maps to left, center, or right alignment inside that box. Font size remains in
source pixels and is converted once to points. Default unknown fonts are
`Microsoft YaHei` for CJK and `Arial` for Latin text.

The backend does not estimate, enlarge, or compensate for an undersized
`font_size_px`. The page map must contain the measured source-pixel nominal
font size; the backend performs exactly one pixel-to-point conversion. Never
add a global font multiplier to repair a front-end measurement error, because
different scripts, font families, and text roles require per-element values.

After the first actual PowerPoint render, the controller may compare reliable
same-box text-color ink spans in the source and rendered page. When the rendered
text is measurably smaller within a bounded safe range, it updates only that
element's `font_size_px`, records `font-size-calibration.json`, and rebuilds
once. This is a per-element source-pixel measurement correction, not a backend
multiplier; coordinates, boxes, fonts, images, and Shapes remain unchanged.

The controller installs the pinned `pptxgenjs` package into the skill directory
once when needed. The actual compile operation writes `page_objects.json`.
Coordinate or content corrections belong in `page_element_map.json`, followed
by `workflow_controller.py compile` and the normal remaining controller steps.
Rendering, comparison, and validation are diagnostic stages executed by the
controller and do not suppress best-effort delivery.
