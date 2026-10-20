import { useMemo, useState } from 'react';
import TaskFilters from './components/TaskFilters';
import TaskForm from './components/TaskForm';
import TaskList from './components/TaskList';
import { initialTasks } from './data/initialTasks';
import type { Priority, Task, TaskFilter } from './types';
import { filterTasks, getTaskStats } from './utils/tasks';
import './App.css';

export default function App() {
  const [tasks, setTasks] = useState<Task[]>(initialTasks);
  const [filter, setFilter] = useState<TaskFilter>('all');
  const visibleTasks = useMemo(() => filterTasks(tasks, filter), [tasks, filter]);
  const stats = useMemo(() => getTaskStats(tasks), [tasks]);

  function addTask(title: string, priority: Priority) {
    const task: Task = { id: crypto.randomUUID(), title, priority, completed: false };
    setTasks((current) => [task, ...current]);
  }

  function toggleTask(id: string) {
    setTasks((current) => current.map((task) => (
      task.id === id ? { ...task, completed: !task.completed } : task
    )));
  }

  function deleteTask(id: string) {
    setTasks((current) => current.filter((task) => task.id !== id));
  }

  return (
    <main className="app-shell">
      <header className="site-header">
        <div className="brand"><span className="brand-mark">✓</span> daylist</div>
        <span className="header-tag">A tiny project for testing Forge</span>
      </header>

      <section className="content">
        <div className="hero">
          <p className="eyebrow">YOUR WORKSPACE</p>
          <h1>A clear day starts here.</h1>
          <p className="subtitle">Keep the important things moving, one small task at a time.</p>
        </div>

        <div className="stat-grid" aria-label="Task statistics">
          <div className="stat-card"><span>Total tasks</span><strong>{stats.total}</strong></div>
          <div className="stat-card"><span>In progress</span><strong>{stats.open}</strong></div>
          <div className="stat-card"><span>Completed</span><strong>{stats.completed}</strong></div>
        </div>

        <section className="board" aria-label="Task board">
          <div className="board-heading">
            <div><p className="eyebrow">STAY ON TRACK</p><h2>Your tasks</h2></div>
            <span className="task-count">{visibleTasks.length} shown</span>
          </div>
          <TaskForm onAdd={addTask} />
          <TaskFilters active={filter} onChange={setFilter} />
          <TaskList tasks={visibleTasks} onToggle={toggleTask} onDelete={deleteTask} />
        </section>
      </section>
    </main>
  );
}
