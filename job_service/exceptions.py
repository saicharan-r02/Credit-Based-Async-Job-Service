class ServiceBaseException(Exception):
    message="Server error"

    def __init__(self, message=None):
        self.message = message or self.message
        super().__init__(self.message)