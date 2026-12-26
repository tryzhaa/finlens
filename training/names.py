"""Sentences that mention a person with no label, to train and test name finding. All names are invented."""

# (names, sentences). Dev shares neither with train.
TRAIN = (
    ["Anita George", "Ravi Kumar", "Sara Mathew", "Imran Sheikh", "Leela Das", "Peter Paul",
     "Nisha Menon", "Ajay Verma", "Deepak Rao", "Molly Jacob", "Kiran Shah", "Jaya Pillai"],
    ["Please call {} for any queries.", "Thank you, {}", "Goods were received by {}.",
     "Prepared by {}", "Kind regards, {}", "{} will follow up on payment."],
)
DEV = (
    ["Gopal Nambiar", "Fiona Dsouza", "Harish Bhat", "Zoya Khan", "Mathew Kurien", "Uma Shankar"],
    ["For disputes, write to {} within a week.", "Delivery was signed for by {}.",
     "Warm wishes from {} and the team.", "Approved: {}"],
)


def add_name(text: str, spans: list, sentence: str, name: str) -> tuple[str, list]:
    """Append the sentence and label the name in it."""
    start = len(text) + 1 + sentence.index("{}")
    return f"{text}\n{sentence.format(name)}", [*spans, (start, start + len(name), "PERSON")]
