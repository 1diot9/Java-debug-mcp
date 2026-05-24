"""JDWP (Java Debug Wire Protocol) client implementation.

Pure Python async implementation of JDWP protocol over TCP.
Reference: https://docs.oracle.com/javase/8/docs/technotes/guides/jpda/jdwp-spec.html
"""

import asyncio
import struct
from dataclasses import dataclass, field
from typing import Callable, Awaitable, Optional

from .logger import get_module_logger

logger = get_module_logger("jdwp")


# ============== Constants ==============

JDWP_HANDSHAKE = b"JDWP-Handshake"

# Command sets
CS_VIRTUAL_MACHINE = 1
CS_REFERENCE_TYPE = 2
CS_CLASS_TYPE = 3
CS_ARRAY_TYPE = 4
CS_INTERFACE_TYPE = 5
CS_METHOD = 6
CS_FIELD = 8
CS_OBJECT_REFERENCE = 9
CS_STRING_REFERENCE = 10
CS_THREAD_REFERENCE = 11
CS_THREAD_GROUP_REFERENCE = 12
CS_ARRAY_REFERENCE = 13
CS_CLASS_LOADER_REFERENCE = 14
CS_EVENT_REQUEST = 15
CS_STACK_FRAME = 16
CS_CLASS_OBJECT_REFERENCE = 17
CS_EVENT = 64

# VirtualMachine commands
VM_VERSION = 1
VM_CLASSES_BY_SIGNATURE = 2
VM_ALL_THREADS = 4
VM_ID_SIZES = 7
VM_RESUME = 9
VM_DISPOSE = 6

# ReferenceType commands
RT_SIGNATURE = 1
RT_FIELDS = 4
RT_METHODS = 5
RT_SOURCE_FILE = 7

# Method commands
METHOD_LINE_TABLE = 1
METHOD_VARIABLE_TABLE = 2

# ThreadReference commands
TR_NAME = 1
TR_RESUME = 3
TR_STATUS = 4
TR_FRAMES = 6

# StackFrame commands
SF_GET_VALUES = 1

# StringReference commands
SR_VALUE = 1

# EventRequest commands
ER_SET = 1
ER_CLEAR = 2

# Event kinds
EK_SINGLE_STEP = 1
EK_BREAKPOINT = 2
EK_FRAME_POP = 3
EK_EXCEPTION = 4
EK_USER_DEFINED = 5
EK_THREAD_START = 6
EK_THREAD_DEATH = 7
EK_CLASS_PREPARE = 8
EK_CLASS_UNLOAD = 9
EK_CLASS_LOAD = 10
EK_FIELD_ACCESS = 20
EK_FIELD_MODIFICATION = 21
EK_EXCEPTION_CATCH = 30
EK_METHOD_ENTRY = 40
EK_METHOD_EXIT = 41
EK_VM_START = 90
EK_VM_DEATH = 99

# Step depth
STEP_INTO = 0
STEP_OVER = 1
STEP_OUT = 2

# Step size
STEP_MIN = 0
STEP_LINE = 1

# Suspend policy
SP_NONE = 0
SP_EVENT_THREAD = 1
SP_ALL = 2

# Event modifiers
MOD_LOCATION_ONLY = 7
MOD_STEP = 10

# Type tags
TT_CLASS = 1
TT_INTERFACE = 2
TT_ARRAY = 3

# JDWP value tags
TAG_ARRAY = 91       # '[' - array object
TAG_BYTE = 66        # 'B'
TAG_CHAR = 67        # 'C'
TAG_OBJECT = 76      # 'L' - object
TAG_FLOAT = 70       # 'F'
TAG_DOUBLE = 68      # 'D'
TAG_INT = 73         # 'I'
TAG_LONG = 74        # 'J'
TAG_SHORT = 83       # 'S'
TAG_VOID = 86        # 'V'
TAG_BOOLEAN = 90     # 'Z'
TAG_STRING = 115     # 's' - String object
TAG_THREAD = 116     # 't' - Thread object
TAG_THREAD_GROUP = 103  # 'g'
TAG_CLASS_LOADER = 108  # 'l'
TAG_CLASS_OBJECT = 99   # 'c'

# Thread status
TS_ZOMBIE = 0
TS_RUNNING = 1
TS_SLEEPING = 2
TS_MONITOR = 3
TS_WAIT = 4

