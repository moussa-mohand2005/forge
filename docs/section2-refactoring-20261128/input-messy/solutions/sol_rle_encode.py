def rle_encode(s):
    if s == "":
        return ""
    output = ""
    count = 0
    previous = None
    for ch in s:
        if previous == None:
            previous = ch
            count = 1
        elif ch == previous:
            count = count + 1
        else:
            output = output + previous + str(count)
            previous = ch
            count = 1
    output = output + previous + str(count)
    return output
