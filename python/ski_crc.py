"""
ski_crc.py - the row checksum used by SkiIMU firmware v1.1 and later.

Every data row ends with ",XX" where XX is two hex digits: the CRC-8 (polynomial 0x07,
start value 0, no reflection - the standard "CRC-8/SMBUS") of all characters of the row
BEFORE that last comma. Check value: crc8(b"123456789") == 0xF4.

Purpose: a USB link can drop or change a character and leave a number that still looks
valid (1.0283 -> 1.083). A mismatching checksum tells us the row is damaged, so it is
discarded instead of being trusted.
"""
from __future__ import annotations


def crc8(data: bytes) -> int:
    crc = 0
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = ((crc << 1) ^ 0x07) & 0xFF if crc & 0x80 else (crc << 1) & 0xFF
    return crc


def row_crc_status(line: str):
    """For a data line that should end in ',XX': returns True (checksum matches),
    False (does not match, or the tail is not two hex digits)."""
    i = line.rfind(",")
    if i < 0:
        return False
    tail = line[i + 1:].strip()
    if len(tail) != 2:
        return False
    try:
        want = int(tail, 16)
    except ValueError:
        return False
    try:
        got = crc8(line[:i].encode("ascii"))
    except UnicodeEncodeError:
        return False
    return got == want
