"""Deadline-bounded SQL evidence selection; stalled reads cannot start model calls."""
from queue import Queue, Empty
from threading import BoundedSemaphore, Thread
from flask import current_app
from backend.services.rag.chunking import build_generation_chunks

# At most one orphaned SQL read per process if the database stalls. Further
# generation requests fail closed until it finishes; retrieval still functions.
_read_slot = BoundedSemaphore(1)


def approved_evidence(citations, *, timeout, load_chunks=None):
    if not _read_slot.acquire(blocking=False):
        raise TimeoutError("Evidence reader busy")
    app = current_app._get_current_object()
    results = Queue(maxsize=1)
    def read():
        try:
            with app.app_context():
                tasks = list(dict.fromkeys((c.project_id, c.task_no) for c in citations))
                chunks = {c.chunk_id: c for c in (load_chunks or build_generation_chunks)(tasks)}
                evidence, seen = [], set()
                for number, citation in enumerate(citations, 1):
                    chunk = chunks.get(citation.chunk_id)
                    if (chunk and chunk.chunk_id not in seen and chunk.text == citation.snippet
                            and (chunk.project_id, chunk.task_no) == (citation.project_id, citation.task_no)):
                        evidence.append({"number": number, "project": chunk.project_name,
                                         "task": chunk.task_name, "passage": chunk.text})
                        seen.add(chunk.chunk_id)
                    if len(evidence) == 8:
                        break
                results.put((evidence, None))
        except Exception as exc:
            results.put((None, exc))
        finally:
            _read_slot.release()
    try:
        Thread(target=read, daemon=True, name="rag-approved-evidence").start()
    except Exception:
        _read_slot.release()
        raise
    try:
        evidence, error = results.get(timeout=timeout)
    except Empty:
        raise TimeoutError("Evidence deadline exceeded") from None
    if error:
        raise error
    return evidence