THREAD_STATUS_NAMES = {
    TS_ZOMBIE: "zombie",
    TS_RUNNING: "running",
    TS_SLEEPING: "sleeping",
    TS_MONITOR: "monitor",
    TS_WAIT: "waiting",
}

# Suspend status
SUSPEND_STATUS_SUSPENDED = 1

# Error codes
JDWP_ERRORS = {
    0: "NONE",
    10: "INVALID_THREAD",
    11: "INVALID_THREAD_GROUP",
    12: "INVALID_PRIORITY",
    13: "THREAD_NOT_SUSPENDED",
    14: "THREAD_SUSPENDED",
    20: "INVALID_OBJECT",
    21: "INVALID_CLASS",
    22: "CLASS_NOT_PREPARED",
    23: "INVALID_METHODID",
    24: "INVALID_LOCATION",
    25: "INVALID_FIELDID",
    30: "INVALID_FRAMEID",
    31: "NO_MORE_FRAMES",
    32: "OPAQUE_FRAME",
    33: "NOT_CURRENT_FRAME",
    34: "TYPE_MISMATCH",
    35: "INVALID_SLOT",
    40: "DUPLICATE",
    41: "NOT_FOUND",
    50: "INVALID_MONITOR",
    51: "NOT_MONITOR_OWNER",
    52: "INTERRUPT",
    60: "INVALID_CLASS_FORMAT",
    61: "CIRCULAR_CLASS_DEFINITION",
    62: "FAILS_VERIFICATION",
    63: "ADD_METHOD_NOT_IMPLEMENTED",
    64: "SCHEMA_CHANGE_NOT_IMPLEMENTED",
    65: "INVALID_TYPESTATE",
    66: "HIERARCHY_CHANGE_NOT_IMPLEMENTED",
    67: "DELETE_METHOD_NOT_IMPLEMENTED",
    68: "UNSUPPORTED_VERSION",
    69: "NAMES_DONT_MATCH",
    70: "CLASS_MODIFIERS_CHANGE_NOT_IMPLEMENTED",
    71: "METHOD_MODIFIERS_CHANGE_NOT_IMPLEMENTED",
    99: "NOT_IMPLEMENTED",
    100: "NULL_POINTER",
    101: "ABSENT_INFORMATION",
    102: "INVALID_EVENT_TYPE",
    110: "ILLEGAL_ARGUMENT",
    112: "OUT_OF_MEMORY",
    113: "ACCESS_DENIED",
    115: "VM_DEAD",
    500: "INTERNAL",
    502: "UNATTACHED_THREAD",
    503: "INVALID_TAG",
    504: "ALREADY_INVOKING",
    506: "INVALID_INDEX",
    507: "INVALID_LENGTH",
    508: "INVALID_STRING",
    509: "INVALID_CLASS_LOADER",
    510: "INVALID_ARRAY",
    511: "TRANSPORT_LOAD",
    512: "TRANSPORT_INIT",
    513: "NATIVE_METHOD",
    514: "INVALID_COUNT",
}


class JdwpError(Exception):
    """JDWP protocol error."""
    def __init__(self, error_code: int, message: str = ""):
        self.error_code = error_code
        name = JDWP_ERRORS.get(error_code, f"UNKNOWN({error_code})")
        super().__init__(message or f"JDWP error: {name} (code={error_code})")


# ============== Data Structures ==============

@dataclass
class IDSizes:
    """Sizes of various JDWP ID types."""
    field_id_size: int = 8
    method_id_size: int = 8
    object_id_size: int = 8
    reference_type_id_size: int = 8
    frame_id_size: int = 8


@dataclass
class JdwpPacket:
    """A JDWP packet (command or reply)."""
    id: int
    flags: int  # 0x00 = command, 0x80 = reply
    # Command packet fields
    command_set: int = 0
    command: int = 0
    # Reply packet fields
    error_code: int = 0
    data: bytes = b""

    @property
    def is_reply(self) -> bool:
        return (self.flags & 0x80) != 0


# ============== Reader/Writer ==============

