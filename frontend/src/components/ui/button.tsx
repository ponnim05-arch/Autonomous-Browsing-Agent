import * as React from "react";
import { cn } from "@/lib/utils";

export interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: "primary" | "secondary" | "ghost" | "danger";
  size?: "md" | "sm" | "icon";
}

export const Button = React.forwardRef<HTMLButtonElement, ButtonProps>(
  ({ className, variant = "primary", size = "md", type = "button", ...props }, ref) => (
    <button
      ref={ref}
      type={type}
      className={cn(
        "inline-flex shrink-0 items-center justify-center gap-2 rounded-[10px] font-medium whitespace-nowrap transition-colors duration-150 disabled:pointer-events-none disabled:opacity-45",
        {
          "bg-ink text-canvas hover:bg-ink/85": variant === "primary",
          "border border-line-strong hover:bg-raised": variant === "secondary",
          "text-muted hover:bg-raised hover:text-ink": variant === "ghost",
          "border border-bad/40 text-bad hover:bg-bad/10": variant === "danger",
        },
        {
          "h-10 px-4 text-sm": size === "md",
          "h-9 px-3 text-sm": size === "sm",
          "size-9": size === "icon",
        },
        className
      )}
      {...props}
    />
  )
);
Button.displayName = "Button";
