import { afterEach, describe, expect, it, vi } from 'vitest';

import { analyzeFile, analyzeTestFailure, applyFileEdit, applyFileEditAndRevalidate, askForge, callTool, compareBenchmarks, generateTests, getMetricsSummary, getProjectReport, inspectWorkflow, getProjectManifest, reviewGit, runAgentTeam, scanQuality, selectProjectContext, validateGeneratedTest } from './forgeApi';


describe('askForge', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('sends the selected file context and returns the local model answer', async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({
          answer: 'The function returns a sum.',
          model: 'Qwen2.5-Coder-7B-Instruct',
          usage: { prompt_tokens: 9, completion_tokens: 7 },
        }),
        { status: 200, headers: { 'Content-Type': 'application/json' } },
      ),
    );
    vi.stubGlobal('fetch', fetchMock);

    await expect(
      askForge({
        message: 'Explain this function',
        file_path: 'src/math.ts',
        file_content: 'export const add = (a, b) => a + b;',
      }),
    ).resolves.toMatchObject({ answer: 'The function returns a sum.' });

    expect(fetchMock).toHaveBeenCalledWith(
      'http://127.0.0.1:8000/api/chat',
      expect.objectContaining({ method: 'POST' }),
    );
  });

  it('exposes the backend error message when Qwen is unavailable', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(
        new Response(JSON.stringify({ detail: 'Qwen is unavailable. Start llama-server on port 8080.' }), {
          status: 503,
          headers: { 'Content-Type': 'application/json' },
        }),
      ),
    );

    await expect(askForge({ message: 'Hello' })).rejects.toThrow('Start llama-server on port 8080');
  });
});

describe('analyzeFile', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('returns structured code-review findings from the local API', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify({
      summary: 'Validate incoming input.',
      findings: [{ title: 'Validate body', severity: 'high', line: 10, explanation: 'Input is untrusted.', suggestion: 'Use a schema.' }],
      model: 'Qwen2.5-Coder-7B-Instruct',
      usage: { prompt_tokens: 10, completion_tokens: 20 },
     }), { status: 200, headers: { 'Content-Type': 'application/json' } })));

    await expect(analyzeFile({ file_path: 'src/api/users.ts', file_content: 'db.users.create(req.body)' })).resolves.toMatchObject({
      summary: 'Validate incoming input.',
      findings: [{ line: 10, severity: 'high' }],
    });
  });
});

describe('generateTests', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('returns generated test code from the local API', async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({
          test_code: "it('adds numbers', () => expect(add(1, 2)).toBe(3));",
          explanation: 'Checks the public behavior.',
          model: 'Qwen2.5-Coder-7B-Instruct',
          usage: { prompt_tokens: 12, completion_tokens: 18 },
        }),
        { status: 200, headers: { 'Content-Type': 'application/json' } },
      ),
    );
    vi.stubGlobal('fetch', fetchMock);

    await expect(generateTests({ file_path: 'src/math.ts', file_content: 'export const add = (a, b) => a + b;', test_kind: 'regression' })).resolves.toMatchObject({
      test_code: "it('adds numbers', () => expect(add(1, 2)).toBe(3));",
    });
    expect(JSON.parse(fetchMock.mock.calls[0][1].body)).toMatchObject({ test_kind: 'regression' });
  });
});

