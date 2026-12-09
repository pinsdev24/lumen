import { cx } from "./cx";

export type Tone = "neutral" | "success" | "warning" | "danger" | "accent";

const DOT: Record<Tone, string> = {
  neutral: "bg-faint",
  success: "bg-success",
  warning: "bg-warning",
  danger: "bg-danger",
  accent: "bg-accent",
};

/** A coloured dot and a quiet label. A pulsing dot means work is in progress. */
export function StatusDot({
  tone,
  label,
  pulse = false,
  className,
}: {
  tone: Tone;
  label?: string;
  pulse?: boolean;
  className?: string;
}) {
  return (
    <span className={cx("inline-flex items-center gap-1.5 text-[13px] text-muted", className)}>
      <span className="relative inline-flex h-1.5 w-1.5 shrink-0">
        {pulse && <span className={cx("absolute inset-0 animate-ping rounded-full opacity-60", DOT[tone])} />}
        <span className={cx("relative h-1.5 w-1.5 rounded-full", DOT[tone])} />
      </span>
      {label}
    </span>
  );
}
