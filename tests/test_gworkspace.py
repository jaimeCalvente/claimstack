"""The Google connectors against fakes shaped like google-api-python-client services."""

import base64
import email

from claimstack.gworkspace import DriveClaimSource, GmailNotifier, SheetsPaymentLedger
from claimstack.intake import csv_kind
from claimstack.models import DocKind
from claimstack.pdftext import read_file


class Request:
    def __init__(self, result):
        self.result = result

    def execute(self):
        return self.result


class FakeDrive:
    def __init__(self, tree, contents):
        self.tree, self.contents, self.queries = tree, contents, []

    def files(self):
        return self

    def list(self, q, fields, pageSize, pageToken, supportsAllDrives, includeItemsFromAllDrives):
        self.queries.append(q)
        parent = q.split("'")[1]
        items = [i for i in self.tree.get(parent, []) if "mimeType = " not in q or i["mimeType"].endswith("folder")]
        # Two pages, to prove pagination is followed.
        if pageToken is None and len(items) > 1:
            return Request({"files": items[:1], "nextPageToken": "next"})
        return Request({"files": items[1:] if pageToken else items})

    def get_media(self, fileId):
        return Request(self.contents[fileId])


FOLDER = "application/vnd.google-apps.folder"


def test_drive_folder_of_claims(tmp_path):
    drive = FakeDrive({
        "root": [{"id": "f1", "name": "CLM-26-0871", "mimeType": FOLDER},
                 {"id": "f2", "name": "CLM-26-0944", "mimeType": FOLDER}],
        "f1": [{"id": "a", "name": "estimate.pdf", "mimeType": "application/pdf"},
               {"id": "b", "name": "Notes", "mimeType": "application/vnd.google-apps.document"},
               {"id": "c", "name": "../payments.csv", "mimeType": "text/csv"}],
    }, {"a": b"%PDF-1.4", "c": b"date,payer,amount\n"})
    source = DriveClaimSource(drive, "root", tmp_path / "cache")
    assert source.claim_numbers() == ["CLM-26-0871", "CLM-26-0944"]
    paths = source.files("CLM-26-0871")
    assert [p.name for p in paths] == ["estimate.pdf", "payments.csv"]
    assert all(p.parent == tmp_path / "cache" / "CLM-26-0871" for p in paths)
    assert drive.queries[0] == "'root' in parents and mimeType = 'application/vnd.google-apps.folder' and " \
                               "trashed = false"


def test_gmail_notification_goes_only_to_the_review_team():
    sent = []

    class FakeGmail:
        def users(self):
            return self

        def messages(self):
            return self

        def send(self, userId, body):
            sent.append((userId, body))
            return Request({"id": "m1"})

    GmailNotifier(FakeGmail(), "claimstack@firm.test", "review@firm.test").notify(
        "CLM-26-0944", "2 documents need a reviewer", "Open the review queue.")
    user, body = sent[0]
    message = email.message_from_bytes(base64.urlsafe_b64decode(body["raw"]))
    assert user == "me" and message["To"] == "review@firm.test"
    assert message["Subject"] == "[CLM-26-0944] 2 documents need a reviewer"


def test_sheet_ledger_becomes_a_payments_csv(tmp_path):
    class FakeSheets:
        def spreadsheets(self):
            return self

        def values(self):
            return self

        def get(self, spreadsheetId, range, valueRenderOption):
            assert spreadsheetId == "sheet1" and range == "Payments!A1:G"
            return Request({"values": [["date", "payer", "amount", "check_number"],
                                       ["09/26/2026", "Lone Prairie Mutual", "29,640.00", "50214"], []]})

    path = SheetsPaymentLedger(FakeSheets(), "sheet1").write_csv(tmp_path)
    source = read_file(path)
    assert csv_kind(source.pages[0].text) == DocKind.PAYMENT
    assert '"29,640.00"' in source.pages[0].text
