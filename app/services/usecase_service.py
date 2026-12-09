from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from app.db.sqlite_store import NanopubStore

_UV203_NP = "https://w3id.org/np/RApQ7gUmhmqamUD4H-xDKXboccAooJ_4uZr1UPJBLupCk"
_KRALOVA_ORCID = "0000-0003-3384-5328"
_SEHNAL_ORCID = "0000-0002-8038-3317"
_MICROBIAL_MAT_ENVO = "http://purl.obolibrary.org/obo/ENVO_01000008"


def _load_bundle(store: NanopubStore) -> dict[str, Any]:
    intentions = store.get_sampling_intentions()
    samples = store.get_samples()
    microorganisms = store.get_microorganisms()
    extracts = store.get_extracts()
    dereplications = store.get_dereplications()

    by_np: dict[str, dict[str, Any]] = {}
    by_entity: dict[str, dict[str, Any]] = {}

    for kind, items in (
        ("intention", intentions),
        ("sample", samples),
        ("microorganism", microorganisms),
        ("extract", extracts),
        ("dereplication", dereplications),
    ):
        for item in items:
            wrapped = {"kind": kind, **item}
            by_np[item["nanopub_uri"]] = wrapped
            if item.get("entity_uri"):
                by_entity[item["entity_uri"]] = wrapped
            for sup in item.get("supersedes_uris", []):
                by_np.setdefault(sup, wrapped)

    return {
        "intentions": intentions,
        "samples": samples,
        "microorganisms": microorganisms,
        "extracts": extracts,
        "dereplications": dereplications,
        "by_np": by_np,
        "by_entity": by_entity,
    }


def _short_id(uri: str | None) -> str:
    if not uri:
        return "—"
    parts = uri.rstrip("/").split("/")
    for part in reversed(parts):
        if part.startswith("RA"):
            return part[:12] + "…"
    return parts[-1]


def _best_label(record: dict[str, Any]) -> str:
    return (
        record.get("compound_display_name")
        or record.get("strain_id")
        or record.get("extract_id")
        or record.get("sample_id")
        or record.get("label")
        or _short_id(record.get("nanopub_uri"))
    )


def get_overview_kpis(store: NanopubStore) -> dict[str, Any]:
    """Compute summary counts directly from the Nanopub-only SQLite store."""
    meta = store.get_sync_metadata() or {}
    intentions = store.get_sampling_intentions()
    samples = store.get_samples()
    microorganisms = store.get_microorganisms()
    extracts = store.get_extracts()
    dereplications = store.get_dereplications()

    distinct_compounds = {
        d["compound_iri"] for d in dereplications if d.get("compound_iri")
    }
    distinct_producers = {
        d["taxon_uri"] for d in dereplications if d.get("taxon_uri")
    } | {m["taxon_uri"] for m in microorganisms if m.get("taxon_uri")}

    return {
        "synced_at": meta.get("synced_at"),
        "endpoint": meta.get("endpoint"),
        "intentions": len(intentions),
        "samples": len(samples),
        "microorganisms": len(microorganisms),
        "extracts": len(extracts),
        "dereplications": len(dereplications),
        "distinct_compounds": len(distinct_compounds),
        "distinct_producers": len(distinct_producers),
    }


