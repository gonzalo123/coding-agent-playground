import { useState } from "react";
import { ApiError, answerQuestion } from "../api";
import { buildAnswers, isComplete } from "../answers";
import { FREE_TEXT_ANSWERS } from "../config";
import type { Question, QuestionStatus } from "../events";

interface Props {
  workspaceId: string;
  questionId: string;
  questions: Question[];
  status: QuestionStatus;
}

const STATUS_TEXT: Record<Exclude<QuestionStatus, "pending">, string> = {
  answered: "Answered",
  timeout: "Timed out: the agent continued without your answer",
  cancelled: "Cancelled",
};

export default function QuestionForm({ workspaceId, questionId, questions, status }: Props) {
  const [selection, setSelection] = useState<string[][]>(() => questions.map(() => []));
  const [freeText, setFreeText] = useState<string[]>(() => questions.map(() => ""));
  const [submitting, setSubmitting] = useState(false);
  const [sent, setSent] = useState(false);
  const [locked, setLocked] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const readOnly = status !== "pending" || sent || locked;

  const toggle = (qi: number, label: string, multi: boolean) =>
    setSelection((prev) =>
      prev.map((sel, i) => {
        if (i !== qi) return sel;
        if (!multi) return [label];
        return sel.includes(label) ? sel.filter((l) => l !== label) : [...sel, label];
      }),
    );

  const submit = async () => {
    setSubmitting(true);
    setError(null);
    try {
      await answerQuestion(workspaceId, questionId, buildAnswers(questions, selection, freeText));
      setSent(true);
    } catch (e) {
      const err = e instanceof ApiError ? e : new ApiError(0, "Request failed");
      setError(err.detail);
      if (err.status === 409) setLocked(true);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="space-y-4 rounded border border-zinc-200 bg-white p-3">
      {questions.map((q, qi) => (
        <fieldset key={qi} disabled={readOnly} className="space-y-1">
          <legend className="text-xs font-medium uppercase text-zinc-500">{q.header}</legend>
          <p className="font-medium">{q.question}</p>
          {q.options.map((o) => (
            <label key={o.label} className="flex items-start gap-2 py-0.5">
              <input
                type={q.multiSelect ? "checkbox" : "radio"}
                name={`${questionId}-${qi}`}
                className="mt-1"
                checked={selection[qi].includes(o.label)}
                onChange={() => toggle(qi, o.label, q.multiSelect)}
              />
              <span>
                {o.label}
                {o.description && <span className="block text-xs text-zinc-500">{o.description}</span>}
              </span>
            </label>
          ))}
          {FREE_TEXT_ANSWERS && (
            <input
              type="text"
              aria-label="Other"
              placeholder="Other"
              value={freeText[qi]}
              onChange={(e) => setFreeText((prev) => prev.map((t, i) => (i === qi ? e.target.value : t)))}
              className="w-full rounded border border-zinc-200 px-2 py-1"
            />
          )}
        </fieldset>
      ))}
      {error && <p className="text-red-700">{error}</p>}
      {status !== "pending" ? (
        <p className="text-xs text-zinc-500">{STATUS_TEXT[status]}</p>
      ) : (
        <button
          type="button"
          disabled={readOnly || submitting || !isComplete(questions, selection, freeText)}
          onClick={submit}
          className="w-full rounded bg-zinc-900 py-2 text-white hover:bg-zinc-700 disabled:bg-zinc-300"
        >
          Continue
        </button>
      )}
    </div>
  );
}
