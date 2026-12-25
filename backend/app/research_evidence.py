"""Serve only the published research summaries selected for the UI."""

from pathlib import Path

from fastapi import HTTPException
from fastapi.responses import PlainTextResponse


ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = {
    'rag-study': 'benchmarks/rag-study/README.md',
    'model-choice': 'docs/section2-qwen-phi-2026-11-24.md',
    'fine-tuning': 'docs/section3-training-2026-11-23.md',
    'quantization': 'docs/section4-quantization-2026-11-17.md',
    'benchmark': 'docs/section11-final-benchmark-2026-11-28.md',
    'agent-ablation': 'benchmarks/results/ablation-single-vs-team-20261125/README.md',
    'final-report': 'docs/final-report.md',
}


def read_research_evidence(slug: str) -> PlainTextResponse:
    relative = EVIDENCE.get(slug)
    if relative is None:
        raise HTTPException(status_code=404, detail='Research evidence not found.')
    path = ROOT / relative
    try:
        content = path.read_text(encoding='utf-8')
    except OSError as error:
        raise HTTPException(status_code=404, detail='Research evidence is unavailable.') from error
    return PlainTextResponse(content, media_type='text/markdown; charset=utf-8')
