# Forge testing notes

This is a small, standalone React + TypeScript project for testing Forge's file explanation and analysis features. The running app uses `src/utils/tasks.ts`; the separate `src/examples/buggyTaskLogic.ts` contains two intentional mistakes so you can evaluate bug detection without breaking the app.

## Open it in Forge

1. In Forge, choose **Open folder** and select this `sample-frontend-app` directory.
2. Open `src/App.tsx` and ask Qwen: “Explain how a task moves from the form into the list.”
3. Open `src/examples/buggyTaskLogic.ts`, click **Analyze file**, or ask: “Find the bugs in this file and suggest fixes with line numbers.”
4. Ask: “Write two unit tests that would catch the problems in this file.”

## Expected findings — read after the experiment

- `selectCompletedTasks` returns unfinished tasks because it negates `task.completed`. It should keep tasks where `task.completed` is true.
- `countOpenTasks` returns the length of the entire array. It should count only tasks where `task.completed` is false.
- `getHighPriorityTasks` is correct. A useful reviewer should leave it alone.

The app itself has working add, complete, delete, filter, and statistics behavior. Its task data lives in memory, so refreshing the page resets it.
