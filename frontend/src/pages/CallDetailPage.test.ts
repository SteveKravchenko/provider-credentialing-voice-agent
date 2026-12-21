import { describe, expect, it } from "vitest";

import type { CallEvent } from "../api/types";
import { phaseSegments } from "./CallDetailPage";

const phase = (t_ms: number, text: string): CallEvent => ({ seq: t_ms, t_ms, speaker: "system", kind: "phase", text, data: {} });

describe("phaseSegments", () => {
  it("splits the call into menu, hold and conversation", () => {
    const events = [phase(0, "ivr"), phase(30_000, "on_hold"), phase(630_000, "with_rep"), phase(900_000, "ended")];
    expect(phaseSegments(events, 900_000)).toEqual([
      { phase: "ivr", start: 0, end: 30_000 },
      { phase: "on_hold", start: 30_000, end: 630_000 },
      { phase: "with_rep", start: 630_000, end: 900_000 },
    ]);
  });
});
