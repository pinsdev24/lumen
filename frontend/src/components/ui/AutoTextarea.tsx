"use client";

import { useLayoutEffect, useRef, type TextareaHTMLAttributes } from "react";
import { cx } from "./cx";

type Props = Omit<TextareaHTMLAttributes<HTMLTextAreaElement>, "value" | "onChange"> & {
  value: string;
  onChange: (value: string) => void;
};

/** A one-line field that wraps and grows with its text, up to a few lines, then
 * scrolls. Enter submits the surrounding form; Shift+Enter starts a new line. */
export function AutoTextarea({ value, onChange, className, ...props }: Props) {
  const ref = useRef<HTMLTextAreaElement>(null);

  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${el.scrollHeight}px`;
  }, [value]);

  return (
    <textarea
      ref={ref}
      rows={1}
      value={value}
      onChange={(e) => onChange(e.target.value)}
      onKeyDown={(e) => {
        // isComposing: Enter that confirms an IME composition must not send.
        if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
          e.preventDefault();
          e.currentTarget.form?.requestSubmit();
        }
      }}
      className={cx("block max-h-48 resize-none overflow-y-auto", className)}
      {...props}
    />
  );
}
