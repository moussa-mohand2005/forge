def second_largest(nums):
    uniq = []
    for n in nums:
        if n not in uniq:
            uniq.append(n)
    if len(uniq) < 2:
        return None
    biggest = None
    for n in uniq:
        if biggest is None or n > biggest:
            biggest = n
    second = None
    for n in uniq:
        if n != biggest:
            if second is None or n > second:
                second = n
    return second
