# Page Element Map Schema

`page_element_map.json` is the only source of final PPT text, geometry, asset
placement, and z-order.

```json
{
  "schema_version": 3,
  "source": "source.png",
  "canvas_px": [1600, 900],
  "font_defaults": {
    "cjk": "Microsoft YaHei",
    "latin": "Arial"
  },
  "elements": [
    {
      "id": "text_001",
      "kind": "text",
      "decision": "source-text-only",
      "text": "示例标题",
      "box_px": [80, 90, 520, 52],
      "font_size_px": 47,
      "font": "Microsoft YaHei",
      "color": "#123456",
      "bold": true,
      "anchor": "start",
      "paragraph_id": "paragraph_001",
      "line_index": 1,
      "reading_order": 1,
      "z_index": 20
    },
    {
      "id": "panel_001",
      "kind": "shape",
      "decision": "editable-ppt-shape",
      "semantic_role": "card",
      "preset": "rounded_rect",
      "box_px": [70, 190, 620, 330],
      "fill": "#FFFFFF",
      "stroke": "#2A7FB8",
      "stroke_width_px": 2,
      "z_index": 2
    },
    {
      "id": "connector_001",
      "kind": "line",
      "decision": "editable-ppt-shape",
      "points_px": [180, 360, 410, 360],
      "stroke": "#2A7FB8",
      "stroke_width_px": 3,
      "dash": "sysDot",
      "end_arrow": "triangle",
      "z_index": 5
    },
    {
      "id": "curve_001",
      "kind": "path",
      "decision": "editable-ppt-shape",
      "box_px": [40, 740, 1520, 120],
      "path_commands_px": [
        {"move_to": [40, 790]},
        {"cubic_to": [410, 900, 1110, 850, 1560, 755]}
      ],
      "fill": "none",
      "stroke": "#2A7FB8",
      "stroke_width_px": 5,
      "z_index": 5
    },
    {
      "id": "complex_visual_001",
      "kind": "image",
      "decision": "generated-asset-sheet-png",
      "visual_role": "scientific-figure",
      "box_px": [780, 220, 180, 180],
      "description": "isolated complex visual matching this source region",
      "prompt_hint": "match silhouette, colors, proportions and internal details; no text",
      "text_policy": "none",
      "alpha_mode": "auto",
      "fit": "contain",
      "z_index": 10
    }
  ]
}
```

Rules:

- Use stable ASCII IDs containing letters, digits, `_`, `-`, or `.`.
- Record every visually rendered source line separately. “Line” means one
  horizontal row visible in the source, not one sentence, paragraph, bullet,
  or OCR block.
- One text element becomes exactly one native PowerPoint text box. Never store
  `\n`, `\r`, Unicode line separators, or multiple visually wrapped rows in a
  text element.
- When a paragraph or bullet occupies multiple source rows, create one element
  per row with independently measured `box_px`. The rows may share
  `paragraph_id`; set `line_index` to `1,2,3...` in source order.
- `box_px` is `[x,y,width,height]` in original source pixels.
- Text uses its full visible box. `baseline_y_px` is optional; omit it unless
  measured confidently.
- `font_size_px` is the nominal font size measured in source-image pixels. It
  is not a PowerPoint point value. For a tight one-line box, start around
  `0.88–0.95 × box height` for modern CJK text and `0.82–0.92 × box height`
  for ordinary Latin text or digits. When visible glyph-ink height can be
  measured, prefer `font_size_px ≈ glyph_height_px × 1.04`.
- A tight one-line text element with `font_size_px < 0.80 × box height` is
  normally undersized and receives an advisory warning. Recheck that element
  against the source instead of applying a deck-wide multiplier.
- A text box height should normally be close to one line height. A box taller
  than roughly twice `font_size_px`, or text whose estimated width greatly
  exceeds `box_px` width, is treated as a probable merged/wrapped text block
  and must be split before compilation.
