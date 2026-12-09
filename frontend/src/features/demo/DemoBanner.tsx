import { ArrowUpRight } from "@/components/ui/icons";
import { REPO_URL } from "@/lib/demo/config";

/** Says plainly what a visitor is looking at: recorded runs, not a live service. */
export function DemoBanner() {
  return (
    <div className="border-b border-border bg-subtle/60">
      <p className="mx-auto flex w-full max-w-7xl flex-wrap items-center gap-x-2 gap-y-1 px-6 py-2 text-[13px] text-muted">
        <span className="font-medium text-foreground">Recorded demo.</span>
        <span>
          Every answer, graph and pipeline run here was recorded with a local model on a laptop. Answers replay at their recorded pace, with long pauses and the model’s reasoning sped up.
        </span>
        <a
          href={REPO_URL}
          className="group inline-flex items-center gap-1 font-medium text-foreground underline-offset-4 hover:underline"
        >
          Run it locally on your own PDFs
          <ArrowUpRight className="h-3 w-3 transition-transform duration-200 group-hover:translate-x-px group-hover:-translate-y-px" />
        </a>
      </p>
    </div>
  );
}
