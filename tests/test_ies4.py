"""
Self-test / live demo against the real IES4 ontology.
Run:  PYTHONPATH=. ~/projects/qwen-ies-ft/.venv311/bin/python tests/test_ies4.py
"""
import sys
sys.path.insert(0, ".")
from ontoverify import OntoVerifier

IES = "/Users/fabio/projects/qwen-ies-ft/IES4/IES Specification Docs/"
ONTO = IES + "ies4.ttl"
SHAPES = IES + "ies4.shacl"
PREFIXES = """@prefix rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#> .
@prefix ies: <http://ies.data.gov.uk/ontology/ies4#> .
@prefix data: <http://data.gov.uk/testdata#> .
@prefix iso8601: <http://iso.org/iso8601#> ."""

v = OntoVerifier(ONTO, shapes=SHAPES)
print(f"IES4 vocabulary indexed: {len(v.vocabulary)} terms\n")

CLEAN = PREFIXES + """
data:Bob a ies:Person .
data:Globex a ies:Organisation .
data:BobJob a ies:PersonState ;
  ies:worksFor data:Globex ;
  ies:isStateOf data:Bob .
data:BobJobStart a ies:BoundingState ;
  ies:isStartOf data:BobJob ;
  ies:inPeriod iso8601:20200101T000000 .
iso8601:20200101T000000 a ies:ParticularPeriod ."""

HALLUCINATED = PREFIXES + """
data:Alice a ies:Person .
data:BA123 a ies:Flight ;
  ies:hasDeparturePort data:LHR ;
  ies:arrivesAt data:JFK .
data:LHR a ies:Airport ."""

cases = [
    ("clean graph (real terms)", CLEAN, True),
    ("hallucinated terms (hasDeparturePort/arrivesAt/Flight)", HALLUCINATED, False),
]
failures = 0
for name, ttl, expect_ok in cases:
    rep = v.verify(ttl, min_triples=3)
    status = "OK" if rep.ok == expect_ok else "*** UNEXPECTED ***"
    if rep.ok != expect_ok:
        failures += 1
    print(f"[{status}] {name}\n      -> {rep.summary()}\n")

# Demo: IES4's OWN published sample data contains non-ontology terms.
print("=== Demo: does IES4's own gold sample use only real terms? ===")
for fname in ["events.ttl", "movement.ttl"]:
    with open(IES.replace("IES Specification Docs/", "") + "Sample Data/" + fname) as f:
        rep = v.verify(f.read())
    print(f"  {fname}: {rep.summary()}")

print(f"\n{'ALL ASSERTIONS PASSED' if failures == 0 else f'{failures} FAILED'}")
sys.exit(1 if failures else 0)
