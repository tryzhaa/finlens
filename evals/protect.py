"""Score masking, the per-invoice checks and field confidence on dev. Run after evals.run.

uv run python -m evals.protect            print the report and write evals/protect.md
Fails if any personal value in the dev documents gets past masking.
"""
import json
from pathlib import Path

from finlens.ingest.pdf import NoTextError, read_pages
from finlens.protect.masking import mask

ROOT = Path(__file__).parent.parent
DATA, EVALS = ROOT / "data", ROOT / "evals"
# The planted errors that can be seen on one invoice. The others need earlier invoices.
SINGLE = ("tampered_total", "due_before_issue", "missing_tax_id", "wrong_currency", "wrong_tax_type")


def masking_report(documents: list[tuple[str, list[dict]]]) -> dict:
    """`documents` holds (page text, labelled personal values) pairs."""
    kinds: dict[str, tuple[int, int]] = {}
    masks = false = 0
    for text, labelled in documents:
        masked = mask(text)
        for item in labelled:
            if item["value"] in text:
                hidden, printed = kinds.get(item["type"], (0, 0))
                kinds[item["type"]] = (hidden + (item["value"] not in masked.text), printed + 1)
        values = {item["value"] for item in labelled}
        masks += len(masked.vault)
        false += sum(original not in values for _, original in masked.vault.values())
    return {"kinds": kinds, "masks": masks, "false_masks": false,
            "leaks": sum(printed - hidden for hidden, printed in kinds.values())}


def check_report(records: list[dict], gold: dict[str, list[str]]) -> dict:
    """An unread document has no flags (None) and is left out of the counts."""
    report = {"read": 0, "planted": 0, "caught": 0, "false_flags": 0}
    for record in records:
        if record["flags"] is None:
            continue
        planted = set(gold[record["id"]]) & set(SINGLE)
        flags = set(record["flags"])
        report["read"] += 1
        report["planted"] += len(planted)
        report["caught"] += len(planted & flags)
        report["false_flags"] += len(flags - planted)
    return report


def confidence_report(records: list[dict]) -> dict:
    report = {"wrong": 0, "wrong_low": 0, "right": 0, "right_low": 0}
    for record in records:
        if record["low"] is None:
            continue
        for name, correct in record["correct"].items():
            kind = "right" if correct else "wrong"
            report[kind] += 1
            report[f"{kind}_low"] += name in record["low"]
    return report


def main() -> None:
    gold = json.loads((DATA / "ground_truth.json").read_text())
    documents, scans = [], 0
    for doc in gold:
        if doc["split"] != "dev":
            continue
        try:
            pages = read_pages(DATA / "out" / "docs" / doc["file"])
        except NoTextError:
            scans += 1
            continue
        documents.append(("\n".join(p.text for p in pages), doc["pii"]))
    masking = masking_report(documents)
    records = json.loads((EVALS / "last_run.json").read_text())
    checks = check_report(records, {d["id"]: d["planted_errors"] for d in gold})
    confidence = confidence_report(records)

    lines = ["# Protect and validate (dev)", "",
             "Synthetic documents in regular formats, so these scores are optimistic. Names are found only",
             "after a \"Contact:\" or \"Attn:\" label.", "",
             f"## Masking ({len(documents)} documents with text; {scans} scans not covered)", "",
             "| Kind | Hidden | Printed | Recall |", "|---|---|---|---|"]
    lines += [f"| {k} | {h} | {p} | {h / p:.1%} |" for k, (h, p) in sorted(masking["kinds"].items())]
    lines += ["", f"False masks: {masking['false_masks']} of {masking['masks']} placeholders.", "",
              f"## Checks on one invoice ({checks['read']} invoices read)", "",
              (f"Planted errors caught: {checks['caught']} of {checks['planted']}. "
              f"False flags: {checks['false_flags']}."), "",
              "## Confidence", "",
              (f"Wrong fields marked low: {confidence['wrong_low']} of {confidence['wrong']}. "
              f"Right fields marked low: {confidence['right_low']} of {confidence['right']}."), ""]
    report = "\n".join(lines)
    (EVALS / "protect.md").write_text(report)
    print(report)
    if masking["leaks"]:
        raise SystemExit(f"Masking: {masking['leaks']} personal values were not hidden")


if __name__ == "__main__":
    main()
