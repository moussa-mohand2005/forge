def flatten(items):
    result = []
    stack = [iter(items)]
    while len(stack) > 0:
        try:
            item = next(stack[-1])
            if type(item) == list:
                stack.append(iter(item))
            else:
                result.append(item)
        except StopIteration:
            stack.pop()
    return result
