"""Lightweight media container signature checks for post-scan local files."""


def validate_media_signature(content_type, header):
    """Check a container signature; decoding and sanitization remain separate."""
    media_type = str(content_type or "").split(";", 1)[0].strip().lower()
    if not isinstance(header, (bytes, bytearray)):
        return False
    if media_type == "audio/webm":
        return header.startswith(b"\x1a\x45\xdf\xa3")
    if media_type == "audio/mp4":
        return len(header) >= 12 and header[4:8] == b"ftyp"
    if media_type == "audio/mpeg":
        return header.startswith(b"ID3") or (
            len(header) >= 2 and header[0] == 0xFF and (header[1] & 0xE0) == 0xE0
        )
    if media_type in {"audio/wav", "audio/x-wav"}:
        return len(header) >= 12 and header[:4] in {b"RIFF", b"RF64"} and header[8:12] == b"WAVE"
    return False


def validate_media_file_signature(content_type, path):
    """Read at most 64 bytes from an already malware-cleared local file."""
    try:
        with open(path, "rb") as media_file:
            header = media_file.read(64)
    except OSError:
        return False
    return validate_media_signature(content_type, header)
