export type WorkflowStep = {
  id: string;
  label: string;
  status: 'ready' | 'running' | 'done' | 'failed';
  onClick: () => void;
  disabledReason?: string;
};

type Props = {
  steps: WorkflowStep[];
  testKind: 'unit' | 'integration' | 'api' | 'regression';
  onTestKindChange: (kind: Props['testKind']) => void;
};

export function WorkflowBar({ steps, testKind, onTestKindChange }: Props) {
  return <nav className="forge-workflow-bar" aria-label="Project workflow">
    <span className="forge-workflow-title">WORKFLOW</span>
    {steps.map((step, index) => <div className="forge-workflow-step" key={step.id}>
      {index > 0 && <span className="forge-workflow-arrow" aria-hidden="true">›</span>}
      <button
        type="button"
        className={`forge-workflow-action ${step.status}`}
        onClick={step.onClick}
        disabled={Boolean(step.disabledReason) || step.status === 'running'}
        title={step.disabledReason || `${step.label}: ${step.status}`}
        aria-label={`${step.label}: ${step.disabledReason || step.status}`}
      >
        <span className="forge-workflow-indicator" aria-hidden="true" />
        <span>{step.label}</span>
      </button>
    </div>)}
    <label className="forge-test-kind">Test kind
      <select value={testKind} aria-label="Test kind" onChange={event => onTestKindChange(event.target.value as Props['testKind'])}>
        <option value="unit">Unit</option>
        <option value="integration">Integration</option>
        <option value="api">API</option>
        <option value="regression">Regression</option>
      </select>
    </label>
  </nav>;
}