def build_case_studies(store: NanopubStore) -> list[dict[str, Any]]:
    """Assemble live NPs4NPs manuscript use cases and discovered linked chains."""
    bundle = _load_bundle(store)
    intentions = bundle["intentions"]
    samples = bundle["samples"]
    microorganisms = bundle["microorganisms"]
    extracts = bundle["extracts"]
    dereplications = bundle["dereplications"]
    by_np = bundle["by_np"]

    if not any([intentions, samples, microorganisms, extracts, dereplications]):
        return []

    cases: list[dict[str, Any]] = []
    covered_derep_nps: set[str] = set()
    covered_micro_nps: set[str] = set()

    # --- Case Study 1: Actinokineospora sp. UV203 & Kineochelins / Gaburedins ---
    uv203 = next(
        (
            m
            for m in microorganisms
            if m["nanopub_uri"] == _UV203_NP
            or (m.get("strain_id") or "").upper() == "UV203"
            or "actinokineospora" in (m.get("taxon_label") or "").lower()
        ),
        None,
    )
    uv203_dereps = [
        d
        for d in dereplications
        if (
            uv203
            and any(
                ref.get("resolved_np") == uv203["nanopub_uri"]
                for ref in d.get("source_refs", [])
            )
        )
        or "actinokineospora" in (d.get("taxon_label") or "").lower()
    ]
    if uv203 or uv203_dereps:
        if uv203:
            covered_micro_nps.add(uv203["nanopub_uri"])
        for d in uv203_dereps:
            covered_derep_nps.add(d["nanopub_uri"])

        uv203_sample = (
            by_np.get(uv203["resolved_sample_np"])
            if uv203 and uv203.get("resolved_sample_np")
            else None
        )
        kralova_intentions = [
            i for i in intentions if i.get("creator_orcid") == _KRALOVA_ORCID
        ]
        kralova_samples = [
            s for s in samples if s.get("creator_orcid") == _KRALOVA_ORCID
        ]

        chain_steps: list[dict[str, Any]] = []
        if kralova_intentions:
            chain_steps.append(
                {
                    "stage": "Sampling Intention",
                    "badge": f"{len(kralova_intentions)} Antarctic campaign(s)",
                    "title": kralova_intentions[0].get("label")
                    or "Polar desert sampling",
                    "subtitle": f"{kralova_intentions[0].get('start_date') or '—'} to {kralova_intentions[0].get('end_date') or '—'}",
                    "entity_uri": kralova_intentions[0]["nanopub_uri"],
                    "nanopub_uri": kralova_intentions[0]["nanopub_uri"],
                    "status": "linked"
                    if uv203_sample and uv203_sample.get("resolved_intention_np")
                    else "contextual",
                }
            )
        if uv203_sample:
            chain_steps.append(
                {
                    "stage": "Sample Collection",
                    "badge": uv203_sample.get("sample_id") or "Sample",
                    "title": uv203_sample.get("ecosystem_label") or "Sample",
                    "subtitle": (
                        f"{uv203_sample['lat']:.3f}, {uv203_sample['lng']:.3f} · "
                        f"{len(kralova_samples)} total Kralova samples"
                    ),
                    "entity_uri": uv203_sample.get("entity_uri")
                    or uv203_sample["nanopub_uri"],
                    "nanopub_uri": uv203_sample["nanopub_uri"],
                    "status": "linked",
                }
            )
        if uv203:
            chain_steps.append(
                {
                    "stage": "Microorganism Strain",
                    "badge": f"Strain {uv203.get('strain_id') or 'UV203'}",
                    "title": uv203.get("taxon_label") or "Actinokineospora",
                    "subtitle": f"Collection: {uv203.get('collection_uri') or 'CAMB'}",
                    "entity_uri": uv203.get("entity_uri") or uv203["nanopub_uri"],
                    "nanopub_uri": uv203["nanopub_uri"],
                    "status": "linked",
                }
            )
        chain_steps.append(
            {
                "stage": "Dereplicated Compounds",
                "badge": f"{len(uv203_dereps)} nanopub(s)",
                "title": ", ".join(d["compound_display_name"] for d in uv203_dereps[:3])
                + (
                    f" (+{len(uv203_dereps) - 3} more)" if len(uv203_dereps) > 3 else ""
                ),
                "subtitle": "MSI level 1-2 annotations (kineochelins, siderophores, gaburedins, DKPs)",
                "entity_uri": uv203_dereps[0]["compound_iri"] if uv203_dereps else None,
                "nanopub_uri": uv203_dereps[0]["nanopub_uri"] if uv203_dereps else None,
                "status": "linked" if uv203_dereps else "gap",
            }
        )

        gaps = [
            "Direct strain-to-compound dereplication: no separate Extract (NCIT_C82948) nanopublication is linked between strain UV203 and its 12 dereplicated metabolites.",
            "The 2022 source sample (ANT-2022-AF#312) does not link via schema:about to the 2027 Antarctic sampling intentions (chronologically planned follow-up campaigns).",
            "Several compounds annotate a chemical class URI (e.g. siderophore CHEBI_26672, dipeptide Q418602) with the specific trivial name in rdfs:comment.",
        ]

        cases.append(
            {
                "id": "case-study-1",
                "kicker": "CASE STUDY 1 · ISOLATE PROVENANCE",
                "title": "Actinokineospora sp. UV203 — Antarctic Soil Siderophores & Peptides",
                "summary": (
                    "Full discovery chain from Antarctic polar desert soil (James Ross Island) "
                    "to isolated Actinokineospora strain UV203 and 12 dereplicated natural products "
                    "(including kineochelin A1/E1, Vulnibactin 2, pseudomobactin A, Asteroidic acid, "
                    "and Gaburedins A-F)."
                ),
                "chain_steps": chain_steps,
                "dereplications": uv203_dereps,
                "samples_count": len(kralova_samples),
                "contributor": "Stanislava Kralova (ORCID 0000-0003-3384-5328)",
                "doi": next(
                    (
                        d["reference_doi"]
                        for d in uv203_dereps
                        if d.get("reference_doi")
                    ),
                    None,
                ),
                "gaps": gaps,
            }
        )

    # --- Case Study 2: Antarctic Microbial Mats (Retinoids & Cyanotoxins) ---
    mat_dereps = [
        d
        for d in dereplications
        if d.get("source_type_uri") == _MICROBIAL_MAT_ENVO
        or d.get("creator_orcid") == _SEHNAL_ORCID
    ]
    sehnal_samples = [s for s in samples if s.get("creator_orcid") == _SEHNAL_ORCID]
    if mat_dereps or sehnal_samples:
        for d in mat_dereps:
            covered_derep_nps.add(d["nanopub_uri"])

        linked_mat_sample_nps: list[str] = []
        unresolved_refs: list[str] = []
        for d in mat_dereps:
            for ref in d.get("source_refs", []):
                if ref.get("kind") == "sample" and ref.get("resolved_np"):
                    if ref["resolved_np"] not in linked_mat_sample_nps:
                        linked_mat_sample_nps.append(ref["resolved_np"])
                elif ref.get("kind") == "unresolved":
                    unresolved_refs.append(ref.get("ref_uri") or "")

        first_mat_sample = (
            by_np.get(linked_mat_sample_nps[0])
            if linked_mat_sample_nps
            else (sehnal_samples[0] if sehnal_samples else None)
        )

        chain_steps_2: list[dict[str, Any]] = []
        if first_mat_sample:
            chain_steps_2.append(
                {
                    "stage": "Microbial Mat Samples",
                    "badge": f"{len(linked_mat_sample_nps)} linked / {len(sehnal_samples)} total",
                    "title": "Antarctic wetland & pond microbial mats",
                    "subtitle": f"Sample e.g. {first_mat_sample.get('sample_id') or _short_id(first_mat_sample['nanopub_uri'])} ({first_mat_sample['lat']:.3f}, {first_mat_sample['lng']:.3f})",
                    "entity_uri": first_mat_sample.get("entity_uri")
                    or first_mat_sample["nanopub_uri"],
                    "nanopub_uri": first_mat_sample["nanopub_uri"],
                    "status": "linked",
                }
            )
        chain_steps_2.append(
            {
                "stage": "Environmental Source",
                "badge": "ENVO:01000008",
                "title": "Microbial mat (community / metagenomic source)",
                "subtitle": "Direct community dereplication without single-strain isolation",
                "entity_uri": _MICROBIAL_MAT_ENVO,
                "nanopub_uri": None,
                "status": "linked",
            }
        )
        chain_steps_2.append(
            {
                "stage": "Dereplicated Compounds",
                "badge": f"{len(mat_dereps)} nanopub(s)",
                "title": ", ".join(d["compound_display_name"] for d in mat_dereps)
                or "No live records yet",
                "subtitle": "MSI level 1 (all-trans-retinoic acid, retinal, saxitoxin)",
                "entity_uri": mat_dereps[0]["compound_iri"] if mat_dereps else None,
                "nanopub_uri": mat_dereps[0]["nanopub_uri"] if mat_dereps else None,
                "status": "linked" if mat_dereps else "gap",
            }
        )

        gaps_2: list[str] = []
        if unresolved_refs:
            gaps_2.append(
                f"Saxitoxin dereplication currently links sio:SIO_000628 to generic class URI "
                f"({', '.join(unresolved_refs)}) instead of a specific Sample nanopub URI."
            )
        gaps_2.append(
            f"Of {len(sehnal_samples)} published Antarctic microbial mat samples, "
            f"{len(linked_mat_sample_nps)} are explicitly linked by current dereplication nanopubs; "
            "additional cyanotoxin/congener dereplications are pending publication."
        )

        cases.append(
            {
                "id": "case-study-2",
                "kicker": "CASE STUDY 2 · ENVIRONMENTAL METABOLOMICS",
                "title": "Antarctic Microbial Mats — Retinoids & Cyanotoxins",
                "summary": (
                    "Environmental sample-to-metabolite dereplication from Antarctic pond and "
                    "wetland microbial mats (James Ross Island), covering MSI level 1 annotations "
                    "for all-trans-retinoic acid, retinal, and saxitoxin."
                ),
                "chain_steps": chain_steps_2,
                "dereplications": mat_dereps,
                "samples_count": len(sehnal_samples),
                "contributor": "Ludek Sehnal (ORCID 0000-0002-8038-3317)",
                "doi": next(
                    (d["reference_doi"] for d in mat_dereps if d.get("reference_doi")),
                    None,
                ),
                "gaps": gaps_2,
            }
        )

    # --- Additional Linked Chains Discovered in Live Registry (e.g. A. pinea F5, Austrian samples) ---
    extra_micros = [
        m for m in microorganisms if m["nanopub_uri"] not in covered_micro_nps
    ]
    extra_dereps = [
        d for d in dereplications if d["nanopub_uri"] not in covered_derep_nps
    ]

    for m in extra_micros:
        m_extracts = [
            e for e in extracts if e.get("resolved_parent_np") == m["nanopub_uri"]
        ]
        m_sample = (
            by_np.get(m["resolved_sample_np"]) if m.get("resolved_sample_np") else None
        )
        m_dereps = [
            d
            for d in extra_dereps
            if any(
                ref.get("resolved_np")
                in {m["nanopub_uri"], *(e["nanopub_uri"] for e in m_extracts)}
                for ref in d.get("source_refs", [])
            )
        ]
        for d in m_dereps:
            covered_derep_nps.add(d["nanopub_uri"])

        steps: list[dict[str, Any]] = []
        if m_sample:
            steps.append(
                {
                    "stage": "Sample Collection",
                    "badge": m_sample.get("material_label") or "Sample",
                    "title": m_sample.get("ecosystem_label") or "Sample",
                    "subtitle": f"{m_sample['lat']:.3f}, {m_sample['lng']:.3f}",
                    "entity_uri": m_sample.get("entity_uri") or m_sample["nanopub_uri"],
                    "nanopub_uri": m_sample["nanopub_uri"],
                    "status": "linked",
                }
            )
        steps.append(
            {
                "stage": "Microorganism Strain",
                "badge": f"Strain {m.get('strain_id') or '—'}",
                "title": m.get("taxon_label") or m.get("label") or "Microorganism",
                "subtitle": f"ORCID {m.get('creator_orcid') or 'unknown'}",
                "entity_uri": m.get("entity_uri") or m["nanopub_uri"],
                "nanopub_uri": m["nanopub_uri"],
                "status": "linked",
            }
        )
        for ext in m_extracts:
            steps.append(
                {
                    "stage": "Extract",
                    "badge": ext.get("extract_type_label") or "Extract",
                    "title": ext.get("extract_id") or ext.get("label") or "Extract",
                    "subtitle": ext.get("assay_target_label") or "Metabolomic extract",
                    "entity_uri": ext.get("entity_uri") or ext["nanopub_uri"],
                    "nanopub_uri": ext["nanopub_uri"],
                    "status": "linked",
                }
            )
        if not m_dereps:
            steps.append(
                {
                    "stage": "Dereplicated Compounds",
                    "badge": "0 published yet",
                    "title": "Awaiting dereplication nanopublications",
                    "subtitle": "Strain + extract published in live registry",
                    "entity_uri": None,
                    "nanopub_uri": None,
                    "status": "gap",
                }
            )

        cases.append(
            {
                "id": f"discovered-{_short_id(m['nanopub_uri'])}",
                "kicker": "ADDITIONAL LIVE REGISTRY CHAIN",
                "title": f"{m.get('taxon_label') or 'Microorganism'} (strain {m.get('strain_id') or '—'})",
                "summary": (
                    "Additional multi-step provenance chain automatically discovered in the live "
                    "Nanopublication registry."
                ),
                "chain_steps": steps,
                "dereplications": m_dereps,
                "samples_count": 1 if m_sample else 0,
                "contributor": (
                    f"{m.get('creator_name') or 'Contributor'} (ORCID {m.get('creator_orcid')})"
                    if m.get("creator_orcid")
                    else "Unknown"
                ),
                "doi": None,
                "gaps": (
                    [
                        "No dereplication nanopublications linked to this strain/extract yet."
                    ]
                    if not m_dereps
                    else []
                ),
            }
        )

    # Also surface Intention -> Sample Austrian campaign chain if present
    for inten in intentions:
        linked_samples = [
            s for s in samples if s.get("resolved_intention_np") == inten["nanopub_uri"]
        ]
        if linked_samples:
            cases.append(
                {
                    "id": f"campaign-{_short_id(inten['nanopub_uri'])}",
                    "kicker": "LINKED SAMPLING CAMPAIGN",
                    "title": f"{inten.get('label') or 'Sampling Campaign'} ({len(linked_samples)} samples)",
                    "summary": (
                        f"Sampling intention linked via schema:about by {len(linked_samples)} "
                        "georeferenced Sample Collection nanopublications."
                    ),
                    "chain_steps": [
                        {
                            "stage": "Sampling Intention",
                            "badge": f"GeoNames {inten.get('geo_id') or '—'}",
                            "title": inten.get("label") or "Intention",
                            "subtitle": f"{inten.get('start_date') or '—'} to {inten.get('end_date') or '—'}",
                            "entity_uri": inten["nanopub_uri"],
                            "nanopub_uri": inten["nanopub_uri"],
                            "status": "linked",
                        },
                        {
                            "stage": "Collected Samples",
                            "badge": f"{len(linked_samples)} linked samples",
                            "title": linked_samples[0].get("ecosystem_label")
                            or "Samples",
                            "subtitle": f"e.g. {linked_samples[0].get('sample_id') or _short_id(linked_samples[0]['nanopub_uri'])}",
                            "entity_uri": linked_samples[0].get("entity_uri")
                            or linked_samples[0]["nanopub_uri"],
                            "nanopub_uri": linked_samples[0]["nanopub_uri"],
                            "status": "linked",
                        },
                    ],
                    "dereplications": [],
                    "samples_count": len(linked_samples),
                    "contributor": (
                        f"{inten.get('creator_name') or 'Contributor'} (ORCID {inten.get('creator_orcid')})"
                        if inten.get("creator_orcid")
                        else "Unknown"
                    ),
                    "doi": None,
                    "gaps": [
                        "Sampling campaign currently terminates at Sample Collection (no downstream Microorganism or Dereplication nanopubs yet)."
                    ],
                }
            )

    return cases


