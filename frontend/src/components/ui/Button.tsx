import type { ButtonHTMLAttributes } from "react";
import { cx } from "./cx";

type Variant = "primary" | "secondary" | "ghost";
type Size = "sm" | "md";

const VARIANTS: Record<Variant, string> = {
  primary: "bg-foreground text-background hover:bg-foreground/90",
  secondary: "bg-surface text-foreground shadow-card hover:bg-subtle",
  ghost: "text-muted hover:bg-subtle hover:text-foreground",
};

const SIZES: Record<Size, string> = {
  sm: "h-7 gap-1.5 rounded-lg px-2.5 text-[13px]",
  md: "h-8 gap-2 rounded-[10px] px-3 text-[13px]",
};

/** Buttons press in slightly, so a click is felt as well as seen. */
export function Button({
  variant = "secondary",
  size = "md",
  className,
  type = "button",
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; size?: Size }) {
  return (
    <button
      type={type}
      className={cx(
        "inline-flex shrink-0 select-none items-center justify-center font-medium whitespace-nowrap",
        "transition-[background-color,color,box-shadow,transform,opacity] duration-150 ease-out",
        "active:scale-[0.97] disabled:pointer-events-none disabled:opacity-40",
        VARIANTS[variant],
        SIZES[size],
        className,
      )}
      {...props}
    />
  );
}
