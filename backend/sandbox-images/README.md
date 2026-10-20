# Forge Docker Sandbox images

Build these images from the project root after Docker Desktop's Linux engine is available:

```powershell
.\scripts\build-sandbox-images.ps1
```

The Python image is used for `pytest` commands. The Node image is used for npm
commands. The Docker runner still mounts the project read-only and disables
network access, capabilities, privilege escalation, and uncontrolled process
creation at runtime.

