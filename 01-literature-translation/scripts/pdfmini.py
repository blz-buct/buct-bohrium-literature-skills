# -*- coding: utf-8 -*-
"""pdfmini — dependency-free PDF text/layout extraction.

Design goals (mirrors the contest rubric):
  提得全 complete  : every glyph run, captions and footnotes included
  排得对 order     : column-aware reading order, no cross-column splicing
  拆得清 structure : section hierarchy, table rows/cols, equation numbers
  核得回 evidence  : every emitted item carries page + block id (p07-b012)

Only the Python standard library is used (zlib + re). Unreadable content is
reported in `missing`, never guessed.
"""
import hashlib
import re
import struct
import zlib

WS = b" \t\r\n\f\x00"
DELIM = b"()<>[]{}/%"


# ---------------------------------------------------------------- object model
class Ref(object):
    __slots__ = ("num",)

    def __init__(self, num):
        self.num = num

    def __repr__(self):
        return "Ref(%d)" % self.num


class Name(str):
    pass


class Op(str):
    pass


_WS_RE = re.compile(rb"[ \t\r\n\f\x00]+")
_CMT_RE = re.compile(rb"%[^\r\n]*")
_NAME_RE = re.compile(rb"/[^ \t\r\n\f\x00()<>\[\]{}/%]*")
_WORD_RE = re.compile(rb"[^ \t\r\n\f\x00()<>\[\]{}/%]+")
_HEX_RE = re.compile(rb"<([0-9A-Fa-f \t\r\n\f\x00]*)>")
_NAME_HEX_RE = re.compile(rb"#([0-9A-Fa-f]{2})")
_STR_RUN = re.compile(rb"[^\\()]+")


class Lexer(object):
    """Tokenizer for PDF object syntax (also used for content streams).

    Regex-driven: the per-character slicing version spent most of its time in
    the Python loop (a 10-page IEEE paper needed 4M token() calls).
    """

    def __init__(self, data, pos=0):
        self.d = data
        self.p = pos

    def skip(self):
        d, n, p = self.d, len(self.d), self.p
        # fast path: most tokens are preceded by exactly one space or none
        while p < n:
            c = d[p]
            if c in b" \t\r\n\f\x00":
                p += 1
                continue
            if c == 37:  # '%'
                m = _CMT_RE.match(d, p)
                p = m.end() if m else p + 1
                continue
            break
        self.p = p

    def token(self):
        self.skip()
        d, n = self.d, len(self.d)
        p = self.p
        if p >= n:
            raise EOFError
        c = d[p]
        if c == 47:  # /
            m = _NAME_RE.match(d, p)
            raw = m.group()[1:] if m else b""
            self.p = m.end() if m else p + 1
            if b"#" in raw:
                raw = _NAME_HEX_RE.sub(lambda mm: bytes([int(mm.group(1), 16)]), raw)
            return Name(raw.decode("latin-1"))
        if c == 40:  # (
            return self._literal()
        if c == 60:  # <
            if d[p:p + 2] == b"<<":
                self.p = p + 2
                return Op("<<")
            m = _HEX_RE.match(d, p)
            if m:
                hexs = re.sub(rb"[^0-9A-Fa-f]", b"", m.group(1))
                self.p = m.end()
            else:
                e = d.find(b">", p + 1)
                if e < 0:
                    e = n
                hexs = re.sub(rb"[^0-9A-Fa-f]", b"", d[p + 1:e])
                self.p = min(e + 1, n)
            if len(hexs) % 2:
                hexs += b"0"
            return bytes.fromhex(hexs.decode("ascii"))
        if c == 62:  # >
            if d[p:p + 2] == b">>":
                self.p = p + 2
                return Op(">>")
            self.p = p + 1
            return Op(">")
        if c == 91:  # [
            self.p = p + 1
            return Op("[")
        if c == 93:  # ]
            self.p = p + 1
            return Op("]")
        if c in (123, 125):  # { }
            self.p = p + 1
            return Op(chr(c))
        m = _WORD_RE.match(d, p)
        if not m:
            self.p = p + 1
            return Op(chr(c))
        raw = m.group()
        self.p = m.end()
        try:
            if b"." in raw:
                return float(raw)
            return int(raw)
        except ValueError:
            return Op(raw.decode("latin-1"))

    def _literal(self):
        d, n = self.d, len(self.d)
        p = self.p + 1
        out = bytearray()
        depth = 1
        while p < n:
            c = d[p]
            if c == 92:  # backslash
                p += 1
                if p >= n:
                    break
                e = d[p]
                if e in b"nrtbf":
                    out += {110: b"\n", 114: b"\r", 116: b"\t", 98: b"\b", 102: b"\f"}[e]
                    p += 1
                elif 48 <= e <= 55:
                    oct_s = bytearray()
                    k = 0
                    while k < 3 and p < n and 48 <= d[p] <= 55:
                        oct_s.append(d[p])
                        p += 1
                        k += 1
                    out.append(int(oct_s, 8) & 0xFF)
                elif e in (13, 10):
                    p += 1
                    if p < n and d[p] == 10:
                        p += 1
                else:
                    out.append(e)
                    p += 1
                continue
            if c == 40:  # (
                depth += 1
            elif c == 41:  # )
                depth -= 1
                if depth == 0:
                    p += 1
                    break
            m = _STR_RUN.match(d, p)
            if m:
                out += m.group()
                p = m.end()
                continue
            out.append(c)
            p += 1
        self.p = p
        return bytes(out)


def parse_obj(lex):
    """Parse one object (dict/array/num/str/ref) from the lexer."""
    t = lex.token()
    if isinstance(t, Op):
        if t == "<<":
            d = {}
            while True:
                k = lex.token()
                if isinstance(k, Op) and k == ">>":
                    return d
                if not isinstance(k, Name):
                    continue
                d[str(k)] = parse_obj(lex)
        if t == "[":
            arr = []
            while True:
                save = lex.p
                nxt = lex.token()
                if isinstance(nxt, Op) and nxt == "]":
                    return arr
                lex.p = save
                arr.append(parse_obj(lex))
        return t
    if isinstance(t, int):
        save = lex.p
        try:
            t2 = lex.token()
            t3 = lex.token()
        except EOFError:
            lex.p = save
            return t
        if isinstance(t2, int) and isinstance(t3, Op) and t3 == "R":
            return Ref(t)
        lex.p = save
    return t


# ------------------------------------------------------------------- document
_PAD = bytes([
    0x28, 0xBF, 0x4E, 0x5E, 0x4E, 0x75, 0x8A, 0x41, 0x64, 0x00, 0x4E, 0x56,
    0xFF, 0xFA, 0x01, 0x08, 0x2E, 0x2E, 0x00, 0xB6, 0xD0, 0x68, 0x3E, 0x80,
    0x2F, 0x0C, 0xA9, 0xFE, 0x64, 0x53, 0x69, 0x7A])


def _rc4(key, data):
    s = list(range(256))
    j = 0
    klen = len(key) or 1
    for i in range(256):
        j = (j + s[i] + key[i % klen]) & 0xFF
        s[i], s[j] = s[j], s[i]
    out = bytearray(len(data))
    i = j = 0
    for k, ch in enumerate(data):
        i = (i + 1) & 0xFF
        j = (j + s[i]) & 0xFF
        s[i], s[j] = s[j], s[i]
        out[k] = ch ^ s[(s[i] + s[j]) & 0xFF]
    return bytes(out)


class _Encryption(object):
    """Standard security handler, revisions 2-3 (RC4), empty user password.

    Chinese e-journal PDFs are routinely RC4-128 encrypted with an empty user
    password: every string and stream is ciphertext, so a parser that ignores
    /Encrypt sees only noise - and often crashes while tokenising it.
    """

    def __init__(self, enc, file_id):
        self.v = int(enc.get("V", 0) or 0)
        self.r = int(enc.get("R", 2) or 2)
        self.n = int(enc.get("Length", 40) or 40) // 8
        self.o = enc.get("O") or b""
        self.p = int(enc.get("P", 0) or 0)
        self.id0 = file_id or b""
        self.key = self._key()

    def _key(self):
        if self.v not in (1, 2):
            raise ValueError("unsupported encryption revision")
        n = max(5, min(self.n, 16))
        p = self.p if self.p < 2 ** 31 else self.p - 2 ** 32
        buf = _PAD + self.o[:32] + struct.pack("<i", p) + self.id0
        k = hashlib.md5(buf).digest()
        if self.r >= 3:
            for _ in range(50):
                k = hashlib.md5(k[:n]).digest()
        return k[:n]

    def obj_key(self, num, gen=0):
        # object/gen numbers enter the hash as their LOW three/two bytes
        ext = self.key + struct.pack("<i", num)[:3] + struct.pack("<i", gen)[:2]
        return hashlib.md5(ext).digest()[:min(len(self.key) + 5, 16)]

    def decrypt(self, num, gen, data):
        try:
            return _rc4(self.obj_key(num, gen), data)
        except Exception:
            return data


