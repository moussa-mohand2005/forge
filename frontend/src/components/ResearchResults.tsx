import study from '../ragStudy.json';

const percent = (n: number) => (100 * n).toFixed(1) + '%';

function RetrievalStudy() {
  const [gap, low, high] = study.delta.r5;
  return <article className="research-card retrieval-study">
    <div className="research-card-head">
      <h2>Repository retrieval · Seven methods</h2>
      <span>Forge + sample app · {study.revision.slice(0, 8)} · 10 development questions excluded</span>
    </div>
    <div className="retrieval-scroll" tabIndex={0} role="region" aria-label="Retrieval comparison">
      <table>
        <caption>82 answerable questions · 8 without evidence · 320 context tokens</caption>
        <thead><tr>{['Method', 'Recall@5', 'Recall@10', 'P@5', 'MRR@10', 'Packed recall', 'Empty / 8', 'Median ms', 'Avg tokens']
          .map(label => <th key={label} scope="col">{label}</th>)}</tr></thead>
        <tbody>{study.rows.map(r => <tr key={r.mode}>
          <th scope="row">{r.label}</th>
          <td><span className="recall-bar" style={{backgroundSize: percent(r.r5) + ' 2px'}}>{percent(r.r5)}</span></td>
          <td>{percent(r.r10)}</td><td>{percent(r.p5)}</td><td>{r.mrr.toFixed(3)}</td>
          <td>{percent(r.packed)}</td><td>{r.empty}</td><td>{r.ms.toFixed(1)}</td><td>{r.tokens}</td>
        </tr>)}</tbody>
      </table>
    </div>
    <p>Packed recall measures how much reference evidence fit in the prompt. Empty counts searches that returned
      nothing for questions without evidence. The three-engine Recall@5 difference versus two engines was {gap} percentage
      points (paired 95% bootstrap interval {low} to {high}).</p>
    <details>
      <summary>Qwen answers, Docker tests and resource costs</summary>
      <div className="retrieval-scroll" tabIndex={0} role="region" aria-label="Answer comparison">
        <table>
          <caption>Qwen 2.5 Coder 7B · LoRA off · 4 factual questions and 1 missing answer per method</caption>
          <thead><tr>{['Method', 'Correct / 5', 'Valid citations', 'Grounded / 4', 'Wrong claims', 'Abstained on missing']
            .map(label => <th key={label} scope="col">{label}</th>)}</tr></thead>
          <tbody>{study.rows.map(({mode, label, qa}) => <tr key={mode}>
            <th scope="row">{label}</th><td>{qa.correct}</td>
            <td>{qa.citations ? qa.valid + ' / ' + qa.citations : '—'}</td>
            <td>{qa.grounded}</td><td>{qa.wrongClaim}</td><td>{qa.negativeAbstained ? 'Yes' : 'No'}</td>
          </tr>)}</tbody>
        </table>
      </div>
      <p>Docker assertions passed · {study.tests.map(t =>
        (t.mode === 'none' ? 'No retrieval' : 'All three') + ' / LoRA ' + (t.scale ? 'on' : 'off') + ' ' + t.passed + '/2'
      ).join(' · ')}</p>
      <p>Cold Python peak for one Forge query including setup · Selector {study.peakMiB.selector} MiB · All three {study.peakMiB.triple} MiB</p>
      {study.indexes.map(i => <p key={i.name}>{i.name} · {i.chunks} chunks · {(i.row_bytes / 1024).toFixed(1)} KiB in rows ·
        {' '}{(i.build_ms / 1000).toFixed(2)} s build · {Math.round(i.update_ms)} ms single edit</p>)}
    </details>
    <p className="research-limit">Two small code snapshots on one CPU. The selector excludes the open file.
      Only five questions per method reached Qwen. These probes cannot establish an overall winner.</p>
    <a href="http://127.0.0.1:8000/api/research/evidence/rag-study" target="_blank" rel="noreferrer">Open retrieval study ↗</a>
  </article>;
}

