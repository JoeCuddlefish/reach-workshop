"""JSON with comments: // and /* */ comments and trailing commas, as VS Code's "JSON with Comments" allows.

strip() blanks them out (keeping every newline and column), so json.loads error positions still match
the file. Text inside strings is never touched.
"""


def strip(text):
    out = list(text)
    i, n = 0, len(text)
    last_comma = None  # index of a comma that may turn out to be trailing
    while i < n:
        c = text[i]
        if c == '"':
            last_comma = None
            i += 1
            while i < n and text[i] != '"':
                i += 2 if text[i] == "\\" else 1
            i += 1
        elif c == "/" and i + 1 < n and text[i + 1] == "/":
            while i < n and text[i] != "\n":
                out[i] = " "
                i += 1
        elif c == "/" and i + 1 < n and text[i + 1] == "*":
            end = text.find("*/", i + 2)
            end = n if end < 0 else end + 2
            for j in range(i, end):
                if out[j] not in "\r\n":
                    out[j] = " "
            i = end
        elif c == ",":
            last_comma = i
            i += 1
        elif c in "}]":
            if last_comma is not None:
                out[last_comma] = " "
            last_comma = None
            i += 1
        else:
            if not c.isspace():
                last_comma = None
            i += 1
    return "".join(out)


def loads(text):
    import json
    return json.loads(strip(text))
