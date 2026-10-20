"""Necessary source-flag eligibility, never independent semantic approval."""


def eligible_for_training(row):
    status=row.get('semantic_review')
    review_allows=('semantic_review' not in row or
                   isinstance(status,str) and status.strip().casefold() in ('accept','accepted','approved','verified'))
    return row.get('training_ready') is True and review_allows
