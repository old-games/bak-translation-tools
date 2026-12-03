"""KRONDOR.EXE (v1.02) patches for the translation.

1. Font characters 0x80..0xDF.

The character width function (resident segment 0598:06A6, file offset 0x8426)
checks `0 <= c - first < count`, but all 8 of its call sites pass the
character sign-extended with `cbw`, so every byte >= 0x80 gets zero width
(word wrapping and justification break). The patch replaces
`mov al,X; cbw` with `movzx ax,X` of the same length (the game requires a 386
anyway). Glyph drawing itself (0598:0407) already treats characters as
unsigned.

2. Wider dialog topic buttons. Overlay 143 lays out the topic buttons in a grid
of 4 (records of 33 bytes, as in REQ_*.DAT: x at +0Bh, width at +0Fh): x =
12 + 75 * column, width 70, the GoodBye button at x = 237. The patch stretches
the grid over the screen: x = 3 + 78 * column (3, 81, 159, 237), width 76, the
right edge 312 (the screen border is at 317); GoodBye stays at x = 237.

3. Declension of hero names. The @ substitution (overlay 142, file 0x3B49A)
checks whether the character after @ is a digit (@N = text variable N, else @
is the active hero's name) via the ctype table [bx+3635h], but takes the
character with `cbw`: for bytes >= 0x80 the index is negative and the garbage
before the table marks many Cyrillic letters as digits (0xB3, 0xAE of the
endings -u, -om among them), so such an ending prints a garbage variable and
loses its letter. `movzx` makes the check unsigned (the upper half of the table
is zero): Russian endings may follow the name directly.

4. Answer buttons (Yes/No, the temple's Talk/Cure/Bless/Done...). Overlay 143,
function at file 0x3D917, lays them out in the dialog window: all buttons as
wide as the widest label + 10, centers at 4 + (i + 1) * window width / (n + 1).
In the temple (a 270 px window, 4 buttons, a step of 54 px) a 45 px label
already makes the buttons overlap. The patch gives every button its own width
(label + 10, stored by the first loop right after measuring the label) and
spaces them with equal gaps: gap = (window width - sum of widths) / (n + 1),
x0 = gap + 4. The far calls of the first loop (relocated segment words at
0x3D9B3, 0x3D9C3, 0x3D9F7) stay in place.
"""

from pathlib import Path

from cyclopts import App

app = App(name="exe", help="Operations on KRONDOR.EXE")

EXE_SIZE = 454960

# file offset: (original bytes, patched bytes)
PATCHES: dict[int, tuple[bytes, bytes]] = {
    0x039654: (bytes.fromhex("8a0798"), bytes.fromhex("0fb607")),
    0x03974C: (bytes.fromhex("8a0798"), bytes.fromhex("0fb607")),
    0x03DF59: (bytes.fromhex("268a0798"), bytes.fromhex("260fb607")),
    0x03F718: (bytes.fromhex("8a460698"), bytes.fromhex("0fb64606")),
    0x03FAEE: (bytes.fromhex("268a0798"), bytes.fromhex("260fb607")),
    0x06E12A: (bytes.fromhex("8a46fe98"), bytes.fromhex("0fb646fe")),
    0x06E154: (bytes.fromhex("8a46fc98"), bytes.fromhex("0fb646fc")),
    0x06E402: (bytes.fromhex("8a46fe98"), bytes.fromhex("0fb646fe")),
    # the character after @ (overlay 142)
    0x03B4A6: (bytes.fromhex("268a470198"), bytes.fromhex("260fb64701")),
    # dialog topic buttons (overlay 143)
    0x03D751: (bytes.fromhex("6bd24b"), bytes.fromhex("6bd24e")),  # imul dx, 75 -> 78
    0x03D754: (bytes.fromhex("83c20c"), bytes.fromhex("83c203")),  # add dx, 12 -> 3
    0x03D7BF: (bytes.fromhex("c7470f4600"), bytes.fromhex("c7470f4c00")),  # width 76
    # answer buttons (overlay 143): push bx / push word [bx+15h] before the
    # width call; after it pop bx / add ax,10 / mov [bx+0Fh],ax / add [bp-2],ax
    0x03D9E7: (
        bytes.fromhex("8bc76bc0218b5ef403d8ff7715"),
        bytes.fromhex("53ff7715") + b"\x90" * 9,
    ),
    0x03D9FA: (
        bytes.fromhex("050a008bc83b46fe7e03894efe"),
        bytes.fromhex("5b83c00a89470f0146fe") + b"\x90" * 3,
    ),
    # the layout loop: equal gaps between buttons of their own widths
    0x03DA11: (
        bytes.fromhex(
            "8b440a8b5c0e4399f7fb8bc833ffe9ad008bc76bc0218b5ef403d8c70706008bc705"
            "80008bd76bd2218b5ef403da8947028bc76bc0218b5ef403d8c7470590008bc76bc0"
            "218b5ef403d8c64704018bc740f7e9050400508b46fe992bc2d1f85a2bd08bc76bc0"
            "218b5ef403d889570ba07820b400050b008b56fc2bd08bc76bc0218b5ef403d88957"
            "0d8bc76bc0218b5ef403d88b46fe89470fa07820b4000504008bd76bd2218b5ef403"
            "da8947118bc76bc0218b5ef403d8c7471d020047397c0e7e03e94bff"
        ),
        bytes.fromhex(
            "8b440a2b46fe8b5c0e4399f7fb89c189c283c20431ffeb406bdf21035ef4c7070600"
            "8d858000894702c747059000c647040189570b03570f01caa07820b4005083c00bf7"
            "d80346fc89470d5883c004894711c7471d020047397c0e7fbb"
        )
        + b"\x90" * 105,
    ),
}
# the width of a topic button after the patch (baktt.keyword checks topics)
TOPIC_BUTTON_WIDTH = 76


@app.command(name="patch")
def patch_command(exe_path: Path) -> None:
    """Patch KRONDOR.EXE in place (running it again changes nothing)."""
    patch_exe(exe_path)


def patch_exe(exe_path: Path) -> int:
    """Return the number of applied changes; already patched places are skipped."""
    data = bytearray(exe_path.read_bytes())
    if len(data) != EXE_SIZE:
        raise ValueError(f"{exe_path}: size {len(data)}, expected {EXE_SIZE} (v1.02)")
    applied = 0
    for offset, (old, new) in PATCHES.items():
        current = bytes(data[offset : offset + len(old)])
        if current == new:
            continue
        if current != old:
            raise ValueError(
                f"{exe_path}: 0x{offset:06X} is {current.hex()}, expected {old.hex()}"
            )
        data[offset : offset + len(new)] = new
        applied += 1
    exe_path.write_bytes(data)
    print(f"{exe_path}: applied {applied} of {len(PATCHES)} changes")
    return applied