describe('workflow tools', () => {
  it('loads a read-only Git review result', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify({
      status: 'completed', workspace_path: 'repo', git_available: true,
      git_status: '## main', warnings: [], review: { agent_id: 'code-review', status: 'completed', result: 'ok', model: 'test', usage: { prompt_tokens: 1, completion_tokens: 1 } },
    }), { status: 200, headers: { 'Content-Type': 'application/json' } })));

    await expect(reviewGit('repo')).resolves.toMatchObject({ status: 'completed', git_available: true });
    expect(fetch).toHaveBeenCalledWith('http://127.0.0.1:8000/api/git/review', expect.objectContaining({ method: 'POST' }));
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('loads the read-only project inspection workflow', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify({
      status: 'completed',
      nodes: ['git_status', 'ci_plan'],
      artifacts: {},
      approval_required: false,
    }), { status: 200, headers: { 'Content-Type': 'application/json' } })));

    await expect(inspectWorkflow('.')).resolves.toMatchObject({
      nodes: ['git_status', 'ci_plan'],
      approval_required: false,
    });
  });

  it('surfaces the approval requirement for Sandbox tools', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify({
      detail: 'Human approval is required for this tool',
    }), { status: 409, headers: { 'Content-Type': 'application/json' } })));

    await expect(callTool({ name: 'sandbox.run', payload: { command: ['pytest', '--version'] }, approved: false }))
      .rejects.toThrow('Human approval is required for this tool');
  });

  it('returns generated-test validation results', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify({
      run_id: 'run-1',
      status: 'completed',
      exit_code: 0,
      stdout: '1 passed',
      stderr: '',
      duration_ms: 120,
      command: ['npm', 'test'],
      workspace_path: 'frontend',
      generated_test_path: 'src/generated.test.ts',
    }), { status: 200, headers: { 'Content-Type': 'application/json' } })));

    await expect(validateGeneratedTest({
      workspace_path: 'frontend',
      test_path: 'src/generated.test.ts',
      test_code: "test('ok', () => expect(true).toBe(true));",
      approved: true,
    })).resolves.toMatchObject({ run_id: 'run-1', status: 'completed' });
  });

  it('returns results from a bounded agent team', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify({
      status: 'completed',
      results: [{ agent_id: 'code-analysis', status: 'completed', result: 'Finding', model: 'test-model', usage: { prompt_tokens: 5, completion_tokens: 5 } }],
      total_usage: { prompt_tokens: 5, completion_tokens: 5 },
    }), { status: 200, headers: { 'Content-Type': 'application/json' } })));

    await expect(runAgentTeam({ agent_ids: ['code-analysis', 'code-review'], task: 'Review', code: 'x = 1' })).resolves.toMatchObject({
      status: 'completed',
      results: [{ agent_id: 'code-analysis' }],
    });
  });

  it('returns structured failure analysis from the local API', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify({
      summary: 'Assertion mismatch.',
      likely_causes: ['Expected value is stale.'],
      next_steps: ['Inspect the fixture.'],
      confidence: 'high',
      model: 'Qwen2.5-Coder-7B-Instruct',
      usage: { prompt_tokens: 20, completion_tokens: 30 },
    }), { status: 200, headers: { 'Content-Type': 'application/json' } })));

    await expect(analyzeTestFailure({ failure_details: ['tests/add.test.ts > adds'], command: ['npm', 'test'] })).resolves.toMatchObject({
      confidence: 'high',
      likely_causes: ['Expected value is stale.'],
    });
  });

  it('applies an explicitly approved exact-match edit', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify({
      run_id: 'edit-1', status: 'applied', workspace_path: 'frontend', file_path: 'src/add.ts',
      occurrence_count: 1, backup_id: 'edit-edit-1.bak', message: 'File edit applied.', mutating: true,
    }), { status: 200, headers: { 'Content-Type': 'application/json' } })));

    await expect(applyFileEdit({ workspace_path: 'frontend', file_path: 'src/add.ts', expected_text: 'a', replacement_text: 'b', approved: true })).resolves.toMatchObject({
      status: 'applied',
      mutating: true,
    });
  });

  it('re-runs the same generated test after an approved edit', async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(new Response(JSON.stringify({
        run_id: 'edit-2', status: 'applied', workspace_path: 'frontend', file_path: 'src/add.ts',
        occurrence_count: 1, backup_id: 'edit-edit-2.bak', message: 'File edit applied.', mutating: true,
      }), { status: 200, headers: { 'Content-Type': 'application/json' } }))
      .mockResolvedValueOnce(new Response(JSON.stringify({
        run_id: 'run-2', status: 'completed', exit_code: 0, stdout: '1 passed', stderr: '',
        duration_ms: 95, command: ['npm', 'test'], workspace_path: 'frontend', generated_test_path: 'src/generated.test.ts',
      }), { status: 200, headers: { 'Content-Type': 'application/json' } }));
    vi.stubGlobal('fetch', fetchMock);

    await expect(applyFileEditAndRevalidate(
      { workspace_path: 'frontend', file_path: 'src/add.ts', expected_text: 'return 1', replacement_text: 'return 2', approved: true },
      { workspace_path: 'frontend', test_path: 'src/generated.test.ts', test_code: "test('fixed', () => expect(add()).toBe(2));", coverage: true, approved: true },
    )).resolves.toMatchObject({
      edit: { status: 'applied' },
      validation: { status: 'completed', generated_test_path: 'src/generated.test.ts' },
    });

    expect(fetchMock.mock.calls.map(([url]) => url)).toEqual([
      'http://127.0.0.1:8000/api/files/edit',
      'http://127.0.0.1:8000/api/tests/validate',
    ]);
    expect(JSON.parse(fetchMock.mock.calls[1][1].body)).toMatchObject({
      test_path: 'src/generated.test.ts',
      coverage: true,
      approved: true,
    });
  });

  it('compares benchmark reports through the read-only API', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify({
      mode: 'comparison', agents: {}, summary: { agents_compared: 0 },
    }), { status: 200, headers: { 'Content-Type': 'application/json' } })));

    await expect(compareBenchmarks({ mode: 'real-inference', agents: {} }, { mode: 'real-inference', agents: {} })).resolves.toMatchObject({
      mode: 'comparison',
    });
  });

  it('loads the read-only project report', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify({
      generated_at: '2026-09-20T00:00:00Z', artifacts: { security_smoke: { status: 'passed', checks: 6 } }, benchmarks: {}, telemetry: {}, verification: { training_touched: false },
    }), { status: 200, headers: { 'Content-Type': 'application/json' } })));

    await expect(getProjectReport()).resolves.toMatchObject({
      artifacts: { security_smoke: { status: 'passed', checks: 6 } },
      verification: { training_touched: false },
    });
  });

  it('returns deterministic quality findings for a workspace', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify({
      status: 'completed',
      workspace_path: 'frontend',
      files_scanned: 2,
      findings: [{ path: 'src/app.py', line: 4, severity: 'high', category: 'security', title: 'Dynamic eval execution', detail: 'Unsafe', suggestion: 'Use a parser.' }],
      summary: { high: 1, medium: 0, low: 0 },
      duration_ms: 8,
      mutating: false,
    }), { status: 200, headers: { 'Content-Type': 'application/json' } })));

    await expect(scanQuality('frontend')).resolves.toMatchObject({
      files_scanned: 2,
      findings: [{ category: 'security', severity: 'high' }],
    });
  });

  it('loads privacy-preserving inference metrics', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify({
      events: 3,
      window: 'last_1000_events',
      by_kind: { chat: 2, agent: 1 },
      by_status: { completed: 3 },
      prompt_tokens: 30,
      completion_tokens: 12,
      average_latency_ms: 44,
      last_event_at: '2026-09-20T12:00:00Z',
    }), { status: 200, headers: { 'Content-Type': 'application/json' } })));

    await expect(getMetricsSummary()).resolves.toMatchObject({ events: 3, average_latency_ms: 44 });
  });
});

