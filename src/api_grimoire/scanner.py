"""Reads the app folders and collects every call.

Large projects are handled three ways: files are read in parallel once there are
enough of them, results are kept in a cache so unchanged files are not read again,
and files that cannot be source code (huge or minified) are skipped.
"""

import hashlib
import os
import pickle
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from typing import Dict, List, Optional, Set, Tuple

from . import __version__
from .call_finder import (
    find_calls_in_text,
    find_function_rules,
    list_source_files,
    read_source,
    to_report_path,
)
from .config import Config
from .functions import WrapperRule, link_rules
from .models import Call, ScanStats

PARALLEL_FROM_FILES = 600
CHUNK_SIZE = 150


@dataclass(frozen=True)
class FileJob:
    path: str
    shown: str
    surface: str
    app: str


def default_cache_dir() -> str:
    override = os.environ.get("API_GRIMOIRE_CACHE")
    if override:
        return override
    if sys.platform == "win32":
        return os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "api-grimoire", "cache")
    return os.path.join(os.environ.get("XDG_CACHE_HOME", os.path.expanduser("~/.cache")), "api-grimoire")


def scan_project(
    config: Config,
    known_operation_ids: Set[str],
    only_files: Optional[Set[str]] = None,
    jobs: Optional[int] = None,
    use_cache: Optional[bool] = None,
    read_responses: Optional[bool] = None,
) -> Tuple[List[Call], ScanStats]:
    """Find every call in every app. only_files limits the scan to those absolute paths."""
    started = time.time()
    stats = ScanStats()
    responses = config.responses if read_responses is None else read_responses
    file_jobs = list_jobs(config, only_files)
    worker_count = choose_workers(len(file_jobs), jobs if jobs is not None else config.jobs)
    cache = ScanCache(config.root) if (use_cache if use_cache is not None else config.cache) else None
    ids_key = hashlib.sha1(("|".join(sorted(known_operation_ids)) + "#" + ",".join(config.clients) + str(responses)).encode()).hexdigest()[:12]

    definitions = collect_in_chunks(file_jobs, worker_count, cache, "defs", ids_key, stats)
    rules_by_surface: Dict[str, Dict[str, List[WrapperRule]]] = {}
    for job, rules in definitions:
        rules_by_surface.setdefault(job.surface, {})[job.path] = rules
    linked = {surface: link_rules(rules, config.wrappers) for surface, rules in rules_by_surface.items()}
    stats.wrappers_found = sum(
        rule.is_helper and name not in config.wrappers for shared, _ in linked.values() for name, rule in shared.items()
    )

    rules_key = hashlib.sha1(repr(sorted((s, sorted(shared.items()), sorted((f, sorted(r.items())) for f, r in own.items()))
                                         for s, (shared, own) in linked.items())).encode()).hexdigest()[:12]
    scanned = collect_in_chunks(file_jobs, worker_count, cache, "calls", ids_key + rules_key, stats,
                                known_operation_ids=known_operation_ids, linked=linked,
                                clients=config.clients, read_responses=responses)

    calls: List[Call] = []
    for _job, found in scanned:
        calls.extend(found)

    if cache is not None:
        cache.save()
    stats.seconds = round(time.time() - started, 3)
    return sorted(calls, key=lambda call: (call.file, call.line)), stats


def list_jobs(config: Config, only_files: Optional[Set[str]]) -> List[FileJob]:
    file_jobs = []
    seen: Set[Tuple[str, str]] = set()
    for surface in config.surfaces:
        for app_path in surface.apps:
            app_name = to_report_path(app_path, config.root)
            for file_path in list_source_files(app_path, config.ignore):
                if only_files is not None and os.path.abspath(file_path) not in only_files:
                    continue
                if (surface.name, file_path) in seen:
                    continue
                seen.add((surface.name, file_path))
                file_jobs.append(FileJob(file_path, to_report_path(file_path, config.root), surface.name, app_name))
    return file_jobs