class JdwpReader:
    """Read JDWP types from a byte buffer."""

    def __init__(self, data: bytes, id_sizes: IDSizes):
        self._data = data
        self._pos = 0
        self._id_sizes = id_sizes

    @property
    def remaining(self) -> int:
        return len(self._data) - self._pos

    def read_bytes(self, n: int) -> bytes:
        if self._pos + n > len(self._data):
            raise ValueError(f"Buffer underflow: need {n} bytes, have {self.remaining}")
        result = self._data[self._pos:self._pos + n]
        self._pos += n
        return result

    def read_byte(self) -> int:
        return self.read_bytes(1)[0]

    def read_boolean(self) -> bool:
        return self.read_byte() != 0

    def read_short(self) -> int:
        return struct.unpack(">h", self.read_bytes(2))[0]

    def read_int(self) -> int:
        return struct.unpack(">i", self.read_bytes(4))[0]

    def read_long(self) -> int:
        return struct.unpack(">q", self.read_bytes(8))[0]

    def read_float(self) -> float:
        return struct.unpack(">f", self.read_bytes(4))[0]

    def read_double(self) -> float:
        return struct.unpack(">d", self.read_bytes(8))[0]

    def read_string(self) -> str:
        length = self.read_int()
        return self.read_bytes(length).decode("utf-8")

    def _read_id(self, size: int) -> int:
        data = self.read_bytes(size)
        result = 0
        for b in data:
            result = (result << 8) | b
        return result

    def read_object_id(self) -> int:
        return self._read_id(self._id_sizes.object_id_size)

    def read_reference_type_id(self) -> int:
        return self._read_id(self._id_sizes.reference_type_id_size)

    def read_method_id(self) -> int:
        return self._read_id(self._id_sizes.method_id_size)

    def read_field_id(self) -> int:
        return self._read_id(self._id_sizes.field_id_size)

    def read_frame_id(self) -> int:
        return self._read_id(self._id_sizes.frame_id_size)

    def read_thread_id(self) -> int:
        return self.read_object_id()

    def read_location(self) -> dict:
        """Read a JDWP Location (type_tag, class_id, method_id, index)."""
        type_tag = self.read_byte()
        class_id = self.read_reference_type_id()
        method_id = self.read_method_id()
        index = self.read_long()
        return {
            "type_tag": type_tag,
            "class_id": class_id,
            "method_id": method_id,
            "index": index,
        }

    def read_tagged_value(self) -> dict:
        """Read a tagged value (tag byte + value)."""
        tag = self.read_byte()
        return {"tag": tag, "value": self._read_value_by_tag(tag)}

    def _read_value_by_tag(self, tag: int):
        if tag == TAG_BYTE:
            return self.read_byte()
        elif tag == TAG_BOOLEAN:
            return self.read_boolean()
        elif tag == TAG_CHAR:
            return chr(struct.unpack(">H", self.read_bytes(2))[0])
        elif tag == TAG_SHORT:
            return self.read_short()
        elif tag == TAG_INT:
            return self.read_int()
        elif tag == TAG_LONG:
            return self.read_long()
        elif tag == TAG_FLOAT:
            return self.read_float()
        elif tag == TAG_DOUBLE:
            return self.read_double()
        elif tag == TAG_VOID:
            return None
        elif tag in (TAG_OBJECT, TAG_STRING, TAG_THREAD, TAG_THREAD_GROUP,
                     TAG_CLASS_LOADER, TAG_CLASS_OBJECT, TAG_ARRAY):
            return self.read_object_id()
        else:
            return self.read_object_id()

    def read_untagged_value(self, tag: int):
        """Read a value without tag prefix, given the expected tag."""
        return self._read_value_by_tag(tag)


