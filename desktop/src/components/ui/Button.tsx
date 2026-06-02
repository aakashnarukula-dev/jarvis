import { forwardRef, type ButtonHTMLAttributes } from "react";
import { cn } from "../../lib/cn";

type Variant = "default" | "primary" | "ghost" | "danger";
type Size = "sm" | "md" | "icon";

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: Variant;
  size?: Size;
}

const variants: Record<Variant, string> = {
  default:
    "bg-panel border border-border text-fg hover:border-muted hover:bg-[color-mix(in_srgb,var(--panel)_70%,var(--fg)_6%)]",
  primary:
    "bg-accent/10 border border-accent/60 text-accent hover:bg-accent/20",
  ghost: "border border-transparent text-muted hover:text-fg hover:bg-panel",
  danger:
    "bg-transparent border border-border text-red-400 hover:border-red-400/60 hover:bg-red-500/10",
};

const sizes: Record<Size, string> = {
  sm: "h-7 px-2 text-xs gap-1.5",
  md: "h-8 px-3 text-[13px] gap-2",
  icon: "h-8 w-8 p-0 justify-center",
};

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(
  ({ className, variant = "default", size = "md", ...props }, ref) => (
    <button
      ref={ref}
      className={cn(
        "inline-flex items-center rounded-md font-medium transition-colors select-none",
        "disabled:opacity-40 disabled:pointer-events-none",
        variants[variant],
        sizes[size],
        className,
      )}
      {...props}
    />
  ),
);
Button.displayName = "Button";
