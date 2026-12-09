import type { Answer } from "./api";
import { FREE_TEXT_ANSWERS } from "./config";
import type { Question } from "./events";

/** selection[i] holds the chosen labels of question i; freeText[i] its "Other" text. */
export type Selection = string[][];

const hasText = (freeText: string[], i: number) => FREE_TEXT_ANSWERS && (freeText[i] ?? "").trim() !== "";

export function isComplete(questions: Question[], selection: Selection, freeText: string[]): boolean {
  return questions.every((_, i) => (selection[i] ?? []).length > 0 || hasText(freeText, i));
}

export function buildAnswers(questions: Question[], selection: Selection, freeText: string[]): Answer[] {
  return questions.map((q, i) => {
    const chosen = selection[i] ?? [];
    return {
      selected: q.options.map((o) => o.label).filter((l) => chosen.includes(l)),
      text: hasText(freeText, i) ? freeText[i].trim() : null,
    };
  });
}