class JdwpWriter:
    """Write JDWP types to a byte buffer."""

    def __init__(self, id_sizes: IDSizes):
        self._buf = bytearray()
        self._id_sizes = id_sizes

    def get_bytes(self) -> bytes:
        return bytes(self._buf)

    def write_bytes(self, data: bytes):
        self._buf.extend(data)

    def write_byte(self, value: int):
        self._buf.append(value & 0xFF)

    def write_boolean(self, value: bool):
        self.write_byte(1 if value else 0)

    def write_short(self, value: int):
        self._buf.extend(struct.pack(">h", value))

    def write_int(self, value: int):
        self._buf.extend(struct.pack(">i", value))

    def write_long(self, value: int):
        self._buf.extend(struct.pack(">q", value))

    def write_string(self, value: str):
        encoded = value.encode("utf-8")
        self.write_int(len(encoded))
        self._buf.extend(encoded)

    def _write_id(self, value: int, size: int):
        for i in range(size - 1, -1, -1):
            self._buf.append((value >> (i * 8)) & 0xFF)

    def write_object_id(self, value: int):
        self._write_id(value, self._id_sizes.object_id_size)

    def write_reference_type_id(self, value: int):
        self._write_id(value, self._id_sizes.reference_type_id_size)

    def write_method_id(self, value: int):
        self._write_id(value, self._id_sizes.method_id_size)

    def write_field_id(self, value: int):
        self._write_id(value, self._id_sizes.field_id_size)

    def write_frame_id(self, value: int):
        self._write_id(value, self._id_sizes.frame_id_size)

    def write_thread_id(self, value: int):
        self.write_object_id(value)

    def write_location(self, type_tag: int, class_id: int, method_id: int, index: int):
        self.write_byte(type_tag)
        self.write_reference_type_id(class_id)
        self.write_method_id(method_id)
        self.write_long(index)


# ============== Connection ==============

