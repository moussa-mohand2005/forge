import type { Task } from '../types';

export const initialTasks: Task[] = [
  { id: 'plan', title: 'Plan the landing page', priority: 'high', completed: true },
  { id: 'components', title: 'Build reusable components', priority: 'high', completed: false },
  { id: 'copy', title: 'Review homepage copy', priority: 'medium', completed: false },
  { id: 'colors', title: 'Choose the color palette', priority: 'low', completed: true },
  { id: 'mobile', title: 'Check the mobile layout', priority: 'medium', completed: false },
];
