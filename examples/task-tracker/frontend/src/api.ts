export interface Task {
  id: number;
  title: string;
  completed: boolean;
}

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    ...init,
    headers: { "Content-Type": "application/json" },
  });
  if (!res.ok) throw new Error(`Request failed (${res.status})`);
  return res.json();
}

export const listTasks = () => request<Task[]>("/api/tasks");

export const createTask = (title: string) =>
  request<Task>("/api/tasks", { method: "POST", body: JSON.stringify({ title }) });

export const setCompleted = (id: number, completed: boolean) =>
  request<Task>(`/api/tasks/${id}`, { method: "PATCH", body: JSON.stringify({ completed }) });