def list_compounds(
    store: NanopubStore,
    *,
    q: str | None = None,
    msi: str | None = None,
    source_kind: str | None = None,
) -> list[dict[str, Any]]:
    """Return dereplicated compounds filtered by search text, MSI level, and source kind."""
    dereps = store.get_dereplications()
    query_text = (q or "").strip().lower()
    msi_clean = (msi or "").strip()
    kind_clean = (source_kind or "").strip().lower()

    filtered: list[dict[str, Any]] = []
    for d in dereps:
        if msi_clean and d.get("msi_level") != msi_clean:
            continue

        resolved_kinds = {ref.get("kind") for ref in d.get("source_refs", [])}
        if (
            kind_clean == "strain"
            and "microorganism" not in resolved_kinds
            and "extract" not in resolved_kinds
        ):
            continue
        if kind_clean == "environmental" and (
            "microorganism" in resolved_kinds or "extract" in resolved_kinds
        ):
            continue

        if query_text:
            haystack = " ".join(
                str(x or "")
                for x in (
                    d.get("compound_display_name"),
                    d.get("compound_label"),
                    d.get("compound_iri"),
                    d.get("taxon_label"),
                    d.get("source_type_label"),
                    d.get("comment"),
                    d.get("reference_doi"),
                    d.get("creator_name"),
                    d.get("creator_orcid"),
                )
            ).lower()
            if query_text not in haystack:
                continue

        filtered.append(d)

    return filtered


