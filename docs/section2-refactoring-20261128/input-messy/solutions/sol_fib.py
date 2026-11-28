def fib(n):
    if n == 0:
        return 0
    if n == 1:
        return 1
    a = 0
    b = 1
    count = 1
    while True:
        if count == n:
            break
        temp = a + b
        a = b
        b = temp
        count = count + 1
    return b
