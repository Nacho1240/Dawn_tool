"""Hash de nombres de campo de los RGD.

Los RGD no guardan los nombres de las claves, solo un hash: `lookup2` de Bob
Jenkins (1996, dominio público) con valor inicial 0. Comprobado con archivos
reales de Dark Crusade (docs/REFERENCIA.md, sección 0).

Implementación propia a partir de la descripción pública del algoritmo.
"""

from __future__ import annotations

_M = 0xFFFFFFFF
_GOLDEN = 0x9E3779B9


def _mix(a: int, b: int, c: int) -> tuple[int, int, int]:
    a = (a - b - c) & _M; a ^= c >> 13
    b = (b - c - a) & _M; b ^= (a << 8) & _M
    c = (c - a - b) & _M; c ^= b >> 13
    a = (a - b - c) & _M; a ^= c >> 12
    b = (b - c - a) & _M; b ^= (a << 16) & _M
    c = (c - a - b) & _M; c ^= b >> 5
    a = (a - b - c) & _M; a ^= c >> 3
    b = (b - c - a) & _M; b ^= (a << 10) & _M
    c = (c - a - b) & _M; c ^= b >> 15
    return a, b, c


def lookup2(data: bytes, initval: int = 0) -> int:
    """lookup2 de Bob Jenkins sobre bytes."""
    length = len(data)
    a = b = _GOLDEN
    c = initval & _M
    i = 0
    rest = length
    while rest >= 12:
        a = (a + int.from_bytes(data[i:i + 4], "little")) & _M
        b = (b + int.from_bytes(data[i + 4:i + 8], "little")) & _M
        c = (c + int.from_bytes(data[i + 8:i + 12], "little")) & _M
        a, b, c = _mix(a, b, c)
        i += 12
        rest -= 12
    c = (c + length) & _M
    tail = data[i:]
    # El primer byte de c queda reservado para el largo: los bytes 8-10 van desplazados.
    for j, byte in enumerate(tail):
        if j < 4:
            a = (a + (byte << (8 * j))) & _M
        elif j < 8:
            b = (b + (byte << (8 * (j - 4)))) & _M
        else:
            c = (c + (byte << (8 * (j - 7)))) & _M
    return _mix(a, b, c)[2]


def name_hash(name: str) -> int:
    """Hash de un nombre de clave tal como lo guarda un RGD de Dark Crusade."""
    return lookup2(name.encode("ascii"))
