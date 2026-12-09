import { useEffect, useState } from "react";
import { createTask, listTasks, setCompleted, type Task } from "./api";

export default function App() {
  const [tasks, setTasks] = useState<Task[]>([]);
  const [title, setTitle] = useState("");
  const [error, setError] = useState("");

  const run = async (fn: () => Promise<void>) => {
    try {
      setError("");
      await fn();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Something went wrong");
    }
  };

  useEffect(() => {
    run(async () => setTasks(await listTasks()));
  }, []);

  const add = () =>
    run(async () => {
      const task = await createTask(title);
      setTasks((prev) => [...prev, task]);
      setTitle("");
    });

  const toggle = (task: Task) =>
    run(async () => {
      const updated = await setCompleted(task.id, !task.completed);
      setTasks((prev) => prev.map((t) => (t.id === updated.id ? updated : t)));
    });

  const completed = tasks.filter((t) => t.completed).length;
  const empty = title.trim() === "";

  return (
    <main className="mx-auto max-w-xl px-6 py-10 text-gray-900">
      <h1 className="text-3xl font-semibold">Task Tracker</h1>

      <div className="mt-6 grid grid-cols-2 gap-4">
        <div className="rounded-xl bg-gray-50 p-4">
          <div className="text-sm text-gray-500">Pending</div>
          <div className="text-4xl font-semibold">{tasks.length - completed}</div>
        </div>
        <div className="rounded-xl bg-gray-50 p-4">
          <div className="text-sm text-gray-500">Completed</div>
          <div className="text-4xl font-semibold">{completed}</div>
        </div>
      </div>

      <form
        className="mt-6 flex gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          if (!empty) add();
        }}
      >
        <input
          className="flex-1 rounded-full border border-gray-200 px-4 py-2 outline-none focus:border-gray-400"
          placeholder="New task…"
          value={title}
          onChange={(e) => setTitle(e.target.value)}
        />
        <button
          type="submit"
          aria-label="Add task"
          disabled={empty}
          className="h-10 w-10 rounded-full bg-gray-900 text-xl text-white disabled:bg-gray-200 disabled:text-gray-400"
        >
          +
        </button>
      </form>

      {error && (
        <p role="alert" className="mt-4 rounded-lg bg-red-50 px-4 py-2 text-sm text-red-700">
          {error}
        </p>
      )}

      <ul className="mt-6 divide-y divide-gray-200">
        {tasks.map((task) => (
          <li key={task.id} className="flex items-center gap-3 py-3">
            <button
              role="checkbox"
              aria-checked={task.completed}
              aria-label={`Toggle ${task.title}`}
              onClick={() => toggle(task)}
              className={`flex h-6 w-6 items-center justify-center rounded-full border text-sm ${
                task.completed
                  ? "border-gray-900 bg-gray-900 text-white"
                  : "border-gray-300 text-transparent"
              }`}
            >
              ✓
            </button>
            <span className={task.completed ? "text-gray-400 line-through" : ""}>{task.title}</span>
          </li>
        ))}
      </ul>
    </main>
  );
}
