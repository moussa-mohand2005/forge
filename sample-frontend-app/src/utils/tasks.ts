import type { Task, TaskFilter, TaskStats } from '../types';

export function filterTasks(tasks: Task[], filter: TaskFilter): Task[] {
  if (filter === 'open') return tasks.filter((task) => !task.completed);
  if (filter === 'completed') return tasks.filter((task) => task.completed);
  return tasks;
}

export function getTaskStats(tasks: Task[]): TaskStats {
  const completed = tasks.filter((task) => task.completed).length;
  return { total: tasks.length, completed, open: tasks.length - completed };
}
