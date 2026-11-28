def rle_encode(s):
    if not s:
        return ""
    
    encoded = []
    count = 1
    previous = s[0]
    
    for ch in s[1:]:
        if ch == previous:
            count += 1
        else:
            encoded.append(previous + str(count))
            previous = ch
            count = 1
    
    encoded.append(previous + str(count))
    return ''.join(encoded)
