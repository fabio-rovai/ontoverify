"""
ontoverify CLI.

  python -m ontoverify --ontology onto.ttl [--shapes shapes.shacl] \
                       [--ns http://example#] [--min-triples 3] data.ttl [data2.ttl ...]

Exit code 0 iff every input is VALID (parses, no hallucinated terms, SHACL-conforms
if shapes given). Reads Turtle from stdin if no data files are given.
"""
from __future__ import annotations

import argparse
import sys

from .core import OntoVerifier

DEFAULT_PREFIXES = """@prefix rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .
"""


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="ontoverify", description=__doc__)
    ap.add_argument("data", nargs="*", help="Turtle files to verify (or stdin)")
    ap.add_argument("--ontology", "-o", required=True, action="append",
                    help="ontology .ttl (repeatable)")
    ap.add_argument("--shapes", "-s", default=None, help="SHACL shapes .ttl/.shacl")
    ap.add_argument("--ns", action="append", default=None,
                    help="namespace to police (repeatable); default = ontology's own")
    ap.add_argument("--inference", default="rdfs", choices=["none", "rdfs", "owlrl", "both"])
    ap.add_argument("--min-triples", type=int, default=1)
    ap.add_argument("--quiet", "-q", action="store_true", help="only print INVALID + summary line")
    args = ap.parse_args(argv)

    v = OntoVerifier(args.ontology, shapes=args.shapes,
                     checked_namespaces=args.ns, inference=args.inference)
    if not args.quiet:
        print(f"ontology vocabulary: {len(v.vocabulary)} terms; "
              f"policing namespaces: {v._checked or '(none)'}\n", file=sys.stderr)

    inputs: list[tuple[str, str]] = []
    if args.data:
        for path in args.data:
            with open(path) as f:
                inputs.append((path, f.read()))
    else:
        inputs.append(("<stdin>", sys.stdin.read()))

    all_ok = True
    for name, text in inputs:
        rep = v.verify(text, prefixes=DEFAULT_PREFIXES, min_triples=args.min_triples)
        all_ok &= rep.ok
        mark = "PASS" if rep.ok else "FAIL"
        print(f"[{mark}] {name}: {rep.summary()}")
        if not rep.ok and not args.quiet and rep.shape_violations:
            for msg in rep.shape_violations[:5]:
                print(f"        · {msg}")
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