describe('project manifest', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('loads bounded project inventory from the local API', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify({
      workspace_path: 'sample-project',
      files_scanned: 3,
      truncated: false,
      languages: { TypeScript: 2, JSON: 1 },
      config_files: ['package.json'],
      test_files: ['tests/app.test.ts'],
      files: [],
    }), { status: 200, headers: { 'Content-Type': 'application/json' } })));

    await expect(getProjectManifest('sample-project')).resolves.toMatchObject({
      files_scanned: 3,
      languages: { TypeScript: 2 },
    });
  });
});

describe('context selection', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('returns bounded context provenance from the local API', async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify({
      items: [{ path: 'src/dep.ts', content: 'export const x = 1;', start_line: 2, end_line: 2, reason: 'local_import', rank: 1 }],
      omitted: [], warnings: [], mode: 'compact',
    }), { status: 200, headers: { 'Content-Type': 'application/json' } }));
    vi.stubGlobal('fetch', fetchMock);

    await expect(selectProjectContext({ selected_file: 'src/app.ts', selected_content: "import './dep';", candidates: [{ path: 'src/dep.ts', content: 'export const x = 1;', kind: 'source' }], mode: 'compact' })).resolves.toMatchObject({
      items: [{ path: 'src/dep.ts', reason: 'local_import', start_line: 2 }],
    });
    expect(fetchMock).toHaveBeenCalledWith('http://127.0.0.1:8000/api/context/select', expect.objectContaining({ method: 'POST' }));
  });
});
