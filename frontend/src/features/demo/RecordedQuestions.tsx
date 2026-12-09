"use client";

import { cx } from "@/components/ui/cx";
import { Play } from "@/components/ui/icons";

export type RecordedItem = { key: string; text: string; meta: string; active: boolean };

/** The demo's stand-in for the question box: each row replays an answer that was
 * recorded on a laptop, at the pace the model wrote it. */
export function RecordedQuestions({
  title,
  note,
  items,
  busy,
  onPick,
}: {
  title: string;
  note: string;
  items: RecordedItem[];
  busy: boolean;
  onPick: (item: RecordedItem) => void;
}) {
  return (
    <section className="space-y-3">
      <div className="space-y-1">
        <h2 className="text-[14px] font-medium">{title}</h2>
        <p className="text-xs leading-relaxed text-faint">{note}</p>
      </div>
      <ul className="overflow-hidden rounded-2xl bg-surface shadow-card">
        {items.map((item) => (
          <li key={item.key} className="border-t border-border first:border-t-0">
            <button
              type="button"
              disabled={busy}
              onClick={() => onPick(item)}
              aria-current={item.active || undefined}
              className={cx(
                "group flex w-full items-center gap-3 px-4 py-2.5 text-left text-[13px] transition-colors disabled:cursor-wait",
                item.active ? "bg-subtle text-foreground" : "text-muted hover:bg-subtle/70 hover:text-foreground",
              )}
            >
              <span
                className={cx(
                  "flex h-6 w-6 shrink-0 items-center justify-center rounded-full transition-colors",
                  item.active ? "bg-foreground text-background" : "bg-subtle text-faint group-hover:bg-foreground group-hover:text-background",
                )}
              >
                <Play className="h-2.5 w-2.5" strokeWidth={2} />
              </span>
              <span className="min-w-0 flex-1">{item.text}</span>
              <span className="shrink-0 text-xs text-faint">{item.meta}</span>
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}
