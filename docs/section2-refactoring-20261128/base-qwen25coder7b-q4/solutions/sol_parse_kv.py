def parse_kv(text):
    result = {}
    for part in text.split(';'):
        if part.strip():
            key, value = part.split('=', 1)
            result[key.strip()] = value.strip()
    return result
