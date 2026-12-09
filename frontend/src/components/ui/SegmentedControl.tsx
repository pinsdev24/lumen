"use client";

import { useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { cx } from "./cx";

export type Segment<T extends string> = {
  value: T;
  label: ReactNode;
  disabled?: boolean;
  title?: string;
};

type Props<T extends string> = {
  segments: Segment<T>[];
  value: T;
  onChange: (value: T) => void;
  label: string;
  /** "tabs" renders a tablist for page sections; "radio" a radiogroup for settings. */
  kind?: "tabs" | "radio";
  size?: "sm" | "md";
  className?: string;
};

/** A row of options with a single pill that glides to the selected one. The pill is
 * measured from the selected button, so labels of any width line up exactly. */
export function SegmentedControl<T extends string>({
  segments,
  value,
  onChange,
  label,
  kind = "radio",
  size = "md",
  className,
}: Props<T>) {
  const refs = useRef(new Map<T, HTMLButtonElement>());
  const [pill, setPill] = useState<{ left: number; width: number } | null>(null);
  const [animate, setAnimate] = useState(false);

  useLayoutEffect(() => {
    const measure = () => {
      const el = refs.current.get(value);
      setPill(el ? { left: el.offsetLeft, width: el.offsetWidth } : null);
    };
    measure();
    // Only glide after the first paint, so the pill does not fly in from the left on load.
    const id = requestAnimationFrame(() => setAnimate(true));
    const observer = new ResizeObserver(measure);
    refs.current.forEach((el) => observer.observe(el));
    return () => {
      cancelAnimationFrame(id);
      observer.disconnect();
    };
  }, [value, segments.length]);

  const tabs = kind === "tabs";
  return (
    <div
      role={tabs ? "tablist" : "radiogroup"}
      aria-label={label}
      className={cx(
        "relative inline-flex items-center rounded-[10px] bg-subtle p-0.5",
        size === "sm" ? "text-xs" : "text-[13px]",
        className,
      )}
    >
      {pill && (
        <span
          aria-hidden
          className={cx(
            "absolute top-0.5 bottom-0.5 rounded-lg bg-surface shadow-card",
            animate && "transition-[left,width] duration-300 ease-[var(--ease-out-soft)]",
          )}
          style={{ left: pill.left, width: pill.width }}
        />
      )}
      {segments.map((s) => {
        const selected = s.value === value;
        return (
          <button
            key={s.value}
            ref={(el) => {
              if (el) refs.current.set(s.value, el);
              else refs.current.delete(s.value);
            }}
            type="button"
            role={tabs ? "tab" : "radio"}
            aria-selected={tabs ? selected : undefined}
            aria-checked={tabs ? undefined : selected}
            disabled={s.disabled}
            title={s.title}
            onClick={() => onChange(s.value)}
            className={cx(
              "relative z-10 inline-flex items-center gap-1.5 rounded-lg font-medium whitespace-nowrap",
              "transition-colors duration-150 disabled:cursor-not-allowed disabled:opacity-35",
              size === "sm" ? "h-6 px-2.5" : "h-7 px-3",
              selected ? "text-foreground" : "text-muted hover:text-foreground",
            )}
          >
            {s.label}
          </button>
        );
      })}
    </div>
  );
}