class PDF(object):
    def __init__(self, path):
        with open(path, "rb") as fh:
            self.data = fh.read()
        self.objs = {}
        self.enc = None
        self._scan_objects()
        self.enc = self._setup_encryption()
        if self.enc is not None:
            self._decrypt_object_strings()
        self._expand_objstm()

    def _decrypt_object_strings(self):
        """Decrypt string values inside every object dict (not just streams).

        Font metadata (CIDSystemInfo /Ordering, /Encoding names, /FontDescriptor
        strings) is encrypted too; leaving it as ciphertext loses the CJK
        ordering information the decoder needs.
        """
        skip = getattr(self, "_enc_num", None)
        for num, (obj, raw) in list(self.objs.items()):
            if num == skip or not isinstance(obj, dict):
                continue
            self.objs[num] = (self._decrypt_value(obj, num), raw)

    def _decrypt_value(self, value, num, depth=0):
        if depth > 8:
            return value
        if isinstance(value, bytes):
            return self.enc.decrypt(num, 0, value)
        if isinstance(value, dict):
            return {k: self._decrypt_value(v, num, depth + 1) for k, v in value.items()}
        if isinstance(value, list):
            return [self._decrypt_value(v, num, depth + 1) for v in value]
        return value

    def _setup_encryption(self):
        enc = None
        for num, (obj, raw) in self.objs.items():
            if isinstance(obj, dict) and str(obj.get("Filter", "")) == "Standard" and "O" in obj:
                enc = obj
                self._enc_num = num
                break
        if enc is None:
            return None
        fid = b""
        m = re.search(rb"/ID\s*\[\s*<([0-9A-Fa-f\s]+)>", self.data)
        if m:
            try:
                fid = bytes.fromhex(re.sub(rb"\s+", b"", m.group(1)).decode("ascii"))
            except Exception:
                fid = b""
        try:
            return _Encryption(enc, fid)
        except Exception:
            return None

    def _raw_for(self, num, raw):
        if raw is not None and self.enc is not None and num != getattr(self, "_enc_num", None):
            return self.enc.decrypt(num, 0, raw)
        return raw

    # --- object discovery (regex scan, robust against broken xref) -----------
    def _scan_objects(self):
        d = self.data
        for m in re.finditer(rb"(?<![0-9])(\d+)\s+(\d+)\s+obj\b", d):
            num = int(m.group(1))
            start = m.end()
            end = d.find(b"endobj", start)
            if end < 0:
                continue
            body = d[start:end]
            sm = re.search(rb"stream\r?\n", body)
            if sm:
                head = body[:sm.start()]
                raw = body[sm.end():]
                em = raw.rfind(b"endstream")
                if em >= 0:
                    raw = raw[:em]
                if raw.endswith(b"\r\n"):
                    raw = raw[:-2]
                elif raw.endswith(b"\n") or raw.endswith(b"\r"):
                    raw = raw[:-1]
            else:
                head, raw = body, None
            try:
                obj = parse_obj(Lexer(head))
            except Exception:
                obj = {}
            if not isinstance(obj, dict):
                obj = {}
            self.objs[num] = (obj, raw)

    def _expand_objstm(self):
        for num, (obj, raw) in list(self.objs.items()):
            if obj.get("Type") != "ObjStm" or raw is None:
                continue
            try:
                data = self.decode_stream(obj, self._raw_for(num, raw))
            except Exception:
                continue
            n = obj.get("N", 0)
            first = obj.get("First", 0)
            lex = Lexer(data)
            pairs = []
            for _ in range(n):
                try:
                    a, b = lex.token(), lex.token()
                except EOFError:
                    break
                pairs.append((a, b))
            for idx, off in pairs:
                try:
                    sub = parse_obj(Lexer(data, first + off))
                except Exception:
                    continue
                if isinstance(sub, dict) and idx not in self.objs:
                    self.objs[idx] = (sub, None)

    def resolve(self, o):
        seen = 0
        while isinstance(o, Ref) and seen < 32:
            o = self.objs.get(o.num, ({}, None))[0]
            seen += 1
        return o

    def stream_of(self, ref_or_dict):
        if isinstance(ref_or_dict, Ref):
            num = ref_or_dict.num
            d, raw = self.objs.get(num, ({}, None))
            raw = self._raw_for(num, raw)
        else:
            d, raw = ref_or_dict, None
        return d, raw

    def decode_stream(self, obj, raw):
        if raw is None:
            return b""
        filters = self.resolve(obj.get("Filter"))
        if filters is None:
            return raw
        if not isinstance(filters, list):
            filters = [filters]
        data = raw
        for f in filters:
            f = str(self.resolve(f))
            if f in ("FlateDecode", "Fl"):
                try:
                    data = zlib.decompress(data)
                except Exception:
                    try:
                        data = zlib.decompressobj().decompress(data)
                    except Exception:
                        return b""
                parms = self.resolve(obj.get("DecodeParms"))
                if isinstance(parms, dict) and parms.get("Predictor", 1) >= 10:
                    data = _unpredict(data, parms)
            elif f in ("ASCIIHexDecode", "AHx"):
                hexs = re.sub(rb"[^0-9A-Fa-f]", b"", data.split(b">")[0])
                if len(hexs) % 2:
                    hexs += b"0"
                data = bytes.fromhex(hexs.decode("ascii"))
            elif f in ("ASCII85Decode", "A85"):
                data = _a85(data)
            else:
                return b""
        return data

    # --- page tree -----------------------------------------------------------
    def pages(self):
        root = None
        for num, (obj, _raw) in self.objs.items():
            if obj.get("Type") == "Catalog":
                root = obj
                break
        out = []
        if root is not None:
            self._walk(self.resolve(root.get("Pages")), {}, out)
        if not out:  # fallback: any object with /Type /Page
            for num in sorted(self.objs):
                obj = self.objs[num][0]
                if obj.get("Type") == "Page":
                    out.append(obj)
        return out

    def _walk(self, node, inherited, out):
        if not isinstance(node, dict):
            return
        inh = dict(inherited)
        if "Resources" in node:
            inh["Resources"] = node["Resources"]
        kids = self.resolve(node.get("Kids"))
        if node.get("Type") == "Pages" or isinstance(kids, list):
            for k in kids or []:
                self._walk(self.resolve(k), inh, out)
        else:
            page = dict(node)
            if "Resources" not in page and "Resources" in inh:
                page["Resources"] = inh["Resources"]
            out.append(page)

    def page_content(self, page):
        c = page.get("Contents")
        c = self.resolve(c)
        if isinstance(c, list):
            parts = []
            for item in c:
                d, raw = self.stream_of(item)
                parts.append(self.decode_stream(d, raw))
            return b"\n".join(parts)
        if isinstance(c, dict):
            _d, raw = self.stream_of(page.get("Contents"))
            return self.decode_stream(c, raw)
        return b""


def _unpredict(data, parms):
    pred = parms.get("Predictor", 1)
    if pred < 10:
        return data
    cols = parms.get("Columns", 1)
    colors = parms.get("Colors", 1)
    bpc = parms.get("BitsPerComponent", 8)
    bpp = max(1, colors * bpc // 8)
    row = cols * colors * bpc // 8
    out = bytearray()
    prev = bytearray(row)
    i = 0
    while i + row < len(data) + 1 and i < len(data):
        ft = data[i]
        cur = bytearray(data[i + 1:i + 1 + row])
        i += 1 + row
        if ft == 1:
            for j in range(bpp, len(cur)):
                cur[j] = (cur[j] + cur[j - bpp]) & 0xFF
        elif ft == 2:
            for j in range(len(cur)):
                cur[j] = (cur[j] + prev[j]) & 0xFF
        elif ft == 3:
            for j in range(len(cur)):
                left = cur[j - bpp] if j >= bpp else 0
                cur[j] = (cur[j] + ((left + prev[j]) >> 1)) & 0xFF
        elif ft == 4:
            for j in range(len(cur)):
                a = cur[j - bpp] if j >= bpp else 0
                b = prev[j]
                cc = prev[j - bpp] if j >= bpp else 0
                p = a + b - cc
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - cc)
                pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else cc)
                cur[j] = (cur[j] + pr) & 0xFF
        out += cur
        prev = cur
    return bytes(out)


def _a85(data):
    data = re.sub(rb"\s", b"", data)
    if data.startswith(b"<~"):
        data = data[2:]
    data = data.split(b"~>")[0]
    out = bytearray()
    group = []
    for ch in data:
        if ch == 0x7A and not group:  # 'z'
            out += b"\0\0\0\0"
            continue
        group.append(ch - 33)
        if len(group) == 5:
            n = 0
            for g in group:
                n = n * 85 + g
            out += n.to_bytes(4, "big")
            group = []
    if group:
        k = len(group)
        group += [84] * (5 - k)
        n = 0
        for g in group:
            n = n * 85 + g
        out += n.to_bytes(4, "big")[:k - 1]
    return bytes(out)


