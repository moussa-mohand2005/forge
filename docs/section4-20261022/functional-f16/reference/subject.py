def clamp(value, low, high):
    if low > high:
        raise ValueError()
    return max(low, min(value, high))
