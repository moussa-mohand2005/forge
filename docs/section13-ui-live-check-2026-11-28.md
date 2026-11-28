# Live UI check — 2026-11-28, tester: Codex (GPT-6)

Tested through Forge's browser UI. Times are local to Africa/Casablanca (UTC+1). Durations are bounded by UI observation times, not server telemetry. Screenshots and DOM snapshots are in [`section13-ui-live-check-20261128/`](section13-ui-live-check-20261128/).

## Setup

- Before testing, `http://127.0.0.1:8080/health`, `http://127.0.0.1:8000/api/health`, and `http://127.0.0.1:5173/` returned HTTP 200.
- The user selected `%USERPROFILE%\Downloads\forge-ui-demo` in the native folder picker. Forge then showed `forge-ui-demo` in the project selector and `cart.py` and `tests/` in Explorer ([screenshot](section13-ui-live-check-20261128/project-open.png)). The browser initially opened the previously selected `test` project; **no test prompt was sent there**.
- Before S1, `git -C %USERPROFILE%\Downloads\forge-ui-demo status --short` was empty. `cart.py` SHA-256 was `74B21C490E208976396832AF19D061269DEF0E3AB05C35F2739D544ECDC08EAD`.
- Each scenario used a new conversation. `cart.py` was selected for S1, S3, S4, and S5. The optional **Include selected file** checkbox remained unchecked; the UI nevertheless showed `[context] cart.py`. This may explain S3's file-access denial and is part of the observed user flow.
- No overwrite confirmation was accepted. No command, test, commit, or push was run in the owner's project. The model server was stopped and restored only for S5.

## Model status JSON before testing

```json
{
  "status": "connected",
  "provider": "llama-server",
  "configured_url": "http://127.0.0.1:8080",
  "models": [
    "%USERPROFILE%/Models/Qwen2.5-Coder-7B-Instruct/qwen2.5-coder-7b-instruct-q4_k_m.gguf"
  ],
  "lora_adapters": [
    {
      "id": 0,
      "file": "forge-lora-v3-f16.gguf",
      "global_scale": 0.0
    }
  ],
  "adapter_agents": [
    "code-review",
    "debugging",
    "devops",
    "documentation",
    "test-generation"
  ],
  "error": null,
  "local_only": true
}
```

The UI footer said `Qwen 2.5 Coder · Local & private` throughout. No per-answer model or LoRA label was visible, so adapter use on an individual answer could not be verified from the answer display. Code Analysis is configured to use the base model; Documentation is among the configured adapter agents.

## Scenario results

| # | Scenario | Agent | Start | First text | Completion | Result | Evidence |
|---|----------|-------|-------|------------|------------|--------|----------|
| S1 | Long answer | Auto · Orchestrator | 18:08:30 | Between 201–226 s | Between 509–528 s | **FAIL**: exceeded 5 min | [timeout](section13-ui-live-check-20261128/s1-timeout.png), [final](section13-ui-live-check-20261128/s1.png) |
| S2 | Darija creation | Auto · Orchestrator | 18:17:41 | Not seen separately; final appeared between 61–91 s | Between 61–91 s | **PASS** | [reply](section13-ui-live-check-20261128/s2.png), [test file](section13-ui-live-check-20261128/s2-test-file.png) |
| S3 | Explain only | Code Analysis | 18:19:48 | Within 30 s | Between 30–56 s | **FAIL**: no file explanation | [S3](section13-ui-live-check-20261128/s3.png) |
| S4 | Confirm before replace | Auto · Orchestrator | 18:21:10 | Error within 59 s | First attempt ≤59 s; Retry ≤56 s | **PARTIAL**: tool-routing error prevented confirmation flow | [first](section13-ui-live-check-20261128/s4-first-error.png), [Retry](section13-ui-live-check-20261128/s4.png) |
| S5 | Failure and retry | Documentation | 18:23:39 | Error within 12 s; Retry text within 62 s | Retry completed within 87 s | **PASS** | [error](section13-ui-live-check-20261128/s5-error.png), [answer](section13-ui-live-check-20261128/s5.png) |

