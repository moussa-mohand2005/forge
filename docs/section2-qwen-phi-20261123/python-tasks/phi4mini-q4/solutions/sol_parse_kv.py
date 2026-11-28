def parse_kv(text):
    pairs = text.split(';')
    result = {}
    for pair in pairs:
        if pair.strip():
            key, value = pair.split('=')
            result[key.strip()] = value.strip()
    return result
