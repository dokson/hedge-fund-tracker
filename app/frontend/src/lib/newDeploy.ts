import { lazy } from "react";
import { PAGES_BUILD } from "./config";

const RELOADED_KEY = "pages-build-reloaded";
export let reloading = false;

// Vite's preventDefault resolves a failed import to undefined, which React.lazy treats as a crash.
export const lazyForDeploy: typeof lazy = (load) =>
  lazy(() =>
    load().catch((error: unknown) => {
      if (!reloading) throw error;
      return new Promise<never>(() => {});
    }),
  );

/**
 * A deployment removes the files an open page still names. Takes the new page and returns true,
 * at most once per build: a file that is missing for another reason must surface as an error.
 */
export function reloadForNewDeploy(): boolean {
  if (reloading) return true;
  if (!PAGES_BUILD) return false;
  try {
    if (sessionStorage.getItem(RELOADED_KEY) === PAGES_BUILD) return false;
    sessionStorage.setItem(RELOADED_KEY, PAGES_BUILD);
  } catch {
    return false;
  }
  reloading = true;
  window.location.reload();
  return true;
}
