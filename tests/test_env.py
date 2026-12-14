from importlib.metadata import distributions


def test_one_package_provides_chess():
    """Two packages that both install `chess` overwrite each other, and which
    version wins then differs between machines."""
    owners = {d.name for d in distributions() for f in d.files or [] if str(f) == "chess/__init__.py"}
    assert owners == {"chess"}
