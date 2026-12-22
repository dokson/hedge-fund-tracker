import { describe, expect, it } from "vitest";

import { ABOUT_SECTIONS, renderAboutBody, type Segment } from "../aboutContent";
import { FAQ_SECTIONS } from "../faqContent";
import { ABOUT_PAGE, PUBLIC_PAGES } from "../pageMeta";
import { canonicalUrl } from "../seo";

const links = ABOUT_SECTIONS.flatMap((s) => s.paragraphs.flat()).filter(
  (seg): seg is Exclude<Segment, string> => typeof seg !== "string",
);

describe("about content", () => {
  it("is a public, pre-rendered page", () => {
    expect(PUBLIC_PAGES).toContain(ABOUT_PAGE);
    expect(ABOUT_PAGE.path).toBe("/about");
  });

  it("only links FAQ answers that exist", () => {
    const faqIds = new Set(FAQ_SECTIONS.flatMap((s) => s.items.map((i) => i.id)));
    const anchors = links
      .map((l) => l.href)
      .filter((href) => href.startsWith("/learn#"))
      .map((href) => href.slice("/learn#".length));
    expect(anchors.length).toBeGreaterThan(0);
    for (const id of anchors) expect(faqIds).toContain(id);
  });
});

describe("renderAboutBody", () => {
  const html = renderAboutBody();

  it("renders one H1 and an H2 per section", () => {
    expect(html.match(/<h1>/g)).toHaveLength(1);
    expect(html.match(/<h2>/g)).toHaveLength(ABOUT_SECTIONS.length);
  });

  it("resolves in-app links to absolute URLs and keeps external ones", () => {
    expect(html).toContain(`href="${canonicalUrl("/learn")}#how-funds-are-selected"`);
    expect(html).toContain('href="https://www.coalesce.coach/en"');
  });
});
