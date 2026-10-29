import {Util} from "pdfjs-dist";

function textItemViewportBox(item, viewport) {
  const matrix = Util.transform(viewport.transform, item.transform);
  const fontHeight = Math.hypot(matrix[2], matrix[3]) || item.height || 12;
  const x = matrix[4];
  const baseline = matrix[5];
  const width = item.width * Math.hypot(matrix[0], matrix[1]);
  const top = baseline - fontHeight;
  return {left: x, top, width, height: fontHeight};
}

function unionBoxes(boxes) {
  if (!boxes.length) return null;
  const left = Math.min(...boxes.map((box) => box.left));
  const top = Math.min(...boxes.map((box) => box.top));
  const right = Math.max(...boxes.map((box) => box.left + box.width));
  const bottom = Math.max(...boxes.map((box) => box.top + box.height));
  return {left, top, width: right - left, height: bottom - top};
}

/**
 * @returns {Promise<Array<{page: number, left: number, top: number, width: number, height: number, index: number}>>}
 */
export async function findInPdfDocument(pdfDoc, query, pageWidth) {
  const needle = query.trim().toLowerCase();
  if (!needle) return [];

  const hits = [];
  let hitIndex = 0;

  for (let pageNumber = 1; pageNumber <= pdfDoc.numPages; pageNumber += 1) {
    const page = await pdfDoc.getPage(pageNumber);
    const base = page.getViewport({scale: 1});
    const viewport = page.getViewport({scale: pageWidth / base.width});
    const textContent = await page.getTextContent();
    const items = textContent.items.filter((item) => "str" in item && item.str);

    let fullText = "";
    const spans = items.map((item) => {
      const start = fullText.length;
      fullText += item.str;
      const end = fullText.length;
      fullText += " ";
      return {item, start, end};
    });

    const haystack = fullText.toLowerCase();
    let from = 0;
    while (from < haystack.length) {
      const at = haystack.indexOf(needle, from);
      if (at < 0) break;
      const matchEnd = at + needle.length;
      const boxes = [];
      for (const span of spans) {
        if (span.end <= at || span.start >= matchEnd) continue;
        boxes.push(textItemViewportBox(span.item, viewport));
      }
      const united = unionBoxes(boxes);
      if (united) {
        hits.push({page: pageNumber, ...united, index: hitIndex});
        hitIndex += 1;
      }
      from = at + 1;
    }
  }

  return hits;
}