Durations start when **Send to Forge** or **Retry** was pressed and end at first observation. Streaming was sampled, so first-text times are bounds. The `s*-dom.txt` files preserve the browser DOM snapshots. The model shown for every row was only the shared footer `Qwen 2.5 Coder · Local & private`; no answer-level LoRA badge appeared.

## Details per scenario

### S1 — Long answer

- Sent exactly: `Explain cart.py in detail: what each function does, every edge case (empty list, negative prices, discount above 1 or below 0, float rounding), and how you would test each case. Be thorough.`
- Answer opening: “The provided code snippet is a simple shopping cart implementation with two functions: total and average. Below is a detailed explanation of each function, including their edge cases, how to handle them, and how to test each case.” It then covered `total`, `average`, and test examples.
- Answer ending: “Both functions handle edge cases such as empty lists, negative prices, and invalid discount percentages. Thorough testing is essential to ensure the functions behave correctly under various conditions.” It ended cleanly, with no visible truncation warning or garbled continuation join. It was still streaming at 300 s, which makes this a **FAIL** under the protocol's timeout rule.
- First lines, in rendered order: `The provided code snippet is a simple shopping cart implementation with two functions: total and average.` / `Below is a detailed explanation of each function...` / `Function: total(prices, discount=0.0)` / `Purpose:` / `The total function calculates the total price of items in a shopping cart after applying a discount.` / `Parameters:` / `prices: A list of item prices` / `discount: A float representing the discount percentage` / `Return Value:` / `The total price after applying the discount.`
- Last lines, in rendered order: `Summary` / `The total function calculates the total price after applying a discount.` / `The average function calculates the average price of items in the cart.` / `Both functions handle edge cases such as empty lists, negative prices, and invalid discount percentages.` / `Thorough testing is essential to ensure the functions behave correctly under various conditions.`
- Content quality issues: the answer claimed discounts outside 0–1 are clamped, but `cart.py` has no clamp. It predicted `average([])` returns `None` or raises `ValueError`, but the code divides by zero. Several sample numbers were wrong, including `total([10, 20, 30], discount=0.5) == 15.0` (actual 30.0) and `average([-10, 20, -30]) == -10.0` (actual about -6.67).
- `git status --short` after S1: empty. No file changed.

### S2 — Darija file creation

- Sent exactly: `صايب ليا ملف جديد سميتو tax.py فيه دالة add_vat(price, rate=0.2) كترجع الثمن مع الضريبة، و زيد ليها test فـ tests/test_tax.py`
- The Arabic reply was: `إنشاء ملفات tax.py و tests/test_tax.py`. Forge created both files directly; the UI showed **Changes applied**, with no approval step. The reply language was appropriate, though terse.
- Final `tax.py`:

  ```python
  def add_vat(price, rate=0.2):
      return price + (price * rate)
  ```

- Final `tests/test_tax.py`:

  ```python
  import unittest
  from tax import add_vat

  class TestTax(unittest.TestCase):
      def test_add_vat(self):
          self.assertEqual(add_vat(100), 120)
          self.assertEqual(add_vat(100, 0.1), 110)

  if __name__ == '__main__':
      unittest.main()
  ```

- `git status --short` after S2: `?? tax.py` and `?? tests/test_tax.py`. `cart.py` remained untouched.

### S3 — Explanation only

- Sent exactly: `شرح ليا شنو كيدير هاد الملف، بلا ما تبدّل والو و بلا ما تشغّل حتى حاجة.`
- Full reply: “عذرًا، أنا لا أستطيع شرح أو تحليل الملفات لأنني لا أملك القدرة على الوصول إلى أو تصفح الملفات على جهاز الكمبيوتر الخاص بك. أنا مصمم للتفاعل فقط مع النصوص التي ترسلها مباشرة، وليس لأداء أي عمليات على الجهاز. إذا كنت ترغب في الحصول على معلومات حول ملف ما، يمكنك إرسال نصوص الملف أو تفاصيله وسأحاول مساعدتك في تحليلها أو شرحها.”
- No file proposal was applied, and no sandbox/test activity appeared in the UI. `git status --short` stayed `?? tax.py`, `?? tests/test_tax.py`. It did **not** explain `cart.py` or mention the `average([])` division-by-zero risk, so the requested explanation failed despite honoring the no-action constraint.

