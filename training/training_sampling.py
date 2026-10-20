"""Train-only hierarchical square-root sampling, not semantic approval."""
import math

from training.eligibility import eligible_for_training


def canonical_language(value):
    value = str(value).strip().lower() if value else 'unknown'
    return {'py': 'python', 'js': 'javascript', 'ts': 'typescript', 'rb': 'ruby',
            '.cs': 'csharp', 'cs': 'csharp', 'c#': 'csharp', 'cpp': 'c++',
            'sh': 'shell', 'bash': 'shell', 'golang': 'go'}.get(value, value or 'unknown')


def build_sampling_plan(profile, seed=42):
    if type(seed) is not int:
        raise ValueError('Seed must be an integer')
    tasks = {}
    for name, data in profile['datasets'].items():
        train = data['splits']['train']
        counts = [train[k] for k in ('records', 'eligible_flag_true', 'not_approved')]
        if any(type(n) is not int or n < 0 for n in counts) or counts[2] or counts[0] != counts[1]:
            raise ValueError('Invalid or unapproved Train counts')
        languages = {}
        for language, count in train['languages'].items():
            if type(count) is not int or count < 0:
                raise ValueError('Invalid language count')
            key = canonical_language(language)
            languages[key] = languages.get(key, 0) + count
        if sum(languages.values()) != counts[0]:
            raise ValueError('Language counts do not match Train inventory')
        denominator = sum(math.sqrt(n) for n in languages.values())
        tasks[name] = {'records': counts[0], 'probability': 0.0,
                       'languages': {key: {'records': n, 'probability': math.sqrt(n) / denominator}
                                     for key, n in languages.items() if n}}
    denominator = sum(math.sqrt(task['records']) for task in tasks.values())
    if not denominator:
        raise ValueError('Empty eligible training inventory')
    for task in tasks.values():
        task['probability'] = math.sqrt(task['records']) / denominator
    return {'source_manifest_sha256': profile['source_manifest_sha256'], 'seed': seed,
            'training_approved': False, 'replacement': True,
            'formula': 'p(task) proportional to sqrt(n); p(language|task) proportional to sqrt(n); row weight = p(task)*p(language|task)/n(bucket)',
            'tasks': tasks}


def example_weight(plan, dataset, row):
    if row.get('split') != 'train' or not eligible_for_training(row):
        raise ValueError('Sampling is restricted to eligible Train rows')
    metadata = row.get('metadata') or {}
    language = canonical_language(metadata.get('language') or metadata.get('programming_language') or metadata.get('lang'))
    try:
        task = plan['tasks'][dataset]
        bucket = task['languages'][language]
    except KeyError as exc:
        raise ValueError('Unknown task/language sampling bucket') from exc
    return task['probability'] * bucket['probability'] / bucket['records']
