"""Turn CMS markup into plain lines, one sentence each, and compare two versions word by word."""
import difflib
import html
import re
from html.parser import HTMLParser

BLOCKS = {"p", "div", "br", "li", "ul", "ol", "tr", "table", "h1", "h2", "h3", "h4", "h5", "h6", "blockquote"}
SENTENCE = re.compile(r"(?<=[a-z0-9)\]][.;])\s+(?=[A-Z(])")
NUMBERING = re.compile(r"\(?(?:\d{1,2}|[A-Za-z]|[ivx]+)[.)]")
# CPT (American Medical Association) and CDT (American Dental Association) codes may not be republished.
CODE = re.compile(r"\b(?:\d{4}[TFUM]|D\d{4})\b")
FIVE = re.compile(r"(?<![\d,.$/])(?<!CAG-)\b\d{5}\b(?![,./]\d|-\d{4}\b)")
ANY_FIVE = re.compile(r"(?<![\d.$])\b\d{5}\b(?!,\d{3}\b|-\d{4}\b)")
CODING = re.compile(r"\b(CPT|codes?|HCPCS|procedures?)\b", re.I)
ZIP = re.compile(r"\b[A-Z]{2}\.?,?\s+$")
OTHER_NUMBER = re.compile(r"\b(FR|transmittal|change request|CR|contracts?|contractors?|contract numbers?)\W*$", re.I)
CITY_ZIP = re.compile(r",\s*[A-Z]{2}\.?\s+$")
HIDDEN = "[code]"
RUN = re.compile(r"\[code\](?:(?:\s*[,;/–-]\s*|\s+)(?:(?:and|or|through|to)\s+)?\[code\])+")
WORD = r"\w[\w'’-]*\s*|[^\w\s]\s*"
# A line such as "CPT code [code], Phonocardiogram with ECG lead" repeats the licensed description of the code.
# Real sentences about a code have a verb and must stay.
DESCRIPTION = re.compile(r"^((?:- )?CPT(?:-4)?®?(?: codes?)? \[code\])\s*[,:(–-](?!.*\b(?:is|are|was|were|be|must|should|may|will|can|when|if|not|only|effective|HCPCS)\b).*")
IN_BRACKETS = re.compile(r"(\[code\])\s*\((?![^()]*(?:HCPCS|\b[A-Z]\d{4}\b))[^()]*\)")


class _Lines(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.lines = [""]

    def handle_starttag(self, tag, attrs):
        if tag in BLOCKS:
            self.lines.append("- " if tag == "li" else "")
        elif tag in ("td", "th"):
            self.lines[-1] += "  "

    def handle_endtag(self, tag):
        if tag in BLOCKS:
            self.lines.append("")

    def handle_data(self, data):
        self.lines[-1] += re.sub(r"\s+", " ", data)


def hide_codes(text, strict=False, seen=None):
    """Remove licensed billing codes. HCPCS level II codes (a letter and four digits) are public and stay.
    Regional rules are full of codes, so there every five digit number goes unless it is clearly something else. The codes taken out are added to 'seen'."""
    seen = set() if seen is None else seen

    def four(match):
        seen.add(match[0])
        return HIDDEN

    text = CODE.sub(four, text)

    def five(match):
        before = text[max(0, match.start() - 120) : match.start()]
        if strict:
            keep = OTHER_NUMBER.search(before) or CITY_ZIP.search(before)
            if keep:
                return match[0]
            seen.add(match[0])
            return HIDDEN
        return HIDDEN if CODING.search(before) and not ZIP.search(before) else match[0]

    if not strict:
        return FIVE.sub(five, text)
    text = IN_BRACKETS.sub(r"\1", ANY_FIVE.sub(five, text))
    return RUN.sub(lambda run: f"[{run[0].count(HIDDEN)} codes]", text)


def clean_title(title):
    """Titles that name a CPT code sometimes repeat its licensed description in brackets after it."""
    hidden = hide_codes(" ".join(html.unescape(title).split()))
    return re.sub(r"(\[code\])\s*\(.*\)\s*$", r"\1", hidden)


def plain(markup, strict=False, seen=None):
    parser = _Lines()
    parser.feed(html.unescape(markup or ""))
    parser.close()
    lines = []
    for line in parser.lines:
        line = re.sub(r"\s+", " ", line.replace("\xa0", " ")).strip()
        if line and line != "-":
            for part in SENTENCE.split(DESCRIPTION.sub(r"\1", hide_codes(line, strict, seen))):
                if lines and NUMBERING.fullmatch(lines[-1]):
                    lines[-1] += " " + part
                else:
                    lines.append(part)
    return lines


def words(old, new):
    """Pieces of one changed line: (' ', same), ('-', removed), ('+', added)."""
    a, b = re.findall(WORD, old), re.findall(WORD, new)
    pieces = []
    matcher = difflib.SequenceMatcher(None, [x.strip() for x in a], [x.strip() for x in b], autojunk=False)
    for op, i, j, k, m in matcher.get_opcodes():
        if op == "equal":
            pieces.append((" ", "".join(b[k:m])))
        else:
            pieces += [(sign, "".join(part)) for sign, part in (("-", a[i:j]), ("+", b[k:m])) if part]
    return pieces


def _key(line):
    return re.sub(r"\W+", "", line).lower()


def compare(old, new):
    """Line by line. Each result is (kind, pieces) with kind 'same', 'edit', 'cut' or 'new'.
    Lines that differ only in spacing, case or punctuation count as the same."""
    result = []
    matcher = difflib.SequenceMatcher(None, [_key(x) for x in old], [_key(x) for x in new], autojunk=False)
    for op, i, j, k, m in matcher.get_opcodes():
        if op == "equal":
            result += [("same", [(" ", line)]) for line in new[k:m]]
            continue
        left, right = old[i:j], new[k:m]
        while left and right:
            if difflib.SequenceMatcher(None, left[0].split(), right[0].split()).ratio() > 0.45:
                result.append(("edit", words(left.pop(0), right.pop(0))))
            elif len(left) > len(right):
                result.append(("cut", [("-", left.pop(0))]))
            else:
                result.append(("new", [("+", right.pop(0))]))
        result += [("cut", [("-", line)]) for line in left] + [("new", [("+", line)]) for line in right]
    return result
