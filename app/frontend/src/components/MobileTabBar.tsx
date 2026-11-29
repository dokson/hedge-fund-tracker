import { Menu } from "lucide-react";
import { Link, useLocation } from "react-router";

import { useSidebar } from "@/components/ui/sidebar";
import { isActiveUrl, MENU_DOORS, MOBILE_NAV_ID, MOBILE_TAB_DOORS } from "@/lib/menuDoors";
import { cn } from "@/lib/utils";

const TAB_CLASS = cn(
  "relative flex h-full flex-col items-center justify-center gap-0.5 text-xs leading-4 text-muted-foreground",
  "transition-colors duration-[120ms] hover:text-foreground active:bg-muted",
  "focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring",
  // The current tab: text and icon in the "here" tones, plus a gold rule along the top edge.
  "data-[active=true]:text-foreground data-[active=true]:[&>svg]:text-gold-text",
  "data-[active=true]:before:absolute data-[active=true]:before:inset-x-3 data-[active=true]:before:top-0 data-[active=true]:before:h-0.5 data-[active=true]:before:rounded-b-sm data-[active=true]:before:bg-gold",
  "forced-colors:data-[active=true]:before:bg-[Highlight]",
);

/**
 * Phone navigation: the main sections as a tab bar at the bottom of the screen,
 * in thumb reach and visible on every page, plus a Menu tab that opens the full
 * menu (`MobileNav`). Menu is marked current on a page only the menu lists, so
 * the bar always says where the visitor is.
 */
export function MobileTabBar() {
  const { pathname } = useLocation();
  const { openMobile, setOpenMobile } = useSidebar();
  const inMenu = MENU_DOORS.some((d) => !d.tab && isActiveUrl(pathname, d.url));

  return (
    <nav
      aria-label="Sections"
      className="scroll-hide-bottom fixed inset-x-0 bottom-0 z-20 border-t border-border bg-background pb-[env(safe-area-inset-bottom,0px)] pl-[env(safe-area-inset-left,0px)] pr-[env(safe-area-inset-right,0px)] md:hidden"
    >
      {/* oxlint-disable-next-line jsx-a11y/no-redundant-roles */}
      <ul role="list" className="grid h-14 grid-cols-5">
        {MOBILE_TAB_DOORS.map((door) => {
          const active = isActiveUrl(pathname, door.url);
          return (
            <li key={door.url}>
              <Link
                to={door.url}
                data-active={active}
                aria-current={active ? "page" : undefined}
                className={TAB_CLASS}
              >
                <door.icon className="h-5 w-5" aria-hidden="true" />
                {door.tab}
              </Link>
            </li>
          );
        })}
        <li>
          <button
            type="button"
            onClick={() => setOpenMobile(true)}
            aria-controls={MOBILE_NAV_ID}
            aria-expanded={openMobile}
            data-active={inMenu}
            className={cn(TAB_CLASS, "w-full")}
          >
            <Menu className="h-5 w-5" aria-hidden="true" />
            Menu
          </button>
        </li>
      </ul>
    </nav>
  );
}

export default MobileTabBar;
