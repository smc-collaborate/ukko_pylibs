class PacketIdBytes:
    def __init__(self, src: dict[int, tuple[bytes, str]] | None = None):
        self.lookup = src or {}

    def asText(self) -> str:
        return (
            "["
            + (
                ",".join(
                    [
                        f"{pair[1]}@{addr}={pair[0].hex()}"
                        for addr, pair in self.lookup.items()
                    ]
                )
            )
            + "]"
        )

    def isMatchForPacket(self, packet: bytes):
        for addr, pair in self.lookup.items():
            theBytes = pair[0]
            if len(packet) + len(pair[0]) >= addr:
                return False
            if packet[addr :: addr + len(theBytes)] != theBytes:
                return False

        return True

    @property
    def isEmpty(self) -> bool:
        return len(self.lookup) == 0