def list_producers_and_extracts(
    store: NanopubStore,
    *,
    q: str | None = None,
) -> dict[str, list[dict[str, Any]]]:
    """Return microorganism strains, extracts, and taxon/source groups with linked counts."""
    bundle = _load_bundle(store)
    by_np = bundle["by_np"]
    dereps = bundle["dereplications"]
    extracts = bundle["extracts"]
    microorganisms = bundle["microorganisms"]
    query_text = (q or "").strip().lower()

    strains_out: list[dict[str, Any]] = []
    for m in microorganisms:
        m_dereps = [
            d
            for d in dereps
            if any(
                ref.get("resolved_np") == m["nanopub_uri"]
                for ref in d.get("source_refs", [])
            )
        ]
        m_extracts = [
            e for e in extracts if e.get("resolved_parent_np") == m["nanopub_uri"]
        ]
        sample = (
            by_np.get(m["resolved_sample_np"]) if m.get("resolved_sample_np") else None
        )
        if query_text:
            hay = " ".join(
                str(x or "")
                for x in (
                    m.get("strain_id"),
                    m.get("taxon_label"),
                    m.get("label"),
                    m.get("creator_name"),
                    sample.get("sample_id") if sample else "",
                )
            ).lower()
            if query_text not in hay:
                continue
        strains_out.append(
            {
                **m,
                "sample": sample,
                "extracts": m_extracts,
                "dereplications": m_dereps,
            }
        )

    extracts_out: list[dict[str, Any]] = []
    for e in extracts:
        parent = (
            by_np.get(e["resolved_parent_np"]) if e.get("resolved_parent_np") else None
        )
        e_dereps = [
            d
            for d in dereps
            if any(
                ref.get("resolved_np") == e["nanopub_uri"]
                for ref in d.get("source_refs", [])
            )
        ]
        if query_text:
            hay = " ".join(
                str(x or "")
                for x in (
                    e.get("extract_id"),
                    e.get("label"),
                    e.get("extract_type_label"),
                    e.get("creator_name"),
                )
            ).lower()
            if query_text not in hay:
                continue
        extracts_out.append({**e, "parent": parent, "dereplications": e_dereps})

    return {"strains": strains_out, "extracts": extracts_out}


