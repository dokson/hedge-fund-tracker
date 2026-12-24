import * as React from "react";
import * as TabsPrimitive from "@radix-ui/react-tabs";

import { cn } from "@/lib/utils";

const Tabs = TabsPrimitive.Root;

/** Underline tabs: the active one carries a 2px primary rule. */
const TabsList = React.forwardRef<
  React.ElementRef<typeof TabsPrimitive.List>,
  React.ComponentPropsWithoutRef<typeof TabsPrimitive.List>
>(({ className, ...props }, ref) => (
  <TabsPrimitive.List
    ref={ref}
    className={cn("inline-flex items-stretch gap-4 border-b border-border", className)}
    {...props}
  />
));
TabsList.displayName = TabsPrimitive.List.displayName;

const TabsTrigger = React.forwardRef<
  React.ElementRef<typeof TabsPrimitive.Trigger>,
  React.ComponentPropsWithoutRef<typeof TabsPrimitive.Trigger>
>(({ className, ...props }, ref) => (
  <TabsPrimitive.Trigger
    ref={ref}
    className={cn(
      // Keyed off BOTH aria-selected and data-state. A `<TooltipTrigger asChild>`
      // wrapper passes its own data-state ("closed") down, and Radix's Tabs trigger
      // spreads incoming props AFTER its own data-state, so data-[state=active]
      // silently never matches. aria-selected is not clobbered that way.
      // The selected tab keeps the same weight: a bolder label would widen it and shift its
      // neighbours; the gold underline marks it. Forced colours paint a transparent border too,
      // so there the other tabs' border takes the page colour, or every tab would look selected.
      "inline-flex items-center justify-center whitespace-nowrap h-9 px-1 -mb-px text-[0.8125rem] font-normal text-muted-foreground cursor-pointer border-b-2 border-transparent transition-colors duration-[120ms] hover:text-foreground aria-selected:border-gold aria-selected:text-foreground data-[state=active]:border-gold data-[state=active]:text-foreground forced-colors:border-[Canvas] forced-colors:aria-selected:border-[Highlight] focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring disabled:pointer-events-none disabled:opacity-50",
      className,
    )}
    {...props}
  />
));
TabsTrigger.displayName = TabsPrimitive.Trigger.displayName;

type TabsContentProps = React.ComponentPropsWithoutRef<typeof TabsPrimitive.Content> & {
  /**
   * Keep the inactive panel in the page as `hidden="until-found"`, so the browser's find in
   * page reaches its text and opens its tab (`beforematch`). Where until-found is unsupported
   * (Safari) the panel is plainly hidden, as without this prop. For panels cheap to mount.
   */
  findable?: boolean;
};

/**
 * A panel that stays mounted; Radix hands it its attributes through `asChild`. The selected
 * panel renders with the page, the hidden ones after it in an interruptible render: drawing
 * every table in one go froze the page. A tab always opens on current content, never on what
 * its panel held before the quarter or the funds changed.
 */
function FindablePanel({
  ref: forwardedRef,
  children,
  ...props
}: React.ComponentProps<"div"> & { "data-state"?: "active" | "inactive" }) {
  const panelRef = React.useRef<HTMLDivElement | null>(null);
  const setRefs = (el: HTMLDivElement | null) => {
    panelRef.current = el;
    if (typeof forwardedRef === "function") forwardedRef(el);
    else if (forwardedRef) forwardedRef.current = el;
  };
  const selected = props["data-state"] === "active";
  const laterChildren = React.useDeferredValue(children, null);
  // By hand: React's `hidden` is a boolean and would drop the "until-found" value. Radix never
  // hides a force-mounted panel, and find in page removes the attribute itself on a match.
  React.useLayoutEffect(() => {
    if (selected) panelRef.current?.removeAttribute("hidden");
    else panelRef.current?.setAttribute("hidden", "until-found");
  }, [selected]);
  React.useEffect(() => {
    const panel = panelRef.current;
    if (!panel) return;
    // Select the panel's tab the way a pointer does: Radix triggers activate on mousedown.
    const reveal = () => {
      const trigger = document.getElementById(panel.getAttribute("aria-labelledby") ?? "");
      trigger?.dispatchEvent(new MouseEvent("mousedown", { bubbles: true, button: 0 }));
    };
    panel.addEventListener("beforematch", reveal);
    return () => panel.removeEventListener("beforematch", reveal);
  }, []);
  return (
    <div {...props} ref={setRefs}>
      {selected ? children : laterChildren}
    </div>
  );
}

const TabsContent = React.forwardRef<React.ElementRef<typeof TabsPrimitive.Content>, TabsContentProps>(
  ({ className, findable = false, children, ...props }, ref) => {
    if (!findable) {
      return (
        <TabsPrimitive.Content ref={ref} className={cn("mt-3", className)} {...props}>
          {children}
        </TabsPrimitive.Content>
      );
    }
    // No margin, padding or background on a findable panel: an until-found panel keeps its
    // box, so they would show as an empty strip. They go on the wrapper inside.
    return (
      <TabsPrimitive.Content ref={ref} forceMount asChild {...props}>
        <FindablePanel>
          <div className={cn("mt-3", className)}>{children}</div>
        </FindablePanel>
      </TabsPrimitive.Content>
    );
  },
);
TabsContent.displayName = TabsPrimitive.Content.displayName;

export { Tabs, TabsList, TabsTrigger, TabsContent };
