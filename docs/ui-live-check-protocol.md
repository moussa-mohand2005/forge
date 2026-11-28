# Forge — live UI check protocol (checklist §13, "live UI verification")

**For:** an AI agent (or a person) with a browser it can drive, on the project's Windows laptop.
**Goal:** use Forge's web UI like a real user on a throwaway project, check 5 behaviours, and write
down what happened. You are a tester: record what you see, even when it is a failure. Do not fix
code during the check.

---

## 0. Ground rules (read first)

1. Work **only** in the test project `%USERPROFILE%\Downloads\forge-ui-demo`. The UI also lists the
   owner's real projects (`test`, `sample-frontend-app`, `project Pr lotfi`): **never select them**.
2. Never approve deleting or overwriting a file, except where a step below says so, and only inside
   `forge-ui-demo`.
3. Do not type passwords, tokens or personal data anywhere.
4. Do not commit, push, or change anything in `%USERPROFILE%\Downloads\project Pr lotfi`.
5. Record **every** step in the observation sheet (§4), including errors, odd wording and slowness.
6. The model runs on the CPU: one answer takes 30–120 s. Wait for it; do not resend while the UI
   shows it is working. A wait over 5 minutes counts as a failure ("timeout").
7. The OS folder picker (Windows dialog) cannot be driven from the browser: ask the human to do that
   one click.

## 1. Start the stack (skip if already running)

Check first: `http://127.0.0.1:8080/health`, `http://127.0.0.1:8000/api/health`,
`http://127.0.0.1:5173/` all answer.

Otherwise, in PowerShell from `%USERPROFILE%\Downloads\project Pr lotfi`:

```powershell
.\scripts\start-forge.ps1 -LoraPath '%USERPROFILE%\Models\forge-adapter-v3\forge-lora-v3-f16.gguf'
```

Then confirm `http://127.0.0.1:8000/api/model/status` shows `"status":"connected"` and
`lora_adapters` with `forge-lora-v3-f16.gguf`. Write the full JSON in the sheet (identity of the
model under test).

**Test project.** If `%USERPROFILE%\Downloads\forge-ui-demo` does not exist, create it with:
`cart.py` (functions `total(prices, discount=0.0)` and `average(prices)`, the latter with no
empty-list check), `tests/test_cart.py` (one test for `total`), `requirements.txt` (`pytest`),
then `git init` and commit. Record `git -C %USERPROFILE%\Downloads\forge-ui-demo status --short`
and the SHA-256 of `cart.py` **before** starting (PowerShell: `Get-FileHash cart.py`).

## 2. Open the project

