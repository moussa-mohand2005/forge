def clamp(x, lo, hi):
    result = None
    if x < lo:
        result = lo
    else:
        if x > hi:
            result = hi
        else:
            if x >= lo and x <= hi:
                result = x
    return result
