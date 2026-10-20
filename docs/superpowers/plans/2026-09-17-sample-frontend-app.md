# Sample Frontend App Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a standalone React and TypeScript task-manager app that can be used as realistic source material for Forge analysis.

**Architecture:** `App.tsx` owns task state and composes small UI components. Pure filtering and statistics functions live in `src/utils/` and are covered by Vitest tests. A private testing-notes file records deliberate, harmless defects for evaluating Forge analysis.

**Tech Stack:** React 18, TypeScript, Vite, Vitest.

**Spec:** `docs/superpowers/specs/2026-09-17-sample-frontend-app-design.md`

**Execution note (2026-09-17):** The app was implemented in this workspace. Instead of the proposed trivial smoke test, behavior tests covered task filtering, statistics, and form validation. The intentional defects were placed in a separate fixture, as recorded in the updated spec. Verification: 5 tests passed, production build succeeded, and Vite served the homepage with HTTP 200.

## Global Constraints

- Create the app at `sample-frontend-app/` without modifying the existing Forge frontend.
- Use local in-memory data only; do not add network calls or a backend.
- Keep intentional defects in the isolated `src/examples/buggyTaskLogic.ts` fixture and document expected findings in `sample-frontend-app/TESTING_NOTES.md`.
- The workspace is not a Git repository, so do not create commits.

---

### Task 1: Scaffold the standalone app and its test runner

**Files:**
- Create: `sample-frontend-app/package.json`
- Create: `sample-frontend-app/tsconfig.json`
- Create: `sample-frontend-app/vite.config.ts`
- Create: `sample-frontend-app/index.html`
- Create: `sample-frontend-app/src/main.tsx`
- Create: `sample-frontend-app/src/App.tsx`
- Create: `sample-frontend-app/src/App.css`

**Interfaces:**
- Produces a Vite application with `npm run dev`, `npm test`, and `npm run build`.

- [ ] **Step 1: Create the minimal project configuration and a smoke test.**

The smoke test imports `App` and asserts it is a function:

```ts
import { describe, expect, it } from 'vitest';
import App from './App';

describe('App', () => {
  it('exports the root component', () => {
    expect(typeof App).toBe('function');
  });
});
```

- [ ] **Step 2: Run the smoke test to verify it fails because the app is absent.**

Run: `npm test -- --run src/App.test.tsx` from `sample-frontend-app/`.

Expected: FAIL because the app or the test configuration is not yet available.

- [ ] **Step 3: Implement the minimum Vite and React files to make the smoke test pass.**

Use React 18, TypeScript, and Vitest. `main.tsx` renders `<App />` into `#root`; `App.tsx` exports a function component.

- [ ] **Step 4: Run the smoke test again.**

Run: `npm test -- --run src/App.test.tsx`.

Expected: PASS.

### Task 2: Add typed task data and pure utilities

**Files:**
- Create: `sample-frontend-app/src/types.ts`
- Create: `sample-frontend-app/src/data/initialTasks.ts`
- Create: `sample-frontend-app/src/utils/tasks.ts`
- Create: `sample-frontend-app/src/utils/tasks.test.ts`

**Interfaces:**
- Produces `Task`, `TaskFilter`, `filterTasks(tasks, filter)`, and `getTaskStats(tasks)`.
- Consumes no UI dependencies.

- [ ] **Step 1: Write failing tests for filters and statistics.**

```ts
it('returns only completed tasks for the completed filter', () => {
  expect(filterTasks(tasks, 'completed')).toEqual([tasks[1]]);
});

it('counts completed and open tasks', () => {
  expect(getTaskStats(tasks)).toEqual({ total: 2, completed: 1, open: 1 });
});
```

- [ ] **Step 2: Run the tests to verify they fail because exports are missing.**

Run: `npm test -- --run src/utils/tasks.test.ts`.

Expected: FAIL with missing-module or missing-export errors.

- [ ] **Step 3: Implement types, seed data, and minimal pure functions.**

`Task` contains `id`, `title`, `priority`, and `completed`. `TaskFilter` is `all | open | completed`. The utilities return deterministic values and never mutate their inputs.

- [ ] **Step 4: Run the utility tests.**

Run: `npm test -- --run src/utils/tasks.test.ts`.

Expected: PASS.

### Task 3: Build the task-manager interface

**Files:**
- Create: `sample-frontend-app/src/components/TaskForm.tsx`
- Create: `sample-frontend-app/src/components/TaskFilters.tsx`
- Create: `sample-frontend-app/src/components/TaskList.tsx`
- Modify: `sample-frontend-app/src/App.tsx`
- Modify: `sample-frontend-app/src/App.css`

**Interfaces:**
- `TaskForm` calls `onAdd(title, priority)` only with a nonblank title.
- `TaskFilters` calls `onChange(filter)`.
- `TaskList` calls `onToggle(id)`.
- `App` owns the `Task[]` state and passes typed callbacks to each component.

- [ ] **Step 1: Write failing component contract tests.**

```ts
it('does not add a blank task', () => {
  const onAdd = vi.fn();
  // render TaskForm, submit whitespace, then assert onAdd was not called
  expect(onAdd).not.toHaveBeenCalled();
});
```

- [ ] **Step 2: Run the contract test to verify it fails.**

Run: `npm test -- --run src/components/TaskForm.test.tsx`.

Expected: FAIL because `TaskForm` is not available.

- [ ] **Step 3: Implement the three components and compose them in `App`.**

The page must display an add-task form, filter buttons, task cards with complete toggles, and total/open/completed statistics.

- [ ] **Step 4: Run the complete test suite and build.**

Run: `npm test -- --run` and `npm run build` from `sample-frontend-app/`.

Expected: both commands PASS.

### Task 4: Add deterministic evaluation material and record completion

**Files:**
- Create: `sample-frontend-app/TESTING_NOTES.md`
- Modify: `checklist_llm_software_engineering_project_ar.md`

**Interfaces:**
- `TESTING_NOTES.md` gives a human evaluator exact prompts and expected discoveries without being part of the app bundle.

- [ ] **Step 1: Add the two harmless, deliberate defects after the green implementation.**

One defect is a completed-filter condition that returns open work. One defect is an open-task statistic that reports the total. Keep both defects in `src/examples/buggyTaskLogic.ts` so the running application and its passing tests use correct utilities.

- [ ] **Step 2: Document exact evaluation prompts and expected findings.**

Include prompts for “Explain this file”, “Find bugs in this file”, and “Suggest a test for this bug”, plus the expected file and behavior for each deliberate defect.

- [ ] **Step 3: Re-run build and tests.**

Run: `npm test -- --run` and `npm run build` from `sample-frontend-app/`.

Expected: both commands PASS.

- [ ] **Step 4: Mark the standalone test project as complete in the main checklist.**

Add one checked item only after the successful commands from Step 3.
