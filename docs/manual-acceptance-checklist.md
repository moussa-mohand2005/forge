# Forge manual acceptance checklist

Run this checklist with Qwen, API, and frontend already started.

## Core workspace

- [ ] Open http://127.0.0.1:5173.
- [ ] Choose an existing project folder with the native folder picker.
- [ ] Confirm the Explorer shows files and folders without importing a copy.
- [ ] Expand a folder, open two files, switch tabs, and close one tab.
- [ ] Edit a text file and confirm the save indicator returns to Saved.
- [ ] Create a file or folder from Explorer and confirm it appears without a
  page refresh.
- [ ] Change or create a file from an external process and confirm the live
  Explorer update.

## File previews and terminal

- [ ] Open an image and confirm the passive preview loads.
- [ ] Open a PDF and confirm the sandboxed preview loads.
- [ ] Open a large text file and confirm the paged read-only preview appears.
- [ ] Open the Terminal panel, resize it, type Get-Location, and confirm the
  working directory is the selected project.
- [ ] Create a second terminal tab, switch tabs, restart a shell, and close it.

## Chat and agents

- [ ] Send a normal Arabic or English question with and without selected-file
  context.
- [ ] Create a new conversation, switch to an older conversation, rename it,
  pin it, archive it, and restore it.
- [ ] Run one named specialist and then run Auto · Orchestrator.
- [ ] Run Team review and confirm the three specialist results are displayed.
- [ ] Ask for a file change and confirm Forge shows a proposal rather than
  writing immediately.
- [ ] Apply the proposal only after the confirmation dialog and verify the
  editor and Explorer update.

## Git, CI, and failure states

- [ ] Use Git status, diff, and history controls in the editor Output panel.
- [ ] Run Inspect project, select a discovered CI check, and confirm a
  confirmation dialog appears before execution.
- [ ] Cancel the dialog and confirm no command runs.
- [ ] Stop Qwen temporarily, send a message, and confirm a clear unavailable
  error; restore Qwen and retry.
- [ ] Send an oversized context request and confirm a context-limit message
  without a partial answer.

Record any failed item with the project path, selected file, visible error, and
the time of occurrence. Do not paste secrets or full sensitive file contents
into the report.
