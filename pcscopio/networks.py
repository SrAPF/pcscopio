"""Who owns an IP address and which country it is in, without asking anyone online."""
import array
import bisect
import functools
import gzip
import ipaddress
import json
import struct
import sys

from .texts import DATA

SHARED = ipaddress.ip_network("100.64.0.0/10")  # used by VPNs like Tailscale and by some providers


@functools.lru_cache(None)
def _database():
    data = gzip.decompress((DATA / "networks.bin.gz").read_bytes())
    length, = struct.unpack_from("<I", data)
    header = json.loads(data[4:4 + length])
    position, blocks = 4 + length, []
    for count, kind in zip(header["ranges"], "IQ"):
        for k in (kind, "I"):
            block = array.array(k)
            end = position + count * block.itemsize
            block.frombytes(data[position:end])
            if sys.byteorder == "big":
                block.byteswap()
            blocks.append(block)
            position = end
    return header, blocks


def date():
    return _database()[0]["date"]


def place(text):
    """(kind, company, country). Kind: 'self', 'local', 'private' or 'internet'."""
    ip = ipaddress.ip_address(text.split("%")[0])
    ip = getattr(ip, "ipv4_mapped", None) or ip
    if ip.is_loopback or ip.is_unspecified:
        return "self", "", ""
    if ip.version == 4 and ip in SHARED:
        return "private", "", ""
    if ip.is_private or ip.is_link_local or ip.is_multicast:
        return "local", "", ""
    header, (starts4, values4, starts6, values6) = _database()
    if ip.version == 4:
        index = values4[bisect.bisect_right(starts4, int(ip)) - 1]
    else:
        index = values6[bisect.bisect_right(starts6, int(ip) >> 64) - 1]
    company, country = header["table"][index]
    return "internet", company, country
