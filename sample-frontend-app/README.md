# Daylist — Forge sample frontend

A small React + TypeScript task manager for trying Forge on a real frontend codebase.

## Run the app

```powershell
cd '<project-root>\sample-frontend-app'
npm install
npm run dev
```

Open the local URL printed by Vite. This app is separate from the Forge interface and may use a different port if Forge is already running on `5173`.

## Verify

```powershell
npm test
npm run build
```

To try Forge analysis, open this folder in Forge and read [TESTING_NOTES.md](TESTING_NOTES.md). The app needs no backend or Qwen service to run; Forge needs Qwen for its AI features.