- Do not rely on PowerPoint wrapping or `fit=shrink`. Preserve the measured
  source font size and correct the per-line text or geometry instead.
- Use `Microsoft YaHei` for modern CJK sans-serif text when the exact font is
  unknown. Use `SimSun` or another serif font only when the source is visibly
  serif. Use `Arial` for ordinary Latin text.
- `shape` is restricted to basic geometry. Set `semantic_role` to one of:
  `background`, `card`, `border`, `band`, `divider`, `connector`, `arrow`,
  `table`, `simple-chart`, `basic-decoration`, or `container`.
  A real icon is never a Shape even when its outer silhouette is circular.
- `line` uses `points_px=[x1,y1,x2,y2]`. Optional `dash` controls the editable
  PowerPoint line style and must be one of: `solid`, `dash`, `dashDot`,
  `lgDash`, `lgDashDot`, `lgDashDotDot`, `sysDash`, or `sysDot`.
- `shape` and `path` may use the same optional `dash` field for their editable
  outlines. Use `sysDot` for source lines made of small round dots and
  `sysDash` or `dash` for ordinary short-dash separators.
- Represent endpoint dots, pagination dots, status dots, and repeated dot rows
  as individual `kind=shape`, `preset=ellipse` elements with measured
  `box_px`, fill, stroke, and z-order. Do not combine a dot group into an image
  and do not omit it merely because the dots are small.
- `path` covers visible freeform curves and curved bands that a line or preset Shape
  cannot express. Use absolute source-pixel commands:
  `move_to=[x,y]`, `line_to=[x,y]`,
  `quadratic_to=[cx,cy,x,y]`,
  `cubic_to=[cx1,cy1,cx2,cy2,x,y]`, and `{"close":true}`.
  Record only enough control points to preserve the visible contour; do not trace
  complex illustrations that belong in generated assets.
- Each `image` is one atomic complex object. Do not group neighboring icons,
  text, arrows, labels or card borders into the image box.
- Set image `visual_role` to one of: `icon`, `logo`, `badge`, `cover`, `photo`,
  `illustration`, `scientific-figure`, `device`, `complex-chart`, or `texture`.
- Image `text_policy` is:
  - `none`: no readable text belongs to the asset;
  - `native-overlay`: remove separable ordinary slide text from the generated
    asset and rebuild every visible source line as a separate `kind=text`
    element with its own measured `box_px`;
  - `brand-locked`: retain only text that is inseparable from a logo, seal,
    publication cover, product mark, or other branded artwork. Also provide
    non-empty `brand_text` and `brand_lock_reason`.
- Except for `brand-locked`, generated assets must not contain readable text.
- Do not set a cover, seal, or branded mark to `text_policy=none` when its
  visible internal lettering is part of the source artwork.
- Image `alpha_mode` is optional:
  - `auto`: let `prepare_asset_sheets.py` inspect description metadata and the
    source crop, then choose `white-key` or `preserve-white`;
  - `white-key`: generate on pure white and remove border-connected white;
  - `preserve-white`: generate on neutral light gray so white fills remain
    opaque. Use this for white badges, white circles, white pictograms, or any
    asset whose semantic foreground contains white connected to its exterior.
- Before compilation, scan the source in three passes: text, basic structure,
  then all complex visuals from top-left to bottom-right. If a source page has
  any real icon or picture, the map must contain at least one `image`.
- Before leaving the basic-structure pass, scan once for low-contrast thin
  lines, dotted/dashed separators and borders, line-end dots, pagination dots,
  status dots, and repeated small geometry.
- `intentional-omit` requires `kind=omit` and a non-empty `reason`. Use it only
  for a non-semantic micro-decoration that does not affect reading, structure,
  branding, data, or visual relationships. If uncertain, record a Shape or
  image instead.
- Do not copy names, coordinates, object counts, fonts, or content from an
  example page.
