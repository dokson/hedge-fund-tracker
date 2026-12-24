import { useSyncExternalStore } from "react";

// Below Tailwind's `md`, in rem like it: with larger browser text the phone shell starts at a
// wider window, and a px query would call it a desktop and keep its menu shut.
const MOBILE_QUERY = "(width < 48rem)";

function subscribe(onChange: () => void) {
  const media = window.matchMedia(MOBILE_QUERY);
  media.addEventListener("change", onChange);
  return () => media.removeEventListener("change", onChange);
}

export function useIsMobile() {
  return useSyncExternalStore(subscribe, () => window.matchMedia(MOBILE_QUERY).matches);
}