# ------------------------------------------------------------------ font/cmap
def _parse_tounicode(data):
    """Return {code:int -> str} from a ToUnicode CMap stream."""
    table = {}
    for m in re.finditer(rb"beginbfchar(.*?)endbfchar", data, re.S):
        for pair in re.finditer(rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", m.group(1)):
            src = int(pair.group(1), 16)
            dst = pair.group(2)
            table[src] = _utf16(dst)
    for m in re.finditer(rb"beginbfrange(.*?)endbfrange", data, re.S):
        body = m.group(1)
        for rng in re.finditer(
                rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*(<([0-9A-Fa-f]+)>|\[(.*?)\])", body, re.S):
            lo = int(rng.group(1), 16)
            hi = int(rng.group(2), 16)
            if rng.group(4):
                base = rng.group(4)
                start = int(base[-4:], 16) if len(base) > 4 else int(base, 16)
                prefix = base[:-4] if len(base) > 4 else ""
                for i in range(lo, min(hi, lo + 512) + 1):
                    table[i] = _utf16(prefix + ("%04X" % (start + i - lo)).encode())
            elif rng.group(5):
                items = re.findall(rb"<([0-9A-Fa-f]+)>", rng.group(5))
                for i, it in enumerate(items):
                    table[lo + i] = _utf16(it)
    return table


def _utf16(hexbytes):
    try:
        return bytes.fromhex(hexbytes.decode()).decode("utf-16-be", "ignore")
    except Exception:
        return ""


# AFM advance widths (1/1000 em) for the standard Latin set of the two font
# families that dominate scientific PDFs. Subset fonts frequently ship without
# /Widths, and falling back to a flat 0.5em makes every line too long, which is
# what hides two-column gutters and corrupts reading order.
_TIMES_W = {
    " ": 250, "!": 333, '"': 408, "#": 500, "$": 500, "%": 833, "&": 778,
    "'": 333, "(": 333, ")": 333, "*": 500, "+": 564, ",": 250, "-": 333,
    ".": 250, "/": 278, ":": 278, ";": 278, "<": 564, "=": 564, ">": 564,
    "?": 444, "@": 921, "[": 333, "\\": 278, "]": 333, "^": 469, "_": 500,
    "`": 333, "{": 480, "|": 200, "}": 480, "~": 541,
    "A": 722, "B": 667, "C": 667, "D": 722, "E": 611, "F": 556, "G": 722,
    "H": 722, "I": 333, "J": 389, "K": 722, "L": 611, "M": 889, "N": 722,
    "O": 722, "P": 556, "Q": 722, "R": 667, "S": 556, "T": 611, "U": 722,
    "V": 722, "W": 944, "X": 722, "Y": 722, "Z": 611,
    "a": 444, "b": 500, "c": 444, "d": 500, "e": 444, "f": 333, "g": 500,
    "h": 500, "i": 278, "j": 278, "k": 500, "l": 278, "m": 778, "n": 500,
    "o": 500, "p": 500, "q": 500, "r": 333, "s": 389, "t": 278, "u": 500,
    "v": 500, "w": 722, "x": 500, "y": 500, "z": 444,
}
_HELV_W = {
    " ": 278, "!": 278, '"': 355, "#": 556, "$": 556, "%": 889, "&": 667,
    "'": 191, "(": 333, ")": 333, "*": 389, "+": 584, ",": 278, "-": 333,
    ".": 278, "/": 278, ":": 278, ";": 278, "<": 584, "=": 584, ">": 584,
    "?": 556, "@": 1015, "[": 278, "\\": 278, "]": 278, "^": 469, "_": 556,
    "`": 333, "{": 334, "|": 260, "}": 334, "~": 584,
    "A": 667, "B": 667, "C": 722, "D": 722, "E": 667, "F": 611, "G": 778,
    "H": 722, "I": 278, "J": 500, "K": 667, "L": 556, "M": 833, "N": 722,
    "O": 778, "P": 667, "Q": 778, "R": 722, "S": 667, "T": 611, "U": 722,
    "V": 667, "W": 944, "X": 667, "Y": 667, "Z": 611,
    "a": 556, "b": 556, "c": 500, "d": 556, "e": 556, "f": 278, "g": 556,
    "h": 556, "i": 222, "j": 222, "k": 500, "l": 222, "m": 833, "n": 556,
    "o": 556, "p": 556, "q": 556, "r": 333, "s": 500, "t": 278, "u": 556,
    "v": 500, "w": 722, "x": 500, "y": 500, "z": 500,
}


def _guess_widths(base):
    """Pick a width table from the BaseFont name (NimbusRom = Times clone)."""
    b = (base or "").lower()
    if any(k in b for k in ("courier", "mono")):
        return None
    if any(k in b for k in ("times", "nimbusrom", "roman", "georgia", "serif")):
        table = _TIMES_W
    elif any(k in b for k in ("helv", "arial", "nimbussan", "sans", "verdana")):
        table = _HELV_W
    else:
        return None
    out = {}
    for ch, w in table.items():
        out[ord(ch)] = w / 1000.0
    for d in range(10):
        out[ord(str(d))] = 0.5
    return out


def _cjk_codec(encoding_name, ordering):
    """Python codec for CJK fonts that carry no /ToUnicode, or None.

    Chinese journal PDFs (CNKI especially) embed predefined CMaps such as
    /GBK-EUC-H and put raw GBK bytes in the content stream.  Decoding those
    bytes as UTF-16 produces mojibake like "͚ ప ⫲", so the CMap name and the
    CIDSystemInfo ordering are mapped back to a codec.
    """
    name = (encoding_name or "").upper()
    order = (ordering or "").upper()
    if "UCS2" in name or "UTF16" in name:
        return None
    if any(k in name for k in ("GBK", "GB-EUC", "GBT", "GBPC")) or order.startswith("GB"):
        return "gb18030"
    if any(k in name for k in ("B5", "ETEN", "CNS-EUC")) or order.startswith("CNS"):
        return "big5"
    if any(k in name for k in ("RKSJ", "EUC-H", "90MS")) or order.startswith("JAPAN"):
        return "cp932"
    if any(k in name for k in ("KSC", "UHC")) or order.startswith("KOREA"):
        return "cp949"
    return None


def _looks_textual(text):
    """True when a decoded string reads like real text, not code-point noise."""
    if not text:
        return False
    good = bad = 0
    for ch in text:
        cp = ord(ch)
        if 0x4E00 <= cp <= 0x9FFF or 0x3400 <= cp <= 0x4DBF or 0x3000 <= cp <= 0x303F \
                or 0xFF00 <= cp <= 0xFF60 or 32 <= cp < 127:
            good += 1
        elif ch.isspace():
            good += 1
        else:
            bad += 1
    return good >= 0.75 * (good + bad) and len(text) > 0


def _decode_cjk_guess(data):
    """Best-effort decode of 2-byte CJK codes; None when nothing reads as text.

    Identity-H fonts without /ToUnicode cannot be mapped back to Unicode at
    all; returning None makes the caller report the text as missing instead of
    emitting mojibake.
    """
    candidates = []
    for codec in ("gb18030", "utf-16-be", "big5"):
        try:
            candidates.append(data.decode(codec, "replace"))
        except Exception:
            continue
    best = None
    best_score = 0.0
    for cand in candidates:
        if not cand:
            continue
        good = sum(1 for ch in cand
                   if 0x4E00 <= ord(ch) <= 0x9FFF or 32 <= ord(ch) < 127 or ch.isspace())
        score = good / float(len(cand))
        if score > best_score:
            best, best_score = cand, score
    if best is not None and best_score >= 0.75 and "\ufffd" not in best[:40]:
        return best
    return None


class Font(object):
    def __init__(self, pdf, ref):
        self.two_byte = False
        self.cmap = {}
        self.widths = {}
        self.default_width = 0.5
        self.encoding_name = ""
        self.ordering = ""
        self.unmappable = False
        d = pdf.resolve(ref if not isinstance(ref, dict) else ref)
        if not isinstance(d, dict):
            d = {}
        self.subtype = str(d.get("Subtype", ""))
        self.base = str(pdf.resolve(d.get("BaseFont")) or "")
        self.two_byte = self.subtype == "Type0"
        enc = d.get("Encoding")
        if isinstance(enc, str):
            self.encoding_name = enc.lstrip("/")
        elif isinstance(enc, dict):
            self.encoding_name = str(pdf.resolve(enc.get("CMapName")) or "").lstrip("/")
        tu = d.get("ToUnicode")
        if tu is not None:
            obj, raw = pdf.stream_of(tu)
            try:
                self.cmap = _parse_tounicode(pdf.decode_stream(obj, raw))
            except Exception:
                self.cmap = {}
        if not self.cmap and not self.two_byte and self.subtype == "Type1":
            self._standard = True
        desc = pdf.resolve(d.get("DescendantFonts"))
        if isinstance(desc, list) and desc:
            d2 = pdf.resolve(desc[0])
            if isinstance(d2, dict):
                info = pdf.resolve(d2.get("CIDSystemInfo"))
                if isinstance(info, dict):
                    self.ordering = str(pdf.resolve(info.get("Ordering")) or "")
                self.default_width = float(pdf.resolve(d2.get("DW", 1000)) or 1000) / 1000.0
                w = pdf.resolve(d2.get("W"))
                if isinstance(w, list):
                    self._parse_w(pdf, w)
        else:
            fc = pdf.resolve(d.get("FirstChar"))
            ws = pdf.resolve(d.get("Widths"))
            if isinstance(fc, int) and isinstance(ws, list):
                for i, wv in enumerate(ws):
                    wv = pdf.resolve(wv)
                    if isinstance(wv, (int, float)):
                        self.widths[fc + i] = float(wv) / 1000.0
        if not self.widths:
            guess = _guess_widths(self.base)
            if guess:
                self.widths = guess
        self.cjk_codec = _cjk_codec(self.encoding_name, self.ordering)
        if self.cjk_codec and not self.widths:
            self.default_width = 1.0

    def _parse_w(self, pdf, w):
        i = 0
        while i < len(w):
            first = pdf.resolve(w[i])
            if not isinstance(first, int):
                i += 1
                continue
            nxt = pdf.resolve(w[i + 1]) if i + 1 < len(w) else None
            if isinstance(nxt, list):
                for k, wv in enumerate(nxt):
                    wv = pdf.resolve(wv)
                    if isinstance(wv, (int, float)):
                        self.widths[first + k] = float(wv) / 1000.0
                i += 2
            elif i + 2 < len(w):
                last = nxt
                wv = pdf.resolve(w[i + 2])
                if isinstance(last, int) and isinstance(wv, (int, float)):
                    for c in range(first, min(last, first + 2000) + 1):
                        self.widths[c] = float(wv) / 1000.0
                i += 3
            else:
                break

    def decode(self, s):
        if isinstance(s, str):
            return s
        if not isinstance(s, (bytes, bytearray)):
            return ""
        if self.cmap:
            step = 2 if self.two_byte else 1
            out = []
            for i in range(0, len(s) - step + 1, step):
                code = int.from_bytes(s[i:i + step], "big")
                ch = self.cmap.get(code)
                if ch is None and step == 1:
                    ch = bytes([code]).decode("latin-1")
                out.append(ch or "")
            return "".join(out)
        if self.two_byte:
            if self.cjk_codec:
                try:
                    return s.decode(self.cjk_codec, "replace")
                except Exception:
                    pass
            guess = _decode_cjk_guess(s)
            if guess is not None:
                return guess
            self.unmappable = True
            return ""
        return s.decode("latin-1", "ignore")

    def glyphs(self, s):
        """(code, unicode-text) pairs, so advances use the *code*'s width.

        A subset font maps codes to unicode through /ToUnicode, and the unicode
        code point is unrelated to the width-table key. Decoding first and then
        looking widths up by ord(ch) therefore drifts on every glyph and
        overstates line length, which in turn hides two-column gutters.
        """
        if isinstance(s, str):
            for ch in s:
                yield ord(ch), ch
            return
        if not isinstance(s, (bytes, bytearray)):
            return
        if self.cmap:
            step = 2 if self.two_byte else 1
            for i in range(0, len(s) - step + 1, step):
                code = int.from_bytes(s[i:i + step], "big")
                ch = self.cmap.get(code)
                if ch is None and step == 1:
                    try:
                        ch = bytes([code]).decode("cp1252")
                    except Exception:
                        ch = ""
                yield code, (ch or "")
            return
        if self.two_byte:
            if self.cjk_codec:
                # variable-length CJK encoding: decode whole bytes, one glyph each
                for ch in self.decode(s):
                    yield ord(ch) & 0xFFFF, ch
                return
            for i in range(0, len(s) - 1, 2):
                code = int.from_bytes(s[i:i + 2], "big")
                self.unmappable = True
                yield code, ""
            return
        for b in s:
            yield b, bytes([b]).decode("latin-1", "ignore")

    def width(self, text, size):
        if not text:
            return 0.0
        w = 0.0
        for ch in text:
            w += self.widths.get(ord(ch), self.default_width)
        return w * size


# --------------------------------------------------------------- content run
class Span(object):
    __slots__ = ("x", "y", "x1", "size", "text", "font")

    def __init__(self, x, y, size, text, font):
        self.x, self.y, self.size, self.text, self.font = x, y, size, text, font
        self.x1 = x + (font.width(text, size) if font else 0.0)

    def __repr__(self):
        return "Span(%.1f,%.1f,%.1f,%r)" % (self.x, self.y, self.size, self.text[:30])


def _mul(m, n):
    a, b, c, d, e, f = m
    a2, b2, c2, d2, e2, f2 = n
    return (a * a2 + b * c2, a * b2 + b * d2,
            c * a2 + d * c2, c * b2 + d * d2,
            e * a2 + f * c2 + e2, e * b2 + f * d2 + f2)


def read_array(lex):
    """Read one array literal (lex is positioned just after '[')."""
    out = []
    depth = 1
    while True:
        t = lex.token()
        if isinstance(t, Op):
            if str(t) == "[":
                depth += 1
                out.append(read_array(lex))
                depth -= 1
                continue
            if str(t) == "]":
                depth -= 1
                if depth == 0:
                    return out
            continue
        out.append(t)


def skip_dict(lex):
    """Consume a << ... >> dictionary body (content streams rarely need it)."""
    depth = 1
    while depth > 0:
        t = lex.token()
        if isinstance(t, Op):
            if str(t) == "<<":
                depth += 1
            elif str(t) == ">>":
                depth -= 1


def extract_spans(pdf, page):
    res = pdf.resolve(page.get("Resources")) or {}
    fonts_d = pdf.resolve(res.get("Font")) or {}
    font_cache = {}

    def get_font(name):
        if name not in font_cache:
            font_cache[name] = Font(pdf, fonts_d.get(name))
        return font_cache[name]

    data = pdf.page_content(page)
    lex = Lexer(data)
    stack = []
    gs = {"ctm": (1, 0, 0, 1, 0, 0), "tm": (1, 0, 0, 1, 0, 0), "tlm": (1, 0, 0, 1, 0, 0),
          "font": None, "size": 12.0, "tc": 0.0, "tw": 0.0, "tz": 100.0, "tl": 0.0,
          "rise": 0.0, "tr": 0}
    spans = []
    while True:
        try:
            t = lex.token()
        except EOFError:
            break
        if not isinstance(t, Op):
            stack.append(t)
            continue
        op = str(t)
        if op == "[":
            stack.append(read_array(lex))
            continue
        if op == "<<":
            skip_dict(lex)
            stack.append({})
            continue
        if op == "]":
            continue
        if op == "q":
            stack_gs = dict(gs)
            gs["_stack"] = gs.get("_stack", [])
            gs["_stack"].append(stack_gs)
        elif op == "Q":
            st = gs.get("_stack") or []
            if st:
                prev = st.pop()
                prev["_stack"] = st
                gs = prev
        elif op == "cm" and len(stack) >= 6:
            gs["ctm"] = _mul(tuple(float(x) for x in stack[-6:]), gs["ctm"])
        elif op == "BT":
            gs["tm"] = gs["tlm"] = (1, 0, 0, 1, 0, 0)
        elif op == "Tf" and len(stack) >= 2:
            gs["font"] = get_font(str(stack[-2]))
            try:
                gs["size"] = float(stack[-1])
            except (TypeError, ValueError):
                pass
        elif op == "Td" and len(stack) >= 2:
            tx, ty = float(stack[-2]), float(stack[-1])
            gs["tlm"] = _mul((1, 0, 0, 1, tx, ty), gs["tlm"])
            gs["tm"] = gs["tlm"]
        elif op == "TD" and len(stack) >= 2:
            tx, ty = float(stack[-2]), float(stack[-1])
            gs["tl"] = -ty
            gs["tlm"] = _mul((1, 0, 0, 1, tx, ty), gs["tlm"])
            gs["tm"] = gs["tlm"]
        elif op == "Tm" and len(stack) >= 6:
            gs["tm"] = gs["tlm"] = tuple(float(x) for x in stack[-6:])
        elif op == "T*":
            gs["tlm"] = _mul((1, 0, 0, 1, 0, -gs["tl"]), gs["tlm"])
            gs["tm"] = gs["tlm"]
        elif op == "TL" and stack:
            gs["tl"] = float(stack[-1])
        elif op == "Tc" and stack:
            gs["tc"] = float(stack[-1])
        elif op == "Tw" and stack:
            gs["tw"] = float(stack[-1])
        elif op == "Tz" and stack:
            gs["tz"] = float(stack[-1])
        elif op == "Tr" and stack:
            gs["tr"] = int(float(stack[-1]))
        elif op == "Ts" and stack:
            gs["rise"] = float(stack[-1])
        elif op in ("Tj", "'", '"', "TJ"):
            if op == "'":
                gs["tlm"] = _mul((1, 0, 0, 1, 0, -gs["tl"]), gs["tlm"])
                gs["tm"] = gs["tlm"]
            if op == '"' and len(stack) >= 3:
                gs["tw"] = float(stack[-3])
                gs["tc"] = float(stack[-2])
            items = []
            if op == "TJ":
                arr = stack[-1] if stack else []
                if isinstance(arr, list):
                    items = arr
            else:
                items = [stack[-1]] if stack else []
            font = gs["font"]
            size = gs["size"]
            trm = _mul(gs["tm"], gs["ctm"])
            x, y = trm[4], trm[5] + gs["rise"]
            scale = (trm[2] ** 2 + trm[3] ** 2) ** 0.5 or 1.0
            eff = size * scale
            parts = []
            adv = 0.0
            for it in items:
                if isinstance(it, (int, float)):
                    shift = -float(it) / 1000.0 * eff
                    if shift > 0.16 * eff and parts and not parts[-1].endswith(" "):
                        parts.append(" ")
                        adv += shift
                    else:
                        adv += shift
                    continue
                text = font.decode(it) if font else ""
                if not text:
                    if font is not None and getattr(font, "unmappable", False) \
                            and it.strip():
                        pdf._unmappable_hit = True
                    continue
                parts.append(text)
                for code, ch in (font.glyphs(it) if font else [(ord(c), c) for c in text]):
                    if not ch:
                        continue
                    w = (font.widths.get(code, font.default_width) if font else 0.5)
                    adv += (w * eff + gs["tc"] + (gs["tw"] if ch == " " else 0.0)) * gs["tz"] / 100.0
            tb = "".join(parts)
            if tb.strip() and gs["tr"] not in (3, 7):
                sp = Span(x, y, eff, tb, font)
                sp.x1 = x + adv
                spans.append(sp)
        elif op in ("re", "m", "l"):
            pass
        stack = []
    return spans


def extract_rules(pdf, page):
    """Thin rects and stroked segments -> table rules: (x0,y0,x1,y1,horizontal?)"""
    data = pdf.page_content(page)
    lex = Lexer(data)
    stack = []
    ctm = (1, 0, 0, 1, 0, 0)
    gstack = []
    rules = []
    path = []
    cur = (0.0, 0.0)

    def dxy(px, py):
        return (px * ctm[0] + py * ctm[2] + ctm[4], px * ctm[1] + py * ctm[3] + ctm[5])

    def flush_stroke():
        for (ax, ay, bx, by) in path:
            bw, bh = abs(bx - ax), abs(by - ay)
            if bh <= 2.0 and bw >= 12:
                rules.append((min(ax, bx), min(ay, by) - 1, max(ax, bx), max(ay, by) + 1, True))
            elif bw <= 2.0 and bh >= 12:
                rules.append((min(ax, bx) - 1, min(ay, by), max(ax, bx) + 1, max(ay, by), False))

    while True:
        try:
            t = lex.token()
        except EOFError:
            break
        if not isinstance(t, Op):
            stack.append(t)
            continue
        op = str(t)
        if op == "[":
            stack.append(read_array(lex))
            continue
        if op == "<<":
            skip_dict(lex)
            continue
        if op == "]":
            continue
        if op == "cm" and len(stack) >= 6:
            ctm = _mul(tuple(float(x) for x in stack[-6:]), ctm)
        elif op == "q":
            gstack.append(ctm)
        elif op == "Q":
            if gstack:
                ctm = gstack.pop()
        elif op == "re" and len(stack) >= 4:
            x, y, w, h = (float(v) for v in stack[-4:])
            pts = [dxy(x, y), dxy(x + w, y), dxy(x, y + h), dxy(x + w, y + h)]
            xs = [p[0] for p in pts]
            ys = [p[1] for p in pts]
            bw, bh = max(xs) - min(xs), max(ys) - min(ys)
            if bh <= 3.0 and bw >= 12:
                rules.append((min(xs), min(ys), max(xs), max(ys), True))
            elif bw <= 3.0 and bh >= 12:
                rules.append((min(xs), min(ys), max(xs), max(ys), False))
            else:
                # a real rectangle: contribute its four edges as segments
                path.append((min(xs), min(ys), max(xs), min(ys)))
                path.append((min(xs), max(ys), max(xs), max(ys)))
                path.append((min(xs), min(ys), min(xs), max(ys)))
                path.append((max(xs), min(ys), max(xs), max(ys)))
        elif op == "m" and len(stack) >= 2:
            cur = dxy(float(stack[-2]), float(stack[-1]))
        elif op == "l" and len(stack) >= 2:
            nxt = dxy(float(stack[-2]), float(stack[-1]))
            path.append((cur[0], cur[1], nxt[0], nxt[1]))
            cur = nxt
        elif op in ("S", "s", "B", "b", "B*", "b*"):
            flush_stroke()
            path = []
        elif op in ("f", "F", "f*", "n"):
            path = []
        stack = []
    return rules


# ------------------------------------------------------------ line/block glue
class Line(object):
    __slots__ = ("page", "y", "size", "spans", "text", "x0", "x1")

    def __init__(self, page, y, size, spans):
        self.page, self.y, self.size = page, y, size
        self.spans = sorted(spans, key=lambda s: s.x)
        self.x0 = self.spans[0].x
        self.x1 = max(s.x1 for s in self.spans)
        self.text = _join_spans(self.spans)


def _join_spans(spans):
    out = []
    prev = None
    for s in spans:
        if prev is not None:
            gap = s.x - prev.x1
            if gap > 0.22 * max(s.size, 6) and not out[-1].endswith(" "):
                out.append(" ")
        out.append(s.text)
        prev = s
    return re.sub(r"[ \t]+", " ", "".join(out)).strip()


def page_gutters(spans, width):
    """The x that splits the page into columns, if there is one.

    Ragged text (references, abstracts) leaves the gutter partly covered, so an
    "empty vertical strip" test fails exactly where it matters. Instead pick the
    x that the fewest spans cross while both sides still hold a real share of
    the ink. A single-column page has no such x: equation numbers in the right
    margin leave too few spans on the right.
    """
    n = len(spans)
    if n < 8 or width <= 0:
        return []
    for share, cross_share, floor_need in ((0.15, 0.03, 4), (0.22, 0.14, 6)):
        need = max(floor_need, int(share * n))
        best = None
        for gx in range(int(0.25 * width), int(0.75 * width) + 1):
            left = sum(1 for s in spans if s.x1 <= gx)
            right = sum(1 for s in spans if s.x >= gx)
            if left < need or right < need:
                continue
            cross = n - left - right
            if best is None or cross < best[0]:
                best = (cross, gx)
        if best is not None and best[0] <= max(2, int(cross_share * n)):
            return [(float(best[1]) - 1.0, float(best[1]) + 1.0)]
    return []


def _straddles(gutters, x_left, x_right):
    for a, b in gutters:
        if x_left <= a + 1.5 and x_right >= b - 1.5:
            return True
    return False


def _gap_crosses_gutter(sp, gutters, min_gap=2.0, slack=8.0):
    """True when a real whitespace gap sits at a column gutter.

    A spanning element (paper title, masthead) is one contiguous run of text, so
    its spans only ever have hairline gaps.  Two columns glued onto one baseline
    leave a wide gap right at the gutter — that is the pattern to split on.
    """
    ordered = sorted(sp, key=lambda s: s.x)
    prev_x1 = None
    for s in ordered:
        if prev_x1 is not None:
            gap = s.x - prev_x1
            if gap >= min_gap:
                for a, b in gutters:
                    if prev_x1 <= a + slack and s.x >= b - slack:
                        return True
        prev_x1 = s.x1 if prev_x1 is None else max(prev_x1, s.x1)
    return False


def build_lines(pdf, page_index, spans=None):
    page = pdf.pages()[page_index]
    width = 612.0
    try:
        width = float(pdf.resolve(page.get("MediaBox"))[2])
    except Exception:
        pass
    if spans is None:
        spans = extract_spans(pdf, page)
        if getattr(pdf, "_unmappable_hit", False):
            if not getattr(pdf, "_unmappable_pages", None):
                pdf._unmappable_pages = {}
            pdf._unmappable_pages[page_index] = True
            pdf._unmappable_hit = False
    spans = [s for s in spans if s.text.strip()]
    spans.sort(key=lambda s: (-round(s.y, 1), s.x))
    lines = []
    for s in spans:
        placed = False
        for ln in lines[-6:]:
            if abs(ln.y - s.y) <= max(1.2, 0.33 * min(ln.size, s.size)):
                ln.spans.append(s)
                ln.y = (ln.y * (len(ln.spans) - 1) + s.y) / len(ln.spans)
                placed = True
                break
        if not placed:
            lines.append(Line(page_index, s.y, s.size, [s]))
    # a y-band can hold two columns; split at wide gaps and *always* at a page
    # gutter, because the gutter is often narrower than the 1.6x-size rule
    gutters = page_gutters(spans, width)
    split = []
    for ln in lines:
        sp = sorted(ln.spans, key=lambda s: s.x)
        # A band whose text runs continuously across the gutter is a spanning
        # element (paper title, masthead, full-width note) and must stay one
        # line; a band with a whitespace gap at the gutter is two columns glued
        # onto the same baseline and must be split.
        spanning = bool(gutters) and not _gap_crosses_gutter(sp, gutters)
        cur = [sp[0]]
        for s in sp[1:]:
            left = max(x.x1 for x in cur)
            gap = s.x - left
            wide = gap > 1.6 * max(ln.size, 6) and cur[-1].text.strip()
            if wide or (not spanning and _straddles(gutters, left, s.x)):
                split.append(Line(page_index, ln.y, ln.size, cur))
                cur = [s]
            else:
                cur.append(s)
        split.append(Line(page_index, ln.y, ln.size, cur))
    lines = split
    for ln in lines:
        ln.spans.sort(key=lambda s: s.x)
        ln.text = _join_spans(ln.spans)
        ln.x0 = ln.spans[0].x
        ln.x1 = max(x.x1 for x in ln.spans)
    lines.sort(key=lambda ln: -ln.y)
    return lines


def column_split(lines, width):
    """Column bands from real gutters.

    A gutter is a vertical strip that (almost) no line footprint crosses, with
    a meaningful share of the lines on both sides. Short lines are ignored for
    the share counts because equation numbers and page numbers sit in margins
    and would otherwise look like a second column.
    """
    if not lines:
        return []
    n = len(lines)
    min_share = max(2, int(round(0.25 * n)))
    max_cross = max(1, int(round(0.08 * n)))
    cuts = []
    prev = 0
    for step in range(1, 100):
        gx = width * step / 100.0
        left = sum(1 for ln in lines if ln.x1 <= gx + 2 and ln.x0 >= prev - 2)
        right = sum(1 for ln in lines if ln.x0 >= gx - 2)
        cross = sum(1 for ln in lines if ln.x0 < gx - 2 and ln.x1 > gx + 2)
        if left < min_share or right < min_share or cross > max_cross:
            continue
        if cuts and gx - cuts[-1] < 0.10 * width:
            continue
        cuts.append(gx)
        prev = gx
        if len(cuts) >= 3:
            break
    if not cuts:
        return [(0.0, width)]
    bounds = []
    start = 0.0
    for gx in cuts:
        bounds.append((start, gx))
        start = gx
    bounds.append((start, width))
    return bounds


def assign_columns(lines, bands):
    out = []
    for ln in lines:
        mid = (ln.x0 + ln.x1) / 2.0
        idx = 0
        for i, (a, b) in enumerate(bands):
            if a - 8 <= mid <= b + 8:
                idx = i
                break
        else:
            idx = min(range(len(bands)), key=lambda i: abs((bands[i][0] + bands[i][1]) / 2 - mid))
        out.append((idx, ln))
    return out


class Block(object):
    __slots__ = ("page", "idx", "lines", "kind", "bbox", "source")

    def __init__(self, page, idx, lines):
        self.page, self.idx, self.lines = page, idx, lines
        self.source = "text-layer"
        xs0 = min(l.x0 for l in lines)
        xs1 = max(l.x1 for l in lines)
        # lines only carry their baseline; give the block a real height so
        # overlap tests (tables, scan defects) are not degenerate
        ys0 = min(l.y - 0.80 * l.size for l in lines)
        ys1 = max(l.y + 0.25 * l.size for l in lines)
        self.bbox = (xs0, ys0, xs1, ys1)
        self.kind = "text"

    @property
    def text(self):
        return " ".join(l.text for l in self.lines).strip()

    @property
    def bid(self):
        return "p%02d-b%03d" % (self.page + 1, self.idx)


def _body_size(lines):
    weights = {}
    for ln in lines:
        key = round(ln.size, 1)
        weights[key] = weights.get(key, 0) + len(ln.text)
    if not weights:
        return 10.0
    return max(weights.items(), key=lambda kv: kv[1])[0]


def _is_heading_line(ln, body):
    t = ln.text.strip()
    if not t or len(t) > 110:
        return False
    if _looks_like_heading(t, ln.size, body):
        return True
    if t.lower() in [k.lower() for k in KNOWN_HEAD]:
        return True
    if ln.size >= body + 1.2 and not t.endswith((".", ",", ";", ":")):
        return True
    return False


CAPTION_PREFIX = ("Table ", "TABLE ", "Figure ", "Fig. ", "表 ", "图 ")


def build_blocks(lines_by_page, page_width):
    blocks = []
    for pno, lines in sorted(lines_by_page.items()):
        if not lines:
            continue
        body = _body_size(lines)
        bands = column_split(lines, page_width)
        tagged = assign_columns(lines, bands)
        for col in range(len(bands)):
            col_lines = [ln for idx, ln in tagged if idx == col]
            col_lines.sort(key=lambda ln: -ln.y)
            cur = []
            for ln in col_lines:
                if cur:
                    prev = cur[-1]
                    gap = prev.y - ln.y
                    textured = ln.text.strip()
                    new_item = bool(re.match(r"^(\[\d{1,3}\]|\d{1,3}\.\s+[A-Z])", textured))
                    head_open = _is_heading_line(cur[0], body)
                    ln_head = _is_heading_line(ln, body)
                    cap_open = cur[0].text.strip().startswith(CAPTION_PREFIX)
                    ln_cap = textured.startswith(CAPTION_PREFIX)
                    same_para = (gap <= 1.75 * max(ln.size, 6)
                                 and abs(ln.x0 - cur[0].x0) <= 0.9 * ln.size
                                 and not new_item
                                 and not (head_open and not ln_head)
                                 and not (cap_open and not ln_cap)
                                 and not (ln_head and not head_open)
                                 and not (ln_cap and not cap_open))
                    if not same_para:
                        blocks.append(Block(pno, 0, cur))
                        cur = []
                cur.append(ln)
            if cur:
                blocks.append(Block(pno, 0, cur))
    # renumber per page in reading order, then merge cross-page continuations
    per_page = {}
    for b in blocks:
        per_page.setdefault(b.page, []).append(b)
    out = []
    for pno in sorted(per_page):
        for i, b in enumerate(per_page[pno]):
            b.idx = i
            out.append(b)
    return out


# --------------------------------------------------------------- structure
NUM_HEAD = re.compile(r"^(\d{1,2}(?:\.\d{1,2}){0,3})\.?\s+([A-Z\u4e00-\u9fff][^\n]{2,90})$")
NUM_ONLY = re.compile(r"^(\d{1,2}(?:\.\d{1,2}){0,3})\.?\s+")
# IEEE / Springer style: "I. INTRODUCTION", "IV. RESULTS AND DISCUSSION",
# and appendix style "A. Proof of Lemma 1".
ROMAN_ONLY = re.compile(r"^((?:[IVXLC]{1,7})|(?:[A-Z]))\.\s+")
KNOWN_HEAD = ("Abstract", "Introduction", "Background", "Methods", "Method", "Materials",
              "Results", "Discussion", "Conclusion", "Conclusions", "References",
              "Acknowledg", "Appendix", "Supporting", "摘要", "参考文献", "致谢")
_STRUCTURAL_HEADS = tuple(k.lower() for k in KNOWN_HEAD) + (
    "references", "bibliography", "contents", "table of contents", "目录", "目 录")
EQ_NUM = re.compile(r"\((\d{1,3})\)\s*$")
_classify_body = 10.0


TOC_TAIL = re.compile(r"[\s.]{2,}\d{1,3}$")
YEAR = re.compile(r"[(.]?\s?(?:19|20)\d\d[a-z]?\s?[).,]")


def _is_toc_entry(text):
    """A table-of-contents line, e.g. '3 Results ........ 27'."""
    if "....." in text or "\u2026" in text:
        return True
    if TOC_TAIL.search(text) and len(text) > 12:
        return True
    return False


def _case_share(rest):
    words = re.findall(r"[A-Za-z][A-Za-z\-']{1,}", rest)
    if not words:
        return 0.0
    upper = sum(1 for w in words if w[:1].isupper())
    return upper / float(len(words))


ARXIV_STAMP = re.compile(r"^(arXiv:|Preprint|Under review|\bdoi:\s)")

# Chinese journal first pages print the article record as label/value lines
# ("题目：", "作者：", "收稿日期：") in a larger font; those are metadata, not
# sections.  Abstract/摘要 are deliberately absent: they are real headings.
META_LABEL = re.compile(
    r"^(题目|论文题目|作者|作者单位|收稿日期|网络首发日期|网络出版|引用格式|"
    r"DOI|doi|基金项目|中图分类号|文章编号|文献标识码|通信作者|"
    r"期刊|ISSN|CN\s*\d)")


def _junk_heading(text):
    """A line that cannot be a section heading even if it is set in big type."""
    t = text.strip()
    if not t:
        return True
    if t.endswith(("\uff1a", ":")):
        return True          # a label with no value ("DOI：")
    if META_LABEL.match(t):
        return True
    if re.match(r"^(https?://|www\.)", t, re.I):
        return True
    letters = re.findall(r"[A-Za-z\u4e00-\u9fff]", t)
    if len(letters) < 3:
        return True          # "E-$", "C0&", "10.19799/j..."
    return False


# A heading must be language, not a fragment of an equation.  Typesetting
# fragments such as "1 Vp" or "8 > Jr;p(s)" sit in the body of a formula-heavy
# paper and used to be promoted to sections.
MATHISH = re.compile(r"[<>=^_\\{}\[\]|]|[\u0370-\u03ff]{2,}")
_MIN_HEAD_WORD = 3


def _titleish_rest(rest):
    """The text after a numbering prefix must look like a section title."""
    rest = rest.strip()
    if not rest or len(rest) < 4:
        return False
    if rest.endswith((".", ",", ";", ":")):
        return False
    if MATHISH.search(rest):
        return False
    words = re.findall(r"[A-Za-z\u4e00-\u9fff][A-Za-z\u4e00-\u9fff\-']*", rest)
    if not words or len(words) > 12:
        return False
    letters = sum(len(w) for w in words)
    if letters < 2 or letters < 0.55 * len(rest.replace(" ", "")):
        return False  # mostly digits/symbols, not a title
    # symbol names leaking out of formulas: "1 Nd", "0 RT", "1 Rs" — but a
    # four-letter acronym is a real title ("3 BERT", "4.1 GLUE")
    if rest.isupper() and len(rest) <= 3:
        return False
    if not re.search(r"[aeiouAEIOU\u4e00-\u9fff]", rest) and len(rest) < 8:
        return False
    return True


def _heading_prefix(text):
    """Length of a numbering prefix ('2.1 ', 'IV. ', 'A. ') or 0."""
    m = NUM_ONLY.match(text)
    if m:
        return m.end()
    m = ROMAN_ONLY.match(text)
    if m:
        rest = text[m.end():]
        # Only roman numbering when the rest is a title: all-caps or
        # title-case, and never a running sentence ("A. Smith reported ...").
        if _titleish_rest(rest) and _case_share(rest) >= 0.5:
            return m.end()
    return 0



def _looks_like_heading(text, size, body):
    """Numbered heading, and *not* a sentence that merely starts with a number."""
    n = _heading_prefix(text)
    if not n:
        return False
    if len(text) > 110 or text.endswith(".") or size < body - 0.2:
        return False
    rest = text[n:].strip()
    if not _titleish_rest(rest):
        return False
    if re.search(r"\.\s+[a-z]", text):
        return False  # '0.3 F1 behind fine-tuning ... model. This'
    if rest.isupper():
        return True   # 'I. INTRODUCTION'
    return _case_share(rest) >= 0.5


def _looks_like_reference(text, size, body):
    """A bibliography entry: numbered, or author-year with a leading surname.

    The author-year branch requires a *smaller* font than the body, because an
    inline sentence such as "ELMo and its predecessor (Peters et al., 2017)"
    also carries a year and would otherwise be reported as a reference.
    """
    t = text.strip()
    if not t:
        return False
    if re.match(r"^\[\d{1,3}\]", t):
        return True
    if size > body - 0.3 or len(t) > 400:
        return False
    if re.match(r"^\d{1,3}\.\s+[A-Z]", t):
        return True
    if not re.match(r"^[A-Z][A-Za-z\u00c0-\u024f.\-']+(?:,|\s+and\s|\sand\s)", t):
        return False
    return bool(YEAR.search(t[:160]))


def classify(block, page_size):
    text = block.text
    size = max((l.size for l in block.lines), default=10)
    head_size = block.lines[0].size if block.lines else size
    body = _classify_body
    w, h = page_size
    if not text:
        return "empty"
    if _looks_like_reference(text, head_size, body) and head_size <= body + 0.6:
        return "reference"
    if EQ_NUM.search(text) and len(text) < 120:
        return "equation"
    if _looks_like_heading(text, head_size, body) and not _junk_heading(text):
        return "heading"
    for k in KNOWN_HEAD:
        if text.strip().lower() == k.lower():
            return "heading"
    if text.startswith(("Table ", "TABLE ", "Figure ", "Fig. ", "表 ", "图 ")):
        return "caption"
    if ARXIV_STAMP.match(text.strip()):
        return "text"  # the arXiv/doi stamp sits above the title, it is no heading
    if len(text) <= 3 and re.match(r"^[\d\s]+$", text):
        # a bare number is a page number only in the top/bottom margin band;
        # inside the body it is far more likely a table cell value
        cy = (block.bbox[1] + block.bbox[3]) / 2.0
        if cy < 0.045 * h or cy > 0.955 * h:
            return "pagenum"
        return "text"
    if (size >= body + 1.2 and len(text) <= 60
            and text.count("，") < 3 and "ISSN" not in text
            and not text.rstrip().endswith((".", ",", ";", ":"))
            and not _junk_heading(text)):
        return "heading"
    return "text"


def heading_level(text, size, body_size):
    m = re.match(r"^(\d{1,2}(?:\.\d{1,2})*)", text)
    if m:
        return min(6, m.group(1).count(".") + 1)
    if size >= body_size + 2:
        return 1
    return 1


GREEK = "αβγδεζηθικλμνξοπρστυφχψωΑΒΓΔΕΖΗΘΙΚΛΜΝΞΟΠΡΣΤΥΦΧΨΩ"


def extract_symbols(equations):
    """Single-letter latin and greek symbols, with where each first appears.

    Multi-letter runs (log, exp, softmax, tanh, argmin, sum, max) are function
    names, not symbols, so they are deliberately skipped.
    """
    seen = {}
    out = []
    for e in equations:
        for tok in re.findall(r"[A-Za-z]+|[%s]" % GREEK, e.get("text", "")):
            if len(tok) != 1:
                continue
            if tok not in seen:
                seen[tok] = {"symbol": tok, "first_page": e["page"],
                             "first_block": e["block_id"],
                             "first_equation": e["number"], "count": 1}
                out.append(seen[tok])
            else:
                seen[tok]["count"] += 1
    return out


def first_sentence(text):
    t = re.sub(r"\s+", " ", text).strip()
    if not t:
        return ""
    m = re.match(r"(.+?[.!?。！？])(\s|$)", t)
    if m:
        return m.group(1).strip()
    return t[:160]


def detect_tables(block_rules, page_width):
    """From rule segments, group into table regions -> [(bbox, rows, cols)]"""
    horiz = [r for r in block_rules if r[4]]
    vert = [r for r in block_rules if not r[4]]
    out = []
    if len(horiz) < 2:
        return out
    used = set()
    groups = []
    for i, r in enumerate(horiz):
        if i in used:
            continue
        group = {i}
        changed = True
        while changed:
            changed = False
            for j, s in enumerate(horiz):
                if j in used or j in group:
                    continue
                for k in group:
                    g = horiz[k]
                    x_overlap = min(g[2], s[2]) - max(g[0], s[0])
                    y_gap = abs(s[1] - g[1])
                    if x_overlap > 0.5 * min(g[2] - g[0], s[2] - s[0]) and y_gap <= 45:
                        group.add(j)
                        changed = True
                        break
        if len(group) >= 2:
            used |= group
            groups.append(group)
    for group in groups:
        rows = len(group) - 1
        if rows < 1:
            continue
        x0 = min(horiz[i][0] for i in group)
        x1 = max(horiz[i][2] for i in group)
        ylo = min(horiz[i][1] for i in group)
        yhi = max(horiz[i][3] for i in group)
        vx = sorted({round(v[0], 1) for v in vert
                     if ylo - 20 <= v[1] and v[3] <= yhi + 20 and x0 - 20 <= v[0] <= x1 + 20})
        cols = max(0, len(vx) - 1)
        if rows <= 1 and cols <= 1:
            # a single cell is a frame (figure box), not a table
            continue
        out.append(((x0, ylo, x1, yhi), rows, cols))
    return out


# --------------------------------------------------------------- public API
def _infer_grid(blocks, pno, bbox):
    """Infer (rows, cols) from the text geometry inside a table bbox when the
    ruling lines do not describe a full grid. Returns (rows, cols, method)."""
    x0, y0, x1, y1 = bbox
    inside = [b for b in blocks if b.page == pno
              and x0 - 6 <= (b.bbox[0] + b.bbox[2]) / 2 <= x1 + 6
              and y0 - 6 <= (b.bbox[1] + b.bbox[3]) / 2 <= y1 + 6]
    if not inside:
        return 0, 0, "missing"
    rows = []
    for b in sorted(inside, key=lambda b: -(b.bbox[1] + b.bbox[3]) / 2):
        yc = (b.bbox[1] + b.bbox[3]) / 2
        for r in rows:
            if abs(r[0] - yc) <= 6:
                r[1].append(b)
                break
        else:
            rows.append([yc, [b]])
    cols = 0
    for _yc, items in rows:
        xs = sorted((i.bbox[0] + i.bbox[2]) / 2 for i in items)
        clusters = 1
        for a, b2 in zip(xs, xs[1:]):
            if b2 - a > 18:
                clusters += 1
        cols = max(cols, clusters)
    return len(rows), cols, "inferred"


def _figure_boxes(rules, tables, pno, blocks, page_width, min_area=4000.0):
    """Closed rule boxes that are not tables and hold no text = figure frames."""
    if len(rules) < 4:
        return []
    horiz = [r for r in rules if r[4]]
    vert = [r for r in rules if not r[4]]
    if len(horiz) < 2 or len(vert) < 2:
        return []
    table_boxes = [t["bbox"] for t in tables if t["page"] == pno + 1]
    boxes = []
    for i, h1 in enumerate(horiz):
        for h2 in horiz[i + 1:]:
            if abs((h2[1] + h2[3]) - (h1[1] + h1[3])) / 2.0 < 12:
                continue
            x0, x1 = max(h1[0], h2[0]), min(h1[2], h2[2])
            if x1 - x0 < 40:
                continue
            ya = (h1[1] + h1[3]) / 2.0
            yb = (h2[1] + h2[3]) / 2.0
            y_lo, y_hi = min(ya, yb), max(ya, yb)
            left = [v for v in vert if x0 - 6 <= v[0] <= x0 + 6 and v[1] - 6 <= y_lo and v[3] >= y_hi - 6]
            right = [v for v in vert if x1 - 6 <= v[0] <= x1 + 6 and v[1] - 6 <= y_lo and v[3] >= y_hi - 6]
            if not (left and right):
                continue
            box = (x0, y_lo, x1, y_hi)
            if (x1 - x0) * (y_hi - y_lo) < min_area:
                continue
            overlaps_table = False
            for tb in table_boxes:
                ox = max(0.0, min(box[2], tb[2]) - max(box[0], tb[0]))
                oy = max(0.0, min(box[3], tb[3]) - max(box[1], tb[1]))
                if ox * oy > 0.3 * ((box[2] - box[0]) * (box[3] - box[1])):
                    overlaps_table = True
                    break
            if overlaps_table:
                continue
            has_text = False
            for b in blocks:
                if b.page != pno:
                    continue
                cx = (b.bbox[0] + b.bbox[2]) / 2.0
                cy = (b.bbox[1] + b.bbox[3]) / 2.0
                if box[0] <= cx <= box[2] and box[1] <= cy <= box[3]:
                    has_text = True
                    break
            if not has_text and not any(abs(box[0] - b2[0]) < 2 and abs(box[3] - b2[3]) < 2 for b2 in boxes):
                boxes.append(box)
    return boxes


def filled_boxes(pdf, page, min_area=2000.0, max_dark=0.30, max_share=0.40):
    """Large *dark filled* rectangles = blackened/cropped scan defects.

    A stroked-only rectangle (a figure frame) is not a defect, so the box is
    only kept when the path is painted by a fill operator; the fill colour must
    be dark, because a bar chart or a shaded panel is also a filled rectangle;
    and the box must stay below ``max_share`` of the page area, because CNKI
    PDFs paint a full-page decorative layer that would otherwise mark most of
    the text as "covered".
    """
    page_area = 0.0
    try:
        mb = pdf.resolve(page.get("MediaBox")) or []
        if len(mb) >= 4:
            page_area = abs(float(pdf.resolve(mb[2])) - float(pdf.resolve(mb[0]))) * \
                         abs(float(pdf.resolve(mb[3])) - float(pdf.resolve(mb[1])))
    except Exception:
        page_area = 0.0
    data = pdf.page_content(page)
    lex = Lexer(data)
    stack, out, ctm, gstack, pending = [], [], (1, 0, 0, 1, 0, 0), [], []
    fill = (0.0, 0.0, 0.0)
    while True:
        try:
            t = lex.token()
        except EOFError:
            break
        if not isinstance(t, Op):
            stack.append(t)
            continue
        op = str(t)
        if op == "[":
            stack.append(read_array(lex))
            continue
        if op == "<<":
            skip_dict(lex)
            continue
        if op == "]":
            continue
        if op == "cm" and len(stack) >= 6:
            ctm = _mul(tuple(float(x) for x in stack[-6:]), ctm)
        elif op == "q":
            gstack.append(ctm)
        elif op == "Q":
            if gstack:
                ctm = gstack.pop()
        elif op == "g" and stack:
            v = float(stack[-1])
            fill = (v, v, v)
        elif op == "rg" and len(stack) >= 3:
            fill = tuple(float(v) for v in stack[-3:])
        elif op == "k" and len(stack) >= 4:
            c, m, y2, k2 = (float(v) for v in stack[-4:])
            fill = ((1 - c) * (1 - k2), (1 - m) * (1 - k2), (1 - y2) * (1 - k2))
        elif op == "re" and len(stack) >= 4:
            x, y, w, h = (float(v) for v in stack[-4:])
            mat = ctm
            pts = [(mat[0] * x + mat[2] * y + mat[4], mat[1] * x + mat[3] * y + mat[5]),
                   (mat[0] * (x + w) + mat[2] * (y + h) + mat[4],
                    mat[1] * (x + w) + mat[3] * (y + h) + mat[5])]
            xs = [p[0] for p in pts]
            ys = [p[1] for p in pts]
            box = (min(xs), min(ys), max(xs), max(ys))
            if (box[2] - box[0]) * (box[3] - box[1]) >= min_area:
                pending.append(box)
        elif op in ("f", "F", "f*", "B", "b", "B*", "b*"):
            # the fill colour in effect AT THE PAINT OPERATOR is what matters;
            # producers routinely emit `re` first and `rg` afterwards
            for box in pending:
                col = fill
                if not col or max(col) > max_dark:
                    continue
                area = (box[2] - box[0]) * (box[3] - box[1])
                if page_area and area > max_share * page_area:
                    continue  # full-page background layer, not a defect
                out.append(box)
            pending = []
        elif op in ("S", "s", "n"):
            pending = []
        stack = []
    return out


class _MonoFont(object):
    """Width oracle for text that came from OCR (no font program to consult)."""

    base = "ocr"

    def width(self, text, size):
        return 0.5 * size * max(len(text), 1)

    def glyphs(self, text):
        return [(ord(c), c) for c in text]


def ocr_lines(text, page_index, left, body, page_height, line_gap=1.55):
    """Turn flat OCR text into Lines with a synthetic baseline.

    The geometry is invented, so blocks built from it are marked
    ``source="ocr"`` and their ids are still page-addressable; nothing here
    claims to recover the original coordinates.
    """
    font = _MonoFont()
    y = page_height - 1.0 * body
    out = []
    # an OCR hook may return plain text, or (text, size_in_points) pairs when the
    # engine can estimate a size (rapidocr reports box heights); sizes let
    # classify() see headings instead of treating every OCR line as body text
    if isinstance(text, (list, tuple)):
        rows = [(str(t).strip(), float(sz)) for t, sz in text if str(t).strip()]
    else:
        rows = [(raw.strip(), 0.0) for raw in (text or "").splitlines() if raw.strip()]
    for t, given in rows:
        # A size handed over by the OCR engine is a box height in points, which
        # is noisy (±20 %): on its own it must never promote a line to a
        # heading. Trust it only when the line is also title-shaped and clearly
        # taller than the body; otherwise fall back to the structural
        # heuristics, which report fewer headings rather than invented ones.
        size = body
        if given >= body * 1.45 and _titleish(t):
            size = given
        elif _looks_like_ocr_heading(t):
            size = body * 1.3
        span = Span(left, y, size, t, font)
        out.append(Line(page_index, y, size, [span]))
        y -= line_gap * max(size, body)
        if y < 1.0:
            break
    return out


def _titleish(text, max_len=48):
    """Weak shape test used only as a *secondary* gate for OCR font sizes: a
    short line with no sentence-internal full stop and no sentence-final
    punctuation can plausibly be a title. It never decides anything alone."""
    t = (text or "").strip()
    if not t or len(t) > max_len:
        return False
    if t[-1] in "。，；：、！？,;:!?":
        return False
    if "。" in t:
        return False
    if "[" in t or "]" in t:  # citation markers belong to body prose
        return False
    return True


def _looks_like_ocr_heading(text):
    """Heading heuristic for OCR text: numbering, known headings, or a short
    title-like line that does not end in sentence punctuation."""
    low = text.lower()
    known = any(low.startswith(h.lower()) for h in KNOWN_HEAD)
    if known and len(text) <= 40:
        return True
    m = NUM_ONLY.match(text)
    if m:
        rest = text[m.end():].strip()
        return 1 <= len(rest) <= 40
    # Deliberately NO "short line looks like a title" rule: OCR gives no font
    # size, so that rule promoted prose fragments to headings. Reporting fewer
    # headings is honest; inventing them is not.
    return False


def _ocr_blocks(text, page_index, left, body, page_height):
    lines = ocr_lines(text, page_index, left, body, page_height)
    blocks = build_blocks({page_index: lines}, max(200.0, left * 2 + 400.0))
    for b in blocks:
        b.source = "ocr"
    return blocks


def _table_cells(blocks, pno, bbox, rows, cols):
    """Best-effort `rows x cols` text grid for one table, with merges detected.

    Text is binned by relative position inside the table box, so the grid stays
    meaningful for both ruled grids and inferred (booktabs) ones. A cell with no
    text inside stays "" — the grid never borrows text from a neighbour.

    A block wider than 1.35 columns (or taller than 1.35 rows) is a merged cell:
    its text goes in the top-left position and the positions it covers are left
    empty, with the geometry recorded in ``spans``. Consumers that only want the
    flat grid can ignore ``spans``.
    """
    x0, y0, x1, y1 = bbox
    if rows < 1 or cols < 1 or x1 <= x0 or y1 <= y0:
        return [], []
    grid = [["" for _ in range(cols)] for _ in range(rows)]
    spans = []
    inside = [b for b in blocks
              if b.page == pno and b.kind in ("text", "caption", "formula", "reference")
              and x0 - 4 <= (b.bbox[0] + b.bbox[2]) / 2 <= x1 + 4
              and y0 - 4 <= (b.bbox[1] + b.bbox[3]) / 2 <= y1 + 4]
    row_h = (y1 - y0) / float(rows)
    col_w = (x1 - x0) / float(cols)
    claimed = [[False] * cols for _ in range(rows)]
    for b in sorted(inside, key=lambda b: (-(b.bbox[1] + b.bbox[3]) / 2.0,
                                           (b.bbox[0] + b.bbox[2]) / 2.0)):
        cy = (b.bbox[1] + b.bbox[3]) / 2.0
        cx = (b.bbox[0] + b.bbox[2]) / 2.0
        ri = max(0, min(rows - 1, int((y1 - cy) / row_h)))
        ci = max(0, min(cols - 1, int((cx - x0) / col_w)))
        txt = b.text.strip()
        if not txt:
            continue
        bw = b.bbox[2] - b.bbox[0]
        bh = b.bbox[3] - b.bbox[1]
        cspan = 1
        if col_w > 0:
            cspan = max(1, min(cols - ci, int(round(bw / col_w))))
        rspan = 1
        if row_h > 0:
            rspan = max(1, min(rows - ri, int(round(bh / row_h))))
        # only call it a merge when the geometry clearly spans more than one slot
        if cspan > 1 and bw < 1.35 * col_w:
            cspan = 1
        if rspan > 1 and bh < 1.35 * row_h:
            rspan = 1
        if cspan > 1 or rspan > 1:
            # a merged cell is anchored at its TOP-LEFT corner, not its centre
            ri_top = max(0, min(rows - 1, int((y1 - b.bbox[3]) / row_h)))
            ci_left = max(0, min(cols - 1, int((b.bbox[0] - x0) / col_w)))
            if not claimed[ri_top][ci_left]:
                ri, ci = ri_top, ci_left
        if claimed[ri][ci]:
            continue
        grid[ri][ci] = txt
        claimed[ri][ci] = True
        if cspan > 1 or rspan > 1:
            spans.append({"row": ri, "col": ci, "rowspan": rspan,
                          "colspan": cspan, "text": txt})
            for rr in range(ri, min(rows, ri + rspan)):
                for cc in range(ci, min(cols, ci + cspan)):
                    claimed[rr][cc] = True
    return grid, spans


def _drop_repeats(blocks, page_count, min_pages=3, share=0.4, max_len=90):
    """Drop running heads, footers and watermarks.

    A block whose normalised text (digits removed, so page numbers collapse)
    appears on at least `share` of the pages is furniture, not content. Without
    this, an injected header becomes a heading on every page and a watermark
    becomes three headings per page.
    """
    if page_count < min_pages:
        return blocks
    seen = {}
    for b in blocks:
        text = b.text.strip()
        if not text or len(text) > max_len:
            continue
        norm = re.sub(r"\d+", "", text.lower())
        norm = re.sub(r"\s+", "", norm)
        if len(norm) < 2:
            continue
        seen.setdefault(norm, set()).add(b.page)
    need = max(min_pages, int(round(page_count * share)))
    furniture = set(norm for norm, pages in seen.items() if len(pages) >= need)
    if not furniture:
        return blocks
    keep = []
    for b in blocks:
        text = b.text.strip()
        norm = re.sub(r"\s+", "", re.sub(r"\d+", "", text.lower())) if text else ""
        if norm in furniture:
            continue
        keep.append(b)
    return keep


def _norm_span(text):
    """Normalise a span for furniture detection: case folded, digits dropped
    (so page numbers collide), whitespace removed."""
    return re.sub(r"\s+", "", re.sub(r"\d+", "", (text or "").lower()))


def _furniture_spans(spans_by_page, page_count, min_pages=3, share=0.4, max_len=60):
    """Text that repeats on most pages is a running head, footer or watermark.

    Detection is done at *span* level, not block level: a watermark printed
    across the body merges into the surrounding lines, so a block-level filter
    never sees it as a standalone repeat.
    """
    if page_count < min_pages:
        return set()
    pages_of = {}
    for pno, spans in spans_by_page.items():
        for s in spans:
            t = (s.text or "").strip()
            if not t or len(t) > max_len:
                continue
            norm = _norm_span(t)
            if len(norm) < 2:
                continue
            pages_of.setdefault(norm, set()).add(pno)
    need = max(min_pages, int(round(page_count * share)))
    return set(norm for norm, pages in pages_of.items() if len(pages) >= need)


def parse(path, case_id="case-01", max_pages=None, ocr=None, deadline=None):
    pdf = PDF(path)
    pages = pdf.pages()
    if max_pages:
        pages = pages[:max_pages]
    width = 612.0
    if pages:
        try:
            width = float(pdf.resolve(pages[0].get("MediaBox"))[2])
        except Exception:
            pass
    lines_by_page, rules_by_page, sizes = {}, {}, []
    spans_by_page = {}
    for i in range(len(pages)):
        spans_by_page[i] = extract_spans(pdf, pages[i])
        if getattr(pdf, "_unmappable_hit", False):
            if not getattr(pdf, "_unmappable_pages", None):
                pdf._unmappable_pages = {}
            pdf._unmappable_pages[i] = True
            pdf._unmappable_hit = False
    furniture = _furniture_spans(spans_by_page, len(pages))
    for i in range(len(pages)):
        kept = [s for s in spans_by_page[i] if _norm_span(s.text) not in furniture]
        lines = build_lines(pdf, i, kept)
        lines_by_page[i] = lines
        rules_by_page[i] = extract_rules(pdf, pages[i])
        sizes += [l.size for l in lines]
    body_size = _mode(sizes) or 10.0
    global _classify_body
    _classify_body = body_size
    blocks = build_blocks(lines_by_page, width)
    # pages with no text layer go through the OCR hook, if one was supplied;
    # whatever it returns is marked source="ocr" and never claims original
    # coordinates
    if ocr is not None:
        layered = {b.page for b in blocks}
        extra = []
        for pno in range(len(pages)):
            if deadline is not None and deadline.expired():
                raise RuntimeError(
                    "E_TIMEOUT: exceeded %ss" % deadline.seconds)
            if pno in layered:
                continue
            try:
                text = ocr(str(path), pno + 1) or ""
            except Exception:
                text = ""
            # an OCR hook may answer with plain text or with (text, size) pairs;
            # both are legitimate, so emptiness is decided by the shape
            if isinstance(text, (list, tuple)):
                has_text = any(str(t).strip() for t, _sz in text)
            else:
                has_text = bool(str(text).strip())
            if not has_text:
                continue
            extra.extend(_ocr_blocks(text, pno, 56.0, body_size, 792.0))
        if extra:
            blocks = sorted(blocks + extra, key=lambda b: (b.page, b.idx))
    blocks = _drop_repeats(blocks, len(pages))
    page_size = (width, 792.0)
    for b in blocks:
        b.kind = classify(b, page_size)
    # large filled rectangles = blackened scan defects / redactions. Text that
    # sits underneath is visually gone, so it must never be reported as read.
    defects = {pno: filled_boxes(pdf, pages[pno]) for pno in range(len(pages))}
    # Some Chinese journals embed subset fonts without /ToUnicode and without a
    # usable CID map: the text layer then yields glyph noise ("g", "0 7L", "$").
    # Reporting that as text would be a guess, so those pages are downgraded to
    # "no usable text layer" and reported as missing (OCR may recover them).
    garbled = set()
    for pno in range(len(pages)):
        page_texts = [b.text.strip() for b in blocks
                      if b.page == pno and b.source != "ocr" and b.kind != "pagenum"]
        page_texts = [t for t in page_texts if t]
        if len(page_texts) < 8:
            continue
        short_ascii = sum(1 for t in page_texts
                          if len(t) <= 3 and t.isascii()
                          and not any(c.isdigit() for c in t if len(t) == 1))
        cjk = sum(1 for t in page_texts if any("\u4e00" <= c <= "\u9fff" for c in t))
        if short_ascii / len(page_texts) > 0.5 and cjk / len(page_texts) < 0.15:
            garbled.add(pno)
    if garbled:
        blocks = [b for b in blocks if b.page not in garbled]

    def _overlapped(box, defect_list, ratio=0.5):
        for d in defect_list:
            ix = min(box[2], d[2]) - max(box[0], d[0])
            iy = min(box[3], d[3]) - max(box[1], d[1])
            if ix > 0 and iy > 0:
                inter = ix * iy
                area = max(1.0, (box[2] - box[0]) * (box[3] - box[1]))
                if inter / area >= ratio:
                    return True
        return False

    covered = []
    for b in blocks:
        if _overlapped(b.bbox, defects.get(b.page, [])):
            covered.append(b)
            b.kind = "covered"
    tables = []
    for pno, rules in rules_by_page.items():
        for bbox, rows, cols in detect_tables(rules, width):
            anchor = _anchor(blocks, pno, bbox)
            if rows <= 1 or cols <= 1:
                ir, ic, method = _infer_grid(blocks, pno, bbox)
                if ir and (rows <= 1 or ir > rows):
                    rows = ir
                if ic and (cols <= 1 or ic > cols):
                    cols = ic
            else:
                method = "ruled"
            if rows < 2 or cols < 2:
                # a one-column "table" is a list; reporting it as a table would
                # invent a shape the page does not have
                continue
            _grid, _spans = _table_cells(blocks, pno, bbox, rows, cols)
            tables.append({"index": len(tables) + 1, "page": pno + 1, "rows": rows,
                           "cols": cols, "grid_method": method,
                           "bbox": [round(v, 1) for v in bbox],
                           "anchor": anchor.bid if anchor else "missing",
                           "cells": _grid,
                           "spans": _spans,
                           "continuation": False})
    # flag page-to-page continuations and fold each chain into ONE logical
    # table: a reviewer asking "how big is Table 1" must see 7x3, not 3x3 plus
    # 4x3 on the next page. Cells of a repeated header row are dropped once.
    for t in tables:
        if t.get("merged_into"):
            continue
        parts = [{"page": t["page"], "rows": t["rows"], "anchor": t["anchor"]}]
        while True:
            nxt = None
            for other in tables:
                if other is t or other.get("merged_into"):
                    continue
                if other["page"] == t["page"] + 1 and abs(other["bbox"][0] - t["bbox"][0]) < 40 \
                        and (t["cols"] == other["cols"] or not t["cols"]) \
                        and other["page"] not in [p["page"] for p in parts]:
                    nxt = other
                    break
            if nxt is None:
                break
            cells = list(t["cells"])
            extra = list(nxt["cells"])
            added = nxt["rows"]
            if extra and cells and extra[0] == cells[0]:
                extra = extra[1:]          # repeated header row
                added -= 1
            t["cells"] = cells + extra
            t["rows"] = t["rows"] + max(0, added)
            t["cols"] = max(t["cols"], nxt["cols"])
            t["continuation"] = True
            t["pages"] = sorted({t["page"], nxt["page"]})
            parts.append({"page": nxt["page"], "rows": nxt["rows"],
                          "anchor": nxt["anchor"]})
            nxt["merged_into"] = t["index"]
        if len(parts) > 1:
            t["parts"] = parts
    tables = [t for t in tables if not t.get("merged_into")]
    for i, t in enumerate(tables, 1):
        t["index"] = i
    sections, paragraphs = [], []
    current = None
    toc_page = None
    per_page_heads = {}
    # A page carrying a dozen big-type non-numbered "headings" is a page whose
    # formulas or banners are set larger than the body: on such a page the
    # size rule is not evidence, so none of them are believed.
    nonnum_per_page = {}
    for b in blocks:
        if b.kind == "heading" and not _heading_prefix(b.text.strip()):
            nonnum_per_page[b.page] = nonnum_per_page.get(b.page, 0) + 1
    for b in blocks:
        if b.kind == "heading":
            low = b.text.strip().lower()
            if low in ("contents", "table of contents", "目录", "目 录"):
                toc_page = b.page
                continue
            if toc_page is not None and b.page == toc_page:
                continue  # the rest of a contents page is a list, not structure
            if _is_toc_entry(b.text):
                continue
            numbered = bool(_heading_prefix(b.text.strip()))
            if not numbered:
                if nonnum_per_page.get(b.page, 0) > 8:
                    continue
                # a page cannot plausibly open a dozen sections; big-type
                # banners and running heads must not multiply structure
                if per_page_heads.get(b.page, 0) >= 8:
                    continue
            per_page_heads[b.page] = per_page_heads.get(b.page, 0) + 1
            lvl = heading_level(b.text, max(l.size for l in b.lines), body_size)
            if (current is not None and lvl == 1 and current["level"] == 1
                    and current.get("_last") == b.idx - 1
                    and current["page"] == b.page + 1
                    and not current["title"].rstrip().endswith((".", "?", "!", ":", ";" ))
                    and 12 <= len(b.text.strip()) < 90
                    and b.text.strip().lower() not in _STRUCTURAL_HEADS):
                # a wrapped paper title arrives as two adjacent heading blocks;
                # a short real heading such as "Abstract" must never be absorbed
                current["title"] = (current["title"] + " " + b.text.strip()).strip()
                current["_last"] = b.idx
                continue
            current = {"level": lvl, "title": b.text.strip(), "page": b.page + 1,
                       "block_id": b.bid, "_last": b.idx}
            sections.append(current)
        elif current is not None:
            title = current["title"].lower()
            in_refs = ("reference" in title or "参考文献" in title or "bibliograph" in title)
            if in_refs and b.kind in ("text", "caption", "equation") and len(b.text.strip()) > 8:
                # the section title is the authoritative signal here: an entry
                # may be split across lines, so requiring a year per block would
                # undercount a bibliography badly
                b.kind = "reference"
            elif b.kind == "text":
                paragraphs.append({"section": current["title"],
                                   "first_sentence": first_sentence(b.text),
                                   "text": b.text,
                                   "page": b.page + 1, "block_id": b.bid,
                                   "chars": len(re.sub(r"\s+", "", b.text))})
    for s in sections:
        s.pop("_last", None)
    equations, seen_eq = [], set()
    for idx, b in enumerate(blocks):
        if b.kind != "equation":
            continue
        m = EQ_NUM.search(b.text)
        expr = b.text[:200]
        # a display equation is normally two blocks: the formula body and the
        # number in the right margin. When only the number was captured, pull
        # the body from the nearest block on the same baseline.
        if re.fullmatch(r"\(\s*\d{1,3}\s*\)", expr.strip()):
            mid = (b.bbox[1] + b.bbox[3]) / 2.0
            best, best_dy = None, 1e9
            for other in blocks:
                if other is b or other.page != b.page or other.kind != "text":
                    continue
                omid = (other.bbox[1] + other.bbox[3]) / 2.0
                dy = abs(omid - mid)
                if dy < best_dy and other.bbox[2] <= b.bbox[0] + 1:
                    best, best_dy = other, dy
            if best is not None and best_dy <= 6.0:
                expr = best.text[:200] + " " + expr.strip()
                best.kind = "formula"
        num = m.group(1) if m else "missing"
        # a line that merely ends in "(3)" is not a display equation, and a
        # number may only label one equation in one document
        if num in seen_eq:
            continue
        if not re.search(r"[=<>+\-*/^\\]|[%s]" % GREEK, expr):
            continue
        seen_eq.add(num)
        equations.append({"number": num, "page": b.page + 1, "block_id": b.bid,
                          "text": expr})
    refs = [b for b in blocks if b.kind == "reference"]
    missing = []
    for pno in sorted(getattr(pdf, "_unmappable_pages", {}) or {}):
        missing.append({"item": "unmappable text", "page": pno + 1,
                        "reason": "该页使用 Identity-H CID 字体且无 ToUnicode，"
                                  "无法还原 Unicode，按 missing 上报，不做猜测"})
    if not any(b.kind in ("text", "heading") for b in blocks):
        missing.append({"item": "text layer", "reason": "页面无文本层（扫描件或纯图像）",
                        "page": "all"})
    for b in blocks:
        if "missing" in b.text.lower() and b.text.strip().lower() in ("missing", "[missing]"):
            missing.append({"item": "block", "reason": "源文件标注缺失", "page": b.page + 1})
    for b in covered:
        missing.append({"item": "covered text",
                        "reason": "该块被大片填充遮挡（扫描缺陷或涂抹），视觉上不可读，按 missing 上报",
                        "page": b.page + 1, "block_id": b.bid,
                        "text_hint": b.text[:60]})

    for pno, rules in rules_by_page.items():
        for i, box in enumerate(_figure_boxes(rules, tables, pno, blocks, width)):
            if _overlapped(box, defects.get(pno, [])):
                continue  # already reported as a damaged region
            missing.append({"item": "figure text", "page": pno + 1,
                            "reason": "图形区域无文本层，图内文字与数据不可读，按 missing 上报",
                            "bbox": [round(v, 1) for v in box]})

    # per-page inventory + degradation ladder (text layer -> OCR hook -> report)
    inventory = []
    for pno in range(len(pages)):
        if deadline is not None and deadline.expired():
            raise RuntimeError("E_TIMEOUT: exceeded %ss" % deadline.seconds)
        page_blocks = [b for b in blocks if b.page == pno]
        has_layer = bool(lines_by_page.get(pno)) and pno not in garbled
        layer_chars = sum(len(re.sub(r"\s+", "", b.text))
                          for b in page_blocks if b.source != "ocr")
        ocr_chars = sum(len(re.sub(r"\s+", "", b.text))
                        for b in page_blocks if b.source == "ocr")
        defects_here = defects.get(pno, [])
        entry = {"page": pno + 1, "chars": layer_chars + ocr_chars,
                 "has_text_layer": has_layer,
                 "damaged_regions": [[round(v, 1) for v in b] for b in defects_here],
                 "degradation": "text-layer" if has_layer else "none"}
        if not has_layer:
            entry["ocr_chars"] = ocr_chars
            entry["degradation"] = "garbled" if pno in garbled else (
                "ocr-hook" if ocr_chars else (
                    "ocr-failed" if ocr else "reported-missing"))
            if not ocr_chars:
                if pno in garbled:
                    missing.append({"item": "garbled text", "page": pno + 1,
                                    "reason": "该页字体缺少 Unicode 映射，提取到的字符是乱码，"
                                              "按 missing 上报，不做猜测（可用 OCR 恢复）"})
                else:
                    missing.append({"item": "page text", "page": pno + 1,
                                    "reason": "该页无文本层，OCR 不可用或未取到字符，"
                                              "正文/节标题/参考文献按 missing 上报"})
        for box in defects_here:
            missing.append({"item": "damaged region", "page": pno + 1,
                            "reason": "扫描缺陷（大片填充遮挡）覆盖的区域不可读",
                            "bbox": [round(v, 1) for v in box]})
        inventory.append(entry)
    # captions / footnotes / the furniture that was filtered out: the rubric asks
    # for 图表题注 and 页眉页脚与脚注 coverage, so what we drop must be *listed*,
    # not silently discarded.
    captions = []
    for b in blocks:
        if b.kind != "caption":
            continue
        head = b.text.strip()[:12].lower()
        captions.append({"page": b.page + 1, "block_id": b.bid,
                         "kind": "table" if head.startswith(("table", "表")) else "figure",
                         "text": b.text})
    footnotes = []
    for b in blocks:
        if b.kind != "text" or b.page >= len(pages):
            continue
        ph = float(pages[b.page].get("height") or 792.0)
        size = max((l.size for l in b.lines), default=body_size)
        if b.bbox[3] < 0.15 * ph and size <= body_size - 0.3 and len(b.text.strip()) > 6:
            footnotes.append({"page": b.page + 1, "block_id": b.bid,
                              "text": b.text, "size": round(size, 2)})
    furniture_list = sorted(t for t in furniture if t)[:40]
    return {
        "case_id": case_id,
        "source": {"path": str(path), "pages": len(pages), "page_width": round(width, 1),
                   "body_font_size": round(body_size, 2),
                   "has_text_layer": any(lines_by_page.get(pno) for pno in lines_by_page),
                   "spans": sum(len(b.lines) for b in blocks)},
        "sections": sections,
        "paragraphs": paragraphs,
        "tables": tables,
        "equations": equations,
        "symbols": extract_symbols(equations),
        "captions": captions,
        "footnotes": footnotes,
        "furniture": {"removed": furniture_list,
                      "rule": "span text repeating on >=40% of pages is layout furniture "
                              "(running head / footer / watermark) and is excluded from body"},
        "references_count": _count_entries(refs, width),
        "pages_inventory": inventory,
        "blocks": [{"block_id": b.bid, "page": b.page + 1, "kind": b.kind,
                    "source": b.source,
                    "bbox": [round(v, 1) for v in b.bbox],
                    "chars": len(re.sub(r"\s+", "", b.text)),
                    "text": b.text[:400]} for b in blocks],
        "missing": missing,
    }


def _count_entries(refs, width):
    """Count distinct bibliography entries.

    Reference blocks come out per line, so a naive len() overcounts badly: one
    entry is usually 3-4 lines. Bibliographies use a hanging indent, so an
    entry starts on a line flush with its column's left edge; the wrapped lines
    are indented. Column left edges are the page's leftmost x0 plus, when the
    page has two columns, the leftmost x0 to the right of the fold.
    """
    if not refs:
        return 0
    by_page = {}
    for b in refs:
        by_page.setdefault(b.page, []).append(b)
    total = 0
    for pno in sorted(by_page):
        rows = by_page[pno]
        lefts = [min(b.bbox[0] for b in rows)]
        right = [b.bbox[0] for b in rows if b.bbox[0] > lefts[0] + 0.45 * width]
        if right:
            lefts.append(min(right))
        total += sum(1 for b in rows
                     if any(abs(b.bbox[0] - x) <= 4.0 for x in lefts))
    return total


def _mode(vals):
    if not vals:
        return None
    counts = {}
    for v in vals:
        k = round(v, 1)
        counts[k] = counts.get(k, 0) + 1
    return max(counts.items(), key=lambda kv: kv[1])[0]


def _anchor(blocks, page, bbox):
    best, best_area = None, 0.0
    x0, y0, x1, y1 = bbox
    for b in blocks:
        if b.page != page:
            continue
        bx0, by0, bx1, by1 = b.bbox
        ox = max(0.0, min(x1, bx1) - max(x0, bx0))
        oy = max(0.0, min(y1, by1) - max(y0, by0))
        area = ox * oy
        if area > best_area:
            best, best_area = b, area
    if best is not None:
        area_block = max(1.0, (best.bbox[2] - best.bbox[0]) * (best.bbox[3] - best.bbox[1]))
        if best_area / area_block >= 0.05:
            return best
    above = [b for b in blocks if b.page == page and b.bbox[3] >= y1]
    if above:
        return min(above, key=lambda b: b.bbox[3] - y1)
    return None
