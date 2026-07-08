# ontoverify

> [!IMPORTANT]
> **This tool now lives in [open-ontologies](https://github.com/fabio-rovai/open-ontologies) as the native primitive `onto_vocab_check`.**
> Use the MCP tool `onto_vocab_check`, the CLI `open-ontologies vocab-check <data.ttl>`, or the batch command `vocab_check`. This standalone Python repo is **archived** as the reference implementation; new work happens in open-ontologies.

**Closed-world + SHACL verification for RDF/Turtle — catch ontology terms that don't exist.**

SHACL is open-world. It silently ignores any predicate or class it has no shape for, so a
graph full of *invented* terms still validates. For checking machine- or LLM-generated RDF
that is nearly useless: the model can hallucinate `ex:hasDeparturePort` when the ontology
only defines `ex:scheduledDeparturePort`, and SHACL reports **conforms: True**.

`ontoverify` adds the gate SHACL is missing — a **closed-world vocabulary check**: is every
class and predicate you used actually *declared in the ontology*? — and combines it with
correctly-configured SHACL (ontology loaded as `ont_graph`, RDFS inference on, so valid
graphs don't falsely fail `sh:class`).

## Why this matters (live proof)

Run against the **official IES4 ontology and its own published sample data**:

```
clean graph (real terms)            VALID   — 9 triples; vocab clean; SHACL conforms
hallucinated (hasDeparturePort…)    INVALID — 2 HALLUCINATED: [ies:arrivesAt, ies:hasDeparturePort]; SHACL conforms
IES4 gold events.ttl                INVALID — 1 HALLUCINATED: [ies:happensIn]; SHACL conforms
IES4 gold movement.ttl              INVALID — 3 HALLUCINATED: [ies:isScheduledDeparturePort, isScheduledArrivalPort, seatNumber]; SHACL conforms
```

Every line says **SHACL conforms** — and `ontoverify` still catches the phantom terms. The
IES4 project's *own* example files use terms that aren't in their ontology; nothing that only
runs SHACL would ever tell you.

## Four gates

1. **parse** — well-formed Turtle/RDF (with lenient prefix injection)
2. **vocabulary** — closed-world: every term in the policed namespace(s) is declared in the ontology
3. **shape** — SHACL conformance with `ont_graph` + RDFS inference
4. **content** *(optional)* — required concept-sets present, each satisfiable by any of a set
   of acceptable alternatives (e.g. `Flight|TravelService`) — so a *better* answer isn't
   rejected for not matching one exact term

## Install

```bash
pip install -e .          # needs rdflib>=6, pyshacl>=0.20
```

## CLI

```bash
# validate generated Turtle against an ontology + shapes
ontoverify --ontology ies4.ttl --shapes ies4.shacl data.ttl

# pipe from a generator; exit code 0 iff valid
cat model_output.ttl | ontoverify -o ies4.ttl -s ies4.shacl
```

Exit code is `0` iff every input parses, uses only real terms, and (if shapes given)
conforms — so it drops straight into CI or a generation-and-repair loop.

## Library

```python
from ontoverify import OntoVerifier

v = OntoVerifier("ies4.ttl", shapes="ies4.shacl")   # load once, verify many
rep = v.verify(
    turtle_string,
    required_concepts=[["Flight", "TravelService"], ["scheduledDeparturePort"]],
    min_triples=8,
)
print(rep.ok, rep.hallucinated_terms, rep.shape_conforms)
```

`OntoVerifier` is ontology-agnostic — point it at any ontology (+ optional SHACL shapes)
and, if you want, the exact namespace(s) to police (`checked_namespaces=[...]`). By default
it polices every namespace the ontology's own terms live in and never flags standard
`rdf:`/`rdfs:`/`owl:`/`xsd:`/`sh:` vocabulary or your instance data.

## Use as an LLM generation verifier

`ontoverify` is designed to be the hard reward/QA signal in a generate → verify → repair
loop for ontology-grounded generation: closed-world vocab kills hallucinated terms, SHACL
enforces structural correctness, concept-sets confirm the scenario was actually modelled —
without the false negatives that sink naive term-matching.

---
MIT. Built from a hard lesson: three separate "the model is wrong" findings all turned out
to be verifier bugs. The verifier is the hard part.