type Result = {
  title: string;
  sample: string;
  measures: [string, string, string][];
  finding: string;
  limit: string;
  evidence: string;
};

const results: Result[] = [
  {
    title: 'Model choice · Qwen / Phi', sample: '10 items per agent, one sample per item',
    measures: [['Decode speed', 'Qwen 5.5 tok/s', 'Phi 9.5 tok/s'], ['Peak memory', 'Qwen 7.9 GB', 'Phi 4.5 GB']],
    finding: 'Qwen had higher reference overlap for the evaluated agent outputs. Phi was about 1.7–2× faster and used less memory on this machine.',
    limit: 'Token-F1 is reference overlap, not correctness; the sample is too small for a significant quality claim.', evidence: 'model-choice',
  },
  {
    title: 'Base / fine-tuned', sample: 'HumanEval 164 tasks; generated test suites evaluated separately',
    measures: [['HumanEval pass@1', 'Base 0.884', 'Fine-tuned 0.573'], ['Fully passing generated suites', 'Base 0.30', 'Fine-tuned 0.72']],
    finding: 'Fine-tuning helped the generated test suites in this evaluation, but reduced code-generation pass@1. There is no overall improvement.',
    limit: 'The two metrics measure different tasks; their scores should not be combined.', evidence: 'benchmark',
  },
  {
    title: 'Quantization · Q4 / Q8 / FP16', sample: '8 fixed Python tasks; CPU with 8 threads',
    measures: [['Tasks passing', 'Q4 8/8', 'Q8 8/8'], ['Native decode', 'Q4 5.57 tok/s', 'Q8 3.27 tok/s'], ['Model file', 'Q4 4.68 GB', 'Q8 8.10 GB']],
    finding: 'Q4 was faster and smaller for this workload. FP16 loaded, but its first generation was stopped under memory pressure.',
    limit: 'Eight simple tasks cannot establish equal quality. FP16 quality and throughput are unavailable, not zero.', evidence: 'quantization',
  },
  {
    title: 'Prompt and context', sample: 'HumanEval, greedy decoding',
    measures: [['Base pass@1', 'Optimized 0.884', 'Standard 0.878'], ['Base output tokens', 'Optimized 152', 'Standard 296'], ['Reduced context pass@1', 'Full 0.884', 'Reduced 0.860']],
    finding: 'The optimized prompt kept similar base-model accuracy with fewer output tokens. Removing examples saved prompt tokens with a small measured score drop.',
    limit: 'Fine-tuned model scored higher with the standard prompt (0.640 versus 0.573); context score intervals overlap.', evidence: 'benchmark',
  },
  {
    title: 'Single / multi-agent', sample: '2 items per agent, on this CPU',
    measures: [['Time', 'Single baseline', 'Team 1.7–5.2×'], ['Prompt tokens', 'Single baseline', 'Team 3–4×']],
    finding: 'The team cost more time and prompt tokens without a measured quality gain in this small ablation.',
    limit: 'Only two items per agent; this does not rule out gains on other tasks.', evidence: 'agent-ablation',
  },
];

export function ResearchResults() {
  return <section className="research-results" aria-label="Research Results">
    <header><span>FORGE STUDY</span><h1>Research Results</h1><p>Measured results and limitations from the project experiments. Each card opens its source report.</p></header>
    <RetrievalStudy />
    <div className="research-grid">{results.map(result => <article className="research-card" key={result.title}>
      <div className="research-card-head"><h2>{result.title}</h2><span>{result.sample}</span></div>
      <div className="research-measures">{result.measures.map(([metric, first, second]) => <div key={metric}><span>{metric}</span><strong>{first}</strong><strong>{second}</strong></div>)}</div>
      <p>{result.finding}</p><p className="research-limit"><strong>Limit:</strong> {result.limit}</p>
      <a href={`http://127.0.0.1:8000/api/research/evidence/${result.evidence}`} target="_blank" rel="noreferrer">Open evidence ↗</a>
    </article>)}</div>
  </section>;
}
