import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import TaskForm from './TaskForm';

afterEach(cleanup);

describe('TaskForm', () => {
  it('does not add a blank task', () => {
    const onAdd = vi.fn();
    render(<TaskForm onAdd={onAdd} />);
    fireEvent.change(screen.getByLabelText('Task title'), { target: { value: '   ' } });
    fireEvent.click(screen.getByRole('button', { name: 'Add task' }));
    expect(onAdd).not.toHaveBeenCalled();
  });

  it('submits a trimmed title and the selected priority', () => {
    const onAdd = vi.fn();
    render(<TaskForm onAdd={onAdd} />);
    fireEvent.change(screen.getByLabelText('Task title'), { target: { value: '  Review PR  ' } });
    fireEvent.change(screen.getByLabelText('Priority'), { target: { value: 'high' } });
    fireEvent.click(screen.getByRole('button', { name: 'Add task' }));
    expect(onAdd).toHaveBeenCalledWith('Review PR', 'high');
    expect(screen.getByLabelText('Task title')).toHaveProperty('value', '');
  });
});
