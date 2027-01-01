"""Read selected facts from local advisories without fetching links or running a model."""

import json
import re

from fastapi import HTTPException, Request
from starlette.concurrency import run_in_threadpool

from .imports import decode, read_upload

MAX_SOURCE = 2 * 1024**2
CVE = re.compile(r"\bCVE-[0-9]{4}-[0-9]{4,}\b", re.I)


def required(value):
    if not isinstance(value, str) or not value.strip() or "\0" in value:
        raise ValueError
    return value.strip()


def identifier(value):
    key = required(value).upper()
    if not CVE.fullmatch(key):
        raise ValueError
    return key


def objects(values):
    if not isinstance(values, list) or not all(isinstance(v, dict) for v in values):
        raise ValueError
    return values


def brief(**fields):
    lines = []
    for name, value in fields.items():
        if value is None or value == [] or value == {}:
            continue
        if not isinstance(value, str):
            value = json.dumps(value, ensure_ascii=False)
        lines.append(name.replace("_", " ") + " / " + required(value))
    return "\n".join(lines)


def description(entry):
    choices = objects(entry["descriptions"])
    english = next((v for v in choices if v.get("lang", "").lower().split("-")[0] == "en"), None)
    return required((english or choices[0])["value"])


def cve_record(doc):
    meta = doc["cveMetadata"]
    if meta.get("state", "PUBLISHED") != "PUBLISHED" or not str(
        doc.get("dataVersion", "5")
    ).startswith("5"):
        raise ValueError
    cna = doc["containers"]["cna"]
    affected = []
    for item in objects(cna.get("affected", [])):
        # Preserve status changes, exceptions and inclusive bounds in the original notation.
        affected.append(
            {
                k: item[k]
                for k in (
                    "vendor",
                    "product",
                    "packageName",
                    "platforms",
                    "defaultStatus",
                    "versions",
                )
                if k in item
            }
        )
    return brief(
        cve=identifier(meta["cveId"]),
        title=cna.get("title"),
        description=description(cna),
        products=affected,
    )


def nvd_record(entry):
    if entry.get("vulnStatus", "").lower() == "rejected":
        raise ValueError
    configs = objects(entry.get("configurations", []))
    # Keep AND/OR, negation and non-vulnerable platform constraints together.
    return brief(
        cve=identifier(entry["id"]),
        description=description(entry),
        applicability=configs,
        weaknesses=entry.get("weaknesses"),
    )


def products(tree, depth=0):
    if depth > 32:
        raise ValueError
    for item in objects(tree.get("full_product_names", [])):
        yield required(item["product_id"]), required(item["name"])
    for relation in objects(tree.get("relationships", [])):
        item = relation["full_product_name"]
        yield required(item["product_id"]), required(item["name"])
    for branch in objects(tree.get("branches", [])):
        if "product" in branch:
            item = branch["product"]
            yield required(item["product_id"]), required(item["name"])
        yield from products(branch, depth + 1)


def csaf_record(entry, names):
    status = entry.get("product_status", {})
    refs = set()
    for ids in status.values():
        if not isinstance(ids, list):
            raise ValueError
        refs.update(required(i) for i in ids)
    notes = [
        required(n["text"])
        for n in objects(entry.get("notes", []))
        if n.get("category") in ("description", "summary", "details", "general")
    ]
    key = identifier(entry["cve"]) if "cve" in entry else None
    if not (notes or status):
        raise ValueError
    return brief(
        cve=key,
        title=entry.get("title"),
        notes=notes,
        product_status=status,
        products={i: names[i] for i in sorted(refs) if i in names},
    )


def check_document(value):
    # Reject embedded labelled events even in a recognized container.
    if isinstance(value, dict):
        if "event" in value and ("label" in value or "split" in value):
            raise ValueError
        for child in value.values():
            check_document(child)
    elif isinstance(value, list):
        for child in value:
            check_document(child)


def extract(doc):
    check_document(doc)
    if not isinstance(doc, dict) or {"event", "label", "split"} & doc.keys():
        raise ValueError
    if "cveMetadata" in doc:
        return "cve json 5", [cve_record(doc)]
    if "document" in doc and doc["document"].get("csaf_version") == "2.0":
        pairs = list(products(doc.get("product_tree", {})))
        names = dict(pairs)
        if len(names) != len(pairs):
            raise ValueError
        return "csaf 2.0", (csaf_record(v, names) for v in objects(doc["vulnerabilities"]))
    if "vulnerabilities" in doc:
        return "nvd json", (nvd_record(v["cve"]) for v in objects(doc["vulnerabilities"]))
    if isinstance(doc.get("cve"), dict) or ("id" in doc and "descriptions" in doc):
        return "nvd json", [nvd_record(doc.get("cve", doc))]
    if "product" in doc and "description" in doc:
        for key in ("versions", "expected_log_traces"):
            values = doc.get(key, [])
            if not isinstance(values, list) or not all(isinstance(v, str) for v in values):
                raise ValueError
        return "vendor json", [
            brief(
                cve=identifier(doc["cve"]) if "cve" in doc else None,
                title=doc.get("title"),
                product=required(doc["product"]),
                versions=doc.get("versions"),
                description=required(doc["description"]),
                expected_log_traces=doc.get("expected_log_traces"),
            )
        ]
    raise ValueError


def import_advisory(raw):
    try:
        source = required(raw.decode("utf-8-sig"))
        if source.startswith(("{", "[")):
            kind, records = extract(decode(source))
        else:
            kind, records = "vendor text", [source]
        choices = []
        total = 0
        for text in records:
            total += len(text.encode())
            if len(choices) >= 100 or total > 4 * 1024**2:
                raise HTTPException(
                    413,
                    "split the advisory into smaller files (100 records, 4 MiB of extracted text)",
                )
            ids = list(dict.fromkeys(match.upper() for match in CVE.findall(text)))
            choices.append({"ids": ids, "text": text})
        if not choices:
            raise ValueError
        return {"source": kind, "records": choices}
    except (
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        AttributeError,
        RecursionError,
        OverflowError,
    ):
        raise HTTPException(
            422,
            "invalid or unsupported advisory. use published CVE, NVD, CSAF 2.0, vendor JSON or UTF-8 text",
        ) from None


def routes(app):
    @app.post("/api/import/advisory")
    async def advisory(request: Request):
        return await run_in_threadpool(import_advisory, await read_upload(request, MAX_SOURCE))
