import { PAGES_BUILD } from "./config";

const RELOADED_KEY = "pages-build-reloaded";

/**
 * A deployment removes the files an open page still names. Takes the new page and returns true,
 * at most once per build: a file that is missing for another reason must surface as an error.
 */
export function reloadForNewDeploy(): boolean {
  if (!PAGES_BUILD) return false;
  try {
    if (sessionStorage.getItem(RELOADED_KEY) === PAGES_BUILD) return false;
    sessionStorage.setItem(RELOADED_KEY, PAGES_BUILD);
  } catch {
    return false;
  }
  window.location.reload();
  return true;
}
