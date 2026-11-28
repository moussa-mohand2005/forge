def parse_kv(text):
    return {k.strip(): v.strip() for k, v in (pair.split('=') for pair in text.split(';') if '=' in pair)}
