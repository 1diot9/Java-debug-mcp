"""Debug session manager for JDWP remote debugging.

Provides high-level debugging operations on top of the JDWP protocol client.
"""

import time
import asyncio
from dataclasses import dataclass, field
from typing import Optional
from collections import deque

from .logger import get_module_logger

logger = get_module_logger("debugger")

from .jdwp import (
    JdwpConnection, JdwpPacket, JdwpReader, JdwpError,
    EK_BREAKPOINT, EK_SINGLE_STEP, CS_EVENT,
    TAG_STRING, TAG_OBJECT, TAG_ARRAY, TAG_THREAD,
    TAG_THREAD_GROUP, TAG_CLASS_LOADER, TAG_CLASS_OBJECT,
    TAG_BYTE, TAG_BOOLEAN, TAG_CHAR, TAG_SHORT, TAG_INT,
    TAG_LONG, TAG_FLOAT, TAG_DOUBLE, TAG_VOID,
    STEP_INTO, STEP_OVER, STEP_OUT,
    JDWP_ERRORS,
)


# ============== Data Structures ==============

@dataclass
class BreakpointInfo:
    request_id: int
    class_name: str
    method_name: str
    line_number: Optional[int]
    class_id: int
    method_id: int


@dataclass
class DebugEvent:
    event_id: int
    timestamp: float
    kind: str  # "breakpoint", "step_complete", "vm_death", etc.
    thread_id: int
    thread_name: str
    class_name: str
    method_name: str
    line_number: Optional[int]


@dataclass
class DebugSession:
    session_id: str
    host: str
    port: int
    connection: JdwpConnection
    breakpoints: dict[int, BreakpointInfo] = field(default_factory=dict)  # request_id -> info
    events: deque = field(default_factory=lambda: deque(maxlen=100))
    suspended_threads: set[int] = field(default_factory=set)
    # Caches: class_id -> signature, (class_id, method_id) -> method_name
    class_cache: dict[int, str] = field(default_factory=dict)
    method_cache: dict[tuple[int, int], str] = field(default_factory=dict)
    _event_counter: int = 0


# ============== Helpers ==============

def _to_jvm_signature(class_name: str) -> str:
    """Convert 'com.example.MyClass' to 'Lcom/example/MyClass;'."""
    internal = class_name.replace(".", "/")
    return f"L{internal};"


def _from_jvm_signature(sig: str) -> str:
    """Convert 'Lcom/example/MyClass;' to 'com.example.MyClass'."""
    if sig.startswith("L") and sig.endswith(";"):
        return sig[1:-1].replace("/", ".")
    return sig.replace("/", ".")


STEP_DEPTH_MAP = {
    "into": STEP_INTO,
    "over": STEP_OVER,
    "out": STEP_OUT,
}

# Tags that represent object references (need special display)
OBJECT_TAGS = {TAG_OBJECT, TAG_ARRAY, TAG_THREAD, TAG_THREAD_GROUP,
               TAG_CLASS_LOADER, TAG_CLASS_OBJECT}

TAG_NAMES = {
    TAG_BYTE: "byte", TAG_BOOLEAN: "boolean", TAG_CHAR: "char",
    TAG_SHORT: "short", TAG_INT: "int", TAG_LONG: "long",
    TAG_FLOAT: "float", TAG_DOUBLE: "double", TAG_VOID: "void",
    TAG_STRING: "String", TAG_OBJECT: "Object", TAG_ARRAY: "Array",
    TAG_THREAD: "Thread", TAG_THREAD_GROUP: "ThreadGroup",
    TAG_CLASS_LOADER: "ClassLoader", TAG_CLASS_OBJECT: "Class",
}


# ============== Debug Manager (Singleton) ==============

