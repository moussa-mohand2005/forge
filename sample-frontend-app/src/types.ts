export type Priority = 'low' | 'medium' | 'high';

export type TaskFilter = 'all' | 'open' | 'completed';

export interface Task {
  id: string;
  title: string;
  priority: Priority;
  completed: boolean;
}

export interface TaskStats {
  total: number;
  completed: number;
  open: number;
}
