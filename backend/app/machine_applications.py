from .security import decrypt_pii


def application_dict(item):
    return dict(id=item.id, account_id=item.account_id,
                phone=decrypt_pii(item.phone_encrypted), address=decrypt_pii(item.address_encrypted),
                quantity=item.quantity, status=item.status, note=item.note, revision=item.revision,
                created_at=item.created_at, updated_at=item.updated_at, completed_at=item.completed_at)
