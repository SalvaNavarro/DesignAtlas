"""In-memory Azure data-plane fakes at the SDK seam."""
from types import SimpleNamespace


class SearchDocuments:
    def __init__(self, existing_document_ids=(), *, results=()):
        self.remaining_document_ids = list(existing_document_ids)
        self.results = list(results)
        self.delete_search_tops = []
        self.deleted_batches = []
        self.uploaded_batches = []

    def search(self, *, search_text, select, top=None):
        if search_text == "*":
            self.delete_search_tops.append(top)
            return [{"id": key} for key in self.remaining_document_ids][:top]
        return self.results[:top]

    def delete_documents(self, documents):
        self.deleted_batches.append(documents)
        ids = {item["id"] for item in documents}
        self.remaining_document_ids = [key for key in self.remaining_document_ids if key not in ids]
        return [SimpleNamespace(key=item["id"], succeeded=True) for item in documents]

    def upload_documents(self, documents):
        self.uploaded_batches.append(documents)
        self.remaining_document_ids.extend(item["id"] for item in documents)
        return [SimpleNamespace(key=item["id"], succeeded=True) for item in documents]
