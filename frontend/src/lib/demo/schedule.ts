/** When to emit each recorded event during a replay, as delays in ms from the start. */

import type { RecordedEvent } from "./snapshot";

/** Longest pause kept in an answer replay. Tokens keep their recorded pace, but a
 * minute of graph search on a laptop would only be dead air in a demo. */
export const MAX_ANSWER_GAP_MS = 1500;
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

/** How long a model's reasoning takes to replay, however long it took to write. */
export const REASONING_REPLAY_MS = 4000;

type Event = RecordedEvent["event"];

/** The events of a recorded answer and when to emit them.
 *
 * A reasoning model can think even with thinking off (qwen3 through Ollama does), and its
 * chat template then drops the opening <think> tag: the answer reads "reasoning</think>
 * answer". The UI folds into a Reasoning disclosure only what follows a <think>, so the
 * replay puts the tag back, and plays the reasoning in REASONING_REPLAY_MS: minutes of a
 * laptop model thinking aloud would bury the answer. The answer keeps its recorded pace. */
export function answerReplay(
  events: RecordedEvent[],
  maxGap = MAX_ANSWER_GAP_MS,
  reasoningMs = REASONING_REPLAY_MS,
): { at: number[]; events: Event[] } {
  const out: Event[] = events.map((e) => e.event);
  const gaps = events.map((e, i) => Math.min(Math.max(e.t - (i === 0 ? 0 : events[i - 1].t), 0), maxGap));
  const tokens = events.flatMap((e, i) => (e.event.kind === "TOKEN" ? [i] : []));
  let text = "";
  let close = -1;
  for (const i of tokens) {
    text += String(events[i].event.text ?? "");
    if (text.includes("</think>")) {
      close = i;
      break;
    }
  }
  if (close !== -1) {
    const first = tokens[0];
    if (!text.includes("<think>")) {
      out[first] = { ...out[first], text: `<think>${String(out[first].text ?? "")}` };
    }
    const thinking = gaps.slice(first + 1, close + 1).reduce((a, b) => a + b, 0);
    if (thinking > reasoningMs) {
      const scale = reasoningMs / thinking;
      for (let i = first + 1; i <= close; i++) gaps[i] *= scale;
    }
  }
  let at = 0;
  return { at: gaps.map((gap) => (at += gap)), events: out };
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
