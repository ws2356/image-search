class Folder:
    def __init__(self, id: str, path: str, status: int, added_at: str, updated_at: str | None = None):
        self.id = id
        self.path = path
        self.status = status
        self.added_at = added_at
        self.updated_at = updated_at
