#!/usr/bin/env python3
"""Verify a Flatcar CrAU payload using update_engine's RSA signature scheme.

The parsing and signed byte range follow Flatcar update_engine
PayloadSigner::VerifySignedPayload. Only the pinned v1 payload format and
signature message version 2 are accepted.
"""

from __future__ import annotations

import argparse
import hashlib
import struct
import subprocess
import tempfile
from pathlib import Path


MAGIC = b"CrAU"
PAYLOAD_FORMAT_VERSION = 1
SIGNATURE_MESSAGE_VERSION = 2
HEADER_SIZE = 20


def read_varint(data: bytes, offset: int) -> tuple[int, int]:
    value = 0
    shift = 0
    while offset < len(data) and shift < 70:
        byte = data[offset]
        offset += 1
        value |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return value, offset
        shift += 7
    raise ValueError("invalid protobuf varint")


def fields(data: bytes):
    offset = 0
    while offset < len(data):
        tag, offset = read_varint(data, offset)
        field_number = tag >> 3
        wire_type = tag & 0x07
        if field_number == 0:
            raise ValueError("invalid protobuf field number")
        if wire_type == 0:
            value, offset = read_varint(data, offset)
        elif wire_type == 1:
            end = offset + 8
            value = data[offset:end]
            offset = end
        elif wire_type == 2:
            length, offset = read_varint(data, offset)
            end = offset + length
            value = data[offset:end]
            offset = end
        elif wire_type == 5:
            end = offset + 4
            value = data[offset:end]
            offset = end
        else:
            raise ValueError(f"unsupported protobuf wire type {wire_type}")
        if offset > len(data):
            raise ValueError("truncated protobuf field")
        yield field_number, wire_type, value


def scalar_field(message: bytes, wanted: int) -> int:
    values = [
        value
        for field_number, wire_type, value in fields(message)
        if field_number == wanted and wire_type == 0
    ]
    if len(values) != 1:
        raise ValueError(f"expected exactly one scalar field {wanted}")
    return values[0]


def signature_v2(signature_blob: bytes) -> bytes:
    signatures = [
        value
        for field_number, wire_type, value in fields(signature_blob)
        if field_number == 1 and wire_type == 2
    ]
    for signature_message in signatures:
        version = scalar_field(signature_message, 1)
        data_fields = [
            value
            for field_number, wire_type, value in fields(signature_message)
            if field_number == 2 and wire_type == 2
        ]
        if version == SIGNATURE_MESSAGE_VERSION and len(data_fields) == 1:
            return data_fields[0]
    raise ValueError("payload has no update_engine signature version 2")


def verify(payload_path: Path, public_key: Path) -> tuple[str, int]:
    file_size = payload_path.stat().st_size
    with payload_path.open("rb") as payload:
        header = payload.read(HEADER_SIZE)
    if len(header) != HEADER_SIZE:
        raise ValueError("truncated payload header")
    if header[:4] != MAGIC:
        raise ValueError("payload does not start with CrAU")
    version = struct.unpack(">Q", header[4:12])[0]
    if version != PAYLOAD_FORMAT_VERSION:
        raise ValueError(f"unsupported payload format version {version}")
    manifest_size = struct.unpack(">Q", header[12:20])[0]
    metadata_size = HEADER_SIZE + manifest_size
    with payload_path.open("rb") as payload:
        payload.seek(HEADER_SIZE)
        manifest = payload.read(manifest_size)
    if len(manifest) != manifest_size:
        raise ValueError("truncated payload manifest")

    signatures_offset = scalar_field(manifest, 4)
    signatures_size = scalar_field(manifest, 5)
    signed_size = metadata_size + signatures_offset
    if signed_size + signatures_size != file_size:
        raise ValueError("signature offset/size does not terminate at payload end")
    with payload_path.open("rb") as payload:
        payload.seek(signed_size)
        signature_blob = payload.read(signatures_size)
    if len(signature_blob) != signatures_size:
        raise ValueError("truncated signature blob")
    signature = signature_v2(signature_blob)

    signed_digest = hashlib.sha256()
    complete_digest = hashlib.sha256()
    position = 0
    with payload_path.open("rb") as payload:
        while chunk := payload.read(1024 * 1024):
            complete_digest.update(chunk)
            if position < signed_size:
                signed_digest.update(chunk[: signed_size - position])
            position += len(chunk)
    digest = signed_digest.digest()

    with tempfile.TemporaryDirectory(prefix="ok125-payload-verify-") as temp:
        temp_path = Path(temp)
        digest_path = temp_path / "digest.bin"
        signature_path = temp_path / "signature.bin"
        digest_path.write_bytes(digest)
        signature_path.write_bytes(signature)
        result = subprocess.run(
            [
                "openssl",
                "pkeyutl",
                "-verify",
                "-pubin",
                "-inkey",
                str(public_key),
                "-sigfile",
                str(signature_path),
                "-in",
                str(digest_path),
                "-pkeyopt",
                "digest:sha256",
                "-pkeyopt",
                "rsa_padding_mode:pkcs1",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
    if result.returncode != 0:
        detail = (result.stdout + result.stderr).strip()
        raise ValueError(f"RSA payload signature verification failed: {detail}")
    return complete_digest.hexdigest(), signed_size


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("payload", type=Path)
    parser.add_argument("--public-key", required=True, type=Path)
    args = parser.parse_args()
    digest, signed_size = verify(args.payload, args.public_key)
    print(
        f"PASS {args.payload.name} Flatcar update_engine RSA signature "
        f"sha256:{digest} signed_bytes:{signed_size}"
    )
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, struct.error) as error:
        print(f"FAIL {error}")
        raise SystemExit(1)
