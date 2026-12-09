/** When to emit each recorded event during a replay, as delays in ms from the start. */

/** Longest pause kept in an answer replay. Tokens keep their recorded pace, but a
 * minute of graph search on a laptop would only be dead air in a demo. */
export const MAX_ANSWER_GAP_MS = 2500;
/** A pipeline replay keeps the order and rhythm of a run, squeezed into this long. */
export const RUN_REPLAY_MS = 20_000;
export const MAX_RUN_GAP_MS = 1500;

export function answerSchedule(times: number[], maxGap = MAX_ANSWER_GAP_MS): number[] {
  let previous = 0;
  let at = 0;
  return times.map((t) => {
    at += Math.min(Math.max(t - previous, 0), maxGap);
    previous = t;
    return at;
  });
}

export function runSchedule(
  timestamps: string[],
  total = RUN_REPLAY_MS,
  maxGap = MAX_RUN_GAP_MS,
): number[] {
  const times = timestamps.map((t) => Date.parse(t));
  const gaps = times.map((t, i) => (i === 0 ? 0 : Math.min(Math.max(t - times[i - 1], 0), maxGap)));
  const sum = gaps.reduce((a, b) => a + b, 0);
  const scale = sum > total ? total / sum : 1;
  let at = 0;
  return gaps.map((gap) => (at += gap * scale));
}
