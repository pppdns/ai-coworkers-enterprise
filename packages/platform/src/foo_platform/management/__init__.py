"""Platform-agent specs from the config repo (M2, S7). Before MS5 it reads ``config-repo/``
directly (M41); the loader takes a directory, so the Gitea checkout drops in later."""

from foo_platform.management.specs import Limits, LoadedSpec, Spec, SpecError, load_spec

__all__ = ["Limits", "LoadedSpec", "Spec", "SpecError", "load_spec"]
