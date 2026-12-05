"""Synthetic MIME boundaries; not a real Gmail/Auth/DB qualification."""
from email.message import EmailMessage

import pytest

from shared.mailbox_ingress import normalize
from shared.mailbox_security import MailboxSecurityError


def synthetic_message():
    message = EmailMessage()
    message.set_content('SYNTHETIC: pregled priloga, bez slanja.')
    message.add_attachment(b'SYNTHETIC prilog TEST-01', maintype='text',
                           subtype='plain', filename='test.txt')
    return message


def test_valid_synthetic_attachment_keeps_exact_bytes():
    files = normalize(synthetic_message().as_bytes())
    assert files == [('test.txt', b'SYNTHETIC prilog TEST-01', 'text/plain')]


@pytest.mark.parametrize('payload', ['U1lOVEhFVElD$IHByaWxvZw==', 'U1lOVEhFVElDIHByaWxvZw'])
def test_malformed_attachment_encoding_is_not_a_readable_document(payload):
    message = synthetic_message()
    attachment = list(message.iter_attachments())[0]
    attachment.set_payload(payload)
    with pytest.raises(MailboxSecurityError, match='MAILBOX_INPUT_REVIEW_REQUIRED'):
        normalize(message.as_bytes())


def test_permitted_base64_whitespace_is_preserved_as_valid_mime():
    message = synthetic_message()
    list(message.iter_attachments())[0].set_payload('U1lOVEhFVElD IHByaWxvZw==')
    assert normalize(message.as_bytes())[0][1] == b'SYNTHETIC prilog'


def test_missing_attachment_is_a_review_reason_not_a_fabricated_document():
    message = EmailMessage()
    message.set_content('SYNTHETIC: nedostaje Prilog B.')
    with pytest.raises(MailboxSecurityError, match='MAILBOX_INPUT_REVIEW_REQUIRED'):
        normalize(message.as_bytes())