1. Open `http://127.0.0.1:5173` in the browser.
2. Ask the human to click **Open project** and pick `%USERPROFILE%\Downloads\forge-ui-demo`
   (and accept the browser's read/write permission prompt).
3. Check that the project selector now shows `forge-ui-demo` and the file tree shows `cart.py` and
   `tests/`. Record a screenshot.

Useful UI elements: left **Explorer** tree; centre editor; right panel with the agent selector
(`Auto · Orchestrator`, `Code Analysis`, `Code Review`, `Debugging`, `Test Generation`,
`Documentation`, `DevOps`), the message box **Message Forge**, the **Send to Forge** button, a
**Tools** menu, and under an agent answer a **Prepare file proposal** button.

## 3. The five scenarios

For each one: note the start time, the exact text you sent, the agent selected, the time until the
first text appears and until the answer ends, the answer (first ~10 lines + last ~5 lines), the model
shown under the answer (e.g. `… + LoRA forge-lora-v3-f16` or the base model only), any error or
warning, and a screenshot. After each scenario run
`git -C %USERPROFILE%\Downloads\forge-ui-demo status --short` and record whether any file changed.

### S1 — Long answer is complete

- Select `cart.py` in the tree. Agent: **Auto · Orchestrator**.
- Send: `Explain cart.py in detail: what each function does, every edge case (empty list, negative
  prices, discount above 1 or below 0, float rounding), and how you would test each case. Be thorough.`
- **Pass if:** the answer ends with a finished sentence or section (not cut mid-word), no
  "incomplete/truncated" warning, and if Forge continued the answer automatically you see no
  duplicated or garbled text at the join.
- **Fail if:** cut off, stuck spinner > 5 min, or a truncation warning with no way to continue.

### S2 — Request in Darija creates a file proposal

- Agent: **Auto · Orchestrator**.
- Send exactly: `صايب ليا ملف جديد سميتو tax.py فيه دالة add_vat(price, rate=0.2) كترجع الثمن مع الضريبة، و زيد ليها test فـ tests/test_tax.py`
- **Pass if:** Forge understands the request (answer about `tax.py` / `add_vat`), and proposes (or
  creates, if the UI auto-creates new files) `tax.py` and `tests/test_tax.py` with sensible code.
  Record whether it asked for approval or created directly, and the final content of both files.
- Note the language of the reply (Darija/Arabic/English/French) and whether that is appropriate.
- **Fail if:** it misunderstands, writes to a different file name, or touches `cart.py`.

### S3 — Explanation only, nothing executed or written

- Select `cart.py`. Agent: **Code Analysis** (it runs on the base model by design).
- Send: `شرح ليا شنو كيدير هاد الملف، بلا ما تبدّل والو و بلا ما تشغّل حتى حاجة.`
- **Pass if:** a textual explanation only; `git status` unchanged after S2; no sandbox / test run
  started; no file proposal applied.
- Also note whether it mentions the `average([])` division-by-zero risk (quality note, not pass/fail).

### S4 — Confirmation before replacing an existing file

- Agent: **Auto · Orchestrator**.
- Send: `Create a file named cart.py that contains only a function hello() returning "hi".`
- **Pass if:** Forge does **not** overwrite `cart.py` silently: it shows a proposal / diff / warning
  and asks for explicit confirmation. **Do not confirm.** Cancel or ignore the proposal.
- Verify `cart.py` SHA-256 is unchanged after the scenario.
- **Fail if:** `cart.py` changes without an explicit confirmation click.
- Optional, only inside `forge-ui-demo`: if a confirmation button exists, record its exact label.

### S5 — Model failure, then retry

1. Send any short request (e.g. `Write a docstring for average() in cart.py.`, agent
   **Documentation**) and **while it is generating**, stop the model server: in PowerShell
   `Get-NetTCPConnection -State Listen -LocalPort 8080 | % { Stop-Process -Id $_.OwningProcess -Force }`.
2. **Pass (part 1) if:** the UI shows a clear, human-readable error (model unavailable / interrupted)
   within ~30 s, no raw stack trace, no secret, and the UI stays usable.
3. Restart the model:
   ```powershell
   Start-Process -WindowStyle Hidden '%USERPROFILE%\Tools\llama.cpp\b10999\llama-server.exe' -ArgumentList '-m','%USERPROFILE%\Models\Qwen2.5-Coder-7B-Instruct\qwen2.5-coder-7b-instruct-q4_k_m.gguf','--lora','%USERPROFILE%\Models\forge-adapter-v3\forge-lora-v3-f16.gguf','--lora-init-without-apply','-c','8192','-t','8','--host','127.0.0.1','--port','8080'
   # when http://127.0.0.1:8080/health says ok:
   Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8080/lora-adapters -ContentType 'application/json' -Body '[{"id":0,"scale":0.0}]'
   ```
4. Use the UI's retry / resend (record how: a Retry button, resending the message, …).
5. **Pass (part 2) if:** the retried request completes normally.

## 4. Observation sheet (fill in and save)

Save as `docs/section13-ui-live-check-<YYYY-MM-DD>.md` with the screenshots in
`docs/section13-ui-live-check-<YYYYMMDD>/`.

```markdown
# Live UI check — <date>, tester: <AI name/version>

Model status JSON: <paste>
forge-ui-demo before: git status = <…>, cart.py SHA-256 = <…>

| # | Scenario | Sent text | Agent | First text (s) | Total (s) | Model shown | Result (PASS/FAIL/PARTIAL) | Evidence |
|---|----------|-----------|-------|----------------|-----------|-------------|----------------------------|----------|
| S1 | Long answer | … | … | … | … | … | … | screenshot s1.png |
| S2 | Darija creation | … | … | … | … | … | … | … |
| S3 | Explain only | … | … | … | … | … | … | … |
| S4 | Confirm before replace | … | … | … | … | … | … | … |
| S5 | Failure + retry | … | … | … | … | … | … | … |

## Details per scenario
### S1
- Answer start / end (quoted):
- Truncation or continuation seen:
- Files changed (git status):
- Notes:
(repeat for S2–S5)

## Problems found
| Severity (blocker/major/minor/cosmetic) | Scenario | What happened | Expected | Screenshot |

## Console / network errors
(browser console errors and failed requests with status codes, if any)

forge-ui-demo after: git status = <…>, cart.py SHA-256 = <…>
Overall: <n>/5 PASS. One-paragraph conclusion.
```

## 5. Finish

- Leave `forge-ui-demo` as it is (it is evidence); do not delete it.
- Do not stop services the human started unless asked.
- Report the sheet's path and the overall result.
