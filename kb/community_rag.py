"""Bonus — Global GraphRAG: community summaries (Edge et al., 2024), map-reduce over all of them.

    index   Louvain communities of the knowledge graph -> one summary each            (strong model)
    map     every summary: which points help answer the question?                     (fast model)
    reduce  the points kept are the context of the shared generate()                  (strong model)

    python -m kb.community_rag --build
    python -m kb.community_rag --bench             # aggregation questions, vs out/bench_results.jsonl
"""
from __future__ import annotations

import argparse
import json
from functools import lru_cache

import networkx as nx

from . import benchmark, config, llm
from .compile_wiki import NOTES_FILE, _save_index_cost
from .flat_rag import generate
from .graph_build import load
from .graph_rag import SKIP_RELATIONS, _label

COMMUNITY_FILE = config.OUT / "communities.json"
MIN_NODES = 4
MAX_FACTS = 80

SUMMARY_SYSTEM = """You summarise one community of a knowledge graph about the Graph Nexus JavaScript SDK.
Use ONLY the facts provided. Write a title line, then at most 15 bullets covering the main features, API
names, defaults, limits, lists of supported/unsupported things and contradictions. Keep exact names. End
every bullet with its source slug(s) in square brackets."""

MAP_SYSTEM = """You read one community summary and a question about the Graph Nexus SDK.
Reply with one JSON object and nothing else: {"relevance": 0-10, "points": ["<point> [slug]", ...]}.
Copy only points of the summary that help to answer the question, with their [slug]. If none do:
{"relevance": 0, "points": []}."""


def communities(g: nx.MultiDiGraph) -> list[set[str]]:
    """Louvain communities of the graph without structural edges, largest first."""
    flat = nx.Graph()
    for u, v, d in g.edges(data=True):
        if d["relation"] not in SKIP_RELATIONS and u != v:
            weight = flat.get_edge_data(u, v, {"weight": 0})["weight"] + 1
            flat.add_edge(u, v, weight=weight)
    found = nx.community.louvain_communities(flat, weight="weight", seed=17)
    return sorted((c for c in found if len(c) >= MIN_NODES), key=lambda c: (-len(c), min(c)))


def summarise(job: tuple[nx.MultiDiGraph, set[str], dict]) -> dict:
    g, members, notes = job
    pages = sorted(n.removeprefix("page:") for n in members if n.startswith("page:"))
    facts = [f"[{s}] {f}" for s in pages for f in notes.get(s, {}).get("facts", [])]
    edges = [f"[{d['source']}] {_label(g, u)} {d['relation']} {_label(g, v)}: {d.get('evidence', '')}"
             for u, v, d in g.edges(data=True) if d.get("layer") == "llm" and u in members and v in members]
    # interleave so a community with many page facts still shows its relations
    mixed = [x for pair in zip(facts, edges) for x in pair]
    mixed += facts[len(edges):] + edges[len(facts):]
    text = llm.chat("Facts:\n" + "\n".join(mixed[:MAX_FACTS]), system=SUMMARY_SYSTEM, tier="strong", max_tokens=2000)
    return {"size": len(members), "pages": pages, "summary": text.strip()}


def build() -> dict:
    g, notes = load(), json.loads(NOTES_FILE.read_text(encoding="utf-8"))
    groups = communities(g)
    llm.reset_usage()
    out = llm.pmap(summarise, [(g, c, notes) for c in groups])
    u = llm.reset_usage()
    COMMUNITY_FILE.write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    stats = {"communities": len(out), "calls": u.calls, "input_tokens": u.input_tokens,
             "output_tokens": u.output_tokens, "llm_seconds": round(u.seconds, 1), "cost_usd": round(u.cost_usd(), 4)}
    _save_index_cost("communities", stats)
    return stats


@lru_cache(maxsize=1)
def _summaries() -> list[dict]:
    if not COMMUNITY_FILE.exists():
        raise SystemExit("run `python -m kb.community_rag --build` first")
    return json.loads(COMMUNITY_FILE.read_text(encoding="utf-8"))


def _map(job: tuple[str, dict]) -> tuple[float, list[str]]:
    question, community = job
    raw = llm.parse_json(llm.chat(f"Question: {question}\n\nSummary:\n{community['summary']}\n\nJSON:",
                                  system=MAP_SYSTEM, tier="fast", max_tokens=800), default={})
    if not isinstance(raw, dict) or not isinstance(raw.get("points"), list):
        return 0.0, []
    try:
        relevance = float(raw.get("relevance") or 0)
    except (TypeError, ValueError):
        relevance = 0.0
    return relevance, [p for p in raw["points"] if isinstance(p, str)]


def answer(question: str) -> dict:
    results = llm.pmap(_map, [(question, c) for c in _summaries()])
    points = [p for relevance, pts in sorted(results, key=lambda r: -r[0]) if relevance > 0 for p in pts][:40]
    context = "\n".join(points)
    known = {s for c in _summaries() for s in c["pages"]}
    return {"answer": generate(question, context), "pages": sorted(s for s in known if f"[{s}" in context),
            "context_tokens": llm.approx_tokens(context)}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("question", nargs="*")
    ap.add_argument("--build", action="store_true")
    ap.add_argument("--bench", action="store_true", help="aggregation questions only")
    args = ap.parse_args()
    if args.build:
        print(json.dumps(build(), indent=2))
    if args.bench:
        for q in benchmark.load_questions():
            if q["type"] == "aggregation":
                r = benchmark.run_one("global", answer, q)
                print(json.dumps({k: r[k] for k in ("id", "score", "recall", "calls", "input_tokens", "output_tokens",
                                                    "cost_usd", "latency_s", "reason", "error", "answer")},
                                 ensure_ascii=False, indent=1))
    if args.question:
        print(answer(" ".join(args.question))["answer"])
