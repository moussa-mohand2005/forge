def parse_kv(text):
    result = {}
    parts = text.split(";")
    for p in parts:
        if p.strip() != "":
            if "=" in p:
                pieces = p.split("=", 1)
                key = pieces[0]
                key = key.strip()
                value = pieces[1]
                value = value.strip()
                result[key] = value
    return result