class JdwpConnection:
    """Async JDWP connection over TCP."""

    def __init__(self):
        self._reader: Optional[asyncio.StreamReader] = None
        self._writer: Optional[asyncio.StreamWriter] = None
        self._id_sizes = IDSizes()
        self._next_id = 1
        self._pending: dict[int, asyncio.Future] = {}
        self._recv_task: Optional[asyncio.Task] = None
        self._event_callback: Optional[Callable[[JdwpPacket], Awaitable[None]]] = None
        self._connected = False

    @property
    def id_sizes(self) -> IDSizes:
        return self._id_sizes

    @property
    def connected(self) -> bool:
        return self._connected

    def set_event_callback(self, callback: Callable[[JdwpPacket], Awaitable[None]]):
        self._event_callback = callback

    async def connect(self, host: str, port: int, timeout: float = 5.0):
        """Connect to a JDWP endpoint and perform handshake."""
        logger.info("JDWP connecting to %s:%d", host, port)
        try:
            self._reader, self._writer = await asyncio.wait_for(
                asyncio.open_connection(host, port),
                timeout=timeout,
            )
        except asyncio.TimeoutError:
            raise TimeoutError(f"Connection to {host}:{port} timed out")
        except OSError as e:
            raise ConnectionRefusedError(f"Cannot connect to {host}:{port}: {e}")

        # JDWP handshake
        self._writer.write(JDWP_HANDSHAKE)
        await self._writer.drain()

        try:
            response = await asyncio.wait_for(
                self._reader.readexactly(len(JDWP_HANDSHAKE)),
                timeout=timeout,
            )
        except (asyncio.TimeoutError, asyncio.IncompleteReadError):
            await self._close_transport()
            raise ConnectionError("JDWP handshake failed: no valid response")

        if response != JDWP_HANDSHAKE:
            await self._close_transport()
            raise ConnectionError(f"JDWP handshake failed: got {response!r}")

        self._connected = True

        # Start receive loop
        self._recv_task = asyncio.create_task(self._recv_loop())

        # Get ID sizes
        await self._fetch_id_sizes()
        logger.info("JDWP handshake OK, id_sizes fetched")

    async def disconnect(self):
        """Disconnect from the JDWP endpoint."""
        if not self._connected:
            return
        logger.info("JDWP disconnecting")
        self._connected = False

        # Try to send VM.Dispose
        try:
            w = JdwpWriter(self._id_sizes)
            await self._send_raw(CS_VIRTUAL_MACHINE, VM_DISPOSE, w.get_bytes())
        except Exception:
            pass

        # Cancel recv loop
        if self._recv_task and not self._recv_task.done():
            self._recv_task.cancel()
            try:
                await self._recv_task
            except (asyncio.CancelledError, Exception):
                pass

        # Cancel pending futures
        for fut in self._pending.values():
            if not fut.done():
                fut.set_exception(ConnectionError("Disconnected"))
        self._pending.clear()

        await self._close_transport()

    async def _close_transport(self):
        if self._writer:
            try:
                self._writer.close()
                await self._writer.wait_closed()
            except Exception:
                pass
            self._writer = None
            self._reader = None

    async def send_command(self, cmd_set: int, cmd: int, data: bytes = b"") -> JdwpPacket:
        """Send a command and wait for its reply."""
        if not self._connected:
            raise ConnectionError("Not connected to JDWP")

        pkt_id = self._next_id
        self._next_id += 1

        future: asyncio.Future[JdwpPacket] = asyncio.get_running_loop().create_future()
        self._pending[pkt_id] = future

        # Build packet: length(4) + id(4) + flags(1) + cmd_set(1) + cmd(1) + data
        length = 11 + len(data)
        header = struct.pack(">IiBB", length, pkt_id, 0, cmd_set) + struct.pack("B", cmd)
        logger.debug("JDWP cmd: set=%d cmd=%d (%d bytes)", cmd_set, cmd, len(data))
        self._writer.write(header + data)
        await self._writer.drain()

        try:
            reply = await asyncio.wait_for(future, timeout=10.0)
        except asyncio.TimeoutError:
            self._pending.pop(pkt_id, None)
            raise TimeoutError(f"JDWP command timeout: set={cmd_set} cmd={cmd}")

        if reply.error_code != 0:
            logger.warning("JDWP error: set=%d cmd=%d code=%d (%s)",
                           cmd_set, cmd, reply.error_code,
                           JDWP_ERRORS.get(reply.error_code, "UNKNOWN"))
            raise JdwpError(reply.error_code)

        return reply

    async def _send_raw(self, cmd_set: int, cmd: int, data: bytes = b"") -> int:
        """Send without waiting for reply. Returns packet ID."""
        pkt_id = self._next_id
        self._next_id += 1
        length = 11 + len(data)
        header = struct.pack(">IiBB", length, pkt_id, 0, cmd_set) + struct.pack("B", cmd)
        self._writer.write(header + data)
        await self._writer.drain()
        return pkt_id

    async def _recv_loop(self):
        """Background task to read and dispatch packets."""
        try:
            while self._connected and self._reader:
                # Read packet header (11 bytes)
                header = await self._reader.readexactly(11)
                length, pkt_id, flags = struct.unpack(">IiB", header[:9])
                data_len = length - 11

                if flags & 0x80:
                    # Reply packet
                    error_code = struct.unpack(">H", header[9:11])[0]
                    data = await self._reader.readexactly(data_len) if data_len > 0 else b""
                    packet = JdwpPacket(
                        id=pkt_id, flags=flags,
                        error_code=error_code, data=data,
                    )
                    future = self._pending.pop(pkt_id, None)
                    if future and not future.done():
                        future.set_result(packet)
                else:
                    # Command packet (event from VM)
                    cmd_set = header[9]
                    cmd = header[10]
                    data = await self._reader.readexactly(data_len) if data_len > 0 else b""
                    logger.debug("JDWP event packet: cmd_set=%d cmd=%d (%d bytes)", cmd_set, cmd, data_len)
                    packet = JdwpPacket(
                        id=pkt_id, flags=flags,
                        command_set=cmd_set, command=cmd, data=data,
                    )
                    if self._event_callback:
                        asyncio.create_task(self._event_callback(packet))

        except asyncio.IncompleteReadError:
            pass
        except asyncio.CancelledError:
            raise
        except Exception as e:
            logger.error("JDWP recv loop error: %s", e)
        finally:
            self._connected = False
            for fut in self._pending.values():
                if not fut.done():
                    fut.set_exception(ConnectionError("Connection lost"))
            self._pending.clear()

    async def _fetch_id_sizes(self):
        """Fetch ID sizes from VM."""
        reply = await self.send_command(CS_VIRTUAL_MACHINE, VM_ID_SIZES)
        r = JdwpReader(reply.data, IDSizes())
        self._id_sizes.field_id_size = r.read_int()
        self._id_sizes.method_id_size = r.read_int()
        self._id_sizes.object_id_size = r.read_int()
        self._id_sizes.reference_type_id_size = r.read_int()
        self._id_sizes.frame_id_size = r.read_int()

    def create_reader(self, data: bytes) -> JdwpReader:
        return JdwpReader(data, self._id_sizes)

    def create_writer(self) -> JdwpWriter:
        return JdwpWriter(self._id_sizes)

    # ============== High-level Protocol Methods ==============

    async def vm_version(self) -> dict:
        reply = await self.send_command(CS_VIRTUAL_MACHINE, VM_VERSION)
        r = self.create_reader(reply.data)
        return {
            "description": r.read_string(),
            "jdwp_major": r.read_int(),
            "jdwp_minor": r.read_int(),
            "vm_version": r.read_string(),
            "vm_name": r.read_string(),
        }

    async def vm_all_threads(self) -> list[int]:
        reply = await self.send_command(CS_VIRTUAL_MACHINE, VM_ALL_THREADS)
        r = self.create_reader(reply.data)
        count = r.read_int()
        return [r.read_thread_id() for _ in range(count)]

    async def vm_classes_by_signature(self, signature: str) -> list[dict]:
        w = self.create_writer()
        w.write_string(signature)
        reply = await self.send_command(CS_VIRTUAL_MACHINE, VM_CLASSES_BY_SIGNATURE, w.get_bytes())
        r = self.create_reader(reply.data)
        count = r.read_int()
        classes = []
        for _ in range(count):
            classes.append({
                "type_tag": r.read_byte(),
                "type_id": r.read_reference_type_id(),
                "status": r.read_int(),
            })
        return classes

    async def vm_resume(self):
        await self.send_command(CS_VIRTUAL_MACHINE, VM_RESUME)

    async def rt_methods(self, ref_type_id: int) -> list[dict]:
        w = self.create_writer()
        w.write_reference_type_id(ref_type_id)
        reply = await self.send_command(CS_REFERENCE_TYPE, RT_METHODS, w.get_bytes())
        r = self.create_reader(reply.data)
        count = r.read_int()
        methods = []
        for _ in range(count):
            methods.append({
                "method_id": r.read_method_id(),
                "name": r.read_string(),
                "signature": r.read_string(),
                "mod_bits": r.read_int(),
            })
        return methods

    async def rt_signature(self, ref_type_id: int) -> str:
        w = self.create_writer()
        w.write_reference_type_id(ref_type_id)
        reply = await self.send_command(CS_REFERENCE_TYPE, RT_SIGNATURE, w.get_bytes())
        r = self.create_reader(reply.data)
        return r.read_string()

    async def rt_source_file(self, ref_type_id: int) -> str:
        w = self.create_writer()
        w.write_reference_type_id(ref_type_id)
        reply = await self.send_command(CS_REFERENCE_TYPE, RT_SOURCE_FILE, w.get_bytes())
        r = self.create_reader(reply.data)
        return r.read_string()

    async def rt_fields(self, ref_type_id: int) -> list[dict]:
        w = self.create_writer()
        w.write_reference_type_id(ref_type_id)
        reply = await self.send_command(CS_REFERENCE_TYPE, RT_FIELDS, w.get_bytes())
        r = self.create_reader(reply.data)
        count = r.read_int()
        fields = []
        for _ in range(count):
            fields.append({
                "field_id": r.read_field_id(),
                "name": r.read_string(),
                "signature": r.read_string(),
                "mod_bits": r.read_int(),
            })
        return fields

    async def method_line_table(self, ref_type_id: int, method_id: int) -> dict:
        w = self.create_writer()
        w.write_reference_type_id(ref_type_id)
        w.write_method_id(method_id)
        reply = await self.send_command(CS_METHOD, METHOD_LINE_TABLE, w.get_bytes())
        r = self.create_reader(reply.data)
        start = r.read_long()
        end = r.read_long()
        count = r.read_int()
        lines = []
        for _ in range(count):
            lines.append({
                "code_index": r.read_long(),
                "line_number": r.read_int(),
            })
        return {"start": start, "end": end, "lines": lines}

    async def method_variable_table(self, ref_type_id: int, method_id: int) -> dict:
        w = self.create_writer()
        w.write_reference_type_id(ref_type_id)
        w.write_method_id(method_id)
        reply = await self.send_command(CS_METHOD, METHOD_VARIABLE_TABLE, w.get_bytes())
        r = self.create_reader(reply.data)
        arg_count = r.read_int()
        slot_count = r.read_int()
        slots = []
        for _ in range(slot_count):
            slots.append({
                "code_index": r.read_long(),
                "name": r.read_string(),
                "signature": r.read_string(),
                "length": r.read_int(),
                "slot": r.read_int(),
            })
        return {"arg_count": arg_count, "slots": slots}

    async def thread_name(self, thread_id: int) -> str:
        w = self.create_writer()
        w.write_thread_id(thread_id)
        reply = await self.send_command(CS_THREAD_REFERENCE, TR_NAME, w.get_bytes())
        r = self.create_reader(reply.data)
        return r.read_string()

    async def thread_status(self, thread_id: int) -> dict:
        w = self.create_writer()
        w.write_thread_id(thread_id)
        reply = await self.send_command(CS_THREAD_REFERENCE, TR_STATUS, w.get_bytes())
        r = self.create_reader(reply.data)
        status = r.read_int()
        suspend_status = r.read_int()
        return {
            "status": status,
            "status_name": THREAD_STATUS_NAMES.get(status, f"unknown({status})"),
            "suspended": (suspend_status & SUSPEND_STATUS_SUSPENDED) != 0,
        }

    async def thread_frames(self, thread_id: int, start: int = 0, length: int = -1) -> list[dict]:
        w = self.create_writer()
        w.write_thread_id(thread_id)
        w.write_int(start)
        w.write_int(length)
        reply = await self.send_command(CS_THREAD_REFERENCE, TR_FRAMES, w.get_bytes())
        r = self.create_reader(reply.data)
        count = r.read_int()
        frames = []
        for _ in range(count):
            frame_id = r.read_frame_id()
            location = r.read_location()
            frames.append({"frame_id": frame_id, "location": location})
        return frames

    async def thread_resume(self, thread_id: int):
        w = self.create_writer()
        w.write_thread_id(thread_id)
        await self.send_command(CS_THREAD_REFERENCE, TR_RESUME, w.get_bytes())

    async def frame_get_values(self, thread_id: int, frame_id: int, slots: list[tuple[int, int]]) -> list[dict]:
        """Get values from a stack frame. slots = list of (slot_index, tag)."""
        w = self.create_writer()
        w.write_thread_id(thread_id)
        w.write_frame_id(frame_id)
        w.write_int(len(slots))
        for slot_index, tag in slots:
            w.write_int(slot_index)
            w.write_byte(tag)
        reply = await self.send_command(CS_STACK_FRAME, SF_GET_VALUES, w.get_bytes())
        r = self.create_reader(reply.data)
        count = r.read_int()
        values = []
        for _ in range(count):
            values.append(r.read_tagged_value())
        return values

    async def string_value(self, string_id: int) -> str:
        w = self.create_writer()
        w.write_object_id(string_id)
        reply = await self.send_command(CS_STRING_REFERENCE, SR_VALUE, w.get_bytes())
        r = self.create_reader(reply.data)
        return r.read_string()

    async def set_breakpoint(self, class_id: int, method_id: int, offset: int = 0) -> int:
        """Set a breakpoint. Returns the request ID."""
        w = self.create_writer()
        w.write_byte(EK_BREAKPOINT)      # event kind
        w.write_byte(SP_EVENT_THREAD)     # suspend policy
        w.write_int(1)                    # modifier count
        # LocationOnly modifier
        w.write_byte(MOD_LOCATION_ONLY)
        w.write_location(TT_CLASS, class_id, method_id, offset)
        reply = await self.send_command(CS_EVENT_REQUEST, ER_SET, w.get_bytes())
        r = self.create_reader(reply.data)
        return r.read_int()

    async def clear_event_request(self, event_kind: int, request_id: int):
        w = self.create_writer()
        w.write_byte(event_kind)
        w.write_int(request_id)
        await self.send_command(CS_EVENT_REQUEST, ER_CLEAR, w.get_bytes())

    async def set_single_step(self, thread_id: int, depth: int = STEP_OVER, size: int = STEP_LINE) -> int:
        """Set a single step event request. Returns the request ID."""
        w = self.create_writer()
        w.write_byte(EK_SINGLE_STEP)     # event kind
        w.write_byte(SP_EVENT_THREAD)     # suspend policy
        w.write_int(1)                    # modifier count
        # Step modifier
        w.write_byte(MOD_STEP)
        w.write_thread_id(thread_id)
        w.write_int(size)
        w.write_int(depth)
        reply = await self.send_command(CS_EVENT_REQUEST, ER_SET, w.get_bytes())
        r = self.create_reader(reply.data)
        return r.read_int()
