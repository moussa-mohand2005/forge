import { describe, expect, it } from 'vitest';
import { filterTasks, getTaskStats } from './tasks';
import type { Task } from '../types';

const tasks: Task[] = [
  { id: 'a', title: 'Write notes', priority: 'high', completed: false },
  { id: 'b', title: 'Review draft', priority: 'low', completed: true },
  { id: 'c', title: 'Ship update', priority: 'medium', completed: false },
];

describe('task utilities', () => {
  it('shows only open tasks when the open filter is selected', () => {
    expect(filterTasks(tasks, 'open')).toEqual([tasks[0], tasks[2]]);
  });

  it('shows only finished tasks when the completed filter is selected', () => {
    expect(filterTasks(tasks, 'completed')).toEqual([tasks[1]]);
  });

  it('counts total, completed, and open work', () => {
    expect(getTaskStats(tasks)).toEqual({ total: 3, completed: 1, open: 2 });
  });
});
