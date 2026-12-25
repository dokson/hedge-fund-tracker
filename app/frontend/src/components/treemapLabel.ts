/** Largest and smallest label size; below the floor the label is dropped, not shrunk. */
const MAX_FONT = 14;
const MIN_FONT = 7;
/** Widths of Inter semibold glyphs in em, rounded up; the first class that matches wins. */
const GLYPH_EM: [RegExp, number][] = [
  [/[WMmw]/, 0.95],
  [/[CDGHNOQU]/, 0.79],
  [/[A-HJ-Z0-9]/, 0.72],
  [/[Iijlftr. -]/, 0.4],
];
const OTHER_EM = 0.62;
/** The tile's border and some room beside the label, on both sides. */
const SIDE_PX = 4;
const BORDER_PX = 2;
const LINE_HEIGHT = 1.25;
const VALUE_LINE_PX = 16;

export interface TreemapLabel {
  lines: string[];
  fontSize: number;
}

/** Width of a text at a font size of one pixel. */
function textEm(text: string): number {
  let em = 0;
  for (const char of text) em += GLYPH_EM.find(([glyphs]) => glyphs.test(char))?.[1] ?? OTHER_EM;
  return em;
}

/**
 * Fits complete names on one line or two balanced ones, whichever prints larger. Only a name
 * that cannot fit at the minimum font size leaves its tile unlabelled; the interactive tooltip
 * always carries the full name and value.
 */
export function treemapLabel(
  name: string,
  cellPx: number,
  height: number,
  showValue: boolean,
): TreemapLabel | null {
  const usableWidth = cellPx - SIDE_PX;
  const usableHeight = height - BORDER_PX - (showValue ? VALUE_LINE_PX : 0);
  const oneLine = Math.min(MAX_FONT, usableWidth / textEm(name), usableHeight / LINE_HEIGHT);
  let best = [name];
  let longestEm = Infinity;
  const words = name.split(" ").filter(Boolean);
  for (let i = 1; i < words.length; i++) {
    const split = [words.slice(0, i).join(" "), words.slice(i).join(" ")];
    const longest = Math.max(textEm(split[0]), textEm(split[1]));
    if (longest < longestEm) [best, longestEm] = [split, longest];
  }
  const twoLines = Math.min(MAX_FONT, usableWidth / longestEm, usableHeight / 2 / LINE_HEIGHT);
  const label =
    twoLines > oneLine ? { lines: best, fontSize: twoLines } : { lines: [name], fontSize: oneLine };
  return label.fontSize >= MIN_FONT ? label : null;
}
