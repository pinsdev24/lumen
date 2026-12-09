/** A urql exchange that answers every operation from the recorded snapshot, so the
 * static demo runs the real UI with no server. Subscriptions replay their recorded
 * events on a timer, which is how an answer streams in at the pace it was written. */
import { getOperationName, makeErrorResult, makeResult, type Exchange, type Operation, type OperationResult } from "urql";
import { filter, make, merge, mergeMap, pipe, share, takeUntil, type Source } from "wonka";
import { replaySubscription, resolveOperation, type DemoState } from "./resolve";
import { loadSnapshot, type Snapshot } from "./snapshot";

function answer(
  operation: Operation,
  state: DemoState,
  load: () => Promise<Snapshot>,
): Source<OperationResult> {
  return make<OperationResult>((observer) => {
    const name = getOperationName(operation.query) ?? "";
    const variables = (operation.variables ?? {}) as Record<string, unknown>;
    const timers: ReturnType<typeof setTimeout>[] = [];
    let closed = false;
    const fail = (message: string) => {
      observer.next(makeErrorResult(operation, new Error(message)));
      observer.complete();
    };
    const release = () => {
      if (name === "QuestionEvents") state.replaying.delete(String(variables.questionId));
    };

    load().then(
      (snapshot) => {
        if (closed) return;
        if (operation.kind !== "subscription") {
          const result = resolveOperation(snapshot, state, name, variables);
          if ("error" in result) return fail(result.error);
          observer.next(makeResult(operation, { data: result.data }));
          return observer.complete();
        }
        const replay = replaySubscription(snapshot, name, variables);
        if ("error" in replay) return fail(replay.error);
        replay.data.forEach((data, i) => {
          timers.push(
            setTimeout(() => {
              observer.next(makeResult(operation, { data }));
              if (i === replay.data.length - 1) {
                release();
                observer.complete();
              }
            }, replay.at[i]),
          );
        });
        if (replay.data.length === 0) observer.complete();
      },
      (error: Error) => !closed && fail(error.message),
    );

    return () => {
      closed = true;
      timers.forEach(clearTimeout);
      release();
    };
  });
}

export function demoExchange(load: () => Promise<Snapshot> = loadSnapshot): Exchange {
  const state: DemoState = { replaying: new Set() };
  return ({ forward }) =>
    (operations$) => {
      const shared = pipe(operations$, share);
      const results = pipe(
        shared,
        filter((op) => op.kind !== "teardown"),
        mergeMap((op) =>
          pipe(
            answer(op, state, load),
            takeUntil(pipe(shared, filter((t) => t.kind === "teardown" && t.key === op.key))),
          ),
        ),
      );
      const rest = pipe(
        shared,
        filter((op) => op.kind === "teardown"),
        forward,
      );
      return merge([results, rest]);
    };
}
