"""Typed runtime errors. CLI and callers map these to clean messages, never tracebacks."""


class RuntimeInputError(ValueError):
    """Caller input is unusable (bad tenant, bad argument)."""


class RuntimeLoadError(ValueError):
    """A pack or index could not be loaded (malformed records, missing files, corrupt index)."""