def get_entity_detail(store: NanopubStore, uri: str) -> dict[str, Any] | None:
    """Resolve any compound, taxon, strain, extract, sample, or intention URI into a full view."""
    target = uri.strip()
    if not target:
        return None
    bundle = _load_bundle(store)
    by_np = bundle["by_np"]
    by_entity = bundle["by_entity"]
    samples = bundle["samples"]
    microorganisms = bundle["microorganisms"]
    extracts = bundle["extracts"]
    dereplications = bundle["dereplications"]

    # 1. Exact record match (Nanopub URI or introduced entity URI)
    record = by_np.get(target) or by_entity.get(target)
    if record:
        kind = record["kind"]
        upstream: list[dict[str, Any]] = []
        downstream: list[dict[str, Any]] = []
        connected_dereps: list[dict[str, Any]] = []

        if kind == "sample":
            if (
                record.get("resolved_intention_np")
                and record["resolved_intention_np"] in by_np
            ):
                upstream.append(by_np[record["resolved_intention_np"]])
            for m in microorganisms:
                if m.get("resolved_sample_np") == record["nanopub_uri"]:
                    downstream.append({"kind": "microorganism", **m})
            for e in extracts:
                if e.get("resolved_parent_np") == record["nanopub_uri"]:
                    downstream.append({"kind": "extract", **e})
            for d in dereplications:
                if any(
                    ref.get("resolved_np") == record["nanopub_uri"]
                    for ref in d.get("source_refs", [])
                ):
                    connected_dereps.append(d)

        elif kind == "microorganism":
            if (
                record.get("resolved_sample_np")
                and record["resolved_sample_np"] in by_np
            ):
                s = by_np[record["resolved_sample_np"]]
                upstream.append(s)
                if (
                    s.get("resolved_intention_np")
                    and s["resolved_intention_np"] in by_np
                ):
                    upstream.insert(0, by_np[s["resolved_intention_np"]])
            for e in extracts:
                if e.get("resolved_parent_np") == record["nanopub_uri"]:
                    downstream.append({"kind": "extract", **e})
            for d in dereplications:
                if any(
                    ref.get("resolved_np") == record["nanopub_uri"]
                    for ref in d.get("source_refs", [])
                ):
                    connected_dereps.append(d)

        elif kind == "extract":
            if (
                record.get("resolved_parent_np")
                and record["resolved_parent_np"] in by_np
            ):
                parent = by_np[record["resolved_parent_np"]]
                upstream.append(parent)
                if (
                    parent["kind"] == "microorganism"
                    and parent.get("resolved_sample_np")
                    and parent["resolved_sample_np"] in by_np
                ):
                    upstream.insert(0, by_np[parent["resolved_sample_np"]])
            for d in dereplications:
                if any(
                    ref.get("resolved_np") == record["nanopub_uri"]
                    for ref in d.get("source_refs", [])
                ):
                    connected_dereps.append(d)

        elif kind == "intention":
            for s in samples:
                if s.get("resolved_intention_np") == record["nanopub_uri"]:
                    downstream.append({"kind": "sample", **s})

        elif kind == "dereplication":
            connected_dereps = [record]
            for ref in record.get("source_refs", []):
                rnp = ref.get("resolved_np")
                if rnp and rnp in by_np:
                    src_rec = by_np[rnp]
                    upstream.append(src_rec)
                    if (
                        src_rec["kind"] == "microorganism"
                        and src_rec.get("resolved_sample_np")
                        and src_rec["resolved_sample_np"] in by_np
                    ):
                        upstream.insert(0, by_np[src_rec["resolved_sample_np"]])

        return {
            "mode": "record",
            "kind": kind,
            "uri": target,
            "title": _best_label(record),
            "record": record,
            "upstream": upstream,
            "downstream": downstream,
            "dereplications": connected_dereps,
            "nanodash_url": (
                f"https://nanodash.knowledgepixels.com/explore?id={record['nanopub_uri']}"
            ),
        }

    # 2. Compound IRI match (e.g. CHEBI_15367 or Wikidata Q142434713)
    comp_dereps = [d for d in dereplications if d.get("compound_iri") == target]
    if comp_dereps:
        lead = comp_dereps[0]
        upstream_nodes: list[dict[str, Any]] = []
        seen_nps: set[str] = set()
        for d in comp_dereps:
            for ref in d.get("source_refs", []):
                rnp = ref.get("resolved_np")
                if rnp and rnp in by_np and rnp not in seen_nps:
                    seen_nps.add(rnp)
                    node = by_np[rnp]
                    upstream_nodes.append(node)
                    if (
                        node["kind"] == "microorganism"
                        and node.get("resolved_sample_np")
                        and node["resolved_sample_np"] in by_np
                    ):
                        s_np = node["resolved_sample_np"]
                        if s_np not in seen_nps:
                            seen_nps.add(s_np)
                            upstream_nodes.append(by_np[s_np])

        return {
            "mode": "compound",
            "kind": "compound",
            "uri": target,
            "title": lead.get("compound_display_name")
            or lead.get("compound_label")
            or target,
            "record": lead,
            "upstream": upstream_nodes,
            "downstream": [],
            "dereplications": comp_dereps,
            "nanodash_url": (
                f"https://nanodash.knowledgepixels.com/explore?id={target}"
            ),
        }

    # 3. Taxon or Source Type IRI match (e.g. ChecklistBank taxon or ENVO_01000008)
    taxon_micros = [m for m in microorganisms if m.get("taxon_uri") == target]
    taxon_dereps = [
        d
        for d in dereplications
        if d.get("taxon_uri") == target or d.get("source_type_uri") == target
    ]
    if taxon_micros or taxon_dereps:
        title = (
            (taxon_micros[0].get("taxon_label") if taxon_micros else None)
            or (taxon_dereps[0].get("taxon_label") if taxon_dereps else None)
            or (taxon_dereps[0].get("source_type_label") if taxon_dereps else None)
            or target
        )
        upstream_samples: list[dict[str, Any]] = []
        seen_s: set[str] = set()
        for m in taxon_micros:
            s_np = m.get("resolved_sample_np")
            if s_np and s_np in by_np and s_np not in seen_s:
                seen_s.add(s_np)
                upstream_samples.append(by_np[s_np])
        return {
            "mode": "taxon",
            "kind": "taxon",
            "uri": target,
            "title": title,
            "record": taxon_micros[0] if taxon_micros else taxon_dereps[0],
            "upstream": upstream_samples,
            "downstream": [{"kind": "microorganism", **m} for m in taxon_micros],
            "dereplications": taxon_dereps,
            "nanodash_url": f"https://nanodash.knowledgepixels.com/explore?id={target}",
        }

    return None
