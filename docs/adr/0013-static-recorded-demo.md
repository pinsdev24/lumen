# 0013. A static, recorded public demo

- Status: accepted
- Date: 2026-12-09

## Context

Lumen needs a public link for the portfolio (prestilienpindoh.me/lumen). The earlier plan
(ADR 0005, ADR 0008) was a hosted "showcase mode": a small server, replayed sample runs,
and a rate-limited hosted model with a spend cap of $1 a month. Even capped, that means a
VPS to pay for and keep up, an API key on a public server, and abuse to police. The
owner decided the demo should cost nothing for now: show already indexed documents and
replays only, with no free-form questions.

What a visitor should still see is what makes Lumen worth looking at: the pipeline
stages filling in, the router choosing a strategy and saying why, answers streaming in
with citations that open the passage in the PDF, the retrieval inspector, the graph and
compare mode. All of that is the real UI reading GraphQL responses and subscription
events, so it can be replayed if those are recorded faithfully.

## Decision

- **Record once, against the real stack.** `make demo-snapshot` (backend/app/demo)
  indexes the documents in samples/demo.yaml, asks its questions in Auto mode and runs
  its comparisons, on the owner's machine with the local model. It records every event
  of every answer with the time it arrived, then runs each query the UI sends for those
  documents once (every entity of the graph, both chunk strategies, every question and
  comparison) and keeps the responses, keyed by operation name and variables. It copies
  each PDF. The output is frontend/public/demo/snapshot.json and files/.
- **Nothing recorded is thrown away.** An indexed document is reused, never uploaded
  again (that would start a new run). An answer from the last 24 hours, asked after the
  document's newest run finished, is reused: the subscription replays its events and the
  Redis stream entry ids give their arrival times. A snapshot that would reveal local
  folders is kept aside, unpublished, rather than discarded.
- **The recorder reads the frontend's own operations** from the generated gql.ts, so the
  snapshot holds exactly the fields the UI asks for, and a test fails if an operation the
  recorder needs disappears.
- **The static build answers from the snapshot.** With `NEXT_PUBLIC_DEMO=1` the urql
  client uses one exchange (src/lib/demo) instead of HTTP and WebSocket: queries are
  looked up, subscriptions replay their recorded events on a timer. Answers keep the
  model's real pace with pauses over 1.5 s shortened, and the model's reasoning plays in
  4 s (qwen3 reasons even with thinking off, and its chat template drops the opening
  `<think>` tag, which the replay puts back so the UI folds the reasoning away); a
  pipeline run keeps its rhythm, squeezed into about 20 s. Asking a recorded question again replays it; anything else is
  refused with a pointer to running Lumen locally.
- **The UI says what it is.** A banner states that everything is recorded and links to
  the repository. The question boxes become lists of recorded questions and comparisons,
  upload is hidden, "Run pipeline again" becomes "Replay the pipeline", and the service
  status reads "Recorded demo".
- **Hosting is free.** The build is a Next.js static export with basePath /lumen and
  trailing slashes (each page is a folder with an index.html, which static hosts serve
  without redirects), published to GitHub Pages by .github/workflows/demo.yml whenever a
  snapshot is present on main. The portfolio on Vercel rewrites /lumen/* to
  pinsdev24.github.io/lumen/*, so the demo lives at prestilienpindoh.me/lumen. Static
  export does not support Cache Components yet, so the demo build turns them off; the
  server build is unchanged.

## Consequences

- No running cost, no key on a server, nothing to abuse. The demo cannot break at night.
- Visitors cannot ask their own questions. The banner and README say so and point to the
  two-command local setup, which is free too.
- The snapshot goes stale when the UI changes shape: a new field in a query is missing
  until `make demo-snapshot` runs again (about an hour on an M1 MacBook Air). The demo
  build still works, but the new field is empty.
- The snapshot is a few MB of JSON (a few hundred KB compressed), fetched once.
- If free questions are wanted later, the showcase mode from ADR 0005 can come back
  behind the same UI: the recorded answers would stay as the instant examples.
