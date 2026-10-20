import type { Task } from '../types';

export function selectCompletedTasks(tasks: Task[]): Task[] {
  return tasks.filter((task) => !task.completed);
}

export function countOpenTasks(tasks: Task[]): number {
  return tasks.length;
}

export function getHighPriorityTasks(tasks: Task[]): Task[] {
  return tasks.filter((task) => task.priority === 'high');
}
