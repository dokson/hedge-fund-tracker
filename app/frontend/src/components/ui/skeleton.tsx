import { cn } from "@/lib/utils";

/** A grey bar in the place of a value still loading. A span, so it can also stand inside a `<p>`. */
function Skeleton({ className, ...props }: React.HTMLAttributes<HTMLSpanElement>) {
  return (
    <span
      className={cn("block animate-pulse motion-reduce:animate-none rounded-sm bg-muted", className)}
      {...props}
    />
  );
}

export { Skeleton };
