/**
 * Tests for buildFundLogoUrls — the sources FundLogo tries. In local/dev mode
 * (IS_GH_PAGES_MODE=false at test time) icon.horse is hit directly after the
 * curated assets; the GH Pages chain is covered in logoSources.gh.test.tsx.
 */
import { describe, expect, it, vi } from "vitest";

import type * as Config from "@/lib/config";

vi.mock("@/lib/config", async (importOriginal) => ({
  ...(await importOriginal<typeof Config>()),
  CLOUDINARY_CLOUD_NAME: "demo",
}));
vi.mock("@/data/curatedFundLogos.json", () => ({ default: ["0000000001"] }));

import { buildFundLogoUrls } from "./faviconUrl";

const UPLOADED_LOGO = "https://res.cloudinary.com/demo/image/upload/funds/logos/0000000001.png";

describe("buildFundLogoUrls", () => {
  it("has nothing to try when no URL is provided", () => {
    expect(buildFundLogoUrls(undefined, 16)).toEqual([]);
    expect(buildFundLogoUrls(null, 16)).toEqual([]);
    expect(buildFundLogoUrls({ cik: "0000000002", url: "" }, 16)).toEqual([]);
  });

  it("has nothing to try for unparseable URLs", () => {
    expect(buildFundLogoUrls({ url: "not a url" }, 16)).toEqual([]);
  });

  it("strips a leading www. before asking for the favicon", () => {
    const urls = buildFundLogoUrls({ url: "https://www.example.com/" }, 16);
    expect(urls.length).toBeGreaterThan(0);
    for (const url of urls) {
      expect(url).toContain("example.com");
      expect(url).not.toContain("www.example.com");
    }
  });

  it("shows the logo uploaded for a fund's CIK, also when it has no website", () => {
    expect(buildFundLogoUrls({ cik: "0000000001", url: "" }, 16)).toEqual([UPLOADED_LOGO]);
  });

  it("tries the logo uploaded for the CIK before the website's favicon", () => {
    const urls = buildFundLogoUrls({ cik: "0000000001", url: "https://example.com/" }, 16);
    expect(urls[0]).toBe(UPLOADED_LOGO);
    expect(urls.slice(1)).toEqual(buildFundLogoUrls({ url: "https://example.com/" }, 16));
  });
});
