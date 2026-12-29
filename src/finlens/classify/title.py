"""Which kind of document is this? The title says so; the trained classifiers did worse on new layouts."""


def title_rule(text: str) -> str:
    title = text.split("\n", 1)[0].lower()
    for word, kind in (("purchase order", "purchase_order"), ("credit", "credit_note"), ("receipt", "receipt")):
        if word in title:
            return kind
    return "invoice"
