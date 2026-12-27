#!/usr/bin/env python3
"""Erzeugt params.json aus den C-Tabellen von BSB-LAN (benötigt g++).

Aufruf: generate_params.py <Ordner BSB_LAN aus Release v2.2.3> <params.json> [eigene BSB_LAN_custom_defs.h]
"""
import json, pathlib, re, shutil, subprocess, sys, tempfile

src, out = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
custom = pathlib.Path(sys.argv[3]) if len(sys.argv) > 3 else src / "BSB_LAN_custom_defs.h.default"

DUMP = r'''
#include <cstdint>
#include <cstdio>
typedef uint8_t byte;
#define PROGMEM
#define PROGMEM_LATE
#define PROGMEM_LATEST
#define pgm_read_byte_far(a) (*(const char*)(a))
#define LANG DE
#define DEFAULT_FLAG 0
#include "BSB_LAN_defs.h"
static void esc(const char *p, size_t n) {
  putchar('"');
  for (size_t i = 0; i < n; i++) printf("%02x", (unsigned char)p[i]);
  putchar('"');
}
static void hexs(const char *p) { size_t n = 0; while (p && p[n]) n++; esc(p, n); }
int main() {
  printf("{\"types\":[");
  for (size_t i = 0; i < sizeof(optbl)/sizeof(optbl[0]); i++) {
    const auto &o = optbl[i];
    printf("%s[%d,%g,%d,%d,", i ? "," : "", (int)o.type, (double)o.operand, (int)o.payload_length, (int)o.precision);
    hexs(o.unit); printf("]");
  }
  printf("],\"params\":[");
  for (size_t i = 0; i < sizeof(cmdtbl)/sizeof(cmdtbl[0]); i++) {
    const auto &c = cmdtbl[i];
    printf("%s[%u,%d,%.1f,", i ? "," : "", (unsigned)c.cmd, (int)c.type, (double)c.line);
    hexs(c.desc); printf(",");
    if (c.enumstr) esc(c.enumstr, c.enumstr_len); else printf("\"\"");
    printf(",%u,%d,%d]", (unsigned)c.flags, (int)c.dev_fam, (int)c.dev_var);
  }
  printf("]}");
}
'''

with tempfile.TemporaryDirectory() as tmp:
    tmp = pathlib.Path(tmp)
    shutil.copytree(src / "localization", tmp / "localization")
    shutil.copy(src / "BSB_LAN_defs.h", tmp)
    shutil.copy(custom, tmp / "BSB_LAN_custom_defs.h")
    (tmp / "dump.cpp").write_text(DUMP)
    subprocess.run(["g++", "-w", "-fpermissive", "-o", "dump", "dump.cpp"], cwd=tmp, check=True)
    raw = json.loads(subprocess.run([tmp / "dump"], capture_output=True, check=True).stdout)

# Namen der VT_-Typen aus dem enum lesen
text = (src / "BSB_LAN_defs.h").read_text(errors="replace")
block = next(b for b in re.findall(r"typedef enum\s*\{(.*?)\}", text, re.S) if "VT_BIT" in b)
block = re.sub(r"//[^\n]*|/\*.*?\*/", "", block, flags=re.S)
names = [n.strip().split("=")[0].strip() for n in block.split(",") if n.strip()]

dec = lambda h: bytes.fromhex(h).decode("utf-8", "replace")
types = {names[t]: {"operand": op, "len": ln & 31, "precision": pr, "unit": dec(u).replace("&deg;", "°")}
         for t, op, ln, pr, u in raw["types"]}

def enum(h, custom_type):
    """Format: <1 oder 2 Byte Wert> ' ' <Text> \\0 ... ; CUSTOM-Typen haben vorab Index-Bytes."""
    b, res, c, idx = bytes.fromhex(h), [], 0, []
    if custom_type == "VT_CUSTOM_ENUM" or custom_type == "VT_CUSTOM_BIT":
        idx, c = [b[0]], 1
    elif custom_type == "VT_CUSTOM_BYTE":
        return [], list(b[:2])
    while c + 1 < len(b):
        if c + 2 < len(b) and b[c + 2] == 0x20:
            val, start = (b[c] << 8 | b[c + 1]), c + 3
        elif b[c + 1] == 0x20:
            val, start = b[c], c + 2
        else:
            break
        end = b.find(0, start)
        end = len(b) if end < 0 else end
        res.append([val, b[start:end].decode("utf-8", "replace").replace("&deg;", "°")])
        c = end + 1
    return res, idx

params = []
for cmd, t, line, desc, en, flags, fam, var in raw["params"]:
    if cmd in (0, 0xFFFFFFFF, 0xDEADBEEF):
        continue
    values, idx = enum(en, names[t]) if en else ([], [])
    p = {"c": cmd, "t": names[t], "n": line, "d": dec(desc).replace("&deg;", "°"), "f": flags, "fam": fam, "var": var}
    if values: p["e"] = values
    if idx: p["i"] = idx
    params.append(p)

out.write_text(json.dumps({"types": types, "params": params}, ensure_ascii=False, separators=(",", ":")))
print(len(params), "Einträge,", len(types), "Typen")
