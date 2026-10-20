import type { Task } from '../types';

interface TaskListProps {
  tasks: Task[];
  onToggle: (id: string) => void;
  onDelete: (id: string) => void;
}

export default function TaskList({ tasks, onToggle, onDelete }: TaskListProps) {
  if (tasks.length === 0) {
    return <p className="empty-state">No tasks here yet. Add one or try another filter.</p>;
  }

  return (
    <ul className="task-list">
      {tasks.map((task) => (
        <li className={task.completed ? 'task-card done' : 'task-card'} key={task.id}>
          <label className="task-main">
            <input
              type="checkbox"
              checked={task.completed}
              onChange={() => onToggle(task.id)}
            />
            <span className="task-title">{task.title}</span>
          </label>
          <span className={`priority priority-${task.priority}`}>{task.priority}</span>
          <button
            type="button"
            className="delete-button"
            aria-label={`Delete ${task.title}`}
            onClick={() => onDelete(task.id)}
          >
            ×
          </button>
        </li>
      ))}
    </ul>
  );
}
