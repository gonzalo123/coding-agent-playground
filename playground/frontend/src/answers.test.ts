import { afterEach, describe, expect, it, vi } from "vitest";
import type { Question } from "./events";

const q = (multiSelect: boolean, labels: string[]): Question => ({
  question: "Q",
  header: "H",
  multiSelect,
  options: labels.map((label) => ({ label })),
});

async function load(freeText: boolean) {
  vi.resetModules();
  vi.doMock("./config", () => ({ FREE_TEXT_ANSWERS: freeText }));
  return import("./answers");
}

afterEach(() => vi.doUnmock("./config"));

describe("answers (free text off)", () => {
  it("single question", async () => {
    const { isComplete, buildAnswers } = await load(false);
    const qs = [q(false, ["A", "B"])];
    expect(isComplete(qs, [[]], [""])).toBe(false);
    expect(isComplete(qs, [["A"]], [""])).toBe(true);
    expect(buildAnswers(qs, [["A"]], [""])).toEqual([{ selected: ["A"], text: null }]);
  });
  it("multiSelect keeps option order", async () => {
    const { buildAnswers } = await load(false);
    expect(buildAnswers([q(true, ["A", "B", "C"])], [["C", "A"]], [""])).toEqual([
      { selected: ["A", "C"], text: null },
    ]);
  });
  it("one answer per question, in order", async () => {
    const { isComplete, buildAnswers } = await load(false);
    const qs = [q(false, ["A"]), q(false, ["B"])];
    expect(isComplete(qs, [["A"], []], ["", ""])).toBe(false);
    expect(buildAnswers(qs, [["A"], ["B"]], ["", ""]).map((a) => a.selected)).toEqual([["A"], ["B"]]);
  });
  it("ignores free text", async () => {
    const { isComplete, buildAnswers } = await load(false);
    const qs = [q(false, ["A"])];
    expect(isComplete(qs, [[]], ["other"])).toBe(false);
    expect(buildAnswers(qs, [["A"]], ["other"])[0].text).toBeNull();
  });
});

describe("answers (free text on)", () => {
  it("a question with only text is complete and the text is trimmed", async () => {
    const { isComplete, buildAnswers } = await load(true);
    const qs = [q(false, ["A"])];
    expect(isComplete(qs, [[]], ["  hi  "])).toBe(true);
    expect(buildAnswers(qs, [[]], ["  hi  "])).toEqual([{ selected: [], text: "hi" }]);
  });
});
