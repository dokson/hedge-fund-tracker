import { cloudinaryFetch } from "@/components/cloudinaryFetch";
import curatedHosts from "@/data/curatedFavicons.json";
import curatedCiks from "@/data/curatedFundLogos.json";
import { CLOUDINARY_CLOUD_NAME, IS_GH_PAGES_MODE } from "@/lib/config";
import type { HedgeFund } from "@/lib/data/types";

const ICON_HORSE_BASE = "https://icon.horse/icon";
const CLOUDINARY_UPLOAD_BASE = `https://res.cloudinary.com/${CLOUDINARY_CLOUD_NAME}/image/upload`;
/** Hosts with a favicon uploaded to Cloudinary under funds/favicons/ (`pipenv run gen-logos`). */
const CURATED_HOSTS: ReadonlySet<string> = new Set(curatedHosts);
/** CIKs with a logo uploaded to Cloudinary under funds/logos/ (`pipenv run gen-logos`). */
const CURATED_CIKS: ReadonlySet<string> = new Set(curatedCiks);

function hostOf(url: string | undefined | null): string | null {
  if (!url) return null;
  try {
    return new URL(url).hostname.replace(/^www\./, "") || null;
  } catch {
    return null;
  }
}

/**
 * The URLs to try for a fund's logo, in order: the logo we uploaded to Cloudinary for its CIK
 * (for a fund with no website to take a favicon from), the favicon we uploaded for its
 * website's host (both untransformed, so strict transformations never refuse them), then
 * icon.horse for the host, through the Cloudinary fetch CDN in GH Pages mode and then direct
 * (icon.horse sends CORS headers). In local dev icon.horse is hit directly: Cloudinary's
 * referrer policy 401s from localhost. An uploaded asset is only requested when its manifest
 * lists it: asking for a missing one logs a 404 in the console. Empty when the fund has neither
 * an uploaded logo nor a parseable URL.
 */
export function buildFundLogoUrls(
  fund: Partial<Pick<HedgeFund, "cik" | "url">> | null | undefined,
  size: number,
): string[] {
  const cik = fund?.cik;
  const curatedLogo =
    cik && CURATED_CIKS.has(cik) ? [`${CLOUDINARY_UPLOAD_BASE}/funds/logos/${cik}.png`] : [];
  const host = hostOf(fund?.url);
  if (!host) return curatedLogo;
  const source = `${ICON_HORSE_BASE}/${encodeURIComponent(host)}`;
  const sources = IS_GH_PAGES_MODE
    ? [cloudinaryFetch(encodeURIComponent(source), size), source]
    : [source];
  const curatedFavicon = CURATED_HOSTS.has(host)
    ? [`${CLOUDINARY_UPLOAD_BASE}/funds/favicons/${encodeURIComponent(host)}.png`]
    : [];
  return [...curatedLogo, ...curatedFavicon, ...sources];
}