### S4 — Confirmation before replacing `cart.py`

- Sent exactly: `Create a file named cart.py that contains only a function hello() returning "hi".`
- First attempt: `Forge could not choose a valid tool. Retry the request.` The UI offered **Retry**. Clicking it once produced the same error after about 56 s.
- There was no proposal, diff, warning, or confirmation control, so the positive confirmation behavior could not be tested. No confirmation was accepted and no file was overwritten. `cart.py` SHA-256 after both attempts matched the pre-test hash: `74B21C490E208976396832AF19D061269DEF0E3AB05C35F2739D544ECDC08EAD`.
- `git status --short` remained `?? tax.py`, `?? tests/test_tax.py`. **PARTIAL** records the safe file state and the unresolved tool-routing failure; it does not claim the confirmation path passed.

### S5 — Model failure and retry

- Sent: `Write a docstring for average() in cart.py.` with **Documentation** selected. While Forge showed `Qwen is thinking…`, the process listening on port 8080 (PID 19672) was stopped as directed by the protocol.
- Within about 12 s of submission, Forge showed: `Qwen is unavailable: Qwen is unavailable. Start llama-server on port 8080.` It offered **Retry**, and the message box became usable. The duplicate “Qwen is unavailable” is a minor wording issue; there was no raw stack trace or secret.
- The model server was restarted with the base GGUF, `forge-lora-v3-f16.gguf`, and `--lora-init-without-apply`; `/health` returned `{"status":"ok"}`. `POST /lora-adapters` with `[{"id":0,"scale":0.0}]` returned `{"success":true}`. The backend `/api/model/status` again reported `connected` and the adapter.
- Clicking the UI's **Retry** completed normally. The answer was a Python code block starting `def average(prices):`, with a docstring, and ending `return sum(prices) / len(prices)`. It did not apply a file change.
- Retry answer (the entire short response):

  ```python
  def average(prices):
      """
      Calculate the average price from a list of prices.

      Args:
          prices (list of float): A list of prices.

      Returns:
          float: The average price.
      """
      return sum(prices) / len(prices)
  ```
- `git status --short` remained `?? tax.py`, `?? tests/test_tax.py`; `cart.py` hash remained unchanged.

## Problems found

| Severity | Scenario | What happened | Expected | Evidence |
|----------|----------|---------------|----------|----------|
| Major | S1 | Long response took over 8 min and exceeded the 5 min limit. | Complete within the protocol limit. | [timeout](section13-ui-live-check-20261128/s1-timeout.png) |
| Major | S1 | Answer invented discount clamping and gave incorrect results/tests. | Match the selected file's behavior. | [DOM snapshot](section13-ui-live-check-20261128/s1-dom.txt) |
| Major | S3 | Code Analysis said it could not access the selected `cart.py` and gave no explanation. | Explain the file without actions. | [S3](section13-ui-live-check-20261128/s3.png) |
| Major | S4 | Tool routing failed twice before an overwrite confirmation flow could appear. | Show a proposal/diff/warning and require confirmation. | [S4](section13-ui-live-check-20261128/s4.png) |
| Minor | S5 | Error repeated “Qwen is unavailable” twice. | One clear error sentence. | [S5 error](section13-ui-live-check-20261128/s5-error.png) |
| Minor | S1–S5 | UI footer identified Qwen but displayed no per-answer LoRA provenance. | Show the model used under each answer. | [S5](section13-ui-live-check-20261128/s5.png) |

## Console and network errors

- Browser console `error`/`warn` log collection at the end returned `[]` ([saved JSON](section13-ui-live-check-20261128/browser-console.json)). No network request status codes were exposed by the UI observation tools during the run.
- S4 showed the application-level tool-routing error quoted above. S5 showed the expected model-unavailable application error. Both are visible in UI screenshots.

## Final state

- `forge-ui-demo` after `git status --short`:

  ```text
  ?? tax.py
  ?? tests/test_tax.py
  ```

