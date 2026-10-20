import { useState, type Dispatch, type SetStateAction } from 'react';

/** Bind asynchronous updates to the conversation that started the operation. */
export function useConversationState<T>(id: string, initial: T): [T, Dispatch<SetStateAction<T>>] {
  const [values, setValues] = useState<Record<string, T>>({});
  const value = Object.prototype.hasOwnProperty.call(values, id) ? values[id] : initial;
  const update: Dispatch<SetStateAction<T>> = action => setValues(current => {
    const previous = Object.prototype.hasOwnProperty.call(current, id) ? current[id] : initial;
    const next = typeof action === 'function' ? (action as (value: T) => T)(previous) : action;
    return { ...current, [id]: next };
  });
  return [value, update];
}
