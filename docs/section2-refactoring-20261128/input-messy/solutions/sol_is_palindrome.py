def is_palindrome(s):
    chars = []
    for i in range(0, len(s)):
        c = s[i]
        if c.isalnum() == True:
            chars.append(c.lower())
    ok = True
    for i in range(0, len(chars)):
        if chars[i] != chars[len(chars) - 1 - i]:
            ok = False
    if ok == True:
        return True
    else:
        return False
