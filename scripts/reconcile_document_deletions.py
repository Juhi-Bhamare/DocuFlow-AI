"""Offline recovery for interrupted document deletion. Dry run by default."""
import argparse
from uuid import UUID
from backend.app.services.database_connection import DatabaseConnection
from backend.app.services.file_storage import FileStorageService
from backend.app.services.document_management import reconcile_marker


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply', action='store_true', help='Apply repairs with API stopped')
    args = parser.parse_args()
    database = DatabaseConnection()
    storage = FileStorageService()
    counts = {'restore': 0, 'purge': 0, 'conflict_or_missing': 0}
    try:
        for marker in (storage.storage_root / 'documents').glob('*/*.pdf.deleting'):
            try:
                owner = UUID(marker.parent.name)
                doc_id = UUID(marker.name.removesuffix('.pdf.deleting'))
                if str(owner) != marker.parent.name or str(doc_id) + '.pdf.deleting' != marker.name:
                    raise ValueError
            except ValueError:
                counts['conflict_or_missing'] += 1
                continue
            result = reconcile_marker(database, storage, owner, doc_id, apply=args.apply)
            counts[result] += 1
        print('APPLY' if args.apply else 'DRY RUN', counts)
    finally:
        database.dispose()

if __name__ == '__main__':
    main()
