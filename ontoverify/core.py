"""
ontoverify.core — closed-world + SHACL verification for RDF/Turtle.

The gap this fills: plain SHACL is OPEN-WORLD. It silently ignores any predicate
or class it has no shape for, so a graph full of invented terms
(`ex:hasDeparturePort` where the ontology only defines `ex:scheduledDeparturePort`)
still reports conforms=True. For *generation QA* — checking what an LLM emitted —
that is nearly useless. You must also ask: does every term actually EXIST?

ontoverify runs four gates:
  1. parse        — the data is well-formed Turtle/RDF
  2. vocabulary   — CLOSED-WORLD: every class/predicate in the checked namespace(s)
                    is declared in the ontology (catches hallucinated terms)
  3. shape        — SHACL conformance, with the ontology as ont_graph + RDFS
                    inference (without this, valid graphs falsely fail sh:class)
  4. content      — optional: required concept-sets are present, each satisfiable
                    by ANY of a set of acceptable alternatives (Flight|TravelService)

Ontology-agnostic: point it at any ontology (+ optional shapes) and namespace.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable, Sequence

from rdflib import Graph, URIRef
from rdflib.namespace import RDF, RDFS, OWL

# Standard vocabularies that are always allowed (never flagged as hallucinated).
_STD_NS = (
    str(RDF), str(RDFS), str(OWL),
    "http://www.w3.org/2001/XMLSchema#",
    "http://www.w3.org/ns/shacl#",
    "http://www.w3.org/2004/02/skos/core#",
)

_CLASS_TYPES = {OWL.Class, RDFS.Class}
_PROP_TYPES = {OWL.ObjectProperty, OWL.DatatypeProperty, OWL.AnnotationProperty,
               RDF.Property, OWL.FunctionalProperty, OWL.InverseFunctionalProperty}


def _ns_of(u: str) -> str:
    i = max(u.rfind("#"), u.rfind("/"))
    return u[: i + 1] if i >= 0 else u


def _local(u: str) -> str:
    return u.split("#")[-1].split("/")[-1]


@dataclass
class Report:
    ok: bool
    parse_ok: bool
    triple_count: int = 0
    hallucinated_terms: list[str] = field(default_factory=list)   # terms not in ontology
    shape_conforms: bool | None = None                            # None if no shapes given
    shape_violations: list[str] = field(default_factory=list)
    missing_concepts: list[str] = field(default_factory=list)     # required concept-sets unmet
    parse_error: str = ""
    checked_namespaces: list[str] = field(default_factory=list)

    def summary(self) -> str:
        if not self.parse_ok:
            return f"INVALID — parse failed: {self.parse_error}"
        bits = [f"{self.triple_count} triples"]
        bits.append("vocab clean" if not self.hallucinated_terms
                    else f"{len(self.hallucinated_terms)} HALLUCINATED: {self.hallucinated_terms}")
        if self.shape_conforms is not None:
            bits.append("SHACL conforms" if self.shape_conforms
                        else f"SHACL fails ({len(self.shape_violations)})")
        if self.missing_concepts:
            bits.append(f"missing concepts: {self.missing_concepts}")
        return ("VALID — " if self.ok else "INVALID — ") + "; ".join(bits)


class OntoVerifier:
    """Reusable verifier: load ontology (+shapes) once, verify many data graphs."""

    def __init__(
        self,
        ontology: str | Sequence[str],
        shapes: str | None = None,
        checked_namespaces: Iterable[str] | None = None,
        inference: str = "rdfs",
    ):
        self.inference = inference
        self._onto = Graph()
        for p in ([ontology] if isinstance(ontology, str) else list(ontology)):
            self._onto.parse(p, format="turtle")
        self._shapes = Graph().parse(shapes, format="turtle") if shapes else None

        # Build the closed-world allowed vocabulary (full URIs) from the ontology.
        self._allowed: set[str] = set()
        for s, p, o in self._onto:
            if p == RDF.type and o in _CLASS_TYPES | _PROP_TYPES and isinstance(s, URIRef):
                self._allowed.add(str(s))
            # anything given a domain/range/subClassOf/subPropertyOf is a real term too
            if p in (RDFS.domain, RDFS.range, RDFS.subClassOf, RDFS.subPropertyOf):
                if isinstance(s, URIRef):
                    self._allowed.add(str(s))

        # Namespaces we police. Default: every namespace the ontology's own terms live in.
        if checked_namespaces is not None:
            self._checked = set(checked_namespaces)
        else:
            self._checked = {_ns_of(u) for u in self._allowed}
        # never police standard vocab
        self._checked -= set(_STD_NS)

    @property
    def vocabulary(self) -> set[str]:
        return set(self._allowed)

    def _parse(self, data: str | Graph, prefixes: str = "") -> tuple[Graph | None, str]:
        if isinstance(data, Graph):
            return data, ""
        last = ""
        for candidate in (data, prefixes + "\n" + data) if prefixes else (data,):
            try:
                return Graph().parse(data=candidate, format="turtle"), ""
            except Exception as e:  # noqa
                last = str(e)
        return None, last

    def _hallucinated(self, g: Graph) -> list[str]:
        used: set[str] = set()
        for _, p, _ in g:                       # predicates
            used.add(str(p))
        for _, _, o in g.triples((None, RDF.type, None)):   # asserted classes
            if isinstance(o, URIRef):
                used.add(str(o))
        bad = []
        for u in used:
            if _ns_of(u) in self._checked and u not in self._allowed:
                bad.append(f"{_prefix_hint(u)}{_local(u)}")
        return sorted(set(bad))

    def verify(
        self,
        data: str | Graph,
        prefixes: str = "",
        required_concepts: Sequence[Sequence[str]] | None = None,
        min_triples: int = 1,
    ) -> Report:
        g, err = self._parse(data, prefixes)
        if g is None:
            return Report(ok=False, parse_ok=False, parse_error=err[:300],
                          checked_namespaces=sorted(self._checked))
        rep = Report(ok=True, parse_ok=True, triple_count=len(g),
                     checked_namespaces=sorted(self._checked))

        rep.hallucinated_terms = self._hallucinated(g)
        if rep.hallucinated_terms:
            rep.ok = False

        if len(g) < min_triples:
            rep.ok = False

        if self._shapes is not None:
            import pyshacl
            conforms, _, txt = pyshacl.validate(
                g, shacl_graph=self._shapes, ont_graph=self._onto,
                inference=self.inference, abort_on_first=False,
                meta_shacl=False, advanced=True)
            rep.shape_conforms = bool(conforms)
            if not conforms:
                rep.shape_violations = [ln.strip() for ln in txt.splitlines()
                                        if "Message" in ln][:20]
                rep.ok = False

        if required_concepts:
            local_used = {_local(str(o)) for _, _, o in g.triples((None, RDF.type, None))}
            local_used |= {_local(str(p)) for _, p, _ in g}
            for concept_set in required_concepts:
                if not any(alt in local_used for alt in concept_set):
                    rep.missing_concepts.append("|".join(concept_set))
            if rep.missing_concepts:
                rep.ok = False

        return rep


def _prefix_hint(u: str) -> str:
    # cosmetic: render ies:Foo style if we recognise a common base
    known = {"http://ies.data.gov.uk/ontology/ies4#": "ies:"}
    return known.get(_ns_of(u), "")
