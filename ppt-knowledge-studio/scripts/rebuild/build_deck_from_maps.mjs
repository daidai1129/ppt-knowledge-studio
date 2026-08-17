import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const PptxGenJS = require("pptxgenjs");

function parseArgs(argv) {
  const pageInputs = [];
  const options = { slideWidthIn: 13.333333 };
  for (let index = 0; index < argv.length; index += 1) {
    const value = argv[index];
    if (value === "--out") options.out = argv[++index];
    else if (value === "--objects-out") options.objectsOut = argv[++index];
    else if (value === "--slide-width-in") options.slideWidthIn = Number(argv[++index]);
    else if (value.startsWith("--")) throw new Error(`Unsupported argument: ${value}`);
    else pageInputs.push(value);
  }
  if (!pageInputs.length) throw new Error("At least one page directory or page_element_map.json is required");
  if (!options.out) throw new Error("--out is required");
  if (!options.objectsOut) throw new Error("--objects-out is required");
  return { pageInputs, options };
}

function readJson(filePath) {
  return JSON.parse(fs.readFileSync(filePath, "utf8").replace(/^\uFEFF/, ""));
}

function resolvePage(input) {
  const absolute = path.resolve(input);
  const stat = fs.statSync(absolute);
  const mapPath = stat.isDirectory() ? path.join(absolute, "page_element_map.json") : absolute;
  if (!fs.existsSync(mapPath)) throw new Error(`Missing page element map: ${mapPath}`);
  return { pageDir: path.dirname(mapPath), mapPath, map: readJson(mapPath) };
}

