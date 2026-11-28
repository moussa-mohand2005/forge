def merge_intervals(intervals):
    if len(intervals) == 0:
        return []
    data = []
    for item in intervals:
        data.append([item[0], item[1]])
    data.sort(key=lambda t: t[0])
    out = []
    current = data[0]
    i = 1
    while i < len(data):
        nxt = data[i]
        if nxt[0] <= current[1]:
            if nxt[1] > current[1]:
                current = [current[0], nxt[1]]
            else:
                current = [current[0], current[1]]
        else:
            out.append(current)
            current = nxt
        i = i + 1
    out.append(current)
    return out