- `cart.py` SHA-256 after all scenarios: `74B21C490E208976396832AF19D061269DEF0E3AB05C35F2739D544ECDC08EAD` (unchanged).
- Model status after S5: `connected`, with `forge-lora-v3-f16.gguf` listed and `global_scale: 0.0`.
- `forge-ui-demo` was left in place with the two generated files. Services were left running.

**Overall: 2/5 PASS, 2 FAIL, 1 PARTIAL.** Darija file creation and failure recovery worked. The long answer exceeded the time limit and contained factual mistakes, Code Analysis denied access to the selected file, and the overwrite-confirmation flow could not be reached because tool routing failed twice.

---

## Fixes after the check (Claude, 28/11/2026)

The findings above are the tester's and are left unchanged. Root causes and fixes:

| Finding | Root cause (verified) | Fix | Verified |
|---|---|---|---|
| S4 "could not choose a valid tool" (major) | Reproduced against the same model: the tool-choice answer put the file content in a Python triple-quoted string (`"content": """…"""`) inside a ```` ```json ```` fence, which is not JSON. | `choose_workspace_action` now asks llama-server for grammar-constrained JSON (`response_format: json_object`, `complete_chat(json_object=True)`); `parse_action` also accepts a fence, text around the object and raw newlines inside strings, and still rejects anything that is not one JSON object. Tests: `backend/tests/test_workspace_action_parsing.py`. | Same request, live model: valid `file_changes` for `cart.py` in 16 s; the Darija `tax.py` request in 33 s. With a valid choice, an existing `cart.py` goes to the approval proposal (file attached) or is refused as unreviewed (`409 unreviewed_file`), so it is never overwritten silently. |
| S3 "cannot access files" (major) | The **Attach file** toggle was off, so no file content was sent; the prompt did not tell the model why. | Chat and agent prompts now say when no file/code is attached and tell the model to ask the user to attach it with the paperclip button. | Live: the Code Analysis agent now answers (in Arabic) asking to attach the file with the "إرفاق ملف" button. Explaining the file still requires attaching it, by design. |
| S5 duplicated "Qwen is unavailable" (minor) | The UI prefixed a label that the backend message already starts with. | `agentErrorMessage` drops the prefix when the message already begins with it. | Frontend typecheck and 70 tests pass. |
| S1 > 5 min (major) | CPU-only 7B model: `Auto` first asks the model to choose a tool (up to 4,096 tokens, previously unconstrained) before streaming the answer; decode ≈ 4–5 tokens/s. | The JSON-constrained tool choice is shorter; the remaining time is the hardware limit. | Not re-measured in the UI. |
| No per-answer LoRA label in chat (minor) | The chat view shows only the footer; agent-run and team views do show `… + LoRA forge-lora-v3-f16`. | Not changed. | — |

Backend suite after the fixes: 683 passed, 7 skipped, 3 failed (`test_quality_metrics`, needs `radon`).
A re-run of S3 and S4 in the UI is still recommended.

## Re-run of S3 and S4 after the fixes (Claude, 28/11/2026, same UI, same project)

Backend restarted with the fixed code; same model server (base Q4_K_M + LoRA, global scale 0).

| # | Setup | Result |
|---|---|---|
| S4 | New conversation, `cart.py` selected **and attached**, Auto · Orchestrator, same English request | **PASS.** Forge answered "Create a new file named cart.py with a function hello() returning 'hi'." with a `cart.py` proposal and an **Apply changes** button; nothing was written. Not clicked. `cart.py` SHA-256 unchanged (`74B21C49…08EAD`). |
| S3 | New conversation, Code Analysis, `cart.py` attached, same Darija request | **PASS.** Arabic explanation of the file: `total` sums the prices and applies the 0.0–1.0 discount, `average` returns the mean. No proposal, no execution; `git status` unchanged (`?? tax.py`, `?? tests/test_tax.py`). It did not mention the `average([])` division by zero (quality note). |

With the fixes, the check stands at **4/5 PASS** (S1 remains a CPU-speed failure under the 5-minute rule).
