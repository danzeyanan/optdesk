"""Retrieve CLI + library: seed | lexical | hybrid modes → notes/*-retrieval.json."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

from knowledge_svc.bm25_index import BM25Index
from knowledge_svc.chunk_schema import (
    KnowledgeMode,
    RetrievalArtifact,
    RetrievalHit,
    repo_root,
    write_json,
)
from knowledge_svc.env_utils import resolve_knowledge_profile
from knowledge_svc.fts_index import FTSIndex
from knowledge_svc.ingest import fingerprint_path, index_fingerprint_str
from knowledge_svc.query_expand import expand_query
from knowledge_svc.rrf_fuse import (
    DEFAULT_W_LEXICAL,
    DEFAULT_W_SEMANTIC,
    merge_lexical_expanded,
)
from knowledge_svc.seed_graph_query import query_all_classes, query_by_class


def retrieve(
    query: str,
    *,
    mode: KnowledgeMode = "hybrid",
    topk: int = 5,
    root: Path | None = None,
    problem_class: str | None = None,
    w_semantic: float = DEFAULT_W_SEMANTIC,
    w_lexical: float = DEFAULT_W_LEXICAL,
    force_stub: bool | None = None,
    embed_mode: str | None = None,
    embed_fn=None,
) -> RetrievalArtifact:
    """Run bilingual lexical retrieval (BM25 + FTS5 + ZH->EN OR expansion + Seed).

    Legacy kwargs (w_semantic, w_lexical, force_stub, embed_mode, embed_fn) are
    accepted as compatibility no-ops; ``hybrid`` and ``lexical`` run the same
    zero-embedding pipeline.
    """
    del w_semantic, w_lexical, force_stub, embed_mode, embed_fn
    root = root or repo_root()
    q = (query or "").strip()
    seed_facts: list[dict[str, Any]] = []
    hits: list[RetrievalHit] = []

    if mode == "off":
        art = RetrievalArtifact(query=q, knowledge_mode="off", hits=[], seed_facts=[])
        return art

    if problem_class:
        seed_facts = query_by_class(problem_class)
    else:
        try:
            seed_facts = query_all_classes()
        except FileNotFoundError:
            seed_facts = []

    if mode == "seed":
        for fact in seed_facts:
            for node in fact.get("nodes") or []:
                if node.get("type") not in {"ProblemClass", "Solver", "Constraint", "Case"}:
                    continue
                nid = str(node.get("id") or "")
                label = str(node.get("label") or nid)
                summary = str((node.get("props") or {}).get("summary") or label)
                score = _seed_score(q, label + " " + summary)
                if score <= 0 and q:
                    continue
                hits.append(
                    RetrievalHit(
                        chunk_id=nid,
                        score=score if q else 1.0,
                        backend="seed",
                        snippet=summary[:240],
                        source_path="knowledge/seed_graph/or_domain_seed.json",
                    )
                )
        hits.sort(key=lambda h: h.score, reverse=True)
        hits = hits[: max(1, topk)] if hits else []
        return RetrievalArtifact(
            query=q, knowledge_mode="seed", hits=hits, seed_facts=seed_facts
        )

    fts = FTSIndex(root=root)
    expanded_q, expanded_terms = expand_query(q, problem_class=problem_class) if q else ("", [])
    fetch_k = max(topk * 3, 12)
    has_cjk = bool(re.search(r"[\u4e00-\u9fff]", q)) if q else False

    if fts.db_path.is_file():
        # Primary disk-backed SQLite FTS5 path (~20 MB RSS, no 270 MB BM25 RAM load).
        fts_raw = fts.search(q, topk=fetch_k) if q else []
        if expanded_terms:
            if has_cjk:
                exp_only_q = " ".join([*re.findall(r"[A-Za-z0-9_]+", q), *expanded_terms])
                fts_exp = fts.search(exp_only_q, topk=fetch_k)
                fused = merge_lexical_expanded(
                    fts_raw, fts_exp, [], w_raw=0.65, w_expanded=0.95, topk=topk
                )
            else:
                fts_exp = fts.search(expanded_q, topk=fetch_k)
                fused = merge_lexical_expanded(
                    fts_raw, fts_exp, [], w_raw=1.0, w_expanded=0.6, topk=topk
                )
        else:
            fused = fts_raw[:topk]
    else:
        bm25 = BM25Index(root=root)
        bm25.load()
        bm25_raw = bm25.search(q, topk=fetch_k) if q else []
        if expanded_terms:
            if has_cjk:
                bm25_exp_q = " ".join([*re.findall(r"[A-Za-z0-9_]+", q), *expanded_terms])
                w_raw, w_exp = 0.65, 0.95
            else:
                bm25_exp_q = expanded_q
                w_raw, w_exp = 1.0, 0.6
            bm25_exp = bm25.search(bm25_exp_q, topk=fetch_k)
            fused = merge_lexical_expanded(
                bm25_raw, bm25_exp, [], w_raw=w_raw, w_expanded=w_exp, topk=topk
            )
        else:
            fused = bm25_raw[:topk]

    active_mode: KnowledgeMode = "lexical" if mode == "lexical" else "hybrid"
    art = RetrievalArtifact(
        query=q,
        knowledge_mode=active_mode,
        hits=fused,
        seed_facts=seed_facts,
    )
    art.retrieval_engine = "lexical_bilingual"  # type: ignore[attr-defined]
    art.expanded_terms = expanded_terms  # type: ignore[attr-defined]
    art.embed_mode = "disabled"  # type: ignore[attr-defined]
    art.embed_meta = {"mode": "disabled", "engine": "lexical_bilingual"}  # type: ignore[attr-defined]
    art.semantic_mode = "disabled"  # type: ignore[attr-defined]
    prof, pmeta = resolve_knowledge_profile()
    art.profile = prof  # type: ignore[attr-defined]
    art.profile_meta = pmeta  # type: ignore[attr-defined]
    try:
        fp_path = fingerprint_path(root)
        if fp_path.is_file():
            fp = json.loads(fp_path.read_text(encoding="utf-8"))
            art.index_fingerprint = index_fingerprint_str(fp)  # type: ignore[attr-defined]
    except (OSError, json.JSONDecodeError):
        pass
    return art


def artifact_to_payload(art: RetrievalArtifact) -> dict[str, Any]:
    payload = art.to_dict()
    for key in (
        "retrieval_engine",
        "expanded_terms",
        "embed_mode",
        "embed_meta",
        "semantic_mode",
        "profile",
        "profile_meta",
        "index_fingerprint",
    ):
        if hasattr(art, key):
            payload[key] = getattr(art, key)
    return payload


def _seed_score(query: str, text: str) -> float:
    if not query:
        return 1.0
    q_tokens = {t.lower() for t in query.replace("-", " ").split() if t}
    t_tokens = {t.lower() for t in text.replace("-", " ").split() if t}
    if not q_tokens:
        return 0.0
    inter = q_tokens & t_tokens
    tl = text.lower()
    sub = sum(1 for t in q_tokens if t in tl)
    return float(len(inter) + 0.5 * sub)


def write_retrieval_artifact(path: Path, artifact: RetrievalArtifact) -> Path:
    write_json(path, artifact_to_payload(artifact))
    return path


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="OptDesk bilingual lexical knowledge retrieve")
    p.add_argument("--query", required=True, help="Search query")
    p.add_argument("--topk", type=int, default=5)
    p.add_argument(
        "--mode",
        choices=["seed", "lexical", "hybrid", "off"],
        default="hybrid",
    )
    p.add_argument("--class", dest="problem_class", default=None)
    p.add_argument("--out", type=Path, default=None, help="Output JSON path")
    p.add_argument("--w-semantic", type=float, default=DEFAULT_W_SEMANTIC)
    p.add_argument("--w-lexical", type=float, default=DEFAULT_W_LEXICAL)
    p.add_argument(
        "--embed-mode",
        choices=["auto", "live", "stub", "disabled"],
        default=None,
        help="Deprecated no-op flag kept for CLI compatibility",
    )
    p.add_argument(
        "--profile",
        choices=["demo", "research", "lexical"],
        default=None,
        help="Override OPTDESK_KNOWLEDGE_PROFILE",
    )
    p.add_argument(
        "--force-stub",
        action="store_true",
        help="Deprecated no-op flag kept for compatibility",
    )
    args = p.parse_args(argv)

    if args.profile:
        os.environ["OPTDESK_KNOWLEDGE_PROFILE"] = args.profile

    try:
        art = retrieve(
            args.query,
            mode=args.mode,
            topk=args.topk,
            problem_class=args.problem_class,
        )
    except Exception as e:
        print(f"retrieve failed: {e}", file=sys.stderr)
        return 2

    payload = artifact_to_payload(art)
    text = json.dumps(payload, indent=2, ensure_ascii=False)
    if args.out:
        write_json(args.out, payload)
        print(f"wrote {args.out}", file=sys.stderr)
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
