import pytest

from finlens.protect.masking import mask, unmask

PERSONAL = [
    ("PHONE", "+91 90000 00509"), ("PHONE", "90000 00509"), ("PHONE", "+91-9000000509"),
    ("EMAIL", "reshma@paperboatsoftware.example.com"), ("EMAIL", "Accounts@Example.COM"),
    ("PAN", "ZZZPA0509R"), ("PAN", "zzzpa0509r"),
    ("AADHAAR", "0123 4567 8901"), ("AADHAAR", "0123-4567-8901"),
    ("UPI", "reshma9@okdemo"),
]


@pytest.mark.parametrize("kind,value", PERSONAL)
def test_personal_value_is_tokenized(kind, value):
    masked = mask(f"Ref: {value} end")
    assert value not in masked.text
    assert masked.vault == {f"<{kind}_1>": (kind, value)}


@pytest.mark.parametrize("line", ["Bank A/c: 000111701232   IFSC: ZZZZ0000009",
                                  "Account No. 000111701232", "A/C 000111701232"])
def test_bank_account_is_tokenized_and_label_and_ifsc_stay(line):
    masked = mask(line)
    assert "000111701232" not in masked.text
    assert masked.text == line.replace("000111701232", "<BANK_ACCOUNT_1>")


def test_contact_name_is_tokenized():
    masked = mask("Contact: Reshma Beevi\nBill To: Demo Traders Pvt Ltd, Kochi, Kerala")
    assert "Reshma" not in masked.text
    assert "Demo Traders Pvt Ltd" in masked.text


@pytest.mark.parametrize("line", [
    "GSTIN: 27ZZZCP0009Z1Z2", "Total INR 57,820.00", "Subtotal 1,234,567.00", "Invoice No: PBS-2026-001",
    "PO Ref: PO-PBS-2026-001", "Dated: Jan 05, 2026", "Due Date: 2026-01-05", "Buyer state code: 32",
])
def test_business_values_are_left_alone(line):
    masked = mask(line)
    assert masked.text == line and masked.vault == {}


def test_same_value_gets_the_same_token_and_unmask_restores():
    masked = mask("UPI: a1@okdemo\nPay a1@okdemo or b2@okdemo")
    assert masked.text == "UPI: <UPI_1>\nPay <UPI_1> or <UPI_2>"
    assert unmask("<UPI_2>", masked.vault) == "b2@okdemo"
    assert unmask("plain", masked.vault) == "plain"
    assert unmask(None, masked.vault) is None


def test_a_token_that_was_never_issued_is_not_accepted():
    assert unmask("<BANK_ACCOUNT_9>", {}) is None


@pytest.mark.parametrize("line,secret", [
    ("Phone: 09000000509", "09000000509"),
    ("Phone: +91 900 000 0509", "900 000 0509"),
    ("Phone: (+91) 90000-00509", "90000-00509"),
    ("Phone: 919000000509", "919000000509"),
    ("Acc No: 000111701232", "000111701232"),
    ("A/c - 000111701232", "000111701232"),
    ("Bank A/c No.: 0001 1170 1232", "0001 1170 1232"),
    ("Contact Person: Asha Varkey", "Asha Varkey"),
    ("Attention: Asha Varkey", "Asha Varkey"),
])
def test_other_formats_do_not_leak(line, secret):
    assert secret not in mask(line).text
