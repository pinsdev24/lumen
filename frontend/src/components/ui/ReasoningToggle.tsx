"use client";

import { cx } from "./cx";

/** A pill that asks the model to think before answering. Pressed, it lights up in the
 * accent with a small spark; the label stays the same so the row does not shift. */
export function ReasoningToggle({
  on,
  onChange,
  model,
  size = "md",
}: {
  on: boolean;
  onChange: (on: boolean) => void;
  model?: string;
  size?: "sm" | "md";
}) {
  return (
    <button
      type="button"
      aria-pressed={on}
      onClick={() => onChange(!on)}
      title={
        on
          ? `${model ?? "The model"} thinks before answering: slower, often more careful`
          : `Let ${model ?? "the model"} think before answering`
      }
      className={cx(
        "inline-flex shrink-0 items-center gap-1.5 px-2.5 text-xs font-medium transition-all duration-200 select-none active:scale-95",
        size === "sm" ? "h-6 rounded-lg" : "h-7 rounded-[10px]",
        on ? "bg-accent/10 text-accent" : "bg-subtle text-muted hover:text-foreground",
      )}
    >
      <svg
        width="13"
        height="13"
        viewBox="0 0 16 16"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.5"
        strokeLinecap="round"
        strokeLinejoin="round"
        aria-hidden
        className={cx("transition-transform duration-500 ease-[var(--ease-out-soft)]", on && "rotate-90")}
      >
        <path d="M8 2.5v1.5M8 12v1.5M2.5 8H4M12 8h1.5M4.1 4.1l1.06 1.06M10.84 10.84l1.06 1.06M4.1 11.9l1.06-1.06M10.84 5.16l1.06-1.06" />
        <circle cx="8" cy="8" r="1.75" fill={on ? "currentColor" : "none"} />
      </svg>
      Think
    </button>
  );
}
