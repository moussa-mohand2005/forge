import type { TaskFilter } from '../types';

interface TaskFiltersProps {
  active: TaskFilter;
  onChange: (filter: TaskFilter) => void;
}

const filters: { value: TaskFilter; label: string }[] = [
  { value: 'all', label: 'All tasks' },
  { value: 'open', label: 'Open' },
  { value: 'completed', label: 'Completed' },
];

export default function TaskFilters({ active, onChange }: TaskFiltersProps) {
  return (
    <div className="filters" role="group" aria-label="Filter tasks">
      {filters.map((filter) => (
        <button
          key={filter.value}
          type="button"
          className={active === filter.value ? 'filter active' : 'filter'}
          aria-pressed={active === filter.value}
          onClick={() => onChange(filter.value)}
        >
          {filter.label}
        </button>
      ))}
    </div>
  );
}