function color(value, fallback = "000000") {
  const normalized = String(value ?? "").trim();
  if (!normalized || ["none", "transparent"].includes(normalized.toLowerCase())) {
    return fallback;
  }
  return normalized.replace(/^#/, "").toUpperCase();
}

function readPngSize(filePath) {
  const data = fs.readFileSync(filePath);
  if (data.length < 24 || data.toString("ascii", 1, 4) !== "PNG") return null;
  return { width: data.readUInt32BE(16), height: data.readUInt32BE(20) };
}

function containBox(boxPx, imageSize) {
  const [x, y, width, height] = boxPx.map(Number);
  if (!imageSize?.width || !imageSize?.height || width <= 0 || height <= 0) {
    return [x, y, width, height];
  }
  const scale = Math.min(width / imageSize.width, height / imageSize.height);
  const drawnWidth = imageSize.width * scale;
  const drawnHeight = imageSize.height * scale;
  return [
    x + (width - drawnWidth) / 2,
    y + (height - drawnHeight) / 2,
    drawnWidth,
    drawnHeight,
  ];
}

function camelCasePreset(value) {
  return String(value || "")
    .replace(/[-_ ]+([a-zA-Z0-9])/g, (_, letter) => letter.toUpperCase())
    .replace(/^rectangle$/i, "rect");
}

function resolveShapeType(pptx, preset, warnings, id) {
  const aliases = {
    rounded_rect: "roundRect",
    round_rect: "roundRect",
    rounded_rectangle: "roundRect",
    rectangle: "rect",
    circle: "ellipse",
    right_triangle: "rtTriangle",
  };
  const candidates = [aliases[preset], preset, camelCasePreset(preset)].filter(Boolean);
  for (const candidate of candidates) {
    if (pptx.ShapeType[candidate]) return pptx.ShapeType[candidate];
    const byValue = Object.values(pptx.ShapeType).find((value) => value === candidate);
    if (byValue) return byValue;
  }
  warnings.push(`${id}: unsupported preset ${preset}; compiled as rect`);
  return pptx.ShapeType.rect;
}

function pathPoints(item, pxToIn) {
  const [boxX, boxY] = item.box_px.map(Number);
  const points = [];
  for (const command of item.path_commands_px || []) {
    if (command.move_to) {
      points.push({
        x: pxToIn(Number(command.move_to[0]) - boxX),
        y: pxToIn(Number(command.move_to[1]) - boxY),
        moveTo: true,
      });
    } else if (command.line_to) {
      points.push({
        x: pxToIn(Number(command.line_to[0]) - boxX),
        y: pxToIn(Number(command.line_to[1]) - boxY),
      });
    } else if (command.cubic_to) {
      const [x1, y1, x2, y2, x, y] = command.cubic_to.map(Number);
      points.push({
        x: pxToIn(x - boxX),
        y: pxToIn(y - boxY),
        curve: {
          type: "cubic",
          x1: pxToIn(x1 - boxX),
          y1: pxToIn(y1 - boxY),
          x2: pxToIn(x2 - boxX),
          y2: pxToIn(y2 - boxY),
        },
      });
    } else if (command.quadratic_to) {
      const [x1, y1, x, y] = command.quadratic_to.map(Number);
      points.push({
        x: pxToIn(x - boxX),
        y: pxToIn(y - boxY),
        curve: {
          type: "quadratic",
          x1: pxToIn(x1 - boxX),
          y1: pxToIn(y1 - boxY),
        },
      });
    } else if (command.close) {
      points.push({ close: true });
    }
  }
  return points;
}

function compilePage({ pptx, slide, page, pageIndex, slideWidthIn, records, warnings }) {
  const [canvasW, canvasH] = page.map.canvas_px.map(Number);
  const inchPerPx = slideWidthIn / canvasW;
  const ptPerPx = inchPerPx * 72;
  const pxToIn = (value) => Number(value) * inchPerPx;
  const pxToPt = (value) => Number(value) * ptPerPx;
  const pageId = `page_${String(pageIndex + 1).padStart(3, "0")}`;
  const manifestPath = path.join(page.pageDir, "asset_sheet_manifest.json");
  const assetManifest = fs.existsSync(manifestPath) ? readJson(manifestPath) : { assets: [] };
  const assetsById = new Map((assetManifest.assets || []).map((item) => [item.id, item]));
  slide.background = { color: "FFFFFF" };

  const elements = [...(page.map.elements || [])].sort(
    (left, right) =>
      Number(left.z_index || 0) - Number(right.z_index || 0) ||
      Number(left.reading_order || 0) - Number(right.reading_order || 0),
  );

  for (const element of elements) {
    const kind = String(element.kind || "");
    if (kind === "omit") continue;

    if (kind === "text") {
      const [x, y, width, height] = element.box_px.map(Number);
      const sizePx = Number(element.font_size_px || 24);
      const anchor = element.anchor || "start";
      slide.addText(String(element.text ?? ""), {
        x: pxToIn(x),
        y: pxToIn(y),
        w: pxToIn(width),
        h: pxToIn(height),
        margin: 0,
        fontFace: element.font || "Microsoft YaHei",
        fontSize: pxToPt(sizePx),
        color: color(element.color),
        bold: Boolean(element.bold),
        italic: Boolean(element.italic),
        align: anchor === "middle" ? "center" : anchor === "end" ? "right" : "left",
        valign: element.vertical_alignment || "top",
        breakLine: false,
        fit: "none",
        wrap: false,
        isTextBox: true,
        objectName: element.id,
      });
      records.push({
        id: element.id,
        kind: "text",
        page_id: pageId,
        text: String(element.text ?? ""),
        x_px: x,
        baseline_y_px: y + sizePx * 0.82,
        width_px: width,
        height_px: height,
        box_px: [x, y, width, height],
        size_px: sizePx,
        font: element.font || "Microsoft YaHei",
        color: color(element.color),
        bold: Boolean(element.bold),
        italic: Boolean(element.italic),
        anchor,
        margins_px: [0, 0, 0, 0],
        word_wrap: false,
      });
      continue;
    }

    if (kind === "shape") {
      const [x, y, width, height] = element.box_px.map(Number);
      const fill =
        element.fill && String(element.fill).toLowerCase() !== "none"
          ? { color: color(element.fill) }
          : { color: "FFFFFF", transparency: 100 };
      const line =
        Number(element.stroke_width_px || 0) > 0
          ? {
              color: color(element.stroke),
              width: pxToPt(element.stroke_width_px),
              dashType: element.dash || "solid",
            }
          : { color: color(element.stroke, "FFFFFF"), transparency: 100, width: 0 };
      slide.addShape(resolveShapeType(pptx, element.preset, warnings, element.id), {
        x: pxToIn(x),
        y: pxToIn(y),
        w: pxToIn(width),
        h: pxToIn(height),
        fill,
        line,
        rotate: Number(element.rotation || 0),
        objectName: element.id,
      });
      records.push({
        id: element.id,
        kind: "shape",
        page_id: pageId,
        preset: element.preset || "rect",
        box_px: [x, y, width, height],
        fill: color(element.fill, "FFFFFF"),
        stroke: color(element.stroke, "FFFFFF"),
        stroke_width_px: Number(element.stroke_width_px || 0),
        dash: element.dash || "solid",
        rotation: Number(element.rotation || 0),
      });
      continue;
    }

    if (kind === "line") {
      const [x1, y1, x2, y2] = element.points_px.map(Number);
      const left = Math.min(x1, x2);
      const top = Math.min(y1, y2);
      const width = Math.abs(x2 - x1);
      const height = Math.abs(y2 - y1);
      slide.addShape(pptx.ShapeType.line, {
        x: pxToIn(left),
        y: pxToIn(top),
        w: pxToIn(width),
        h: pxToIn(height),
        flipH: x2 < x1,
        flipV: y2 < y1,
        line: {
          color: color(element.stroke),
          width: pxToPt(element.stroke_width_px || 1),
          dashType: element.dash || "solid",
          beginArrowType: element.begin_arrow || element.arrow_start || "none",
          endArrowType: element.end_arrow || element.arrow_end || "none",
        },
        objectName: element.id,
      });
      records.push({
        id: element.id,
        kind: "line",
        page_id: pageId,
        points_px: [x1, y1, x2, y2],
        color: color(element.stroke),
        width_px: Number(element.stroke_width_px || 1),
        dash: element.dash || "solid",
        begin_arrow: element.begin_arrow || element.arrow_start || null,
        end_arrow: element.end_arrow || element.arrow_end || null,
      });
      continue;
    }

    if (kind === "path") {
      const [x, y, width, height] = element.box_px.map(Number);
      const points = pathPoints(element, pxToIn);
      if (points.length < 2) {
        warnings.push(`${element.id}: path has fewer than two commands and was skipped`);
        continue;
      }
      slide.addShape(pptx.ShapeType.custGeom, {
        x: pxToIn(x),
        y: pxToIn(y),
        w: pxToIn(width),
        h: pxToIn(height),
        points,
        fill:
          element.fill && String(element.fill).toLowerCase() !== "none"
            ? { color: color(element.fill) }
            : { color: "FFFFFF", transparency: 100 },
        line:
          Number(element.stroke_width_px || 0) > 0
            ? {
                color: color(element.stroke),
                width: pxToPt(element.stroke_width_px),
                dashType: element.dash || "solid",
              }
            : { color: color(element.stroke, "FFFFFF"), transparency: 100, width: 0 },
        objectName: element.id,
      });
      records.push({
        id: element.id,
        kind: "shape",
        source_kind: "path",
        page_id: pageId,
        preset: "custom-path",
        box_px: [x, y, width, height],
        fill: color(element.fill, "FFFFFF"),
        stroke: color(element.stroke, "FFFFFF"),
        stroke_width_px: Number(element.stroke_width_px || 0),
        dash: element.dash || "solid",
        rotation: 0,
      });
      continue;
    }

    if (kind === "image") {
      const manifestItem = assetsById.get(element.id);
      const relativeAsset = manifestItem?.path || path.join("assets", `${element.id}.png`);
      const imagePath = path.resolve(page.pageDir, relativeAsset);
      if (!fs.existsSync(imagePath)) throw new Error(`${pageId}/${element.id}: missing asset ${imagePath}`);
      const requested = element.box_px.map(Number);
      const drawn = containBox(requested, readPngSize(imagePath));
      slide.addImage({
        path: imagePath,
        x: pxToIn(drawn[0]),
        y: pxToIn(drawn[1]),
        w: pxToIn(drawn[2]),
        h: pxToIn(drawn[3]),
        objectName: element.id,
      });
      records.push({
        id: element.id,
        kind: "image",
        page_id: pageId,
        asset_id: element.id,
        path: imagePath,
        requested_box_px: requested,
        drawn_box_px: drawn,
        fit: element.fit || "contain",
      });
      continue;
    }

    warnings.push(`${pageId}/${element.id}: unsupported kind ${kind}; object was skipped`);
  }
}

const { pageInputs, options } = parseArgs(process.argv.slice(2));
const pages = pageInputs.map(resolvePage);
const [canvasW, canvasH] = pages[0].map.canvas_px.map(Number);
for (const page of pages.slice(1)) {
  const canvas = page.map.canvas_px.map(Number);
  if (canvas[0] !== canvasW || canvas[1] !== canvasH) {
    throw new Error(`${page.mapPath}: canvas ${canvas} does not match ${[canvasW, canvasH]}`);
  }
}

const pptx = new PptxGenJS();
const slideHeightIn = options.slideWidthIn * canvasH / canvasW;
pptx.defineLayout({
  name: "SOURCE_EXACT",
  width: options.slideWidthIn,
  height: slideHeightIn,
});
pptx.layout = "SOURCE_EXACT";
pptx.author = "Codex";
pptx.subject = "Object-level editable PowerPoint rebuilt from page element maps";
pptx.company = "OpenAI";
pptx.lang = "zh-CN";
pptx.theme = {
  headFontFace: "Microsoft YaHei",
  bodyFontFace: "Microsoft YaHei",
  lang: "zh-CN",
};

const records = [];
const warnings = [];
for (let index = 0; index < pages.length; index += 1) {
  const slide = pptx.addSlide();
  compilePage({
    pptx,
    slide,
    page: pages[index],
    pageIndex: index,
    slideWidthIn: options.slideWidthIn,
    records,
    warnings,
  });
  const notesPath = path.join(pages[index].pageDir, "speaker-notes.txt");
  if (fs.existsSync(notesPath)) {
    const notes = fs.readFileSync(notesPath, "utf8").trim();
    if (notes) slide.addNotes(notes);
  }
}

const outPath = path.resolve(options.out);
const objectsOut = path.resolve(options.objectsOut);
fs.mkdirSync(path.dirname(outPath), { recursive: true });
fs.mkdirSync(path.dirname(objectsOut), { recursive: true });
await pptx.writeFile({ fileName: outPath });

const counts = records.reduce((accumulator, record) => {
  accumulator[record.kind] = (accumulator[record.kind] || 0) + 1;
  return accumulator;
}, {});
fs.writeFileSync(
  objectsOut,
  JSON.stringify(
    {
      schema_version: 2,
      backend: "pptxgenjs",
      canvas_px: [canvasW, canvasH],
      slide_size_in: [options.slideWidthIn, slideHeightIn],
      page_maps: pages.map((page) => page.mapPath),
      objects: records,
      counts,
      warnings,
    },
    null,
    2,
  ) + "\n",
  "utf8",
);
process.stdout.write(
  JSON.stringify({
    slides: pages.length,
    objects: records.length,
    counts,
    warnings: warnings.length,
    pptx: outPath,
    objects_json: objectsOut,
  }) + "\n",
);