class DebugManager:
    _instance: Optional["DebugManager"] = None

    def __init__(self):
        self._session: Optional[DebugSession] = None

    @classmethod
    def get_instance(cls) -> "DebugManager":
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def _ensure_session(self) -> DebugSession:
        if not self._session or not self._session.connection.connected:
            raise ConnectionError("No active debug session. Use debug_connect first.")
        return self._session

    # ============== Session Management ==============

    async def connect(self, host: str, port: int) -> dict:
        # Disconnect existing session if any
        if self._session and self._session.connection.connected:
            await self._session.connection.disconnect()

        conn = JdwpConnection()
        conn.set_event_callback(self._on_event)
        await conn.connect(host, port)

        session_id = f"debug_{host}_{port}_{int(time.time())}"
        self._session = DebugSession(
            session_id=session_id,
            host=host,
            port=port,
            connection=conn,
        )

        vm_info = await conn.vm_version()
        logger.info("Debug session %s connected to %s:%d (%s)",
                     session_id, host, port, vm_info["vm_name"])
        return {
            "session_id": session_id,
            "host": host,
            "port": port,
            "vm_version": vm_info["vm_version"],
            "vm_name": vm_info["vm_name"],
            "jdwp_version": f"{vm_info['jdwp_major']}.{vm_info['jdwp_minor']}",
        }

    async def disconnect(self, session_id: str = None) -> dict:
        if not self._session:
            return {"message": "No active debug session"}
        if session_id and self._session.session_id != session_id:
            return {"error": f"Session {session_id} not found"}

        sid = self._session.session_id
        await self._session.connection.disconnect()
        self._session = None
        logger.info("Debug session %s disconnected", sid)
        return {"message": f"Disconnected from session {sid}"}

    # ============== Breakpoints ==============

    async def set_breakpoint(self, class_name: str, method: str = None, line: int = None) -> dict:
        session = self._ensure_session()
        conn = session.connection

        if not method and not line:
            raise ValueError("Must provide 'method' or 'line' (or both)")

        # Find the class
        sig = _to_jvm_signature(class_name)
        classes = await conn.vm_classes_by_signature(sig)
        if not classes:
            logger.warning("Class not found for breakpoint: %s", class_name)
            raise ValueError(
                f"Class '{class_name}' not found (not loaded yet?). "
                "Make sure the class is loaded in the target JVM."
            )

        class_info = classes[0]
        class_id = class_info["type_id"]
        session.class_cache[class_id] = class_name

        # Find the method
        methods = await conn.rt_methods(class_id)
        target_method = None

        if method:
            for m in methods:
                if m["name"] == method:
                    target_method = m
                    break
            if not target_method:
                available = [m["name"] for m in methods if not m["name"].startswith("<") or m["name"] == "<init>"]
                raise ValueError(
                    f"Method '{method}' not found in {class_name}. "
                    f"Available: {', '.join(available[:20])}"
                )

        if line and not target_method:
            # Find method by line number
            for m in methods:
                try:
                    lt = await conn.method_line_table(class_id, m["method_id"])
                    for entry in lt["lines"]:
                        if entry["line_number"] == line:
                            target_method = m
                            break
                    if target_method:
                        break
                except JdwpError:
                    continue
            if not target_method:
                raise ValueError(f"No method found at line {line} in {class_name}")

        method_id = target_method["method_id"]
        method_name = target_method["name"]
        session.method_cache[(class_id, method_id)] = method_name

        # Determine offset
        offset = 0
        actual_line = line
        if line:
            lt = await conn.method_line_table(class_id, method_id)
            for entry in lt["lines"]:
                if entry["line_number"] == line:
                    offset = entry["code_index"]
                    actual_line = line
                    break
            else:
                # Use first line of method
                if lt["lines"]:
                    offset = lt["lines"][0]["code_index"]
                    actual_line = lt["lines"][0]["line_number"]
        else:
            # Use method entry (first line)
            try:
                lt = await conn.method_line_table(class_id, method_id)
                if lt["lines"]:
                    offset = lt["lines"][0]["code_index"]
                    actual_line = lt["lines"][0]["line_number"]
            except JdwpError:
                offset = 0
                actual_line = None

        request_id = await conn.set_breakpoint(class_id, method_id, offset)
        logger.info("Breakpoint set: %s.%s (line %s) -> request_id=%d",
                     class_name, method_name, actual_line, request_id)

        bp = BreakpointInfo(
            request_id=request_id,
            class_name=class_name,
            method_name=method_name,
            line_number=actual_line,
            class_id=class_id,
            method_id=method_id,
        )
        session.breakpoints[request_id] = bp

        return {
            "request_id": request_id,
            "class_name": class_name,
            "method_name": method_name,
            "line_number": actual_line,
        }

    async def set_breakpoints_batch(self, breakpoints: list[dict]) -> list[dict]:
        """Set multiple breakpoints. Each item: {class_name, method?, line?}. Returns per-item results."""
        results = []
        for bp_spec in breakpoints:
            try:
                r = await self.set_breakpoint(
                    bp_spec["class_name"],
                    bp_spec.get("method"),
                    bp_spec.get("line"),
                )
                r["status"] = "ok"
                results.append(r)
            except Exception as e:
                results.append({
                    "class_name": bp_spec["class_name"],
                    "method": bp_spec.get("method"),
                    "status": "error",
                    "error": str(e),
                })
        return results

    async def remove_breakpoint(self, request_id: int) -> dict:
        session = self._ensure_session()
        conn = session.connection

        bp = session.breakpoints.pop(request_id, None)
        if not bp:
            raise ValueError(f"Breakpoint with request_id={request_id} not found")

        await conn.clear_event_request(EK_BREAKPOINT, request_id)
        return {
            "removed": True,
            "request_id": request_id,
            "class_name": bp.class_name,
            "method_name": bp.method_name,
        }

    async def list_breakpoints(self) -> list[dict]:
        session = self._ensure_session()
        return [
            {
                "request_id": bp.request_id,
                "class_name": bp.class_name,
                "method_name": bp.method_name,
                "line_number": bp.line_number,
            }
            for bp in session.breakpoints.values()
        ]

    # ============== Threads ==============

    async def list_threads(self) -> list[dict]:
        session = self._ensure_session()
        conn = session.connection

        thread_ids = await conn.vm_all_threads()
        threads = []
        for tid in thread_ids:
            try:
                name = await conn.thread_name(tid)
                status_info = await conn.thread_status(tid)
                threads.append({
                    "thread_id": tid,
                    "name": name,
                    "status": status_info["status_name"],
                    "suspended": status_info["suspended"],
                })
            except JdwpError:
                continue
        return threads

    # ============== Stack Frames ==============

    async def get_frames(self, thread_id: int, limit: int = 20) -> list[dict]:
        session = self._ensure_session()
        conn = session.connection

        # Verify thread is suspended
        status = await conn.thread_status(thread_id)
        if not status["suspended"]:
            raise ValueError(
                f"Thread {thread_id} is not suspended (status: {status['status_name']}). "
                "Wait for a breakpoint hit or use debug_step."
            )

        raw_frames = await conn.thread_frames(thread_id, 0, limit)
        frames = []
        for i, rf in enumerate(raw_frames):
            loc = rf["location"]
            class_id = loc["class_id"]
            method_id = loc["method_id"]

            # Resolve class name
            class_name = await self._resolve_class_name(session, class_id)
            method_name = await self._resolve_method_name(session, class_id, method_id)

            # Try to get line number
            line_number = None
            try:
                lt = await conn.method_line_table(class_id, method_id)
                idx = loc["index"]
                for entry in reversed(lt["lines"]):
                    if entry["code_index"] <= idx:
                        line_number = entry["line_number"]
                        break
            except JdwpError:
                pass

            frames.append({
                "index": i,
                "frame_id": rf["frame_id"],
                "class_name": class_name,
                "method_name": method_name,
                "line_number": line_number,
            })
        return frames

    # ============== Variables ==============

    async def get_variables(self, thread_id: int, frame_index: int = 0) -> list[dict]:
        session = self._ensure_session()
        conn = session.connection

        # Get frames to find frame_id and location
        raw_frames = await conn.thread_frames(thread_id, frame_index, 1)
        if not raw_frames:
            raise ValueError(f"No frame at index {frame_index}")

        frame = raw_frames[0]
        frame_id = frame["frame_id"]
        loc = frame["location"]
        class_id = loc["class_id"]
        method_id = loc["method_id"]
        code_index = loc["index"]

        # Get variable table
        try:
            vt = await conn.method_variable_table(class_id, method_id)
        except JdwpError as e:
            if e.error_code == 101:  # ABSENT_INFORMATION
                return [{"error": "No debug info available (compiled without -g)"}]
            raise

        # Find visible variables at current code index
        visible_slots = []
        for slot_info in vt["slots"]:
            start = slot_info["code_index"]
            end = start + slot_info["length"]
            if start <= code_index < end:
                visible_slots.append(slot_info)

        if not visible_slots:
            return []

        # Determine tag for each slot based on signature
        slot_requests = []
        for s in visible_slots:
            tag = self._sig_to_tag(s["signature"])
            slot_requests.append((s["slot"], tag))

        # Get values
        try:
            values = await conn.frame_get_values(thread_id, frame_id, slot_requests)
        except JdwpError:
            return [{"error": "Failed to read variable values"}]

        result = []
        for i, s in enumerate(visible_slots):
            if i >= len(values):
                break
            val = values[i]
            display_value = await self._format_value(session, val["tag"], val["value"])
            result.append({
                "name": s["name"],
                "signature": s["signature"],
                "type": TAG_NAMES.get(val["tag"], f"tag({val['tag']})"),
                "value": display_value,
                "slot": s["slot"],
            })

        return result

    # ============== Stepping ==============

    async def step(self, thread_id: int, depth: str = "over") -> dict:
        session = self._ensure_session()
        conn = session.connection

        depth_val = STEP_DEPTH_MAP.get(depth)
        if depth_val is None:
            raise ValueError(f"Invalid step depth: {depth}. Use 'into', 'over', or 'out'.")

        request_id = await conn.set_single_step(thread_id, depth_val)

        # Resume the thread so it can execute the step
        await conn.thread_resume(thread_id)
        session.suspended_threads.discard(thread_id)

        return {
            "step_request_id": request_id,
            "thread_id": thread_id,
            "depth": depth,
            "message": f"Step {depth} initiated. Use debug_get_events to see when step completes.",
        }

    # ============== Resume ==============

    async def resume(self, thread_id: int = None) -> dict:
        session = self._ensure_session()
        conn = session.connection

        if thread_id:
            await conn.thread_resume(thread_id)
            session.suspended_threads.discard(thread_id)
            return {"resumed": "thread", "thread_id": thread_id}
        else:
            await conn.vm_resume()
            session.suspended_threads.clear()
            return {"resumed": "all"}

    # ============== Events ==============

    async def get_events(self, limit: int = 20, since_id: int = None) -> list[dict]:
        session = self._ensure_session()
        events = list(session.events)
        if since_id is not None:
            events = [e for e in events if e.event_id > since_id]
        events = events[-limit:]
        return [
            {
                "event_id": e.event_id,
                "timestamp": e.timestamp,
                "kind": e.kind,
                "thread_id": e.thread_id,
                "thread_name": e.thread_name,
                "class_name": e.class_name,
                "method_name": e.method_name,
                "line_number": e.line_number,
            }
            for e in events
        ]

    # ============== Event Callback ==============

    async def _on_event(self, packet: JdwpPacket):
        """Handle events from JDWP connection."""
        if not self._session:
            return
        session = self._session
        conn = session.connection

        if packet.command_set != CS_EVENT or packet.command != 100:
            return

        r = conn.create_reader(packet.data)
        suspend_policy = r.read_byte()
        event_count = r.read_int()

        for _ in range(event_count):
            event_kind = r.read_byte()

            if event_kind == EK_BREAKPOINT:
                request_id = r.read_int()
                thread_id = r.read_thread_id()
                location = r.read_location()

                session.suspended_threads.add(thread_id)

                class_id = location["class_id"]
                method_id = location["method_id"]

                thread_name = await self._safe_thread_name(conn, thread_id)
                class_name = await self._resolve_class_name(session, class_id)
                method_name = await self._resolve_method_name(session, class_id, method_id)
                line_number = await self._resolve_line_number(conn, class_id, method_id, location["index"])

                logger.info("Breakpoint hit: %s.%s (line %s) thread=%s",
                            class_name, method_name, line_number, thread_name)
                session._event_counter += 1
                session.events.append(DebugEvent(
                    event_id=session._event_counter,
                    timestamp=time.time(),
                    kind="breakpoint",
                    thread_id=thread_id,
                    thread_name=thread_name,
                    class_name=class_name,
                    method_name=method_name,
                    line_number=line_number,
                ))

            elif event_kind == EK_SINGLE_STEP:
                request_id = r.read_int()
                thread_id = r.read_thread_id()
                location = r.read_location()

                session.suspended_threads.add(thread_id)

                # Clear the step request (single-use)
                try:
                    await conn.clear_event_request(EK_SINGLE_STEP, request_id)
                except JdwpError:
                    pass

                class_id = location["class_id"]
                method_id = location["method_id"]

                thread_name = await self._safe_thread_name(conn, thread_id)
                class_name = await self._resolve_class_name(session, class_id)
                method_name = await self._resolve_method_name(session, class_id, method_id)
                line_number = await self._resolve_line_number(conn, class_id, method_id, location["index"])

                logger.debug("Step complete: %s.%s thread=%s", class_name, method_name, thread_name)
                session._event_counter += 1
                session.events.append(DebugEvent(
                    event_id=session._event_counter,
                    timestamp=time.time(),
                    kind="step_complete",
                    thread_id=thread_id,
                    thread_name=thread_name,
                    class_name=class_name,
                    method_name=method_name,
                    line_number=line_number,
                ))

            else:
                # Skip unknown events - read minimally
                # For VM_DEATH (event_kind=99), there's only request_id
                if event_kind == 99:
                    r.read_int()  # request_id
                    session._event_counter += 1
                    session.events.append(DebugEvent(
                        event_id=session._event_counter,
                        timestamp=time.time(),
                        kind="vm_death",
                        thread_id=0,
                        thread_name="",
                        class_name="",
                        method_name="",
                        line_number=None,
                    ))
                else:
                    # Unknown event kind, can't reliably parse - break
                    break

    # ============== Internal Helpers ==============

    async def _resolve_class_name(self, session: DebugSession, class_id: int) -> str:
        if class_id in session.class_cache:
            return session.class_cache[class_id]
        try:
            sig = await session.connection.rt_signature(class_id)
            name = _from_jvm_signature(sig)
            session.class_cache[class_id] = name
            return name
        except JdwpError:
            return f"<class:{class_id}>"

    async def _resolve_method_name(self, session: DebugSession, class_id: int, method_id: int) -> str:
        key = (class_id, method_id)
        if key in session.method_cache:
            return session.method_cache[key]
        try:
            methods = await session.connection.rt_methods(class_id)
            for m in methods:
                session.method_cache[(class_id, m["method_id"])] = m["name"]
            return session.method_cache.get(key, f"<method:{method_id}>")
        except JdwpError:
            return f"<method:{method_id}>"

    async def _resolve_line_number(self, conn: JdwpConnection, class_id: int, method_id: int, index: int) -> Optional[int]:
        try:
            lt = await conn.method_line_table(class_id, method_id)
            for entry in reversed(lt["lines"]):
                if entry["code_index"] <= index:
                    return entry["line_number"]
        except JdwpError:
            pass
        return None

    async def _safe_thread_name(self, conn: JdwpConnection, thread_id: int) -> str:
        try:
            return await conn.thread_name(thread_id)
        except JdwpError:
            return f"<thread:{thread_id}>"

    async def _format_value(self, session: DebugSession, tag: int, value) -> str:
        """Format a JDWP value for display."""
        if tag == TAG_VOID or value is None:
            return "void"
        if tag == TAG_BOOLEAN:
            return str(bool(value)).lower()
        if tag == TAG_CHAR:
            return repr(value)
        if tag in (TAG_BYTE, TAG_SHORT, TAG_INT, TAG_LONG):
            return str(value)
        if tag in (TAG_FLOAT, TAG_DOUBLE):
            return str(value)
        if tag == TAG_STRING:
            if value == 0:
                return "null"
            try:
                s = await session.connection.string_value(value)
                if len(s) > 200:
                    return repr(s[:200] + "...")
                return repr(s)
            except JdwpError:
                return f"<string:{value}>"
        if tag in OBJECT_TAGS:
            if value == 0:
                return "null"
            return f"<object:{value}>"
        return str(value)

    @staticmethod
    def _sig_to_tag(signature: str) -> int:
        """Convert a JVM type signature to a JDWP value tag."""
        if not signature:
            return TAG_OBJECT
        first = signature[0]
        mapping = {
            "B": TAG_BYTE, "C": TAG_CHAR, "D": TAG_DOUBLE,
            "F": TAG_FLOAT, "I": TAG_INT, "J": TAG_LONG,
            "S": TAG_SHORT, "Z": TAG_BOOLEAN, "V": TAG_VOID,
            "[": TAG_ARRAY, "L": TAG_OBJECT,
        }
        return mapping.get(first, TAG_OBJECT)


def get_debug_manager() -> DebugManager:
    """Get the singleton DebugManager instance."""
    return DebugManager.get_instance()