def choose_workers(file_count: int, requested: int) -> int:
    if requested == 1:
        return 1
    if requested > 1:
        return requested
    if file_count < PARALLEL_FROM_FILES:
        return 1
    return max(1, min(os.cpu_count() or 1, 8))


def collect_in_chunks(file_jobs, worker_count, cache, stage, signature, stats, **context):
    """Run one stage ('defs' or 'calls') over all files, using the cache and the workers."""
    results = {}
    pending = []

    for job in file_jobs:
        stamp = file_stamp(job.path)
        cached = cache.get(stage, job, stamp, signature) if cache is not None and stamp is not None else None
        if cached is not None:
            results[job.path + "|" + job.surface] = cached
            if stage == "calls":
                stats.files_cached += 1
        else:
            pending.append((job, stamp))

    chunks = [pending[index:index + CHUNK_SIZE] for index in range(0, len(pending), CHUNK_SIZE)]
    payloads = [([job for job, _ in chunk], stage, context) for chunk in chunks]

    if worker_count > 1 and len(chunks) > 1:
        with ProcessPoolExecutor(max_workers=worker_count) as pool:
            outputs = list(pool.map(run_chunk, payloads))
    else:
        outputs = [run_chunk(payload) for payload in payloads]

    for chunk, output in zip(chunks, outputs):
        for (job, stamp), (found, skipped) in zip(chunk, output):
            results[job.path + "|" + job.surface] = found
            if stage == "calls":
                stats.files_scanned += 0 if skipped else 1
                stats.files_skipped += 1 if skipped else 0
            if cache is not None and stamp is not None and not skipped:
                cache.put(stage, job, stamp, signature, found)

    return [(job, results[job.path + "|" + job.surface]) for job in file_jobs]


def run_chunk(payload):
    """Runs in a worker process, so it must be a plain module-level function."""
    jobs, stage, context = payload
    outputs = []

    for job in jobs:
        text = read_source(job.path)
        if text is None:
            outputs.append(([], True))
            continue
        extension = os.path.splitext(job.path)[1]

        if stage == "defs":
            outputs.append((find_function_rules(text, extension), False))
            continue

        shared, own = context["linked"][job.surface]
        rules = {**shared, **own.get(job.path, {})}
        found = find_calls_in_text(
            text, job.surface, job.app, job.shown, context["known_operation_ids"], rules, extension,
            context["clients"], context["read_responses"],
        )
        outputs.append((found, False))

    return outputs


def file_stamp(path: str) -> Optional[Tuple[int, int]]:
    try:
        info = os.stat(path)
    except OSError:
        return None
    return info.st_mtime_ns, info.st_size


class ScanCache:
    """Remembers what each file contained, keyed by its modified time and size.

    A new version of the tool starts with an empty cache, because it may read the same file differently.
    It lives outside the projects, in the user cache folder, so nothing is ever written next to the code.
    """

    def __init__(self, root: str) -> None:
        folder = default_cache_dir()
        self.path = os.path.join(folder, hashlib.sha1(os.path.abspath(root).encode()).hexdigest()[:16] + ".pickle")
        self.entries: Dict[str, tuple] = {}
        self.changed = False
        try:
            with open(self.path, "rb") as cache_file:
                loaded = pickle.load(cache_file)
            if isinstance(loaded, dict) and loaded.get("version") == __version__:
                self.entries = loaded["entries"]
        except Exception:
            self.entries = {}

    def key(self, stage: str, job: FileJob) -> str:
        return f"{stage}|{job.surface}|{job.app}|{job.path}"

    def get(self, stage, job, stamp, signature):
        entry = self.entries.get(self.key(stage, job))
        if entry and entry[0] == stamp and entry[1] == signature:
            return entry[2]
        return None

    def put(self, stage, job, stamp, signature, value) -> None:
        self.entries[self.key(stage, job)] = (stamp, signature, value)
        self.changed = True

    def save(self) -> None:
        if not self.changed:
            return
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            with open(self.path, "wb") as cache_file:
                pickle.dump({"version": __version__, "entries": self.entries}, cache_file)
        except OSError:
            pass
