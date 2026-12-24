import * as React from "react";
import { Slot } from "@radix-ui/react-slot";
import { cva, type VariantProps } from "class-variance-authority";

import { cn } from "@/lib/utils";

/**
 * Controls. `default` is the filled primary, `outline` a hairline
 * box, `secondary` a filled neutral, `ghost` bare text. One height system:
 * h-9 default, h-7 small, h-9 w-9 icon.
 */
const buttonVariants = cva(
  "inline-flex items-center justify-center gap-2 whitespace-nowrap rounded-lg text-[0.8125rem] font-medium leading-5 transition-colors duration-[120ms] cursor-pointer disabled:pointer-events-none disabled:opacity-50 [&_svg]:pointer-events-none [&_svg]:size-4 [&_svg]:shrink-0",
  {
    variants: {
      variant: {
        // Hover and press deepen the fill instead of brightening it: a lighter fill under white
        // text fell below 4.5:1 in dark.
        default: "bg-primary text-primary-foreground shadow-sm hover:bg-primary/90 active:bg-primary/80",
        destructive: "bg-destructive text-destructive-foreground hover:bg-destructive/90 active:bg-destructive/80",
        outline: "border border-border bg-card text-foreground shadow-sm hover:bg-muted active:bg-secondary",
        secondary: "bg-muted text-foreground hover:brightness-110 active:brightness-95",
        ghost: "text-muted-foreground hover:text-foreground hover:bg-muted active:bg-secondary",
        link: "text-primary-text underline-offset-4 hover:underline active:opacity-80",
      },
      size: {
        default: "h-9 px-3",
        sm: "h-7 px-2.5 text-xs rounded-md",
        lg: "h-10 px-5 text-sm",
        icon: "h-9 w-9 shrink-0",
      },
    },
    defaultVariants: {
      variant: "default",
      size: "default",
    },
  },
);

export interface ButtonProps
  extends React.ButtonHTMLAttributes<HTMLButtonElement>, VariantProps<typeof buttonVariants> {
  asChild?: boolean;
}

const Button = React.forwardRef<HTMLButtonElement, ButtonProps>(
  ({ className, variant, size, asChild = false, ...props }, ref) => {
    const Comp = asChild ? Slot : "button";
    return (
      <Comp className={cn(buttonVariants({ variant, size, className }))} ref={ref} {...props} />
    );
  },
);
Button.displayName = "Button";

export { Button, buttonVariants };
